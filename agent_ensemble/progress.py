"""项目库内每个任务最多保留一个断点。预算先记账，完成后才保存已合并的结果。"""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
import tempfile

PROMPT_VERIFY = "git diff --check --no-ext-diff --no-textconv HEAD --"
SINGLE_GOAL = "完成目标并给出依据"


def task_db(path, **options):
    """任务查询的临时表及排序随连接保存在内存，避免落到系统临时目录。"""
    db = sqlite3.connect(path, **options)
    db.execute("PRAGMA temp_store=MEMORY")
    return db


def _private(path, *, folder=False):
    info = path.lstat()
    valid = stat.S_ISDIR(info.st_mode) if folder else stat.S_ISREG(info.st_mode) and info.st_nlink == 1
    if (not valid or hasattr(os, "getuid") and info.st_uid != os.getuid()
            or folder and os.name == "posix" and info.st_mode & 0o077):
        raise ValueError("项目任务目录或文件不是本机私有文件，请检查权限和链接")


def database_path(project):
    """只定位，不在列出项目、查看状态时创建目录。"""
    project = Path(project)
    if any(p.casefold() in (".agent-ensemble", ".git") for p in project.parts):
        raise ValueError("请选项目目录，不能在内部数据目录中启动新项目")
    folder = project/".agent-ensemble"
    db = folder/"tasks.sqlite3"
    if os.path.lexists(folder):
        _private(folder, folder=True)
        if folder.resolve(strict=True) != folder:
            raise ValueError("项目任务目录不能通过链接访问")
        marker = folder/".gitignore"
        if not os.path.lexists(marker):
            raise ValueError("项目已有同名 .agent-ensemble 目录，无法确认归属，已停止")
        _private(marker)
        if marker.stat().st_size != 2 or marker.read_bytes() != b"*\n":
            raise ValueError("项目任务目录的忽略规则已改变，请先核对")
        for suffix in ("", "-journal", "-wal", "-shm"):
            path = db.with_name(db.name+suffix)
            try:
                _private(path)
            except FileNotFoundError:
                pass
    return db


def project_dir(project):
    """拒绝外置目录或借用现有目录。忽略规则只写在应用自己的私有目录里。"""
    from projects import canonical
    project = canonical(project)
    folder = database_path(project).parent
    if not folder.exists():
        # 目录和忽略规则同时可见，避免并发首次启动误判为已有同名目录。
        stage = Path(tempfile.mkdtemp(prefix=".agent-ensemble-init-", dir=project))
        published = False
        try:
            with (stage/".gitignore").open("xb") as marker:
                marker.write(b"*\n")
            if not os.path.lexists(folder):
                try:
                    stage.rename(folder)
                    published = True
                except OSError:
                    if not os.path.lexists(folder):
                        raise
        finally:
            if not published:
                (stage/".gitignore").unlink(missing_ok=True)
                stage.rmdir()
    return database_path(project).parent


def check_store(path):
    if path.parent.name == ".agent-ensemble" and database_path(path.parent.parent) != path:
        raise ValueError("任务库路径不匹配")
    return path


def task_folder(path, ident):
    """会话目录只在项目库旁创建，不沿用外部链接或其他任务的锁。"""
    check_store(path)
    parent = path.with_suffix(".runs")
    folder = parent/str(ident)
    if type(ident) is not int or ident <= 0:
        raise ValueError("任务编号无效")
    for item in (parent, folder):
        item.mkdir(mode=0o700, exist_ok=True)
        _private(item, folder=True)
    if os.path.lexists(folder/".lock"):
        _private(folder/".lock")
    return folder


def refreshable_read(task, settings):
    """普通目录内尚未产出的单步提问。只沿用目标与计量，不迁移已有工作。"""
    steps = settings.get("steps")
    return (task["state"] == "ready" and task["level"] == 0 and not task.get("high")
            and not any(task.get(k) for k in ("returns", "independent", "parent", "depends_on", "delivery"))
            and str(settings.get("head", "")).startswith("plain:") and settings.get("verify") == command_id([])
            and (not settings.get("independent") or settings.get("auto_review"))
            and not any(settings.get(k) for k in ("correction", "repairs", "rigorous", "cases",
                                                  "consults", "cross_methods", "artifact", "file"))
            and settings.get("allowed") == [] and settings.get("output") == {} and settings.get("events") == {}
            and isinstance(steps, list) and len(steps) == 1 and isinstance(steps[0], dict)
            and steps[0].get("goal") == SINGLE_GOAL
            and steps[0].get("files") == [] and steps[0].get("after") == [])


def remaining_calls(task, remaining, independent, rigorous, cases):
    reserve = int(bool(independent or task["level"] >= 2 or task["returns"] or task.get("independent")))
    if rigorous and task["state"] != "review":
        reserve += 1 + int(not cases)
    return remaining + reserve


def _budget(task, settings, remaining, cap, raw, *, planning=False):
    limit = settings.get("calls")
    if not raw or type(limit) is not int:
        return {}
    try:
        meter = json.loads(raw)
    except (ValueError, TypeError, RecursionError):
        return {}
    if not isinstance(meter, dict) or type(meter.get("calls")) is not int:
        return {}
    needed = remaining_calls(task, remaining, settings.get("independent"),
                             settings.get("rigorous"), settings.get("cases"))
    fields = dict(calls_used=meter["calls"], calls_limit=limit, calls_needed=needed)
    if needed > remaining:
        fields["review_reserved"] = True
    if meter["calls"]+needed > limit:
        fields["budget_blocked"] = True
    elif cap and (meter.get("unknown") or type(meter.get("tokens")) is not int or meter["tokens"] >= cap):
        fields.update(budget_blocked=True, token_blocked=True)
    elif cap and type(settings.get("reservation")) is int:
        # 规划必须同时留出第一步。已有计划时，可以先串行执行一步，后续按实际消耗再算。
        slots = needed if planning else needed - max(0, remaining-1)
        minimum = slots * settings["reservation"]
        available = cap - meter["tokens"]
        if available < minimum:
            fields.update(budget_blocked=True, token_blocked=True,
                          run_blocked=f"还剩 {available} Token，继续至少需预留 {minimum} Token。请核对预算后新建任务。")
    return fields


def resume_info(db, task, *, include_source=False):
    if task["high"] or task["state"] not in ("ready", "review"):
        return {}
    # 早期断点没有独立计量列。列表不读补丁正文，执行前仍校验完整断点。
    columns = {row[1] for row in db.execute("PRAGMA table_info(run_progress)")}
    if not columns:
        return {}
    meter = "meter" if "meter" in columns else "NULL"
    size = "length(patch)" if "patch" in columns else "NULL"
    row = db.execute(f"SELECT rev, mode, phase, token_cap, runner, data, {meter}, {size} FROM run_progress WHERE task=?",
                     (task["id"],)).fetchone()
    if not row or db.execute("SELECT 1 FROM tasks WHERE parent=?", (task["id"],)).fetchone():
        return {}
    rev, mode, phase, cap, runner, raw, usage, patch_size = row
    if not 1 <= rev <= len(task["events"]):
        return {}
    later = [e["action"] for e in task["events"][rev:] if e["action"] != "note" or e.get("contributor")]
    # 正常停写或统筹明确确认终止、收权后可重新领取，不能跨越其他许可和版本变化。
    claim = next((e for e in reversed(task["events"][:rev]) if e["action"] == "claim"), None)
    if not claim or claim["agent"] != "Local" or claim["ref"] != runner:
        return {}
    if task["level"] and claim.get("scope") != "run/"+str(task["id"]):
        return {}
    if phase in ("plan", "work", "blocked") and task["state"] == "ready" and later == ["release"]:
        release = next(e for e in reversed(task["events"]) if e["action"] == "release")
        if not release.get("recovered") and (release["ref"] != runner or release["agent"] != "Local"):
            return {}
    elif phase in ("work","blocked") and task["state"] == "ready" and not later:
        # 独立复核退回时占用已经释放。仅接受绑定到这次自动退回的返工断点。
        event = task["events"][rev-1]
        if event["action"] != "reject" or not event.get("inference"):
            return {}
    elif not (phase == "review" and task["state"] == "review" and not later
              and task["events"][rev-1]["action"] == "submit"):
        return {}
    if mode in ("read", "write"):
        try:
            settings = json.loads(raw)
        except (ValueError, TypeError, RecursionError):
            settings = None
        if not isinstance(settings, dict):
            # 有当前任务的计量记录时，不能因断点损坏就按全新预算重新派发。
            return dict(resume_issue="invalid",run_blocked="断点已损坏，无法核对原用量。请用原需求新建任务。")
        result = dict(resumable=True, resume_mode=mode, resume_tokens=cap, resume_rigorous=bool(settings.get("rigorous")),
                      resume_reserve=settings.get("reservation"))
        if include_source:
            if not {"patch", "meter", "digest"} <= columns or patch_size is None or not usage:
                result["resume_issue"] = "invalid"
            result["resume_source"] = (settings.get("root_key"), str(settings.get("head", "")))
        if mode == "read" and phase == "work" and patch_size == 0 and refreshable_read(task, settings):
            result["resume_refreshable"] = True
        steps, output = settings.get("steps"), settings.get("output")
        if isinstance(steps, list) and isinstance(output, dict):
            question = settings.get("question")
            if (mode == "read" and phase == "work" and len(steps) == 1 and not output
                    and isinstance(question, str) and question.strip()):
                result["question"] = question
            remaining = len(steps)-len(output)
            if phase == "plan":
                # 未取得合法计划前，至少预留一次规划和一次执行，复核另计。
                result["resume_planning"] = True
                remaining = 2
            result.update(_budget(task, settings, remaining, cap, usage, planning=phase=="plan"))
        if phase == "blocked":
            result.update(resume_issue="repair",
                          run_blocked="无法确认返工范围，已保留原任务用量。请核对反例，明确范围后新建任务。")
        # 只回填本机内置的固定检查，绝不从断点恢复任意命令文本。
        if mode == "write" and settings.get("verify") == command_id(PROMPT_VERIFY.split()):
            result["resume_verify"] = PROMPT_VERIFY
        return result
    return {}


def command_id(argv):
    return hashlib.sha256(json.dumps(argv).encode()).hexdigest()


def _checksum(identity, data, patch):
    return hashlib.sha256(json.dumps([identity, data]).encode()+patch).hexdigest()


def task_removed(db, task_id):
    """在同一写事务内拦截迟到的会话、断点和统计，兼容独立运行的旧库。"""
    return (db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='task_sequence'").fetchone()
            and not db.execute("SELECT 1 FROM tasks WHERE id=?", (task_id,)).fetchone())


class Progress:
    def __init__(self, board, task_id):
        self.board, self.task_id = board, task_id
        self.folder = task_folder(self.path, task_id)
        # 锁跟随进程退出。复核阶段已无 owner，也不能让第二个执行器重复接手。
        from service import _lock
        self.lock = _lock(self.folder / ".lock")
        if not self.lock.__enter__():
            self.lock.__exit__(None, None, None)
            raise ValueError("该任务仍有运行中的会话")

    @property
    def path(self):
        return self.board.path

    def close(self):
        self.lock.__exit__(None, None, None)

    def save(self, rev, mode, phase, state, patch, meter):
        data = json.dumps(state, ensure_ascii=False)
        identity = (self.task_id, rev, mode, phase, state["tokens"], state["runner"])
        self.digest = _checksum(identity, data, patch)
        usage = json.dumps(meter)
        with closing(task_db(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if task_removed(db, self.task_id):
                raise ValueError("任务已永久删除，无法保存断点")
            db.execute("""CREATE TABLE IF NOT EXISTS run_progress (
                task INTEGER PRIMARY KEY, rev INTEGER, mode TEXT, phase TEXT, token_cap INTEGER, runner TEXT,
                data TEXT, patch BLOB, meter TEXT, digest TEXT)""")
            db.execute("INSERT OR REPLACE INTO run_progress VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (*identity, data, patch, usage, command_id([self.digest, usage])))

    def charge(self, meter):
        usage = json.dumps(meter)
        with closing(task_db(self.path)) as db, db:
            if not db.execute("UPDATE run_progress SET meter=?, digest=? WHERE task=?",
                              (usage, command_id([self.digest, usage]), self.task_id)).rowcount:
                raise ValueError("断点已失效")

    def load(self):
        with closing(task_db(self.path)) as db:
            row = db.execute("SELECT task,rev,mode,phase,token_cap,runner,data,patch,meter,digest FROM run_progress WHERE task=?",
                             (self.task_id,)).fetchone()
        if (not row or not isinstance(row[7], bytes) or not row[8]
                or command_id([_checksum(row[:6], row[6], row[7]), row[8]]) != row[9]):
            raise ValueError("断点缺失或内容已变")
        return json.loads(row[6]), row[7], json.loads(row[8])

    def clear(self):
        with closing(task_db(self.path)) as db, db:
            db.execute("DELETE FROM run_progress WHERE task=?", (self.task_id,))
