"""只读已选客户端的本地项目索引。项目名称和目录不进入任务库。"""
from contextlib import closing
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
            yield from db.execute("""SELECT p.name, r.path FROM projects p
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
                    yield value.get("name"), path
    elif isinstance(state.get("electron-saved-workspace-roots"), list):
        for path in state["electron-saved-workspace-roots"]:
            yield None, path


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
        yield name.strip(), path


def catalog(agent, home=None):
    reader = {"codex": codex_projects, "dsh": dsh_projects}.get(agent)
    if not reader:
        raise ValueError("请选择 Codex 或 DSH 项目来源")
    projects, seen, skipped = [], set(), 0
    for name, path in reader(home or Path.home()):
        if not isinstance(path, str) or not path.isprintable() or not Path(path).is_absolute():
            skipped += 1
            continue
        try:
            folder = Path(path).resolve(strict=True)
            if not folder.is_dir() or not str(folder).isprintable():
                skipped += 1
                continue
        except (OSError, ValueError, RuntimeError):
            skipped += 1
            continue
        label = name.strip() if isinstance(name, str) and name.isprintable() else ""
        label = label[:128] or folder.name or str(folder)
        # 同一目录可同时属于多组项目，保留各组入口，按真实目录复用任务库。
        if (label, folder) in seen:
            continue
        seen.add((label, folder))
        projects.append(dict(name=label, path=str(folder)))
        if len(projects) == 200:
            break
    return dict(agent=agent, projects=projects, skipped=skipped)


def select_project(data):
    choices = data["projects"]
    if not choices:
        raise ValueError("没有可打开的本地项目，请用 --project 指定目录")
    for i, item in enumerate(choices, 1):
        print(f"{i:>3}  {item['name']}  ·  {item['path']}", file=sys.stderr)
    print("选择项目编号，回车取消：", end="", file=sys.stderr, flush=True)
    selected = sys.stdin.readline().strip()
    if not selected:
        return None
    if not re.fullmatch(r"[1-9][0-9]{0,2}", selected) or int(selected) > len(choices):
        raise ValueError("项目编号无效，未打开项目")
    path = Path(choices[int(selected)-1]["path"])
    if path.resolve(strict=True) != path or not path.is_dir():
        raise ValueError("目录已发生变化，请刷新项目列表")
    return path
