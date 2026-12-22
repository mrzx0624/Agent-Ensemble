"""Project-scoped loopback service for 万籁有声 · Agent Ensemble."""
import contextlib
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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from workflow import TOOL_PREFIX, display_events, read, summary, visible_tasks
from progress import resume_info
from projects import root_key


def diagnostics(project, store, agents):
    """按需检查当前进程的环境，不启动客户端，不回传路径、密钥或登录信息。"""
    from workspace import baseline
    problem = baseline(project, store)
    codex, dsh = bool(agents.get("codex")), bool(agents.get("dsh"))
    codex_key = "codex" in agents and bool(os.environ.get("CODEX_API_KEY") or os.environ.get("OPENAI_API_KEY"))
    key = "dsh" in agents and bool(os.environ.get("DEEPSEEK_API_KEY", "").strip())
    checks = [
        dict(id="project", label="项目基线", ok=problem is None,
             message=problem or "Git 根目录干净，未发现受限文件"),
        dict(id="codex", label="Codex", ok=codex and codex_key,
             message="未找到 Codex，请检查安装位置或 PATH" if not codex else
                     "隔离执行需在终端配置 CODEX_API_KEY 或 OPENAI_API_KEY，不读取桌面登录" if not codex_key else
                     "已找到客户端和环境变量，密钥有效性未验证"),
        dict(id="dsh", label="DSH", ok=dsh and key,
             message="未找到 DSH，请检查安装位置或 PATH" if not dsh else
                     "请在启动环境中设置 DEEPSEEK_API_KEY" if not key else
                     "已找到客户端和环境变量，密钥有效性未验证")
    ]
    return dict(checks=[c for c in checks if c["id"] == "project" or c["id"] in agents])


def _encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def _attention(t, db, waiting=False):
    """仅提示，不改变工作状态。普通留言不能遮掉中断或停写提示。"""
    state = t["state"]
    if state == "done":
        return {}
    events = t["events"]
    last = next(e for e in reversed(events) if e["action"] != "note" or e.get("contributor") or
                (e["agent"] == "Local" and e["ref"].startswith("run-") and e["role"] in ("提醒", "调度")))
    reason = {"stopping":"stop", "hold":"inspect", "review":"review", "audit":"audit", "accept":"finish"}.get(state)
    if waiting and state == "ready":
        reason = "dependency"
    elif state == "active" and last["role"] == "提醒":
        reason = "stall"
    elif state in ("ready", "review") and (last["action"] == "release" or last["note"].startswith("运行停止")):
        reason = "resume" if resume_info(db, t) else "handoff"
    elif state == "ready":
        reason = "redo" if t["returns"] else "claim"
    if not reason:
        return {}
    return dict(attention=reason, attention_seq=last["seq"], since=last["at"])


def _snapshot(board, task_id=None):
    """Read summaries or one timeline, never the entire history of every task."""
    if not board.path.exists():
        if task_id is not None:
            raise ValueError("任务不存在")
        return []
    with contextlib.closing(sqlite3.connect(board.path.absolute().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        if task_id is not None:
            t = read(db, task_id)
            return dict(summary(t, db, detail=True), **resume_info(db, t), check=t["check"], lead=t["lead"], events=list(display_events(t)),
                        upstream=t["upstream"])
        result = []
        for (data,) in visible_tasks(db, newest=True):
            task = json.loads(data)
            last = next(display_events(task, len(task["events"])-1))
            row = summary(task, db)
            result.append(dict(row, lead=task["lead"], updated=last["at"],
                               actor=last["agent"], role=last["role"], **_attention(task, db, row.get("waiting_for"))))
        return result


def _version(path):
    try:
        stat = path.stat()
        return f"{stat.st_ino}-{stat.st_mtime_ns}-{stat.st_size}"
    except FileNotFoundError:
        return "empty"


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
        super().__init__(("127.0.0.1", port), Request)
        self.host = "127.0.0.1:"+str(self.server_port)

    def get_request(self):
        sock, address = super().get_request()
        sock.settimeout(8)
        return sock, address

    def summaries(self):
        # 同一项目的多个窗口会同时响应一次推送，只保留最新一份列表，不缓存详情与权限。
        with self.snapshot_lock:
            version = _version(self.board.path)
            if self.snapshot is None or version != self.snapshot[0] or time.monotonic() >= self.snapshot[1]:
                self.snapshot = version, time.monotonic()+2, _snapshot(self.board)
            return self.snapshot[2]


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
                version = _version(srv.board.path)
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
            return self._send(dict(Practice(srv.board.path).summary(), queue=snapshot(srv.board.path)))
        if get and path == "/api/archive":
            return self._send(srv.board.archive())
        if get and path == "/api/benchmark":
            from benchmark import compare
            return self._send(compare(srv.board))
        if get and path in ("/api/doctor", "/api/doctor/codex", "/api/doctor/dsh"):
            import adapters
            selected = path.rsplit("/", 1)[-1] if path != "/api/doctor" else None
            return self._send(diagnostics(srv.project, srv.board.path, adapters.doctor(selected)))
        if get and path == "/api/state":
            return self._send(dict(project=str(srv.project), rootKey=srv.root_key, entry=srv.entry, instance=srv.instance,
                                   storeDir=str(srv.board.path.parent.resolve()),
                                   tasks=srv.summaries()))
        if get and path.startswith("/api/tasks/"):
            arg = path[len("/api/tasks/"):]
            if arg.isascii() and arg.isdigit() and len(arg) <= 18:
                return self._send(_snapshot(srv.board, int(arg)))
        if get and path.startswith("/api/export/"):
            arg = path[len("/api/export/"):]
            if arg.isascii() and arg.isdigit() and len(arg) <= 18:
                return self._send(srv.board.export(int(arg)))
        if not get and path in ("/api/create", "/api/step", "/api/archive"):
            if self.headers.get_content_type() != "application/json":
                return self._send({"error": "请求需为 JSON"}, 415)
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 32768 or self.headers.get("Transfer-Encoding"):
                return self._send({"error": "请求大小无效"}, 413)
            args = json.loads(self.rfile.read(size))
            if not isinstance(args, dict):
                raise ValueError("请求需为对象")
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
    _, routing, _ = rehearsal.split("// automatic-routing")
    script = asset("agent_ensemble/console.js").replace("// automatic-routing", routing)
    page = asset("agent_ensemble/console.html").replace(marker, symbols)
    files = {"/": ("text/html", page.encode()),
             "/console.js": ("text/javascript", script.encode()),
             "/icon.svg": ("image/svg+xml", asset("万籁有声.svg").encode())}
    with _lock(statefile.with_suffix(".lock")) as acquired:
        if not acquired:
            raise ValueError("该项目已有后台进程，请用 status 查看")
        with ConsoleHTTP(project, board, port, files) as server:
            if server.root_key != key:
                raise ValueError("项目目录已变化")
            state = dict(project=str(project), root_key=key, pid=os.getpid(), port=server.server_port,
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
                statefile.unlink(missing_ok=True)


def service(args, project, board, entry, asset):
    path = board.path.with_suffix(".service.json")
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
        if not state:
            return stopped
        if args.instance and args.instance != state["instance"]:
            raise ValueError("后台实例已变更，未执行停止")
        if not _probe(state, stop=True):
            raise ValueError("服务未确认停止")
        for _ in range(50):
            if not path.exists() or not _active(path):
                return stopped
            time.sleep(.05)
        raise ValueError("后台仍忙，请稍后查看 status")
    if state:
        if args.cmd == "start" and state.get("root_key") != key:
            raise ValueError("目录已变化或后台版本过旧，请先停止旧服务并重新选择目录")
        if args.cmd == "start" and args.port and args.port != state["port"]:
            raise ValueError("项目已在其他端口运行，请先停止")
        return _public(state)
    if args.cmd == "status":
        return stopped
    options = (dict(creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS)
               if os.name == "nt" else dict(start_new_session=True))
    # Do not keep the parent's CLI, plugin or desktop pipes open after detaching.
    with tempfile.TemporaryFile() as errors:
        child = subprocess.Popen([sys.executable, "-B", str(entry), "--project", str(project),
                                  "serve", "--port", str(args.port), "--root-key", key], stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=errors, **options)
        for _ in range(160):
            state = _active(path)
            if state:
                if state.get("root_key") != key:
                    raise ValueError("项目目录身份不一致")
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
