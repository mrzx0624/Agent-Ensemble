"""隔离工作目录。只从 Git 副本取经检查的补丁，普通目录只提供筛选后的只读文本。"""
import hashlib
import os
import re
import shutil
import stat
import subprocess
import tempfile
import threading
import unicodedata
from fnmatch import fnmatchcase
from functools import wraps
from pathlib import Path


_LIMIT = 5 * 1024 * 1024
_STATE = ".agent-ensemble"
_DENY = {".git", ".gitmodules", ".codex", ".claude", ".dsh", ".mcp.json", ".env", _STATE}


def _guard(fn):
    @wraps(fn)
    def call(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError("无法安全处理工作目录，请检查目录权限、可用空间和运行环境") from exc
    return call


def _git(cwd, *args, data=None, source=None, output=subprocess.PIPE, probe=None):
    # 仅在自建元数据中运行 Git。既不从当前目录向上发现仓库，也不从项目 PATH 加载程序。
    env = dict(PATH=os.defpath, HOME=str(cwd), GIT_CEILING_DIRECTORIES=str(Path(cwd).parent),
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ATTR_NOSYSTEM="1",
               GIT_OPTIONAL_LOCKS="0", GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1",
               GIT_TERMINAL_PROMPT="0")
    if probe:
        env.update(probe)
    cmd = ["git", "-c", "core.hooksPath=" + os.devnull, "-c", "core.fsmonitor=false",
           "-c", "core.logAllRefUpdates=false", "-c", "protocol.allow=never",
           "-c", "core.attributesFile=" + os.devnull, *args]
    # macOS 的 Git 启动器会在 TMPDIR 写入缓存，不能把缓存写进补丁来源。
    with tempfile.TemporaryDirectory(dir=cwd.parent, prefix="git-") as tmp:
        env["TMPDIR"] = tmp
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
    # 预检目录位于原项目下，必须显式枚举整个工作树，避免只检查当前子目录。
    for row in _git(tmp, "ls-files", "--stage", "-vz", "--full-name", "--", ":/", probe=env).split(b"\0")[:-1]:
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


def plain_directory(project):
    """仅看所选根；损坏的 .git、工作树指针和断开的链接都不允许降级。"""
    from projects import canonical
    root = canonical(project)
    if any(part.casefold() == ".git" for part in root.parts):
        raise ValueError("不能将 Git 元数据目录用作分析范围")
    if any(part.casefold() == _STATE for part in root.parts):
        raise ValueError("不能将任务数据目录用作项目")
    try:
        (root/".git").lstat()
    except FileNotFoundError:
        return True
    return False


_SOURCE = set("""py pyi js jsx ts tsx mjs cjs vue svelte swift m mm c h cc hh cpp hpp go rs java kt kts
                 cs fs scala rb php lua dart ex exs erl hs r sh bash zsh html htm css scss less md mdx rst""".split())
_SKIP = set("""node_modules vendor packages deps pods venv env __pycache__ target dist build out bin obj
               coverage cache deriveddata third_party site-packages logs tmp temp backups generated bower_components""".split())
_PRIVATE = re.compile(r"secret|credential|password|passwd|private|token|(?:api|access)[-_]?key|"
                      r"(?:^|[-_.])(?:keys?|config|settings|auth|env|local|id_rsa|pem)(?:[-_.]|$)")
_CREDENTIAL = re.compile(rb"""-----BEGIN [^\n]*PRIVATE KEY|(?:sk-|gh[pousr]_|github_pat_|AKIA)[\w-]{12,}|"""
                         rb"""(?:key|secret|token|password|passwd|authorization)["']?\s*[:=]\s*["']?[^\s'"]{6,}""", re.I)
_ENTRY_LIMIT, _BYTE_LIMIT, _FILE_LIMIT = 4096, 8*1024*1024, 512*1024


def _plain_snapshot(project, target=None):
    """从目录描述符采集一份有界、无链接的文本快照。只把通过筛选的文件写到私有副本。"""
    from projects import canonical
    root = canonical(project)
    remaining, budget = _ENTRY_LIMIT, _BYTE_LIMIT
    stamps, contents = {}, {}
    changed = "普通目录已变化，请重新发起"

    def stamp(info):
        return info.st_dev, info.st_ino, info.st_ctime_ns, info.st_mtime_ns, info.st_size, info.st_nlink

    def read(fd, name, info):
        nonlocal budget
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > _FILE_LIMIT:
            return None
        budget -= info.st_size
        if budget < 0:
            raise ValueError("普通目录待检查文本超过 8 MiB，请选择更小的目录")
        raw = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        with os.fdopen(raw, "rb") as stream:
            if stamp(os.fstat(raw)) != stamp(info):
                raise ValueError(changed)
            data = stream.read(info.st_size+1)
            if len(data) != info.st_size or stamp(os.fstat(raw)) != stamp(info):
                raise ValueError(changed)
        try:
            data.decode("utf-8")
        except UnicodeError:
            return None
        return None if re.search(rb"[\x00-\x08\x0b\x0e-\x1f]", data) else data

    def walk(parent, name, info, folder, depth, ignored):
        nonlocal remaining
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY, dir_fd=parent)
        try:
            if stamp(os.fstat(fd)) != stamp(info):
                raise ValueError(changed)
            stamps[folder] = stamp(info)
            entries = set()
            with os.scandir(fd) as listing:
                for entry in listing:
                    if entry.name.casefold() == _STATE:
                        continue
                    remaining -= 1
                    if remaining < 0:
                        raise ValueError("普通目录超过 4096 个条目，请选择更小的目录")
                    entries.add(entry.name)
            if any(key.casefold() == ".git" for key in entries):
                if not depth:
                    raise ValueError(changed)
                return
            # 按末段通配符保守排除，不用 ! 重新放行。无法安全理解的规则跳过整棵子树。
            for marker in entries:
                if marker.casefold() not in (".gitignore", ".ignore", ".codexignore", ".agentignore"):
                    continue
                meta = os.stat(marker, dir_fd=fd, follow_symlinks=False)
                stamps[folder/marker] = stamp(meta)
                rules = read(fd, marker, meta)
                if rules is None or len(rules) > 16384:
                    return
                for rule in rules.decode("utf-8-sig").splitlines():
                    if rule and not rule.startswith(("#", "!")):
                        if len(ignored) >= 256 or "\\" in rule or "[" in rule:
                            return
                        ignored += (rule.rstrip(" /").split("/")[-1].casefold(),)
            for child in entries:
                key = child.casefold()
                if (child.startswith(".") or not child.isprintable() or key.endswith((".git", ".min.js", ".min.css"))
                        or key in _SKIP or _PRIVATE.search(key)
                        or any(fnmatchcase(key, pattern) for pattern in ignored)):
                    continue
                path = folder/child
                try:
                    _name(path.as_posix())
                except ValueError:
                    continue
                meta = os.stat(child, dir_fd=fd, follow_symlinks=False)
                if stat.S_ISDIR(meta.st_mode):
                    if depth < 8 and meta.st_dev == info.st_dev:
                        walk(fd, child, meta, path, depth+1, ignored)
                elif key in ("readme", "readme.txt", "changelog", "contributing") or path.suffix[1:].casefold() in _SOURCE:
                    data = read(fd, child, meta)
                    if data is None or _CREDENTIAL.search(data):
                        continue
                    stamps[path] = stamp(meta)
                    contents[path] = hashlib.sha256(data).digest()
                    if target is not None:
                        dest = target/path
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        with dest.open("xb") as stream:
                            stream.write(data)
        finally:
            os.close(fd)
            if stamp(os.stat(name, dir_fd=parent, follow_symlinks=False)) != stamp(info):
                raise ValueError(changed)

    # 分段固定父路径。核验和实际打开之间即使祖先目录换成链接，也不能沿它读取文件。
    fd = None
    flags = getattr(os, "O_SEARCH", getattr(os, "O_PATH", os.O_RDONLY)) | os.O_NOFOLLOW | os.O_DIRECTORY
    try:
        for component in root.parent.parts:
            child = os.open(component, flags, dir_fd=fd)
            if fd is not None:
                os.close(fd)
            fd = child
        walk(fd, root.name, root.lstat(), Path("."), 0, ())
    finally:
        if fd is not None:
            os.close(fd)
    digest = hashlib.sha256()
    for path in sorted(contents):
        digest.update(path.as_posix().encode()+b"\0"+contents[path])
    return "plain:"+digest.hexdigest(), stamps


def _check_external(project, directory):
    # 不区分大小写的卷上，词法路径不同也可能指向同一项目。
    if any(p.samefile(project) for p in (directory, *directory.parents)):
        raise ValueError("不能通过别名把任务数据写入项目源码目录")


def baseline(project, store, *, allow_plain=False):
    """预检不改源码或原索引。Git 临时数据只落在受管目录。"""
    from projects import canonical
    if os.name != "posix":
        return "自主执行需要 macOS 或 Linux"
    try:
        project, store = canonical(project), store.absolute()
        plain = plain_directory(project)
        if plain and not allow_plain:
            return "请选择包含 .git 的仓库根目录"
        if store.is_relative_to(project):
            from stdio_mcp import database_path, project_dir
            if store != database_path(project):
                return "任务数据只能存放在项目的 .agent-ensemble 目录"
            private = project_dir(project)
        else:
            # 独立调用允许传入已有私有目录，不从全局临时目录推断位置。
            if store.is_symlink():
                return "请使用真实的任务数据目录"
            private = canonical(store if store.is_dir() else store.parent)
            _check_external(project, private)
        if plain:
            _plain_snapshot(project)
            return None
        if not shutil.which("git", path=os.defpath):
            return "请先安装 Git 2.29 或更高版本"
        with tempfile.TemporaryDirectory(dir=private, prefix="ensemble-check-") as tmp:
            _prepare(project, Path(tmp))
    except (OSError, RuntimeError, subprocess.SubprocessError, UnicodeError):
        return "预检未完成，请检查目录权限和运行环境，或稍后重试"
    except ValueError as exc:
        return str(exc)
    return None


def _scan(root, *, plain=False):
    """检查工作文件和 Git 控制文件。普通 git status 可以刷新 index。"""
    result = {}

    def walk(folder):
        for path in folder.iterdir():
            name = path.relative_to(root).as_posix()
            internal = not plain and (name == ".git" or name.startswith(".git/"))
            if not internal:
                _name(name)
            info = path.lstat()
            if stat.S_ISDIR(info.st_mode):
                if plain:
                    result[name] = None
                walk(path)
            elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError(f"不允许链接、设备或特殊文件：{name}")
            elif not name.startswith(".git/objects/") or name.startswith(".git/objects/info/"):
                digest = hashlib.sha256()
                with path.open("rb") as file:
                    for block in iter(lambda: file.read(131072), b""):
                        digest.update(block)
                result[name] = (bool(info.st_mode & stat.S_IXUSR), digest.digest())

    if root.is_symlink() or (not plain and ((root / ".git").is_symlink() or not (root / ".git").is_dir())):
        raise ValueError("隔离目录或 Git 元数据异常")
    walk(root)
    return result


def _patch(repo):
    _git(repo, "add", "-A")
    with tempfile.TemporaryFile(dir=repo.parent) as output:
        _git(repo, "diff", "--cached", "--no-ext-diff", "--no-textconv", "--binary", "HEAD", "--", output=output)
        if output.tell() > _LIMIT:
            raise ValueError("补丁超过 5 MiB，请拆分任务")
        output.seek(0)
        return output.read()


class Workspace:
    @_guard
    def __init__(self, project: Path, root: Path, *, allow_plain=False):
        from projects import canonical, root_key
        self.project, self.root = canonical(project), canonical(root)
        self._roots = {path: root_key(path) for path in (self.project, self.root)}
        plain = plain_directory(self.project)
        if self.root.is_relative_to(self.project):
            from stdio_mcp import project_dir
            if (self.root.parent != self.project/_STATE or not re.fullmatch(r"ensemble-run-[a-zA-Z0-9_-]+", self.root.name)
                    or project_dir(self.project) != self.root.parent):
                raise ValueError("隔离副本只能位于项目的专用运行目录")
            self._roots[self.root.parent] = root_key(self.root.parent)
        else:
            _check_external(self.project, self.root)
        self.base = Path(tempfile.mkdtemp(dir=self.root, prefix="base-"))
        self.plain = allow_plain and plain
        if self.plain:
            self.head, self._source = _plain_snapshot(self.project, self.base)
        else:
            self.head = _prepare(self.project, self.base, checkout=True)
        self._files = _scan(self.base, plain=self.plain)
        self._copies = {}
        self._merge_lock = threading.Lock()
        self._snapshots = {}
        self.restartable = False
        self._patch = b""

    @_guard
    def check(self):
        self._check_base()
        if self.plain:
            if _plain_snapshot(self.project) != (self.head, self._source):
                raise ValueError("普通目录已变化，请重新发起")
            return
        if _head(self.project) != self.head:
            raise ValueError("原项目 HEAD 已变化")
        _status(self.project, self.base)

    def _check_roots(self):
        from projects import root_key
        for path, expected in self._roots.items():
            root_key(path, expected)
        if self.root.is_relative_to(self.project):
            from stdio_mcp import database_path
            database_path(self.project)  # 同时核对受管目录权限、忽略规则与链接。

    def _check_base(self):
        self._check_roots()
        if _scan(self.base, plain=self.plain) != self._files:
            raise ValueError("集成副本在合并之外被修改")

    @_guard
    def fork(self, *, scope=None) -> Path:
        self._check_base()
        if scope is not None:
            scope = tuple(scope)
            if self.plain and scope:
                raise ValueError("普通目录只支持只读分析")
            for name in scope:
                _name(name)
        path = Path(tempfile.mkdtemp(dir=self.root, prefix="session-"))
        shutil.copytree(self.base, path, dirs_exist_ok=True)
        # 文件指纹只在合入后整体替换。并发副本共用创建时的快照，防止回写其他步骤的旧文件。
        self._copies[path] = self._files, scope
        return path

    @_guard
    def restart(self, path):
        """重新创建同一隔离目录，保留最初分配的文件范围与当时的基线。"""
        with self._merge_lock:
            self._check_roots()
            if path not in self._copies:
                raise ValueError("执行副本基线已失效")
            original, _ = self._copies[path]
            source = self.base if original is self._files else self._snapshots.get(id(original))
            if source is None or _scan(source, plain=self.plain) != original:
                raise ValueError("无法还原原步骤的基线")
            shutil.rmtree(path)
            shutil.copytree(source, path)

    @_guard
    def merge(self, items):
        with self._merge_lock:
            self._merge(items)
            if self._snapshots:
                live = {id(files) for p, (files, _) in self._copies.items() if p.exists()}
                for expired in self._snapshots.keys() - live:
                    shutil.rmtree(self._snapshots.pop(expired))

    def _merge(self, items):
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
            files = _scan(path, plain=self.plain)
            if self.plain:
                if allowed is None or allowed or files != original:
                    raise ValueError("普通目录只支持只读分析，不允许更改副本")
                continue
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
            previous = self._files
            self._files = merged
            self._patch = patch
            # 仅保留事先声明了范围、且与本次改动没有交集的并发副本。
            def unaffected(scope):
                return scope is not None and all(
                    a != b and not a.startswith(b + "/") and not b.startswith(a + "/")
                    for a in map(_name, scope) for b in keys)

            self._copies = {p: pair for p, pair in self._copies.items()
                            if p not in consumed and unaffected(pair[1])}
            # 只有并发分支仍在用旧基线才将它移出临时目录。无需为每次调用额外复制。
            if self.restartable and any(files is previous for files, _ in self._copies.values()):
                self._snapshots[id(previous)] = old.rename(self.root/f"snapshot-{id(previous)}")

    @_guard
    def restore(self, patch, allowed):
        """只在新副本重放补丁，重新检查实际路径、文件类型、独占范围和最终字节。"""
        if self.plain and (patch or allowed):
            raise ValueError("普通目录不允许重放补丁")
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
