"""隔离工作目录，只从执行副本取经检查的文件，绝不在其中运行 Git。"""
import hashlib
import os
import shutil
import stat
import subprocess
import tempfile
import unicodedata
from functools import wraps
from pathlib import Path


_LIMIT = 5 * 1024 * 1024
_DENY = {".git", ".gitmodules", ".codex", ".claude", ".dsh", ".mcp.json", ".env"}


def _guard(fn):
    @wraps(fn)
    def call(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError("无法安全处理 Git 工作目录，请检查权限、可用空间和 Git 环境") from exc
    return call


def _git(cwd, *args, data=None, output=subprocess.PIPE, probe=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ATTR_NOSYSTEM="1",
               GIT_OPTIONAL_LOCKS="0", GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1",
               GIT_TERMINAL_PROMPT="0")
    if probe is not None:
        env.update(probe)
    cmd = ["git", "-c", "core.hooksPath=" + os.devnull, "-c", "core.fsmonitor=false",
           "-c", "core.logAllRefUpdates=false", "-c", "protocol.allow=never",
           "-c", "protocol.file.allow=always" if probe is None else "protocol.file.allow=never", *args]
    proc = subprocess.run(cmd, cwd=cwd, env=env, input=data, stdout=output,
                          stderr=subprocess.DEVNULL, timeout=90 if probe is None else 4)
    if proc.returncode and not (args[0] == "check-ignore" and proc.returncode == 1):
        raise ValueError(f"Git {args[0]} 失败，请检查仓库、提交或隔离目录")
    return proc.stdout


def _name(name):
    if not isinstance(name, str) or not name or any(ord(c) < 32 or c in ":\\" for c in name):
        raise ValueError("仅接受项目内的相对文件名")
    key = unicodedata.normalize("NFC", name).casefold()
    for part in key.split("/"):
        if not part or part.rstrip(" .") != part or part in _DENY or part.startswith("git~"):
            raise ValueError(f"受保护的配置或无效路径：{name}")
    return key


def baseline(project, store):
    """只读预检。仅向外返回固定提示，避免泄露文件名和命令输出。"""
    if os.name != "posix":
        return "自主执行需要 macOS 或 Linux"
    # 切换 cwd 后，PATH 的空项或相对项可能指向项目自己的同名文件。
    git = shutil.which("git", path=os.pathsep.join(p for p in os.get_exec_path() if os.path.isabs(p)))
    if not git:
        return "请先安装 Git 2.29 或更高版本"
    try:
        if Path(git).is_relative_to(project) or Path(git).resolve().is_relative_to(project):
            return "请使用项目目录之外的 Git"
        probe = dict(PATH=os.path.dirname(git))
        if not (project / ".git").exists():
            return "请选择包含 .git 的仓库根目录"
        if store.resolve().is_relative_to(project):
            return "请将任务数据目录设在项目之外"
        if Path(tempfile.gettempdir()).resolve().is_relative_to(project):
            return "请将临时目录设在项目之外"
        try:
            meta = _git(project, "rev-parse", "--show-toplevel", "--git-path", "index",
                        "--git-path", "objects", "--git-path", "info/exclude", "HEAD", probe=probe)
        except ValueError:
            return "请确认仓库可读，且已有至少一次提交"
        top, index, objects, exclude, head = meta.decode().splitlines()
        if Path(top).resolve() != project:
            return "请选择 Git 仓库根目录"
        # 禁用 hooks 仍不能阻止 git status 调用本地 clean/process 过滤器。
        # 临时元数据只引用原索引和对象，不加载项目配置，不复制文件，不刷新索引。
        with tempfile.TemporaryDirectory(prefix="ensemble-check-") as tmp:
            _git(tmp, "init", "-q", "--template=", "--object-format="+("sha256" if len(head)==64 else "sha1"),
                 probe=probe)
            (Path(tmp)/".git/HEAD").write_text(head+"\n", encoding="ascii")
            env = dict(probe, GIT_INDEX_FILE=str(project/index), GIT_OBJECT_DIRECTORY=str(project/objects),
                       GIT_WORK_TREE=str(project))
            for row in _git(tmp, "ls-files", "--stage", "-vz", probe=env).split(b"\0")[:-1]:
                if not row.startswith(b"H "):
                    return "请使用完整索引，先处理冲突、稀疏检出或跳过检查的文件"
                if not row.startswith((b"H 100644 ", b"H 100755 ")):
                    return "项目含软链接或子模块，请改用手动协作"
                try:
                    _name(row.split(b"\t", 1)[1].decode())
                except ValueError:
                    return "项目含受保护的配置或不支持的路径，请改用手动协作"
            if _git(tmp, "-c", "core.excludesFile="+str(project/exclude), "status", "--porcelain",
                    "-z", "--untracked-files=normal", "--ignore-submodules=dirty", probe=env):
                return "请先处理暂存、未暂存或未跟踪的改动"
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError):
        return "预检未完成，请检查 Git 版本、仓库权限或稍后重试"
    return None


def _scan(root):
    """检查工作文件和 Git 控制文件。普通 git status 可以刷新 index。"""
    result = {}

    def walk(folder):
        for path in folder.iterdir():
            name = path.relative_to(root).as_posix()
            internal = name == ".git" or name.startswith(".git/")
            if not internal:
                _name(name)
            info = path.lstat()
            if stat.S_ISDIR(info.st_mode):
                walk(path)
            elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError(f"不允许链接、设备或特殊文件：{name}")
            elif not name.startswith(".git/objects/") or name.startswith(".git/objects/info/"):
                digest = hashlib.sha256()
                with path.open("rb") as file:
                    for block in iter(lambda: file.read(131072), b""):
                        digest.update(block)
                result[name] = (bool(info.st_mode & stat.S_IXUSR), digest.digest())

    if root.is_symlink() or (root / ".git").is_symlink() or not (root / ".git").is_dir():
        raise ValueError("隔离目录或 Git 元数据异常")
    walk(root)
    return result


def _patch(repo):
    _git(repo, "add", "-A")
    with tempfile.TemporaryFile() as output:
        _git(repo, "diff", "--cached", "--no-ext-diff", "--no-textconv", "--binary", "HEAD", "--", output=output)
        if output.tell() > _LIMIT:
            raise ValueError("补丁超过 5 MiB，请拆分任务")
        output.seek(0)
        return output.read()


class Workspace:
    @_guard
    def __init__(self, project: Path, root: Path):
        self.project = project.resolve(strict=True)
        self.root = root.resolve(strict=True)
        if self.root.is_relative_to(self.project):
            raise ValueError("隔离目录必须在项目之外")
        self.head = _git(self.project, "rev-parse", "--verify", "HEAD^{commit}").decode().strip()
        self.check()
        self.base = Path(tempfile.mkdtemp(dir=self.root, prefix="base-"))
        _git(self.base, "init", "-q", "--template=", "--object-format=" + ("sha256" if len(self.head) == 64 else "sha1"))
        _git(self.base, "fetch", "-q", "--depth=1", "--no-tags", "--no-write-fetch-head",
             "--no-recurse-submodules", str(self.project), self.head)
        for row in _git(self.base, "ls-tree", "-rz", self.head).split(b"\0")[:-1]:
            info, name = row.split(b"\t", 1)
            if info.split()[0] not in (b"100644", b"100755"):
                raise ValueError("项目不能包含软链接或子模块")
            _name(name.decode())
        _git(self.base, "update-ref", "HEAD", self.head)
        _git(self.base, "read-tree", "--reset", "-u", "HEAD")
        self._files = _scan(self.base)
        self._copies = {}
        self._patch = b""

    @_guard
    def check(self):
        top = _git(self.project, "rev-parse", "--show-toplevel").decode().rstrip("\n")
        if Path(top).resolve() != self.project:
            raise ValueError("请选择 Git 仓库根目录")
        if _git(self.project, "rev-parse", "HEAD").decode().strip() != self.head:
            raise ValueError("原项目 HEAD 已变化")
        for entry in _git(self.project, "ls-files", "--stage", "-vz").split(b"\0")[:-1]:
            if not entry.startswith(b"H "):
                raise ValueError("无法确认跳过检查的工作文件，请使用完整的干净仓库")
            if entry.startswith((b"H 160000 ", b"H 120000 ")):
                raise ValueError("项目不能包含软链接或子模块")
        if _git(self.project, "status", "--porcelain", "-z", "--untracked-files=normal"):
            raise ValueError("需要干净的项目，请先处理暂存、未暂存或未跟踪的改动")

    def _check_base(self):
        if _scan(self.base) != self._files:
            raise ValueError("集成副本在合并之外被修改")

    @_guard
    def fork(self, *, scope=None) -> Path:
        self._check_base()
        if scope is not None:
            scope = tuple(scope)
            for name in scope:
                _name(name)
        path = Path(tempfile.mkdtemp(dir=self.root, prefix="session-"))
        shutil.copytree(self.base, path, dirs_exist_ok=True)
        # 文件指纹只在合入后整体替换。并发副本共用创建时的快照，防止回写其他步骤的旧文件。
        self._copies[path] = self._files, scope
        return path

    @_guard
    def merge(self, items):
        self._check_base()
        changes = {}
        keys = set()
        consumed = set()
        for path, allowed in items:
            if path not in self._copies:
                raise ValueError("执行副本未知或基线已过期")
            original, scope = self._copies[path]
            consumed.add(path)
            if allowed is not None:
                if not isinstance(allowed, (list, tuple)):
                    raise ValueError("请提供文件路径列表")
                for name in allowed:
                    _name(name)
            if scope is not None and (allowed is None or tuple(allowed) != scope):
                raise ValueError("不能更换并发副本的写入范围")
            files = _scan(path)
            added = files.keys() - original.keys()
            for name in added:
                _name(name)
            ignored = set()
            if added:
                names = ("\0".join(added) + "\0").encode()
                ignored = set(_git(self.base, "check-ignore", "-z", "--stdin", data=names).decode().split("\0"))
            for name in (files.keys() | original.keys()) - ignored:
                if files.get(name) == original.get(name) or (name == ".git/index" and name in files):
                    continue
                key = _name(name)
                if key in keys:
                    raise ValueError(f"并行分支修改了同一文件：{name}")
                if (allowed is not None and name not in allowed) or key.split("/")[-1] in (".gitignore", ".gitattributes"):
                    raise ValueError(f"文件不在允许范围内：{name}")
                keys.add(key)
                changes[name] = (path, files.get(name))
        if not changes:
            for path in consumed:
                del self._copies[path]
            return
        if any(str(parent) in keys for key in keys for parent in Path(key).parents):
            raise ValueError("文件与目录的修改范围重叠")
        # 全批通过后再替换集成副本，磁盘错误或过大补丁均不留下半次合并。
        with tempfile.TemporaryDirectory(dir=self.root) as tmp:
            new, old = Path(tmp) / "new", Path(tmp) / "old"
            shutil.copytree(self.base, new)
            for name, (source, expected) in changes.items():
                target = new / name
                if expected is None:
                    target.unlink()
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source / name, target)
                    target.chmod(0o755 if expected[0] else 0o644)
            patch = _patch(new)
            merged = _scan(new)
            if any(merged.get(name) != expected for name, (_, expected) in changes.items()):
                raise ValueError("合并期间文件发生变化")
            self.base.rename(old)
            try:
                new.rename(self.base)
            except OSError:
                old.rename(self.base)
                raise
            self._files = merged
            self._patch = patch
            # 仅保留事先声明了范围、且与本次改动没有交集的并发副本。
            def unaffected(scope):
                return scope is not None and all(
                    a != b and not a.startswith(b + "/") and not b.startswith(a + "/")
                    for a in map(_name, scope) for b in keys)

            self._copies = {p: pair for p, pair in self._copies.items()
                            if p not in consumed and unaffected(pair[1])}

    @_guard
    def restore(self, patch, allowed):
        """只在新副本重放补丁，重新检查实际路径、文件类型、独占范围和最终字节。"""
        if not patch:
            return
        if not allowed or len(patch) > _LIMIT:
            raise ValueError("断点补丁超出允许范围")
        fork = self.fork(scope=allowed)
        _git(fork, "apply", "--binary", "--whitespace=nowarn", "-", data=patch)
        self.merge([(fork, allowed)])
        shutil.rmtree(fork)
        if self.patch() != patch:
            raise ValueError("断点重放与原补丁不一致")

    @_guard
    def patch(self) -> bytes:
        self._check_base()
        return self._patch
