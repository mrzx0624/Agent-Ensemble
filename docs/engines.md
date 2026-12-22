# 本机执行器

`run` 会把任务要求和项目副本交给指定程序。所有执行器共用超时、进程取消、调用次数、会话去重和交付检查。仅 Codex 可在副本内生成候选补丁，仍须指定验证命令并独立复核。

| 执行器 | 选择方式 | 可用范围 | 用量 |
| --- | --- | --- | --- |
| Codex | `--agent codex` | 分析、生成补丁、复核 | 读取客户端返回的用量 |
| DSH | `--agent dsh` | 只读分析、小型文本补丁复核 | 使用调用上限 |
| 外部程序 | `--agent external --executor "/可信程序绝对路径"` | 只读分析、复核 | 每次必须申报 Token 总量 |

## 不调用模型的示例

在源码根目录执行。需要 macOS 或 Linux、Python 3.9+、Git，以及一个已有提交、工作区干净的可信 Git 项目。单文件包可将 `agent_ensemble/cli.py` 换成包的实际路径。

```sh
PROJECT="/项目绝对路径"
DEMO="$(mktemp -d)"
cat > "$DEMO/inspect" <<'PY'
#!/usr/bin/env python3
import json, sys, uuid
from pathlib import Path

req = json.load(sys.stdin)
if (req.get("protocol"), req.get("mode"), req.get("role")) != ("agent-ensemble/1", "read-only", "分析"):
    sys.exit(2)
count = sum(p.is_file() for p in Path(".").glob("*.py"))
print(json.dumps(dict(protocol=req["protocol"], session=str(uuid.uuid4()),
                      text=f"根目录有 {count} 个 Python 文件", tokens=0)))
PY
chmod 700 "$DEMO/inspect"
python3 -B agent_ensemble/cli.py --project "$PROJECT" run \
  --goal "统计根目录 Python 文件数" --level 0 --max-calls 1 \
  --agent external --executor "$DEMO/inspect"
```

示例只统计文件，不能承担规划和复核。只读调研会跳过规划，并在本机任务库登记报告，等待统筹验收。若系统路径没有 Python 3，请将示例首行的解释器改为可信 Python 3 的绝对路径。

## 接入协议

每次启动一个新进程，工作目录为本步骤的隔离副本。程序不接收命令行参数，标准输入为一条 UTF-8 JSON 消息，读到 EOF。标准输出只接受一个 JSON 对象。退出码非零表示调用失败。

```json
{"protocol":"agent-ensemble/1","mode":"read-only","role":"分析","prompt":"本次要求和可用依据"}
```

```json
{"protocol":"agent-ensemble/1","session":"session-01","text":"已核对的结果与遗留风险","tokens":0}
```

- 请求中的 `role` 为「规划」「分析」或「评审」。按 `prompt` 中的要求工作。规划和评审须把指定的 JSON 结果编码成 `text` 字符串。证据不充分时应明确退回。
- 响应只含以上四个字段。每次返回全新的真实会话 ID，长度 1–180，仅允许英文字母、数字及 `-_.@+~`。用量为非负整数，无模型的本地计算可填 0。缺少用量、重复字段、重复会话或协议错误都会停止。阈值在调用返回后核对，单次可能超额。
- 指定 `--reviewer external --executor "/可信程序绝对路径"` 可只交给它独立复核。涉及外部程序时不能开启 `--allow-fallback`。续作需重新指定程序，断点不保存授权路径。
- 只运行自己信任且位于项目目录外的程序。外部程序使用临时 HOME、临时目录和系统 PATH，不继承客户端凭据、代理或其他自定义环境变量。副本的越界改动不会合入。**外部程序仍以当前用户权限运行**，只读约定不能阻止恶意程序访问其他文件或网络。请自行核实程序、模型服务、实际用量与输出证据。

## 前置回执与局部返工

一次规划最多 12 步。`after` 是当前计划中较早的步骤编号，从 1 开始。手动拆分的 `depends_on` 使用真实任务编号，两类编号分别校验。

- 有后续依赖的步骤按提示在 `text` 内返回 JSON 字符串，完成时用 `{"status":"done","result":"核实了哪些证据"}`，受阻用 `{"status":"blocked","result":"缺少的条件"}`。只允许这两个字段。缺少回执不会放行下游。末端仍可返回纯文本，遇阻请以「受阻」开头。
- 独立复核退回时，除交付标识和反例，可加 `"failed_steps":[2]` 指出失败步骤。报告通过时不得同时列出失败步骤。
- 验证日志能按完整相对路径唯一定位写入步骤，或只有一个写入步骤时，可在原范围返工。下游按原依赖重做，各自沿用原权限。范围不确定时系统暂停，不会把整份计划的修改权合给一个会话。
- 阻塞回执不自动重试。普通客户端断线在重试额度用尽后可保留其他成果。权限变化、基线变化、外部程序协议异常或预算无法核对等情况仍会停止整轮。所有回执仅说明执行器申报的结果，关键结论须用实际证据复验。

## 复核成本

调度只发送本步骤依赖的结果。完全相同的上游结果共用一份摘要，同时列出各自的来源编号。评审保留总目标、交接要求和编号验收项，去掉与验收条件完全相同的重复目标。所有原始交接记录保留。使用 `insights` 对比每次成功交付的已知用量、未知用量和失败次数，质量不稳定时优先检查复核结果。
