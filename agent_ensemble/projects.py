"""只读已选客户端的本地项目索引。新建本机目录不修改客户端索引。"""
from contextlib import ExitStack, closing
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import sys


def _index(path, limit=8*1024*1024):
    def read_only(name, flags):
        return os.open(name, flags | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0))

    if path.is_symlink() or not path.is_file():
        return {}
    with open(path, "rb", opener=read_only) as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            return {}
        data = stream.read(limit+1)
    if len(data) > limit:
        return {}
    try:
        result = json.loads(data)
    except (ValueError, RecursionError):
        return {}
    return result if isinstance(result, dict) else {}


def codex_projects(home):
    root = Path(os.environ.get("CODEX_HOME") or home/".codex").expanduser()
    # 当前桌面端以有序项目、项目根目录两张表为准，不能与旧缓存合并，否则会恢复已移除的项目。
    candidates = [(int(match[1]), p) for p in root.glob("state_*.sqlite")
                  if (match := re.fullmatch(r"state_([0-9]+)\.sqlite", p.name)) and not p.is_symlink() and p.is_file()]
    for _, db_path in sorted(candidates, reverse=True):
        uri = db_path.resolve().as_uri()+"?mode=ro"
        if not Path(str(db_path)+"-wal").exists():
            uri += "&immutable=1"
        with closing(sqlite3.connect(uri, uri=True, timeout=1)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            if db.execute("""SELECT count(*) FROM sqlite_master WHERE type='table'
                             AND name IN ('projects','project_roots')""").fetchone()[0] != 2:
                continue
            yield from db.execute("""SELECT p.id, p.name, r.path FROM projects p
                                     JOIN project_roots r ON p.id=r.project_id
                                     ORDER BY p.position, r.position LIMIT 1000""")
            return
    state = _index(root/".codex-global-state.json")
    projects = state.get("local-projects")
    if isinstance(projects, dict):
        order = state.get("project-order")
        ids = [i for i in order if isinstance(i, str)] if isinstance(order, list) else []
        for key in dict.fromkeys(ids+list(projects)):
            value = projects.get(key)
            if isinstance(value, dict) and isinstance(value.get("rootPaths"), list):
                for path in value["rootPaths"]:
                    yield key, value.get("name"), path
    elif isinstance(state.get("electron-saved-workspace-roots"), list):
        for path in state["electron-saved-workspace-roots"]:
            yield path, None, path


def dsh_projects(home: Path):
    """只读 DSH 的工作区索引，按客户端列出的顺序返回项目，不解析会话。"""
    store = home / ".dsh" / "storages"
    if store.parent.is_symlink() or store.is_symlink():
        return
    try:
        data = _index(store/"workspace.json", 2*1024*1024)
        ids = data["global"]["workspaceIds"]
        rows = data["tables"]["workspaces"]
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        return
    if not isinstance(ids, list) or not isinstance(rows, dict):
        return
    for key in ids:
        row = rows.get(key) if isinstance(key, str) else None
        if not isinstance(row, dict):
            continue
        path = row.get("path")
        if not isinstance(path, str) or not path.isprintable() or not Path(path).is_absolute():
            continue
        name = row.get("title")
        if not isinstance(name, str) or not name.isprintable() or not name.strip():
            name = Path(path).name
        yield key, name.strip(), path


def _id(*fields):
    return hashlib.sha256(json.dumps(fields, separators=(",", ":")).encode()).hexdigest()[:24]


def project_path(path):
    """只规范系统路径别名。即使项目已经移走，也能找到原服务。"""
    path = Path(path).absolute()
    if sys.platform == "darwin" and path.parts[1:2] in (("tmp",), ("var",), ("etc",)):
        path = Path("/private", *path.parts[1:])
    if ".." in path.parts or path.parent == path or not str(path).isprintable():
        raise ValueError("无效的项目目录")
    return path


def canonical(path):
    """项目边界必须是明确的真实目录，不能跟随目录替换后的链接。"""
    path = project_path(path)
    for parent in (*reversed(path.parents), path):
        if not stat.S_ISDIR(parent.lstat().st_mode):
            raise ValueError("项目目录不可用或含软链接，请重新选择真实目录")
    return path


def root_key(path, expected=None):
    path = canonical(path)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode):
        raise ValueError("项目目录已被替换")
    key = _id(str(path), info.st_dev, info.st_ino, getattr(info, "st_birthtime", None))
    if expected is not None and key != expected:
        raise ValueError("项目目录身份已变化，请刷新并重新选择")
    return key


def creation_parent(path, expected=None):
    if not path or not Path(path).is_absolute():
        raise ValueError("请用 --project 明确指定父目录的绝对路径")
    parent = project_path(path)
    if any(part.casefold() == ".git" for part in parent.parts):
        raise ValueError("不能在 .git 目录中创建项目")
    return parent, root_key(parent, expected)


def _undo_creation(parent, name, info):
    # 回退只移除本次独占创建且身份未变的条目。目录非空时保留，不递归删除。
    try:
        if os.path.samestat(os.stat(name, dir_fd=parent, follow_symlinks=False), info):
            remove = os.rmdir if stat.S_ISDIR(info.st_mode) else os.unlink
            remove(name, dir_fd=parent)
    except OSError:
        pass


def create_project(parent, name, key, *, directory_only=False):
    """只在所选父目录内独占新建一个子目录，不初始化已有目录。"""
    from stdio_mcp import database_path
    if os.name != "posix":
        raise ValueError("创建项目需要 macOS 或 Linux")
    if (not isinstance(name, str) or not name or name.strip() != name or not name.isprintable()
            or name.startswith(".") or name.endswith(".") or any(c in name for c in "/\\:")):
        raise ValueError("请输入单个可见目录名，不能包含路径分隔符、冒号、首尾空格或首尾句点")
    if len(name.encode()) > 255:
        raise ValueError("目录名过长，请缩短到 255 个 UTF-8 字节以内")
    parent, key = creation_parent(parent, key)
    project = parent/name
    # 任务库按路径定位。原目录已移走也不能把其交接记录直接交给同名新项目。
    store = database_path(project)
    if os.path.lexists(store) or os.path.lexists(store.with_suffix(".service.json")):
        raise ValueError("这个路径已有任务记录或后台，请更换名称或直接打开已有目录")
    if store.is_relative_to(project):
        raise ValueError("请将任务数据目录设在项目之外")
    with ExitStack() as handles, ExitStack() as rollback:
        def open_dir(path, fd=None):
            result = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            handles.callback(os.close, result)
            return result

        def make_dir(fd, child):
            os.mkdir(child, mode=0o700, dir_fd=fd)
            info = os.stat(child, dir_fd=fd, follow_symlinks=False)
            if not stat.S_ISDIR(info.st_mode):
                raise ValueError("新建目录已被替换")
            rollback.callback(_undo_creation, fd, child, info)
            result = open_dir(child, fd)
            if not os.path.samestat(info, os.fstat(result)):
                raise ValueError("新建目录已被替换")
            return result

        base = open_dir(parent)
        root_key(parent, key)
        if not os.path.samestat(os.fstat(base), parent.lstat()):
            raise ValueError("父目录已变化，请重新选择")
        try:
            root = make_dir(base, name)
        except FileExistsError:
            raise ValueError("该名称已存在，请更换名称或直接打开已有目录") from None
        from workspace import empty_repository
        dirs = {Path("."): root}
        seed = {} if directory_only else empty_repository()
        for path, content in seed.items():
            fd = dirs[path.parent]
            if content is None:
                dirs[path] = make_dir(fd, path.name)
            else:
                target = os.open(path.name, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=fd)
                with os.fdopen(target, "wb") as stream:
                    rollback.callback(_undo_creation, fd, path.name, os.fstat(target))
                    stream.write(content)
        child_key = root_key(project)
        if not os.path.samestat(os.fstat(root), project.lstat()):
            raise ValueError("新建目录已变化，请重新选择")
        rollback.pop_all()
        return dict(project=str(project), root_key=child_key, initialized=not directory_only)


def catalog(agent, home=None):
    reader = {"codex": codex_projects, "dsh": dsh_projects}.get(agent)
    if not reader:
        raise ValueError("请选择 Codex 或 DSH 项目来源")
    groups, seen, skipped = {}, set(), 0
    for source_id, name, path in reader(home or Path.home()):
        if (type(source_id) not in (str, int) or not str(source_id).strip() or
                not isinstance(path, str) or not path.isprintable() or not Path(path).is_absolute()
                or ".." in Path(path).parts or Path(path).parent == Path(path)):
            skipped += 1
            continue
        ident = _id(agent, source_id)
        folder = Path(path)
        try:
            folder = canonical(folder)
            key = root_key(folder)
        except (OSError, ValueError, RuntimeError):
            # 只呈现索引内的原始路径。不能因为一个链接就把它的目标加入授权范围。
            key = ""
        if (ident, folder) in seen:
            continue
        if len(seen) >= 1000 or (len(groups) >= 200 and ident not in groups):
            skipped += 1
            continue
        seen.add((ident, folder))
        label = name.strip() if isinstance(name, str) and name.isprintable() else ""
        group = groups.setdefault(ident, dict(id=ident, name=label[:128] or folder.name, roots=[]))
        group["roots"].append(dict(path=str(folder), key=key, available=bool(key)))
    for group in groups.values():
        group["stamp"] = _id(group["id"], group["roots"])
    return dict(agent=agent, projects=list(groups.values()), skipped=skipped)


def checked_project(data, ident, stamp):
    project = next((p for p in data["projects"] if p["id"] == ident), None)
    if not project or not stamp or project["stamp"] != stamp:
        raise ValueError("项目目录列表已变化，请刷新并重新选择")
    return project


def _overview(root):
    from stdio_mcp import database_path
    from workflow import visible_tasks, has_table, run_status
    tasks, counts, usage = [], {}, dict(known_tokens=0, unknown=0, passed=0, failed=0)
    result = dict(root, tasks=tasks, counts=counts, usage=usage)
    if not root["available"]:
        return result
    try:
        folder = Path(root["path"])
        root_key(folder, root["key"])
        store = database_path(folder)
        if store.is_symlink():
            raise ValueError
        if not store.exists():
            return result
        with closing(sqlite3.connect(store.absolute().as_uri()+"?mode=ro", uri=True, timeout=1)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("BEGIN")
            for (raw,) in visible_tasks(db, newest=True):
                task = json.loads(raw)
                state = task.get("control") or run_status(task).get("interruption") or task["state"]
                counts[state] = counts.get(state, 0)+1
                if len(tasks) < 50:
                    tasks.append(dict(id=task["id"], title=task["title"], state=state))
            if has_table(db, "practice_samples"):
                values = db.execute("""SELECT COALESCE(SUM(tokens),0),COUNT(*)-COUNT(tokens),
                                    COUNT(CASE outcome WHEN 'pass' THEN 1 END),
                                    COUNT(CASE outcome WHEN 'fail' THEN 1 END) FROM practice_samples""").fetchone()
                usage.update(zip(usage, values))
    except (sqlite3.Error, OSError, ValueError, TypeError, KeyError, RecursionError):
        return dict(root, tasks=[], counts={}, error="无法核对目录或任务记录，请刷新")
    return result


def inspect_project(project, goal="", linked=None):
    """只读目录任务库。跨来源关联限于两个项目已共同登记的真实目录。"""
    roots = [_overview(root) for root in project["roots"]]
    totals, usage, matches = {}, {}, []
    for root in roots:
        for k, v in root["counts"].items():
            totals[k] = totals.get(k, 0) + v
        for k, v in root.get("usage", {}).items():
            usage[k] = usage.get(k, 0) + v
        if root["available"] and goal and re.search(r"(?<![a-z0-9_.-])"+re.escape(
                Path(root["path"]).name.casefold())+r"(?![a-z0-9_.-])", goal.casefold()):
            matches.append(root["key"])
    data = dict(project, roots=roots, counts=totals, usage=usage)
    if goal:
        valid = [r["key"] for r in roots if r["available"]]
        data["suggested"] = matches or (valid if len(valid) == 1 else [])
    if linked:
        keys = {r["key"] for r in linked["roots"] if r["available"]}
        shared = [r["key"] for r in roots if r["available"] and r["key"] in keys]
        if not shared:
            raise ValueError("两项目没有相同的真实目录，不能关联")
        data["linked"] = dict(id=linked["id"], name=linked["name"], shared=shared)
    return data


def _select(rows, prompt):
    print(prompt+"，回车取消：", end="", file=sys.stderr, flush=True)
    answer = sys.stdin.readline().strip()
    if not answer:
        return None
    if not re.fullmatch(r"[1-9][0-9]{0,3}", answer) or int(answer) > len(rows):
        raise ValueError("编号无效，未打开项目")
    return rows[int(answer)-1]


def select_project(data):
    choices = data["projects"]
    if not choices:
        raise ValueError("没有本地项目，请用 --project 指定目录")
    for i, item in enumerate(choices, 1):
        roots = item["roots"]
        hint = roots[0]["path"] if len(roots) == 1 else f"{len(roots)} 个目录"
        print(f"{i:>3}  {item['name']}  ·  {hint}  ·  {item['id'][:8]}", file=sys.stderr)
    project = _select(choices, "选择项目编号")
    if not project:
        return None
    roots = project["roots"]
    if len(roots) > 1:
        for i, root in enumerate(roots, 1):
            print(f"{i:>3}  {root['path']}"+("" if root["available"] else "（不可用）"), file=sys.stderr)
        root = _select(roots, "只打开哪个目录")
        if not root:
            return None
    else:
        root = roots[0]
    if not root["available"]:
        raise ValueError("目录失效，请在来源客户端重新定位项目")
    checked_project(catalog(data["agent"]), project["id"], project["stamp"])
    root_key(root["path"], root["key"])
    return root
