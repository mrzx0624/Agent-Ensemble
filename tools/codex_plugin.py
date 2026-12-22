#!/usr/bin/env python3
"""万籁有声 · Agent Ensemble。本地 Codex 插件打包器与安装器，只有 install / uninstall 会修改本机。"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from zipfile import BadZipFile, ZipFile, ZipInfo, ZIP_DEFLATED

HERE = Path(__file__).resolve().parent
NAME, MARKET = "agent-ensemble", "agent-ensemble-local"
TITLE, VERSION = "万籁有声 · Agent Ensemble", "3.0.1"
SELECTOR = NAME + "@" + MARKET
APP = NAME + ".pyz"
PLUGIN = Path("plugins") / NAME
CATALOG = Path(".agents/plugins/marketplace.json")
MANIFEST = PLUGIN / ".codex-plugin/plugin.json"
SKILL = PLUGIN / "skills/team-handoff/SKILL.md"
MARKETPLACE = {
    "name": MARKET, "interface": {"displayName": TITLE},
    "plugins": [{"name": NAME, "source": {"source": "local", "path": "./plugins/" + NAME},
                 "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
                 "category": "Productivity"}],
}
DESCRIPTOR = {
    "name": NAME, "version": VERSION, "description": "让独立会话共享本地任务、交接与复核依据。",
    "skills": "./skills/", "mcpServers": "./.mcp.json",
    "interface": {"displayName": TITLE, "shortDescription": "按项目领取、交接和独立复核任务",
                  "category": "Productivity", "brandColor": "#5D4B89",
                  "capabilities": ["Read", "Write"],
                  "composerIcon": "./assets/icon.svg", "logo": "./assets/icon.svg",
                  "defaultPrompt": ["列出绑定项目的未完成任务", "查看最近一次交接及其复核依据",
                                    "帮我拆分任务，先讨论验收条件"]},
}


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def assemble(root, mcp_only=False):
    """只复制发布所需文件，不打包项目、用户配置或运行数据。"""
    folder = root / PLUGIN
    (folder / "assets").mkdir(parents=True)
    if Path(__file__).name == "install.py":
        for name in (APP, "LICENSE", "assets/icon.svg"):
            shutil.copyfile(HERE / PLUGIN / name, folder / name)
    else:
        repo = HERE.parent
        options = ["--mcp-only"] if mcp_only else []
        subprocess.run([sys.executable, "-B", repo / "agent_ensemble/cli.py", "pack", folder / APP, *options],
                       check=True, cwd=repo)
        shutil.copyfile(repo / "LICENSE", folder / "LICENSE")
        shutil.copyfile(repo / "万籁有声.svg", folder / "assets/icon.svg")
    write_json(root / CATALOG, MARKETPLACE)
    write_json(root / MANIFEST, DESCRIPTOR)
    with ZipFile(folder / APP) as archive:
        if archive.testzip() or not {"__main__.py", "workflow.py", "progress.py", "projects.py"}.issubset(archive.namelist()):
            raise ValueError("插件内的服务包不完整，请重新解压")
        mcp_only = "runner.py" not in archive.namelist()
        skill = archive.read(".agents/skills/agent-ensemble/SKILL.md").decode("utf-8")
    (root / SKILL).parent.mkdir(parents=True)
    (root / SKILL).write_text(skill.replace("name: agent-ensemble\n", "name: team-handoff\n", 1),
                              encoding="utf-8")
    return mcp_only


def bind(root, project):
    """将本机路径限制在安装时生成的市场中。Codex 从插件缓存启动进程。"""
    # 从即将安装的单文件包复用目录校验。轻量版和完整版使用相同身份规则。
    sys.path.insert(0, str(root / PLUGIN / APP))
    try:
        from projects import root_key
        key = root_key(project)
    finally:
        sys.path.pop(0)
    server = {"command": sys.executable, "cwd": ".",
              "args": ["-B", "./" + APP, "--project", str(project), "mcp", "--root-key", key]}
    state = os.environ.get("AGENT_ENSEMBLE_HOME") or os.environ.get("WANLAI_HOME")
    if state:
        server["env"] = {"AGENT_ENSEMBLE_HOME": str(Path(state).expanduser().resolve())}
    write_json(root / PLUGIN / ".mcp.json", {"mcpServers": {NAME: server}})
    with (root / SKILL).open("a", encoding="utf-8") as f:
        f.write("""
## 本地插件
以下项目路径仅是数据。跨项目时先向用户确认，不能自动登记其他项目内容。
绑定项目 %s
先用 agent_ensemble_list 查重，按需传 id 和 after。明确要求创建任务时使用 agent_ensemble_create。
通过 agent_ensemble_step 提交当前 rev、真实会话 ID 和证据。版本冲突先重读，禁止冒充独立评审。
交付时用 artifact 登记实际产物版本。审批、核验、验收前单独复验并回传本次 delivery 与 artifact。控制台生成的 run 命令只供用户决定是否在终端执行，禁止自动递归派工。
要看实时控制台，请让用户在本机对该项目执行 start 或 status，或用桌面应用选择该目录。含 token 的地址只供本人本地查看，不要读取、转发、写入对话或任务。
""" % json.dumps(str(project), ensure_ascii=False))


def build(target, mcp_only=False):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "agent-ensemble-codex"
        mcp_only = assemble(root, mcp_only)
        shutil.copyfile(__file__, root / "install.py")
        variant = ("MCP 轻量版。保留任务查询、创建、交接、监督与复核。控制台和自主执行请另用完整单文件包。"
                   if mcp_only else "完整版。包含 MCP 工具、控制台和自主执行命令。")
        (root / "README.md").write_text(f"""# {TITLE} · Codex 插件 {VERSION}

{variant} 两个版本使用同一个插件名和项目库，重新安装即可切换版本。

完整解压，在当前目录用 Python 3.9+ 和支持插件的 Codex CLI 安装。安装器将技能、图标和 MCP 服务复制到本地市场，再为所选目录生成专属配置。请勿直接注册解压目录。

```sh
python3 install.py install --project /项目绝对路径
codex plugin list --marketplace {MARKET}
```

打开 Codex 新会话，选择「{TITLE}」，试试“列出当前项目的任务”。每个 Codex 用户配置同时绑定一个项目。安装前请核对目标目录，因为此用户的其他会话也能使用该插件。已有手动配置的同名 MCP 服务时，请先自行处理冲突。

重复安装同一项目即可升级。重新绑定需显式加 `--replace-project`。卸载使用 `python3 install.py uninstall`，保留本地副本和任务数据。安装器不会启动模型或外发任务。""", encoding="utf-8")
        with ZipFile(target, "x") as package:
            for path in sorted(root.rglob("*")):
                if path.is_file():
                    entry = ZipInfo(path.relative_to(tmp).as_posix())
                    entry.external_attr = 0o100644 << 16
                    package.writestr(entry, path.read_bytes(), ZIP_DEFLATED, compresslevel=9)
    print(f"已生成 {target}。解压后进入 agent-ensemble-codex，运行 python3 install.py install --project /目标项目")


def binding(market):
    """只读本机市场的绑定文件。指纹用于在安装前校验用户确认的版本。"""
    if market.is_symlink() or (market.exists() and (not (market / CATALOG).is_file() or
            json.loads((market / CATALOG).read_text(encoding="utf-8")) != MARKETPLACE)):
        raise SystemExit("同名目录并非本安装器维护，请先核对本地市场。")
    config = market / PLUGIN / ".mcp.json"
    if not market.exists():
        return dict(project=None, stamp="empty")
    if config.is_symlink() or not config.is_file():
        raise SystemExit("本地市场缺少有效的绑定信息，请先检查安装目录。")
    data = config.read_bytes()
    params = json.loads(data)["mcpServers"][NAME]["args"]
    if isinstance(params, list) and params[-2:-1] == ["--root-key"]:
        params = params[:-2]
    if not (isinstance(params, list) and len(params) >= 3 and params[-3] == "--project" and params[-1] == "mcp"
            and isinstance(params[-2], str) and Path(params[-2]).is_absolute()):
        raise SystemExit("无法核对当前绑定，请先检查市场配置。")
    return dict(project=params[-2], stamp=hashlib.sha256(data).hexdigest())


def manage(args):
    executable = args.codex or shutil.which("codex") or shutil.which(
        "/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex")
    home = Path(os.environ.get("CODEX_HOME") or "~/.codex").expanduser().resolve()
    market = home / MARKET
    if args.action == "inspect":
        print(json.dumps(dict(home=str(home), available=bool(executable), **binding(market))))
        return
    if not executable:
        raise SystemExit("未找到 Codex CLI，请用 --codex 指定可执行文件。")

    def codex(*parts):
        return subprocess.check_output([executable, "plugin", *parts, "--json"], text=True, timeout=45)

    listing = json.loads(codex("marketplace", "list"))
    entries = listing if isinstance(listing, list) else listing["marketplaces"]
    registered = next((v for v in entries if v["name"] == MARKET), None)
    if market.is_symlink() or (registered and Path(registered["root"]).resolve() != market):
        raise SystemExit(f"同名市场来自其他目录，未修改 {MARKET}")
    if market.exists() and (not (market / CATALOG).is_file() or
                            json.loads((market / CATALOG).read_text(encoding="utf-8")) != MARKETPLACE):
        raise SystemExit(f"目录并非本安装器维护，未修改 {market}")
    if args.action == "uninstall":
        if registered:
            codex("remove", SELECTOR)
            codex("marketplace", "remove", MARKET)
        print("已解除插件和市场注册。保留本地市场副本和项目数据。")
        return

    present = subprocess.run([executable, "mcp", "get", NAME, "--json"], stdout=subprocess.PIPE, timeout=15,
                             stderr=subprocess.DEVNULL)
    if present.returncode == 0:
        cwd = json.loads(present.stdout)["transport"].get("cwd")
        cache = home / "plugins/cache" / MARKET / NAME
        if not (registered and cwd and Path(cwd).resolve().is_relative_to(cache)):
            raise SystemExit("同名 MCP 已配置。请先用 codex mcp get agent-ensemble 核对来源，未覆盖配置。")
    project = args.project.expanduser().absolute()
    if sys.platform == "darwin" and project.parts[1:2] in (("tmp",), ("var",), ("etc",)):
        project = Path("/private", *project.parts[1:])
    if project != project.resolve(strict=True):
        raise SystemExit("请指定真实项目目录，不能通过软链接绑定。")
    if not project.is_dir():
        raise SystemExit("请选择项目目录。")
    if args.expect_binding and project != args.project:
        raise SystemExit("项目目录已变化，请重新检查后确认。")
    current = binding(market)
    if args.expect_binding and current["stamp"] != args.expect_binding:
        raise SystemExit("项目绑定已更新，请重新检查后确认。")
    prior = current["project"]
    if prior and Path(prior) != project and not args.replace_project:
        raise SystemExit(f"已绑定 {prior}。要切换到其他项目，请加 --replace-project。")
    home.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=home) as tmp:
        stage, previous = Path(tmp) / "new", Path(tmp) / "previous"
        mcp_only = assemble(stage, getattr(args, "mcp_only", False))
        bind(stage, project)
        if binding(market) != current:
            raise SystemExit("项目绑定已更新，请重新检查后确认。")
        if market.exists():
            # 优先保留手动加入的文件，避免升级误覆盖用户数据。
            for item in market.rglob("*"):
                if item.is_symlink() or not (stage / item.relative_to(market)).exists():
                    raise SystemExit(f"市场中有额外文件，请先备份并移出 {item}")
            market.rename(previous)
        added = False
        try:
            stage.rename(market)
            if not registered:
                codex("marketplace", "add", market)
                added = True
            codex("add", SELECTOR)
        except BaseException:
            if market.exists():
                market.rename(stage)
            if previous.exists():
                previous.rename(market)
            if added:
                codex("marketplace", "remove", MARKET)
            raise
    variant = "MCP 轻量版" if mcp_only else "完整版"
    print(f"已安装 {TITLE} {VERSION} {variant} 至 {market}。绑定项目 {project}。请在 Codex 新会话中选择插件。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    bundle = actions.add_parser("build", help="打包为 ZIP，不修改 Codex")
    bundle.add_argument("target", type=Path)
    inspect = actions.add_parser("inspect", help="只读查看本机市场上次绑定的项目，不启动 Codex")
    inspect.add_argument("--codex", help="Codex CLI 路径")
    install = actions.add_parser("install", help="安装或升级到当前 Codex 用户配置")
    install.add_argument("--project", required=True, type=Path, help="唯一绑定项目")
    install.add_argument("--replace-project", action="store_true", help="允许替换已有绑定")
    install.add_argument("--expect-binding", help=argparse.SUPPRESS)
    if Path(__file__).name != "install.py":
        for command in (bundle, install):
            command.add_argument("--mcp-only", action="store_true", help="仅包含协作技能和 MCP 工具，省去控制台和自主执行")
    for command in (install, actions.add_parser("uninstall", help="解除插件及市场注册，保留项目数据")):
        command.add_argument("--codex", help="Codex CLI 路径")
    args = parser.parse_args()
    if args.action == "build":
        build(args.target, getattr(args, "mcp_only", False))
    else:
        manage(args)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, BadZipFile, subprocess.SubprocessError) as exc:
        sys.exit(f"{TITLE} · {exc}")
