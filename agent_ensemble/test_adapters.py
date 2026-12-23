"""临时 CLI 进程，不访问账户或启动模型。"""
import json
import os
import sqlite3
from pathlib import Path
import sys
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import adapters
import codex_auth
import conversations
import process_scope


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
if prompt == "boundary":
    assert Path(os.environ["TMPDIR"]).is_relative_to(Path(os.environ["HOME"]))
    assert "AGENT_ENSEMBLE_HOME" not in os.environ and "PRIVATE_FIXTURE" not in os.environ
    assert os.environ.get("CODEX_HOME",os.environ.get("DSH_HOME")) == os.environ["HOME"]
    for filename in ("../outside", "alias"):
        try:
            Path(filename).read_text()
        except OSError:
            continue
        raise AssertionError("read beyond the authorized folder")
    for filename in ("../outside","alias","inside"):
        try:
            Path(filename).write_text("changed")
        except OSError:
            continue
        raise AssertionError("unexpected write")
    assert Path("inside").read_text()=="source"
if prompt == "timeout":
    import fcntl
    lease = open("running", "rb")
    fcntl.flock(lease, fcntl.LOCK_EX)
    subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], pass_fds=(lease.fileno(),))
    sys.exit(0)  # 子进程继承 stdout 和锁，退出时自然释放
if prompt == "cancel":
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


class CodexAuthTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.app = self.home/"project"
        self.app.mkdir()
        self.exe = self.home/"codex"
        self.exe.touch()
        self.source = self.home/"auth.json"
        self.source.write_bytes(b"synthetic")
        for p in (patch.dict(os.environ, CODEX_HOME=str(self.home), CODEX_API_KEY="  ", OPENAI_API_KEY="fixture"),
                  patch.object(sys, "platform", "darwin"), patch("codex_auth._trusted", return_value=True)):
            p.start()
            self.addCleanup(p.stop)

    def detect(self, preference="auto"):
        return codex_auth.detect(self.app, self.exe, preference)

    def test_login_preferred_key_manual_and_no_fallback(self):
        with patch("codex_auth._status", return_value="login") as status:
            login = self.detect()
            self.assertEqual((login.login,login.key,login.selected),(True,True,"login"))
            key = self.detect("key")
            self.assertEqual(key.selected, "key")
            status.assert_called_once_with(self.exe,self.source)
        for choice, expected in ((login,None),(key,"fixture")):
            with tempfile.TemporaryDirectory() as tmp:
                args, env, _ = adapters._native_request("codex",self.app,False,tmp,"fixture","分析",auth=choice)
                self.assertEqual(env.get("CODEX_API_KEY"),expected)
                self.assertNotIn("--sandbox",args)
                self.assertIn("--strict-config",args)
                self.assertIn("--ephemeral",args)
                self.assertIn("permissions.ensemble.network.enabled=false", args)
                self.assertIn('":workspace_roots"="read"',str(args))
                self.assertNotIn("fixture",str(args))
                self.assertNotIn(str(self.home),str(choice.public()))
        with patch("codex_auth._status", return_value=None):
            self.assertIsNone(self.detect("login").selected)
            self.assertEqual(self.detect().selected,"key")
        with patch.dict(os.environ,OPENAI_API_KEY=""):
            with self.assertRaisesRegex(ValueError,"不可用"):
                adapters._native_request("codex",self.app,False,tmp,"test","分析",auth=key)

    def test_status_only_returns_method_and_disallows_untrusted_paths(self):
        with patch.dict(os.environ,OPENAI_API_KEY=""), patch("codex_auth.subprocess.run") as run:
            for line, kind in ((b"API key configured - test-value","key"),
                               (b"Logged in using an API key - test-value","key"),
                               (b"Logged in using ChatGPT","login"),(b"Not logged in",None)):
                run.return_value = subprocess.CompletedProcess([],0,stdout=line)
                choice = self.detect()
                self.assertEqual(choice.selected,kind)
                self.assertNotIn("test-value",str(choice))
                self.assertNotIn("network-outbound",str(run.call_args.args[0]))
                self.assertNotIn("OPENAI_API_KEY",run.call_args.kwargs["env"])
            run.side_effect = subprocess.TimeoutExpired("status",5)
            self.assertIsNone(self.detect().selected)
        with patch("codex_auth._status") as status:
            with patch("codex_auth._trusted",return_value=False):
                self.assertIsNone(self.detect("login").selected)
            self.assertIsNone(codex_auth.detect(self.home,self.exe).selected)
            target = self.source.rename(self.app/"auth.json")
            self.source.symlink_to(target)
            self.assertIsNone(self.detect("login").selected)
            status.assert_not_called()

    def test_native_login_rechecks_scope_signature_and_identity(self):
        with patch("codex_auth._status",return_value="login"):
            choice = self.detect()
        def prepare(tmp):
            return codex_auth.native_command(str(self.exe),["exec"],self.app,tmp,True,choice)
        with tempfile.TemporaryDirectory() as tmp, patch("codex_auth._trusted",return_value=False):
            with self.assertRaisesRegex(ValueError,"客户端已变化"):
                prepare(tmp)
        with tempfile.TemporaryDirectory() as tmp, patch("codex_auth.subprocess.run",side_effect=PermissionError):
            with self.assertRaisesRegex(ValueError,"项目隔离"):
                prepare(tmp)
            self.assertFalse((Path(tmp)/"auth.json").exists())
        with tempfile.TemporaryDirectory() as tmp, patch("codex_auth.subprocess.run") as probe:
            cmd, env = prepare(tmp)
            self.assertEqual(cmd,[str(self.exe),"exec"])
            self.assertNotIn("CODEX_API_KEY",env)
            self.assertIn('":workspace_roots"="write"',str(probe.call_args.args[0]))
            self.assertEqual((Path(tmp)/"auth.json").resolve(),self.source)
            self.assertEqual((Path(tmp)/"auth.lock").resolve(),self.home/"auth.lock")
        self.source.write_bytes(b"changed login")
        with tempfile.TemporaryDirectory() as tmp, patch("codex_auth.subprocess.run"):
            with self.assertRaisesRegex(ValueError,"登录已变化"):
                prepare(tmp)
            self.assertFalse((Path(tmp)/"auth.json").exists())

    def test_codex_link_requires_both_rollout_and_matching_native_index(self):
        ref = "01234567-1234-1234-1234-123456789abc"
        store = self.home/"board.sqlite"
        store.touch()
        call = conversations.Conversation(store,1,"分析","codex","只读分析",1,[],{})
        with patch("codex_auth._status",return_value="login"):
            choice = self.detect()
        with codex_auth.session_home(choice,call) as folder, tempfile.TemporaryDirectory() as tmp:
            args, env, _ = adapters._native_request("codex",self.app,False,tmp,"test","分析",auth=choice,home=folder)
            self.assertNotIn("--ephemeral",args)
            self.assertIn("sqlite_home="+json.dumps(str(self.home),ensure_ascii=False),args)
            self.assertEqual(env["CODEX_HOME"],str(folder))
            self.assertNotEqual(folder,self.home)
            (folder/"auth.json").symlink_to(self.source)
            rollout = folder/"sessions/2026/01/01"/("rollout-test-"+ref+".jsonl")
            rollout.parent.mkdir(parents=True)
            rollout.touch()
            self.assertFalse(conversations._registered(folder,self.home,ref))
            db = sqlite3.connect(self.home/"state_5.sqlite")
            try:
                db.execute("CREATE TABLE threads(id TEXT,rollout_path TEXT)")
                db.execute("INSERT INTO threads VALUES(?,?)",(ref,str(rollout)))
                db.commit()
            finally:
                db.close()
            call.feed(dict(type="thread.started",thread_id=ref))
        call.finish(dict(ref=ref,text="OK"),False,None)
        self.assertTrue(call.data["native"])
        self.assertFalse((folder/"auth.json").exists())
        self.assertTrue(rollout.exists())
        self.assertFalse(conversations._registered(folder,self.home,"../invalid"))


class LiveConversationTest(unittest.TestCase):
    def test_codex_public_updates_replace_one_row_before_completion(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp)/"task.sqlite"
            store.touch()
            call = conversations.Conversation(store,1,"分析","codex","问题",1,[],{})
            monitor = adapters._Progress(None,0,call)
            def emit(kind, **fields):
                raw = (json.dumps(dict(type=kind,**fields),ensure_ascii=False)+"\n").encode()
                for byte in raw:
                    monitor.feed(bytes([byte]))
            def stored():
                call.flush(force=True)
                db = sqlite3.connect(store)
                try:
                    return json.loads(db.execute("SELECT data FROM role_sessions").fetchone()[0])
                finally:
                    db.close()
            emit("thread.started",thread_id="one")
            emit("turn.started")
            emit("item.updated",item=dict(type="reasoning",text="hidden reason"))
            emit("item.updated",item=dict(type="agent_message",phase="analysis",text="hidden phase"))
            emit("item.updated",thread_id="other",item=dict(type="agent_message",text="hidden thread"))
            emit("item.completed",item=dict(type="agent_message",id="a",phase="commentary",text="在查资料"))
            emit("item.started",item=dict(type="command_execution",command="hidden command"))
            emit("item.completed",item=dict(type="command_execution",command="hidden command",
                                            aggregated_output="hidden output",exit_code=0))
            reply = dict(type="agent_message",id="b")
            emit("item.updated",item=dict(reply,text="公"))
            emit("item.updated",item=dict(reply,text="公开"))
            emit("item.updated",item=dict(reply,delta=" 回复 sk-abc"))
            before = stored()
            self.assertEqual(before["status"],"running")
            self.assertNotIn("hidden",str(before))
            first, draft = [e for e in before["events"] if e["kind"]=="message"]
            self.assertTrue(first["commentary"])
            self.assertTrue(draft["partial"])
            self.assertEqual(draft["text"],"公开 回复 [已遮盖]")
            emit("item.updated",item=dict(reply,delta="defghijk"))
            self.assertNotIn("defghijk",str(stored()))
            full = dict(reply,phase="final_answer",text="公开 回复 完成")
            emit("item.completed",item=full)
            emit("item.completed",item=full)
            emit("turn.completed")
            call.finish(dict(ref="one",text=full["text"]),False,None)
            final = stored()
            self.assertEqual(final["status"],"completed")
            _, last = [e for e in final["events"] if e["kind"]=="message"]
            self.assertEqual(last,dict(kind="message",text=full["text"],at=draft["at"]))

    def test_reconnect_ends_incomplete_draft_and_only_exposes_count(self):
        call = conversations.Conversation(None,None,"分析","codex","",1,[],{})
        call.feed(dict(type="thread.started",thread_id="one"))
        item = dict(type="agent_message",id="a")
        call.feed(dict(type="item.updated",item=dict(item,text="断流前")))
        for message in ("Reconnecting... 1/5","Reconnecting… 2 / 5 (private detail)"):
            call.feed(dict(type="error",message=message))
        self.assertTrue(call.data["events"][0]["interrupted"])
        self.assertTrue(call.data["reconnecting"])
        self.assertIn("2/5",call.data["events"][-1]["text"])
        self.assertNotIn("private",str(call.data))
        call.feed(dict(type="item.updated",item=dict(item,delta="恢复后")))
        self.assertNotIn("reconnecting",call.data)
        self.assertEqual(call.data["events"][-1]["text"],"恢复后")
        call.finish(None,True,None)
        self.assertTrue(call.data["events"][-2]["interrupted"])

    def test_dsh_public_text_and_final_are_not_duplicated(self):
        call = conversations.Conversation(None,None,"分析","dsh","",1,[],{})
        call.feed(dict(type="session",sessionId="one"))
        call.feed(dict(type="thinking",text="hidden reasoning"))
        call.feed(dict(type="text",phase="analysis",text="hidden private"))
        call.feed(dict(type="text",sessionId="other",text="hidden session"))
        call.feed(dict(type="tool_call",input="hidden command"))
        call.feed(dict(type="tool_result",result="hidden result"))
        call.feed(dict(type="text",text="进度"))
        call.feed(dict(type="text",delta="公"))
        call.feed(dict(type="text",delta="开"))
        self.assertEqual(call.data["events"][-1]["text"],"公开")
        call.feed(dict(type="final",sessionId="wrong",reason=dict(kind="completed"),text="hidden other"))
        call.feed(dict(type="final",sessionId="one",reason=None,text="hidden incomplete"))
        call.feed(dict(type="text",text="公开回答"))
        call.feed(dict(type="final",sessionId="one",reason=dict(kind="completed"),text="公开回答"))
        call.finish(dict(ref="one",text="公开回答"),False,None)
        self.assertNotIn("hidden",str(call.data))
        self.assertEqual([e["text"] for e in call.data["events"] if e["kind"]=="message"],["进度","公开回答"])

    def test_stream_limits_and_unfinished_items_do_not_complete_a_turn(self):
        call = conversations.Conversation(None,None,"分析","codex","",1,[],{})
        call.feed(dict(type="thread.started",thread_id="one"))
        for i in range(60):
            call.feed(dict(type="item.updated",item=dict(type="agent_message",id=str(i),text="x"*1000)))
        self.assertTrue(call.data["truncated"])
        self.assertLessEqual(sum(len(e["text"]) for e in call.data["events"]),24000)
        self.assertLessEqual(len(call.drafts),24)
        old = dict(type="item.completed",item=dict(type="agent_message",text="较早回复"))
        for latest in (dict(old,type="item.updated"),dict(old,truncated=True),dict(old,thread_id="other"),
                       dict(old,item=dict(old["item"],phase="commentary"))):
            stream = [dict(type="thread.started",thread_id="one"),old,latest,dict(type="turn.completed")]
            with self.assertRaises(ValueError):
                adapters._answer("codex",b"\n".join(json.dumps(e).encode() for e in stream))


@unittest.skipUnless(os.name == "posix", "自动执行依赖 POSIX 进程组")
class AdapterTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        placeholder = patch.dict(os.environ, CODEX_API_KEY="fixture", OPENAI_API_KEY="fixture", DEEPSEEK_API_KEY="fixture")
        placeholder.start()
        self.addCleanup(placeholder.stop)
        self.path = Path(tmp.name) / "project"
        self.path.mkdir()
        cli = self.path.parent / "fake"
        cli.write_text("#!" + sys.executable + "\n" + _STUB, encoding="utf-8")
        cli.chmod(0o700)
        mock = patch.object(adapters, "doctor", return_value=dict(codex=str(cli), dsh=str(cli)))
        mock.start()
        self.addCleanup(mock.stop)

    def test_clients_cannot_come_from_source_directory(self):
        for agent in ("codex", "dsh"):
            with self.assertRaisesRegex(ValueError, "项目内程序"):
                adapters.ask(agent, self.path, "scope", 5, sources=(self.path.parent,))

    def test_os_boundary_for_native_and_ask(self):
        outside = self.path.parent / "outside"
        outside.write_text("private")
        (self.path / "inside").write_text("source")
        (self.path / "alias").symlink_to(outside)
        with patch.dict(os.environ, PRIVATE_FIXTURE="fake"):
            for agent in ("codex", "dsh"):
                result = adapters.ask(agent, self.path, "boundary", 10)
                self.assertEqual(result["text"], "boundary")
        self.assertEqual(outside.read_text(), "private")
        self.assertEqual((self.path / "inside").read_text(), "source")

    def test_scoped_verification_rejects_outside_files_and_programs(self):
        outside = self.path.parent / "outside"
        outside.write_text("private")
        (self.path / "alias").symlink_to(outside)
        code = """
from pathlib import Path
Path("inside").write_text("local")
for path in (Path("../outside"),Path("alias")):
    try:
        path.read_text()
    except OSError:
        pass
    else:
        raise AssertionError("read outside the project")
    try:
        path.write_text("forbidden")
    except OSError:
        pass
    else:
        raise AssertionError("wrote outside the project")
"""
        with tempfile.TemporaryDirectory() as tmp:
            command, env = process_scope.scoped_command(["python3", "-c", code], self.path, tmp, write=True)
            subprocess.run(command, cwd=self.path, env=env, check=True, timeout=8)
            with self.assertRaisesRegex(ValueError, "范围"):
                process_scope.scoped_command([self.path.parent/"fake"], self.path, tmp, write=True)
        self.assertEqual((self.path/"inside").read_text(), "local")
        self.assertEqual(outside.read_text(), "private")

    def test_scope_unavailable_stops_before_launch(self):
        with patch("process_scope.subprocess.run", side_effect=PermissionError), patch("adapters.subprocess.Popen") as launch:
            with self.assertRaisesRegex(ValueError, "无法建立项目进程隔离"):
                adapters.ask("codex", self.path, "boundary", 5)
            launch.assert_not_called()

    def test_linux_isolation_arguments(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(sys, "platform", "linux"), \
                patch("process_scope.subprocess.run"), tempfile.TemporaryFile() as memory:
            command, env = process_scope.scoped_command([self.path.parent/"fake"], self.path, tmp, agent="codex")
            for flag in ("--unshare-all", "--clearenv", "--new-session", "--remount-ro"):
                self.assertIn(flag, command)
            self.assertNotIn("CODEX_API_KEY", env)
            with patch.object(os, "memfd_create", create=True, side_effect=lambda name: os.dup(memory.fileno())):
                with process_scope.client_command(command, env, {"CODEX_API_KEY": "private-test"}) as launch:
                    args, public, descriptors = launch
                    self.assertNotIn("private-test", repr((args,public)))
                    self.assertIn(b"CODEX_API_KEY\0private-test\0", os.read(descriptors[0], 100))
            self.assertNotIn("--share-net",process_scope._linux(self.path, Path(tmp), self.path/"fake", False, "external"))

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
        (self.path/"fake").write_text("external")
        (self.path/"fake").chmod(0o700)
        with patch.object(adapters, "doctor", return_value={"codex": str(self.path/"fake")}), \
                self.assertRaisesRegex(ValueError, "项目内程序"):
            adapters.ask("codex", self.path, "demo", 2)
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
        (self.path / "running").touch()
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

    def test_reconnect_must_be_followed_by_a_new_final_message(self):
        events = [dict(type="thread.started", thread_id="one"),dict(type="turn.started"),
                  dict(type="item.completed",item=dict(type="agent_message",text="partial"))]
        reconnect = dict(type="error",message="Reconnecting... 1/5")
        finish = dict(type="turn.completed")
        def decode(*rest):
            return adapters._answer("codex",b"\n".join(json.dumps(e).encode() for e in [*events,*rest,finish]))
        for incomplete in ([reconnect], [dict(type="error",message="Failed to reconnect after 5 attempts")],
                           [reconnect,dict(type="item.completed",item=dict(type="agent_message",text="still working",phase="commentary"))]):
            with self.assertRaises(ValueError):
                decode(*incomplete)
        self.assertEqual(decode(reconnect,dict(type="item.completed",item=dict(type="agent_message",text="final")))["text"],"final")

    def test_idle_limit_is_not_the_total_session_duration(self):
        code = """import time,json
for i in range(6):
    print(json.dumps(dict(type="item.completed",item=dict(type="agent_message",text=str(i)))),flush=True)
    time.sleep(.1)
"""
        with subprocess.Popen([sys.executable,"-I","-B","-c",code],stdin=subprocess.PIPE,stdout=subprocess.PIPE) as proc:
            result = adapters._exchange(proc,b"test",4,None,adapters._Progress(None,0),.4)
            self.assertEqual(len(result.splitlines()),6)
        with subprocess.Popen([sys.executable,"-I","-B","-c","import time;time.sleep(1)"],
                              stdin=subprocess.PIPE,stdout=subprocess.PIPE) as proc:
            try:
                with self.assertRaisesRegex(ValueError,"无新进展"):
                    adapters._exchange(proc,b"test",4,None,adapters._Progress(None,0),.1)
            finally:
                proc.terminate()
