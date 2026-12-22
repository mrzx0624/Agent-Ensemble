"""临时 CLI 进程，不访问账户或启动模型。"""
import json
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

def monitor(dsh):
    if prompt == "silence":
        sys.stderr.write("x" * 262144)
        sys.stderr.flush()
        # 只有结束前发出的提醒才能让模拟客户端继续。
        for n in (1, 2):
            while not Path("alert" + str(n)).exists():
                time.sleep(.01)
            if n == 1:
                emit("text", text="继续检查")
    if prompt not in ("repeat", "progress"):
        return
    for i in range(12):
        command = "private-" + "x" * 300 + str(i // 6 if prompt == "repeat" else i // 4)
        result = "private-output" if prompt == "repeat" else str(i)
        if dsh:
            emit("status", phase="step_start", step=i)
            emit("tool_call", callId=str(i), tool="read", input={"path":command})
            emit("tool_result", callId=str(i), status="completed", result=result)
            emit("thinking", text="...")
        else:
            item = dict(type="command_execution", id=str(i), command=command)
            emit("item.started", item=item)
            emit("item.completed", item=dict(item, exit_code=0, aggregated_output=result))
            emit("item.completed", item={"type":"reasoning","text":"..."})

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
    config = json.loads(overlay.read_bytes())
    disabled = {p["id"] for p in config if p.get("disabled")}
    assert {"tool-subagent","tool-workflow","tool-bash"} <= disabled
    if prompt == "infer":
        assert config[-1] == {"id":"agent-default-model","config":{
            "provider":"deepseek-official","model":"deepseek-v4-pro","reasoningEffort":"high"}}
    emit("session",sessionId=ref)
    monitor(True)
    if prompt in ("infer","incomplete"):
        for i in (1,2):
            emit("status",phase="step_start",turn=1,step=i)
            emit("status",phase="step_end",turn=1,step=i,
                 usage={} if prompt=="incomplete" and i==1 else {"totalTokens":15,"reasoningTokens":4})
    emit("final",sessionId=ref,reason={"kind":"completed"},text=prompt)
else:
    if prompt != "ask":
        assert "--ignore-user-config" in args and "--no-subagents" in args
        assert {"apps","plugins","hooks","multi_agent_v2"} <= set(args)
        assert "sandbox_workspace_write.exclude_slash_tmp=true" in args
        assert args[args.index("--ask-for-approval")+1] == "never"
        assert "CODEX_THREAD_ID" not in os.environ
    assert args[args.index("--sandbox")+1] == ("workspace-write" if prompt=="edit" else "read-only")
    if prompt == "infer":
        assert args[args.index("--model")+1] == "gpt-mock"
        assert 'model_reasoning_effort="high"' in args and args[-1] == "-"
        emit("thread.started",thread_id=ref,model="gpt-actual",reasoning_effort="medium")
    else:
        assert "--model" not in args
        emit("thread.started",thread_id=ref)
    emit("turn.started")
    monitor(False)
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
        self.assertEqual(adapters.METERED, {"codex", "external"})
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

    def test_requested_and_reported_settings(self):
        codex = adapters.run_agent("codex", self.path, "infer", 5,
                                   inference=dict(model="gpt-mock", effort="high"))
        self.assertEqual((codex["actual_model"], codex["actual_effort"]), ("gpt-actual", "medium"))
        dsh = adapters.run_agent("dsh", self.path, "infer", 5,
                                 inference=dict(model="deepseek-v4-pro", effort="high"))
        self.assertEqual(dsh["tokens"], 30)
        self.assertNotIn("actual_model", dsh)
        turns = [dict(type="thread.started", thread_id="t", model="first", reasoning_effort="low"),
                 dict(type="turn.started",model="second"),
                 dict(type="item.completed",item=dict(type="agent_message",text="ok")),
                 dict(type="turn.completed")]
        decoded = adapters._answer("codex", "\n".join(map(json.dumps,turns)).encode(), metered=True)
        self.assertEqual(decoded["actual_model"], "second")
        self.assertNotIn("actual_effort",decoded)
        self.assertIsNone(adapters.run_agent("dsh", self.path, "incomplete", 5)["tokens"])
        for agent in ("codex", "dsh"):
            with self.assertRaisesRegex(ValueError, "模型或强度"):
                adapters.run_agent(agent, self.path, "infer", 5, inference=dict(model="--other", effort="max"))

    def test_alerts_only_for_repeated_work_without_progress(self):
        for agent in ("codex", "dsh"):
            for prompt, count in (("repeat", 2), ("progress", 0)):
                with self.subTest(agent=agent, prompt=prompt):
                    alerts = []
                    result = adapters.run_agent(agent, self.path, prompt, 5, on_alert=alerts.append)
                    self.assertEqual(result["text"], prompt)
                    self.assertEqual(len(alerts), count)
                    for alert in alerts:
                        self.assertIn("重复", alert)
                        self.assertNotIn("private", alert)

    def test_silence_is_advisory_and_rearms_after_progress(self):
        alerts = []

        def notify(message):
            alerts.append(message)
            (self.path / ("alert" + str(len(alerts)))).touch()

        result = adapters.run_agent("dsh", self.path, "silence", 5, on_alert=notify, stall_seconds=.2)
        self.assertEqual(result["text"], "silence")
        self.assertEqual(len(alerts), 2)
        self.assertTrue(all("静默" in m for m in alerts))

    def test_split_events_replay_and_retest_after_edit(self):
        alerts = []
        monitor = adapters._Progress(alerts.append, 0)
        for i in (1, 1, 2, 3, 4, 5, 6, 7):
            if i == 4:
                monitor.feed(b'{"type":"item.completed","item":{"type":"file_change","status":"completed"}}\n')
            event = dict(type="item.completed", item=dict(type="command_execution", id=str(i),
                                                          command="测试", aggregated_output="结果"))
            line = (json.dumps(event, ensure_ascii=False) + "\n").encode()
            for byte in line:
                monitor.feed(bytes([byte]))
            self.assertEqual(len(alerts), int(i == 7))

    def test_alert_failure_preserves_answer(self):
        def broken(message):
            raise OSError("提醒写入失败")

        result = adapters.run_agent("codex", self.path, "repeat", 5, on_alert=broken)
        self.assertEqual(result["tokens"], 50)

    def test_fail_closed(self):
        with self.assertRaises(ValueError):
            adapters.run_agent("dsh", self.path, "edit", 5, write=True)
        with patch.dict(os.environ, AGENT_ENSEMBLE_ASK_ACTIVE="1"), self.assertRaises(ValueError):
            adapters.run_agent("codex", self.path, "nested", 5)
        for prompt in ("partial", "error"):
            with self.assertRaises(ValueError):
                adapters.run_agent("codex", self.path, prompt, 5)
        alerts = []
        with patch.object(adapters, "_MAX_OUTPUT", 1024), self.assertRaisesRegex(ValueError, "输出"):
            adapters.run_agent("codex", self.path, "large", 5, on_alert=alerts.append)
        self.assertEqual(alerts, [])
        (self.path / ".codex").mkdir()
        (self.path / ".codex/config.toml").touch()
        with self.assertRaisesRegex(ValueError, "项目配置"):
            adapters.run_agent("codex", self.path, "review", 5)
        (self.path / ".env").touch()
        with self.assertRaisesRegex(ValueError, "隔离 DSH"):
            adapters.run_agent("dsh", self.path, "review", 5)

    def test_external_protocol_is_strict(self):
        reply = dict(protocol=adapters.PROTOCOL, session="sample-1", text="报告", tokens=0)
        self.assertEqual(adapters._external_answer(json.dumps(reply).encode())["agent"], "External")
        for bad in (dict(protocol="unknown"), dict(session=""), dict(session="a b"),
                    dict(tokens=True), dict(tokens=None), dict(tokens=-1), dict(tokens=2**63),
                    dict(text=""), dict(text="\0"), dict(agent="Local")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                adapters._external_answer(json.dumps({**reply, **bad}).encode())
        valid = json.dumps(reply).encode()
        for payload in (valid + b"\n" + valid, b'{"tokens":1,' + valid[1:]):
            with self.assertRaises(ValueError):
                adapters._external_answer(payload)

    def test_external_permissions(self):
        with self.assertRaisesRegex(ValueError, "写入"):
            adapters.run_agent("external", self.path, "demo", 2, write=True)
        with self.assertRaisesRegex(ValueError, "项目外"):
            adapters.run_agent("external", self.path, "demo", 2, executor=self.path.resolve()/"fake")
        with patch.dict(os.environ, AGENT_ENSEMBLE_ASK_ACTIVE="1"), self.assertRaisesRegex(ValueError, "再次"):
            adapters.run_agent("external", self.path, "demo", 2, executor=Path(sys.executable))

    def test_cancel_and_timeout(self):
        import fcntl
        event = threading.Event()
        timer = threading.Timer(0.3, event.set)
        timer.start()
        self.addCleanup(timer.cancel)
        alerts = []
        with self.assertRaisesRegex(ValueError, "取消"):
            adapters.run_agent("codex", self.path, "cancel", 5, cancel=event, on_alert=alerts.append)
        self.assertEqual(alerts, [])
        with self.assertRaisesRegex(ValueError, "超时"):
            adapters.run_agent("codex", self.path, "timeout", 1, on_alert=alerts.append, stall_seconds=.1)
        self.assertEqual(len(alerts), 1)
        with (self.path / "running").open("rb") as lease:
            for _ in range(100):
                try:
                    fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    return
                except BlockingIOError:
                    time.sleep(0.01)
        self.fail("超时会话仍有进程残留")
