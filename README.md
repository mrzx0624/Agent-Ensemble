<p align="center">
  <img src="./万籁有声.svg" width="64" height="64" alt="万籁有声 · Agent Ensemble">
</p>
<h1 align="center">万籁有声 · Agent Ensemble</h1>
<p align="center">在本机协调 Codex、DeepSeek Harness 与其他 Agent，追踪每次交接与复核。</p>
<p align="center">
  <a href="Agent开发工作流.md">工作流手册</a> ·
  <a href="#实时控制台与独立服务">实时控制台</a> ·
  <a href="#codex-原生插件">Codex 插件</a> ·
  <a href=".agents/skills/agent-ensemble/SKILL.md">协作技能</a> ·
  <a href="LICENSE">MIT 许可证</a>
</p>

**一个任务，多个独立会话。** 负责人约定验收条件，开发者直接交换复现步骤，评审人用同一组输入复验。万籁有声（Agent Ensemble）把任务、版本和证据记在本地 SQLite 数据库里，原始对话留在各自的客户端。

例如，列表和 CSV 导出都要支持按数量 0 筛选。两个开发者可分别领取各自的适配器并交叉验证。如果问题出在共用查询，就由一人修改，两人仍分别检查列表和导出。

## 选择入口

| 想做什么 | 从这里开始 |
| --- | --- |
| 在 Mac 上管理项目 | 打开 [macOS 客户端](#macos-客户端)，选中项目文件夹即可连接后台 |
| 在浏览器中操作真实任务 | [启动本机服务](#实时控制台与独立服务)，打开返回的私有链接 |
| 在 Codex 中直接协作 | [安装原生插件](#codex-原生插件)，在新会话中选择「万籁有声 · Agent Ensemble」 |
| 体验模拟分工 | 单独打开 [万籁有声.html](万籁有声.html)，选择 L3 示例，点「动态分工」切换串行与并行 |
| 在终端试一遍 | [跑通一次独立复核](#在终端跑通一次独立复核)，只需 Python 3.9 或更高版本，无需联网或调用模型 |
| 接入 DSH 或其他客户端 | [生成 MCP 配置](#接入客户端)，让各端指向同一项目和存储目录 |
| 只用协作规则 | 阅读 [协作技能](.agents/skills/agent-ensemble/SKILL.md)，或在支持技能的客户端调用 `$agent-ensemble` |

## 实时控制台与独立服务

使用 Python 3.9+，运行时只依赖标准库。拿到单文件包后，在需要协作的项目目录运行 `python3 /路径/agent-ensemble.pyz start`。从源码启动则在仓库根目录运行以下命令，把 `PROJECT` 换成目标目录。

```sh
PROJECT="$PWD"
python3 -B agent_ensemble/cli.py --project "$PROJECT" start
```

打开输出中完整的 `url`。服务仅监听 `127.0.0.1`，默认随机选端口，链接含本次启动的临时凭据。请勿把链接发给他人或粘贴到模型对话中。重新启动后使用新链接。

1. 点击「新建任务」，写清目标和验收条件。需要交叉审视时选 L2，需要拆分多个模块时选 L3。
2. 点「复制交接」，将指令交给已接入同一项目的会话。也可以用左下角的人工署名领取。独立复核需要真实的另一位参与者或独立会话。
3. 展开任务就能看见参与者、版本与交接记录。点击「承接」回到上游，使用回应按钮补充证据，或导出会话索引。切换标签页、从 CLI 或 MCP 提交进度都会实时同步。

| 命令 | 行为 |
| --- | --- |
| `start` | 启动独立进程，同项目可复用。可加 `--port 8765` 指定端口 |
| `status` | 显示进程、实例及当前私有链接 |
| `stop` | 停止此项目的后台，保留任务记录。项目已改名时用原绝对路径 |
| `serve` | 前台运行，可用 Ctrl+C 停止，便于调试或交由进程管理器托管 |

关闭浏览器、终端或 Mac 客户端后，`start` 启动的服务继续运行。切换项目也会保留原服务。需要停止时在对应项目使用 `stop`。服务未配置开机自启。CLI 和 MCP 直接共用项目数据库，后台停止时仍能交接。

## macOS 客户端

仅支持 **Apple 芯片、macOS 13 或更高版本**。解压 `Agent-Ensemble-macOS-arm64.zip`，打开「万籁有声.app」并选择项目目录。应用内置服务程序和 Web 控制台，仍需要本机 Python 3.9+，可使用 Homebrew、python.org 或 Apple 开发工具安装的 Python。

可从工具栏切换目录、刷新、在浏览器打开或停止服务。从「项目」菜单重新启动服务。应用会记住最后连接的项目，手动停服后会清除自动连接。当前构建只做了本机临时签名，未经 Apple 公证。如系统阻止打开，建议在本机用下方命令从源码构建。

## Codex 原生插件

插件使用 [Codex 原生插件格式](https://developers.openai.com/plugins/build/plugins)，包含图标、协作技能和三个 MCP 工具。使用支持 `codex plugin` 的 Codex CLI，已在 0.179 的隔离配置中测试。安装器在当前 `CODEX_HOME`（默认 `~/.codex`）注册本地市场，不需要发布到公共市场。

解压 `agent-ensemble-codex.zip` 并进入 `agent-ensemble-codex`，将项目目录换成与控制台相同的绝对路径。

```sh
python3 install.py install --project "/目标项目绝对路径"
codex plugin list --marketplace agent-ensemble-local
```

源码版在仓库根目录把 `install.py` 换成 `tools/codex_plugin.py`。安装后新开 Codex 会话，选择「万籁有声 · Agent Ensemble」，试试“列出绑定项目的任务，告诉我哪个任务需要独立复核”。技能名为 `agent-ensemble:team-handoff`。

- 一个 Codex 用户配置同时绑定一个项目，同一配置中的其他会话也可访问该项目。切换 Mac 窗口中的项目不会让插件自动换绑。
- 重复安装同一个项目即可升级。改绑时在安装命令后加 `--replace-project`，完成后新开会话。卸载用 `python3 install.py uninstall`，保留本地市场副本和项目记录。
- 原生插件与手动注册的同名 MCP 服务二选一。若安装器提示冲突，先用 `codex mcp get agent-ensemble` 核对原配置。使用自定义存储目录时，安装前设置 `AGENT_ENSEMBLE_HOME`，其他客户端也要指向该目录。

## 在终端跑通一次独立复核

在仓库根目录用 Bash 或 Zsh 运行以下命令。示例使用临时数据库和三个人工署名，展示 L2 任务从创建到验收的过程。验证记录是演示数据。

```sh
(
  set -eu
  AGENT_ENSEMBLE_HOME="$(mktemp -d)"
  export AGENT_ENSEMBLE_HOME
  echo "演示记录和快照保存在 $AGENT_ENSEMBLE_HOME"
  agent_ensemble() { python3 -B agent_ensemble/cli.py "$@"; }

  agent_ensemble create '{"agent":"Local","ref":"lead","title":"核对零值筛选","level":2,"check":"输入 0 返回甲和丙，清空则返回全部"}'
  agent_ensemble step '{"id":1,"rev":1,"agent":"Local","ref":"author","action":"claim","scope":"orders/filter","note":"只改过滤条件"}'
  agent_ensemble step '{"id":1,"rev":2,"agent":"Local","ref":"author","action":"submit","note":"v1 已自测零值与空值，待复验"}'
  agent_ensemble step '{"id":1,"rev":3,"agent":"Local","ref":"reviewer","action":"approve","note":"v1 独立回放，零值返回甲和丙，空值返回全部"}'
  agent_ensemble step '{"id":1,"rev":4,"agent":"Local","ref":"lead","action":"finish","note":"v1 列表和 CSV 顺序一致"}'
  agent_ensemble list 1
  agent_ensemble report 1 > "$AGENT_ENSEMBLE_HOME/交接快照.html"
)
```

最后一次查询应显示 `state: done`、`rev: 5`。打开打印目录中的 `交接快照.html`，按角色筛选，点「承接」回到上游交付记录。括号让临时配置只在这次演示中生效。

**真实项目请使用返回的 `id` 和 `rev`。** 另一会话先提交后，旧版本请求会被拒绝。用 `list <id>` 刷新，或用 `list <id> --after <序号>` 只读新增交接，每页最多 8 条。

## 接入客户端

在仓库根目录执行以下命令。把 `PROJECT` 改成需要协作的项目目录，示例使用当前仓库。服务和技能均使用 `agent-ensemble`，Python 目录与工具名前缀使用 `agent_ensemble`。

```sh
PROJECT="$PWD"
python3 -B agent_ensemble/cli.py --project "$PROJECT" doctor
python3 -B agent_ensemble/cli.py --project "$PROJECT" config codex
python3 -B agent_ensemble/cli.py --project "$PROJECT" config dsh
python3 -B agent_ensemble/cli.py --project "$PROJECT" config generic
```

`doctor` 显示项目、数据库位置、可执行文件和工具名。它不检查登录状态。`config` 仅打印配置，按所用客户端选择一项即可。

| 客户端 | 如何启用 |
| --- | --- |
| Codex | 核对生成的 `codex mcp add` 命令和项目路径，再执行。注册后用 `codex mcp list` 检查服务 |
| DeepSeek Harness（DSH） | 把输出保存为 `agent-ensemble.yml`，启动时使用 `dsh headless --patch /绝对路径/agent-ensemble.yml`。找不到 dsh 时查看 `doctor` 返回的路径 |
| 其他 stdio MCP 客户端 | 按客户端格式合并 `mcpServers.agent-ensemble` 的命令和参数，保留已有服务。不同客户端需要分别验证 |

接入后，先让 Agent 调用 `agent_ensemble_list` 查重，再用 `agent_ensemble_create` 建单或用 `agent_ensemble_step` 交接。

**从旧版升级**　源码入口、技能和 MCP 服务标识已统一。请在原项目目录重新生成客户端配置，替换旧条目。用 `doctor` 确认数据库路径，再用 `list` 核对任务。默认会沿用同项目的旧库，无需迁移。

## 分工和验收规则

```mermaid
flowchart LR
  A[负责人建单] --> B[领取范围]
  B --> C[交付证据]
  C -->|常规 L0 或 L1| F[负责人验收]
  C -->|L2 或 L3| D[非作者复核]
  D -->|退回| B
  D -->|通过| F
```

上图是常规路径。高影响任务与累计两次退回的任务还需要独立监督。

- **按需拆分**　L0 只读取证，L1 局部改动，L2 定位或设计，L3 跨模块协作。实施中的任务可用 `parent` 拆出子任务，全部验收后才能提交父任务。
- **直接交接**　用 `note` 和 `reply_to` 回应指定事件。写入者按 `scope` 领取工作范围，同一范围名只能由一个写入者占用，换手时先停写并 `release`。
- **交叉审视**　L2、L3 和高影响任务由非作者 `approve` 或 `reject`。高影响可在建单时设置 `high: true`，也可以中途 `flag`。监督员在开工前 `inspect`、终验前 `audit`，在同一任务树中独立于负责人、作者和评审人。

详见[角色职责、恢复条件与反例复验](Agent开发工作流.md)。

## 测试与打包

```sh
python3 -B -m unittest discover -s agent_ensemble -v
mkdir -p dist
python3 -B agent_ensemble/cli.py pack dist/agent-ensemble.pyz
python3 -B tools/codex_plugin.py build dist/agent-ensemble-codex.zip
# 仅 Apple 芯片 Mac，需要 Xcode 或命令行开发工具
bash macos/build.sh dist
```

打包时请选择尚不存在的目标文件。`.pyz` 内含独立服务、实时控制台、离线工作台、技能、手册和 [MIT 许可证](LICENSE)。命令 `ui`、`skill` 和 `guide` 分别把离线页面、技能和手册写到标准输出。服务测试需允许本机回环监听，受限环境会跳过该组测试。

## 数据和权限

- 默认按项目路径在 `~/.local/state/agent-ensemble/` 下分库存储。用 `AGENT_ENSEMBLE_HOME` 自定义目录。只在可信客户端中启用 MCP 服务。
- 同一台机器上的可信参与者共享任务。人工署名和会话 ID 用于区分角色，不能验证个人身份。请保护本机状态目录中的凭据，避免把端口转发到外网。控制台不会读取完整对话、自动启动模型或直接编辑项目文件。
- `report <id>` 生成只读快照，`export <id>` 输出可导入工作台的 JSON。二者包含会话标识与摘要，分享前请检查。工作台的演练状态独立保存在浏览器里。
- 参与者自行登记会话与证据。组件校验角色、顺序、版本和范围名称，客户端负责文件权限及实际测试。缺少真实会话标识时使用 `Local` 人工署名。
- MCP 服务只提供三个任务工具。显式运行 `ask codex` 或 `ask dsh` 才会从标准输入读取问题并启动相应的只读咨询，可能产生费用并向模型提供项目上下文。咨询结果不会自动通过验收。
