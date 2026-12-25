"""角色会话的本机可见记录。不把工作进度当作交付，也不改变任务的 rev。"""
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import secrets
import sqlite3
import time

from progress import task_db, check_store, task_removed
from workflow import DEVELOPMENT_LABELS, RoleNames, has_table, role_label


CODEX_TOOLS = {"command_execution":"运行命令","file_change":"修改文件",
               "mcp_tool_call":"调用工具","web_search":"检索资料"}
EXTERNAL_SESSION = re.compile(r"[-A-Za-z0-9_.@+~]{1,180}")
_NATIVE_SESSION = re.compile(r"[\w.:-]{1,160}")


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def incomplete(event):
    return event.get("partial") or event.get("truncated")


_FIELD = re.compile(r"[a-z0-9_-]*(?:api[ _-]?key|token|password|secret)",re.I)
_SENSITIVE = re.compile(
    # 只保留明确标注的用量。裸 token、等号赋值和同句其他凭据仍需遮盖。
    r"(?P<usage>(?:消耗了?|耗费|已用|用量|预算|剩余|累计|\b(?:used|remaining|consumed)\b)"
    r"\s*token\s*[:：]\s*[0-9]{1,10})(?=$|[\s，。；！？,;!?])|"
    r"(?<![a-z0-9_])(?:sk-[\w-]+|(?:bearer\s+|(?<!-)"+_FIELD.pattern+r"""["']?\s*[:=：]\s*)"""
    # 逐字输出时，带空格的值可能尚未闭合，JSON 草稿还可能有转义引号。
    r"""(?:\\["'][^\n]*|"(?:\\.|[^"\\])*"?|'(?:\\.|[^'\\])*'?|“[^”]*”?|‘[^’]*’?|\S+))""",re.I)


def _mask(value):
    if isinstance(value,str):
        return _SENSITIVE.sub(lambda match: match["usage"] or "[已遮盖]",value)
    if isinstance(value,list):
        return [_mask(item) for item in value]
    if isinstance(value,dict):
        return {_mask(k):"[已遮盖]" if _FIELD.fullmatch(k.strip()) else _mask(v) for k,v in value.items()}
    return value


def _visible(text, limit=8192):
    # 仅对白名单中的公开文本做额外遮盖。原始命令、参数、工具输出、推理与 stderr 均不采集。
    if not isinstance(text, str):
        return ""
    text = text.replace("\0","").encode("utf-8","replace").decode().strip()
    if re.search(r"sk-|bearer|api[ _-]?key|token|password|secret|\\u",text,re.I):
        # 完整的协作消息逐字段处理，避免正则吞掉结尾引号或其他字段。
        try:
            value = json.loads(text) if text.startswith(("{","[")) else text
            masked = _mask(value)
            if masked != value:
                text = masked if isinstance(masked,str) else json.dumps(masked,ensure_ascii=False,separators=(",",":"))
                text = text.encode("utf-8","replace").decode()
        except (ValueError,RecursionError):
            text = _mask(text)
    return text if limit is None or len(text) <= limit else text[:limit]+"…（已截断）"


def excerpt(text, limit, *, focus=None):
    """先遮盖再节选，避免从敏感值中间切开。沿用工作流的 UTF-16 长度限制。"""
    text = _visible(text, None)
    raw = text.encode("utf-16-le")
    if len(raw) <= limit*2:
        return text
    marker = "…（中间已省略）…"
    available = limit - len(marker)
    if available < 2:
        return marker[:limit]
    head = available * 3 // 5
    tail = available - head
    parts = (raw[:head*2], raw[-tail*2:])
    # 返工时为定位到的文件及相邻诊断预留一段。按遮盖后的文本定位，不增加总长度。
    # 文件可能先出现在概述里，优先保留带有行号的实际诊断。
    def diagnostic_rank(found):
        after = text[found.end():found.end()+48]
        if re.match(r"(?:[:：]\d+|#L\d+|[（(]\d+|\s*第\s*\d+\s*行)", after):
            return 2
        return int(bool(re.search(r"错误|失败|异常|有误|error|failed", after.split("\n",1)[0], re.I)))
    match = max(focus.finditer(text), key=diagnostic_rank, default=None) if focus else None
    if match and available > len(marker)+8:
        offset = len(text[:match.start()].encode("utf-16-le")) // 2
        units = len(raw) // 2
        if offset+min(len(match[0])+48, head//2) > head and offset < units-tail:
            edge = (available-len(marker)) // 4
            window = available-len(marker)-2*edge
            start = max(edge, min(offset-window//5, units-edge-window))
            parts = (raw[:edge*2], raw[start*2:(start+window)*2], raw[-edge*2:])
    return marker.join(p.decode("utf-16-le", "ignore") for p in parts)


def _review_message(row, record):
    """只修正公开回放。会话完成不代表其中的复核意见已获采纳。"""
    if not record or row["role"] not in ("评审","互测") or row["status"] != "completed":
        return
    message = next((e for e in reversed(row["events"]) if e["kind"] == "message"
                    and not (e.get("partial") or e.get("interrupted") or e.get("commentary"))), None)
    if not message:
        return
    verdict = record.get("cross_verdict") or {"approve":"pass","reject":"reject"}.get(record["action"])
    if not verdict:
        message["review_issue"] = _visible(record["note"],400)
    if message["text"].endswith("…（已截断）"):
        if not verdict:
            message["text"] = "原始答复过长，仅保留了部分内容。"
            return
        # 截断的 JSON 不能可靠解析。直接引用本次复核已登记的证据，保留末项观测。
        label = "复核通过" if verdict == "pass" else "建议退回"
        detail = _visible(record.get("review_detail") or record["note"], None)
        if verdict == "pass" and len(detail.encode("utf-16-le")) > 16000:
            # 每项分配独立篇幅，避免较长的方法把中间步骤挤出摘要。
            rows = re.split(r"\n(?=(?:步骤 )?[0-9]+\. )", detail)
            if 1 < len(rows) <= 64:
                detail = "\n".join(excerpt(s,8000//len(rows)-1) for s in rows)
        message["text"] = label + " · 证据摘要（详见交接记录）\n" + excerpt(detail,8000)


def history(db, task, *, before=None, names=None):
    """项目详情只携带最近一页，翻页按本任务内的会话 ID 定位，不使用可移动的偏移量。"""
    size = 32
    ident = task["id"]
    task["conversationCount"] = 0
    task["hasEarlier"] = False
    if not has_table(db,"role_sessions"):
        if before is not None:
            raise ValueError("会话已失效，请重新打开任务")
        return []
    params = [ident]
    query = "SELECT rowid,data,pid FROM role_sessions WHERE task=?"
    if before is not None:
        cursor = db.execute("SELECT rowid FROM role_sessions WHERE task=? AND id=?", (ident,before)).fetchone()
        if not cursor:
            raise ValueError("会话已失效，请重新打开任务")
        query += " AND rowid<?"
        params.append(cursor[0])
    rows = db.execute(query+" ORDER BY rowid DESC LIMIT ?", (*params,size+1)).fetchall()
    task["hasEarlier"] = len(rows)>size
    task["conversationCount"] = (db.execute("SELECT count(*) FROM role_sessions WHERE task=?", (ident,)).fetchone()[0]
                                 if task["hasEarlier"] or before is not None else len(rows))
    result = []
    for _, data, pid in reversed(rows[:size]):
        item = json.loads(data)
        # 旧记录可能指向仅在临时沙箱存在的权限配置。回看只用本地公开记录。
        item["native"] = False
        item["goal"] = _visible(item.get("goal"),1500)
        if "module" in item:
            item["module"] = _visible(item["module"],32)
        for event in item["events"]:
            event["text"] = _visible(event.get("text"))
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
    if names is None:
        names = RoleNames()
        for event in task["events"]:
            names.register(event)
    # 只对没有分工快照的旧任务按首次启动顺序校正交接。新任务沿用工作流的署名。
    legacy = not names.team
    if legacy:
        names = RoleNames()

    # 一个会话可能有多类交接，不能用最后一条自定义留言给全部记录改名。
    def actor(item):
        return item["agent"].casefold(), (item["ref"] or "").casefold()

    labels, planning, reviews = {}, {}, {}
    planner, architect = role_label("规划"), role_label("架构")
    for event in task["events"]:
        key = actor(event)
        labels.setdefault(key, set()).add(event["role"])
        if key[1] and "inference" in event and (event.get("action") in ("approve","reject")
                or event.get("cross_verdict")
                or event.get("action") == "note" and event.get("note","").startswith("复核记录无效")):
            reviews[key] = event
        # 执行器在跨模块规划完成后登记为架构。优先使用内部执行记录，旧任务取最早的对应交接。
        if event["role"] in (planner, architect):
            internal = "inference" in event or "planned_level" in event
            planning.setdefault((key, internal), event["role"])
    developers = set(DEVELOPMENT_LABELS) | {"开发"}
    coding = {}

    def sessions():
        if not legacy or not task["hasEarlier"]:
            yield from result
            return
        # 详情页还要校正早期交接的署名，即使最近一页只剩评审。翻页只返回会话。
        timeline = before is None and any(e["role"] in developers for e in task["events"])
        if timeline or any(role_label(row["role"]) == "开发" for row in result):
            earlier = db.execute("SELECT data FROM role_sessions WHERE task=? AND rowid<? ORDER BY rowid",
                                 (ident,rows[size-1][0]))
            for (data,) in earlier:
                row = json.loads(data)
                if role_label(row["role"]) == "开发":
                    yield row
        yield from result

    for row in sessions():
        key = actor(row)
        _review_message(row,reviews.get(key))
        recorded = labels.get(key, set())
        label = role_label(row["role"])
        if label == "开发":
            step = row.get("step")
            known = recorded & developers
            if not step and len(known) == 1:
                label = next(iter(known))
            else:
                label = names.developer((key[0], step or key[1] or row["id"]))
            if legacy and step and row["ref"] and len(known) == 1:
                coding.setdefault(key, set()).add(label)
        elif label == planner:
            label = planning.get((key, True)) or planning.get((key, False), label)
        elif label == "协作" and len(recorded) == 1:
            label = next(iter(recorded))
        row["role_label"] = label
    if coding:
        for event in task["events"]:
            matches = coding.get(actor(event))
            if matches and len(matches) == 1 and event["role"] in developers:
                event["role"] = next(iter(matches))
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
            if len(content)<=5*1024*1024 and "sha256:"+hashlib.sha256(content).hexdigest() == digest:
                text = content.decode("utf-8","replace")
                return dict(kind=kind,path=str(path.absolute()),text=_visible(text,64000),truncated=len(text)>64000)
        except OSError:
            continue


class Conversation:
    def __init__(self, path, task, role, agent, goal, step, prior, inference, *, module=None, defer=False):
        self.path, self.task = path, task
        self.last_write, self.dirty = 0, True
        self.drafts = {}
        self.last_key = self.last_reply = None
        self.data = dict(id=secrets.token_hex(12), role=role, agent=agent, goal=_visible(goal,1500),
                         step=step or None, prior=prior, ref="", native=False, started=_now(), events=[],
                         status="starting", model=inference.get("model",""), effort=inference.get("effort",""))
        # 当前分工会在步骤结束后清空。按会话保留当时的模块，跳过调度器的占位名。
        if module and module not in ("目标", f"步骤 {step}"):
            self.data["module"] = _visible(module,32)
        if not defer:
            self.flush(force=True)

    def flush(self, *, force=False):
        if not self.task or not self.dirty or not force and time.monotonic()-self.last_write < .25:
            return
        self.last_write = time.monotonic()
        self.data["updated"] = _now()
        try:
            with closing(task_db(check_store(self.path).absolute().as_uri()+"?mode=rw",uri=True,
                                         timeout=1 if force else .06)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                if task_removed(db, self.task):
                    return
                db.execute("""CREATE TABLE IF NOT EXISTS role_sessions(
                    task INTEGER, id TEXT, data TEXT, pid INTEGER, PRIMARY KEY(task,id))""")
                # 同一任务按隐式 rowid 排列，翻页时无需将所有会话正文另行排序。
                db.execute("CREATE INDEX IF NOT EXISTS role_sessions_by_task ON role_sessions(task)")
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
            if old is self.last_reply:
                self.last_key = self.last_reply = None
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
        if key and not complete and self.last_key==key:
            return
        # DSH 的 final 可能使用新的事件 ID，也可能没有 ID。仅接续唯一且相符的草稿。
        terminal = self.data["agent"]=="dsh" and item.get("type")=="final"
        text = item.get("text")
        if terminal and key not in self.drafts and len(self.drafts)==1 and isinstance(text,str):
            previous_key, (_, draft) = next(iter(self.drafts.items()))
            if text.startswith(draft):
                key = previous_key
        row, previous = self.drafts.get(key,(None,""))
        if not complete and text is None and isinstance(item.get("delta"),str):
            if len(previous)>8192:
                return
            text = previous+item["delta"]
        visible = _visible(text)
        if not visible:
            return
        if not row and complete and self.last_reply and visible==self.last_reply["text"] and (
                terminal or self.last_key==key or item.get("phase")=="final_answer"):
            row = self.last_reply
        if not row:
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
            self.last_key, self.last_reply = key,row
        else:
            row["partial"] = True
            self.drafts[key] = (row,text[:8193])
        self._trim()
        self.dirty = True

    def _interrupt_drafts(self, *, unconfirmed):
        for row, _ in self.drafts.values():
            row["interrupted"] = True
        self.drafts.clear()
        if unconfirmed:
            # item.completed 仅代表一条消息结束，断流时不能据此确认整轮答复。
            if self.last_reply and not self.last_reply.get("commentary"):
                self.last_reply["interrupted"] = True
            self.last_key = self.last_reply = None

    def identify(self, ref):
        pattern = EXTERNAL_SESSION if self.data["agent"] == "external" else _NATIVE_SESSION
        if not self.data["ref"] and isinstance(ref,str) and pattern.fullmatch(ref):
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
                    self._message(item,k=="item.completed" and not incomplete(event) and not incomplete(item))
                elif k!="item.updated" and typ in CODEX_TOOLS:
                    label = CODEX_TOOLS[typ]
                    state = "进行中" if k=="item.started" else "结束"
                    if type(item.get("exit_code")) is int:
                        state = f"退出码 {item['exit_code']}"
                    elif item.get("status")=="failed":
                        state = "失败"
                    self.add("tool",label+" · "+state)
            elif k in ("error","turn.failed"):
                if reconnect(event):
                    self.data["reconnecting"] = True
                    self._interrupt_drafts(unconfirmed=True)
                self.add("error",diagnostic(event))
        elif self.data["agent"]=="dsh":
            if k=="session":
                self.identify(event.get("sessionId"))
            elif k=="text":
                self._message(event,"text" in event and not event.get("partial"))
            elif (k=="final" and not incomplete(event) and event.get("phase") in (None,"final_answer")
                    and isinstance(event.get("reason"),dict) and event["reason"].get("kind")=="completed"):
                self._message(event,True)
            elif k in ("tool_call","tool_result"):
                self.add("tool","调用工具" if k=="tool_call" else "工具已返回")
        self.flush()

    def finish(self, result, cancelled, reason):
        self.data.pop("reconnecting",None)
        self._interrupt_drafts(unconfirmed=not result)
        if result:
            self.identify(result.get("ref"))
            if not self.last_reply or _visible(result.get("text")) != self.last_reply["text"]:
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


class ClientBlocked(ValueError):
    """同一客户端立即重发无法解决的认证、额度或模型问题。"""


def diagnostic(event, stopped=False):
    return str(client_error(event, stopped))


def client_error(event, stopped=False):
    """只输出可操作的分类，不把客户端的原始报错带出执行环境。"""
    error = event.get("error")
    detail = error if isinstance(error, dict) else {}
    msg = str(detail.get("message") or (error if isinstance(error, str) else event.get("message",""))).strip().lower()
    # 账户级阻塞会暂停整个客户端的派发。先看明确的状态码，避免把服务故障当成账号问题。
    codes = {str(obj.get(key, "")).strip().lower() for obj in (event,detail)
             for key in ("code","status","status_code","statusCode","type")}
    auth = "认证失败，请重新登录或检查所选认证方式"
    limit = "客户端报告额度或速率限制，请稍后继续"
    model = "当前账号不支持所选模型，请检查客户端可用模型"
    unavailable = "客户端服务暂时不可用，请稍后继续"
    if "401" in codes:
        return ClientBlocked(auth)
    if "429" in codes:
        return ClientBlocked(limit)
    if any(re.fullmatch(r"408|5\d\d", code) for code in codes) or codes & {
            "server_error","internal_server_error","service_unavailable","timeout"}:
        return ValueError(unavailable)
    if codes & {"invalid_api_key","unauthorized","authentication_error","authentication_failed"}:
        return ClientBlocked(auth)
    if codes & {"insufficient_quota","quota_exceeded","rate_limit","rate_limit_error","rate_limit_exceeded",
                "usage_limit_reached","usage_limit_exceeded"}:
        return ClientBlocked(limit)
    if codes & {"model_not_found","unsupported_model","model_not_supported"}:
        return ClientBlocked(model)
    # 旧客户端有时只有文本。裸数字可能是耗时或行号，服务名本身也不代表拒绝访问。
    match = re.search(r"\b(?:http(?:/\d(?:\.\d)?)?|status(?: code)?)[ :]+(401|429|408|5\d\d)\b", msg)
    status = match[1] if match else msg
    if status in ("401","429"):
        return ClientBlocked(auth if status=="401" else limit)
    if match:
        return ValueError(unavailable)
    if "reconnect" in msg:
        match = reconnect(event)
        if stopped or not match:
            return ValueError("连接中断，重连未完成")
        count = f"（{match[1]}/{match[2]}）" if match[1] else ""
        return ValueError("连接中断，Codex 正在重连"+count)
    msg = msg.replace("_"," ")
    if re.search(r"\b(?:unauthorized|invalid api key|authentication (?:failed|failure|required|error))\b", msg):
        return ClientBlocked(auth)
    if re.search(r"\b(?:too many requests|insufficient quota|exceeded (?:your )?(?:current )?quota|"
                 r"(?:rate limit|quota|usage limit)(?: (?:reached|exceeded|exhausted)|$)|hit your usage limit)\b", msg):
        return ClientBlocked(limit)
    if re.search(r"\b(?:unsupported model|model(?: ['`\"][\w.-]+['`\"])?(?: is)? "
                 r"(?:not found|not supported|does not exist|not available for (?:your|this) account))\b", msg):
        return ClientBlocked(model)
    if any(term in msg for term in ("stream","timeout","connect","network","dns")):
        return ValueError("模型连接或响应流中断，请检查网络后继续")
    return ValueError("客户端报告错误，尚未确认完整答复")
