"""本机离线检验。每一项质量反馈只来自一个任务的独立结论。"""
import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

from practice import Practice


class PracticeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "本机 #1.db"
        self.log = Practice(self.path)
        self.kind, self.role = "write-3", "开发"

    def record(self, task, method="原例", outcome="pass", agent="codex", tokens=20, seconds=2, role=None):
        self.log.store(task, self.kind, role or self.role, agent, method, outcome, tokens, seconds)

    options = ("原例", "先测边界")

    def pick(self, agent="codex", options=None):
        return self.log.method(self.kind, self.role, self.options if options is None else options, agent=agent)

    def observe(self, task, outcome="pass", tokens=100, agent="codex", method=None, cumulative=False):
        method = self.pick(agent) if method is None else method
        self.log.store(task, self.kind, self.role, agent, method, outcome, tokens, 2,
                       cumulative=cumulative, options=self.options)
        return method

    def experiment(self):
        return Practice(self.path).summary()["experiments"][0]

    def test_experiment_prioritizes_quality_and_rolls_back_on_two_failures(self):
        self.assertEqual(self.log.summary()["experiments"], [])
        selections = [self.observe(i, "fail" if i == 3 else "pass", 200 if i % 2 == 0 else 10)
                      for i in range(1, 7)]
        self.assertEqual(selections, list(self.options)*3)
        state = self.experiment()
        self.assertEqual(state["baseline"], dict(method="原例", tasks=3, passed=2, ids=[1, 3, 5], tokens=30))
        self.assertEqual(state["candidate"], dict(method="先测边界", tasks=3, passed=3, ids=[2, 4, 6], tokens=600))
        self.assertEqual((state["status"], state["promotions"], self.pick()), ("quality", 1, "先测边界"))
        self.observe(7, "fail")
        self.observe(8, "external")
        self.assertEqual(self.observe(9, "fail"), "先测边界")
        self.observe(10, method="先测边界")  # 迟到的旧会话
        self.assertEqual(self.pick(), "原例")
        state = self.experiment()
        self.assertEqual((state["status"], state["rollbacks"], state["disabled"]), ("rollback", 1, ["先测边界"]))
        self.assertEqual(state["last_failure"]["task_id"], 9)

    def test_experiment_uses_meter_only_for_equal_quality_and_retests(self):
        for cost, bad, status in ((90, 0, "cheaper"), (91, 0, "retained"), (None, 0, "unmetered"),
                                  (1, 2, "retained"), (0, 0, "retained")):
            with self.subTest(cost=cost, bad=bad):
                self.kind = f"case-{cost}"
                for task in range(1, 7):
                    self.observe(task, "fail" if task == bad else "pass",
                                 (100 if cost != 0 else 0) if task % 2 else cost)
                trial = next(t for t in self.log.summary()["experiments"] if t["kind"] == self.kind)
                self.assertEqual(trial["status"], status)
                self.assertEqual(self.pick(), self.options[int(status == "cheaper")])
                if status == "unmetered":
                    self.assertIsNone(trial["candidate"]["tokens"])
                    self.assertEqual([self.observe(i) for i in range(7, 12)],
                                     ["原例", "原例", "原例", "原例", "先测边界"])

    def test_experiment_isolated_by_client_kind_role_and_database(self):
        self.observe(1)
        self.assertEqual(self.pick(), "先测边界")
        self.assertEqual(self.pick("dsh"), "原例")
        self.assertEqual(self.log.method("read-3", self.role, self.options, agent="codex"), "原例")
        self.assertEqual(self.log.method(self.kind, "分析", self.options, agent="codex"), "原例")
        other = Practice(self.path.with_name("other.db"))
        self.assertEqual(other.method(self.kind, self.role, self.options, agent="codex"), "原例")
        self.assertFalse(other.path.exists())
        self.observe(2, agent="mixed")
        self.observe(3, method="已移除的旧方法")
        self.observe(4, "unknown")
        self.observe(5, "external")
        self.assertEqual(self.experiment()["candidate"]["tasks"], 0)
        self.observe(6, agent="dsh")
        self.assertEqual([t["agent"] for t in self.log.summary()["experiments"]], ["codex", "dsh"])
        self.assertEqual(self.pick(options=[]), "")
        self.assertEqual(self.pick(options=["新方法"]), "新方法")

    def test_experiment_deduplicates_and_freezes_first_independent_verdict(self):
        self.observe(1, "external", tokens=20)
        self.observe(1, tokens=70, cumulative=True)
        self.observe(2, "fail", tokens=None)
        before = self.experiment()
        self.assertEqual(before["baseline"]["tokens"], 70)
        self.observe(2, tokens=90, agent="mixed", cumulative=True)
        self.assertEqual(self.experiment(), before)
        self.assertEqual(self.log.summary()["tokens"], 160)
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda _: self.observe(3, method="原例"), range(8)))
        self.assertEqual(self.experiment()["baseline"]["ids"], [1, 3])
        self.assertEqual(self.experiment()["candidate"]["passed"], 0)
        self.observe(4, "fail")
        self.assertEqual(self.experiment()["disabled"], ["先测边界"])
        self.assertEqual(self.pick(), "原例")

    def test_experiment_migrates_only_matching_legacy_history(self):
        self.record(1, method="旧方法")
        self.record(2)
        self.record(3, "先测边界", "fail")
        self.record(4, "先测边界", "fail")
        self.assertEqual(self.pick(), "原例")
        self.assertEqual(self.pick(options=["先测边界"]), "")
        self.assertEqual(self.pick("dsh", ["先测边界"]), "先测边界")
        self.observe(5)
        self.assertEqual(self.experiment()["disabled"], ["先测边界"])
        self.assertEqual(self.log.summary()["tasks"], 5)
        self.assertEqual(self.log.method(self.kind, self.role, ["先测边界"]), "")

    def test_experiment_does_not_claim_savings_for_unreconciled_restarts(self):
        self.observe(1)
        self.observe(2, "external", tokens=None)
        self.observe(2, tokens=1)
        for task in range(3, 7):
            self.observe(task, tokens=100 if task % 2 else 1)
        self.assertIsNone(self.experiment()["candidate"]["tokens"])
        self.assertEqual(self.experiment()["status"], "unmetered")
        self.assertEqual(self.pick(), "原例")

    def test_reads_never_create_files_or_change_tasks(self):
        self.assertEqual(self.log.hint(self.kind, self.role), "")
        self.assertEqual(self.log.summary()["samples"], 0)
        self.assertEqual(self.log.width(self.kind, 2), 2)
        self.assertEqual(self.log.choose(self.kind, self.role, ["dsh", "codex"]), "dsh")
        self.assertFalse(self.path.exists())
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE tasks (id INTEGER PRIMARY KEY, data TEXT)")
            db.execute("INSERT INTO tasks VALUES(1, '原记录')")
        before = self.path.read_bytes()
        self.assertEqual(self.log.summary()["methods"], [])
        self.assertEqual(self.path.read_bytes(), before)
        self.record(1)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT * FROM tasks").fetchall(), [(1, "原记录")])
        self.assertEqual(Practice(self.path).hint(self.kind, self.role), "原例")
        self.assertEqual(self.log.hint(self.kind, "评审"), "")
        self.assertEqual(self.log.hint("read-3", self.role), "")
        self.assertEqual(Practice(self.path.with_name("other.db")).hint(self.kind, self.role), "")

    def test_candidate_and_rollback(self):
        self.record(1)
        self.record(2, "先测边界")
        self.assertEqual(self.log.hint(self.kind, self.role), "先测边界")
        self.record(3, "先测边界", "unknown")
        self.record(4, "先测边界")
        self.record(4, "先测边界")
        current = self.log.summary()["methods"][0]
        self.assertEqual((current["active"], current["candidate"], current["trials"]), ("原例", "先测边界", 1))
        self.record(5, "先测边界", "fail")
        self.record(6, "先测边界")
        self.assertEqual(self.log.summary()["methods"][0]["active"], "原例")
        self.record(7, "先测边界")
        self.assertEqual(self.log.summary()["methods"][0]["active"], "先测边界")
        self.record(8, "先测边界", "fail")
        self.record(9, "先测边界", "external")
        self.assertEqual(self.log.hint(self.kind, self.role), "先测边界")
        self.record(10, "先测边界", "fail")
        self.record(11, "先测边界")  # 迟到的旧会话不能重新启用已禁用方法
        self.assertEqual(self.log.hint(self.kind, self.role), "原例")
        state = self.log.summary()["methods"][0]
        self.assertEqual(state["last_failure"]["task_id"], 10)
        self.assertEqual(state["disabled"], ["先测边界"])
        self.assertEqual(state["rollbacks"], 1)

    def test_method_only_uses_allowed_options(self):
        defaults = ["原例", "先测边界", "核查调用链"]
        def pick(options=defaults):
            return self.log.method(self.kind, self.role, options)
        self.assertEqual(pick(), "原例")
        self.assertEqual(pick([]), "")
        self.record(1)
        self.record(2, outcome="external")
        self.assertEqual(pick(), "原例")
        self.record(3, outcome="fail")
        self.assertEqual(pick(), "先测边界")
        self.record(4, "先测边界")
        self.assertEqual(pick(defaults[::-1]), "先测边界")
        self.assertEqual(pick(["核查调用链"]), "核查调用链")
        self.record(5, "先测边界")
        self.record(6, "先测边界")
        self.assertEqual(pick(), "先测边界")
        self.record(7, "先测边界", "fail")
        self.assertEqual(pick(), "核查调用链")
        self.record(8, "先测边界", "fail")
        self.assertEqual(pick(), "原例")
        self.record(9, "原例", "fail")
        self.assertEqual(pick(defaults[:2]), "")
        self.assertEqual(pick(), "核查调用链")
        self.record(10, "已移除的旧方法")
        self.assertEqual(pick(), "核查调用链")

    def test_deduplicate_concurrent_feedback_and_count_roles_once(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(self.record, [1] * 12))
        self.record(1, role="评审", tokens=None)
        self.record(2, outcome="external", tokens=None)
        self.record(3, outcome="unknown")
        report = self.log.summary()
        self.assertEqual((report["tasks"], report["samples"], report["passed"]), (3, 4, 2))
        self.assertEqual((report["external"], report["unknown"], report["failed"]), (1, 1, 0))
        self.assertIsNone(report["tokens"])
        self.assertEqual((report["known_tokens"], report["unknown_tokens"], report["seconds"]), (40, 2, 8))
        self.assertEqual(len(report["agents"]), 2)
        json.dumps(report, allow_nan=False)

    def test_adaptive_trial_keeps_one_rollback_target(self):
        options = ["原例", "先测边界"]
        def pick():
            return self.log.method(self.kind, self.role, options)
        for task, outcome in enumerate(("pass", "fail", "pass", "pass", "pass", "fail", "fail"), 1):
            self.assertEqual(pick(), options[int(task > 2)])
            self.record(task, pick(), outcome)
        self.assertEqual(pick(), "原例")
        self.assertEqual(self.log.summary()["methods"][0]["rollbacks"], 1)

    def test_resume_replaces_provisional_totals_and_quality_counts_tasks(self):
        self.record(1, outcome="external", tokens=None)
        self.assertIsNone(self.log.summary()["quality"]["first_pass_rate"])
        self.record(1, outcome="unknown", tokens=40)
        self.assertEqual(self.log.summary()["external"], 0)
        self.record(1, tokens=50)
        self.record(1, role="评审")
        self.record(2, outcome="fail")
        self.record(2, role="评审")
        self.record(3, outcome="unknown")
        result = self.log.summary()
        self.assertEqual((result["tokens"], result["samples"]), (130, 5))
        self.assertEqual(result["quality"], dict(assessed=2, first_pass=1, first_pass_rate=0.5))

    def test_resume_updates_meter_without_changing_first_grade(self):
        self.record(1)
        self.record(2, outcome="fail")
        old = self.log.summary()
        self.log.store(2, self.kind, self.role, "mixed", "其他方法", "pass", 85, 6.25, cumulative=True)
        resumed = self.log.summary()
        for key in ("methods", "tasks", "samples", "failed", "passed", "quality"):
            self.assertEqual(resumed[key], old[key])
        self.assertEqual((resumed["tokens"], resumed["seconds"]), (105, 8.25))
        self.assertEqual([(a["agent"], a["failed"]) for a in resumed["agents"]], [("codex", 0), ("mixed", 1)])
        self.log.store(2, self.kind, self.role, "mixed", "其他方法", "pass", None, 8.5, cumulative=True)
        final = self.log.summary()
        self.assertEqual((final["tokens"], final["known_tokens"], final["seconds"]), (None, 20, 10.5))
        self.assertEqual(final["methods"], old["methods"])
        self.assertEqual(final["samples"], 2)

    def test_compare_quality_before_cost_without_inventing_usage(self):
        def choose(*agents):
            return self.log.choose(self.kind, self.role, agents)
        for i in range(1, 3):
            self.record(i, tokens=100)
            self.record(10+i, agent="dsh", tokens=20)
        self.assertEqual(choose("codex", "dsh"), "dsh")
        self.assertEqual(choose("codex"), "codex")
        self.record(13, agent="dsh", tokens=None)
        self.assertEqual(choose("codex", "dsh"), "codex")
        self.assertEqual(choose("dsh", "codex"), "dsh")
        self.record(14, agent="dsh", tokens=None, outcome="external")
        self.assertEqual(choose("dsh", "codex"), "dsh")
        self.record(15, agent="dsh", tokens=None, outcome="fail")
        self.assertEqual(choose("dsh", "codex"), "codex")
        with self.assertRaises(ValueError):
            choose()

    def test_width_counts_distinct_tasks_and_recovers(self):
        self.record(1, outcome="fail")
        self.record(1, outcome="fail", role="分析")
        self.record(2, outcome="external")
        self.assertEqual(self.log.width(self.kind, 3), 2)
        self.assertEqual(self.log.width("read-3", 3), 3)
        self.record(3, outcome="fail")
        self.assertEqual(self.log.width(self.kind, 3), 1)
        self.assertEqual(self.log.hint(self.kind, self.role), "")
        self.record(4, "逐项核查")
        self.assertEqual(self.log.width(self.kind, 3), 2)
        self.record(5, "逐项核查")
        self.assertEqual([self.log.width(self.kind, n) for n in range(4)], [0, 1, 2, 3])

    def test_late_failure_changes_an_older_tasks_position(self):
        self.record(90)
        self.record(2)
        self.record(7)
        self.record(90, role="评审", outcome="fail")
        self.assertEqual(self.log.width(self.kind, 3), 2)
        self.record(8)
        self.assertEqual(self.log.width(self.kind, 3), 2)
        self.record(9)
        self.assertEqual(self.log.width(self.kind, 3), 3)
