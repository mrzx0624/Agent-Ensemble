"""本机 CLI 适配器。提示走 stdin，自动编排使用独立的新会话。"""

import json
import os
import selectors
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path


_BUNDLED = {
    "codex": "/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex",
    "dsh": "/Applications/DeepSeek Harness.app/Contents/Resources/runtime/cli/bin/dsh",
}
_ARGS = {
    "codex": ("--ask-for-approval", "never", "exec", "--json", "--skip-git-repo-check",
              "--sandbox", "read-only", "--no-subagents", "--disable", "multi_agent_v2", "-"),
    "dsh": ("headless", "--permission-mode", "read-only", "--approval-policy", "never", "--json", "-"),
}

# DSH 的 workspace-write 预设还允许写入额外临时目录。
WRITABLE = frozenset({"codex"})
_MAX_OUTPUT = 8 * 1024 * 1024
_DSH_DISABLED = (
    "tool-agent-team", "tool-subagent", "tool-subagent-fork", "tool-subagent-control",
    "tool-workflow", "tool-goal", "tool-jobs", "tool-bash", "tool-pwsh",
    "tool-web", "web-search-deepseek", "web-deepseek-api", "web-fetch-http",
    "tool-skill", "upstream-skills", "session-title-llm",
)


def doctor() -> dict:
    """只检查可执行文件，优先使用 PATH。"""
    paths = {}
    for agent, bundled in _BUNDLED.items():
        path = shutil.which(agent) or shutil.which(bundled)
        paths[agent] = os.path.abspath(path) if path else None
    return paths


def _answer(agent, output, *, metered=False):
    ref = text = tokens = None
    start, key = ("thread.started", "thread_id") if agent == "codex" else ("session", "sessionId")
    done = False
    for line in output.split(b"\n"):
        if not line.strip():
            continue
        event = json.loads(line.decode("utf-8"))
        kind = event["type"]
        if done or not isinstance(kind, str) or kind in ("error", "turn.failed"):
            raise ValueError
        if kind == start:
            if ref is not None or not isinstance(event[key], str) or not event[key].strip():
                raise ValueError
            ref = event[key]
            continue
        if agent == "codex":
            if kind == "turn.started":
                text = None
            elif kind == "item.completed" and event["item"]["type"] == "agent_message":
                if ref is None:
                    raise ValueError
                text = event["item"]["text"]
            elif kind == "turn.completed":
                usage = event.get("usage")
                if isinstance(usage, dict):
                    counts = usage.get("input_tokens"), usage.get("output_tokens")
                    if all(type(x) is int and x >= 0 for x in counts):
                        tokens = sum(counts)  # input_tokens 包含缓存输入
                done = True
        elif kind == "final":
            if event["reason"]["kind"] != "completed" or event.get("sessionId", ref) != ref:
                raise ValueError
            text, done = event["text"], True
    if not done or not all(isinstance(s, str) and s.strip().encode("utf-8") for s in (ref, text)):
        raise ValueError
    result = {"agent": "Codex" if agent == "codex" else "DSH", "ref": ref, "text": text}
    if metered:
        result["tokens"] = tokens
    return result


def _executable(agent, project, prompt, timeout):
    if agent not in ("codex", "dsh") or not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("请指定 codex 或 dsh 并提供非空咨询内容")
    if not isinstance(project, Path) or not project.is_dir():
        raise ValueError("请指定有效的咨询项目目录")
    if type(timeout) is not int or timeout <= 0:
        raise ValueError("咨询超时秒数必须为正整数")
    if os.environ.get("AGENT_ENSEMBLE_ASK_ACTIVE") or os.environ.get("WANLAI_ASK_ACTIVE"):
        raise ValueError("咨询进程不能再次发起咨询")
    exe = doctor()[agent]
    if not exe:
        raise ValueError(f"未找到 {agent} 可执行文件")
    return exe


def ask(agent: str, project: Path, prompt: str, timeout: int) -> dict:
    """在项目目录执行一次只读咨询，只接受正常结束的完整答复。"""
    exe = _executable(agent, project, prompt, timeout)
    try:
        data = prompt.encode("utf-8")
        with subprocess.Popen(
            [exe, *_ARGS[agent]], cwd=project,
            env=dict(os.environ, AGENT_ENSEMBLE_ASK_ACTIVE="1", WANLAI_ASK_ACTIVE="1"),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            start_new_session=(os.name == "posix"),
        ) as process:
            try:
                output, _ = process.communicate(data, timeout=timeout)
            except subprocess.TimeoutExpired:
                if os.name == "posix":
                    os.killpg(process.pid, signal.SIGKILL)
                else:
                    process.kill()
                raise ValueError(f"{agent} 咨询超时") from None
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f"{agent} 咨询进程异常") from exc
    if process.returncode:
        raise ValueError(f"{agent} 咨询失败，退出码 {process.returncode}")
    try:
        return _answer(agent, output)
    except (ValueError, KeyError, TypeError, RecursionError):
        raise ValueError(f"{agent} 未返回有效的完整答复") from None


def _isolated(agent, project, write, tmp):
    """不接续现有会话，不携带父进程的项目、插件或工具设置。"""
    mode = "workspace-write" if write else "read-only"
    keep = {"PATH", "HOME", "USER", "LANG", "LC_ALL", "SHELL", "TERM", "TMPDIR",
            "CODEX_SANDBOX", "CODEX_SANDBOX_NETWORK_DISABLED",
            "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR"}
    if agent == "codex":
        if (project / ".codex/config.toml").exists():
            raise ValueError("自动执行目录含 Codex 项目配置，无法保证工具隔离")
        keep.update({"CODEX_HOME", "CODEX_API_KEY", "OPENAI_API_KEY"})
        args = ["--no-daemon", "--ask-for-approval", "never", "exec", "--json",
                "--skip-git-repo-check", "--ignore-user-config", "--sandbox", mode,
                "--no-subagents", "--disable", "multi_agent_v2", "--disable", "multi_agent",
                "--disable", "plugins", "--disable", "apps", "--disable", "hooks",
                "--disable", "external_agent_memory_import", "-c", 'web_search="disabled"',
                "-c", "sandbox_workspace_write.network_access=false",
                "-c", "sandbox_workspace_write.exclude_tmpdir_env_var=true",
                "-c", "sandbox_workspace_write.exclude_slash_tmp=true",
                "-c", 'shell_environment_policy.inherit="core"',
                "-c", 'shell_environment_policy.set.AGENT_ENSEMBLE_ASK_ACTIVE="1"', "-"]
    else:
        # headless 会加载调用目录的 .env，不能让项目文件选择模型路由或凭据。
        if (project / ".env").exists():
            raise ValueError("自动执行目录含 .env，无法隔离 DSH 配置")
        keep.add("DEEPSEEK_API_KEY")
        patch = Path(tmp) / "headless.yml"
        patch.write_text(json.dumps([dict(id=k, disabled=True) for k in _DSH_DISABLED]), encoding="utf-8")
        args = ["headless", "--patch", str(patch), *_ARGS["dsh"][1:]]
    env = {k: os.environ[k] for k in keep if k in os.environ}
    env.update(AGENT_ENSEMBLE_ASK_ACTIVE="1", WANLAI_ASK_ACTIVE="1", GIT_OPTIONAL_LOCKS="0")
    if agent == "dsh":
        env.update(HOME=tmp, DSH_HOME=tmp, DSH_PERMISSION_MODE="read-only")
    return args, env


def _exchange(proc, data, timeout, cancel):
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
            if remaining <= 0:
                raise ValueError("会话执行超时")
            if not poll.get_map() and proc.poll() is not None:
                break
            for key, _ in poll.select(min(remaining, 0.1)):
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
    return output


def run_agent(agent: str, project: Path, prompt: str, timeout: int, *, write=False, cancel=None) -> dict:
    """在调用方提供的独立工作区运行一个新会话，无法确认正常终态时失败。"""
    if os.name != "posix":
        raise ValueError("自动运行需要 POSIX 进程组支持")
    if type(write) is not bool or (write and agent not in WRITABLE):
        raise ValueError("当前客户端不支持隔离写入")
    if cancel is not None and cancel.is_set():
        raise ValueError("会话已取消")
    exe = _executable(agent, project, prompt, timeout)
    try:
        with tempfile.TemporaryDirectory(prefix="ensemble-cli-") as tmp:
            args, env = _isolated(agent, project, write, tmp)
            with subprocess.Popen([exe, *args], cwd=project, env=env, start_new_session=True,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL) as proc:
                try:
                    output = _exchange(proc, prompt.encode("utf-8"), timeout, cancel)
                finally:
                    # 即便 CLI 先退出，同一进程组的后台工具也不得继续写入。
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f"{agent} 会话进程异常") from exc
    if proc.returncode:
        raise ValueError(f"{agent} 会话失败，退出码 {proc.returncode}")
    try:
        return _answer(agent, output, metered=True)
    except (ValueError, KeyError, TypeError, RecursionError):
        raise ValueError(f"{agent} 未返回有效的完整答复") from None
