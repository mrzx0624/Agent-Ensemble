"""隔离工作目录，只从执行副本取经检查的文件，绝不在其中运行 Git。"""
import hashlib
import os
import re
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


def _git(cwd, *args, data=None, source=None, output=subprocess.PIPE, probe=None):
    # 仅在自建元数据中运行 Git。既不从当前目录向上发现仓库，也不从项目 PATH 加载程序。
    env = dict(PATH=os.defpath, HOME=str(cwd), GIT_CEILING_DIRECTORIES=str(Path(cwd).parent),
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ATTR_NOSYSTEM="1",
               GIT_OPTIONAL_LOCKS="0", GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1",
               GIT_TERMINAL_PROMPT="0", TMPDIR=tempfile.gettempdir())
    if probe:
        env.update(probe)
    cmd = ["git", "-c", "core.hooksPath=" + os.devnull, "-c", "core.fsmonitor=false",
           "-c", "core.logAllRefUpdates=false", "-c", "protocol.allow=never",
           "-c", "core.attributesFile=" + os.devnull, *args]
    proc = subprocess.run(cmd, cwd=cwd, env=env, input=data, stdin=source, stdout=output,
                          stderr=subprocess.DEVNULL, timeout=90 if probe is None else 10)
    if proc.returncode and not (args[0] == "check-ignore" and proc.returncode == 1):
        raise ValueError(f"Git {args[0]} 失败，请检查仓库、提交或隔离目录")
    return proc.stdout


@_guard
def empty_repository():
    """先在私有临时目录生成可执行基线，Git 不接触所选父目录或其中的配置。"""
    with tempfile.TemporaryDirectory(prefix="ensemble-init-") as tmp:
        root = Path(tmp)
        _git(root, "init", "-q", "--template=", "--initial-branch=main")
        _git(root, "-c", "user.name=Agent Ensemble", "-c", "user.email=agent-ensemble@example.invalid",
             "commit", "--allow-empty", "-qm", "初始化项目")
        return {p.relative_to(root): None if p.is_dir() else p.read_bytes() for p in sorted(root.rglob("*"))}


def _name(name):
    if not isinstance(name, str) or not name or any(ord(c) < 32 or c in ":\\" for c in name):
        raise ValueError("仅接受项目内的相对文件名")
    key = unicodedata.normalize("NFC", name).casefold()
    for part in key.split("/"):
        if not part or part.rstrip(" .") != part or part in _DENY or part.startswith("git~"):
            raise ValueError(f"受保护的配置或无效路径：{name}")
    return key


def _regular(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("项目不能包含软链接、硬链接或特殊文件")


def _directory(path):
    if not stat.S_ISDIR(path.lstat().st_mode):
        raise ValueError("不允许外置 Git 目录或软链接")


def _head(project):
    """只接受选中目录内的常规仓库。手动读取当前分支，避免解析本地 config 和 include。"""
    meta = project / ".git"
    if project.resolve(strict=True) != project:
        raise ValueError("请选择包含 .git 的仓库根目录")
    _directory(meta)
    _regular(meta/"HEAD")
    head = (meta/"HEAD").read_bytes().strip()
    if head.startswith(b"ref: "):
        ref = head[5:]
        parts = ref.decode().split("/")
        if parts[:2] != ["refs", "heads"] or len(parts) < 3 or any(
                not part or part.startswith(".") or "\\" in part for part in parts):
            raise ValueError("不支持该分支引用")
        try:
            path = meta
            for part in parts[:-1]:
                path /= part
                _directory(path)
            path /= parts[-1]
            _regular(path)
            head = path.read_bytes().strip()
        except FileNotFoundError:
            packed = meta / "packed-refs"
            _regular(packed)
            with packed.open("rb") as stream:
                head = next((line.partition(b" ")[0] for line in stream
                             if line.rstrip(b"\n").partition(b" ")[2] == ref), b"")
    if not re.fullmatch(rb"[0-9a-f]{40}(?:[0-9a-f]{24})?", head):
        raise ValueError("请确认仓库已有至少一次提交")
    return head.decode("ascii")


def _objects(folder):
    _directory(folder)
    # 对象可能位于松散目录或 pack。禁止借用其他仓库的对象和跨项目链接。
    with os.scandir(folder) as entries:
        for entry in entries:
            if entry.name.casefold() in ("alternates", "http-alternates"):
                raise ValueError("不允许外置 Git 对象目录")
            if entry.is_dir(follow_symlinks=False):
                _objects(Path(entry.path))
            else:
                _regular(Path(entry.path))


def _status(project, tmp, *, initial=False):
    meta = project / ".git"
    _regular(meta/"index")
    exclude = meta/"info/exclude"
    for path, check in [(meta/"info", _directory), (exclude, _regular)]:
        try:
            check(path)
        except FileNotFoundError:
            exclude = Path(os.devnull)
            break
    env = dict(GIT_DIR=str(tmp/".git"), GIT_INDEX_FILE=str(meta/"index"), GIT_WORK_TREE=str(project))
    if initial:
        _objects(meta/"objects")
        env["GIT_OBJECT_DIRECTORY"] = str(meta/"objects")
    checked = set()
    for row in _git(tmp, "ls-files", "--stage", "-vz", probe=env).split(b"\0")[:-1]:
        if not row.startswith(b"H "):
            raise ValueError("请使用完整索引，先处理冲突、稀疏检出或跳过检查的文件")
        if not row.startswith((b"H 100644 ", b"H 100755 ")):
            raise ValueError("项目含软链接或子模块，请改用手动协作")
        name = row.split(b"\t", 1)[1].decode()
        try:
            _name(name)
        except ValueError:
            raise ValueError("项目含受保护的配置或不支持的路径，请改用手动协作") from None
        parent = project
        for part in name.split("/")[:-1]:
            parent /= part
            if parent not in checked:
                _directory(parent)
                checked.add(parent)
        try:
            _regular(project/name)
        except FileNotFoundError:
            raise ValueError("需要干净的项目，请先处理删除改动") from None
    if _git(tmp, "-c", "core.excludesFile="+str(exclude), "status", "--porcelain",
            "-z", "--untracked-files=normal", "--ignore-submodules=dirty", probe=env):
        raise ValueError("需要干净的项目，请先处理暂存、未暂存或未跟踪的改动")
    return env


def _prepare(project, tmp, *, checkout=False):
    head = _head(project)
    _git(tmp, "init", "-q", "--template=", "--object-format="+("sha256" if len(head)==64 else "sha1"))
    for item in ("HEAD", "shallow"):
        (tmp/".git"/item).write_text(head+"\n", encoding="ascii")
    env = _status(project, tmp, initial=True)
    if checkout:
        # 仅打包当前提交。源仓库不作为 Git 工作目录或 fetch 远端，副本不保留源路径。
        with tempfile.TemporaryFile(dir=tmp) as pack:
            _git(tmp, "pack-objects", "--stdout", "--revs", data=(head+"\n").encode(),
                 output=pack, probe={"GIT_OBJECT_DIRECTORY": env["GIT_OBJECT_DIRECTORY"]})
            pack.seek(0)
            _git(tmp, "index-pack", "--stdin", source=pack)
        for row in _git(tmp, "ls-tree", "-rz", head).split(b"\0")[:-1]:
            info, name = row.split(b"\t", 1)
            if info.split()[0] not in (b"100644", b"100755"):
                raise ValueError("项目不能包含软链接或子模块")
            _name(name.decode())
        _git(tmp, "read-tree", "--reset", "-u", "HEAD")
    return head


def baseline(project, store):
    """只读预检。仅向外返回固定提示，避免泄露文件名和命令输出。"""
    if os.name != "posix":
        return "自主执行需要 macOS 或 Linux"
    if not shutil.which("git", path=os.defpath):
        return "请先安装 Git 2.29 或更高版本"
    try:
        if not (project / ".git").is_symlink() and not (project / ".git").exists():
            return "请选择包含 .git 的仓库根目录"
        if store.resolve().is_relative_to(project):
            return "请将任务数据目录设在项目之外"
        if Path(tempfile.gettempdir()).resolve().is_relative_to(project):
            return "请将临时目录设在项目之外"
        with tempfile.TemporaryDirectory(prefix="ensemble-check-") as tmp:
            _prepare(project, Path(tmp))
    except (OSError, RuntimeError, subprocess.SubprocessError, UnicodeError):
        return "预检未完成，请检查 Git 版本、仓库权限或稍后重试"
    except ValueError as exc:
        return str(exc)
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
        if self.project != project.absolute():
            raise ValueError("请选择项目真实目录，不要通过软链接进入")
        if self.root.is_relative_to(self.project):
            raise ValueError("隔离目录必须在项目之外")
        self.base = Path(tempfile.mkdtemp(dir=self.root, prefix="base-"))
        self.head = _prepare(self.project, self.base, checkout=True)
        self._files = _scan(self.base)
        self._copies = {}
        self._patch = b""

    @_guard
    def check(self):
        self._check_base()
        if _head(self.project) != self.head:
            raise ValueError("原项目 HEAD 已变化")
        _status(self.project, self.base)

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
