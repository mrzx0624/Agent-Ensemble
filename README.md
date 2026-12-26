<p align="center">
  <img src="万籁有声.svg" width="60" height="60" alt="">
</p>
<h1 align="center">万籁有声 · Agent Ensemble</h1>
<p align="center"><strong>用一句话发起开发任务，查看各角色的实时对话，拿到经过独立复核的报告或候选补丁。</strong></p>
<p align="center">
  <a href="#快速开始">快速开始</a> ·
  <a href="#平台支持">平台支持</a> ·
  <a href="#查看分工与交接">分工示例</a> ·
  <a href="#codex-原生插件">Codex 插件</a> ·
  <a href="#dsh-与其他-agent">DSH</a> ·
  <a href="docs/guide.md">使用指南</a>
</p>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/home-dark.jpg">
  <img src="docs/home-light.jpg" width="100%" alt="万籁有声启动页。左侧展示协作角色，右侧可新建项目、打开文件夹或选择已有工作空间。">
</picture>
<p align="center"><sub>桌面客户端 · <a href="docs/home-light.jpg">浅色</a> · <a href="docs/home-dark.jpg">深色</a></sub></p>

选择项目和 Agent，写下想解决的问题。万籁有声会整理验收条件，按任务复杂度安排分工。可独立推进的步骤并行执行，普通独立任务由另一个会话复核。**代码改动在隔离副本中完成，是否合入由你决定。**

## 快速开始

| 你的目标 | 从这里开始 |
| --- | --- |
| 先看一次完整协作 | 下载 [万籁有声.html](万籁有声.html) 原文件，用浏览器打开。离线演练使用示例数据，不调用模型 |
| 直接打开已有项目 | 用[桌面客户端](#桌面客户端)选择 Codex、DSH 工作空间或本机文件夹，也可以[新建项目](#新建项目) |
| 从浏览器执行任务 | 启动[独立后台与 Web 控制台](#web-控制台)，无需安装桌面客户端 |
| 在现有会话里交接 | 安装 [Codex 原生插件](#codex-原生插件)，或给 [DSH 等客户端](#dsh-与其他-agent) 配置 MCP |

### 平台支持

| 系统 | 桌面客户端 | 独立后台与 Web 控制台 | 自主执行 |
| --- | --- | --- | --- |
| macOS | [Apple 芯片，系统 13 及以上](docs/guide.md#桌面客户端) | 支持 | 需要系统沙箱 |
| Linux | 暂无 | 支持 | 需要可用的 `/usr/bin/bwrap` |
| Windows | 暂无 | 原生运行尚未验证 | 暂不支持原生执行 |

**Windows 用户**可以先用现代浏览器体验离线演练。演练不会连接本机 Agent 或执行真实项目任务。Codex 插件与 MCP 接入尚未在 Windows 上完成端到端验证。

### Web 控制台

在 macOS 或 Linux 上准备 Git 和 Python 3.9+。后台只用 Python 标准库，浏览任务和登记需求无需模型密钥。

```sh
git clone https://github.com/mrzx0624/Agent-Ensemble.git
cd Agent-Ensemble
PROJECT="$PWD"
python3 -B agent_ensemble/cli.py --project "$PROJECT" start
```

打开输出中的完整 `url`。链接只供本机访问，含临时凭据，请勿分享。上例用当前仓库体验，处理其他项目时将 `PROJECT` 改为目标目录的绝对路径。

<details>
<summary>查看状态、停止后台或打包为单文件</summary>

在同一终端执行对应命令。停止后台会保留任务记录。

```sh
python3 -B agent_ensemble/cli.py --project "$PROJECT" status
python3 -B agent_ensemble/cli.py --project "$PROJECT" stop
```

从源码打包时请选择尚不存在的输出文件。打包后，启动控制台只需要这个文件和 Python。

```sh
mkdir -p dist
python3 -B agent_ensemble/cli.py pack dist/agent-ensemble.pyz
python3 dist/agent-ensemble.pyz --project "$PROJECT" start
```

[后台管理与排查](docs/guide.md#后台管理) · [单文件包更新](docs/updates.md)

</details>

### 桌面客户端

桌面客户端内置后台和 Web 控制台。[安装或从源码构建](docs/guide.md#桌面客户端)后，可将文件夹拖到启动页，或从「最近项目」进入。若提示重新确认文件夹，请先核对完整路径。同名目录可能属于不同项目。

关闭窗口后任务继续运行。退出应用时，它启动的后台随之停止。独立启动的后台需单独停止。

### 新建项目

在启动页点「新建项目」，选择位置并命名。默认初始化 Git 仓库并创建一次空提交，也可取消勾选，只创建文件夹。[查看新建步骤](docs/guide.md#新建项目)

## 一句话发起任务

从工作空间打开项目会沿用对应的 Agent。直接打开文件夹时，首次使用先选一次。输入需求，按 **Enter** 提交，按 **Shift + Enter** 换行。

| 输入示例 | 预期结果 |
| --- | --- |
| 为什么重连后同一条日志出现两次？给出复现步骤。 | 只读分析，列出原因和依据。普通文件夹也能提问 |
| 修复重连后的重复日志，补充回归测试。 | Codex 生成候选补丁。DSH 提供只读建议和验证步骤 |
| 仅登记，修复重连后的重复日志。 | 保存任务，留给已有会话继续，不调用模型 |

**首次执行**需要 Git 2.29+。安装所选 Agent 的命令行客户端并[配置认证](docs/guide.md#自主执行)。Codex 可使用 API Key，符合条件时可沿用本机登录。DSH 使用 `DEEPSEEK_API_KEY`。调用模型可能产生费用。

**生成补丁**需要选择已有提交且工作区干净的 Git 仓库根目录。默认差异检查只检查空白错误和冲突标记。需要指定测试时，请使用[自定义验证命令](docs/guide.md#终端参数)，并核对实际结果。

## 查看分工与交接

以日志去重为例。首次收到 `#41、#42`，重连后收到 `#42、#43`。即使两条日志正文相同，只要编号不同就应保留。验收时应依次看到 `#41、#42、#43`，每个编号只出现一次。

![知微定位问题，行简核对编号，修远修改时间线，观澜准备样例。合川集成验证后，明澈独立复核。](docs/workflow.svg)

上图展示跨模块分工。若日志编号已经稳定，任务可缩小到只修改时间线。[查看交接示例和复核依据](docs/workflows.md)

| 想查看或调整 | 在任务中操作 |
| --- | --- |
| 角色对话 | 点架构图或左侧的角色，查看提问、公开进展和回复。连接与工具日志收在「运行详情」。按 Esc 返回架构 |
| 执行方向 | 给正在工作的角色补充要求，或调整模型与推理强度。该步骤会丢弃临时修改并额外调用一次模型，其他并行步骤继续 |
| 交付结果 | 点「查看结果」对照角色回复和报告或补丁。打开评审会话可查看各步骤的依据与返工原因 |
| Token 用量 | 展开「交接记录」，点「Token 用量」。统计包含调整后重做的调用，未回报的用量单独标注 |

**为什么在 Agent 客户端看不到子对话？** 自主执行时，角色使用独立的临时会话。万籁有声把公开对话保存在当前项目，不同步到个人客户端历史。打开原项目，在任务里点「查找对话」即可检索。

## 自主执行

控制台默认每项任务最多调用模型 9 次，规划、重试、返工和复核都计入预算。系统在选定的 Agent 内按职责、复杂度和执行结果[调整模型与推理强度](docs/engines.md#模型与推理强度)。生产部署等高影响任务需要独立监督。

**「回复完成」表示一个角色已经答复。整个任务是否完成，请看任务标题旁的状态。**

| 任务状态 | 下一步 |
| --- | --- |
| 已完成 | 查看复核通过的报告或候选补丁 |
| 已取消 | 主动取消后，可点「恢复任务」继续，或点「删除任务」移至回收站。复核前的报告仍可预览 |
| 已中断 | 核对中断原因，按提示继续规划、执行或复核 |
| 已暂停 | 点「恢复任务」，系统检查断点并复用有效步骤 |
| 待补充 | 在任务底部回复缺失的信息，按回车继续 |
| 待执行 | 检查 Agent、认证和项目目录，在原任务点「开始执行」 |

[任务控制与回收站](docs/guide.md#任务控制) · [断点与恢复](docs/guide.md#处理执行中断) · [待办与追溯](docs/guide.md#待办与追溯) · [跨模块协作](docs/guide.md#跨模块协作)

## Codex 原生插件

插件提供查询、创建和推进任务三个 MCP 工具。通过插件登记任务不会自动调用模型。需要自主执行时，可用桌面客户端或 Web 控制台打开同一项目。

使用支持 `codex plugin` 的 Codex CLI，在仓库根目录运行以下命令。

```sh
python3 -B tools/codex_plugin.py install --mcp-only --project "/目标项目绝对路径"
codex plugin list --marketplace agent-ensemble-local
```

新开会话，选择「万籁有声 · Agent Ensemble」，试试这句话。

> 只读查看绑定项目，列出待复核的任务、最近一次交付和还缺的证据。

每个 Codex 用户配置同时绑定一个项目。在桌面客户端切换项目不会改变插件绑定。[插件安装、换绑与卸载](docs/guide.md#codex-原生插件)

## DSH 与其他 Agent

DeepSeek Harness（DSH）支持只读执行和复核。若要在已有 DSH 会话中管理任务，运行下面的命令打印 MCP 配置。它不会直接修改客户端。

```sh
python3 -B agent_ensemble/cli.py --project "/目标项目绝对路径" config dsh
```

其他支持 stdio MCP 的客户端可将 `dsh` 换成 `generic`。另可接入符合[本机执行协议](docs/engines.md#接入协议)的自定义只读程序。[配置与接入说明](docs/guide.md#dsh-与其他-agent)

## 项目数据

任务、角色对话、断点、交付文件和执行临时副本都位于所选项目的 `.agent-ensemble/` 下。只读分析也需要在项目中保存任务记录。分享项目时，请排除这个目录。

执行时会向所选模型提供相关上下文。请只选择允许提供给模型的资料，不要在需求里填写密钥。旧全局任务库不会自动迁移，升级前请导出所需记录并停止旧服务。[数据位置与升级说明](docs/guide.md#项目数据)

## 文档与验证

[使用指南](docs/guide.md) · [工作流手册](Agent开发工作流.md) · [执行器](docs/engines.md) · [测试与构建](docs/guide.md#验证与数据) · [离线工程验收](docs/acceptance.md) · [MIT 许可](LICENSE)
