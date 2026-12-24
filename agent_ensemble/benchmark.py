"""对同一项目已验收任务做相邻窗口对比。仅用已有计量，不执行任务。"""
from collections import defaultdict
from contextlib import closing
import json
import re

from progress import task_db
from workflow import has_table, require


def _window(rows):
    if not rows:
        return None
    complete = [r[3] for r in rows if r[3] is not None]
    return dict(ids=[r[1] for r in rows], tasks=len(rows), first_pass=sum(r[2] for r in rows),
                metered=len(complete), tokens_per_task=round(sum(complete)/len(rows)) if len(complete)==len(rows) else None,
                seconds_per_task=round(sum(r[4] for r in rows)/len(rows), 2))


def compare(board, window=5):
    """排除跨读写模式的任务。按验收时间比较，计量不完整时不推算节省。"""
    require(type(window) is int and 1 <= window <= 100, "窗口须为 1 至 100 项")
    result = dict(window=window, groups=[])
    if not board.path.is_file():
        return result
    by_kind = defaultdict(list)
    with closing(task_db(board.path.absolute().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        if not all(has_table(db, name) for name in ("tasks", "practice_samples")):
            return result
        # 不混合不同读写模式的返工，不把缺乏独立结论的任务计为成功。
        rows = db.execute("""SELECT t.id, t.data, MIN(p.kind),
            MIN(CASE WHEN p.outcome='pass' THEN 1 WHEN p.outcome='fail' THEN 0 END),
            CASE WHEN COUNT(*)=COUNT(p.tokens) THEN SUM(p.tokens) END, SUM(p.seconds)
            FROM tasks t JOIN practice_samples p ON p.task=t.id WHERE t.state='done'
            GROUP BY t.id HAVING COUNT(DISTINCT p.kind)=1 AND
            SUM(CASE WHEN p.outcome IN ('pass','fail') THEN 1 ELSE 0 END)>0""")
        for ident, raw, kind, passed, tokens, seconds in rows:
            t = json.loads(raw)
            # 旧库按任务和角色保存用量，重新执行可能覆盖前次的未知或已耗用量。
            # 不依赖可编辑的留言识别续作。跨不同本机运行会话重新领取时，
            # 无法核对总成本，整项排除。同一轮内的退回重做仍计入该轮。
            runners = {e["ref"] for e in t["events"] if e["action"] == "claim"
                       and e["agent"] == "Local" and re.fullmatch(r"run-[a-f0-9]{16}", e["ref"])}
            if len(runners) > 1:
                continue
            if t["events"][-1].get("control") == "delete":
                continue
            last = next(e for e in reversed(t["events"]) if not e.get("control"))
            if last["action"] == "finish" and kind.removesuffix("-strict") in ("read-"+str(t["level"]), "write-"+str(t["level"])):
                by_kind[kind].append((last["at"], ident, passed, tokens, seconds))
    for kind, samples in sorted(by_kind.items()):
        samples.sort(reverse=True)
        now, before = _window(samples[:window]), _window(samples[window:2*window])
        status = "insufficient"
        if before and before["tasks"] == window:
            if now["first_pass"] < before["first_pass"]:
                status = "quality_drop"
            elif min(now["metered"], before["metered"]) < window:
                status = "unmetered"
            else:
                status = "lower_cost" if now["tokens_per_task"] < before["tokens_per_task"] else "no_saving"
        result["groups"].append(dict(kind=kind, recent=now, previous=before, status=status))
    return result
