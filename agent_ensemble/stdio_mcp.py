"""同步 MCP stdio 服务。每行是一条 UTF-8 JSON-RPC 消息。"""

import hashlib
import json
import os
import sys
from contextlib import redirect_stdout
from pathlib import Path

from workflow import SERVER_ID, TITLE, TOOL_PREFIX
from progress import database_path, project_dir

_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")


def control_path(project):
    """仅供服务发现、跨项目排队和识别旧库使用，不存新任务。"""
    key = hashlib.sha256(os.fsencode(project)).hexdigest()[:24] + ".sqlite3"
    home = os.environ.get("AGENT_ENSEMBLE_HOME") or os.environ.get("WANLAI_HOME")
    if home:
        return Path(home).expanduser()/key
    state = Path.home()/".local/state"
    current, previous = state/SERVER_ID/key, state/"wanlai"/key
    # 沿用旧服务发现路径，便于用户先停止原后台。这里不读写旧任务库。
    return previous if not current.exists() and previous.is_file() else current


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("JSON 字段重复")
    return obj


def _error(request_id, code, message):
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def _call(invoke, name, args):
    try:
        with redirect_stdout(sys.stderr):
            payload = invoke(name, args)
        failed = False
    except ValueError as exc:
        payload, failed = {"error": str(exc)}, True
    text = _json(payload)
    text.encode("utf-8")
    return {"content": [{"type": "text", "text": text}], "isError": failed}


def serve_project(project, board, expected=None):
    from projects import root_key
    from workflow import TOOLS
    key = root_key(project, expected)

    def invoke(name, args):
        try:
            root_key(project, key)
        except (OSError, ValueError):
            raise ValueError("项目目录已失效或被替换，请重新核对绑定") from None
        return board.invoke(name, args)

    return serve(TOOLS, invoke)


def serve(tools, invoke):
    """读到 EOF 即退出。invoke(name, arguments) 校验工具参数，返回字典或抛出 ValueError。"""
    names = {tool["name"] for tool in tools}
    seen = set()
    version = None
    ready = False

    def handle(msg):
        nonlocal version, ready
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
            return _error(None, -32600, "无效的 JSON-RPC 请求")
        if "method" not in msg and ("result" in msg or "error" in msg):
            return None  # 服务端不主动发请求，无需回应客户端回包。
        method, rid, params = msg.get("method"), msg.get("id"), msg.get("params", {})
        if not isinstance(method, str) or not method or msg.keys() - {"jsonrpc", "id", "method", "params"}:
            return _error(None, -32600, "请求格式错误")
        valid = isinstance(params, dict) and isinstance(params.get("_meta", {}), dict)
        if "id" not in msg:
            if method == "notifications/initialized" and version and valid:
                ready = True
            return None  # 通知不产生响应，也绝不调用工具。
        if type(rid) not in (str, int):
            return _error(None, -32600, "请求 ID 必须是字符串或整数")
        if rid in seen:
            return _error(rid, -32600, "请求 ID 重复")
        if version:
            seen.add(rid)
        if not valid:
            return _error(rid, -32602, "params 和 _meta 必须是对象")

        if method == "ping":
            result = {}
        elif method == "initialize":
            if version:
                return _error(rid, -32600, "不能重复初始化")
            requested, info = params.get("protocolVersion"), params.get("clientInfo")
            if (not isinstance(requested, str) or not requested
                    or not isinstance(params.get("capabilities"), dict)
                    or not isinstance(info, dict)
                    or not all(isinstance(info.get(k), str) for k in ("name", "version"))):
                return _error(rid, -32602, "请提供 protocolVersion、capabilities 和 clientInfo")
            version = requested if requested in _VERSIONS else _VERSIONS[0]
            seen.add(rid)  # 握手前的协议探测不占用正式会话 ID。
            result = {
                "protocolVersion": version,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": SERVER_ID, "title": TITLE, "version": "3.0.1"},
            }
        elif method not in ("tools/list", "tools/call"):
            return _error(rid, -32601, "未知方法")
        elif not ready:
            return _error(rid, -32002, "请先完成初始化握手")
        elif method == "tools/list":
            if "cursor" in params:
                return _error(rid, -32602, "无效的分页游标")
            result = {"tools": tools}
        else:
            name, args = params.get("name"), params.get("arguments", {})
            # 接受旧客户端缓存的调用名，工具列表只公布当前三个名称。
            if isinstance(name, str) and name.startswith("wanlai_"):
                name = TOOL_PREFIX + name.removeprefix("wanlai_")
            if not isinstance(name, str) or name not in names:
                return _error(rid, -32602, "未知工具")
            if not isinstance(args, dict) or params.keys() - {"name", "arguments", "_meta"}:
                return _error(rid, -32602, "请把工具参数放在 arguments 对象中")
            try:
                result = _call(invoke, name, args)
            except Exception:
                return _error(rid, -32603, "工具执行异常")
        return {"jsonrpc": "2.0", "id": rid, "result": result}

    for line in sys.stdin.buffer:
        try:
            msg = json.loads(line.decode("utf-8"), object_pairs_hook=_object)
            _json(msg).encode("utf-8")  # 在执行前拒绝非有限数字、孤立代理码位。
        except (ValueError, RecursionError):
            response = _error(None, -32700, "无效的 UTF-8 JSON")
        else:
            if version == "2025-03-26" and isinstance(msg, list) and msg:
                response = list(filter(None, map(handle, msg)))
            else:
                response = handle(msg)
        if response:
            sys.stdout.buffer.write((_json(response) + "\n").encode("utf-8"))
            sys.stdout.buffer.flush()


if __name__ == "__main__":
    import argparse
    from projects import canonical
    from workflow import Board

    parser = argparse.ArgumentParser(description=f"{TITLE} · MCP 轻量版，仅提供本机协作工具")
    parser.add_argument("--project", type=Path, default=Path.cwd())
    parser.add_argument("command", choices=["mcp"])
    parser.add_argument("--root-key")
    args = parser.parse_args()
    try:
        project = canonical(args.project.expanduser())
        serve_project(project, Board(database_path(project)), args.root_key)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
