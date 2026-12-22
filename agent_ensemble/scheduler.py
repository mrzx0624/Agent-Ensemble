"""同一任务库目录共用调用名额。只存短期排队凭据，不记录项目、会话或模型输入。"""
from contextlib import contextmanager, suppress
import math
import os
from pathlib import Path
import re
import secrets
import time

LIMIT = 3
PRIORITIES = ("urgent", "normal", "low")
_AGE_NS = 15_000_000_000
_TICKET = re.compile(r"([qr])\.(\d{1,20})\.(urgent|normal|low)\.[0-9a-f]{16}")


def _lock(fd):
    import fcntl
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


def _remaining(stop, deadline):
    if stop is not None and stop.is_set():
        raise ValueError("等待调用名额时已停止")
    left = deadline - time.monotonic()
    if left <= 0:
        raise ValueError("等待全局调度名额超时")
    return left


@contextmanager
def _guard(folder, stop, deadline):
    # 仅在读队列、入队和改为运行态时占用目录锁，不跨越模型调用。
    import fcntl
    while not _lock(folder):
        time.sleep(min(.01, _remaining(stop, deadline)))
    try:
        yield
    finally:
        fcntl.flock(folder, fcntl.LOCK_UN)


def _queue(folder, clean=False):
    running, waiting = 0, []
    for name in os.listdir(folder):
        m = _TICKET.fullmatch(name)
        if not m:
            continue
        try:
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
        except FileNotFoundError:
            continue  # 持有者刚刚退出
        try:
            # 独立打开同一文件，能上锁说明原进程已退出。无需 PID 探测或续租。
            if _lock(fd):
                if clean:
                    with suppress(FileNotFoundError):
                        os.unlink(name, dir_fd=folder)
                continue
        finally:
            os.close(fd)
        if m[1] == "r":
            running += 1
        else:
            waiting.append((int(m[2]), m[3], name))
    return running, waiting


def _rank(entry):
    # 同级先进先出。低优先级入队 30 秒后，新来的紧急请求也不能再插到它前面。
    stamp, priority, _ = entry
    return stamp + PRIORITIES.index(priority) * _AGE_NS, stamp


def snapshot(path):
    """只读聚合。by_priority 仅统计等待者；过期凭据在下次调度时清除。"""
    data = dict(limit=LIMIT, running=0, waiting=0, by_priority=dict.fromkeys(PRIORITIES, 0))
    if os.name != "posix":
        return data
    try:
        try:
            folder = os.open(Path(path).parent/".slots", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        except FileNotFoundError:
            return data
        try:
            with _guard(folder, None, time.monotonic()+1):
                data["running"], waiting = _queue(folder)
                data["waiting"] = len(waiting)
                for _, priority, _ in waiting:
                    data["by_priority"][priority] += 1
        finally:
            os.close(folder)
    except OSError as exc:
        raise ValueError("无法读取全局调度队列") from exc
    return data


@contextmanager
def slot(path, priority, stop, timeout):
    """等待并占用一次调用名额。timeout 只限制排队时长，进入后由调用者管理模型超时。"""
    if os.name != "posix":
        raise ValueError("全局调度需要 POSIX 环境")
    if priority not in PRIORITIES or type(timeout) not in (float, int) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("调度优先级或等待时限无效")
    deadline = time.monotonic() + timeout
    folder = ticket = None
    try:
        try:
            _remaining(stop, deadline)
            home = Path(path).parent
            home.mkdir(mode=0o700, parents=True, exist_ok=True)
            (home/".slots").mkdir(mode=0o700, exist_ok=True)
            folder = os.open(home/".slots", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            while True:
                with _guard(folder, stop, deadline):
                    running, waiting = _queue(folder, clean=True)
                    if ticket is None:
                        # 系统单调时钟在进程间共享。低分辨率时钟下仍保证严格入队顺序。
                        stamp = max(time.clock_gettime_ns(time.CLOCK_MONOTONIC),
                                    max((w[0] for w in waiting), default=0)+1)
                        name = f"q.{stamp}.{priority}.{secrets.token_hex(8)}"
                        fd = os.open(name, os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=folder)
                        ticket = name
                        if not _lock(fd):
                            raise ValueError("无法保留调用名额")
                        waiting.append((stamp, priority, ticket))
                    free = LIMIT - running
                    if free > 0 and any(w[2] == ticket for w in sorted(waiting, key=_rank)[:free]):
                        active = "r" + ticket[1:]
                        os.rename(ticket, active, src_dir_fd=folder, dst_dir_fd=folder)
                        ticket = active
                        break
                stop.wait(min(.05, _remaining(stop, deadline)))
            _remaining(stop, deadline)
        except OSError as exc:
            raise ValueError("无法访问全局调度队列，请检查任务库目录") from exc
        yield
    finally:
        if ticket is not None:
            with suppress(OSError):
                os.unlink(ticket, dir_fd=folder)
            os.close(fd)
        if folder is not None:
            os.close(folder)
