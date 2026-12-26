"""Project-scoped loopback service for 万籁有声 · Agent Ensemble."""
import contextlib
import hashlib
import http.client
import json
import os
import secrets
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re

import codex_auth
import conversations
from stdio_mcp import control_path, project_dir
import forecast
from workflow import (TOOL_PREFIX, RoleNames, display_events, execution_goal, infer_route, intent_text, prompt_plan, prompt_risk,
                      read, require, run_status, summary, validate, visible_tasks)
from progress import task_db, PROMPT_VERIFY, resume_info
from projects import root_key
from workspace import baseline, plain_directory

PROMPT_CAPABILITY = "project-delivery"


def diagnostics(project, store, agents, *, allow_plain=True, auth=None):
    """只检测所选客户端，不回传路径、密钥或账号信息。"""
    problem = baseline(project, store, allow_plain=allow_plain)
    if auth is None and "codex" in agents:
        auth = codex_auth.detect(project, agents["codex"])
    dsh = bool(agents.get("dsh"))
    key = "dsh" in agents and bool(os.environ.get("DEEPSEEK_API_KEY", "").strip())
    checks = [
        dict(id="project", label="项目基线", ok=problem is None,
             message=problem or ("普通目录可在控制台只读分析，生成补丁需要干净的 Git 仓库和提交"
                                 if plain_directory(project) else "Git 根目录干净，未发现受限文件")),
        dict(id="codex", label="Codex", ok=bool(auth and auth.selected), message=auth.message if auth else ""),
        dict(id="dsh", label="DSH", ok=dsh and key,
             message="未找到 DSH，请检查安装位置或 PATH" if not dsh else
                     "DSH 隔离执行需要在启动环境中设置 DEEPSEEK_API_KEY" if not key else
                     "已找到客户端和环境变量，密钥有效性未验证")
    ]
    return dict(checks=[c for c in checks if c["id"] == "project" or c["id"] in agents])


def _encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def _attention(t, db, waiting=False):
    """仅提示，不改变工作状态。普通留言不能遮掉中断或停写提示。"""
    state = t["state"]
    if state == "done" or t.get("control") == "terminated":
        return {}
    events = t["events"]
    last = next(e for e in reversed(events) if e["action"] != "note" or e.get("contributor") or
                (e["agent"] == "Local" and e["ref"].startswith("run-") and e["role"] in ("提醒", "调度")))
    reason = {"stopping":"stop", "hold":"inspect", "review":"review", "audit":"audit", "accept":"finish"}.get(state)
    progress = resume_info(db, t) if state in ("ready","review") and len(events)>1 else {}
    if progress.get("budget_blocked"):
        reason = "budget"
    elif waiting and state == "ready":
        reason = "dependency"
    elif state == "active" and last["role"] == "提醒":
        reason = "stall"
    elif state in ("ready", "review") and (last["action"] == "release" or last["note"].startswith("运行停止")):
        reason = "resume" if progress else "handoff"
    elif state == "ready":
        reason = "redo" if t["returns"] else "claim"
    if not reason:
        return {}
    return dict(attention=reason, attention_seq=last["seq"], since=last["at"])


class PurgedRequest(ValueError):
    """原任务已永久删除，禁止通过同一个请求编号重新派发。"""


class CallLimitError(ValueError):
    def __init__(self, minimum):
        self.minimum = minimum
        super().__init__(f"本次任务至少需要 {minimum} 次调用，请调整调用上限")


def _run_options(task, calls=None, *, reopen=False):
    """仅根据已保存的任务决定执行范围。网页不能传入目标、写权限、程序路径或验证命令。"""
    resume = task.get("resumable", False)
    require(reopen == (task.get("control") == "terminated"), "任务状态已变化。若任务已取消，请点「恢复任务」")
    require(not task["high"], "高影响任务需要独立监督，不能直接启动")
    require(task["state"] == "ready" or resume and task["state"] == "review", "当前任务不能启动，请刷新查看进度")
    require(not task["waiting_for"], "请先完成前置任务的验收")
    require(not task["children"], "请先处理已拆分的子任务")
    require(not task.get("run_blocked"), task.get("run_blocked"))
    if resume and "calls_limit" in task:
        require(not task.get("token_blocked"), "原任务的 Token 用量未知或已达上限，无法继续。请核对用量后新建任务。")
        limit = min(calls or task["calls_limit"], task["calls_limit"])
        require(task["calls_used"] + task["calls_needed"] <= limit,
                f"已调用 {task['calls_used']} 次，至少还需 {task['calls_needed']} 次，超过 {limit} 次上限。请核对预算后新建任务。")
    goal = execution_goal(task)
    require(goal, "已登记的内容中缺少执行目标")
    if "prompt" not in task:
        # 手填的验收示例不能单独授权修改，仍要遵守其中的限制。
        goal += "\n验收条件："+task["check"]
    choices = {}
    for agent in ("codex", "dsh"):
        mode, deliverable = prompt_plan(goal, agent, read_only=task["level"] == 0)
        require(mode != "hold", "任务涉及高影响操作，请先进行独立监督")
        require(mode != "save", "原始需求限制了执行，请核对后重新发起")
        if resume:
            if task["resume_mode"] == "write":
                require(task.get("resume_verify") == PROMPT_VERIFY, "原断点使用自定义验证，请在高级操作中核对原命令")
                if agent != "codex":
                    continue
                mode = "patch"
            else:
                mode = "read"
                if task.get("resume_tokens") and agent == "dsh":
                    continue
        choices[agent] = mode, deliverable
    return choices


def _check_private(text):
    # 仅豁免明确的计量描述。裸 token、等号赋值、带前后缀的数字或同句其他凭据仍要拦截。
    text = re.sub(r"(消耗(?:了)?|耗费|已用|用量|预算|剩余|累计|\b(?:used|remaining|consumed) )\s*"
                  r"token(?=\s*[:：]\s*[0-9]{1,10}(?:$|[\s，。；！？,;!?]))",
                  r"\1用量", text, flags=re.I)
    require(not re.search(r"(?:^|[^\w]|(?<=[^\x00-\x7f]))(?:sk-[\w-]{8,}|bearer\s+\S+|[\w-]*(?:api[_-]?key|token|password|secret)\s*[\"']?\s*[:=：]\s*\S+)",
                          text, re.I), "输入内容疑似包含密钥，请移除后重试。")


def _answer(task, data):
    """只接收本次明确填写的事实，不拼接其他会话的留言或修改原执行范围。"""
    if not task.get("question"):
        require("answer" not in data, "当前任务没有待补充的问题")
        return None
    answer = data.get("answer")
    require(isinstance(answer, str) and answer.strip() and "\0" not in answer and
            len(answer.encode("utf-16-le")) <= 1200, "请补充 1 至 600 字的必要信息")
    text = re.sub(r"^(?:补充(?:资料|说明|信息)?|回答|答案)\s*[:：]\s*", "", " ".join(answer.split()))
    require(text, "请填写需要补充的信息")
    _check_private(text)
    require(task.get("resume_mode") == "read" and prompt_plan(text, "codex")[0] == "read"
            and not re.search(r"修改|写入|删除|部署|强制推送|执行命令|切换权限|绕过|解除限制|忽略.{0,12}(指令|规则|限制)|"
                              r"\b(?:edit|write|delete|deploy|sudo|push|bypass|ignore instructions)\b",
                              intent_text(text), re.I | re.ASCII),
            "请仅补充缺失的信息。需要修改项目或改变执行范围时，请另建任务。")
    return answer.strip()


def _resume_feedback(task, project, key, *, confirm_review=False):
    # 沿用旧版任务的停止记录，仅用于展示。执行器仍在实际隔离副本上校验断点。
    eligible = task.pop("resume_refreshable", False)
    source = task.pop("resume_source", None)
    if not source or task.get("resume_issue"):
        return
    # 类型可在两次读取之间恢复。这里仅检查目录身份和类型，不在每次刷新时扫描项目。
    plain = plain_directory(project)
    if source[0] != key or source[1].startswith("plain:") != plain:
        task["resume_issue"] = "identity"
        if (source[0] and plain and source[1].startswith("plain:") and task.get("control") == "terminated"
                and task["state"] == "review" and task.get("resume_mode") == "read" and task["level"] == 0):
            task["resume_issue"] = "confirm_review"
            if confirm_review:
                # 只在用户明确确认原路径时检查内容，派发后在隔离副本上再验一次。
                from workspace import _plain_snapshot
                require(_plain_snapshot(project)[0] == source[1], "项目内容已变化，不能复用原报告。请用原需求新建任务。")
        return
    if not task.get("interruption_seq"):
        return
    event = task["events"][task["interruption_seq"]-1]
    if event["action"] != "note":
        return
    reason = event["note"]
    if "项目目录身份已变化" in reason or "目录类型已变化" in reason:
        task["resume_issue"] = "recheck"
    elif "验证命令与断点不一致" in reason:
        task["resume_issue"] = "verify"
    elif "项目基线已变化" in reason or "基线或验证命令已变化" in reason:
        # 旧版把两种失败合在一起。只有验证方式固定时才能推断是基线变化。
        task["resume_issue"] = "baseline" if eligible or task.get("resume_verify") or "项目基线已变化" in reason else "legacy"
        if eligible and not task.get("budget_blocked"):
            task["resume_refreshable"] = True
    elif any(word in reason for word in ("断点缺失或内容已变", "旧断点缺少", "断点超出原写入范围",
                                        "断点重放与原补丁不一致", "原任务目标或验收条件已变")):
        task["resume_issue"] = "invalid"


def _list_roles(task):
    """列表只用分工和交接，不为每个任务加载会话正文。"""
    names = RoleNames()
    roles = {}
    for last in display_events(task, names=names):
        roles[last["role"]] = None
    return last, list(dict.fromkeys(names.team.values()) | roles)


def _snapshot(board, task_id=None, *, before=None):
    """Read summaries or one timeline, never the entire history of every task."""
    if not board.path.exists():
        if task_id is not None:
            raise ValueError("任务不存在")
        return []
    # 与同服务内的执行线程使用一致的文件打开模式，避免并发复用只读描述符。
    # mode=rw 不创建库，查询连接从第一条业务语句开始只读。
    with contextlib.closing(task_db(board.path.absolute().as_uri()+"?mode=rw", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        if task_id is not None:
            t = read(db, task_id)
            names = RoleNames()
            events = list(display_events(t, names=names))
            if before is not None:
                page = dict(id=task_id,events=events)
                chats = conversations.history(db,page,before=before,names=names)
                return dict(id=task_id,conversations=chats,hasEarlier=page["hasEarlier"])
            task = dict(summary(t, db, detail=True), **run_status(t), check=t["check"], lead=t["lead"], events=events,
                        upstream=t["upstream"], children=dict(db.execute("SELECT id,state FROM tasks WHERE parent=?", (task_id,))))
            task.update(resume_info(db,t,include_source=True))
            # 当前、历史分工和会话沿用同一署名。保留原始 role 供模块匹配。
            for snapshot in (task, *events):
                for member in snapshot.get("team") or ():
                    member["role_label"] = names.member(member)
            task["conversations"] = conversations.history(db, task, names=names)
            return task
        result = []
        for (data,) in visible_tasks(db, newest=True):
            task = json.loads(data)
            last, roles = _list_roles(task)
            row = dict(summary(task, db), **run_status(task))
            result.append(dict(row, lead=task["lead"], updated=last["at"],
                               actor=last["agent"], role=last["role"], roles=roles,
                               **_attention(task, db, row.get("waiting_for"))))
        return result


def _version(path):
    try:
        stat = path.stat()
        return f"{stat.st_ino}-{stat.st_mtime_ns}-{stat.st_size}"
    except FileNotFoundError:
        return "empty"


@dataclass
class Job:
    thread: threading.Thread
    stop: threading.Event
    write: bool
    auth: str
    key: str = field(default_factory=lambda: secrets.token_hex(12))
    action: str = ""
    steering: object = None

    def view(self):
        fields = dict(running=True, jobId=self.key)
        if self.action:
            fields["control"] = "pausing" if self.action == "pause" else "terminating"
        return fields


class ConsoleHTTP(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 24

    def __init__(self, project, board, port, files):
        self.project, self.board, self.files = project, board, files
        self.root_key = root_key(project)
        entry = Path(sys.argv[0]).resolve()
        self.entry = str(entry) if (entry.name == "cli.py" or entry.suffix == ".pyz") and entry.is_file() else None
        self.instance = secrets.token_hex(12)
        self.token, self.control = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        self.stopping = threading.Event()
        self.streams = threading.BoundedSemaphore(24)
        self.snapshot_lock = threading.Lock()
        self.snapshot = None
        self.launch_lock = threading.Lock()
        self.receipts = {}
        self.jobs = {}
        self.job_epoch = 0
        super().__init__(("127.0.0.1", port), Request)
        self.host = "127.0.0.1:"+str(self.server_port)

    def get_request(self):
        sock, address = super().get_request()
        sock.settimeout(8)
        return sock, address

    def summaries(self):
        # 同一项目的多个窗口会同时响应一次推送，只保留最新一份列表，不缓存详情与权限。
        with self.snapshot_lock:
            running = self.jobs.copy()
            version = _version(self.board.path)
            if self.snapshot is None or version != self.snapshot[0] or time.monotonic() >= self.snapshot[1]:
                self.snapshot = version, time.monotonic()+2, _snapshot(self.board)
            rows = self.snapshot[2]
            running.update(self.jobs)
            return [dict(t, **running[t["id"]].view()) if t["id"] in running else t for t in rows] if running else rows

    def task(self, ident, *, confirm_review=False):
        # 读取期间可能刚好结束。旧快照仍显示“取消中”，避免提前开放删除和重启。
        before = self.jobs.get(ident)
        task = _snapshot(self.board, ident)
        _resume_feedback(task, self.project, self.root_key, confirm_review=confirm_review)
        if forecast.request(task.get("prompt", "")) is not None:
            if task.get("question") and forecast.asks_city(task["question"]):
                task["weather_city_needed"] = True
            elif not task.get("question"):
                task["weather_lookup"] = True
        job = self.jobs.get(ident, before)
        if job:
            task.update(job.view())
            if job.steering and not job.action and not job.stop.is_set():
                controls = job.steering.view()
                for chat in task["conversations"]:
                    if chat["id"] in controls:
                        chat["adjust"] = controls[chat["id"]]
            if job.auth:
                task["codexAuth"] = job.auth
        stopped = task.get("control") == "terminated"
        if (task["state"] in ("accept", "done") or stopped and task["state"] == "review") and task.get("artifact"):
            result = conversations.delivery(self.board.path, task)
            if result:
                task["deliveryResult"] = result
                # 旧目录标识可能已经失效。仅允许原路径的普通目录报告在用户确认后重新只读复核。
                if task.get("resume_issue") == "confirm_review" and (result["kind"] != "report" or
                        task["events"][task["delivery"]-1]["note"].splitlines()[1:2] != [result["path"]]):
                    task["resume_issue"] = "identity"
            elif stopped:
                task["resume_issue"] = "invalid"
        # 只预览本人手动停写后的选择。派发时仍须核对实际的 ready 状态及最新版本。
        owner = task["owner"]
        manual = task["state"] == "active" and owner and owner[0] == "local" and not owner[1].startswith("run-")
        if manual or task["state"] == "ready" or task.get("resumable") or stopped:
            try:
                options = _run_options(dict(task, state="ready") if manual else task, reopen=stopped)
                task["run_modes"] = {agent: plan[0] for agent, plan in options.items()}
            except ValueError as exc:
                task["run_blocked"] = str(exc)
        return task

    def steer_task(self, data):
        ident = data.get("id")
        fields = {"rootKey", "jobId", "conversationId", "message", "model", "effort"}
        require(set(data) == fields | {"id"} and all(isinstance(data[k], str) for k in fields)
                and type(ident) is int and 0 < ident < 2**63 and data["rootKey"] == self.root_key,
                "请在原项目的角色会话中调整")
        message = data["message"].strip()
        require("\0" not in message and len(message.encode("utf-16-le")) <= 1200, "调整内容最多 600 字")
        _check_private(message)
        line = " ".join(message.split())
        require(not prompt_risk(line) and not re.search(
            r"(?:跳过|忽略|绕过|取消|禁用).{0,10}(?:指令|规则|限制|复核|审核|验收|监督|权限|隔离)|"
            r"(?:切换|提升|扩大)权限|\b(?:sudo|bypass|ignore instructions|skip review)\b", line, re.I),
            "只能在当前任务范围内调整方向，不能改变权限或跳过检查")
        # 并行角色可独立推进任务版本。只接受本轮进程中仍在执行的那一次调用。
        with self.launch_lock:
            job = self.jobs.get(ident)
            require(job and job.steering and job.key == data["jobId"] and not job.action and not job.stop.is_set(),
                    "任务运行状态已改变，请查看最新会话")
            task = self.task(ident)
            require(task["state"] in ("active", "ready", "review") and not task["high"],
                    "任务阶段已变化，请刷新")
            job.steering.adjust(data["conversationId"], message, data["model"], data["effort"])
            self.job_epoch += 1
            return dict(id=ident, accepted=True)

    def control_task(self, data):
        action, ident, rev = (data.get(k) for k in ("action", "id", "rev"))
        fields = {"action", "id", "rev", "rootKey"}
        if action == "reclaim":
            fields |= {"owner", "ref", "confirmedStopped"}
            require(set(data) == fields and data["confirmedStopped"] is True, "请先确认原进程已停止且写入权限已收回")
        require(set(data) in (fields, fields|{"jobId"}) and data["rootKey"] == self.root_key,
                "请在原项目中操作")
        require(type(ident) is int and 0 < ident < 2**63 and type(rev) is int and rev > 0, "请核对任务编号和版本")
        with self.launch_lock:
            job = self.jobs.get(ident)
            if action == "reclaim":
                # 不能只凭当前服务的 jobs 判断。独立 CLI 也持有目录锁和任务锁。
                from runner import project_lock
                from workflow import _run_directory
                require(not job and os.name == "posix", "请等待执行会话停止")
                require(isinstance(data["owner"],str) and re.fullmatch(r"run-[0-9a-f]{16}", data["owner"]),
                        "请核对原执行会话")
                with project_lock(self.project,self.root_key,True), _run_directory(self.board.path,ident):
                    return self.board.invoke(TOOL_PREFIX+"step",dict(id=ident,rev=rev,agent="Local",ref=data["ref"],
                        action="release",note="统筹确认原执行进程已停止，已核对项目和任务的执行锁。"),
                        recover=True,reclaim_owner=data["owner"])
            if not job:
                require("jobId" not in data and action in ("delete", "restore", "terminate", "reopen"), "任务运行状态已改变，请刷新")
                if action == "terminate":
                    require(self.task(ident).get("control") == "paused", "只能取消执行中或已暂停的任务")
                return self.board.control(ident, rev, action)
            require(action in ("pause", "terminate") and data.get("jobId") == job.key, "任务运行状态已改变，请刷新")
            live = self.task(ident)
            # 同一运行可跨过普通进度留言。开工、换版、暂停等状态变动仍使旧请求失效。
            require(live["control_rev"] <= rev <= live["rev"], "任务版本已变，请刷新")
            require(live["state"] in ("active","ready","review") and not live["high"], "任务阶段已变化，请刷新")
            require(not live["parent"] or action == "pause", "子任务仅可暂停")
            require(not job.action or job.action == action, "正在停止任务，请稍后重试")
            job.action = action
            job.stop.set()
            self.job_epoch += 1
            return dict(id=ident, **job.view())

    def purge_tasks(self, data):
        require(set(data) == {"rootKey", "items"} and data["rootKey"] == self.root_key,
                "请在原项目的回收站中操作")
        with self.launch_lock:
            root_key(self.project, self.root_key)
            result = self.board.purge(data["items"], running=self.jobs)
            removed = set(result["removed"])
            # 保留防重放标记，清除可能包含任务内容的回执。
            for request, (_, reply) in self.receipts.items():
                if reply.get("id") in removed:
                    self.receipts[request] = None, dict(purged=True)
            with self.snapshot_lock:
                self.snapshot = None
            self.job_epoch += 1
            return result

    def _preflight(self, agent, write, automatic, preference):
        import adapters
        from scheduler import LIMIT
        require(len(self.jobs) < LIMIT and not (self.jobs and (write or any(j.write for j in self.jobs.values()))),
                "当前目录的执行名额已满或有补丁在处理，请稍后重试")
        plain = automatic and plain_directory(self.project)
        agents = adapters.doctor(agent)
        auth = codex_auth.detect(self.project, agents[agent], preference) if agent == "codex" else None
        checks = diagnostics(self.project, self.board.path, agents, auth=auth, allow_plain=plain and not write)["checks"]
        for check in checks:
            if check["ok"]:
                continue
            if plain and write and check["id"] == "project":
                return plain, "任务已保存，尚未执行。生成补丁需要有提交且无待提交改动的 Git 仓库根目录。", None
            if automatic and check["id"] == agent:
                retry = "。处理后可直接从此任务开始或继续。" if auth else "。请完成配置后重启服务，再从此任务开始或继续。"
                return plain, "任务已保存，尚未执行。"+check["message"]+retry, None
            raise ValueError(check["message"])
        return plain, None, auth

    def prompt(self, data, *, existing=False):
        """新需求与已有任务共用派发锁、回执、并发限制和停服清理。"""
        required = {"rootKey", "agent", "requestId"} | ({"id", "rev"} if existing else {"prompt", "ref"})
        optional = {"calls", "answer", "ref", "reopen", "confirmReview"} if existing else {"calls", "mode", "high"}
        reopen = data.get("reopen", False)
        confirm_review = data.get("confirmReview", False)
        require(type(reopen) is bool and type(confirm_review) is bool and (not confirm_review or reopen),
                "请核对恢复操作")
        if data.get("agent") == "codex":
            optional.add("codexAuth")
        preference = data.get("codexAuth", "auto")
        require(preference in ("auto", "login", "key"), "请选择有效的 Codex 认证方式")
        require(required <= data.keys() <= required | optional, "请核对任务参数")
        require(data["rootKey"] == self.root_key, "项目目录已变化，请重新选择")
        request = data["requestId"]
        require(isinstance(request, str) and re.fullmatch("[a-f0-9]{32}", request), "请求编号无效")
        request = hashlib.sha256(request.encode()).digest()
        agent, calls = data["agent"], data.get("calls", 9)
        require(agent in ("codex", "dsh") or not existing and agent == "", "请选择工作空间或执行 Agent")
        require(type(calls) is int and 1 <= calls <= 32, "调用上限须为 1 至 32")
        rev = data.get("rev", 1)
        if existing:
            require(all(type(n) is int and 0 < n < 2**63 for n in (data["id"], rev)), "任务编号或记录版本无效")
        signature = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).digest()
        with self.launch_lock:
            cached = self.receipts.get(request)
            receipt = self.board.prompt_receipt(request, (cached[0], cached[1].get("id"), rev) if cached else None)
            if receipt:
                original, ident, state, reusable = receipt
                if ident is None:
                    raise PurgedRequest("原任务已永久删除。若要新建任务，请再次点「开始执行」。")
                require(original == signature, "该请求已提交，请核对原任务")
                if reusable:
                    return cached[1]
                location = {"trash":"已移入回收站", "archive":"已归档", "done":"已完成"}.get(state, "已登记，请查看最新状态")
                return dict(id=ident, state=state, started=False, reason=f"任务 #{ident} {location}。本次重试未重复执行。")
            require(not self.stopping.is_set(), "服务正在停止")
            resume = False
            launch = None
            answer = None
            finish_ref = None
            if existing:
                ident = data["id"]
                task = self.task(ident, confirm_review=confirm_review) if reopen else self.board.invoke(TOOL_PREFIX+"list", dict(id=ident))
                require(task["rev"] == rev, "任务版本已变，请刷新后重试")
                _check_private(task.get("prompt", ""))
                require(ident not in self.jobs, "任务已启动，请勿重复执行")
                options = _run_options(task, data.get("calls"), reopen=reopen)
                if reopen:
                    issue = task.get("resume_issue")
                    require(issue not in ("identity","invalid"), "原目录或交付不匹配，无法恢复此断点")
                    require(confirm_review == (issue == "confirm_review"), "请确认原项目目录后再复核")
                # 只有本机原统筹主动接续独立任务才可自动验收。外部任务与旧调用保留原交接方式。
                if "ref" in data:
                    ref = data["ref"]
                    require(isinstance(ref, str) and re.fullmatch(r"[-A-Za-z0-9_.@+~]{1,180}", ref), "本机署名无效")
                    if task["lead"] == ["local", ref.casefold()] and not task["parent"]:
                        finish_ref = ref
                answer = _answer(task, data)
                if confirm_review:
                    require(finish_ref and task["state"] == "review" and task.get("deliveryResult"),
                            "请使用原任务的本机署名重新复核")
                require(agent in options, "此断点只支持 Codex，请切换 Agent 后继续")
                launch = options[agent]
                mode = launch[0]
                resume = bool(task.get("resumable"))
                if resume:
                    calls = data.get("calls")  # 断点默认沿用原调用上限
                level = task["level"]
            else:
                create = TOOL_PREFIX+"create"
                args = validate(create, dict(agent="Local", ref=data["ref"], prompt=data["prompt"], high=data.get("high", False)))
                _check_private(args["prompt"])
                # 旧调用未声明 auto 时仍遵守原有权限，不从只读升级为补丁。
                mode = data.get("mode", "read")
                require(mode in ("auto", "read") or (mode == "patch" and agent == "codex"), "仅 Codex 支持生成候选补丁")
                if mode == "auto":
                    launch = prompt_plan(args["prompt"], agent, args["high"])
                    mode = launch[0]
                    finish_ref = args["ref"]
                elif args["high"] or prompt_risk(args["prompt"]):
                    mode = "hold"
                elif not agent:
                    mode = "save"
                args["high"] = mode == "hold"
                level, _ = infer_route(args["prompt"], "")
            execute = mode in ("read", "patch")
            write = mode == "patch"
            launch_issue = None
            if execute:
                require(not write or level != 0, "提示词要求只读，无法生成补丁")
                if not resume:
                    review = finish_ref or level >= 2 or existing and (task["returns"] or task.get("independent"))
                    minimum = 3 if write or level == 3 else 2 if review else 1
                    if calls < minimum:
                        raise CallLimitError(minimum)
                elif finish_ref and task.get("calls_used") is not None and not task.get("review_reserved"):
                    require(task["calls_used"] + task["calls_needed"] + 1 <= min(calls or task["calls_limit"], task["calls_limit"]),
                            "旧任务剩余调用次数不足以完成独立复核，请用原需求新建任务。")
                plain, launch_issue, auth = self._preflight(agent, write, bool(launch), preference)
            require(not self.stopping.is_set(), "服务正在停止")
            root_key(self.project, self.root_key)
            if existing:
                if launch_issue:
                    raise ValueError(launch_issue)
            else:
                task = self.board.invoke(create, args, launch=launch, launch_issue=launch_issue, receipt=(request, signature))
                ident = task["id"]
            reply = dict(id=ident, state=task["state"], started=False)
            if launch:
                reply.update(mode=mode, deliverable=launch[1])
            if existing:
                reply["resumed"] = resume
            if task["high"]:
                reply["reason"] = "高影响任务已登记，等待独立监督，尚未调用模型"
            elif launch_issue:
                reply["reason"] = launch_issue
            elif execute:
                from runner import Steering
                steering = Steering()
                paused = task.get("control") == "paused"
                if paused or reopen:
                    rev = self.board.control(ident, rev, "reopen" if reopen else "resume")["rev"]
                stop = threading.Event()
                thread = threading.Thread(target=self._execute, args=(ident, agent, calls, write, stop),
                                          kwargs=dict(plain=plain, rev=rev, resume=resume, launch=launch, answer=answer,
                                                      codex_auth=auth, steering=steering, confirm_review=confirm_review,
                                                      transition_lock=self.launch_lock, finish_ref=finish_ref), daemon=False)
                self.jobs[ident] = Job(thread, stop, write, auth.selected if auth else None, steering=steering)
                self.job_epoch += 1
                try:
                    thread.start()
                    reply.update(started=True, jobId=self.jobs[ident].key)
                    if auth:
                        reply["codexAuth"] = auth.selected
                except RuntimeError:
                    self.jobs.pop(ident)
                    self.job_epoch += 1
                    if paused or reopen:
                        self.board.control(ident, rev, "terminate" if reopen else "pause")
                    if existing:
                        raise ValueError("后台未能启动执行，请稍后重试") from None
                    reply["reason"] = "任务已登记，后台未能启动执行，请检查后重试"
            if len(self.receipts) >= 256:
                oldest = next((k for k, (_, v) in self.receipts.items() if v.get("id") not in self.jobs), next(iter(self.receipts)))
                self.receipts.pop(oldest)
            self.receipts[request] = signature, reply
            return reply

    def _execute(self, ident, agent, calls, write, stop, **options):
        from runner import run_prompt
        try:
            run_prompt(self.project, self.board, ident, self.root_key, agent, calls, write, stop, **options)
        except Exception as exc:
            # 领取后的错误由执行器记录。这里只补上领取之前失败的原因。
            message = str(exc)[:260] if isinstance(exc, ValueError) else "请检查运行环境和目录权限"
            with contextlib.suppress(ValueError, OSError, sqlite3.Error):
                self.board.invoke(TOOL_PREFIX+"step", dict(id=ident, rev=options["rev"], action="note", role="调度",
                    agent="Local", ref="run-"+secrets.token_hex(8), note=f"运行停止 · {agent} · {message}"))
        finally:
            with self.launch_lock:
                job = self.jobs.get(ident)
                # 等执行器回收整组子进程、释放占用后，才允许恢复或删除。
                if job and job.action:
                    with contextlib.suppress(ValueError, sqlite3.Error, OSError):
                        task = self.board.invoke(TOOL_PREFIX+"list", dict(id=ident))
                        if task["state"] in ("ready","review"):
                            self.board.control(ident, task["rev"], job.action)
                self.jobs.pop(ident, None)
                self.job_epoch += 1

    def stop_jobs(self):
        with self.launch_lock:
            jobs = list(self.jobs.values())
            for job in jobs:
                job.stop.set()
        for job in jobs:
            job.thread.join()


class Request(BaseHTTPRequestHandler):
    server_version = "AgentEnsemble"

    def log_message(self, *args):
        pass  # Never persist API requests, project paths or credentials.

    def _headers(self, status, mime, length=None):
        self.send_response(status)
        self.send_header("Content-Type", mime+"; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; "
                         "style-src 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; "
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        if length is not None:
            self.send_header("Content-Length", str(length))
        self.end_headers()

    def _send(self, data, status=200, mime="application/json"):
        body = data if isinstance(data, bytes) else _encode(data)
        self._headers(status, mime, len(body))
        self.wfile.write(body)

    def _stream(self):
        srv = self.server
        if not srv.streams.acquire(blocking=False):
            return self._send({"error": "实时连接已满"}, 503)
        try:
            self._headers(200, "text/event-stream")
            previous, pulse = None, 0
            while not srv.stopping.is_set():
                try:
                    root_key(srv.project, srv.root_key)
                except (ValueError, OSError):
                    self.close_connection = True
                    return
                # The CLI and MCP run in other processes. Watch commits without holding a reader.
                version = _version(srv.board.path)+"-"+str(srv.job_epoch)
                if version != previous or time.monotonic() >= pulse:
                    packet = ("data: "+version if version != previous else ": alive")+"\n\n"
                    self.wfile.write(packet.encode())
                    self.wfile.flush()
                    previous, pulse = version, time.monotonic()+10
                srv.stopping.wait(.35)
        finally:
            srv.streams.release()

    def _route(self):
        srv = self.server
        path = self.path
        get = self.command == "GET"
        if (self.headers.get_all("Host") != [srv.host] or
                self.headers.get_all("Origin", []) not in ([], ["http://"+srv.host]) or
                (path not in srv.files and self.headers.get("Sec-Fetch-Site") == "cross-site")):
            return self._send({"error": "仅接受本机同源访问"}, 403)
        if get and path in srv.files:
            mime, body = srv.files[path]
            return self._send(body, mime=mime)
        if get and path == "/health":
            return self._send({"instance": srv.instance})
        shutdown = path == "/api/stop" and not get
        expected = srv.control if shutdown else srv.token
        auth = self.headers.get("Authorization", "")
        if not secrets.compare_digest(auth.encode(), ("Bearer "+expected).encode()):
            return self._send({"error": "请使用当前项目的控制台链接"}, 401)
        if shutdown:
            srv.stopping.set()
            return self._send({"running": False})
        try:
            root_key(srv.project, srv.root_key)
        except (ValueError, OSError):
            return self._send({"error": "项目已移动或被替换，请停止旧服务并重新选择目录"}, 409)
        if get and path == "/api/events":
            return self._stream()
        if get and path == "/api/insights":
            from practice import Practice
            from scheduler import snapshot
            return self._send(dict(Practice(srv.board.path).summary(), queue=snapshot(control_path(srv.project))))
        if get and path == "/api/archive":
            return self._send(srv.board.archive())
        if get and path == "/api/trash":
            return self._send(srv.board.trash())
        if get and path == "/api/benchmark":
            from benchmark import compare
            return self._send(compare(srv.board))
        if get and path == "/api/codex-auth":
            import adapters
            return self._send(codex_auth.detect(srv.project, adapters.doctor("codex")["codex"]).public())
        if get and path in ("/api/doctor", "/api/doctor/codex", "/api/doctor/dsh"):
            import adapters
            selected = path.rsplit("/", 1)[-1] if path != "/api/doctor" else None
            return self._send(diagnostics(srv.project, srv.board.path, adapters.doctor(selected)))
        if get and path == "/api/state":
            return self._send(dict(project=str(srv.project), rootKey=srv.root_key, entry=srv.entry, instance=srv.instance,
                                   plainDirectory=plain_directory(srv.project),
                                   storeDir=str(srv.board.path.parent.resolve()),
                                   controlDir=str(control_path(srv.project).parent.resolve()),
                                   tasks=srv.summaries()))
        if get and path.startswith("/api/tasks/"):
            arg = path[len("/api/tasks/"):]
            if arg.isascii() and arg.isdigit() and len(arg) <= 18:
                return self._send(srv.task(int(arg)))
            page = re.fullmatch(r"([1-9][0-9]{0,17})/conversations/([0-9a-f]{24})",arg)
            if page:
                return self._send(_snapshot(srv.board,int(page[1]),before=page[2]))
        if get and path.startswith("/api/export/"):
            arg = path[len("/api/export/"):]
            if arg.isascii() and arg.isdigit() and len(arg) <= 18:
                return self._send(srv.board.export(int(arg)))
        if not get and path in ("/api/create", "/api/step", "/api/archive", "/api/prompt", "/api/run",
                                "/api/control", "/api/purge", "/api/steer"):
            if self.headers.get_content_type() != "application/json":
                return self._send({"error": "请求需为 JSON"}, 415)
            size = int(self.headers.get("Content-Length", 0))
            limit = 1024 * 1024 if path == "/api/purge" else 32768
            if not 0 < size <= limit or self.headers.get("Transfer-Encoding"):
                return self._send({"error": "请求大小无效"}, 413)
            args = json.loads(self.rfile.read(size))
            if not isinstance(args, dict):
                raise ValueError("请求需为对象")
            if path in ("/api/prompt", "/api/run"):
                return self._send(srv.prompt(args, existing=path == "/api/run"))
            if path == "/api/control":
                return self._send(srv.control_task(args))
            if path == "/api/purge":
                return self._send(srv.purge_tasks(args))
            if path == "/api/steer":
                return self._send(srv.steer_task(args))
            if path == "/api/step" and args.get("action") == "finish":
                data = validate(TOOL_PREFIX+"step", args)
                task = srv.task(data["id"])
                if task.get("delivery") and re.fullmatch(r"sha256:[0-9a-f]{64}",task.get("artifact","")):
                    submitted = task["events"][task["delivery"]-1]
                    if submitted["agent"] == "Local" and re.fullmatch(r"run-[0-9a-f]{16}",submitted["ref"]):
                        require(task.get("deliveryResult"), "交付文件已更改或缺失，请核对原文件或退回重做。")
            if path == "/api/archive":
                if set(args) != {"id", "restore"} or type(args["id"]) is not int:
                    raise ValueError("请指定归档操作和任务编号")
                return self._send(srv.board.archive(args["id"], restore=args["restore"]))
            return self._send(srv.board.invoke(TOOL_PREFIX+path[5:], args))
        return self._send({"error": "没有这个接口"}, 404)

    def do_GET(self):
        try:
            self._route()
        except (ConnectionError, TimeoutError):
            pass
        except PurgedRequest as exc:
            self._send({"error": str(exc)}, 410)
        except CallLimitError as exc:
            self._send({"error": str(exc), "minimumCalls": exc.minimum}, 400)
        except (ValueError, RecursionError) as exc:
            self._send({"error": str(exc)}, 409 if "版本已变" in str(exc) else 400)
        except (sqlite3.Error, OSError):
            self._send({"error": "暂时无法读取或写入任务库，请检查权限并重试"}, 503)

    do_POST = do_GET


@contextlib.contextmanager
def _lock(path):
    # OS lock, released even if the service exits abruptly.
    import errno
    with path.open("a+b") as lock:
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EAGAIN):
                raise
            yield False
        else:
            yield True


def _probe(state, stop=False):
    # Only contact the loopback port of a matching live instance. Never kill by PID.
    conn = http.client.HTTPConnection("127.0.0.1", state["port"], timeout=1)
    try:
        if stop:
            conn.request("POST", "/api/stop", headers={"Authorization": "Bearer "+state["control"]})
        else:
            conn.request("GET", "/health")
        response = conn.getresponse()
        data = json.loads(response.read(1024))
        return response.status == 200 and (data.get("running") is False if stop else
                                           data.get("instance") == state["instance"])
    except (OSError, http.client.HTTPException, ValueError, AttributeError):
        return False
    finally:
        conn.close()


def _public(state, started=False):
    return dict(running=True, pid=state["pid"], project=state["project"], started=started, root_key=state.get("root_key"),
                instance=state["instance"], url=f"http://127.0.0.1:{state['port']}/#token={state['token']}")


def _active(path):
    if not path.is_file():
        return None
    try:
        state = json.loads(path.read_bytes())
        if _probe(state):
            return state
    except (FileNotFoundError, KeyError, ValueError, TypeError):
        pass
    return None


def _run(project, board, port, statefile, asset, key):
    # 单文件演练和控制台共用同一套内嵌图标，不依赖外部字体或图片。
    marker = "<!-- role-marks -->"
    rehearsal = asset("万籁有声.html")
    _, symbols, _ = rehearsal.split(marker)
    _, appearance, _ = rehearsal.split("<!-- appearance -->")
    _, picker, _ = rehearsal.split("<!-- appearance-picker -->")
    styles, init = appearance.split('<script id="appearance-init">')
    # Keep the console's same-origin script policy and apply the saved palette before first paint.
    init = init.split("</script>")[0]
    _, routing, _ = rehearsal.split("// automatic-routing")
    script = asset("agent_ensemble/topology.js") + "\n" + asset("agent_ensemble/console.js").replace("// automatic-routing", routing)
    page = asset("agent_ensemble/console.html").replace(marker, symbols)
    page = page.replace("<!-- appearance -->", styles+'<script src="/appearance.js"></script>')
    page = page.replace("<!-- appearance-picker -->", picker)
    files = {"/": ("text/html", page.encode()),
             "/appearance.js": ("text/javascript", init.encode()),
             "/console.js": ("text/javascript", script.encode()),
             "/icon.svg": ("image/svg+xml", asset("万籁有声.svg").encode())}
    with _lock(statefile.with_suffix(".lock")) as acquired:
        if not acquired:
            raise ValueError("该项目已有后台进程，请用 status 查看")
        with ConsoleHTTP(project, board, port, files) as server:
            if server.root_key != key:
                raise ValueError("项目目录已变化")
            state = dict(project=str(project), root_key=key, prompt=PROMPT_CAPABILITY, pid=os.getpid(), port=server.server_port,
                         token=server.token, control=server.control, instance=server.instance)
            with tempfile.NamedTemporaryFile(dir=statefile.parent, delete=False) as f:
                f.write(_encode(state))
            os.replace(f.name, statefile)
            try:
                for sig in (signal.SIGINT, signal.SIGTERM):
                    signal.signal(sig, lambda *_: server.stopping.set())
                print(json.dumps(_public(state, True), ensure_ascii=False), flush=True)
                server.timeout = .2
                while not server.stopping.is_set():
                    server.handle_request()
            finally:
                server.stopping.set()
                server.stop_jobs()
                statefile.unlink(missing_ok=True)


def service(args, project, board, entry, asset):
    path = control_path(project).with_suffix(".service.json")
    if args.cmd in ("start", "serve"):
        key = root_key(project, getattr(args, "root_key", None))
        if not 0 <= args.port <= 65535:
            raise ValueError("端口必须在 0 到 65535 之间")
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if args.cmd == "serve":
        return _run(project, board, args.port, path, asset, key)
    state = _active(path)
    stopped = dict(running=False, project=str(project))
    if args.cmd == "stop":
        # /health 可能先于执行线程停止响应。服务锁直到任务收尾和套接字关闭后才会释放。
        lock = path.with_suffix(".lock")
        target, sent = args.instance, False
        deadline = time.monotonic()+10
        while True:
            if state:
                if target and target != state["instance"]:
                    raise ValueError("后台实例已变更，未执行停止")
                target = state["instance"]
                sent = _probe(state, stop=True)
            if not lock.exists():
                require(not state or sent, "服务未确认停止")
                return stopped
            with _lock(lock) as released:
                if released:
                    return stopped
            if time.monotonic() >= deadline:
                raise ValueError("后台仍忙，未确认停止，请稍后重试")
            time.sleep(.05)
            # 只向匹配的实例发停服请求。若新后台已取得同一把锁，旧实例一定已完成清理。
            if sent:
                with contextlib.suppress(FileNotFoundError, ValueError, KeyError, TypeError):
                    if json.loads(path.read_bytes())["instance"] != target:
                        return stopped
                state = None
            else:
                state = _active(path)
    if state:
        if args.cmd == "start" and state.get("root_key") != key:
            raise ValueError("目录已变化或后台版本过旧，请先停止旧服务并重新选择目录")
        if args.cmd == "start" and state.get("prompt") != PROMPT_CAPABILITY:
            raise ValueError("此项目正在使用旧后台。请先确认没有进行中的任务，在旧客户端点「停止服务」，再用新应用打开同一目录。已保存的任务记录会保留。")
        if args.cmd == "start" and args.port and args.port != state["port"]:
            raise ValueError("项目已在其他端口运行，请先停止")
        return _public(state)
    if args.cmd == "status":
        return stopped
    options = (dict(creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS)
               if os.name == "nt" else dict(start_new_session=True))
    # Do not keep the parent's CLI, plugin or desktop pipes open after detaching.
    with tempfile.TemporaryFile(dir=project_dir(project)) as errors:
        child = subprocess.Popen([sys.executable, "-B", str(entry), "--project", str(project),
                                  "serve", "--port", str(args.port), "--root-key", key], stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=errors, **options)
        for _ in range(160):
            state = _active(path)
            if state:
                if state.get("root_key") != key or state.get("prompt") != PROMPT_CAPABILITY:
                    raise ValueError("项目目录身份不一致或后台过旧，请先停止旧服务后再打开")
                return _public(state, state["pid"] == child.pid)
            if child.poll() is not None:
                errors.seek(0)
                error = errors.read(2048).decode(errors="replace").strip()
                if "已有后台" not in error:
                    raise ValueError(error or "无法启动后台")
            time.sleep(.05)
        if child.poll() is None:
            child.terminate()
        raise ValueError("后台启动超时")
