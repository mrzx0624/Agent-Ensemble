"""在临时 Git 项目中验收编排和补丁。永远不调用真实模型。"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import runner
from workflow import Board


def answer(text, tokens=10, ref=None):
    return dict(agent="Codex", ref=ref or str(uuid.uuid4()), text=text, tokens=tokens)


def step(goal, files=None, after=None):
    return dict(goal=goal, files=files or [], after=after or [])


def plan(*steps, high=False):
    return answer(json.dumps(dict(level=3, high=high, steps=list(steps))))


def review(prompt, verdict="pass"):
    artifact = re.search(r"sha256:[0-9a-f]{64}", prompt)[0]
    return answer(json.dumps(dict(decision=verdict, artifact=artifact, evidence="独立复验记录")))


@unittest.skipUnless(os.name == "posix", "自动运行需要 POSIX")
class RunTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.project = root / "演示"
        self.project.mkdir()
        self.board = Board(root / "state/tasks.sqlite3")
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

    def start(self, *args):
        if not args or not args[0].isdigit():
            args = ("--goal", "修复示例", *args)
        result = runner.run(self.parser.parse_args(["--agent", "codex", *args]), self.project, self.board)
        self.assertEqual(self.git("status", "--porcelain"), b"")
        self.assertEqual((self.project / "sample").read_text(), "old")
        return result

    def info(self, task=1):
        return self.board.invoke("agent_ensemble_list", dict(id=task))

    def test_single(self):
        self.call.return_value = answer("报告")
        result = self.start("--level", "0")
        self.assertEqual(result["state"], "accept")
        self.assertEqual(Path(result["path"]).read_text(), "报告\n")
        self.assertEqual((result["calls"], result["tokens"]), (1, 10))
        self.assertFalse(self.call.call_args.kwargs["write"])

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
                return answer("证据 A" if "查一" in prompt else "证据 B")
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
                return answer("前置证据")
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
                return plan(step("修改", ["sample"]))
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
        self.assertNotEqual(self.call.call_args_list[0].args[1], self.call.call_args_list[1].args[1])
        with self.assertRaisesRegex(ValueError, "调用上限"):
            self.start("--level", "2", "--max-calls", "1")
        self.assertEqual(self.call.call_count, 2)
        self.assertEqual(self.info(2)["state"], "ready")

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
