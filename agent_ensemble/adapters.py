"""本机 CLI 适配器。提示走 stdin，自动编排使用独立的新会话。"""

import json
import os
import re
import selectors
import shutil
import signal
import subprocess
import tempfile
import time
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Callable

import codex_auth
from conversations import CODEX_TOOLS, EXTERNAL_SESSION, ClientBlocked, client_error, incomplete, reconnect
from inference import DSH, EFFORTS, MODEL_ID
from process_scope import client_command, scoped_command


_BUNDLED = {
    "codex": "/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex",
    "dsh": "/Applications/DeepSeek Harness.app/Contents/Resources/runtime/cli/bin/dsh",
}
_ARGS = {
    "dsh": ("headless", "--permission-mode", "read-only", "--approval-policy", "never", "--json", "-"),
}

PROTOCOL = "agent-ensemble/1"
_MAX_OUTPUT = 8 * 1024 * 1024
_DSH_DISABLED = (
    "tool-agent-team", "tool-subagent", "tool-subagent-fork", "tool-subagent-control",
    "tool-workflow", "tool-goal", "tool-jobs", "tool-bash", "tool-pwsh",
    "tool-web", "web-search-deepseek", "web-deepseek-api", "web-fetch-http",
    "tool-skill", "upstream-skills", "session-title-llm",
)


def doctor(selected=None) -> dict:
    """只检查可执行文件，优先使用 PATH。"""
    paths = {}
    search = os.pathsep.join(p for p in os.get_exec_path() if os.path.isabs(p))
    for agent, bundled in _BUNDLED.items():
        if selected is not None and selected != agent:
            continue
        path = shutil.which(agent, path=search) or shutil.which(bundled)
        paths[agent] = os.path.abspath(path) if path else None
    return paths


def _answer(agent, output, *, metered=False):
    ref = text = tokens = None
    actual = {}
    pending, steps, complete = set(), {}, True
    start, ref_key = ("thread.started", "thread_id") if agent == "codex" else ("session", "sessionId")
    metadata = (start, "turn.started", "turn.completed") if agent == "codex" else (start, "final")
    done = False
    for line in output.split(b"\n"):
        if not line.strip():
            continue
        event = json.loads(line.decode("utf-8"))
        kind = event["type"]
        if ref is not None and event.get(ref_key, ref) != ref:
            raise ValueError
        if not done and agent == "codex" and reconnect(event):
            # Codex 会先报告断流再重连。仍须收到同一轮的完整消息和 turn.completed。
            text = None
            continue
        if done or not isinstance(kind, str) or kind in ("error", "turn.failed"):
            raise ValueError
        if kind in metadata:
            # 只认客户端事件的元数据，不从模型正文或工具输出中猜测。
            model = event.get("model")
            effort = event.get("reasoning_effort", event.get("reasoningEffort"))
            if isinstance(model, str) and MODEL_ID.fullmatch(model):
                if model != actual.get("actual_model"):
                    actual.pop("actual_effort", None)
                actual["actual_model"] = model
            if effort in (*EFFORTS, "off", "minimal", "ultra", "persistent"):
                actual["actual_effort"] = effort
        if kind == start:
            if ref is not None or not isinstance(event[ref_key], str) or not event[ref_key].strip():
                raise ValueError
            ref = event[ref_key]
            continue
        if agent == "codex":
            if kind == "turn.started":
                text = None
            elif kind in ("item.started", "item.updated", "item.completed"):
                item = event["item"]
                if item["type"] in CODEX_TOOLS:
                    text = None  # 工具在此前回复之后执行，仍需等待包含执行结果的新答复。
                    continue
                if item["type"] != "agent_message":
                    continue
                if ref is None:
                    raise ValueError
                # 正在更新的片段和公开进度均不是最终交付，不能退回上一次答复。
                final = (kind=="item.completed" and item.get("phase") in (None,"final_answer")
                         and item.get("role") in (None,"assistant") and not incomplete(event) and not incomplete(item))
                text = item["text"] if final else None
            elif kind == "turn.completed":
                if incomplete(event):
                    raise ValueError
                usage = event.get("usage")
                if isinstance(usage, dict):
                    counts = usage.get("input_tokens"), usage.get("output_tokens")
                    if all(type(x) is int and x >= 0 for x in counts):
                        tokens = sum(counts)  # input_tokens 包含缓存输入
                done = True
        elif kind == "status" and event.get("phase") in ("step_start", "step_end"):
            key = event.get("turn"), event.get("step")
            if not all(type(n) is int for n in key) or key in steps:
                complete = False
            elif event["phase"] == "step_start":
                complete &= key not in pending
                pending.add(key)
            else:
                usage = event.get("usage")
                total = usage.get("totalTokens") if isinstance(usage, dict) else None
                if key not in pending or type(total) is not int or not 0 <= total < 2**53:
                    complete = False
                else:
                    pending.remove(key)
                    steps[key] = total
        elif kind == "final":
            if (event["reason"]["kind"] != "completed" or incomplete(event)
                    or event.get("role") not in (None,"assistant") or event.get("phase") not in (None,"final_answer")):
                raise ValueError
            if complete and steps and not pending:
                tokens = sum(steps.values())
            text, done = event["text"], True
    if not done or not all(isinstance(s, str) and s.strip().encode("utf-8") for s in (ref, text)):
        raise ValueError
    result = {"agent": "Codex" if agent == "codex" else "DSH", "ref": ref, "text": text}
    if metered:
        result["tokens"] = tokens
        result.update(actual)
    return result


def external_program(path, project):
    """只使用用户在本次运行显式指定的路径，不扫描项目或搜索 PATH。"""
    if not path or not Path(path).is_absolute():
        raise ValueError("请用 --executor 指定可信程序的绝对路径")
    try:
        root = project.resolve()
        exe = Path(path).resolve(strict=True)
        if (not exe.is_file() or not os.access(exe, os.X_OK)
                or Path(path).is_relative_to(root) or exe.is_relative_to(root)):
            raise ValueError("外部执行器须是项目外的可执行文件")
    except (OSError, RuntimeError) as exc:
        raise ValueError("无法读取指定的外部执行器") from exc
    return exe


def _executable(agent, project, prompt, timeout, executor=None, sources=(), *, client=None):
    if agent not in ENGINES or not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("请指定受支持的客户端并提供非空咨询内容")
    if not isinstance(project, Path) or not project.is_dir():
        raise ValueError("请指定有效的咨询项目目录")
    if type(timeout) is not int or timeout <= 0:
        raise ValueError("咨询超时秒数必须为正整数")
    if os.environ.get("AGENT_ENSEMBLE_ASK_ACTIVE") or os.environ.get("WANLAI_ASK_ACTIVE"):
        raise ValueError("咨询进程不能再次发起咨询")
    if agent == "external":
        return external_program(executor, project)
    if executor is not None:
        raise ValueError("仅 external 可指定执行器路径")
    exe = client or doctor(agent)[agent]
    if not exe:
        raise ValueError(f"未找到 {agent} 可执行文件")
    path = Path(exe)
    real = path.resolve(strict=True)
    if any(path.is_relative_to(root) or real.is_relative_to(root) for root in (project.resolve(), *sources)):
        raise ValueError("不能把项目内程序作为模型客户端")
    return str(real)


def ask(agent: str, project: Path, prompt: str, timeout: int, *, sources=()) -> dict:
    """在项目目录执行一次只读咨询，只接受正常结束的完整答复。"""
    result = run_agent(agent, project, prompt, timeout, sources=sources)
    return {key: result[key] for key in ("agent", "ref", "text")}


def _native_request(agent, project, write, tmp, prompt, role, inference=None, *, auth=None):
    """不接续现有会话，不携带父进程的项目、插件或工具设置。"""
    mode = "workspace-write" if write else "read-only"
    model, effort = ((inference or {}).get(k, "") for k in ("model", "effort"))
    # 认证来源在本次执行内固定。使用登录时不注入环境密钥。
    env = {}
    if agent == "codex":
        if (project / ".codex/config.toml").exists():
            raise ValueError("自动执行目录含 Codex 项目配置，无法保证工具隔离")
        env["CODEX_HOME"] = str(Path(tmp).resolve())
        if auth is not None:
            if not auth.selected or auth.variable and not os.environ.get(auth.variable, "").strip():
                raise ValueError("Codex 认证方式不可用，请重新检测")
            if auth.variable:
                env["CODEX_API_KEY"] = os.environ[auth.variable].strip()
        else:
            key = os.environ.get("CODEX_API_KEY") or os.environ.get("OPENAI_API_KEY")
            if key:
                env["CODEX_API_KEY"] = key
        if auth and auth.client:
            # 登录只用于认证。临时权限不应被写入用户的 Codex 历史。
            scope = ["--ignore-rules", "--strict-config", *codex_auth.permissions(auth, Path(tmp).resolve(), write),
                     "-c", "memories.use_memories=false", "-c", "memories.generate_memories=false"]
        else:
            scope = ["--sandbox", mode, "-c", "sandbox_workspace_write.network_access=false",
                     "-c", "sandbox_workspace_write.exclude_tmpdir_env_var=true",
                     "-c", "sandbox_workspace_write.exclude_slash_tmp=true"]
        args = ["--no-daemon", "--ask-for-approval", "never", "exec", "--json", "--ephemeral",
                "--skip-git-repo-check", "--ignore-user-config", *scope,
                "--no-subagents", "--disable", "multi_agent_v2", "--disable", "multi_agent",
                "--disable", "plugins", "--disable", "apps", "--disable", "hooks",
                "--disable", "external_agent_memory_import", "-c", 'web_search="disabled"',
                "-c", 'shell_environment_policy.inherit="core"',
                "-c", 'shell_environment_policy.exclude=["CODEX_API_KEY","OPENAI_API_KEY"]',
                "-c", 'shell_environment_policy.set.AGENT_ENSEMBLE_ASK_ACTIVE="1"', "-"]
        if model or effort:
            if not MODEL_ID.fullmatch(model) or effort not in EFFORTS:
                raise ValueError("无效的 Codex 模型或强度")
            args[-1:-1] = ["--model", model, "-c", 'model_reasoning_effort="'+effort+'"']
    else:
        # headless 会加载调用目录的 .env，不能让项目文件选择模型路由或凭据。
        if (project / ".env").exists():
            raise ValueError("自动执行目录含 .env，无法隔离 DSH 配置")
        env.update(DSH_HOME=tmp, DSH_PERMISSION_MODE="read-only")
        if os.environ.get("DEEPSEEK_API_KEY"):
            env["DEEPSEEK_API_KEY"] = os.environ["DEEPSEEK_API_KEY"]
        patch = Path(tmp) / "headless.yml"
        overlay = [dict(id=k, disabled=True) for k in _DSH_DISABLED]
        if model or effort:
            if (model, effort) not in DSH:
                raise ValueError("无效的 DSH 模型或强度")
            overlay.append(dict(id="agent-default-model", config=dict(
                provider="deepseek-official", model=model, reasoningEffort=effort)))
        patch.write_text(json.dumps(overlay), encoding="utf-8")
        args = ["headless", "--patch", str(patch), *_ARGS["dsh"][1:]]
    return args, env, prompt.encode("utf-8")


def _external_request(project, write, tmp, prompt, role, inference=None):
    # 绝不继承账号、代理、密钥、PATH、项目配置或用户的语言运行时启动项。
    data = dict(protocol=PROTOCOL, mode="read-only", role=role, prompt=prompt)
    return [], {}, (json.dumps(data, ensure_ascii=False, separators=(",", ":"))+"\n").encode()


def _external_answer(output):
    def unique(pairs):
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError
        return fields

    data = json.loads(output.decode("utf-8"), object_pairs_hook=unique)
    if (type(data) is not dict or data.keys() != {"protocol", "session", "text", "tokens"}
            or data["protocol"] != PROTOCOL or not isinstance(data["session"], str)
            or not EXTERNAL_SESSION.fullmatch(data["session"])
            or not isinstance(data["text"], str) or not data["text"].strip().encode()
            or "\0" in data["text"] or type(data["tokens"]) is not int
            or not 0 <= data["tokens"] < 2**53):
        raise ValueError
    return dict(agent="External", ref=data["session"], text=data["text"], tokens=data["tokens"])


@dataclass(frozen=True)
class Engine:
    prepare: Callable  # 独立副本、写权限、临时目录、提示、角色 → 参数、环境、stdin
    decode: Callable   # stdout → agent、ref、text、tokens
    writable: bool = False
    metered: bool = False


ENGINES = {
    "codex": Engine(partial(_native_request, "codex"), partial(_answer, "codex", metered=True),
                    writable=True, metered=True),
    "dsh": Engine(partial(_native_request, "dsh"), partial(_answer, "dsh", metered=True)),
    "external": Engine(_external_request, _external_answer, metered=True),
}
WRITABLE = frozenset(k for k, engine in ENGINES.items() if engine.writable)
METERED = frozenset(k for k, engine in ENGINES.items() if engine.metered)


class _Progress:
    """旁路观察 JSONL。只提醒，不改变客户端的终态、硬超时或取消条件。"""
    def __init__(self, notify, stall_seconds, conversation=None):
        self.notify, self.stall = notify, stall_seconds
        self.conversation, self.problem = conversation, None
        self.reconnecting = False
        self.last = time.monotonic()
        self.buffer = bytearray()
        self.calls = {}
        self.previous = self.last_id = self.alert = None
        self.count = 0

    def warn(self, reason, message):
        if self.alert is None:
            self.alert = reason
            try:
                if self.conversation:
                    self.conversation.add("status",message)
                if self.notify:
                    self.notify(message)
            except Exception:
                pass  # 提醒发送失败不能中止工作或触发模型重试。

    def wait(self):
        if self.conversation:
            self.conversation.flush()
        if self.stall and not self.alert:
            delay = self.last + self.stall - time.monotonic()
            if delay > 0:
                return min(delay, .1)
            self.warn("silence", f"会话已静默 {self.stall:g} 秒，仍在等待客户端返回。")
        return .1

    def operation(self, event):
        # DSH 将调用和结果分开发送。Codex 的启动和结束包含同一命令，只计结束。
        kind = event["type"]
        if kind == "tool_call":
            self.calls[event["callId"]] = (event["tool"], event["input"])
        elif kind == "tool_result":
            call = self.calls.pop(event["callId"], None)
            if call:
                return call, event.get("status"), event["result"], event.get("error")
        elif kind == "item.completed":
            item = event["item"]
            if item["type"] == "command_execution" and item["command"]:
                return item["command"], item.get("exit_code"), item.get("aggregated_output")
            if item["type"] == "mcp_tool_call" and item["tool"]:
                return item["server"], item["tool"], item["arguments"], item.get("result"), item.get("error")
            if item["type"] == "file_change" and item.get("status") == "completed":
                self.previous = None  # 文件变化后再次运行同一命令是正常复验。
                self.alert = None

    def feed(self, chunk):
        self.buffer.extend(chunk)
        if b"\n" not in chunk:
            return
        lines = self.buffer.split(b"\n")
        self.buffer = lines.pop()
        for line in lines:
            try:
                event = json.loads(line.decode("utf-8"))
                if not isinstance(event, dict) or event.get("truncated"):
                    continue
                if self.conversation:
                    self.conversation.feed(event)
                if event.get("type") in ("error","turn.failed"):
                    # 部分客户端在明确错误后还会发一条笼统的 turn.failed。
                    if not isinstance(self.problem, ClientBlocked):
                        self.problem = client_error(event, stopped=True)
                        self.reconnecting = bool(reconnect(event))
                elif self.reconnecting and event.get("type") in ("turn.started","item.started","item.updated","item.completed"):
                    self.reconnecting, self.problem = False, None
                if event.get("type") in ("session","thread.started","turn.started","turn.completed","item.started",
                                          "item.completed","item.updated","text","tool_call","tool_result","final","status"):
                    self.last = time.monotonic()
                    if self.alert == "silence":
                        self.alert = None
                current = self.operation(event)
                if current is None:
                    continue
                ref = event["item"].get("id") if event["type"] == "item.completed" else event.get("callId")
                if ref and ref == self.last_id:
                    continue  # 同一操作的回放不算再次执行。
                self.last_id = ref
                if current != self.previous:
                    self.previous, self.count, self.alert = current, 0, None
                self.count += 1
                if self.count >= 4:
                    self.warn("repeat", "连续 4 次重复操作且结果相同，请核对进展或调整验证方法。")
            except (ValueError, KeyError, TypeError, RecursionError):
                continue  # 仍由 _answer 校验完整记录。


def _exchange(proc, data, timeout, cancel, progress=None, idle_timeout=None):
    """对 stdin 和 stdout 一并计时。即使对端不读提示或持续输出也能停止。"""
    deadline = time.monotonic() + timeout
    pending = memoryview(data)
    output = bytearray()
    with selectors.DefaultSelector() as poll:
        os.set_blocking(proc.stdin.fileno(), False)
        poll.register(proc.stdin, selectors.EVENT_WRITE)
        poll.register(proc.stdout, selectors.EVENT_READ)
        while True:
            if cancel is not None and cancel.is_set():
                raise ValueError("会话已取消")
            remaining = deadline - time.monotonic()
            if not poll.get_map() and proc.poll() is not None:
                break
            if remaining <= 0:
                raise ValueError(f"会话执行超时，已达 {timeout} 秒上限")
            if idle_timeout and progress and time.monotonic()-progress.last >= idle_timeout:
                raise ValueError(f"会话连续 {idle_timeout} 秒无新进展，已停止等待")
            for key, _ in poll.select(min(remaining, progress.wait() if progress else .1)):
                if key.fileobj is proc.stdin:
                    try:
                        pending = pending[os.write(key.fd, pending):]
                    except BlockingIOError:
                        continue
                    if not pending:
                        poll.unregister(proc.stdin)
                        proc.stdin.close()
                else:
                    chunk = os.read(key.fd, 65536)
                    if not chunk:
                        poll.unregister(proc.stdout)
                    if len(output) + len(chunk) > _MAX_OUTPUT:
                        raise ValueError("会话输出超过限制")
                    output.extend(chunk)
                    if progress and chunk:
                        progress.feed(chunk)
    # JSONL 的最后一行可以没有换行符。让会话记录与最终解析看到同一条结束事件。
    if progress and progress.buffer:
        progress.feed(b"\n")
    return output


def run_agent(agent: str, project: Path, prompt: str, timeout: int, *, write=False, cancel=None,
              on_alert=None, stall_seconds=90, executor=None, role="分析", inference=None, sources=(), auth=None,
              conversation=None, idle_timeout=None) -> dict:
    """在独立工作区运行新会话。提醒回调应及时返回，静默阈值设为 0 时只查重复操作。"""
    if os.name != "posix":
        raise ValueError("自动运行需要 POSIX 进程组支持")
    if type(write) is not bool or (write and agent not in WRITABLE):
        raise ValueError("当前客户端不支持隔离写入")
    if on_alert is not None and not callable(on_alert):
        raise ValueError("请提供可调用的提醒函数")
    if type(stall_seconds) not in (int, float) or not 0 <= stall_seconds < float("inf"):
        raise ValueError("静默阈值应为非负秒数")
    if cancel is not None and cancel.is_set():
        raise ValueError("会话已取消")
    if auth is not None and agent != "codex":
        raise ValueError("仅 Codex 支持指定认证方式")
    exe = _executable(agent, project, prompt, timeout, executor, sources, client=auth.client if auth else None)
    engine = ENGINES[agent]
    try:
        # 每个调用独享与副本平级的临时 HOME。任务和咨询均限定在本次项目的私有运行目录，
        # 不改进程级临时目录，否则并行任务可能把会话和缓存写入对方项目。
        parent = project.parent.resolve(strict=True)
        if project.is_symlink() or sources and (
                parent != project.parent.absolute() or not parent.name.startswith("ensemble-run-")
                or not any(parent.parent == root/".agent-ensemble" for root in sources)
                or parent.stat().st_mode & 0o077):
            raise ValueError("会话目录须位于项目内的私有运行目录")
        with tempfile.TemporaryDirectory(prefix="ensemble-cli-", dir=parent) as tmp:
            opts = {"auth": auth} if auth else {}
            args, client_env, data = engine.prepare(project, write, tmp, prompt, role, inference, **opts)
            if auth and auth.client:
                command, env = codex_auth.native_command(exe, args, project, tmp, write, auth)
            else:
                command, env = scoped_command([exe, *args], project, tmp, write=write, agent=agent)
            if cancel is not None and cancel.is_set():
                raise ValueError("会话已取消")
            with client_command(command, env, client_env) as launch, \
                    subprocess.Popen(launch[0], cwd=project, env=launch[1], pass_fds=launch[2], start_new_session=True,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL) as proc:
                try:
                    monitor = _Progress(on_alert, stall_seconds, conversation) if on_alert or conversation else None
                    output = _exchange(proc, data, timeout, cancel, monitor, idle_timeout)
                finally:
                    # 即便 CLI 先退出，同一进程组的后台工具也不得继续写入。
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f"{agent} 会话进程异常") from exc
    if proc.returncode:
        if monitor and monitor.problem:
            raise monitor.problem
        hint = {
            "codex": "请检查当前认证方式、可用额度与项目隔离支持，必要时重新登录 Codex",
            "dsh": "项目隔离不读取桌面登录，请检查 DEEPSEEK_API_KEY 与客户端支持",
            "external": "请检查程序是否独立可运行且遵守只读范围",
        }[agent]
        raise ValueError(f"{agent} 会话失败，退出码 {proc.returncode}。{hint}")
    try:
        return engine.decode(output)
    except (ValueError, KeyError, TypeError, RecursionError):
        if monitor and monitor.problem:
            raise monitor.problem from None
        raise ValueError(f"{agent} 未返回有效的完整答复") from None
