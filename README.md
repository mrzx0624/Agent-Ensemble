<p align="center">
  <img src="万籁有声.svg" width="52" height="52" alt="">
</p>
<h1 align="center">万籁有声 · Agent Ensemble</h1>
<p align="center"><strong>让 Codex、DeepSeek Harness（DSH）和人一起分工，在本机追踪每一次交接与复核。</strong></p>
<p align="center">
  <a href="#快速开始">快速开始</a> ·
  <a href="#待办与追溯">待办与追溯</a> ·
  <a href="#自主执行">自主执行</a> ·
  <a href="#codex-原生插件">Codex 插件</a> ·
  <a href="#dsh-与其他-agent">DSH</a> ·
  <a href="#macos-客户端">macOS</a> ·
  <a href="Agent开发工作流.md">工作流手册</a> ·
  <a href="docs/workflows.md">交接示例</a> ·
  <a href="LICENSE">MIT</a>
</p>

**重连后，同一行日志出现了两次。** 在这次演练里，修远复现问题，观澜补上边界用例。行简引用两份记录，交付修复。下一步由明澈在独立会话复验这个版本。

![实时控制台中，重连日志修复正在等待独立复核。左侧显示并行任务，右侧显示验收条件、交付版本和会话记录。](docs/console.jpg)

<p align="center"><sub>Web 实时控制台 · 本地演示。点击会话数查看分工，点击「协作脉络」追溯交接与复核。</sub></p>

<details>
<summary>查看角色分工与图标</summary>

![云舟统筹，知微分析，行简和修远分工开发，明澈独立评审，持衡监督，闻溪提供专项建议。](docs/roles.jpg)

在[离线演练](万籁有声.html)里点角色卡，可查看当前分工、交接对象和自检方法。两路开发分别用笔尖和山峰标记。名字只表示当前任务中的分工，核对身份请看客户端和会话 ID。

</details>

**2.2.0**　首次安装可跟随 [Mac 设置向导](macos/README.md)。已有项目可从[项目待办](#待办与追溯)继续，或在[协作成效](#复核与协作成效)中比较同类任务。另支持[自定义执行器](docs/engines.md)和[单文件包增量更新](docs/updates.md)。

## 快速开始

**从你常用的入口开始。** 下载后的文件各自独立。已有同项目后台时，先用旧版本停止服务，再切换版本。

| 想做什么 | 选哪个入口 | 第一步 |
| --- | --- | --- |
| 看一次完整交接 | [离线演练](万籁有声.html) | 用浏览器打开，演练记录独立保存 |
| 只在 Codex 里协作 | [MCP 轻量插件](#codex-原生插件) | 解压，绑定项目，开新会话 |
| 在终端或浏览器管理任务 | 单文件包 `agent-ensemble.pyz` | 在包所在目录运行 `python3 agent-ensemble.pyz --project "/项目绝对路径" start` |
| 在 Apple 芯片 Mac 上使用 | [macOS 客户端](#macos-客户端) | 解压应用，选择同一个项目目录 |

只需 **Python 3.9+**。从源码启动 Web 控制台，无需模型密钥或第三方 Python 包。已有本地副本时，从仓库根目录运行最后两行即可。

```sh
git clone https://github.com/mrzx0624/Agent-Ensemble.git
cd Agent-Ensemble
PROJECT="$PWD"
python3 -B agent_ensemble/cli.py --project "$PROJECT" start
```

默认用当前仓库体验。协作其他项目时，把 `PROJECT` 改为目标目录的绝对路径。打开输出中完整的 `url`，其中含临时凭据，请勿转发或粘贴进对话。

**第一次打开**，先点云舟、行简、明澈查看同一个样例如何交接。点「用作模板」填入目标和验收条件，确认「创建任务」才会保存。也可直接运行[终端演示](#验证与数据)。

- **检查接入**　在「项目与接入」查看 Git 基线、Codex 和 DSH 的本机状态，展开接入说明可复制命令。诊断不启动模型，不验证登录、密钥有效性或额度。手动协作不依赖这些检查。
- **减少重复填写**　在「本页偏好」设置默认协作方式和调用上限，作用域为当前标签页的这次项目连接。不会保存写权限、备选客户端授权或验证命令。续作沿用原上限，手填更低值可以收紧预算。
- **找任务和证据**　按 `⌘ K` 或 `Ctrl K` 搜索名称、编号、状态、协作方式或最近记录的角色，用上下键选择，回车打开。点「待检查」集中查看需核验或停写的任务。长列表分批展示，搜索覆盖未归档任务，点击「承接」会定位到对应记录。

多会话协作分三步。

1. **新建任务**　输入「修复重连后的重复日志」，先查看是否已有相似任务。这次只改时间线，需要另一会话检查是否误删日志，在[协作方式](#如何分工)中选「独立复核」。验收条件可写成「先收到 #41、#42，再重放 #42、#43。最终按顺序各显示一次」。
2. **交接**　点「复制交接」，把内容发给已接入同一项目的会话。负责实现的会话领取独占范围（如 `logs/timeline`），完成后点「交付」或通过 MCP 提交版本与验证结果。在「补充记录」里填入多个上游记录编号，可以同时引用实现与测试证据。
3. **复核**　请未参与实现的同伴另开会话，用正文相同的 #42 和 #43 检查是否误删。通过后交给统筹验收，失败则退回并附上反例。

创建任务不会自动启动模型。Web 和 Mac 展示已登记的任务、会话 ID 与证据。原始对话能否回看取决于客户端和会话保留设置。只想看看分工变化，可以在本地打开 [离线演练](万籁有声.html)，演练数据与真实任务隔离。

<details>
<summary>管理后台、切换项目与排查连接</summary>

在上面的命令中，将 `start` 换成所需子命令。单文件包用户将 `agent_ensemble/cli.py` 换成 `agent-ensemble.pyz` 的实际路径。

| 命令 | 用途 |
| --- | --- |
| `start` | 启动或复用项目后台。默认随机端口，可用 `start --port 8765` 指定 |
| `status` | 查看进程和私有链接。重启后要使用新链接 |
| `stop` | 停止该项目的后台，保留任务。目录已改名时使用原绝对路径 |
| `serve` | 前台运行，用 Ctrl+C 停止 |
| `doctor` | 检查项目、任务库位置和客户端环境。旧字段保留，新检查结果在 `diagnostics.checks` |

后台仅监听 `127.0.0.1`。关闭页面、退出 Mac 应用或切换项目后，原后台继续运行。CLI 和 MCP 直接读写项目库，停服后仍可交接。若各端记录不一致，先核对本机用户、项目路径和 `AGENT_ENSEMBLE_HOME`。

Web 检查以后台启动时的环境为准。更新 PATH 或环境变量后，请在对应终端运行 `doctor` 复查。Git 检查在临时目录隔离元数据，避免执行项目内的过滤器和钩子。特殊过滤器、稀疏检出或超时可能影响结果，实际执行仍按原有条件校验。控制台生成的命令会固定本机项目和任务库，复制前请核对路径，不要公开粘贴。

</details>

## 待办与追溯

1. **先处理异常**　在 Web 或 Mac 顶栏点铃铛。停写、卡顿、待核验和中断等事项排在前面，点击直达对应记录。新异常会在已连接的页面内提示。断线后先核对最后一次交接，再按[中断后继续](#中断后继续)处理。
2. **查清谁接了谁的工作**　在任务里点「协作脉络」，点任一节点查看上游和下游。「明确引用」表示登记了来源，「记录顺序」只表示先后。切到「时间线」定位原记录，或在「复核证据」里对照交付编号和产物版本。换版后保留旧证据，须重新复核。
3. **整理已完成的任务**　打开已验收的顶层任务，点「归档任务」。整组任务退出日常列表，在「项目待办 → 已归档」可按原编号恢复。归档保留原始记录和统计，不释放磁盘空间。

<details>
<summary>查看双路交接示例与归档命令</summary>

![两份明确引用的记录汇入行简的实现记录，随后交付第六条记录。](docs/trace.jpg)

在源码根目录运行。把 `5` 换成已验收的顶层任务编号。

```sh
python3 -B agent_ensemble/cli.py --project "$PROJECT" archive 5
python3 -B agent_ensemble/cli.py --project "$PROJECT" archive
python3 -B agent_ensemble/cli.py --project "$PROJECT" archive 5 --restore
```

归档后仍可用 `list 5` 按编号查阅。旧客户端可能仍会列出归档任务。

</details>

## 自主执行

从「待领取」的普通顶层任务点「自主执行」可生成命令。也可以在终端直接输入目标。**运行命令会调用你选的模型，可能产生费用。** 只启动 Web、查看任务或复制命令不会调用模型。

在源码根目录执行，将路径换成干净的 Git 仓库根目录。单文件版可用 `agent-ensemble.pyz` 的路径替换 `agent_ensemble/cli.py`。

```sh
# 从目标开始，规划和执行只读调查
python3 -B agent_ensemble/cli.py --project "/目标项目绝对路径" run \
  --goal "定位重连后日志重复的原因，给出可复现的事件序列" --agent codex

# 对已有任务生成候选补丁。请替换实际任务号和可信的验证命令
python3 -B agent_ensemble/cli.py --project "/目标项目绝对路径" run 5 \
  --agent codex --write --verify "python3 -m unittest discover -s tests"
```

规划会话最多拆为四步。只要有空位，前置步骤完成就会启动就绪的后续会话，无需等待无关任务。每步使用新会话，接收依赖步骤的摘要和已合并的临时副本。调度前会为必需的复核预留调用次数。补丁须通过指定验证和独立只读复核，原项目不会自动合入补丁。结果中的 `path` 指向本机报告或补丁，`base` 是原提交，`artifact` 是该文件的 SHA-256。

| 选择 | 行为 |
| --- | --- |
| `--agent codex` 或 `--agent dsh` | 默认只读。写补丁仅支持 Codex，必须同时提供 `--write` 和 `--verify` |
| `--agent external --executor "/可信程序绝对路径"` | 只读。也可用 `--reviewer external` 配合同一路径独立复核。仅使用项目外、符合[本机协议](docs/engines.md)的可信程序。程序具有当前用户的系统权限，不能参与自动切换 |
| `--reviewer dsh` | 可选另一客户端独立复核。DSH 只读，超出 24,000 字节或包含二进制的差异需改用 Codex 或人工复核 |
| `--level 0` | 新任务选择「只读调研」，跳过规划，直接出报告。已有任务沿用原协作方式 |
| `--check` | 新任务的验收条件，每个非空行算一项。省略时按目标逐行核对 |
| `--resume` | 按任务号复用已完成的步骤或继续复核。写模式要重填原验证命令 |
| `--allow-fallback dsh` | 另授权 DSH 读取相关项目内容，参与只读步骤和未指定客户端的复核。指定的 `--reviewer` 优先 |
| `--stall-seconds 90` | 静默 90 秒时提醒。设为 0 只监测连续四次相同操作与结果。提醒不会中止会话 |
| `--auto-finish` | 仅新建任务可用。授权独立复核通过后验收候选文件，仍不修改原工作区 |
| `--jobs 2 --max-calls 9 --retries 1 --timeout 240` | 默认并发量、总调用上限、共享重试次数和单次调用或验证超时秒数 |
| `--max-tokens 20000` | 支持 Codex 和按协议报告用量的自定义程序。串行执行，达到阈值或用量未知就不再调用，单次可能超额。执行、复核或备选含 DSH 时请改用 `--max-calls` |

### 中断后继续

先用 `list 5` 核对任务和停写状态。有可用断点时，例如原任务是只读分析，可执行 `run 5 --agent codex --resume`。改用 `--agent dsh` 会将相关项目内容交给 DSH，仅适用于没有 Token 阈值的只读任务。续作继承已用预算，不能借此提高上限，也不会自动终验。

断点保存在项目库，包含计划、已完成步骤的结果和临时补丁。续作会核对原提交、验证命令、范围、交付和计量。普通留言不会打断执行。其他会话重新领取、风险升级或交付变化都会使旧断点失效。进程意外退出且仍占用范围时，先确认进程确已终止、写权限已收回，再由原统筹会话按[工作流手册](Agent开发工作流.md)执行 `recover --confirmed-stopped`。

### 复核与协作成效

自动复核按交付标识和验收项逐条检查方法、预期值、实测值和通过状态。缺项、结果不一致或仍有未验证项时暂停。长证据可在控制台复核记录中展开。格式校验无法证明模型确实执行了检查，关键改动仍应复跑测试。

在控制台点「协作成效」或运行 `python3 -B agent_ensemble/cli.py --project "/目标项目绝对路径" insights`，可查看首次通过率、已记录用量、方法试用和最近失败任务。未计量用量单独标注。未经复核的成功和外部故障不算质量通过。

展开「同类任务基准」，或运行 `python3 -B agent_ensemble/cli.py --project "$PROJECT" benchmark --window 5`。按读写方式和协作方式分组，比较最近与此前各 5 项已验收、有评分的任务。可把窗口改为 1 至 100。此查询不调用模型。

- **读懂数字**　先看首次通过率，再看每项 Token。样本不足、通过率下降或计量不全时不判定节省。跨模式或跨执行批次重新领取且无法核对总用量的任务不参与比较。用时是各执行器耗时之和，并行时可能长于实际等待时间。
- **减少重复**　只向下游传递依赖结果。内容完全相同的摘要合并一次，保留每条来源编号。评审保留逐项验收条件。历史趋势会受任务难度影响，不能直接证明换用某个方法节省了多少 Token。
- **经验**　按项目、读写方式、协作方式和职责记录。只在内置方法中选择。首次成功的方法成为基线，新方法首次通过后还要在另外两项任务中通过。连续两次失败时停用，有可用旧方法时回退。
- **分配**　默认只使用指定客户端。授权备选后，先检查可执行文件和 DSH 所需环境变量，不验证登录。每个可用客户端至少有两条可比样本才按近期表现选择。先比通过率，再比每次成功的 Token 消耗，计量不全时参考用时。并发受依赖和预算限制，近期出现质量问题会降低并发，恢复后最多回到 `--jobs` 指定值。

<details>
<summary>使用条件、失败处理和验收边界</summary>

- 需要 macOS 或 Linux、Python 3.9+、Git 2.29+ 和选定的 CLI。本机 Codex 沿用登录，自动执行忽略用户配置。DSH 使用临时配置，需在环境中提供 `DEEPSEEK_API_KEY`。请重建并更新所有客户端，避免旧版本绕过新版校验。
- 只复制当前提交，拒绝脏工作区、软链接、子模块和受保护的配置（如 `.env`、`.codex`）。依赖需预先可用。临时 Git 副本用于隔离文件改动，**验证命令以本机用户权限运行候选代码**。只在可信项目使用。验证参数不经 shell 解释，失败日志节选可能送给模型，避免包含秘密。
- 执行会话只能交付计划内文件。补丁大小上限为 5 MiB（含二进制内容）。验证失败或复核退回时，预算内由新会话按反例修正。高影响、范围冲突、重复交付、用量异常或证据缺失时暂停并保留记录。用 `list 任务号` 查看下一步。遇到中断，先确认原会话已停止写入再接手。
- 默认由最初统筹任务的会话验收。在控制台核对文件摘要、验收条件和复验结果。对应交付的 `delivery` 与 `artifact` 必须同时匹配，普通留言不会使交付失效。重新交付后，旧审批不能抵用。系统只能核对人工登记的版本，无法代替实际复验。
- 对补丁，在目标项目下先确认 `git rev-parse HEAD` 与 `base` 相同，核对摘要并运行 `git apply --check "/候选补丁路径"`。这只检查能否应用。是否合入由统筹决定。

</details>

## 如何分工

先看要改哪里、谁能验证，再选协作方式。界面显示中文名称，命令行 `--level` 和 MCP 的 `level` 字段沿用数字，例如「独立复核」填 `2`。

| 协作方式 | 什么时候选 | 示例 | 编号 |
| --- | --- | --- | --- |
| **只读调研** | 只查依据或定位问题，不改文件 | 比较前端图表库 | L0 |
| **局部修改** | 范围明确、易回退，能自行验证 | 修正空日志提示 | L1 |
| **独立复核** | 改动虽集中，仍需另一会话独立复验 | 检查退出码 0 是否被误判 | L2 |
| **跨模块协作** | 多处需协调接口或顺序，互测后再独立复核 | 日志流保留原编号，时间线按编号去重 | L3 |

**高影响单独判断。** 涉及生产数据、权限或难以回退的操作，即使只改一行，也要勾选「高影响」，在开工和终验前增加独立监督。自主执行生成的候选补丁一律需要独立复核。

![只读调研和局部修改的常规首次交付由统筹验收。独立复核和跨模块协作需先由未参与实现的会话复验。高影响任务还需开工核验与终验核验。](docs/workflow.svg)

- **按需拆分。** 两项工作能独立推进、分别验收时，在执行中的父任务里点「拆分任务」。全部子任务验收后，父任务才能交付。
- **直接交接。** 用「回应这条记录」补充证据。共用问题查一次，各入口分别验证。同一个 `scope` 同时只允许一个会话写入，换人前先停写，再释放范围。
- **返工后重新复核。** 任何任务退回后都要请未参与实现的同伴复验。累计退回两次或主动升级风险时，加入独立监督。

[角色与恢复规则](Agent开发工作流.md) · [协作技能](.agents/skills/agent-ensemble/SKILL.md) · [交接与验收示例](docs/workflows.md)

## Codex 原生插件

**只用 Codex 时选轻量版。** 它保留协作技能、任务查询、创建和推进三个工具，以及相同的监督与复核规则。Web 后台和自主执行可以单独使用单文件包。需要插件目录内也有完整 CLI 时选完整版。两个版本共用插件名，任选其一，分开解压。切换版本后请新开会话。

需要支持 `codex plugin` 的 Codex CLI，已用 0.179 在隔离配置中验证。**每个 Codex 用户配置同时绑定一个项目**，该配置下的其他会话也能访问它。在仓库根目录运行，把路径换成控制台使用的同一目录。

```sh
python3 -B tools/codex_plugin.py install --mcp-only --project "/目标项目绝对路径"
codex plugin list --marketplace agent-ensemble-local
```

新开 Codex 会话，选择「万籁有声 · Agent Ensemble」，试试下面这句话。

> 只读查看绑定项目，列出待复核的任务、最近一次交付和还缺的证据。先不要改代码。

<details>
<summary>ZIP 安装、换绑、升级和卸载</summary>

- 从源码安装完整版时省略 `--mcp-only`。解压[自行构建的插件包](#验证与数据) `agent-ensemble-codex-mcp.zip` 或 `agent-ensemble-codex.zip` 后进入 `agent-ensemble-codex`，执行 `python3 install.py install --project "/目标项目绝对路径"`。安装器会在当前 `CODEX_HOME` 注册本地市场，加载 `agent-ensemble:team-handoff` 技能与三个 MCP 工具。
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

接入后用 `agent_ensemble_list` 查重，`agent_ensemble_create` 创建任务，`agent_ensemble_step` 按最新 `rev` 推进。`rev` 是任务记录版本，代码版本需另行登记。旧版本写入会被拒绝。

## macOS 客户端

仅支持 **Apple 芯片、macOS 13+**，需本机 Python 3.9+。已有 `Agent-Ensemble-macOS-arm64.zip` 时，解压后打开「万籁有声.app」并选择项目目录。也可在装有 Xcode 或命令行开发工具的 Mac 上从源码构建。

```sh
bash macos/build.sh dist
```

打开 `dist/万籁有声.app`，首次连接后按[设置向导](macos/README.md)检查环境，按需确认安装轻量插件。按 `⌘ ,` 重新打开设置。「最近项目」可在 6 个目录间切换，切换时保留原 Codex 绑定。应用内置服务和控制台，当前构建使用本机临时签名，未经 Apple 公证。

## 验证与数据

完整单文件包可按[离线增量更新说明](docs/updates.md)校验基线与目标，写入新文件并保留旧包以便回退。Mac 与插件分别重新安装。切换前备份任务库，等待在途操作结束并停止旧服务。

<details>
<summary>用临时任务库跑通一次独立复核，无需调用模型</summary>

在仓库根目录使用 Bash 或 Zsh。三个本机署名只用于演示。

```sh
(
  set -eu
  AGENT_ENSEMBLE_HOME="$(mktemp -d)"
  export AGENT_ENSEMBLE_HOME
  agent_ensemble() { python3 -B agent_ensemble/cli.py "$@"; }
  agent_ensemble create '{"agent":"Local","ref":"lead","title":"修复重连后的重复日志","level":2,"check":"先接收 #41、#42，再重放 #42、#43，按编号各显示一次"}'
  agent_ensemble step '{"id":1,"rev":1,"agent":"Local","ref":"author","action":"claim","scope":"logs/timeline","note":"只改时间线合并逻辑"}'
  agent_ensemble step '{"id":1,"rev":2,"agent":"Local","ref":"author","action":"submit","artifact":"timeline-v2","note":"重连后编号依次为 #41、#42、#43"}'
  agent_ensemble step '{"id":1,"rev":3,"agent":"Local","ref":"reviewer","action":"approve","delivery":3,"artifact":"timeline-v2","note":"同文不同编号的两条日志都保留，重放的 #42 仅显示一次"}'
  agent_ensemble step '{"id":1,"rev":4,"agent":"Local","ref":"lead","action":"finish","delivery":3,"artifact":"timeline-v2","note":"重连前后记录完整，顺序正确"}'
  agent_ensemble list 1
  agent_ensemble report 1 > "$AGENT_ENSEMBLE_HOME/交接快照.html"
  echo "演示结果位于 $AGENT_ENSEMBLE_HOME"
)
```

最后应显示 `state` 为 `done`、`rev` 为 `5`。真实项目请用实际任务号和版本。`list 1 --after 3` 从任务 1 的第 4 条事件读起，每次最多 8 条。

</details>

<details>
<summary>运行测试，构建 CLI 与插件包</summary>

```sh
python3 -B -m unittest discover -s agent_ensemble -v
mkdir -p dist
python3 -B agent_ensemble/cli.py pack dist/agent-ensemble.pyz
python3 -B tools/codex_plugin.py build dist/agent-ensemble-codex.zip
python3 -B tools/codex_plugin.py build --mcp-only dist/agent-ensemble-codex-mcp.zip
```

打包目标文件须尚不存在。后台测试需要允许本机回环监听，否则会跳过。单文件包内置运行程序、控制台、离线演练、技能、手册和许可证。安装 Node.js 后可另运行 `node agent_ensemble/test_console.cjs` 检查预算切换、任务库路径与长列表逻辑。运行应用本身无需 Node.js。

</details>

- 每个项目的数据库单独存放在 `~/.local/state/agent-ensemble/`，也可通过 `AGENT_ENSEMBLE_HOME` 指定位置。已有旧库会沿用。各会话自行署名，`scope` 按名称判重，文件写权限由客户端控制。
- `report` 生成只读快照，`export` 导出会话索引。两者都含会话标识和摘要，分享前请检查。
- 本地服务与三个 MCP 工具只管理记录。显式使用 `ask codex` 或 `ask dsh` 会向相应模型提供上下文，可能产生费用。
