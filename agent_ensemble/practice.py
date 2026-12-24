"""按项目、任务类别和分工记录质量反馈。只保存内置方法名和计数，不保存会话正文。"""
import json
import math
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from progress import task_db, check_store, task_removed


def forget_tasks(db, removed):
    """保留匿名的效果计数和策略状态，去掉实验、失败记录中的任务编号。"""
    for kind, role, data in db.execute("SELECT kind,role,data FROM practice_methods").fetchall():
        state = json.loads(data)
        changed = False
        for trial in [state, *state.get("experiments", {}).values()]:
            failure = trial.get("last_failure")
            if failure and failure.get("task_id") in removed:
                failure["task_id"] = None
                changed = True
            for name in ("baseline", "candidate"):
                group = trial.get(name)
                if isinstance(group, dict) and any(i in removed for i in group["ids"]):
                    group["ids"] = [i for i in group["ids"] if i not in removed]
                    changed = True
        if changed:
            db.execute("UPDATE practice_methods SET data=? WHERE kind=? AND role=?",
                       (json.dumps(state, ensure_ascii=False), kind, role))


def _blank():
    return dict(active="", candidate="", trials=0, previous=[], disabled=[], failures={},
                promotions=0, rollbacks=0, last_failure=None)


def _state(db, kind, role):
    row = db.execute("SELECT data FROM practice_methods WHERE kind=? AND role=?", (kind, role)).fetchone()
    return json.loads(row[0]) if row else _blank()


def _learn(state, task, method, passed):
    if method in state["disabled"]:
        return
    if not passed:
        state["last_failure"] = dict(task_id=task, method=method)
        if state["candidate"] == method:
            state["trials"] = 0
        state["failures"][method] = state["failures"].get(method, 0) + 1
        if state["failures"][method] < 2:
            return
        state["disabled"].append(method)
        if state["candidate"] == method:
            state["candidate"] = ""
        if method in state["previous"]:
            state["previous"].remove(method)
        if state["active"] == method:
            state["active"] = state["previous"].pop() if state["previous"] else ""
            if state["active"]:
                state["rollbacks"] += 1
        return

    state["failures"].pop(method, None)
    if state["active"] == method or method in state["previous"]:
        return
    # 首次成功仅提名。替换已有基线还需要另两个任务独立验证，中途失败重新计数。
    if state["candidate"] == method:
        state["trials"] += 1
        if state["trials"] == 2:
            if state["active"]:
                state["previous"].append(state["active"])
            state.update(active=method, candidate="", trials=0, promotions=state["promotions"]+1)
    elif not state["candidate"]:
        state["candidate" if state["active"] else "active"] = method


def _group(method):
    return dict(method=method, ids=[], tasks=0, passed=0, tokens=None)


def _begin(trial, options):
    allowed = [m for m in options if m not in trial["disabled"]]
    active = trial["active"] if trial["active"] in allowed else next(iter(allowed), "")
    # 退路保留，不拿来做下一轮试验。
    candidate = next((m for m in allowed if m != active and m not in trial["previous"]), "")
    trial.update(active=active, next_method=active, baseline=_group(active), candidate=_group(candidate),
                 options=options, status="collecting" if candidate else "retained" if active else "disabled",
                 cooldown=0)


def _experiment(db, state, kind, role, agent, options):
    by_agent = state.setdefault("experiments", {})
    if agent not in by_agent:
        # 老库的方法状态跨客户端。只重放本客户端的旧评分，不把旧成本混入新对照。
        history = _blank()
        for task, method, outcome in db.execute("""SELECT task, method, outcome FROM practice_samples
                WHERE kind=? AND role=? AND agent=? AND outcome IN ('pass','fail') ORDER BY id""",
                (kind, role, agent)):
            if method in options:
                _learn(history, task, method, outcome == "pass")
        by_agent[agent] = history
    trial = by_agent[agent]
    if trial.get("options") != options:
        _begin(trial, options)
    return trial


def _observe(trial, task, method, passed, tokens):
    """自然任务交替分组。冻结首次评分时的累计用量，后续返工只更新总账。"""
    base, candidate = trial["baseline"], trial["candidate"]
    collecting = trial["status"] == "collecting"
    if method in trial["disabled"] or (method != trial["active"] and
                                       not (collecting and method == candidate["method"])):
        return
    if collecting:
        group = base if method == base["method"] else candidate
        # 同时启动的多个任务可能使用同一方法，满组后只监测失效。
        if group["tasks"] < 3:
            group["ids"].append(task)
            if not group["tasks"]:
                group["tokens"] = tokens
            elif tokens is None or group["tokens"] is None:
                group["tokens"] = None
            else:
                group["tokens"] += tokens
            group["tasks"] += 1
            group["passed"] += int(passed)
    if passed:
        trial["failures"].pop(method, None)
    else:
        trial["last_failure"] = dict(task_id=task, method=method)
        trial["failures"][method] = trial["failures"].get(method, 0) + 1
        if trial["failures"][method] >= 2:
            trial["disabled"].append(method)
            trial["status"] = "disabled"
            if trial["active"] == method:
                standby = [m for m in trial["previous"] if m in trial["options"] and m not in trial["disabled"]]
                if standby:
                    trial["active"] = standby.pop()
                    trial.update(previous=standby, status="rollback", rollbacks=trial["rollbacks"]+1)
                else:
                    trial["active"] = next((m for m in trial["options"] if m not in trial["disabled"]), "")
            trial["next_method"] = trial["active"]
            return
    if not collecting:
        if trial["cooldown"]:
            trial["cooldown"] -= 1
            if not trial["cooldown"]:
                _begin(trial, trial["options"])
        return
    if min(base["tasks"], candidate["tasks"]) < 3:
        trial["next_method"] = (candidate if candidate["tasks"] < base["tasks"] else base)["method"]
        return
    status = "retained"
    if candidate["passed"] == 3 and candidate["method"] not in trial["failures"]:
        if base["passed"] < 3:
            status = "quality"
        elif None in (base["tokens"], candidate["tokens"]):
            status = "unmetered"
        elif base["tokens"] and candidate["tokens"] * 10 <= base["tokens"] * 9:
            status = "cheaper"
    if status in ("quality", "cheaper"):
        trial["previous"].append(trial["active"])
        trial.update(active=candidate["method"], promotions=trial["promotions"]+1)
    else:
        trial["cooldown"] = 3
    trial.update(status=status, next_method=trial["active"])


_STATS = """COUNT(DISTINCT task) tasks, COUNT(*) samples,
    COUNT(CASE outcome WHEN 'pass' THEN 1 END) passed, COUNT(CASE outcome WHEN 'fail' THEN 1 END) failed,
    COUNT(CASE outcome WHEN 'external' THEN 1 END) external, COUNT(CASE outcome WHEN 'unknown' THEN 1 END) unknown,
    SUM(tokens) known_tokens, COUNT(*)-COUNT(tokens) unknown_tokens, ROUND(SUM(seconds),3) seconds"""


def _stats(row=None):
    result = dict(row) if row else dict(tasks=0, samples=0, passed=0, failed=0, external=0, unknown=0,
                                         known_tokens=None, unknown_tokens=0, seconds=0)
    result["tokens"] = None if result["unknown_tokens"] else result["known_tokens"]
    return result


class Practice:
    def __init__(self, path):
        self.path = Path(path)

    @contextmanager
    def _read(self):
        if not self.path.is_file():
            yield None
            return
        with closing(task_db(self.path.absolute().as_uri()+"?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            ready = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_samples'")
            yield db if ready.fetchone() else None

    def store(self, task_id, kind, role, agent, method, outcome, tokens, seconds, *, cumulative=False, options=None):
        """同任务同分工只计一次。续作可更新累计成本，不能覆盖首次独立验证的结论。"""
        if not (type(task_id) is int and 0 < task_id < 2**63 and outcome in ("pass", "fail", "unknown", "external")
                and all(isinstance(s, str) and s.isprintable() and len(s) <= 160 for s in (kind, role, agent, method))
                and kind and role and agent and (tokens is None or type(tokens) is int and 0 <= tokens < 2**63)
                and type(seconds) in (float, int) and math.isfinite(seconds) and seconds >= 0
                and type(cumulative) is bool):
            raise ValueError("无效的任务反馈或用量")
        check_store(self.path)
        if self.path.parent.name != ".agent-ensemble":
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with closing(task_db(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if task_removed(db, task_id):
                return
            db.execute("""CREATE TABLE IF NOT EXISTS practice_samples (
                id INTEGER PRIMARY KEY, task INTEGER, kind TEXT, role TEXT, agent TEXT, method TEXT, outcome TEXT,
                tokens INTEGER, seconds REAL, UNIQUE(kind, task, role))""")
            db.execute("""CREATE INDEX IF NOT EXISTS practice_recent ON practice_samples(kind, role, agent)
                       WHERE outcome IN ('pass','fail')""")
            db.execute("""CREATE INDEX IF NOT EXISTS practice_quality ON practice_samples(kind)
                       WHERE outcome IN ('pass','fail')""")
            db.execute("""CREATE TABLE IF NOT EXISTS practice_methods (
                kind TEXT, role TEXT, data TEXT, PRIMARY KEY(kind, role))""")
            # 续作带回累计用量，覆盖临时记录。已评分的样本不能再次改变方法得分。
            prior = db.execute("""SELECT id, outcome, agent, method FROM practice_samples
                       WHERE kind=? AND task=? AND role=?""", (kind, task_id, role)).fetchone()
            if prior and prior[1] in ("pass", "fail"):
                if cumulative:
                    db.execute("UPDATE practice_samples SET agent=?, tokens=?, seconds=? WHERE id=?",
                               (agent, tokens, seconds, prior[0]))
                return
            if (outcome in ("pass", "fail") and method and
                    (options is None or agent != "mixed" and method in options and
                     (not prior or prior[2:] == (agent, method)))):
                state = _state(db, kind, role)
                if options is None:
                    _learn(state, task_id, method, outcome == "pass")
                else:
                    trial = _experiment(db, state, kind, role, agent, list(dict.fromkeys(options)))
                    # 放弃断点后重新领取的任务无法核对之前消耗，不能声称节省。
                    _observe(trial, task_id, method, outcome == "pass", None if prior and not cumulative else tokens)
                db.execute("INSERT OR REPLACE INTO practice_methods VALUES(?,?,?)",
                           (kind, role, json.dumps(state, ensure_ascii=False)))
            db.execute("INSERT OR REPLACE INTO practice_samples VALUES(NULL,?,?,?,?,?,?,?,?)",
                       (task_id, kind, role, agent, method, outcome, tokens, seconds))

    def hint(self, kind, role):
        with self._read() as db:
            if db is None:
                return ""
            state = _state(db, kind, role)
            if state.get("experiments"):
                return next(iter(state["experiments"].values()))["active"]
            return state["candidate"] or state["active"]

    def method(self, kind, role, options, *, agent=None):
        """仅在本版内置方法中试用，旧库中的任意文字不得直接进入提示词。"""
        options = list(dict.fromkeys(options))
        with self._read() as db:
            if db is None:
                return options[0] if options else ""
            state = _state(db, kind, role)
            if agent is not None:
                trial = _experiment(db, state, kind, role, agent, options)
                method = trial["next_method"]
                return method if method in options and method not in trial["disabled"] else ""
        allowed = [m for m in options if m not in state["disabled"]]
        if not allowed:
            return ""
        if state["candidate"] in allowed:
            return state["candidate"]
        active = state["active"] if state["active"] in allowed else allowed[0]
        if active in state["failures"] and state["last_failure"]["method"] == active:
            # 不在试验中消耗回退方案。没有新选项就再验证一次当前方法。
            alternatives = [m for m in allowed if m != active and m not in state["previous"]]
            if alternatives:
                return min(alternatives, key=lambda m: m in state["failures"])
        return active

    def choose(self, kind, role, agents):
        """只在调用方已授权的候选中排序。可比质量优先，成本须完整，平局沿用输入顺序。"""
        agents = list(dict.fromkeys(agents))
        if not agents:
            raise ValueError("缺少可用客户端")
        if len(agents) == 1:
            return agents[0]
        scores = {}
        with self._read() as db:
            if db is None:
                return agents[0]
            for agent in agents:
                rows = db.execute("""SELECT outcome, tokens, seconds FROM practice_samples
                    WHERE kind=? AND role=? AND agent=? AND outcome IN ('pass','fail')
                    ORDER BY id DESC LIMIT 12""", (kind, role, agent)).fetchall()
                if len(rows) < 2:
                    return agents[0]
                passed = sum(outcome == "pass" for outcome, _, _ in rows)
                tokens = sum(t for _, t, _ in rows) if all(t is not None for _, t, _ in rows) else None
                scores[agent] = passed/len(rows), passed, tokens, sum(s for _, _, s in rows)
        quality = max(item[0] for item in scores.values())
        if not quality:
            return agents[0]
        best = [a for a in agents if scores[a][0] == quality]
        metered = all(scores[a][2] is not None for a in best)

        def cost(agent):
            _, count, tokens, seconds = scores[agent]
            return (tokens/count if metered else 0, seconds/count)

        return min(best, key=cost)

    def width(self, kind, limit):
        """最近两个有结论的任务，每出现一项质量失败，少并发一路。"""
        if limit <= 1:
            return max(0, limit)
        with self._read() as db:
            if db is None:
                return limit
            # 按最后一条反馈排序。旧任务的复核可能晚于新任务的实现。
            latest = set()
            for task, in db.execute("""SELECT task FROM practice_samples
                    WHERE kind=? AND outcome IN ('pass','fail') ORDER BY id DESC""", (kind,)):
                latest.add(task)
                if len(latest) == 2:
                    break
            failures = sum(db.execute("""SELECT 1 FROM practice_samples
                WHERE kind=? AND task=? AND outcome='fail' LIMIT 1""", (kind, task)).fetchone() is not None
                           for task in latest)
            return max(1, limit-failures)

    def summary(self):
        with self._read() as db:
            if db is None:
                return dict(_stats(), methods=[], agents=[], experiments=[],
                            quality=dict(assessed=0, first_pass=0, first_pass_rate=None))
            totals = _stats(db.execute(f"SELECT {_STATS} FROM practice_samples").fetchone())
            assessed, passed = db.execute("""SELECT COUNT(*), COALESCE(SUM(ok), 0) FROM (
                SELECT MIN(outcome='pass') ok FROM practice_samples
                WHERE outcome IN ('pass','fail') GROUP BY task)""").fetchone()
            totals["quality"] = dict(assessed=assessed, first_pass=passed,
                                     first_pass_rate=passed/assessed if assessed else None)
            agents = db.execute(f"""SELECT kind, role, agent, {_STATS} FROM practice_samples
                                    GROUP BY kind, role, agent ORDER BY kind, role, agent""")
            methods, experiments = [], []
            for kind, role, data in db.execute("SELECT kind, role, data FROM practice_methods ORDER BY kind, role"):
                state = json.loads(data)
                by_agent = state.pop("experiments", {})
                if not by_agent:
                    methods.append(dict(kind=kind, role=role, **state))
                for agent, trial in sorted(by_agent.items()):
                    # 只传展示与追溯需要的字段，省去内置方法列表、候补栈等内部状态。
                    fields = ("active", "next_method", "status", "promotions", "rollbacks",
                              "disabled", "last_failure", "baseline", "candidate")
                    experiments.append(dict(kind=kind, role=role, agent=agent, **{k: trial[k] for k in fields}))
            return dict(totals, agents=[_stats(row) for row in agents], methods=methods, experiments=experiments)
