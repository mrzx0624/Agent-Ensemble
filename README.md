<p align="center">
  <img src="万籁有声.svg" width="52" height="52" alt="">
</p>
<h1 align="center">万籁有声 · Agent Ensemble</h1>
<p align="center"><strong>让 Codex、DeepSeek Harness（DSH）和人一起分工，在本机追踪每一次交接与复核。</strong></p>
<p align="center">
  <a href="#快速开始">快速开始</a> ·
  <a href="#codex-原生插件">Codex 插件</a> ·
  <a href="#dsh-与其他-agent">DSH</a> ·
  <a href="#macos-客户端">macOS</a> ·
  <a href="Agent开发工作流.md">工作流手册</a> ·
  <a href="docs/workflows.md">交接示例</a> ·
  <a href="LICENSE">MIT</a>
</p>

**列表只有 2 笔订单，为什么导出的 CSV 有 5 笔？** 在这个例子里，导出逻辑把数字 0 当成了空条件。一个会话补齐回归用例，另一个修复导出。双方直接交换测试数据，再请没参与实现的会话独立复验。

![实时控制台中，订单筛选修复正在等待独立复核。左侧是并行任务，右侧是验收条件、当前阶段和可追溯的交接记录。](docs/console.jpg)

<p align="center"><sub>Web 实时控制台 · 模拟订单与本机署名。点击「上游」回到父任务，点击「承接」查看一条回复的来源。</sub></p>

## 快速开始

只需 **Python 3.9+**。从源码启动 Web 控制台，无需模型密钥或第三方 Python 包。已有本地副本时，从仓库根目录运行最后两行即可。

```sh
git clone https://github.com/mrzx0624/Agent-Ensemble.git
cd Agent-Ensemble
PROJECT="$PWD"
python3 -B agent_ensemble/cli.py --project "$PROJECT" start
```

默认用当前仓库体验。协作其他项目时，把 `PROJECT` 改为目标目录的绝对路径。打开输出中完整的 `url`，其中含临时凭据，请勿转发或粘贴进对话。

单人体验可直接运行[终端演示](#验证与数据)。多会话协作分三步。

1. **建单**　点「新建任务」，选 L2。验收条件可以写成「数量为 0 时只导出 A01、A03，清空后导出全部 5 笔」。
2. **交接**　点「复制交接」，把内容发给已接入同一项目的会话。执行者领取独占范围（如 `orders/csv`），完成后点「交付」或通过 MCP 提交版本与验证结果。手动操作时，在左下角设置署名。
3. **复核**　让非作者在独立会话中用同一输入复验。通过后由建单人验收，失败则退回并附上反例。

建单不会自动启动模型。Web 和 Mac 展示已登记的任务、会话 ID 与证据，完整对话保留在各自客户端。只想看看分工变化，可以在本地打开 [离线演练](万籁有声.html)，演练数据与真实任务隔离。

<details>
<summary>管理后台、切换项目与排查连接</summary>

在上面的命令中，将 `start` 换成所需子命令。单文件包用户将 `agent_ensemble/cli.py` 换成 `agent-ensemble.pyz` 的实际路径。

| 命令 | 用途 |
| --- | --- |
| `start` | 启动或复用项目后台。默认随机端口，可用 `start --port 8765` 指定 |
| `status` | 查看进程和私有链接。重启后要使用新链接 |
| `stop` | 停止该项目的后台，保留任务。目录已改名时使用原绝对路径 |
| `serve` | 前台运行，用 Ctrl+C 停止 |
| `doctor` | 核对项目、数据库路径与客户端可执行文件，不检查登录状态 |

后台仅监听 `127.0.0.1`。关闭页面、退出 Mac 应用或切换项目后，原后台继续运行。CLI 和 MCP 直接读写项目库，停服后仍可交接。若各端记录不一致，先核对本机用户、项目路径和 `AGENT_ENSEMBLE_HOME`。

</details>

## 如何分工

L0 适合只读调查，L1 适合局部修改。需要独立判断时选 L2，跨模块协作选 L3。高影响任务无论大小都需要独立监督。

![L0 和 L1 常规首次交付后由负责人验收，L2 和 L3 先经非作者复核。高影响任务还需开工核验与终验核验。](docs/workflow.svg)

- **按需拆分。** 两项工作能独立推进、分别验收时，在执行中的父任务里点「拆分任务」。全部子任务验收后，父任务才能交付。
- **开发者直接沟通。** 用「回应这条记录」补充证据。共用问题查一次，各入口分别验证。同一个 `scope` 同时只允许一位写入者，换人前先停写，再释放范围。
- **返工后重新复核。** 即使是 L0、L1，退回后也要由非作者复验。累计退回两次或主动升级风险时，增加独立监督员。

[角色与恢复规则](Agent开发工作流.md) · [协作技能](.agents/skills/agent-ensemble/SKILL.md) · [交接与验收示例](docs/workflows.md)

## Codex 原生插件

需要支持 `codex plugin` 的 Codex CLI，已用 0.179 在隔离配置中验证。**每个 Codex 用户配置同时绑定一个项目**，该配置下的其他会话也能访问它。在仓库根目录运行，把路径换成控制台使用的同一目录。

```sh
python3 -B tools/codex_plugin.py install --project "/目标项目绝对路径"
codex plugin list --marketplace agent-ensemble-local
```

新开 Codex 会话，选择「万籁有声 · Agent Ensemble」，试试下面这句话。

> 只读查看绑定项目，列出待复核的任务、最近一次交付和还缺的证据。先不要改代码。

<details>
<summary>ZIP 安装、换绑、升级和卸载</summary>

- 解压[自行构建的插件包](#验证与数据) `agent-ensemble-codex.zip` 后进入 `agent-ensemble-codex`，执行 `python3 install.py install --project "/目标项目绝对路径"`。安装器会在当前 `CODEX_HOME` 注册本地市场，加载 `agent-ensemble:team-handoff` 技能与三个 MCP 工具。
- 重复安装同一项目即可升级。切换项目需指定新目录并加 `--replace-project`，然后新开会话。Mac 端切换项目不会改变插件绑定。
- 如果已有手动注册的同名服务，用 `codex mcp get agent-ensemble` 核对来源，避免重复注册。
- 在源码目录执行 `python3 -B tools/codex_plugin.py uninstall` 可解除插件与市场注册，保留市场副本和项目数据。

</details>

## DSH 与其他 Agent

在仓库根目录指定项目并生成配置。以下命令只打印 DSH 的配置，不会修改客户端。

```sh
python3 -B agent_ensemble/cli.py --project "/目标项目绝对路径" config dsh
```

| 命令末尾 | 如何启用 |
| --- | --- |
| `config dsh` | 将输出保存为 YAML 补丁，用 `dsh headless --patch /绝对路径/agent-ensemble.yml` 加载 |
| `config generic` | 在其他 stdio MCP 客户端中合并 `mcpServers.agent-ensemble`，保留已有服务 |
| `config codex` | 核对并运行输出的注册命令，与原生插件二选一 |

接入后用 `agent_ensemble_list` 查重，`agent_ensemble_create` 建单，`agent_ensemble_step` 按最新 `rev` 推进。`rev` 是任务记录版本，代码版本需另行登记。旧版本写入会被拒绝。

## macOS 客户端

仅支持 **Apple 芯片、macOS 13+**，需本机 Python 3.9+。已有 `Agent-Ensemble-macOS-arm64.zip` 时，解压后打开「万籁有声.app」并选择项目目录。也可在装有 Xcode 或命令行开发工具的 Mac 上从源码构建。

```sh
bash macos/build.sh dist
```

打开 `dist/万籁有声.app`，从工具栏切换项目、刷新、打开浏览器或停服。应用内置服务和控制台，当前构建使用本机临时签名，未经 Apple 公证。

## 验证与数据

<details>
<summary>用临时任务库跑通一次 L2 复核，无需调用模型</summary>

在仓库根目录使用 Bash 或 Zsh。三个本机署名只用于演示。

```sh
(
  set -eu
  AGENT_ENSEMBLE_HOME="$(mktemp -d)"
  export AGENT_ENSEMBLE_HOME
  agent_ensemble() { python3 -B agent_ensemble/cli.py "$@"; }
  agent_ensemble create '{"agent":"Local","ref":"lead","title":"修复导出筛选","level":2,"check":"零值只返回 A01、A03，清空返回 5 笔"}'
  agent_ensemble step '{"id":1,"rev":1,"agent":"Local","ref":"author","action":"claim","scope":"orders/csv","note":"只改 CSV 参数处理"}'
  agent_ensemble step '{"id":1,"rev":2,"agent":"Local","ref":"author","action":"submit","note":"v2 已自测，待复验"}'
  agent_ensemble step '{"id":1,"rev":3,"agent":"Local","ref":"reviewer","action":"approve","note":"独立复验 v2，零值 2 笔，清空 5 笔"}'
  agent_ensemble step '{"id":1,"rev":4,"agent":"Local","ref":"lead","action":"finish","note":"列表与 CSV 一致"}'
  agent_ensemble list 1
  agent_ensemble report 1 > "$AGENT_ENSEMBLE_HOME/交接快照.html"
  echo "演示结果位于 $AGENT_ENSEMBLE_HOME"
)
```

最后应显示 `state` 为 `done`、`rev` 为 `5`。真实项目请用实际任务号和版本。`list 1 --after 3` 从任务 1 的第 4 条事件读起，每次最多 8 条。

</details>

<details>
<summary>运行测试与构建单文件包、插件包</summary>

```sh
python3 -B -m unittest discover -s agent_ensemble -v
mkdir -p dist
python3 -B agent_ensemble/cli.py pack dist/agent-ensemble.pyz
python3 -B tools/codex_plugin.py build dist/agent-ensemble-codex.zip
```

打包目标文件须尚不存在。后台测试需要允许本机回环监听，否则会跳过。单文件包内置运行程序、控制台、离线演练、技能、手册和许可证。

</details>

- 按项目路径分库存入 `~/.local/state/agent-ensemble/`，也可指定 `AGENT_ENSEMBLE_HOME`。已有旧库会沿用。会话署名由参与者提供，`scope` 按名称判重，文件写权限由客户端控制。
- `report` 生成只读快照，`export` 导出会话索引。两者都含会话标识和摘要，分享前请检查。
- 本地服务与三个 MCP 工具只管理记录。显式使用 `ask codex` 或 `ask dsh` 会向相应模型提供上下文，可能产生费用。
