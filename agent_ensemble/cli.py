#!/usr/bin/env python3
"""在终端和多个 MCP 客户端之间共享任务、交接和复核记录。"""
import argparse
import json
import os
from pathlib import Path
import shlex
import sqlite3
import sys
import zipfile

sys.dont_write_bytecode = True
import adapters
from stdio_mcp import control_path, database_path, project_dir, serve_project
from projects import canonical, project_path, root_key
from workflow import Board, SERVER_ID, TITLE, TOOL_PREFIX, TOOLS

ENTRY = Path(sys.argv[0]).resolve()
SOURCE = Path(__file__).resolve().parent
PAGE = "万籁有声.html"
SKILL = ".agents/skills/agent-ensemble/SKILL.md"


def asset(name):
    if zipfile.is_zipfile(ENTRY):
        with zipfile.ZipFile(ENTRY) as archive:
            return archive.read(name).decode("utf-8")
    return (SOURCE.parent / name).read_text(encoding="utf-8")


def pack(target, *, mcp_only=False):
    if not SOURCE.is_dir():
        raise ValueError("请在源码目录打包")
    # 轻量包直接使用同一套协议、状态机和权限检查，不打入执行器或 Web 资源。
    files = {"__main__.py": SOURCE/("stdio_mcp.py" if mcp_only else "cli.py")}
    modules = ["workflow.py", "progress.py", "projects.py"]
    assets = [SKILL, "LICENSE"]
    if not mcp_only:
        modules += ["stdio_mcp.py", "adapters.py", "service.py", "runner.py", "workspace.py", "practice.py", "scheduler.py",
                    "benchmark.py", "updates.py", "inference.py", "process_scope.py", "codex_auth.py", "conversations.py",
                    "forecast.py"]
        assets += [PAGE, "Agent开发工作流.md", "万籁有声.svg", "agent_ensemble/console.html", "agent_ensemble/console.js",
                   "agent_ensemble/topology.js"]
    files.update((name, SOURCE/name) for name in modules)
    files.update((name, SOURCE.parent/name) for name in assets)
    contents = {name: path.read_bytes() for name, path in files.items()}
    with zipfile.ZipFile(target, "x") as archive:
        for name, data in contents.items():
            # 固定 ZIP 条目的时间和权限，检出时间不会改变构建结果。
            entry = zipfile.ZipInfo(name)
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, data, zipfile.ZIP_DEFLATED, compresslevel=9)


def config(project, client):
    args = ["-B", str(ENTRY), "--project", str(project), "mcp", "--root-key", root_key(project),
            "--state-dir", str(database_path(project).parent.resolve())]
    server = dict(command=sys.executable, args=args)
    if client == "codex":
        return shlex.join(["codex", "mcp", "add", SERVER_ID, "--", sys.executable, *args])
    if client == "dsh":
        return [{"insert": [dict(id="mcp-"+SERVER_ID, name="@deepseek-ai/dsh-mcp-client",
                                 config=dict(serverName=SERVER_ID, transport="stdio", **server))]}]
    return {"mcpServers": {SERVER_ID: server}}


def cli():
    p = argparse.ArgumentParser(description=f"{TITLE}\n{__doc__}",
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--project", type=Path, help="绑定项目目录，默认为当前目录")
    commands = p.add_subparsers(dest="cmd", required=True)
    new = commands.add_parser("new", help="在 --project 指定的父目录下新建本地项目，默认初始化 Git 空提交")
    new.add_argument("name", nargs="?", help="新目录名称，只能为单层目录")
    new.add_argument("--directory-only", action="store_true", help="仅创建空目录，不初始化 Git")
    new.add_argument("--open", action="store_true", help="创建成功后启动新目录的本机控制台")
    new.add_argument("--check-parent", action="store_true", help="仅核对父目录身份，不创建目录")
    new.add_argument("--root-key", help="父目录身份，防止选定后被替换")
    projects = commands.add_parser("projects", help="只读列出手选 Agent 的本地项目目录")
    projects.add_argument("--agent", required=True, choices=["codex", "dsh"], help="项目来源，不会连接模型")
    projects.add_argument("--open", action="store_true", help="按编号选择一个已有项目，启动或复用本机控制台")
    projects.add_argument("--inspect", metavar="ID", help="只读汇总一个项目的目录、任务与用量")
    projects.add_argument("--stamp", help="与项目列表中的目录快照一致才继续")
    projects.add_argument("--goal", help="按目标中的目录名建议工作范围，不授予权限")
    projects.add_argument("--link", nargs=3, metavar=("AGENT", "ID", "STAMP"),
                          help="在本次概览中关联另一来源的相同目录，不增加授权")
    import runner
    runner.options(commands.add_parser("run", help="显式在独立 Git 副本中调度本机 Agent，会调用模型"))
    group = commands.add_parser("collaborate", help="仅在明确指定的项目目录内分步执行并独立复核")
    runner.options(group)
    group.add_argument("--source", choices=("codex", "dsh"), required=True, help="项目来源，执行客户端仍需 --agent")
    group.add_argument("--workspace", required=True, help="项目 ID")
    group.add_argument("--stamp", required=True, help="已核对的目录快照")
    group.add_argument("--scope", action="append", required=True, metavar="KEY[=目标]", help="按顺序明确纳入一个目录，可重复")
    doctor = commands.add_parser("doctor", help="检查项目基线与客户端环境，不登录或调用模型")
    doctor.add_argument("--root-key", help="仅检查已核对的项目目录")
    doctor.add_argument("--agent", choices=["codex", "dsh"], help="仅检查手选的客户端")
    commands.add_parser("queue", help="同一状态目录下的调用名额和各优先级排队数")
    commands.add_parser("insights", help="本项目按分工统计的验收、用量、方法试用与回退记录")
    commands.add_parser("benchmark", help="按同类已验收任务比较质量与用量，不调用模型").add_argument(
        "--window", type=int, default=5, help="每组的任务数，默认 5")
    archive = commands.add_parser("archive", help="列出归档，或按顶层任务编号归档已验收任务树")
    archive.add_argument("id", nargs="?", type=int)
    archive.add_argument("--restore", action="store_true", help="按顶层任务编号恢复整组任务")
    import updates
    updates.options(commands.add_parser("update", help="单文件包离线增量更新"))
    for name, hint in [("start", "启动或复用项目后台"), ("serve", "前台运行实时控制台")]:
        srv = commands.add_parser(name, help=hint)
        srv.add_argument("--root-key", help="校验已选目录的身份")
        srv.add_argument("--port", type=int, default=0, help="本机端口，默认自动选择")
    commands.add_parser("status", help="查看后台状态及私有控制台链接")
    commands.add_parser("stop", help="停止本项目后台").add_argument("--instance", help="只停止指定实例")
    mcp = commands.add_parser("mcp", help="启动 stdio MCP 服务")
    mcp.add_argument("--root-key", help="仅连接已核对过的真实目录")
    mcp.add_argument("--state-dir", type=Path, help="兼容旧配置，仅接受当前项目内的 .agent-ensemble 目录")
    commands.add_parser("skill", help="输出内置协作技能")
    commands.add_parser("ui", help="输出离线工作台 HTML")
    commands.add_parser("guide", help="输出操作手册")
    package = commands.add_parser("pack", help="从源码打包")
    package.add_argument("path", type=Path)
    package.add_argument("--mcp-only", action="store_true", help="仅打包 MCP 工具，不含控制台和自主执行")
    commands.add_parser("config", help="输出客户端配置，不改设置").add_argument(
        "client", choices=["codex", "dsh", "generic"])
    for name, hint in [("create", "创建任务"), ("step", "推进任务")]:
        commands.add_parser(name, help=hint+"，JSON 参数或 - 从 stdin 读").add_argument("data")
    recovery = commands.add_parser("recover", help="执行会话失联时，由统筹确认停写和收权后解除占用")
    recovery.add_argument("data", help="同 step，action 为 release，note 填证据")
    recovery.add_argument("--confirmed-stopped", required=True, action="store_true")
    for name, hint in [("list", "列任务或按 ID 看详情"), ("export", "导出交接 JSON"), ("report", "输出会话快照 HTML")]:
        cmd = commands.add_parser(name, help=hint)
        cmd.add_argument("id", type=int, nargs="?" if name == "list" else None)
        if name == "list":
            cmd.add_argument("--after", type=int)
    cmd = commands.add_parser("ask", help="显式调用模型，标准输入为咨询内容，使用只读模式")
    cmd.add_argument("client", choices=["codex", "dsh"])
    cmd.add_argument("--timeout", type=int, default=180)
    a = p.parse_args()
    if a.cmd == "new":
        from projects import create_project, creation_parent
        if a.check_parent:
            if a.name is not None or a.open or a.directory_only:
                p.error("--check-parent 仅校验父目录，不能同时创建或打开项目")
            parent, key = creation_parent(a.project, a.root_key)
            return dict(project=str(parent), root_key=key)
        created = create_project(a.project, a.name, a.root_key, directory_only=a.directory_only)
        if not a.open:
            return created
        a.cmd, a.project, a.port, a.root_key = "start", Path(created["project"]), 0, created["root_key"]
    if a.cmd == "projects":
        from projects import catalog, select_project, checked_project, inspect_project
        if a.open and a.project is not None:
            p.error("不能通过 --open 切换已绑定的 --project，请单独选择项目")
        data = catalog(a.agent)
        if a.inspect:
            if a.open:
                p.error("请单独打开一个目录")
            selected = checked_project(data, a.inspect, a.stamp)
            linked = None
            if a.link:
                source, ident, stamp = a.link
                if source == a.agent:
                    p.error("请指定另一个客户端的项目")
                linked = checked_project(catalog(source), ident, stamp)
            return inspect_project(selected, a.goal, linked)
        if a.stamp or a.link or a.goal:
            p.error("请提供 --inspect 和 --stamp")
        if not a.open:
            return data
        selection = select_project(data)
        if selection is None:
            return {"cancelled": True}
        a.cmd, a.project, a.port, a.root_key = "start", Path(selection["path"]), 0, selection["key"]
    if a.cmd == "collaborate":
        if a.project is not None:
            p.error("单目录 --project 不能扩展到项目组，请使用 run")
        return runner.collaborate(a)
    a.project = a.project or Path.cwd()
    if a.cmd == "update":
        return updates.run(a)
    # 目录被改名或移走后，仍能用原绝对路径找回并停止后台。
    existing = a.cmd not in ("status", "stop")
    project = a.project.expanduser()
    if existing:
        project = canonical(project)
        project_key = root_key(project, getattr(a, "root_key", None))
    else:
        project = project_path(project)
    if existing and not project.is_dir():
        p.error("项目目录不存在")
    store = database_path(project) if existing else project/".agent-ensemble"/"tasks.sqlite3"
    if a.cmd == "mcp" and a.state_dir is not None:
        if a.state_dir.expanduser().absolute() != store.parent:
            p.error("任务库已固定在所选项目内，请更新 MCP 配置")
    board = Board(store)
    if a.cmd == "archive":
        return board.archive(a.id, restore=a.restore)
    if a.cmd == "benchmark":
        from benchmark import compare
        return compare(board, a.window)
    if a.cmd == "run":
        return runner.run(a, project, board)
    if a.cmd == "queue":
        from scheduler import snapshot
        return snapshot(control_path(project))
    if a.cmd == "insights":
        from practice import Practice
        return Practice(board.path).summary()
    if a.cmd in ("start", "serve", "status", "stop"):
        from service import service
        result = service(a, project, board, ENTRY, asset)
        if a.cmd == "start" and getattr(a, "open", False) and getattr(a, "agent", None):
            # 仅标明这一次打开工作空间的来源，不污染共用服务和其他窗口。
            result["url"] += "&agent="+a.agent
        return result
    if a.cmd == "mcp":
        return serve_project(project, board, a.root_key)
    if a.cmd == "config":
        return config(project, a.client)
    if a.cmd == "doctor":
        from service import diagnostics
        agents = adapters.doctor(a.agent)
        return dict(name=TITLE, project=str(project), store=str(board.path), agents=agents,
                    tools=[tool["name"] for tool in TOOLS], diagnostics=diagnostics(project, board.path, agents))
    if a.cmd == "pack":
        return pack(a.path, mcp_only=a.mcp_only)
    if a.cmd in ("ui", "skill", "guide"):
        return asset({"ui": PAGE, "skill": SKILL, "guide": "Agent开发工作流.md"}[a.cmd])
    if a.cmd == "ask":
        import threading
        import tempfile
        from scheduler import slot
        from workspace import Workspace
        prompt = sys.stdin.read()
        with runner.project_lock(project, None, False), slot(control_path(project), "normal", threading.Event(), a.timeout):
            with tempfile.TemporaryDirectory(dir=project_dir(project), prefix="ensemble-run-") as tmp:
                isolated = Workspace(project, Path(tmp)).fork(scope=[])
                return adapters.ask(a.client, isolated, prompt, a.timeout, sources=(project,))
    if a.cmd in ("export", "report"):
        rows = board.export(a.id)
        if a.cmd == "export":
            return rows
        if len(rows) > 500:
            raise ValueError("单页上限 500 条，请改用 export 导出完整记录")
        payload = json.dumps(rows, ensure_ascii=True).replace("<", r"\u003c")
        return asset(PAGE).replace("const snapshot=null;", "const snapshot="+payload+";", 1)
    if a.cmd == "list":
        return board.invoke(TOOL_PREFIX+"list", {k: v for k, v in vars(a).items() if k in ("id", "after") and v is not None})
    if a.cmd == "recover":
        from contextlib import ExitStack
        from workflow import _run_directory, validate
        data = validate(TOOL_PREFIX+"step", json.loads(a.data))
        # 自主执行仅支持 POSIX。与控制台按同一顺序持锁到停写记录提交。
        with ExitStack() as locks:
            if os.name == "posix":
                locks.enter_context(runner.project_lock(project, project_key, True))
                locks.enter_context(_run_directory(store, data["id"]))
            return board.invoke(TOOL_PREFIX+"step", data, recover=True)
    return board.invoke(TOOL_PREFIX+a.cmd, json.loads(sys.stdin.read() if a.data == "-" else a.data))


if __name__ == "__main__":
    try:
        result = cli()
        if result is not None:
            print(result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError, sqlite3.Error) as exc:
        sys.exit(f"{TITLE} · {exc}")
