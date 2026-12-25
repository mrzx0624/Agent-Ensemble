<p align="center">
  <img src="万籁有声.svg" width="60" height="60" alt="">
</p>
<h1 align="center">万籁有声 · Agent Ensemble</h1>
<p align="center"><strong>用一句话发起开发任务，在本机查看角色分工、实时对话和独立复核结果。</strong></p>
<p align="center">
  <a href="#快速开始">快速开始</a> ·
  <a href="#查看分工与交接">分工示例</a> ·
  <a href="#macos-客户端">macOS</a> ·
  <a href="#codex-原生插件">Codex 插件</a> ·
  <a href="#dsh-与其他-agent">DSH</a> ·
  <a href="docs/guide.md">使用指南</a>
</p>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/home-dark.jpg">
  <img src="docs/home-light.jpg" width="100%" alt="万籁有声 Mac 启动页。左侧是五位示例角色，右侧可打开文件夹、新建项目，或从 Codex、DSH 和最近项目进入。">
</picture>
<p align="center"><sub>Mac 启动页，使用示例项目。<a href="docs/home-light.jpg">浅色</a> · <a href="docs/home-dark.jpg">深色</a></sub></p>

你选择项目和 Agent，万籁有声根据需求安排工作。简单问题可以直接分析，涉及多个模块时按依赖拆分、并行处理。普通独立任务通过另一个会话的复核后，控制台会直接展示报告或候选补丁。**是否合入代码，由你决定。**

## 快速开始

| 想做什么 | 从这里开始 |
| --- | --- |
| 先体验一次协作 | 下载 [万籁有声.html](万籁有声.html) 原文件，用浏览器打开。演练使用示例数据，不调用模型 |
| 管理本机任务 | 启动下方的独立后台，在 Web 控制台发起任务、查看对话和结果 |
| 在 Mac 上使用 | [构建或打开客户端](#macos-客户端)，从 Codex、DSH、最近项目或本机文件夹进入 |
| 在已有会话中协作 | 安装 [Codex 原生插件](#codex-原生插件)，或给 [DSH 等客户端](#dsh-与其他-agent) 配置 MCP |

**启动 Web 控制台**需要 Python 3.9 或更高版本，无需安装第三方 Python 包。以下命令以本仓库为示例。要处理其他项目，把最后一行的 `"$PWD"` 换成目标目录的绝对路径。

```sh
git clone https://github.com/mrzx0624/Agent-Ensemble.git
cd Agent-Ensemble
python3 -B agent_ensemble/cli.py --project "$PWD" start
```

打开终端返回的完整 `url`。后台只监听本机，链接含临时访问凭据，请勿分享。查看任务和仅登记需求无需模型。

**首次执行前**，请先[配置所选客户端](docs/guide.md#自主执行)。Mac 上可使用已有的 Codex 登录或 API Key。DSH 使用 `DEEPSEEK_API_KEY`。调用模型可能产生费用。

<details>
<summary>单文件运行、查看状态与停止后台</summary>

在源码根目录选择尚不存在的输出文件。打包后只需携带 `agent-ensemble.pyz` 和本机 Python 环境即可启动控制台。

```sh
mkdir -p dist
python3 -B agent_ensemble/cli.py pack dist/agent-ensemble.pyz
python3 dist/agent-ensemble.pyz --project "/目标项目绝对路径" start
```

将 `start` 换成 `status` 可查看进程和私有链接，换成 `stop` 可停止该项目后台。停止服务会保留任务。参见[后台管理与排查](docs/guide.md#后台管理)和[单文件包更新](docs/updates.md)。

</details>

### 新建项目

在 Mac 启动页点「新建项目」或按 `⌘N`，选择保存位置并命名。默认创建本地 Git 仓库和一次空提交。也可以取消勾选，只建空目录。已有项目可直接拖入启动页，或从 [Agent 项目列表](docs/guide.md#打开已有项目)打开。

### 一句话发起任务

从 Codex 或 DSH 打开项目后，会沿用你选定的 Agent。直接打开文件夹时，在输入框下方选一次。输入需求，**按回车提交**，用 `Shift + 回车` 换行。系统会整理任务名、预期交付和验收条件。

| 在输入框里写 | 会得到什么 |
| --- | --- |
| 为什么重连后同一条日志出现两次？给出复现步骤。 | 只读分析，列出原因和依据。普通文件夹也能提问 |
| 修复重连后的重复日志，补充回归测试。 | Codex 在隔离副本生成候选补丁。DSH 提供只读建议和验证步骤 |
| 仅登记，修复重连后的重复日志。 | 保存任务，留给已有会话继续，不调用模型 |

生成补丁需要**有提交且工作区干净的 Git 仓库根目录**。快捷发起时，默认差异检查只检查空白错误和冲突标记。要确保运行指定测试，请使用[自定义验证命令](docs/guide.md#终端参数)，并核对实际结果。

### 查看分工与交接

假设首次收到日志 `#41、#42`，重连后又收到 `#42、#43`。即使 `#43` 和 `#42` 正文相同，也要保留两条。最终应依次显示 `#41、#42、#43`，每个编号只出现一次。

![跨模块分工示例。知微分析后，行简核对编号，修远修改时间线，观澜准备样例。合川集成验证，明澈独立复核。](docs/workflow.svg)

如果日志编号已经稳定，只改时间线即可。上图展示需要同时核对两个模块的情况，实际角色随任务变化。可在[交接示例](docs/workflows.md)中查看样例、依赖和复核依据。

- **看对话**　默认显示组织架构。点图中或左侧的角色查看问题、回复和工具进度。多会话可从右侧切换，双击角色或按 `Esc` 返回全图。
- **调整方向**　选中正在工作的角色，补充要求，或更换模型和推理强度。调整会另用一次调用重做当前步骤，丢弃该步的临时改动。其他并行分工继续执行。
- **查看结果**　「回复完成」只表示该角色已答复。任务完成后，点「查看结果」核对报告、补丁和验证依据。展开「交接记录」可追溯来源。

## 自主执行

Mac 与 Web 默认最多调用模型 9 次，规划、重试、返工和复核都计入预算。系统在所选 Agent 内按职责、复杂度和执行结果[调整模型与推理强度](docs/engines.md#模型与推理强度)。独立复核使用新的会话。生产部署等高影响任务需要先经过监督。

| 任务状态 | 可以做什么 |
| --- | --- |
| 任务已保存，尚未执行 | 检查 Agent、登录状态和项目目录，修正后在原任务点「开始执行」 |
| 待你回复 | 在任务底部补充缺失信息，按回车继续 |
| 已暂停 | 点「恢复任务」，系统核对项目和断点，复用仍然有效的步骤 |
| 执行中断 | 查看中断原因，按提示选择「继续规划」「继续执行」或「继续复核」 |
| 复核发现问题 | 系统在预算内重做能定位的问题步骤及其下游，保留无关成果，重新验证 |
| 已完成 | 查看报告或候选补丁。归档后仍可查阅记录 |

[暂停、终止与回收站](docs/guide.md#任务控制) · [断点与恢复](docs/guide.md#处理执行中断) · [待办与追溯](docs/guide.md#待办与追溯) · [跨模块协作](docs/guide.md#跨模块协作) · [复核与用量](docs/guide.md#复核与协作成效)

## macOS 客户端

支持 Apple 芯片 Mac、macOS 13 及以上，需要本机 Python 3.9 或更高版本。已有 `Agent-Ensemble-macOS-arm64.zip` 时，解压并打开「万籁有声.app」。从源码构建需要 Xcode 或命令行开发工具。

```sh
bash macos/build.sh dist
```

在访达打开 `dist/万籁有声.app`。应用内置后台和控制台，使用本机临时签名，未经 Apple 公证。点启动页左上角的外观菜单，可选择自动、浅色或深色。

关闭窗口后任务继续运行。按 `⌘Q` 退出时，应用会停止由它启动的项目服务。独立启动的后台需单独停止。详见 [Mac 设置与常见问题](macos/README.md)。

## Codex 原生插件

在仓库根目录运行以下命令。需要支持 `codex plugin` 的 Codex CLI。每个 Codex 用户配置同时绑定一个项目，切换 Mac 窗口中的项目不会改变插件绑定。

```sh
python3 -B tools/codex_plugin.py install --mcp-only --project "/目标项目绝对路径"
codex plugin list --marketplace agent-ensemble-local
```

新开会话，选择「万籁有声 · Agent Ensemble」，试试这句话。

> 只读查看绑定项目，列出待复核的任务、最近一次交付和还缺的证据。

插件提供查询、创建和推进任务的 MCP 工具。通过插件登记任务不会自动启动模型。需要自主执行时，在同一目录打开 Mac 或 Web 控制台。[插件安装、换绑与卸载](docs/guide.md#codex-原生插件)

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
