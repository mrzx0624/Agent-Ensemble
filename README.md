<p align="center">
  <img src="./万籁有声.svg" width="64" height="64" alt="万籁有声 · Agent Ensemble">
</p>
<h1 align="center">万籁有声 · Agent Ensemble</h1>
<p align="center">在本机协调 Codex、DeepSeek Harness 与其他 Agent，追踪每次交接与复核。</p>
<p align="center">
  <a href="Agent开发工作流.md">工作流手册</a> ·
  <a href="万籁有声.html">离线工作台</a> ·
  <a href=".agents/skills/agent-ensemble/SKILL.md">协作技能</a> ·
  <a href="LICENSE">MIT 许可证</a>
</p>

**一个任务，多个独立会话。** 负责人约定验收条件，开发者直接交换复现步骤，评审人用同一组输入复验。万籁有声（Agent Ensemble）把任务、版本和证据记在本地 SQLite 数据库里，原始对话留在各自的客户端。

例如，列表和 CSV 导出都要支持按数量 0 筛选。两个开发者可分别领取各自的适配器并交叉验证。如果问题出在共用查询，就由一人修改，两人仍分别检查列表和导出。

## 选择入口

| 想做什么 | 从这里开始 |
| --- | --- |
| 直观看分工 | 下载后用浏览器打开 [万籁有声.html](万籁有声.html)，选择 L3 示例，点「动态分工」切换串行与并行 |
| 在终端试一遍 | [跑通一次独立复核](#在终端跑通一次独立复核)，只需 Python 3.9 或更高版本，无需联网或调用模型 |
| 跨客户端交接 | [生成 MCP 配置](#接入客户端)，让各端指向同一项目和存储目录 |
| 只用协作规则 | 阅读 [协作技能](.agents/skills/agent-ensemble/SKILL.md)，或在支持技能的客户端调用 `$agent-ensemble` |

## 在终端跑通一次独立复核

使用已有的本地副本，或通过 SSH 克隆仓库。

```sh
git clone git@github.com:mrzx0624/Agent-Ensemble.git
cd Agent-Ensemble
```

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

## 测试与单文件分发

```sh
python3 -B -m unittest discover -s agent_ensemble -v
python3 -B agent_ensemble/cli.py pack agent-ensemble.pyz
python3 agent-ensemble.pyz doctor
```

打包时请选择尚不存在的目标文件。`.pyz` 包含运行代码、离线工作台、技能和手册，可单独复制到其他项目。运行时仍需 Python。包内已包含 [MIT 许可证](LICENSE)。命令 `ui`、`skill` 和 `guide` 分别把内置内容写到标准输出。

## 数据和权限

- 默认按项目路径在 `~/.local/state/agent-ensemble/` 下分库存储。用 `AGENT_ENSEMBLE_HOME` 自定义目录。只在可信客户端中启用 MCP 服务。
- `report <id>` 生成只读快照，`export <id>` 输出可导入工作台的 JSON。二者包含会话标识与摘要，分享前请检查。工作台的演练状态独立保存在浏览器里。
- 参与者自行登记会话与证据。组件校验角色、顺序、版本和范围名称，客户端负责文件权限及实际测试。缺少真实会话标识时使用 `Local` 人工署名。
- MCP 服务只提供三个任务工具。显式运行 `ask codex` 或 `ask dsh` 才会从标准输入读取问题并启动相应的只读咨询，可能产生费用并向模型提供项目上下文。咨询结果不会自动通过验收。
