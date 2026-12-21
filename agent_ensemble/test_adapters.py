"""临时 CLI 进程，不访问账户或启动模型。"""
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import adapters


_STUB = r"""
import json, os, subprocess, sys, time, uuid
from pathlib import Path

def emit(kind, **fields):
    print(json.dumps(dict(type=kind, **fields)), flush=True)

args = sys.argv[1:]
assert args[-1] == "-" and os.environ["AGENT_ENSEMBLE_ASK_ACTIVE"] == "1"
prompt = sys.stdin.read()
ref = str(uuid.uuid4())
if prompt == "timeout":
    import fcntl
    lease = open("running", "wb")
    fcntl.flock(lease, fcntl.LOCK_EX)
    subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], pass_fds=(lease.fileno(),))
    sys.exit(0)  # 子进程继承 stdout 和锁，退出时自然释放
if prompt == "cancel":
    Path("waiting").touch()
    time.sleep(30)
if prompt == "large":
    print("x" * 65536)
    time.sleep(30)
if args[0] == "headless":
    assert args[args.index("--permission-mode")+1] == "read-only"
    assert args[args.index("--approval-policy")+1] == "never"
    assert os.environ["DSH_HOME"] == os.environ["HOME"] != "inherited"
    overlay = Path(args[args.index("--patch")+1])
    disabled = {p["id"] for p in json.loads(overlay.read_bytes()) if p["disabled"]}
    assert {"tool-subagent","tool-workflow","tool-bash"} <= disabled
    emit("session",sessionId=ref)
    emit("final",sessionId=ref,reason={"kind":"completed"},text=prompt)
else:
    if prompt != "ask":
        assert "--ignore-user-config" in args and "--no-subagents" in args
        assert {"apps","plugins","hooks","multi_agent_v2"} <= set(args)
        assert "sandbox_workspace_write.exclude_slash_tmp=true" in args
        assert args[args.index("--ask-for-approval")+1] == "never"
        assert "CODEX_THREAD_ID" not in os.environ
    assert args[args.index("--sandbox")+1] == ("workspace-write" if prompt=="edit" else "read-only")
    emit("thread.started",thread_id=ref)
    emit("turn.started")
    emit("item.completed",item={"type":"agent_message","text":prompt})
    if prompt != "partial":
        emit("turn.completed",usage={"input_tokens":45,"cached_input_tokens":20,"output_tokens":5})
    if prompt == "error":
        sys.exit(2)
"""


@unittest.skipUnless(os.name == "posix", "自动执行依赖 POSIX 进程组")
class AdapterTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        cli = self.path / "fake"
        cli.write_text("#!" + sys.executable + "\n" + _STUB, encoding="utf-8")
        cli.chmod(0o700)
        mock = patch.object(adapters, "doctor", return_value=dict(codex=str(cli), dsh=str(cli)))
        mock.start()
        self.addCleanup(mock.stop)

    def test_modes_sessions_and_usage(self):
        with patch.dict(os.environ, CODEX_THREAD_ID="parent", DSH_HOME="inherited"):
            edit = adapters.run_agent("codex", self.path, "edit", 5, write=True)
            review = adapters.run_agent("codex", self.path, "复核", 5)
            other = adapters.run_agent("dsh", self.path, "review", 5)
        self.assertEqual(edit["tokens"], 50)
        self.assertNotEqual(edit["ref"], review["ref"])
        self.assertEqual(review["text"], "复核")
        self.assertEqual(other["agent"], "DSH")
        self.assertIsNone(other["tokens"])
        self.assertEqual(set(adapters.ask("codex", self.path, "ask", 5)), {"agent", "ref", "text"})

    def test_fail_closed(self):
        with self.assertRaises(ValueError):
            adapters.run_agent("dsh", self.path, "edit", 5, write=True)
        with patch.dict(os.environ, AGENT_ENSEMBLE_ASK_ACTIVE="1"), self.assertRaises(ValueError):
            adapters.run_agent("codex", self.path, "nested", 5)
        for prompt in ("partial", "error"):
            with self.assertRaises(ValueError):
                adapters.run_agent("codex", self.path, prompt, 5)
        with patch.object(adapters, "_MAX_OUTPUT", 1024), self.assertRaisesRegex(ValueError, "输出"):
            adapters.run_agent("codex", self.path, "large", 5)
        (self.path / ".codex").mkdir()
        (self.path / ".codex/config.toml").touch()
        with self.assertRaisesRegex(ValueError, "项目配置"):
            adapters.run_agent("codex", self.path, "review", 5)
        (self.path / ".env").touch()
        with self.assertRaisesRegex(ValueError, "隔离 DSH"):
            adapters.run_agent("dsh", self.path, "review", 5)

    def test_cancel_and_timeout(self):
        import fcntl
        event = threading.Event()
        timer = threading.Timer(0.3, event.set)
        timer.start()
        self.addCleanup(timer.cancel)
        with self.assertRaisesRegex(ValueError, "取消"):
            adapters.run_agent("codex", self.path, "cancel", 5, cancel=event)
        with self.assertRaisesRegex(ValueError, "超时"):
            adapters.run_agent("codex", self.path, "timeout", 1)
        with (self.path / "running").open("rb") as lease:
            for _ in range(100):
                try:
                    fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    return
                except BlockingIOError:
                    time.sleep(0.01)
        self.fail("超时会话仍有进程残留")
