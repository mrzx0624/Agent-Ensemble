"""在临时 Git 项目中验收编排和补丁。永远不调用真实模型。"""
import argparse
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
import uuid
from pathlib import Path
from contextlib import closing
from unittest.mock import patch

import runner
import forecast
from inference import Router, codex_catalog, codex_choice, EFFORTS
from benchmark import compare
from workflow import Board


def answer(text, tokens=10, ref=None):
    return dict(agent="Codex", ref=ref or str(uuid.uuid4()), text=text, tokens=tokens)


def done(evidence):
    return answer(json.dumps(dict(status="done", result=evidence), ensure_ascii=False))


def step(goal, files=None, after=None):
    return dict(goal=goal, files=files or [], after=after or [])


def plan(*steps, high=False):
    return answer(json.dumps(dict(level=3, high=high, steps=list(steps))))


def review(prompt, verdict="pass"):
    artifact = re.search(r"sha256:[0-9a-f]{64}", prompt)[0]
    checks = [dict(id=1, method="独立核对 sample 文件和差异", expected="fixed", observed="fixed", passed=True)]
    data = dict(decision=verdict, artifact=artifact, evidence="独立复验记录", checks=checks, gaps=[])
    if verdict == "pass" and "step_checks" in prompt:
        layout = json.loads(prompt.split("\n分工：")[-1].splitlines()[0])
        data["step_checks"] = [dict(checks[0], id=int(i), method=f"独立核对第 {i} 处的输入输出") for i in layout]
    return answer(json.dumps(data))


@unittest.skipUnless(os.name == "posix", "自动运行需要 POSIX")
class RunTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        env = patch.dict(os.environ, CODEX_HOME=str(root))
        env.start()
        self.addCleanup(env.stop)
        self.cache = root / "models_cache.json"
        items = [dict(slug=name, visibility="list", priority=i,
                      supported_reasoning_levels=[dict(effort=e) for e in EFFORTS])
                 for i, name in enumerate(("gpt-pro", "gpt-sol", "gpt-mini"))]
        self.cache.write_text(json.dumps(dict(models=items)))
        self.project = root / "演示"
        self.project.mkdir()
        self.board = Board(runner.database_path(self.project))
        runtime = patch.dict(os.environ, AGENT_ENSEMBLE_HOME=str(root / "state"))
        runtime.start()
        self.addCleanup(runtime.stop)
        self.git("init", "-q", "--template=")
        (self.project / "sample").write_text("old")
        self.git("add", "sample")
        self.git("commit", "-qm", "fixture")
        self.parser = argparse.ArgumentParser()
        runner.options(self.parser)
        self.edit = ["--write", "--verify", '''python3 -c "assert open('sample').read() == 'fixed'"''']
        self.mock = patch("adapters.run_agent")
        self.call = self.mock.start()
        self.addCleanup(self.mock.stop)

    def git(self, *args):
        return subprocess.check_output(["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid",
                                        "-c", "core.hooksPath="+os.devnull, "-c", "commit.gpgsign=false", *args],
                                       cwd=self.project)

    def start(self, *args, steering=None):
        if not args or not args[0].isdigit():
            args = ("--goal", "修复示例", *args)
        options = self.parser.parse_args(["--agent", "codex", *args])
        options.steering = steering
        result = runner.run(options, self.project, self.board)
        self.assertEqual(self.git("status", "--porcelain"), b"")
        self.assertEqual((self.project / "sample").read_text(), "old")
        return result

    def info(self, task=1):
        return self.board.invoke("agent_ensemble_list", dict(id=task))

    def test_console_review_repairs_then_finishes_only_the_verified_report(self):
        from service import _snapshot
        self.board.invoke("agent_ensemble_create", dict(ref="MyDesk", agent="Local", prompt="只读分析 sample"))
        def worker(agent, path, prompt, timeout, **flags):
            if flags["role"] == "评审":
                return review(prompt, "reject" if "遗漏依据" in prompt else "pass")
            return answer("遗漏依据" if self.call.call_count == 1 else "sample 第 1 行内容为 old。")
        self.call.side_effect = worker
        out = runner.run_prompt(self.project, self.board, 1, runner.root_key(self.project),
                                "codex", 4, False, threading.Event(), finish_ref="MyDesk")
        self.assertEqual((out["state"], out["calls"], out["returns"]), ("done", 4, 1))
        actions = [e for e in _snapshot(self.board, 1)["events"] if e["action"] in ("submit","reject","approve","finish")]
        self.assertEqual([e["action"] for e in actions], ["submit","reject","submit","approve","finish"])
        self.assertNotEqual(actions[0]["artifact"], actions[-1]["artifact"])
        self.assertEqual(actions[-1]["ref"], "MyDesk")
        self.assertTrue(actions[-1]["automatic"])
        for e in actions[-2:]:
            self.assertEqual((e["artifact"],e["delivery"]), (out["artifact"],actions[2]["seq"]))

    def test_console_completion_rechecks_authority_and_file_inside_commit(self):
        self.board.invoke("agent_ensemble_create", dict(ref="team", agent="Local", prompt="只读分析 sample"))
        def run(ref):
            runner.run_prompt(self.project, self.board, 1, runner.root_key(self.project),
                              "codex", 4, False, threading.Event(), finish_ref=ref)
        with self.assertRaisesRegex(ValueError, "原统筹"):
            run("guest")
        self.call.assert_not_called()
        self.call.side_effect = lambda a,p,q,timeout,**kw: review(q) if kw["role"] == "评审" else answer("sample 第一行 old")
        invoke = self.board.invoke
        def alter(name, args, **flags):
            if flags.get("completion"):
                file, = self.board.path.with_suffix(".runs").glob("1/*.md")
                file.write_text("不同版本")
            return invoke(name, args, **flags)
        with patch.object(self.board, "invoke", side_effect=alter), self.assertRaisesRegex(ValueError, "交付文件"):
            run("team")
        task = self.info()
        self.assertEqual(task["state"], "review")
        self.assertFalse(any(e["action"] in ("approve","finish") for e in task["events"]))

    def test_console_retries_bad_evidence_without_repeating_the_report(self):
        self.board.invoke("agent_ensemble_create", dict(ref="desk", agent="Local", prompt="只读分析 sample"))
        def worker(a, path, prompt, timeout, **flags):
            if flags["role"] == "分析":
                return answer("sample 第 1 行 old")
            return answer("检查通过") if self.call.call_count == 2 else review(prompt)
        self.call.side_effect = worker
        out = runner.run_prompt(self.project, self.board, 1, runner.root_key(self.project),
                                "codex", 3, False, threading.Event(), finish_ref="desk")
        self.assertEqual((out["state"],out["calls"]), ("done",3))
        self.assertEqual([c.kwargs["role"] for c in self.call.call_args_list], ["分析","评审","评审"])
        self.assertIn("上一份复核记录未通过校验", self.call.call_args.args[2])
        self.assertNotIn("检查通过", self.call.call_args.args[2])
        self.assertEqual(sum(e["action"] == "submit" for e in self.info()["events"]), 1)

    def test_live_direction_keeps_inputs_budget_and_discards_stale_answer(self):
        steering = runner.Steering()
        self.board.invoke("agent_ensemble_create", dict(ref="local", agent="Local", prompt="只读调查 sample"))
        chats = []

        def client(agent, path, prompt, timeout, conversation, inference, cancel, **kwargs):
            chat = conversation.data
            chats.append(chat)
            ident = chat["id"]
            controls = steering.view()[ident]
            self.assertFalse(cancel.is_set())
            self.assertEqual(controls["models"]["gpt-pro"], list(EFFORTS))
            if len(chats) == 1:
                for message, model, effort in (("", "", ""), ("", "fake", "high"), ("", "gpt-pro", "fake")):
                    with self.assertRaises(ValueError):
                        steering.adjust(ident, message, model, effort)
                steering.adjust(ident, "核对来源", "gpt-pro", "xhigh")
                with self.assertRaises(ValueError):
                    steering.adjust(ident, "重复发送")
                self.assertTrue(cancel.is_set())
                self.assertEqual(steering.view(), {})
                return answer("不能交付这个过期结论")
            self.assertIn(chats[-2]["id"], chat["prior"])
            self.assertIn("核对来源", prompt)
            self.assertIn("只读调查 sample", prompt)
            self.assertEqual((inference["model"], inference["effort"]), ("gpt-pro", "xhigh"))
            if len(chats) == 2:
                with self.assertRaises(ValueError):
                    steering.adjust(ident, "核对来源")
                steering.adjust(ident, "并核查权限")
                raise ValueError("会话已取消")
            self.assertIn("并核查权限", prompt)
            self.assertIn("blocked", controls)
            with self.assertRaisesRegex(ValueError, "预留"):
                steering.adjust(ident, "再试一次")
            return answer("核对完毕")

        self.call.side_effect = client
        result = runner.run_prompt(self.project, self.board, 1, runner.root_key(self.project), "codex",
                                   3, False, threading.Event(), steering=steering)
        self.assertEqual((result["calls"], result["unknown_calls"]), (3, 1))
        self.assertEqual(Path(result["path"]).read_text().strip(), "核对完毕")
        self.assertEqual([c.get("tokens") for c in chats], [10, None, 10])
        self.assertIsNone(result["tokens"])
        self.assertIn("已知 20 tokens", self.info()["events"][-1]["note"])
        self.assertNotIn("不能交付这个过期结论", str(chats[0]["events"]))
        self.assertEqual(steering.view(), {})
        self.assertTrue(chats[0]["redirected"])
        self.assertIn(("user", "核对来源"), [(e["kind"], e["text"]) for e in chats[0]["events"]])
        self.assertEqual([c["status"] for c in chats], ["cancelled", "cancelled", "completed"])

    def test_steering_preserves_concurrent_baseline_and_review_slot(self):
        steering = runner.Steering()
        started, merged = threading.Event(), threading.Event()
        seen = []

        def client(agent, path, prompt, timeout, conversation, role, cancel, **kwargs):
            chat = conversation.data
            ident = chat["id"]
            seen.append((role, chat["step"]))
            if role == "规划":
                return plan(step("慢任务", ["other"]), step("前置修改", ["sample"]), step("消费", after=[2]))
            if role == "评审":
                self.assertIn("blocked", steering.view()[ident])
                self.assertEqual((path / "other").read_text(), "clean")
                self.assertEqual((path / "sample").read_text(), "fixed")
                return review(prompt)
            if chat["step"] == 2:
                self.assertTrue(started.wait(5))
                (path / "sample").write_text("fixed")
                return done("字段定义")
            if chat["step"] == 3:
                self.assertTrue(any("字段定义" in e["text"] and e["kind"] == "handoff" for e in chat["events"]))
                merged.set()
                return answer("消费完成")
            if not started.is_set():
                (path / "other").write_text("dirty")
                (path / "unrelated").touch()
                started.set()
                self.assertTrue(merged.wait(5))
                steering.adjust(ident, "核对覆盖范围")
                self.assertTrue(cancel.is_set())
                raise ValueError("会话已取消")
            self.assertFalse((path / "unrelated").exists())
            self.assertFalse((path / "other").exists())
            self.assertEqual((path / "sample").read_text(), "old")
            self.assertIn("核对覆盖范围", prompt)
            self.assertIn("blocked", steering.view()[ident])
            (path / "other").write_text("clean")
            return answer("完成")

        self.call.side_effect = client
        result = self.start(*self.edit, "--max-calls", "6", "--retries", "0", steering=steering)
        self.assertEqual((result["calls"], result["state"]), (6, "accept"))
        self.assertEqual(seen.count(("开发", 2)), 1)
        self.assertEqual(seen.count(("开发", 1)), 2)
        from service import _snapshot
        task = _snapshot(self.board, 1)
        coders = [c for c in task["conversations"] if c["role"] == "开发"]
        self.assertEqual(len(coders), 3)
        # 步骤 2 先完成。交接、翻页和导出须沿用启动分工，重做步骤 1 不换人。
        planned = {1: "行简 · 开发", 2: "修远 · 开发"}
        team = {m["step"]: m["role_label"] for e in task["events"] for m in e.get("team", []) if m["role"] == "开发"}
        self.assertEqual(team, planned)
        exported = self.board.export(1)
        page = self.board.invoke("agent_ensemble_list", dict(id=1, after=3))["events"]
        for c in coders:
            self.assertEqual(c["role_label"], planned[c["step"]])
            for e in task["events"] + exported + page:
                if e["ref"] == c["ref"]:
                    self.assertEqual(e["role"], c["role_label"])

    def test_steering_capabilities_and_strict_meter(self):
        self.assertEqual(Router().models("dsh"),
                         {"deepseek-flash": ["low", "high"], "deepseek-v4-pro": ["high", "max"]})
        self.cache.write_text("{}")
        steering = runner.Steering()

        def client(agent, path, prompt, timeout, conversation, cancel, **kwargs):
            ident = conversation.data["id"]
            controls = steering.view()[ident]
            self.assertEqual(controls["models"], {})
            if "blocked" in controls:
                with self.assertRaisesRegex(ValueError, "Token"):
                    steering.adjust(ident, "换个方向")
            elif "核对字段名称" not in prompt:
                with self.assertRaises(ValueError):
                    steering.adjust(ident, "", "gpt-pro", "high")
                steering.adjust(ident, "核对字段名称")
                raise ValueError("会话已取消")
            self.assertFalse(cancel.is_set())
            return answer("完成")

        self.call.side_effect = client
        self.assertEqual(self.start("--level", "0", "--max-tokens", "10", steering=steering)["calls"], 1)
        self.assertEqual(self.start("--level", "0", steering=steering)["calls"], 2)

    def test_stop_beats_redirection_and_resume_keeps_only_pending_direction(self):
        self.board.invoke("agent_ensemble_create", dict(ref="local", agent="Local", prompt="只读调查 sample"))
        steering, stop = runner.Steering(), threading.Event()

        def client(agent, path, prompt, timeout, conversation, cancel, **kwargs):
            if self.call.call_count == 1:
                steering.adjust(conversation.data["id"], "补充核对边界")
                stop.set()
                self.assertTrue(cancel.is_set())
                raise ValueError("会话已取消")
            self.assertIn("补充核对边界", prompt)
            return answer("已核对")

        self.call.side_effect = client
        with self.assertRaisesRegex(ValueError, "停止"):
            runner.run_prompt(self.project, self.board, 1, runner.root_key(self.project), "codex",
                              2, False, stop, steering=steering)
        self.assertEqual(self.call.call_count, 1)
        self.assertEqual(steering.view(), {})
        self.assertEqual(self.start("1", "--resume", steering=runner.Steering())["calls"], 2)

    def test_steering_rechecks_owner_before_accepting_change(self):
        steering = runner.Steering()

        def client(agent, path, prompt, timeout, conversation, cancel, **kwargs):
            task = self.info()
            self.board.invoke("agent_ensemble_step", dict(id=1, rev=task["rev"], action="release",
                              agent="Local", ref=task["owner"][1], note="已释放"))
            with self.assertRaisesRegex(ValueError, "占用"):
                steering.adjust(conversation.data["id"], "核对内容")
            self.assertFalse(cancel.is_set())
            return answer("已失效")

        self.call.side_effect = client
        with self.assertRaisesRegex(ValueError, "其他会话"):
            self.start("--level", "0", steering=steering)
        self.assertEqual(self.call.call_count, 1)

    def test_all_roles_can_redirect_and_keep_independent_handoffs(self):
        steering = runner.Steering()
        first, completed = {}, {}

        def client(agent, path, prompt, timeout, conversation, role, **kwargs):
            ident = conversation.data["id"]
            prior = conversation.data["prior"]
            self.assertEqual(conversation.data.get("module"), {"分析": "协议", "开发": "客户端"}.get(role))
            if role not in first:
                first[role] = ident
                steering.adjust(ident, "仅本轮核对"+role)
                raise ValueError("会话已取消")
            if role not in completed:
                self.assertIn(first[role], prior)
                self.assertIn("仅本轮核对"+role, prompt)
            else:
                self.assertNotIn(first[role], prior)
                self.assertNotIn("仅本轮核对"+role, prompt)
            completed[role] = ident
            if role == "规划":
                return plan(dict(step("接口"), module="协议"), dict(step("消费", ["sample"], [1]), module="客户端"))
            if role == "验收设计":
                self.assertIn(completed["规划"], prior)
                return answer('{"cases":[{"id":1,"method":"读取 sample 内容","expected":"fixed"}]}')
            if role == "分析":
                self.assertIn(completed["验收设计"], prior)
                return done("字段说明")
            if role == "协商":
                self.assertTrue({completed["分析"], completed["开发"]}.issubset(prior))
                self.assertTrue(any("字段名是什么" in e["text"] for e in conversation.data["events"]))
                return answer("字段名称为 sample")
            if role == "开发":
                if "协商" not in completed:
                    return answer('{"status":"consult","peer":1,"question":"字段名是什么？"}')
                self.assertIn(completed["协商"], prior)
                self.assertIn("字段名称为 sample", prompt)
                (path / "sample").write_text("fixed")
                return answer("已核实")
            self.assertIn(completed["开发"], prior)
            if role == "互测":
                self.assertIn(completed["验收设计"], prior)
                data = json.loads(review(prompt)["text"])
                data["checks"][0]["method"] = "交叉读取结果文件"
                return answer(json.dumps(dict(data, covered=[1, 2])))
            self.assertIn(completed["互测"], prior)
            self.assertIn("blocked", steering.view()[ident])
            return review(prompt)

        self.call.side_effect = client
        result = self.start(*self.edit, "--rigorous", "--max-calls", "15", "--retries", "0", steering=steering)
        self.assertEqual((result["state"], result["calls"], len(completed)), ("accept", 15, 7))

    def test_benchmark_excludes_unreconciled_restarts(self):
        def worker(agent, path, prompt, timeout, **kw):
            return review(prompt) if "独立只读复核" in prompt else answer("报告", tokens=cost)

        cost = 50
        self.call.side_effect = worker
        self.start("--level", "2", "--auto-finish")
        self.call.side_effect = [ValueError("断连")]
        with self.assertRaisesRegex(ValueError, "断连"):
            self.start("--level", "2", "--retries", "0")
        # 模拟旧库只有领取记录、没有可用断点的同号重启，仍应排除无法对账的样本。
        with closing(sqlite3.connect(self.board.path)) as db, db:
            self.assertEqual(db.execute("DELETE FROM run_progress WHERE task=2").rowcount, 1)
        self.assertFalse(self.info(2).get("resumable"))
        cost = 10
        self.call.side_effect = worker
        self.start("2")
        t = self.info(2)
        self.board.invoke("agent_ensemble_step", dict(id=2, rev=t["rev"], action="finish",
                          agent="Local", ref="local", note="复验通过", artifact=t["artifact"], delivery=t["delivery"]))
        group, = compare(self.board, 1)["groups"]
        self.assertEqual(group["status"], "insufficient")
        self.assertEqual(group["recent"]["ids"], [1])
        self.assertEqual(group["recent"]["tokens_per_task"], 60)

    def test_external_uses_isolated_metered_sessions(self):
        self.mock.stop()
        program = self.project.parent/"外部执行器"
        program.write_text("#!"+sys.executable+"""\n
import json, os, re, sys
from pathlib import Path
request = json.load(sys.stdin)
assert request['mode'] == 'read-only' and request['protocol'] == 'agent-ensemble/1'
assert not any(k.endswith('_KEY') for k in os.environ)
assert os.environ['HOME'] == os.environ['TMPDIR'] and os.environ['AGENT_ENSEMBLE_ASK_ACTIVE']=='1'
assert Path('sample').read_text()=='old' and Path.cwd().name != '演示'
role, prompt = request['role'], request['prompt']
assert role in ('分析','评审') and prompt.count('复核原文')==1
if role=='分析':
    text='sample 文件第一行是 old'
else:
    text=json.dumps(dict(decision='pass',artifact=re.search('sha256:[0-9a-f]{64}',prompt)[0],
        checks=[dict(id=1,method="读取 sample 第一行",expected='old',observed='old',passed=True)],gaps=[]))
print(json.dumps(dict(protocol=request['protocol'], session='review' if role=='评审' else 'read',
                      text=text, tokens=9)))
""", encoding="utf-8")
        program.chmod(0o700)
        args = ("--agent", "external", "--executor", str(program), "--level", "2",
                "--check", "复核原文", "--max-tokens", "20")
        with patch.dict(os.environ, OPENAI_API_KEY="fixture", DEEPSEEK_API_KEY="fixture"):
            result = self.start(*args)
        self.assertEqual((result["state"], result["calls"], result["tokens"]), ("accept", 2, 18))
        actors = [e["ref"] for e in self.info()["events"] if e["agent"] == "External"]
        self.assertEqual(actors, ["read", "review"])
        code = program.read_text()
        program.write_text(code.replace("'review' if role=='评审' else ", ""))
        with self.assertRaisesRegex(ValueError, "重复使用"):
            self.start(*args)
        program.write_text(code.replace("text='sample", "Path('sample').write_text('edit'); text='sample"))
        with self.assertRaisesRegex(ValueError, "范围"):
            self.start(*args)
        self.assertEqual((self.project/"sample").read_text(), "old")

    def test_external_requires_per_run_authorization(self):
        for args in (("--agent", "external"), ("--reviewer", "external", "--executor", "relative"),
                     ("--executor", sys.executable), ("--agent", "external", "--executor", sys.executable,
                                                      "--allow-fallback", "codex")):
            with self.assertRaises(ValueError):
                self.start(*args)
        self.call.assert_not_called()
        self.assertEqual(self.board.invoke("agent_ensemble_list", {}), {"tasks": []})

    def test_upstream_dedup_preserves_ids_and_distinct_tails(self):
        shared = "证据"*470
        context = runner.upstream_context({1: shared, 2: shared, 3: shared+"区别"}, [1, 2, 3])
        refs = json.loads(context.split("：", 1)[1])
        self.assertEqual(set(refs), {"1,2", "3"})
        self.assertTrue(refs["3"].endswith("区别"))
        self.assertNotEqual(refs["1,2"], refs["3"])
        for value in refs.values():
            self.assertIn("省略", value)
            self.assertLessEqual(len(value.encode("utf-16-le")), 1800)
        self.assertEqual(runner.excerpt("📌"*450, 900), "📌"*450)
        clipped = runner.excerpt("开头" + "📌"*455 + "结论", 900)
        self.assertTrue(clipped.startswith("开头") and clipped.endswith("结论"))
        self.assertNotIn("\ufffd", clipped)
        self.assertLessEqual(len(clipped.encode("utf-16-le")), 1800)
        self.assertNotIn("仅测试", runner.excerpt("记录\npassword=" + "仅测试"*130 + "\n末尾", 240))
        text = "开始" + "📌"*180 + "\npassword=仅测试\nsample:13 空值应返回 0\n" + "📌"*140 + "结尾"
        focused = runner.excerpt(text, 360, focus=runner.file_mention(["sample"]))
        self.assertLessEqual(len(focused.encode("utf-16-le")), 720)
        self.assertIn("sample:13 空值应返回 0", focused)
        self.assertNotIn("仅测试", focused)
        self.assertNotIn("\ufffd", focused)
        self.assertEqual(runner.upstream_context({}, []), "")

    def test_single(self):
        self.call.return_value = answer("报告")
        result = self.start("--level", "0")
        self.assertEqual(result["state"], "accept")
        self.assertEqual(Path(result["path"]).read_text(), "报告\n")
        self.assertEqual((result["calls"], result["tokens"]), (1, 10))
        self.assertFalse(self.call.call_args.kwargs["write"])

    def test_local_catalog_and_unavailable_models(self):
        valid = dict(slug="only", visibility="list", supported_reasoning_levels=[dict(effort="high")])
        self.cache.write_text(json.dumps(dict(models=[None, valid, dict(valid, slug="--config"),
                dict(valid, visibility="hide"), dict(valid, supported_in_api=False),
                dict(valid, supported_reasoning_levels=[dict(effort="invalid")])])))
        self.assertEqual(codex_catalog(), [(10000, "only", [2])])
        self.assertEqual(codex_choice([(1,"a",[1,2]), (2,"b",[1,2,4])], 4), ("b","max"))
        self.assertEqual(codex_choice([(1,"a",[1,4])], 2), ("a","max"))
        self.cache.write_text("not-json")
        self.call.return_value = answer("已查阅")
        self.start("--goal", "只读查看样例")
        request = self.call.call_args.kwargs["inference"]
        self.assertEqual((request["model"], request["effort"]), ("", ""))
        self.assertIn("默认", request["reason"])

    def test_shared_physical_root_excludes_other_writers(self):
        from projects import root_key
        key = root_key(self.project)
        with runner.project_lock(self.project, key, True):
            with self.assertRaisesRegex(ValueError, "冲突"):
                self.start("--goal", "修改文案", *self.edit)
        with self.assertRaisesRegex(ValueError, "目录身份"):
            self.start("--root-key", "outdated")
        self.call.assert_not_called()
        self.assertFalse(self.board.path.exists())

    def test_project_group_explicit_scopes_independent_checks_and_budget(self):
        from projects import catalog
        home = self.project.parent
        other = home/"next"
        other.mkdir()
        subprocess.check_call(["git","-c","core.hooksPath="+os.devnull,"clone","-q","--no-local",
                               str(self.project),str(other)])
        index = home/".codex-global-state.json"
        index.write_text(json.dumps({"local-projects":{"group":{
            "name":"项目","rootPaths":[str(self.project),str(other)]}}}))
        item, = catalog("codex")["projects"]
        one, two = [r["key"] for r in item["roots"]]
        args = self.parser.parse_args(["--agent","codex","--goal","只读核对", "--max-calls","6","--max-tokens","40"])
        args.source, args.workspace, args.stamp = "codex", item["id"], item["stamp"]
        prompts = []
        def client(agent,path,prompt,timeout,role,**kw):
            self.assertNotIn(str(other),prompt)
            self.assertNotIn(str(self.project),prompt)
            if role == "评审":
                self.assertEqual(prompt.count("sha256:"), 1)
                return review(prompt)
            prompts.append(prompt)
            return answer("本地交付内容"+str(len(prompts)))
        self.call.side_effect = client
        with patch.dict(os.environ, AGENT_ENSEMBLE_HOME=str(home/"store")):
            for args.scope in [[one,"unknown"],[one,one]]:
                with self.assertRaisesRegex(ValueError,"目录"):
                    runner.collaborate(args)
            self.call.assert_not_called()
            args.scope=[one,two]
            r = runner.collaborate(args)
            self.assertEqual((r["calls"],r["remaining_tokens"]),(4,0))
            self.assertEqual([(i["id"], i["state"]) for i in r["results"]],[(1,"accept"),(1,"accept")])
            self.assertNotEqual(r["results"][0]["path"],r["results"][1]["path"])
            self.assertNotEqual(r["results"][0]["artifact"],r["results"][1]["artifact"])
            self.assertIn(r["results"][0]["artifact"], prompts[1])
            self.assertNotIn("本地交付内容", prompts[1])
            self.call.reset_mock()
            self.call.side_effect = [answer("报告"), answer("无法复核")]
            with self.assertRaises(ValueError):
                runner.collaborate(args)
            self.assertEqual(self.call.call_count,2)

    def test_verify_cannot_touch_other_files(self):
        other = self.project.parent / "other"
        other.write_text("keep")
        body = ("from pathlib import Path\np=Path("+repr(str(other))+")\n"
                "for action in (p.read_text,lambda:p.write_text('changed')):\n"
                " try: action()\n except OSError: continue\n raise SystemExit(3)\n"
                "assert Path('sample').read_text()=='old'")
        rc, _ = runner.verify(["python3","-c",body],self.project,10,threading.Event())
        self.assertEqual(rc,0)
        self.assertEqual(other.read_text(),"keep")

    def test_preview_consult_and_parallel_repair_are_isolated(self):
        policy = Router()
        self.assertEqual(policy.choose("codex","开发",1, step=1,preview=True)["effort"],"medium")
        self.assertFalse(policy.history)
        self.assertEqual(policy.choose("codex","开发",1, step=1)["effort"], "medium")
        retry = policy.choose("codex","开发",1, step=1,repair=True,tight=True)
        self.assertEqual((retry["model"],retry["effort"]), ("gpt-pro","high"))
        self.assertEqual(retry["previous"], "gpt-sol · medium")
        clarified = policy.choose("codex","开发",1, step=1,repair=True,clarified=True)
        self.assertNotIn("previous", clarified)
        self.assertEqual(policy.choose("codex","开发",1, step=2)["effort"], "medium")
        self.assertEqual(policy.choose("codex","分析",3, step=3,finishing=True)["effort"], "medium")
        self.assertEqual(policy.choose("codex","分析",3, step=4,tight=True,merge=True)["effort"], "high")
        self.assertEqual(policy.choose("codex","开发",3, step=5,goal="更新 README 文案")["effort"], "medium")
        self.assertEqual(policy.choose("codex","开发",1, step=6,goal="修复并发缓存")["effort"], "high")
        self.assertEqual(policy.choose("codex","评审",3, strict=True,tight=True)["effort"], "max")

    def test_session_metadata_and_manual_reviewer(self):
        def client(agent, path, prompt, timeout, inference, role, **kw):
            if role == "评审":
                self.assertEqual((agent,inference["model"],inference["effort"]), ("dsh","deepseek-v4-pro","max"))
                return dict(review(prompt),agent="DSH",tokens=None)
            self.assertEqual(agent,"codex")
            self.assertEqual(self.info()["team"][0]["inference"],inference)
            return dict(answer("证据", 42),actual_model="reported",actual_effort="medium")
        self.call.side_effect = client
        self.start("--goal","只读核对跨模块兼容性","--reviewer","dsh")
        check, review_info = [e["inference"] for e in self.info()["events"] if "inference" in e]
        self.assertEqual((check["model"],check["effort"],check["tokens"]),("gpt-pro","high",42))
        self.assertEqual((check["actual_model"],check["actual_effort"]),("reported","medium"))
        self.assertNotIn("actual_model",review_info)
        self.assertIsNone(review_info["tokens"])
        self.assertEqual([e["inference"] for e in self.board.export(1) if "inference" in e], [check,review_info])
        t = self.info()
        with self.assertRaisesRegex(ValueError,"不支持"):
            self.board.invoke("agent_ensemble_step",dict(id=1,rev=t["rev"],agent="Local",ref="local",
                              action="note",note="伪造",inference=check))

    def test_token_pressure_preserves_independent_review(self):
        def client(agent,path,prompt,timeout,role,**kw):
            if role == "规划":
                return dict(plan(step("阅读")),tokens=75)
            return review(prompt) if role=="评审" else answer("报告")
        self.call.side_effect = client
        result = self.start("--goal","跨模块定位错误","--max-tokens","100")
        self.assertEqual(result["tokens"],95)
        routes = [c.kwargs["inference"] for c in self.call.call_args_list]
        self.assertEqual([r["effort"] for r in routes],["xhigh","medium","xhigh"])
        self.assertIn("余量",routes[1]["reason"])

    def test_notes_do_not_invalidate_live_work_or_review(self):
        def worker(agent, path, prompt, timeout, **kw):
            for i in range(9):
                self.board.invoke("agent_ensemble_step", dict(id=1, action="note", rev=self.info()["rev"],
                                  agent="Local", ref="other", note=f"补充 {i}"))
            return review(prompt) if "独立只读复核" in prompt else answer("报告")
        self.call.side_effect = worker
        r = self.start("--level", "2", "--auto-finish")
        self.assertEqual((r["calls"], r["state"]), (2, "done"))
        self.assertEqual(sum(e["note"].startswith("补充 ") for e in self.board.export(1)), 18)

    def test_missing_contradictory_or_incomplete_checks_stop_auto_finish(self):
        def bad(agent, path, prompt, timeout, **kw):
            if "独立只读复核" not in prompt:
                return answer("报告")
            payload = json.loads(review(prompt)["text"])
            payload.update(change)
            return answer(json.dumps(payload))
        self.call.side_effect = bad
        for n, change in enumerate((dict(checks=None, evidence="已检查"), dict(gaps=["未覆盖异常"]),
                                    dict(failed_steps=[1]),
                                    dict(evidence="未复现，缺少验证环境"),
                                    dict(checks=[dict(id=1, method="执行脚本", observed="未执行测试", passed=True)]),
                                    dict(checks=[dict(id=1, method="执行脚本", observed="返回码为 0", passed=False)]),
                                    dict()), 1):
            with self.assertRaisesRegex(ValueError, "复核"):
                self.start("--level", "2", "--check", "复现\n给出输出" if not change else "复现", "--auto-finish")
            self.assertEqual(self.info(n)["state"], "review")

    def test_unmetered_client_rejected_before_call(self):
        for flag in ("--reviewer", "--agent", "--allow-fallback"):
            with self.assertRaisesRegex(ValueError, "max-calls"):
                self.start("--level", "2", flag, "dsh", "--max-tokens", "50")
        self.call.assert_not_called()
        self.assertFalse(self.board.path.exists())

    def test_review_matches_observations_and_allows_negative_cases(self):
        item = dict(id=1, method="重放三次，核对事件列表", expected="未复现原故障", observed="未复现原故障", passed=True)
        data = dict(decision="pass", artifact="v", gaps=[], checks=[item])
        self.assertEqual(runner.review_result(data, "v", ["重放"])[0], "pass")
        item.update(method="查询待核实记录数量", expected="待核实项为 0 条", observed="待核实项为 0 条")
        self.assertEqual(runner.review_result(data, "v", ["重放"])[0], "pass")
        for expected, observed in [("0", "1"), ("0", "5 项测试均失败"), ("5 项测试均失败", "5 项测试均失败"),
                                   ("没有运行测试", "没有运行测试"), ("待核实", "待核实")]:
            item.update(expected=expected, observed=observed)
            with self.assertRaisesRegex(ValueError, "复核"):
                runner.review_result(data, "v", ["重放"])

    def test_multistep_review_requires_distinct_step_evidence(self):
        first = dict(id=1, method="重放三次，核对事件列表", expected="仅有两项", observed="仅有两项", passed=True)
        second = dict(first, id=2, method="从客户端核对列表")
        record = dict(decision="pass", artifact="a", checks=[first], gaps=[])
        for rows in (None, [], [first], [first, first], [first, dict(second, id=True)],
                     [first, dict(first, id=2)], [first, dict(second, passed=False)],
                     [first, dict(second, observed="三项")], [first, dict(second, method="未实际执行测试")],
                     [first, dict(second, method="未实际核实第二步")],
                     [first, dict(second, method="没有核查第二步")],
                     [first, dict(second, expected="无法核验", observed="无法核验")],
                     [first, dict(second, expected="无法核实", observed="无法核实")],
                     [first, dict(second, method="检查方法", expected="预期值", observed="预期值")],
                     [first, dict(second, method=first["method"]+"。")]):
            with self.subTest(rows=rows), self.assertRaisesRegex(ValueError, "复核"):
                runner.review_result(dict(record, step_checks=rows), "a", ["核对"], step_count=2)
        for opts in (dict(step_count=1), dict(coverage=1)):
            self.assertEqual(runner.review_result(dict(record, covered=[1], step_checks=[]),
                                                  "a", ["核对"], **opts)[0], "pass")
            with self.assertRaisesRegex(ValueError, "复核"):
                runner.review_result(dict(record, covered=[1], step_checks=[dict(first, passed=False)]),
                                     "a", ["核对"], **opts)
        record["step_checks"] = [first, second]
        with self.assertRaisesRegex(ValueError, "产物不匹配"):
            runner.review_result(record, "b", ["核对"], step_count=2)
        self.assertIn("步骤 2", runner.review_result(record, "a", ["核对"], step_count=2)[1])
        first["method"], second["method"] = "核对 a.py", "核对 apy"
        self.assertEqual(runner.review_result(record, "a", ["核对"], step_count=2)[0], "pass")

    def test_multistep_review_resumes_only_at_missing_evidence(self):
        from service import _snapshot
        goal = "核对输入" + "的限制"*32 + "禁止遗漏尾部条件"
        roles = []
        def client(agent, path, prompt, timeout, role, **kw):
            roles.append(role)
            if role == "规划":
                return plan(step(goal), step("复现输出", after=[1]))
            if role == "评审":
                self.assertIn("禁止遗漏尾部条件", prompt)
                data = json.loads(review(prompt)["text"])
                if roles.count(role) == 1:
                    data.pop("step_checks", None)
                return answer(json.dumps(data))
            return done("已核对输入") if "只负责本步："+goal in prompt else answer("已复现输出")
        self.call.side_effect = client
        with self.assertRaisesRegex(ValueError, "复核"):
            self.start("--level", "3", "--max-calls", "5", "--auto-finish")
        task = self.info()
        self.assertEqual(task["state"], "review")
        result = self.start("1", "--resume")
        self.assertEqual((result["state"], result["artifact"]), ("accept", task["artifact"]))
        self.assertEqual(roles, ["规划", "分析", "分析", "评审", "评审"])
        self.assertIn("步骤 2", self.info()["events"][-1]["note"])
        before, after = [c for c in _snapshot(self.board, 1)["conversations"] if c["role"] == "评审"]
        self.assertIn("每个步骤", before["events"][-1]["review_issue"])
        self.assertNotIn("review_issue", after["events"][-1])

    def test_long_review_retains_last_observation_on_same_delivery(self):
        def worker(agent, path, prompt, timeout, **kw):
            if "独立只读复核" not in prompt:
                return answer("报告")
            data = json.loads(review(prompt)["text"])
            data["checks"][0]["method"] = "检查日志记录"*1500
            data["checks"].append(dict(id=2, method="核对保留条目", expected="共 17 项", observed="共 17 项", passed=True))
            return answer(json.dumps(data))
        self.call.side_effect = worker
        self.start("--level", "2", "--check", "定位日志\n核对条目", "--auto-finish")
        approval, finish = self.info()["events"][-2:]
        self.assertEqual((approval["action"], finish["action"]), ("approve", "finish"))
        self.assertIn("2. 核对保留条目 → 共 17 项", approval["review_detail"])
        self.assertNotIn("review_detail", finish)
        self.assertLessEqual(len(approval["note"]), 700)
        from service import _snapshot
        message = _snapshot(self.board, 1)["conversations"][-1]["events"][-1]["text"]
        self.assertIn("2. 核对保留条目 → 共 17 项", message)
        self.assertLessEqual(len(message), 8192)
        self.assertFalse(message.startswith("{"))

    def test_console_resolves_optional_questions_without_promoting_a_question_to_delivery(self):
        from service import _snapshot
        prompt = "只读分析 sample 并给出结论"
        self.board.invoke("agent_ensemble_create", dict(ref="local",agent="Local",prompt=prompt))
        self.call.side_effect = [answer("需要我继续吗？"), answer("sample 原文是 old。")]
        result = runner.run_prompt(self.project,self.board,1,runner.root_key(self.project),"codex",
                                   2,False,threading.Event())
        self.assertEqual((result["state"],result["calls"]),("accept",2))
        final = _snapshot(self.board,1)
        first, second = final["conversations"]
        self.assertEqual(second["prior"],[first["id"]])
        self.assertIn("沿用原要求",self.call.call_args[0][2])
        self.assertNotIn("question",final)
        self.assertIn("自动继续",str(final["events"]))

    def test_console_recheck_stops_after_one_retry(self):
        self.board.invoke("agent_ensemble_create",dict(ref="local",agent="Local",prompt="只读分析当前项目"))
        self.call.side_effect = [answer("待补充 · 请提供项目目录"),answer("待补充 · 请提供项目目录")]
        with self.assertRaisesRegex(ValueError,"待补充"):
            runner.run_prompt(self.project,self.board,1,runner.root_key(self.project),"codex",
                              5,False,threading.Event())
        self.assertEqual(self.info()["calls_used"],2)
        self.assertNotIn("delivery",self.info())

    def test_no_recheck_beyond_budget_or_for_new_permission(self):
        for text in ("是否需要我继续？", "请问是否需要我继续执行？", "要查哪个城市？"):
            self.assertEqual(runner.clarification(text),text)
        for question in ("是否继续部署到生产？", "请提供密钥", "请上传私有文件", "要查哪个城市？"):
            self.assertFalse(runner.local_answer(question))
        self.assertFalse(runner.local_answer("是否允许发布天气预报？",True))
        self.assertEqual(runner.clarification("是否允许发布天气预报？"),"是否允许发布天气预报？")
        self.board.invoke("agent_ensemble_create",dict(ref="local",agent="Local",prompt="只读分析当前项目"))
        self.call.return_value = answer("是否需要我继续？")
        with self.assertRaisesRegex(ValueError,"待补充"):
            runner.run_prompt(self.project,self.board,1,runner.root_key(self.project),"codex",
                              1,False,threading.Event())
        self.assertEqual(self.call.call_count,1)
        self.assertTrue(self.info()["budget_blocked"])

    def test_forecast_city_and_source_have_strict_limits(self):
        for text in ("明天我家天气","离线明天天气","代码明天天气","北京明天天气，不联网",
                     "预测明天杭州的天气，仅用我提供的数据","预测一下这个项目明天的天气","北京明天上海天气"):
            self.assertIsNone(forecast.request(text))
        with patch("forecast._get") as get:
            stop = threading.Event()
            for text in ("我住西湖区","离线计算","项目名","我的真名张三","默认","杭州，别联网"):
                self.assertIsNone(forecast.city(text))
                self.assertIsNone(forecast.lookup(text,stop))
            stop.set()
            self.assertIsNone(forecast.lookup("杭州",stop))
            get.assert_not_called()
        self.assertEqual(forecast.request("请预测一下明天的天气怎么样，请使用多种算法"),"")
        self.assertEqual(forecast.request("杭州市明天天气如何？"),"杭州")
        self.assertEqual(forecast.request("预测一下明天杭州的天气怎么样"),"杭州")
        self.assertEqual(forecast.city("我在杭州市"),"杭州")
        from workflow import prompt_plan
        self.assertIn("预测结果",prompt_plan("杭州明天天气如何？","codex")[1])

    def test_forecast_uses_verified_public_data_before_first_call(self):
        from service import _snapshot
        from datetime import datetime, timedelta, timezone
        tomorrow=(datetime.now(timezone.utc)+timedelta(hours=8,days=1)).date().isoformat()
        geo=dict(results=[dict(name="杭州",feature_code="PPL",latitude=30,longitude=102),
                          dict(name="杭州市",feature_code="PPLA",latitude=30.29,longitude=120.16)])
        daily=dict(time=["",tomorrow])
        for model in ("gfs_seamless","ecmwf_ifs025"):
            for field, n in (("temperature_2m_min",8),("temperature_2m_max",15),("precipitation_sum",0.5)):
                daily[field+"_"+model]=[None,n]
        report=dict(utc_offset_seconds=28800,daily=daily)
        self.board.invoke("agent_ensemble_create",dict(ref="local",agent="Local",prompt="预测明天杭州市天气，请用多种算法"))
        self.call.side_effect = [answer("待补充 · 请提供气象预报"), answer("两组预报均为 8 至 15 度。")]
        with patch("forecast._get",side_effect=[geo,report]) as get:
            out=runner.run_prompt(self.project,self.board,1,runner.root_key(self.project),"codex",
                                  2,False,threading.Event(),launch=("read","预报"))
        self.assertEqual((out["state"],out["calls"]),("accept",2))
        self.assertEqual(get.call_count,2)
        self.assertEqual(get.call_args_list[0].args[2],dict(name="杭州",language="zh",count=10))
        self.assertEqual(get.call_args_list[1].args[2]["longitude"],120.16)
        for call in self.call.call_args_list:
            self.assertIn("GFS · 8～15",call.args[2])
            self.assertIn("ECMWF IFS",call.args[2])
            self.assertIn(tomorrow,call.args[2])
        first, second = _snapshot(self.board,1)["conversations"]
        self.assertIn("Open-Meteo",str(first["events"]))
        self.assertEqual(second["prior"],[first["id"]])
        for invalid in (dict(time=["","2000-01-01"]),dict(daily,precipitation_sum_gfs_seamless=[0,None])):
            with patch("forecast._get",side_effect=[geo,dict(report,daily=invalid)]):
                self.assertIsNone(forecast.lookup("杭州",threading.Event()))
        geo["results"][0]["feature_code"]="PPLA"
        with patch("forecast._get",return_value=geo) as get:
            self.assertIsNone(forecast.lookup("杭州",threading.Event()))
            self.assertEqual(get.call_count,1)

    def test_weather_lookup_failure_keeps_original_task_and_single_model_call(self):
        self.board.invoke("agent_ensemble_create",dict(ref="local",agent="Local",prompt="预测一下明天的天气怎么样，请使用多种算法"))
        def launch(answer=None):
            return runner.run_prompt(self.project,self.board,1,runner.root_key(self.project),"codex",
                                     1,False,threading.Event(),launch=("read","预报"),
                                     rev=self.info()["rev"],resume=bool(answer),answer=answer)
        with patch("forecast._get",side_effect=TimeoutError) as get:
            with self.assertRaisesRegex(ValueError,"哪个城市"):
                launch()
            get.assert_not_called()
            with self.assertRaisesRegex(ValueError,"未取得"):
                launch("杭州")
            self.assertEqual(get.call_count,1)
            self.assertEqual(self.info()["calls_used"],0)
            self.call.return_value=answer("根据输入记录估计，三日均值为 18℃。")
            result=launch("仅用我给出的 16、18、20℃")
            self.assertEqual(result["state"],"accept")
            self.assertEqual(get.call_count,1)
            self.assertEqual(self.call.call_count,1)

    def test_questions_never_become_a_delivery_or_replay_other_messages(self):
        from service import _snapshot, _run_options
        self.call.side_effect = [answer("请问您需要预测哪个城市的天气？"),
                                answer("缺少气象观测，无法给出真实预报。"),
                                answer("按给出的三天记录比较两种算法。")]
        self.board.invoke("agent_ensemble_create", dict(ref="local",agent="Local",prompt="预测明天天气，仅根据我提供的资料"))
        with self.assertRaisesRegex(ValueError, "待补充"):
            runner.run_prompt(self.project, self.board, 1, runner.root_key(self.project), "codex",
                              3, False, threading.Event())
        task = _snapshot(self.board, 1)
        self.assertEqual(task["interruption"], "needs_input")
        self.assertIn("城市", task["question"])
        self.assertNotIn("delivery", task)
        self.board.invoke("agent_ensemble_step", dict(id=1, action="note", agent="Local", ref="other",
                          rev=task["rev"], note="第三方留言不可传给模型"))
        def resume(text):
            t = self.info()
            return runner.run_prompt(self.project, self.board, 1, runner.root_key(self.project), "codex",
                                     None, False, threading.Event(), rev=t["rev"], resume=True,
                                     answer=text, launch=_run_options(t)["codex"])
        with self.assertRaisesRegex(ValueError, "待补充"):
            resume("杭州")
        self.assertEqual(self.info()["calls_used"], 2)
        self.assertEqual(resume("三天的模拟温度为 16、18、20")["state"], "accept")
        prompt = self.call.call_args[0][2]
        self.assertIn("杭州", prompt)
        self.assertIn("三天的模拟温度", prompt)
        self.assertIn("哪个城市", prompt)
        self.assertIn("缺少气象观测", prompt)
        self.assertNotIn("第三方留言", prompt)
        self.assertEqual(runner.clarification("待补充 · 请指定城市"),"请指定城市")
        self.assertEqual(runner.clarification('{"status":"needs_input","question":"指定日期"}'),"指定日期")
        for question in ("请问需要预测哪个城市的天气？例如北京、上海或杭州。","你所在的城市是哪里？",
                         "无法预测，因为未提供城市信息。请补充城市。"):
            self.assertEqual(runner.clarification(question),question)
        from service import _answer
        for fact in ("补充资料：杭州","补充：杭州，最近三天16、18、20。","点击删除按钮出现异常","仅分析 UI 中‘修改’按钮"):
            self.assertEqual(_answer(task,dict(answer=fact)),fact)
        for edit in ("补充资料：修改 README","补充：部署到生产服务器","删除按钮并提交代码","补充说明："):
            with self.assertRaises(ValueError):
                _answer(task,dict(answer=edit))
        for text in ("请问一下？以下提供两种算法。","请提供测试样本。这里是方案。","你的报告准备好了吗？",
                     "缺少现场记录，无法实测。以下是可执行的排查方案。"):
            self.assertIsNone(runner.clarification(text))

    def test_exhausted_checkpoint_is_blocked_before_dispatch(self):
        from service import _snapshot, _run_options
        self.call.side_effect = [answer("受阻，请提供城市")]
        with self.assertRaises(ValueError):
            self.start("--level","0","--max-calls","1")
        task = _snapshot(self.board, 1)
        self.assertEqual((task["calls_used"],task["calls_limit"]), (1,1))
        self.assertTrue(task["budget_blocked"])
        self.assertEqual(_snapshot(self.board)[0]["attention"], "budget")
        with self.assertRaisesRegex(ValueError,"调用"):
            _run_options(task)
        self.assertEqual(self.call.call_count, 1)
        self.assertNotIn("待补充 ·", self.call.call_args[0][2])

    def test_interrupted_planning_preserves_budget_and_blocks_redispatch(self):
        from service import _snapshot, _run_options
        self.board.invoke("agent_ensemble_create", dict(ref="local", agent="Local", prompt="修复重连后的重复日志"))
        self.call.side_effect = [ValueError("规划连接中断")]
        with self.assertRaisesRegex(ValueError, "规划连接中断"):
            runner.run_prompt(self.project, self.board, 1, runner.root_key(self.project), "codex",
                              3, True, threading.Event())
        task = _snapshot(self.board, 1)
        self.assertEqual((task["state"], task["resume_mode"]), ("ready", "write"))
        self.assertEqual((task["calls_used"], task["calls_needed"], task["calls_limit"]), (1, 3, 3))
        self.assertTrue(task["budget_blocked"])
        with self.assertRaisesRegex(ValueError, "已调用 1 次"):
            _run_options(task, 32)
        for extra in (("--resume",), ()):
            with self.assertRaisesRegex(ValueError, "上限不足|预算不足"):
                self.start("1", "--write", "--verify", runner.PROMPT_VERIFY, "--max-calls", "32", *extra)
        self.assertEqual(self.call.call_count, 1)
        self.assertEqual(self.info()["rev"], task["rev"])

    def test_replanning_uses_original_cap_and_latest_direction(self):
        self.board.invoke("agent_ensemble_create", dict(ref="local", agent="Local", prompt="跨模块只读核对 sample"))
        steering, stop = runner.Steering(), threading.Event()
        roles = []
        def client(agent, path, prompt, timeout, role, conversation, **kwargs):
            roles.append(role)
            if len(roles) == 1:
                steering.adjust(conversation.data["id"], "先核对配置分支")
                stop.set()
                raise ValueError("规划已取消")
            if role == "规划":
                self.assertIn("先核对配置分支", prompt)
                self.assertIn("最多规划 1 步", prompt)
                return plan(step("配置"))
            return review(prompt) if role == "评审" else answer("已定位配置")
        self.call.side_effect = client
        with self.assertRaisesRegex(ValueError, "停止"):
            runner.run_prompt(self.project, self.board, 1, runner.root_key(self.project), "codex",
                              4, False, stop, steering=steering)
        task = self.info()
        self.assertEqual((task["calls_used"], task["calls_needed"], task["calls_limit"]), (1, 3, 4))
        result = self.start("1", "--resume", "--max-calls", "32", steering=runner.Steering())
        self.assertEqual((result["calls"], result["state"], result["unknown_calls"]), (4, "accept", 1))
        self.assertEqual(roles, ["规划", "规划", "分析", "评审"])

    def test_replanning_needs_reservation_for_execution_and_review(self):
        for ident, cap in ((1,30), (2,40)):
            self.board.invoke("agent_ensemble_create", dict(ref="local", agent="Local", prompt="跨模块只读核对 sample"))
            self.call.side_effect = [answer("计划格式错误")]
            with self.assertRaisesRegex(ValueError, "JSON"):
                self.start(str(ident), "--max-tokens", str(cap), "--reserve-tokens", "10")
            task = self.info(ident)
            self.assertEqual((task["calls_used"], task["calls_needed"]), (1,3))
            if cap == 30:
                self.assertTrue(task.get("token_blocked") and task.get("budget_blocked"))
                self.assertIn("预留", task["run_blocked"])
                with self.assertRaisesRegex(ValueError, "预留"):
                    self.start(str(ident), "--resume")
                self.assertEqual(self.info(ident)["rev"], task["rev"])
                self.assertEqual(self.call.call_count, 1)
            else:
                self.assertNotIn("run_blocked", task)
                self.call.side_effect = lambda a,p,prompt,*args,role,**kw: (
                    plan(step("核对")) if role=="规划" else review(prompt) if role=="评审" else answer("分析结论"))
                result = self.start(str(ident), "--resume")
                self.assertEqual((result["state"],result["tokens"]), ("accept",40))

    def test_oversized_plan_retains_paid_call_and_blocks_repeat_dispatch(self):
        from service import _snapshot, _run_options
        self.board.invoke("agent_ensemble_create", dict(ref="local", agent="Local", prompt="修复重连后的重复日志"))
        self.call.return_value = plan(step("修改入口", ["sample"]), step("复验", after=[1]))
        with self.assertRaisesRegex(ValueError, "调用上限不足"):
            runner.run_prompt(self.project, self.board, 1, runner.root_key(self.project), "codex",
                              3, True, threading.Event())
        task = _snapshot(self.board, 1)
        self.assertEqual((task["state"], task["resume_mode"]), ("ready", "write"))
        self.assertEqual((task["calls_used"], task["calls_needed"], task["calls_limit"]), (1, 3, 3))
        self.assertTrue(task["budget_blocked"])
        self.assertEqual(_snapshot(self.board)[0]["attention"], "budget")
        with self.assertRaisesRegex(ValueError, "已调用 1 次"):
            _run_options(task, 32)
        for extra in (("--resume",), ()):
            with self.assertRaisesRegex(ValueError, "上限不足|预算不足"):
                self.start("1", "--write", "--verify", runner.PROMPT_VERIFY, "--max-calls", "32", *extra)
        self.assertEqual(self.call.call_count, 1)
        self.assertEqual(self.info()["rev"], task["rev"])

    def test_resume_after_switch_reuses_receipt_and_budget(self):
        self.call.side_effect = [plan(step("定位"), step("核查", after=[1])), done("已定位入口"), ValueError("中断")]
        with self.assertRaisesRegex(ValueError, "中断"):
            self.start("--level", "3", "--retries", "0", "--max-calls", "5")
        self.assertTrue(self.info()["resumable"])
        def follow(agent, path, prompt, timeout, **kw):
            if "独立只读复核" in prompt:
                self.assertEqual(agent, "codex")
                return review(prompt)
            self.assertEqual(agent, "dsh")
            self.assertIn("已定位入口", prompt)
            return dict(answer("已核查", None), agent="DSH")
        self.call.side_effect = follow
        r = self.start("1", "--resume", "--agent", "dsh", "--reviewer", "codex")
        self.assertEqual((r["state"], r["calls"], r["unknown_calls"]), ("accept", 5, 2))
        self.assertEqual(self.call.call_count, 5)
        self.assertEqual(Path(r["path"]).read_text(), "已定位入口\n\n已核查\n")
        self.assertFalse(self.info().get("resumable"))

    def test_restore_patch_only_to_isolated_copy(self):
        def partial(agent, path, prompt, timeout, **kw):
            if "只读规划" in prompt:
                return plan(step("改动", ["sample"]), step("检查", after=[1]))
            if kw["write"]:
                (path/"sample").write_text("fixed")
                return done("修改完成")
            raise ValueError("连接中断")
        self.call.side_effect = partial
        with self.assertRaisesRegex(ValueError, "连接中断"):
            self.start(*self.edit, "--retries", "0")
        self.assertEqual(self.info()["resume_mode"], "write")
        with self.assertRaisesRegex(ValueError, "验证命令"):
            self.start("1", "--resume", "--write", "--verify", "false")
        self.assertEqual(self.call.call_count, 3)
        def check(agent, path, prompt, timeout, **kw):
            self.assertFalse(kw["write"])
            self.assertEqual((path/"sample").read_text(), "fixed")
            return review(prompt) if "独立只读复核" in prompt else answer("重新验证")
        self.call.side_effect = check
        result = self.start("1", "--resume", *self.edit)
        self.assertEqual((result["calls"], result["state"]), (5, "accept"))
        self.git("apply", "--check", result["path"])

    def test_resume_interrupted_review_does_not_resubmit(self):
        self.call.side_effect = [answer("独立调查"), answer("无法解析")]
        with self.assertRaisesRegex(ValueError, "JSON"):
            self.start("--level", "2", "--auto-finish")
        before = self.info()
        self.assertTrue(before["resumable"])
        evidence = [e["inference"] for e in before["events"] if e["role"]=="明澈 · 评审"]
        self.assertEqual(evidence[0]["effort"], "xhigh")
        self.call.side_effect = [answer("再次中断")]
        with self.assertRaisesRegex(ValueError, "JSON"):
            self.start("1", "--resume")
        route = self.call.call_args.kwargs["inference"]
        self.assertEqual((route["previous"],route["effort"]), ("gpt-pro · xhigh","max"))
        self.assertTrue(self.info()["resumable"])
        self.call.side_effect = lambda a, p, prompt, *args, **kw: review(prompt)
        r = self.start("1", "--resume")
        self.assertEqual((r["state"], r["calls"]), ("accept", 4))
        self.assertEqual(runner.Practice(self.board.path).summary()["known_tokens"], 40)
        self.assertEqual((r["artifact"], r["delivery"]), (before["artifact"], before["delivery"]))
        self.assertEqual(sum(e["title"].startswith("交付") for e in self.board.export(1)), 1)

    def test_rejected_bytes_remain_rejected_after_resume(self):
        self.call.side_effect = [answer("同一报告"), answer("坏格式")]
        with self.assertRaisesRegex(ValueError, "JSON"):
            self.start("--level", "2")
        def repeat(agent, path, prompt, timeout, **kw):
            return review(prompt, "reject") if "独立只读复核" in prompt else answer("同一报告")
        self.call.side_effect = repeat
        with self.assertRaisesRegex(ValueError, "重复交付"):
            self.start("1", "--resume")
        task = self.info()
        self.assertEqual((task["state"],task["calls_used"],task["calls_needed"]), ("ready",4,2))
        def fix(agent, path, prompt, timeout, role, **kw):
            if role == "评审":
                return review(prompt)
            self.assertIn("独立复验记录", prompt)
            return answer("已按反例修订")
        self.call.side_effect = fix
        result = self.start("1", "--resume")
        self.assertEqual((result["state"],result["calls"]), ("accept",6))

    def test_refuse_mismatched_task_and_meter(self):
        self.call.side_effect = [answer("报告甲"), answer("复核中止"), answer("报告乙"), answer("复核中止")]
        for goal in ("任务甲", "任务乙"):
            with self.assertRaisesRegex(ValueError, "JSON"):
                self.start("--goal", goal, "--level", "2")
        with closing(sqlite3.connect(self.board.path)) as db, db:
            db.execute("UPDATE run_progress SET (data,patch,digest)=(SELECT data,patch,digest FROM run_progress WHERE task=2) WHERE task=1")
            db.execute("UPDATE run_progress SET meter='{}' WHERE task=2")
        for task in ("1", "2"):
            with self.assertRaisesRegex(ValueError, "断点"):
                self.start(task, "--resume")
        self.assertEqual(self.call.call_count, 4)

    def test_long_failure_log_resumes_correction(self):
        def build(agent, path, prompt, timeout, **kw):
            if "只读规划" in prompt:
                return plan(step("修改", ["sample"]))
            if "验证失败" in prompt:
                raise ValueError("临时故障")
            (path/"sample").write_text("wrong")
            return answer("完成")
        self.call.side_effect = build
        with patch("runner.verify", return_value=(1, "x"*600+"尾部")), self.assertRaisesRegex(ValueError, "临时故障"):
            self.start(*self.edit)
        def fix(agent, path, prompt, timeout, **kw):
            if "独立只读复核" in prompt:
                return review(prompt)
            self.assertIn("尾部", prompt)
            (path/"sample").write_text("fixed")
            return answer("已修改")
        self.call.side_effect = fix
        self.assertEqual(self.start("1", "--resume", *self.edit)["state"], "accept")

    def test_cannot_resume_changed_delivery_or_expired_version(self):
        self.call.side_effect = [answer("独立调查"), answer("无效复核")]
        with self.assertRaisesRegex(ValueError, "JSON"):
            self.start("--level", "2")
        item = self.info()
        folder = self.board.path.with_suffix(".runs")/"1"
        next(folder.glob("*.md")).write_text("结果已变")
        with self.assertRaisesRegex(ValueError, "交付文件已改变"):
            self.start("1", "--resume")
        self.assertEqual(self.call.call_count, 2)
        self.board.invoke("agent_ensemble_step", dict(id=1, action="reject", rev=self.info()["rev"],
                          delivery=item["delivery"], artifact=item["artifact"], agent="Local", ref="lead", note="换版"))
        self.assertFalse(self.info().get("resumable"))
        with self.assertRaisesRegex(ValueError, "无可用断点"):
            self.start("1", "--resume")

    def test_meter_and_baseline_cannot_be_bypassed_on_resume(self):
        self.call.side_effect = [answer("分析"), answer("复核中断")]
        with self.assertRaisesRegex(ValueError, "JSON"):
            self.start("--level", "2", "--max-tokens", "1000", "--max-calls", "3")
        with self.assertRaisesRegex(ValueError, "DSH"):
            self.start("1", "--resume", "--reviewer", "dsh")
        self.git("commit", "--allow-empty", "-qm", "other")
        with self.assertRaisesRegex(ValueError, "基线"):
            self.start("1", "--resume")
        self.assertEqual(self.call.call_count, 2)

    def test_alert_and_feedback_do_not_create_extra_calls(self):
        def analysis(agent, path, prompt, timeout, **kw):
            if "独立只读复核" in prompt:
                return review(prompt)
            kw["on_alert"]("静默提醒")
            return answer("分析结果")
        self.call.side_effect = analysis
        self.start("--level", "2")
        self.assertTrue(any("静默提醒" in e["note"] for e in self.info()["events"]))
        profile = runner.Practice(self.board.path)
        self.assertEqual(profile.summary()["known_tokens"], 20)
        self.assertTrue(profile.hint("read-2", "分析"))
        self.assertEqual(self.call.call_count, 2)

    def test_only_selected_clients_can_run_even_after_failure(self):
        with self.assertRaisesRegex(ValueError, "不再自动切换"):
            self.start("--allow-fallback", "dsh")
        self.call.assert_not_called()
        self.call.side_effect = [ValueError("所选客户端不可用"), ValueError("仍不可用")]
        with self.assertRaisesRegex(ValueError, "仍不可用"):
            self.start("--level", "2", "--agent", "dsh")
        self.assertEqual([c.args[0] for c in self.call.call_args_list], ["dsh", "dsh"])
        self.call.reset_mock()
        self.call.side_effect = lambda agent,path,prompt,*a,role,**kw: review(prompt) if role=="评审" else answer("依据")
        self.start("--level", "2", "--agent", "dsh", "--reviewer", "codex")
        self.assertEqual([c.args[0] for c in self.call.call_args_list], ["dsh", "codex"])

    def test_auto_read_needs_no_planner_and_never_grants_writes(self):
        self.call.return_value = answer("依据")
        self.assertEqual(self.start("--goal","调研项目架构")["level"], 0)
        self.assertEqual(self.call.call_count, 1)
        with self.assertRaisesRegex(ValueError, "只读"):
            self.start("--goal", "只读分析", *self.edit)
        self.assertEqual(self.call.call_count, 1)

    def test_auto_promotes_existing_task_on_discovered_dependencies(self):
        task = self.board.invoke("agent_ensemble_create", dict(title="更新页面文案", check="显示新文案",
                                                             agent="Local", ref="local"))
        self.assertEqual(task["level"], 1)
        def client(agent, path, prompt, timeout, role, **kw):
            if role == "规划":
                return answer(json.dumps(dict(level=1, high=False, steps=[
                    step("更新", ["sample"]),step("下游核对", after=[1])])))
            if role == "开发":
                (path/"sample").write_text("fixed")
                return done("已更新")
            return review(prompt) if role == "评审" else answer("已核对")
        self.call.side_effect = client
        result = self.start(str(task["id"]), *self.edit)
        self.assertEqual((result["level"], result["state"]), (3,"accept"))
        self.assertIn("规划", self.info()["route_reason"])

    def test_resume_preserves_nondefault_call_cap(self):
        self.call.side_effect = [answer("分析")] + [answer("无效复核") for _ in range(8)]
        for i in range(8):
            with self.assertRaisesRegex(ValueError, "JSON"):
                self.start(*(("1", "--resume") if i else ("--level", "2", "--max-calls", "10")))
        self.call.side_effect = lambda agent, path, prompt, *a, **kw: review(prompt)
        self.assertEqual(self.start("1", "--resume")["calls"], 10)

    def test_parallel_then_dependent_then_independent(self):
        barrier = threading.Barrier(2, timeout=5)
        def worker(agent, path, prompt, timeout, **flags):
            if "只读规划" in prompt:
                return plan(step("查一"), step("查二"), step("修改", ["sample"], [1, 2]))
            if "独立只读复核" in prompt:
                self.assertEqual(agent, "dsh")
                self.assertFalse(flags["write"])
                self.assertNotIn("作者意见", prompt)
                self.assertEqual((path / "sample").read_text(), "fixed")
                return dict(review(prompt), agent="DSH", tokens=None)
            if not flags["write"]:
                barrier.wait()
                return done("证据 A" if "查一" in prompt else "证据 B")
            self.assertIn("证据 A", prompt)
            self.assertIn("证据 B", prompt)
            (path / "sample").write_text("fixed")
            return answer("作者意见")
        self.call.side_effect = worker
        r = self.start(*self.edit, "--reviewer", "dsh", "--auto-finish")
        self.assertEqual((r["calls"], r["state"], r["unknown_calls"]), (5, "done", 1))
        self.assertIsNone(r["tokens"])
        self.assertEqual("sha256:"+hashlib.sha256(Path(r["path"]).read_bytes()).hexdigest(), r["artifact"])
        self.git("apply", "--check", r["path"])
        events = self.info()["events"]
        steps = {int(e["note"][3]): e for e in events if e.get("contributor")}
        self.assertEqual(steps[3]["sources"], [steps[1]["seq"], steps[2]["seq"]])
        self.assertEqual(events[-1]["delivery"], r["delivery"])
        self.assertEqual(events[-2]["agent"], "DSH")
        self.assertEqual(len({str(c.args[1]) for c in self.call.call_args_list}), 5)

    def test_dependent_can_start_before_unrelated_writer_finishes(self):
        started, downstream = threading.Event(), threading.Event()

        def worker(agent, path, prompt, timeout, **flags):
            if "只读规划" in prompt:
                return plan(step("慢任务", ["other"]), step("前置修改", ["sample"]),
                            step("后续修改", ["extra"], [2]))
            if "独立只读复核" in prompt:
                self.assertEqual((path / "other").read_text(), "slow")
                self.assertEqual((path / "extra").read_text(), "fast")
                return review(prompt)
            if "慢任务" in prompt:
                started.set()
                self.assertTrue(downstream.wait(5), "无关任务阻挡了已就绪的会话")
                self.assertEqual((path / "sample").read_text(), "old")
                (path / "other").write_text("slow")
            elif "前置修改" in prompt:
                self.assertTrue(started.wait(5))
                (path / "sample").write_text("fixed")
                return done("前置证据")
            else:
                self.assertIn("前置证据", prompt)
                self.assertEqual((path / "sample").read_text(), "fixed")
                (path / "extra").write_text("fast")
                downstream.set()
            return answer("完成")

        self.call.side_effect = worker
        result = self.start(*self.edit, "--max-calls", "5")
        self.assertEqual((result["calls"], result["state"]), (5, "accept"))
        self.git("apply", "--check", result["path"])

    def test_retry_and_reject(self):
        attempts = []
        def worker(agent, path, prompt, timeout, **flags):
            if "只读规划" in prompt:
                return plan(dict(step("修改", ["sample"]), module="视图"))
            if "独立只读复核" in prompt:
                return review(prompt, "reject" if len(attempts) == 2 else "pass")
            attempts.append(prompt)
            (path / "sample").write_text("failure" if len(attempts) == 1 else "fixed")
            return answer("首次" if len(attempts) < 3 else "已修正")
        self.call.side_effect = worker
        with self.assertRaisesRegex(ValueError, "没有进展|重复交付"):
            self.start(*self.edit, "--retries", "2")
        self.assertIn("验证失败", attempts[1])
        self.assertIn("独立复验记录", attempts[2])
        with closing(sqlite3.connect(self.board.path)) as db:
            sessions = [json.loads(row[0]) for row in db.execute("SELECT data FROM role_sessions WHERE task=1")]
        self.assertEqual([c.get("module") for c in sessions if c["role"] == "开发"], ["视图"] * 3)
        work = [c.kwargs["inference"] for c in self.call.call_args_list if c.kwargs["write"]]
        self.assertEqual([x["effort"] for x in work],["high","xhigh","max"])
        self.assertEqual(self.info()["state"], "ready")

    def test_corrected_delivery(self):
        def worker(agent, path, prompt, timeout, **flags):
            if "只读规划" in prompt:
                return plan(step("修改", ["sample", "extra"]))
            if "独立只读复核" in prompt:
                return review(prompt, "pass" if (path / "extra").exists() else "reject")
            if "独立复核的反例" in prompt:
                (path / "extra").write_text("added")
            (path / "sample").write_text("fixed")
            return answer("处理完成")
        self.call.side_effect = worker
        result = self.start(*self.edit)
        self.assertEqual((result["state"], result["returns"]), ("accept", 1))
        self.assertIn("extra", Path(result["path"]).read_text())
        self.board.invoke("agent_ensemble_step", dict(id=1, rev=result["rev"], action="finish",
                          agent="Local", ref="local", note="复验通过", artifact=result["artifact"], delivery=result["delivery"]))
        sample = compare(self.board, 1)["groups"][0]["recent"]
        self.assertEqual((sample["first_pass"], sample["tokens_per_task"]), (0, result["tokens"]))

    def test_review_cannot_substitute_a_different_version(self):
        self.call.side_effect = [answer("分析"), answer('{"decision":"pass","artifact":"旧版","evidence":"已验证"}')]
        with self.assertRaisesRegex(ValueError, "产物不匹配"):
            self.start("--level", "2", "--auto-finish")
        self.assertEqual(self.info()["state"], "review")

    def test_pause(self):
        self.call.return_value = plan(high=True)
        with self.assertRaisesRegex(ValueError, "监督"):
            self.start(*self.edit)
        self.assertEqual(self.info()["state"], "hold")
        self.assertEqual(self.call.call_count, 1)

    def test_supervision_cancels_live_review(self):
        def worker(agent, path, prompt, timeout, **flags):
            if "独立只读复核" not in prompt:
                return answer("已分析")
            self.board.invoke("agent_ensemble_step", dict(id=1, rev=self.info()["rev"], action="flag",
                              agent="Local", ref="observer", note="暂停复核，核对风险"))
            self.assertTrue(flags["cancel"].wait(2.5), "复核失效后仍在等待客户端")
            raise ValueError("复核已取消")
        self.call.side_effect = worker
        with self.assertRaisesRegex(ValueError, "取消|停止"):
            self.start("--level", "2", "--auto-finish")
        self.assertEqual(self.call.call_count, 2)
        self.assertEqual(self.info()["state"], "hold")
        self.assertEqual(self.info()["events"][-1]["action"], "flag")

    def test_budgets(self):
        self.call.side_effect = [answer("a", 21), answer("b", None), answer("c", 20)]
        for i in [1, 2, 3]:
            with self.assertRaisesRegex(ValueError, "阈值|用量"):
                self.start("--level", "2", "--max-tokens", "20")
            self.assertIn(self.info(i)["state"], ("ready", "review"))
        self.assertEqual(self.call.call_count, 3)

    def test_existing_and_conflict(self):
        task = self.board.invoke("agent_ensemble_create", dict(title="分析", agent="Local", ref="lead",
                                                              level=0, check="核对版本"))
        def flag(*a, **kw):
            self.board.invoke("agent_ensemble_step", dict(id=task["id"], action="flag", agent="Local",
                              ref="observer", rev=self.info()["rev"], note="暂停"))
            return answer("过期结果")
        self.call.side_effect = flag
        with self.assertRaisesRegex(ValueError, "已停止|更改任务"):
            self.start(str(task["id"]))
        self.assertEqual(self.info()["state"], "hold")
        self.assertIsNone(self.info()["owner"])

    def test_no_self_review(self):
        ref = str(uuid.uuid4())
        self.call.side_effect = [answer("分析", ref=ref), answer("批准", ref=ref)]
        with self.assertRaisesRegex(ValueError, "重复使用"):
            self.start("--level", "2")
        self.assertEqual(self.info()["state"], "review")

    def test_many_steps_respect_budget_and_fan_in(self):
        steps = [step("独立调查"+str(i)) for i in range(5)] + [step("汇总", after=[1,2,3,4,5])]
        def work(agent, path, prompt, timeout, **kw):
            if "只读规划" in prompt:
                return plan(*steps)
            if "独立只读复核" in prompt:
                return review(prompt)
            if "上游证据：" in prompt:
                self.assertIn("1,2,3,4,5", prompt)
                return answer("完成整体验证")
            return done("已核实例证")
        self.call.side_effect = work
        result = self.start("--level", "3", "--max-calls", "8")
        self.assertEqual((result["calls"], result["state"]), (8,"accept"))
        records = self.info()["events"]
        self.assertTrue(any(len(e.get("sources", [])) == 5 for e in records))
        with self.assertRaisesRegex(ValueError, "调用上限"):
            self.start("--level", "3", "--max-calls", "7")
        self.assertEqual(self.call.call_count, 9)
        with self.assertRaises(ValueError):
            runner.plan(dict(level=3, high=False, steps=[step("目标")]*13), False)

    def test_blocked_branch_preserves_siblings_and_resumes(self):
        seen = []
        blocked = True
        def work(agent, path, prompt, timeout, **kw):
            if "只读规划" in prompt:
                return plan(step("契约"), step("适配", after=[1]), step("独立分支"))
            if "独立只读复核" in prompt:
                return review(prompt)
            key = prompt.split("只负责本步：")[1].splitlines()[0]
            seen.append(key)
            if key == "契约":
                return answer("受阻：未取得接口定义") if blocked else done("接口有两个字段")
            return answer(key+"已查证")
        self.call.side_effect = work
        with self.assertRaisesRegex(ValueError, "受阻"):
            self.start("--level", "3", "--jobs", "1")
        self.assertEqual(seen, ["契约", "独立分支"])
        blocked = False
        self.assertEqual(self.start("1", "--resume")["state"], "accept")
        self.assertEqual(seen, ["契约", "独立分支", "契约", "适配"])
        for message in ('{"status":"blocked","result":"缺失"}', '完成', '{"status":"done","result":"受阻：缺证"}'):
            with self.assertRaises(ValueError):
                runner.step_result(message, True)

        for raw in ('{"status":"done","result":"**受阻**：接口未定"}',
                    '{"status":"done","result":"OK","blocked":true}',
                    '```json\n{"status":"blocked","result":"未取得定义"}\n```'):
            with self.assertRaises(ValueError):
                runner.step_result(raw, False)

    def test_rate_limit_saves_progress_and_resumes_at_unfinished_step_or_review(self):
        from conversations import client_error
        self.call.side_effect = [plan(step("先完成"), step("受限"), step("稍后处理")),
                                 answer("保留最早结果"), client_error({"error":{"status":429}})]
        with self.assertRaisesRegex(ValueError, "速率限制"):
            self.start("--level", "3", "--jobs", "1", "--max-calls", "7")
        self.assertEqual(self.call.call_count, 3)
        self.assertEqual(self.info()["calls_needed"], 3)
        self.call.side_effect = [answer("恢复后完成"), answer("末步完成"),
                                 client_error({"error":{"code":"rate_limit_exceeded"}})]
        with self.assertRaisesRegex(ValueError, "速率限制"):
            self.start("1", "--resume", "--jobs", "1")
        before = self.info()
        self.assertEqual((before["state"],before["calls_used"],before["calls_needed"]), ("review",6,1))
        self.call.side_effect = lambda a,p,prompt,*args,**kw: review(prompt)
        final = self.start("1", "--resume")
        self.assertEqual((final["state"],final["calls"],final["delivery"]), ("accept",7,before["delivery"]))
        self.assertIn("保留最早结果", Path(final["path"]).read_text())

    def test_transport_error_keeps_independent_results(self):
        self.call.side_effect=[plan(step("失败"), step("等待", after=[1]), step("独立")),
                               ValueError("离线"),answer("旁支成果")]
        with self.assertRaisesRegex(ValueError, "离线"):
            self.start("--level", "3", "--jobs", "1", "--retries", "0")
        self.assertIn("独立",self.call.call_args.args[2])
        self.assertEqual(self.call.call_count, 3)
        task = self.info()
        with self.assertRaisesRegex(ValueError, "--resume.*原任务用量保留"):
            self.start("1")
        self.assertEqual(self.call.call_count, 3)
        self.assertEqual(self.info()["rev"], task["rev"])
        def resume(agent, path, prompt, timeout, **options):
            if "独立只读复核" in prompt:
                return review(prompt)
            self.assertNotIn("只负责本步：独立", prompt)
            return done("取得前置结果")
        self.call.side_effect=resume
        result=self.start("1", "--resume")
        self.assertIn("旁支成果", Path(result["path"]).read_text())
        self.assertEqual((result["state"], result["calls"]), ("accept", 6))

    def test_old_checkpoint_cannot_release_dependency(self):
        save = runner.Progress.save
        def legacy(obj, rev, mode, phase, state, payload, meter):
            state.pop("receipts", None)
            return save(obj, rev, mode, phase, state, payload, meter)
        self.call.side_effect = [plan(step("上游"), step("合并", after=[1])), done("旧记录"), ValueError("中断")]
        with patch.object(runner.Progress, "save", legacy), self.assertRaisesRegex(ValueError, "中断"):
            self.start("--level","3","--retries","0")
        with self.assertRaisesRegex(ValueError, "旧断点"):
            self.start("1","--resume")
        self.assertEqual(self.call.call_count, 3)

    def test_manual_retry_only_reworks_the_failed_patch_step(self):
        log = []
        def work(agent, path, prompt, timeout, role, **kwargs):
            if role == "规划":
                return plan(step("修改", ["sample"]), step("旁支", ["other"]))
            if role == "评审":
                self.assertEqual((path/"other").read_text(), "保留")
                return review(prompt)
            if "只负责本步：旁支" in prompt:
                log.append("旁支")
                (path/"other").write_text("保留")
            else:
                log.append("修改")
                (path/"sample").write_text("fixed" if "验证失败" in prompt else "bad")
            return answer("已修改")
        self.call.side_effect = work
        def verify(argv, path, *args):
            return (0 if (path/"sample").read_text() == "fixed" else 1), "sample"
        with patch("runner.verify", side_effect=verify):
            with self.assertRaisesRegex(ValueError, "验证失败"):
                self.start(*self.edit, "--retries", "0", "--max-calls", "5", "--jobs", "1")
            task = self.info()
            self.assertEqual((task["calls_used"], task["calls_needed"]), (3, 2))
            # 同号任务漏写 --resume 不可重置预算，显式续作仍须核对写入授权与原验证命令。
            with self.assertRaisesRegex(ValueError, "--resume.*原任务用量保留"):
                self.start("1", *self.edit, "--max-calls", "32", "--jobs", "1")
            with self.assertRaisesRegex(ValueError, "运行方式"):
                self.start("1", "--resume")
            with self.assertRaisesRegex(ValueError, "原验证命令"):
                self.start("1", "--resume", "--write", "--verify", "true")
            self.assertEqual(self.info()["rev"], task["rev"])
            self.assertEqual(self.call.call_count, 3)
            result = self.start("1", "--resume", *self.edit)
        self.assertEqual((result["state"], result["calls"]), ("accept", 5))
        self.assertEqual(log, ["修改", "旁支", "修改"])
        self.git("apply", "--check", result["path"])

    def test_manual_retry_on_rejection_keeps_budget_and_review_requirements(self):
        from service import _snapshot, _run_options
        def work(agent, path, prompt, timeout, role, **kwargs):
            if role == "验收设计":
                return answer('{"cases":[{"id":1,"method":"核对 sample","expected":"fixed"}]}')
            return answer("报告") if role == "分析" else review(prompt, "reject")
        self.call.side_effect = work
        for ident, extra, limit, used in ((1, [], 2, 2), (2, ["--rigorous"], 4, 3)):
            with self.subTest(ident=ident):
                with self.assertRaisesRegex(ValueError, "退回"):
                    self.start("--level", "2", "--max-calls", str(limit), "--retries", "0", *extra)
                task = _snapshot(self.board, ident)
                self.assertEqual((task["state"], task["returns"], task["owner"]), ("ready", 1, None))
                self.assertEqual((task["calls_used"], task["calls_needed"], task["calls_limit"]), (used, used, limit))
                self.assertTrue(task["budget_blocked"])
                with self.assertRaisesRegex(ValueError, "已调用"):
                    _run_options(task, 32)
        self.assertEqual(self.call.call_count, 5)

    def test_manual_repair_after_rejection_reuses_failure_evidence(self):
        def work(agent, path, prompt, timeout, role, **kwargs):
            if role == "评审":
                return review(prompt, "pass" if "修订报告" in prompt else "reject")
            return answer("修订报告" if "独立复验记录" in prompt else "原报告")
        self.call.side_effect = work
        with self.assertRaisesRegex(ValueError, "退回"):
            self.start("--level", "2", "--max-calls", "4", "--retries", "0")
        result = self.start("1", "--resume")
        self.assertEqual((result["state"], result["calls"]), ("accept", 4))
        self.assertEqual(Path(result["path"]).read_text().strip(), "修订报告")

    def test_scoped_repair_preserves_unrelated_work(self):
        for failure in ("verify", "review", "long", "middle"):
            log = []
            def work(agent, path, prompt, timeout, **kw):
                if "只读规划" in prompt:
                    return plan(step("旁支", ["other"]), step("核心", ["sample"]),
                                step("下游", ["derived"] if failure=="middle" else [], after=[2]))
                if "独立只读复核" in prompt:
                    if failure!="verify" and log.count("核心")==1:
                        result = review(prompt, "reject")
                        reason = dict(failed_steps=[2]) if failure=="review" else dict(evidence="复现输入 " + "对照"*300 + " sample 末行有误")
                        if failure=="middle":
                            reason = dict(evidence="复现输入 sample 的内容\n" + "例"*320 + "\nsample:13 空值应返回 0\n" + "附录"*150)
                        result["text"] = json.dumps(dict(json.loads(result["text"]), **reason))
                        return result
                    self.assertEqual((path/"other").read_text(), "stable")
                    return review(prompt)
                key = prompt.split("只负责本步：")[1].splitlines()[0]
                log.append(key)
                if failure=="middle" and log.count(key)==2:
                    self.assertIn("sample:13 空值应返回 0", prompt)
                    self.assertIn("复现输入", prompt)
                    self.assertIn("附录", prompt)
                if key=="旁支":
                    (path/"other").write_text("stable")
                elif key=="核心":
                    if failure=="long" and log.count(key)==2:
                        self.assertIn("复现输入", prompt)
                        self.assertIn("sample 末行有误", prompt)
                    self.assertIn('仅修改下列文件，不要提交：["sample"]', prompt)
                    bad = "wrong" if failure=="verify" else "fixed but incompatible"
                    (path/"sample").write_text(bad if log.count(key)==1 else "fixed")
                    return done("核心证据")
                return answer("本步已核对")
            self.call.side_effect=work
            result = self.start("--write", "--verify", """python3 -c "assert open('sample').read().startswith('fixed'), 'sample'" """,
                                "--jobs", "1")
            self.assertEqual(log, ["旁支","核心","下游","核心","下游"])
            self.assertEqual(result["state"], "accept")
            self.git("apply","--check",result["path"])
            events = self.info(result["id"])["events"]
            self.assertTrue(any(e["role"]=="合川 · 集成" and result["artifact"] in e["note"] for e in events))

    def test_unattributed_failure_no_union(self):
        def work(agent, path, prompt, timeout, **kw):
            if "只读规划" in prompt:
                return plan(step("第一",["sample"]),step("第二",["other"]))
            (path/("sample" if "第一" in prompt else "other")).write_text("fixed")
            return answer("已核实")
        self.call.side_effect=work
        with self.assertRaisesRegex(ValueError, "定位"):
            self.start("--write","--verify","false")
        self.assertIn("返工", self.info()["run_blocked"])
        with self.assertRaisesRegex(ValueError, "返工"):
            self.start("1","--resume","--write","--verify","false")
        self.assertEqual(self.call.call_count, 3)

    def test_unattributed_rejection_does_not_reset_budget(self):
        from service import _run_options
        def work(agent, path, prompt, timeout, role, **kwargs):
            if role == "规划":
                return plan(step("核心"), step("边界"))
            if role == "验收设计":
                return answer('{"cases":[{"id":1,"method":"核对 sample","expected":"fixed"}]}')
            if role == "分析":
                return answer("已分析")
            return review(prompt, "reject")

        self.call.side_effect = work
        for ident, flags, calls in ((1, [], 4), (2, ["--rigorous"], 5)):
            earlier = self.call.call_count
            with self.assertRaisesRegex(ValueError, "定位"):
                self.start("--level","3","--max-calls","6","--retries","0", *flags)
            task = self.info(ident)
            self.assertEqual((task["state"], task["returns"]), ("ready", 1))
            self.assertEqual((task.get("calls_used"), task.get("calls_limit")), (calls,6))
            self.assertEqual(task["resume_issue"],"repair")
            self.assertIn("返工", task["run_blocked"])
            with self.assertRaisesRegex(ValueError, "返工"):
                _run_options(task,32)
            for opts in ((), ("--resume",)):
                with self.assertRaisesRegex(ValueError, "返工"):
                    self.start(str(ident), "--max-calls","32", *opts)
            self.assertEqual(self.info(ident)["rev"],task["rev"])
            self.assertEqual(self.call.call_count, earlier+calls)

    def test_stop_between_automatic_rejection_and_reclaim_preserves_usage(self):
        original = runner.Run.step
        def stop_after_reject(engine, action, *args, **kwargs):
            rev = original(engine, action, *args, **kwargs)
            if action == "reject":
                engine.stop.set()
            return rev
        def client(agent, path, prompt, timeout, role, **kwargs):
            if role == "评审":
                return review(prompt,"pass" if "修订报告" in prompt else "reject")
            return answer("修订报告" if "独立复验记录" in prompt else "报告")
        self.call.side_effect = client
        with patch.object(runner.Run, "step",stop_after_reject), self.assertRaisesRegex(ValueError,"停止|退回"):
            self.start("--level","2","--max-calls","4")
        task = self.info()
        self.assertEqual((task.get("calls_used"), task.get("calls_limit")), (2,4))
        result = self.start("1","--resume")
        self.assertEqual((result["state"],result["calls"],self.call.call_count), ("accept",4,4))

    def test_run_child_only_after_accepted_version(self):
        def act(name, **data):
            return self.board.invoke("agent_ensemble_"+name, dict(agent="Local", ref="lead", **data))
        parent = act("create",title="项目",level=3,check="联调")["id"]
        act("step",id=parent,rev=1,action="claim",scope="overall",note="协调")
        api = act("create",parent=parent,title="接口",level=0,check="字段")["id"]
        ui = act("create",parent=parent,title="前端",level=0,check="兼容",depends_on=[api])["id"]
        with self.assertRaisesRegex(ValueError, "前置|依赖"):
            self.start(str(ui))
        self.call.assert_not_called()
        self.call.side_effect=[answer("接口返回字段 userId\n"+"测试说明"*110+"\n禁止覆盖")]
        result = self.start(str(api))
        self.assertEqual(result["state"],"accept")
        with self.assertRaisesRegex(ValueError, "前置|依赖"):
            self.start(str(ui))
        act("step",id=api,rev=result["rev"],action="finish",note="已核对",delivery=result["delivery"],
            artifact=result["artifact"])
        self.call.side_effect=[ValueError("离线")]
        with self.assertRaisesRegex(ValueError,"离线"):
            self.start(str(ui),"--retries","0")
        self.assertTrue(self.info(ui)["resumable"])
        self.call.side_effect=[answer("兼容")]
        self.assertEqual(self.start(str(ui),"--resume")["state"],"accept")
        self.assertIn(result["artifact"], self.call.call_args.args[2])
        self.assertIn("userId", self.call.call_args.args[2])
        self.assertIn("中间已省略", self.call.call_args.args[2])
        self.assertIn("禁止覆盖", self.call.call_args.args[2])
        self.assertNotIn(str(self.project.parent), self.call.call_args.args[2])
        self.assertEqual(self.info(parent)["state"], "active")

    def test_long_project_path_does_not_crowd_out_submission(self):
        target = self.project.parent.joinpath(*("x"*60+str(i) for i in range(7)))
        target.parent.mkdir(parents=True)
        self.project.rename(target)
        self.project = target
        self.board = Board(runner.database_path(self.project))
        self.call.return_value = answer("接口说明" + "📌"*120 + "保留原值")
        result = self.start("--level", "0")
        note = next(e["note"] for e in self.info()["events"] if e["action"] == "submit")
        self.assertTrue(note.endswith("保留原值"))
        self.assertLessEqual(len(note.encode("utf-16-le")), 1400)
        self.assertIn("查看结果", note.splitlines()[1])
        self.assertTrue(Path(result["path"]).is_file())

    def test_invalid_plans(self):
        for steps in [[step("a", after=[1])], [step("a", ["../x"])], [step("a", ["x"]), step("b", ["X"])]]:
            with self.assertRaises(ValueError):
                runner.plan(dict(level=3, steps=steps, high=False), True)

    def test_modified_verification_input(self):
        def change(agent, path, prompt, timeout, **kw):
            if not kw["write"]:
                return plan(step("修改", ["sample"]))
            (path / "sample").write_text("bad")
            return answer("声称通过")
        self.call.side_effect = change
        with self.assertRaisesRegex(ValueError, "允许范围"):
            self.start("--write", "--verify", """python3 -c "open('sample','w').write('fixed')" """)
        self.assertEqual(self.info()["state"], "ready")
        self.assertNotIn("artifact", self.info())

    def test_structured_response(self):
        for payload in ('{"decision":"reject","decision":"pass"}', '{"high":true,"high":false}',
                        r'{"evidence":"\u0000"}', r'{"goal":"\ud800"}'):
            with self.assertRaises(ValueError):
                runner.parse(payload)

    def test_replacement_and_calls(self):
        self.call.side_effect = [ValueError("超时"), answer("复查完成")]
        result = self.start("--level", "0")
        self.assertEqual(result["calls"], 2)
        self.assertIn("previous",self.call.call_args.kwargs["inference"])
        self.assertNotEqual(self.call.call_args_list[0].args[1], self.call.call_args_list[1].args[1])
        with self.assertRaisesRegex(ValueError, "调用上限"):
            self.start("--level", "2", "--max-calls", "1")
        self.assertEqual(self.call.call_count, 2)
        self.assertEqual(self.info(2)["state"], "ready")

    def test_strict_cross_repair_rechecks_only_affected_and_rebinds(self):
        roles, digests = [], []

        def client(agent, path, prompt, timeout, role, **kw):
            roles.append(role)
            if role == "规划":
                return plan(step("修正字段", ["sample"]), step("审查说明"), step("消费字段", after=[1]))
            if role == "验收设计":
                self.assertNotIn("修正字段", prompt)
                self.assertEqual((path / "sample").read_text(), "old")
                return answer('{"cases":[{"id":1,"method":"读取 sample 的内容","expected":"fixed"}]}')
            if role == "开发":
                (path / "sample").write_text("fixed")
                (path / "sample").chmod(0o755 if roles.count(role) == 1 else 0o644)
                return done("已修正")
            if role == "分析":
                return answer("独立说明" if "审查说明" in prompt else "消费通过")
            self.assertFalse(kw["write"])
            self.assertEqual((path / "sample").read_text(), "fixed")
            value = json.loads(review(prompt)["text"])
            digests.append(value["artifact"])
            if role == "互测":
                if roles.count(role) == 1:
                    value.update(decision="reject", evidence="sample 不应可执行", failed_steps=[1])
                else:
                    value.update(covered=[3, 1, 2])
                    value["checks"][0]["method"] = "核对调用方读取及权限"
            return answer(json.dumps(value))

        self.call.side_effect = client
        result = self.start(*self.edit, "--rigorous", "--max-calls", "12", "--jobs", "1", "--auto-finish")
        self.assertEqual(roles, ["规划", "验收设计", "开发", "分析", "分析", "互测", "开发", "分析", "互测", "评审"])
        self.assertNotEqual(digests[0], digests[1])
        self.assertEqual(digests[1:], [result["artifact"]]*2)
        self.assertEqual(result["state"], "done")

    def test_cross_rejected_artifact_cannot_be_reused_or_bypassed(self):
        def client(agent, path, prompt, timeout, role, **kw):
            if role == "验收设计":
                return answer('{"cases":[{"id":1,"method":"检查 sample 的值","expected":"fixed"}]}')
            if role == "分析":
                return answer("同一结果")
            return review(prompt, "reject")
        self.call.side_effect = client
        with self.assertRaisesRegex(ValueError, "没有进展"):
            self.start("--level", "2", "--rigorous", "--max-calls", "6", "--auto-finish")
        self.assertEqual(self.call.call_count, 4)
        task = self.info()
        self.assertEqual(task["returns"], 1)
        self.assertEqual(task["calls_needed"], 3)
        self.assertTrue(task["budget_blocked"])
        actor = dict(agent="Local", ref="manual", id=1, note="重试")
        self.board.invoke("agent_ensemble_step", dict(actor, action="claim", rev=task["rev"], scope="manual"))
        with self.assertRaisesRegex(ValueError, "没有进展"):
            self.board.invoke("agent_ensemble_step", dict(actor, action="submit", rev=task["rev"]+1,
                              artifact=task["rejected_artifacts"][0]))

    def test_cross_failure_never_spends_final_review_slot(self):
        self.call.side_effect = [answer('{"cases":[{"id":1,"method":"检查 sample 的值","expected":"fixed"}]}'),
                                 answer("报告"), ValueError("连接失效")]
        with self.assertRaisesRegex(ValueError, "调用上限"):
            self.start("--level", "2", "--rigorous", "--max-calls", "4", "--retries", "1")
        self.assertEqual(self.call.call_count, 3)
        self.assertEqual(self.info()["state"], "ready")
        with self.assertRaisesRegex(ValueError, "矛盾"):
            runner.validate_cases({"cases": [{"id": 1, "method": "暂未执行检查", "expected": "fixed"}]}, ["结果"])

    def test_strict_invalid_design_or_cross_never_publishes(self):
        issues = dict(design="事前验收", expected="预期", missing="覆盖", duplicate="覆盖", bool="覆盖", session="重复使用")
        for i, issue in enumerate(issues, 1):
            pre = str(uuid.uuid4())
            def client(agent, path, prompt, timeout, role, **kw):
                if role == "验收设计":
                    return answer('{"cases":[]}' if issue == "design" else
                                  '{"cases":[{"id":1,"method":"读取 sample 内容","expected":"fixed"}]}', ref=pre)
                if role == "分析":
                    return answer("结果", ref=pre if issue == "session" else None)
                data = json.loads(review(prompt)["text"])
                if issue == "expected":
                    data["checks"][0].update(expected="changed", observed="changed")
                data.update(covered={"missing": [], "duplicate": [1,1], "bool": [True]}.get(issue, [1]))
                return answer(json.dumps(data))

            self.call.side_effect = client
            with self.subTest(issue=issue), self.assertRaisesRegex(ValueError, issues[issue]):
                self.start("--level", "1", "--rigorous")
            self.assertEqual(self.info(i)["state"], "ready")
            self.assertFalse(list(self.board.path.with_suffix(".runs").glob(f"{i}/*.md")))

    def test_rigorous_resume_never_skips_or_repeats_checks(self):
        roles = []
        def client(agent, path, prompt, timeout, role, **kw):
            roles.append(role)
            if role == "验收设计":
                return answer('{"cases":[{"id":1,"method":"读取 sample 内容","expected":"fixed"}]}')
            if role == "分析":
                return answer("报告")
            data = json.loads(review(prompt)["text"])
            if role == "互测":
                data["covered"] = [1]
            elif roles.count(role) == 2:
                data["checks"][0]["method"] = "独立重跑反例测试"
            else:
                data["checks"][0]["method"] = "独立核对  SAMPLE 文件和差异。"
            return answer(json.dumps(data))

        self.call.side_effect = client
        with self.assertRaisesRegex(ValueError, "不同于互测"):
            self.start("--level", "1", "--rigorous", "--max-tokens", "60", "--reserve-tokens", "10")
        info = self.info()
        self.assertEqual((info["state"], info["resume_rigorous"], info["resume_reserve"]), ("review", True, 10))
        result = self.start("1", "--resume")
        self.assertEqual(roles, ["验收设计", "分析", "互测", "评审", "评审"])
        self.assertEqual((result["state"], result["rigorous"], result["tokens"]), ("accept", True, 50))

    def test_parallel_reservations_and_one_active_lead_per_module(self):
        rendezvous = threading.Barrier(2, timeout=6)
        calls = []
        def client(agent, path, prompt, timeout, role, **kw):
            if role == "规划":
                return plan(dict(step("第一"), module="数据"), dict(step("第二"), module="数据"),
                            dict(step("第三"), module="界面"))
            if role == "评审":
                return review(prompt)
            active = self.info()["team"]
            self.assertEqual(len({m["module"] for m in active}), len(active))
            calls.append(next(name for name in ("第一", "第二", "第三") if name in prompt))
            if calls[-1] != "第二":
                rendezvous.wait()
            return answer("核实")

        self.call.side_effect = client
        result = self.start("--level", "3", "--jobs", "3", "--max-tokens", "50", "--reserve-tokens", "10")
        self.assertEqual(calls[-1], "第二")
        self.assertEqual((result["peak_calls"], result["tokens"]), (2, 50))
        self.assertNotIn("team", self.info())
        self.assertIn([], [e.get("team") for e in self.info()["events"]])

    def test_inflight_cost_is_unknown_only_in_checkpoint(self):
        def client(agent, path, prompt, timeout, role, **kw):
            with closing(sqlite3.connect(self.board.path)) as db:
                state = json.loads(db.execute("SELECT meter FROM run_progress").fetchone()[0])
            self.assertIsNone(state["stats"][role]["tokens"])
            if role == "评审":
                self.assertEqual(state["stats"]["分析"]["tokens"], 10)
                return review(prompt)
            return answer("证据")
        self.call.side_effect = client
        self.assertEqual(self.start("--level", "2")["tokens"], 20)

    def test_reservations_and_cross_calls_fail_closed(self):
        for invalid in [("--reserve-tokens","5"), ("--max-tokens","10","--reserve-tokens","0"),
                        ("--max-tokens","10","--reserve-tokens","11"), ("--rigorous","--max-calls","3")]:
            with self.assertRaises(ValueError):
                self.start("--level", "1", *invalid)
        self.call.assert_not_called()
        self.call.side_effect = [plan(step("读"))]
        with self.assertRaisesRegex(ValueError, "预留"):
            self.start("--level", "3", "--max-tokens", "29", "--reserve-tokens", "10")
        self.assertLessEqual(self.call.call_count, 1)

    def test_client_block_prevents_consult_and_consult_failure_keeps_parallel_output(self):
        # 限流先到时，已在途的提问不得触发新会话。协商先失败时，另一条在途结果仍应落盘。
        for ident, failure in enumerate((None, runner.ClientBlocked("限流"), ValueError("离线")), 1):
            started, release = threading.Event(), threading.Event()
            original = runner.Run.note
            def note(engine, role, text, *args, **kw):
                seq = original(engine, role, text, *args, **kw)
                if "受阻" in text:
                    release.set()
                return seq
            def client(agent, path, prompt, timeout, role, conversation, **kw):
                if role == "规划":
                    return plan(step("接口"), step("消费", after=[1]), step("旁支", after=[1]))
                if role == "验收设计":
                    return answer('{"cases":[{"id":1,"method":"核对接口","expected":"fixed"}]}')
                if role == "协商":
                    self.assertIsNotNone(failure, "已限流，不能再执行协商")
                    release.set()
                    raise failure
                index = conversation.data["step"]
                if index == 1:
                    return done("接口说明")
                if index == 2:
                    self.assertTrue(started.wait(5))
                    if not failure:
                        raise runner.ClientBlocked("限流")
                if index == 3:
                    started.set()
                    self.assertTrue(release.wait(5))
                    if failure:
                        return answer("已验证旁支")
                return answer('{"status":"consult","peer":1,"question":"具体字段？"}')
            self.call.side_effect = client
            with patch.object(runner.Run, "note", note), self.assertRaisesRegex(ValueError, str(failure or "限流")):
                self.start("--level","3","--rigorous","--jobs","2","--max-calls","10")
            task = self.info(ident)
            self.assertEqual(task["calls_used"], 6 if failure else 5)
            self.assertEqual(task["calls_needed"], 3 if failure else 4)
            if failure:
                self.assertTrue(any("协商" in ev["note"] and str(failure) in ev["note"] for ev in task["events"]))
                self.assertTrue(any("已验证旁支" in ev["note"] for ev in task["events"]))

    def test_readonly_consultation_cannot_modify_or_release_downstream(self):
        def client(agent, path, prompt, timeout, role, **kw):
            if role == "规划":
                return plan(step("接口"), step("消费", after=[1]), step("汇总", after=[2]))
            if role == "验收设计":
                return answer('{"cases":[{"id":1,"method":"读取 sample 内容","expected":"fixed"}]}')
            if role == "协商":
                self.assertFalse(kw["write"])
                (path / "sample").write_text("illegal")
                return answer("声称已核实")
            if "只负责本步：接口" in prompt:
                return done("字段定义")
            if "只负责本步：消费" in prompt:
                return answer('{"status":"consult","peer":1,"question":"字段名是什么？"}')
            self.fail("越界后不能放行")
        self.call.side_effect = client
        with self.assertRaisesRegex(ValueError, "文件不在允许范围"):
            self.start("--level", "3", "--rigorous")
        self.assertEqual(self.call.call_count, 5)
        self.assertEqual(self.info()["state"], "ready")
        self.assertEqual((self.project / "sample").read_text(), "old")

    def test_consultation_rejects_unrelated_module_and_discards_changes(self):
        def client(agent, path, prompt, timeout, role, **kw):
            if role == "规划":
                return plan(step("接口"), step("文案"), step("消费", ["sample"], [1]))
            if role == "验收设计":
                return answer('{"cases":[{"id":1,"method":"读取 sample 内容","expected":"fixed"}]}')
            if role == "分析":
                return done("据实核验")
            if role == "开发":
                (path / "sample").write_text("unapproved")
                return answer('{"status":"consult","peer":2,"question":"字段名是什么？"}')
            self.fail("禁止非前置协商或提前复核")
        self.call.side_effect = client
        with self.assertRaisesRegex(ValueError, "直接上游"):
            self.start(*self.edit, "--rigorous")
        self.assertTrue(self.info()["resumable"])
        with closing(sqlite3.connect(self.board.path)) as db:
            self.assertEqual(db.execute("SELECT patch FROM run_progress").fetchone()[0], b"")

    def test_write_requires_planning_and_review_budget(self):
        with self.assertRaisesRegex(ValueError, "调用上限"):
            self.start(*self.edit, "--max-calls", "2")
        self.call.assert_not_called()
        self.assertEqual(self.board.invoke("agent_ensemble_list", {}), {"tasks": []})

    def test_retry_reserves_unstarted_steps_and_review(self):
        self.call.side_effect = [plan(step("前置"), step("后续", after=[1])), ValueError("超时")]
        with self.assertRaisesRegex(ValueError, "调用上限"):
            self.start("--max-calls", "4")
        self.assertEqual(self.call.call_count, 2)
        self.assertEqual(self.info()["state"], "ready")
