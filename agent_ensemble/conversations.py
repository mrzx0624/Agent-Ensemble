"""角色会话的本机可见记录。不把工作进度当作交付，也不改变任务的 rev。"""
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time

from workflow import display_events, has_table


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _registered(home, index, ref):
    """只核对本轮 UUID 与文件的对应关系，不读其他会话或自行登记历史。"""
    if not re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}",ref):
        return False
    try:
        file = next((home/"sessions").glob("*/*/*/*-"+ref+".jsonl"),None)
        if not file or file.resolve() != file or not file.is_file():
            return False
        for path in index.glob("state_*.sqlite"):
            if not re.fullmatch(r"state_\d+\.sqlite",path.name) or path.is_symlink() or not path.is_file():
                continue
            try:
                with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=.05)) as db:
                    db.execute("PRAGMA trusted_schema=OFF")
                    if db.execute("SELECT 1 FROM threads WHERE id=? AND rollout_path=?",(ref,str(file))).fetchone():
                        return True
            except sqlite3.Error:
                continue
    except (OSError, RuntimeError):
        pass
    return False


def _visible(text, limit=8192):
    # 仅对白名单中的公开文本做额外遮盖。原始命令、参数、工具输出、推理与 stderr 均不采集。
    if not isinstance(text, str):
        return ""
    text = text.replace("\0","").encode("utf-8","replace").decode().strip()
    text = re.sub(r"(?i)(?<![a-z0-9_])(?:sk-[\w-]+|bearer\s+\S+|"
                  r"(?<!-)[a-z0-9_-]*(?:api[_-]?key|token|password|secret)\s*[\x22']?\s*[:=]\s*\S+)",
                  "[已遮盖]", text)
    return text if len(text) <= limit else text[:limit]+"…（已截断）"


def history(db, task):
    if not has_table(db,"role_sessions"):
        return []
    rows = db.execute("SELECT data,pid FROM role_sessions WHERE task=? ORDER BY rowid DESC LIMIT 32", (task["id"],))
    result = []
    for data, pid in rows:
        item = json.loads(data)
        if item["status"] in ("starting","running") and pid != os.getpid():
            try:
                os.kill(pid,0)
            except OSError:
                item["status"] = "interrupted"
                item.pop("reconnecting",None)
                for event in item["events"]:
                    if event.get("partial"):
                        event["interrupted"] = True
        result.append(item)
    result.reverse()
    # 并行步骤可能倒序完成。开发署名按首次启动的步骤分配，接续调用仍由同一角色处理。
    # 只同步本次展示的交接署名，原始客户端、会话 ID 和证据均不改动。
    names = {(e["agent"].casefold(),e["ref"]):e["role"] for e in task["events"]}
    coding = {}
    def display_ref(row):
        if row["role"] == "开发" and row.get("step"):
            return "step-"+str(row["step"])
        return row["ref"] or row["id"]
    visible = display_events(dict(events=[dict(row, ref=display_ref(row)) for row in result]))
    for row, display in zip(result,visible):
        actor = (row["agent"],row["ref"])
        if row["role"] == "开发" and row.get("step"):
            row["role_label"] = display["role"]
            if row["ref"]:
                coding[actor] = display["role"]
        else:
            row["role_label"] = names.get(actor,display["role"])
    for event in task["events"]:
        key = (event["agent"].casefold(),event["ref"])
        if key in coding and event["role"].endswith("开发"):
            event["role"] = coding[key]
    return result


def delivery(db_path, task):
    """只读本机刚性命名的交付副本，须匹配提交事件和完整摘要，不解析留言中的路径。"""
    seq, digest = task.get("delivery"), task["artifact"]
    if not seq or not re.fullmatch("sha256:[0-9a-f]{64}",digest):
        return
    event = task["events"][seq-1]
    folder = db_path.with_suffix(".runs")/str(task["id"])
    if (event["action"] != "submit" or event["agent"] != "Local" or not re.fullmatch("run-[0-9a-f]{16}",event["ref"])
            or folder.is_symlink() or folder.parent.is_symlink()):
        return
    for suffix, kind in ((".md","report"),(".patch","patch")):
        path = folder/(event["ref"]+"-"+digest[7:23]+suffix)
        try:
            if not path.is_file() or path.is_symlink() or path.stat().st_nlink != 1:
                continue
            with path.open("rb") as stream:
                content = stream.read(5*1024*1024+1)
            if "sha256:"+hashlib.sha256(content).hexdigest() == digest:
                text = content.decode("utf-8","replace")
                return dict(kind=kind,text=_visible(text,64000),truncated=len(text)>64000)
        except OSError:
            continue


class Conversation:
    def __init__(self, path, task, role, agent, goal, step, prior, inference, *, defer=False):
        self.path, self.task, self.home, self.index = path, task, None, None
        self.next_check = 0
        self.last_write, self.dirty = 0, True
        self.drafts = {}
        self.last_reply = (None,None)
        self.data = dict(id=secrets.token_hex(12), role=role, agent=agent, goal=_visible(goal,1500),
                         step=step or None, prior=prior, ref="", native=False, started=_now(), events=[],
                         status="starting", model=inference.get("model",""), effort=inference.get("effort",""))
        if not defer:
            self.flush(force=True)

    def flush(self, *, force=False):
        if self.home and not self.data["native"] and self.data["ref"] and (force or time.monotonic() >= self.next_check):
            self.next_check = time.monotonic()+1
            # 原生索引可能稍晚于最后一条事件提交。只在退出时短暂复查。
            for delay in ((0,.08,.2) if force else (0,)):
                if delay:
                    time.sleep(delay)
                if _registered(self.home, self.index, self.data["ref"]):
                    self.data["native"] = self.dirty = True
                    break
        if not self.task or not self.dirty or not force and time.monotonic()-self.last_write < .25:
            return
        self.last_write = time.monotonic()
        self.data["updated"] = _now()
        try:
            with closing(sqlite3.connect(self.path.absolute().as_uri()+"?mode=rw",uri=True,
                                         timeout=1 if force else .06)) as db, db:
                db.execute("""CREATE TABLE IF NOT EXISTS role_sessions(
                    task INTEGER, id TEXT, data TEXT, pid INTEGER, PRIMARY KEY(task,id))""")
                db.execute("""INSERT INTO role_sessions VALUES(?,?,?,?) ON CONFLICT(task,id)
                              DO UPDATE SET data=excluded.data""",
                           (self.task,self.data["id"],json.dumps(self.data,ensure_ascii=False),os.getpid()))
                self.dirty = False
        except (OSError,sqlite3.Error,UnicodeError):
            pass  # 进度写入失败不能重跑模型或中断交付。

    def _trim(self):
        events = self.data["events"]
        while len(events)>48 or sum(len(e["text"]) for e in events)>24000:
            old = events.pop(0)
            self.data["truncated"] = True
            if old.get("partial"):
                self.drafts = {k:v for k,v in self.drafts.items() if v[0] is not old}

    def add(self, kind, text):
        text = _visible(text)
        if not text:
            return
        events = self.data["events"]
        if events and (kind,text) == (events[-1]["kind"],events[-1]["text"]):
            return
        events.append(dict(at=_now(),kind=kind,text=text))
        self._trim()
        self.dirty = True

    def _message(self, item, complete):
        # updated.text 是本条消息的完整快照。只有明确标注的 delta 才拼接，且拼接后重新遮盖。
        key = item.get("id","")
        if (not self.data["ref"] or not isinstance(key,str) or len(key)>160 or item.get("truncated")
                or item.get("role") not in (None,"assistant") or item.get("phase") not in (None,"commentary","final_answer")):
            return
        if key and not complete and self.last_reply[0]==key:
            return
        row, previous = self.drafts.get(key,(None,""))
        text = item.get("text")
        if not complete and text is None and isinstance(item.get("delta"),str):
            if len(previous)>8192:
                return
            text = previous+item["delta"]
        visible = _visible(text)
        if not visible:
            return
        if not row:
            if complete and self.last_reply==(key,visible):
                return
            row = dict(at=_now(),kind="message")
            self.data["events"].append(row)
        row["text"] = visible
        if item.get("phase")=="commentary":
            row["commentary"] = True
        elif complete:
            row.pop("commentary",None)
        if complete:
            self.drafts.pop(key,None)
            row.pop("partial",None)
            self.last_reply = (key,visible)
        else:
            row["partial"] = True
            self.drafts[key] = (row,text[:8193])
        self._trim()
        self.dirty = True

    def _interrupt_drafts(self):
        for row, _ in self.drafts.values():
            row["interrupted"] = True
        self.drafts.clear()

    def identify(self, ref):
        if not self.data["ref"] and isinstance(ref,str) and re.fullmatch(r"[\w.:-]{1,160}",ref):
            self.data.update(ref=ref,status="running")
            self.dirty = True

    def feed(self, event):
        k = event.get("type")
        ref = self.data["ref"]
        field = "thread_id" if self.data["agent"]=="codex" else "sessionId"
        if event.get("truncated") or ref and event.get(field,ref)!=ref:
            return
        if self.data["agent"]=="codex":
            if k in ("turn.started","item.started","item.updated","item.completed") and self.data.pop("reconnecting",False):
                self.add("status","连接已恢复")
            if k=="thread.started":
                self.identify(event.get("thread_id"))
            elif k=="turn.started":
                self.add("status","已开始处理")
            elif k in ("item.started","item.updated","item.completed"):
                item = event.get("item")
                if not isinstance(item,dict):
                    return
                typ = item.get("type")
                if typ=="agent_message":
                    self._message(item,k=="item.completed")
                elif k!="item.updated" and typ in ("command_execution","file_change","mcp_tool_call","web_search"):
                    label = {"command_execution":"运行命令","file_change":"修改文件",
                             "mcp_tool_call":"调用工具","web_search":"检索资料"}[typ]
                    state = "进行中" if k=="item.started" else "结束"
                    if type(item.get("exit_code")) is int:
                        state = f"退出码 {item['exit_code']}"
                    elif item.get("status")=="failed":
                        state = "失败"
                    self.add("tool",label+" · "+state)
            elif k in ("error","turn.failed"):
                if reconnect(event):
                    self.data["reconnecting"] = True
                    self._interrupt_drafts()
                    self.last_reply = (None,None)
                self.add("error",diagnostic(event))
        elif self.data["agent"]=="dsh":
            if k=="session":
                self.identify(event.get("sessionId"))
            elif k=="text":
                self._message(event,"text" in event and not event.get("partial"))
            elif k=="final" and isinstance(event.get("reason"),dict) and event["reason"].get("kind")=="completed":
                self._message(event,True)
            elif k in ("tool_call","tool_result"):
                self.add("tool","调用工具" if k=="tool_call" else "工具已返回")
        self.flush()

    def finish(self, result, cancelled, reason):
        self.data.pop("reconnecting",None)
        self._interrupt_drafts()
        if result:
            self.identify(result.get("ref"))
            if _visible(result.get("text")) != self.last_reply[1]:
                self.add("message",result.get("text"))
            self.data.update({k:result[k] for k in ("actual_model","actual_effort","tokens") if k in result})
        if cancelled:
            self.add("status","已收到调整，将重新执行这一步" if self.data.get("redirected") else "本次会话已停止")
        elif reason and not result:
            self.add("error",reason)
        self.data["status"] = "cancelled" if cancelled else "completed" if result else "failed"
        self.dirty = True
        self.flush(force=True)


def reconnect(event):
    if event.get("type")=="error":
        return re.match(r"^reconnecting(?:\.{3}|…|(?=\s+\d+\s*/\s*\d+))\s*(?:([0-9]{1,3})\s*/\s*([0-9]{1,3})\b)?",
                        str(event.get("message","")),re.I)


def diagnostic(event, stopped=False):
    """只输出可操作的分类，不把客户端的原始报错带出执行环境。"""
    detail = event.get("error") or event
    msg = str(detail.get("message","") if isinstance(detail,dict) else detail).lower()
    if "reconnect" in msg:
        match = reconnect(event)
        if stopped or not match:
            return "连接中断，重连未完成"
        count = f"（{match[1]}/{match[2]}）" if match[1] else ""
        return "连接中断，Codex 正在重连"+count
    if any(term in msg for term in ("unauthorized","401","invalid_api_key","authentication")):
        return "认证失败，请重新登录或检查所选认证方式"
    if any(term in msg for term in ("rate limit","429","quota","usage limit")):
        return "客户端报告额度或速率限制，请稍后继续"
    if "model" in msg and any(term in msg for term in ("not found","unsupported","not supported","not available")):
        return "当前账号不支持所选模型，请检查 Codex 可用模型"
    if any(term in msg for term in ("stream","timeout","connect","network","dns")):
        return "模型连接或响应流中断，请检查网络后继续"
    return "客户端报告错误，尚未确认完整答复"
