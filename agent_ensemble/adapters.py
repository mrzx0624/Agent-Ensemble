"""仅在显式咨询时启动本机 CLI。提示走 stdin，诊断信息不进入答复。"""

import json
import os
import shutil
import signal
import subprocess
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


def doctor() -> dict:
    """只检查可执行文件，优先使用 PATH。"""
    paths = {}
    for agent, bundled in _BUNDLED.items():
        path = shutil.which(agent) or shutil.which(bundled)
        paths[agent] = os.path.abspath(path) if path else None
    return paths


def _answer(agent, output):
    ref = text = None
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
            if ref is not None:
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
                done = True
        elif kind == "final":
            if event["reason"]["kind"] != "completed" or event.get("sessionId", ref) != ref:
                raise ValueError
            text, done = event["text"], True
    if not done or not all(isinstance(s, str) and s.strip().encode("utf-8") for s in (ref, text)):
        raise ValueError
    return {"agent": "Codex" if agent == "codex" else "DSH", "ref": ref, "text": text}


def ask(agent: str, project: Path, prompt: str, timeout: int) -> dict:
    """在项目目录执行一次只读咨询，只接受正常结束的完整答复。"""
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
