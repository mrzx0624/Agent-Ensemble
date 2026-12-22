"""项目库内每个任务最多保留一个断点。预算先记账，完成后才保存已合并的结果。"""
from contextlib import closing
import hashlib
import json
import sqlite3

PROMPT_VERIFY = "git diff --check --no-ext-diff --no-textconv HEAD --"


def resume_info(db, task):
    if task["high"] or task["state"] not in ("ready", "review"):
        return {}
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='run_progress'").fetchone():
        return {}
    row = db.execute("SELECT rev, mode, phase, token_cap, runner, data FROM run_progress WHERE task=?",
                     (task["id"],)).fetchone()
    if not row or db.execute("SELECT 1 FROM tasks WHERE parent=?", (task["id"],)).fetchone():
        return {}
    rev, mode, phase, cap, runner, raw = row
    if not 1 <= rev <= len(task["events"]):
        return {}
    later = [e["action"] for e in task["events"][rev:] if e["action"] != "note" or e.get("contributor")]
    # 正常停写或统筹明确确认终止、收权后可重新领取，不能跨越其他许可和版本变化。
    claim = next((e for e in reversed(task["events"][:rev]) if e["action"] == "claim"), None)
    if not claim or claim["agent"] != "Local" or claim["ref"] != runner:
        return {}
    if task["level"] and claim.get("scope") != "run/"+str(task["id"]):
        return {}
    if phase == "work" and task["state"] == "ready" and later == ["release"]:
        release = next(e for e in reversed(task["events"]) if e["action"] == "release")
        if not release.get("recovered") and (release["ref"] != runner or release["agent"] != "Local"):
            return {}
    elif not (phase == "review" and task["state"] == "review" and not later
              and task["events"][rev-1]["action"] == "submit"):
        return {}
    if mode in ("read", "write"):
        try:
            settings = json.loads(raw)
        except (ValueError, RecursionError):
            return {}
        if not isinstance(settings, dict):
            return {}
        result = dict(resumable=True, resume_mode=mode, resume_tokens=cap, resume_rigorous=bool(settings.get("rigorous")),
                      resume_reserve=settings.get("reservation"))
        # 只回填本机内置的固定检查，绝不从断点恢复任意命令文本。
        if mode == "write" and settings.get("verify") == command_id(PROMPT_VERIFY.split()):
            result["resume_verify"] = PROMPT_VERIFY
        return result
    return {}


def command_id(argv):
    return hashlib.sha256(json.dumps(argv).encode()).hexdigest()


def _checksum(identity, data, patch):
    return hashlib.sha256(json.dumps([identity, data]).encode()+patch).hexdigest()


class Progress:
    def __init__(self, board, task_id):
        self.path, self.task_id = board.path, task_id
        self.folder = self.path.with_suffix(".runs") / str(task_id)
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        # 锁跟随进程退出。复核阶段已无 owner，也不能让第二个执行器重复接手。
        from service import _lock
        self.lock = _lock(self.folder / ".lock")
        if not self.lock.__enter__():
            self.lock.__exit__(None, None, None)
            raise ValueError("该任务仍有运行中的会话")

    def close(self):
        self.lock.__exit__(None, None, None)

    def save(self, rev, mode, phase, state, patch, meter):
        data = json.dumps(state, ensure_ascii=False)
        identity = (self.task_id, rev, mode, phase, state["tokens"], state["runner"])
        self.digest = _checksum(identity, data, patch)
        usage = json.dumps(meter)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS run_progress (
                task INTEGER PRIMARY KEY, rev INTEGER, mode TEXT, phase TEXT, token_cap INTEGER, runner TEXT,
                data TEXT, patch BLOB, meter TEXT, digest TEXT)""")
            db.execute("INSERT OR REPLACE INTO run_progress VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (*identity, data, patch, usage, command_id([self.digest, usage])))

    def charge(self, meter):
        usage = json.dumps(meter)
        with closing(sqlite3.connect(self.path)) as db, db:
            if not db.execute("UPDATE run_progress SET meter=?, digest=? WHERE task=?",
                              (usage, command_id([self.digest, usage]), self.task_id)).rowcount:
                raise ValueError("断点已失效")

    def load(self):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT task,rev,mode,phase,token_cap,runner,data,patch,meter,digest FROM run_progress WHERE task=?",
                             (self.task_id,)).fetchone()
        if not row or command_id([_checksum(row[:6], row[6], row[7]), row[8]]) != row[9]:
            raise ValueError("断点缺失或内容已变")
        return json.loads(row[6]), row[7], json.loads(row[8])

    def clear(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DELETE FROM run_progress WHERE task=?", (self.task_id,))
