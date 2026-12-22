"""控制台的 Codex 认证选择。只保留来源和文件标识，不解析登录文件或记录 CLI 输出。"""
from dataclasses import dataclass
from contextlib import contextmanager
import json
import os
from pathlib import Path
import stat
import shutil
import subprocess
import sys
import tempfile

from process_scope import _BUNDLES, _mac, isolated_env


@dataclass(frozen=True)
class Selection:
    login: bool
    key: bool
    selected: str
    message: str
    client: Path = None
    saved: tuple = None
    variable: str = None

    def public(self):
        return dict(login=self.login, key=self.key, selected=self.selected, message=self.message)


def _trusted(client):
    """仅信任签名匹配的原生 Codex。PATH 中的脚本不能接触已有登录。"""
    if sys.platform != "darwin":
        return False
    try:
        requirement = 'anchor apple generic and certificate leaf[subject.OU] = "2DC432GLL2" and identifier "codex"'
        return subprocess.run(["/usr/bin/codesign", "--verify", "--strict", "-R="+requirement, str(client)],
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              env={"PATH": os.defpath}, timeout=5).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _identity(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1:
        raise ValueError("Codex 登录来源不安全")
    return path, info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _status(client, path):
    with tempfile.TemporaryDirectory(prefix="ensemble-status-") as work:
        root, scratch = Path(work).resolve()/"empty", Path(work).resolve()/"home"
        root.mkdir()
        scratch.mkdir()
        env = isolated_env(scratch, os.defpath, "codex")
        env["CODEX_HOME"] = str(scratch)
        (scratch/"auth.json").symlink_to(path)
        prefix = _mac(root, scratch, client, False, "codex", login_file=path)
        check = subprocess.run([*prefix, str(client), "--no-daemon", "login", "status"], cwd=root, env=env,
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=5)
        if not check.returncode:
            for line in check.stdout.lower().splitlines():
                if line.startswith(b"logged in using chatgpt"):
                    return "login"
                if line.startswith((b"api key configured", b"logged in using an api key", b"logged in using api key")):
                    return "key"
    return None


def detect(project, executable, preference="auto"):
    if preference not in ("auto", "login", "key"):
        raise ValueError("请选择有效的 Codex 认证方式")
    if not executable:
        return Selection(False, False, None, "未找到 Codex，请先安装客户端")
    project = project.resolve()
    try:
        client = Path(executable).resolve(strict=True)
        if Path(executable).is_relative_to(project) or client.is_relative_to(project):
            return Selection(False, False, None, "不能把项目内程序作为 Codex 客户端")
    except (OSError, RuntimeError):
        return Selection(False, False, None, "无法访问 Codex 客户端，请检查安装")
    variable = next((k for k in ("CODEX_API_KEY", "OPENAI_API_KEY") if os.environ.get(k, "").strip()), None)
    saved = kind = None
    native = _trusted(client)
    if sys.platform == "darwin":
        try:
            home = Path(os.environ.get("CODEX_HOME") or Path.home()/".codex").expanduser()
            path = home/"auth.json"
            if home.is_absolute() and path.resolve(strict=True) == path and not path.is_relative_to(project):
                # npm 包装程序可能排在官方客户端之前。只允许验签成功的二进制访问本机登录。
                if not native:
                    bundled = (Path(_BUNDLES["codex"])/"MacOS/codex").resolve(strict=True)
                    if bundled != client and not bundled.is_relative_to(project) and _trusted(bundled):
                        client, native = bundled, True
                if native and not (preference == "key" and variable):
                    saved = _identity(path)
                    kind = _status(client, path)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
            pass
    login, key = kind == "login", bool(variable or kind == "key")
    if login and preference != "key":
        return Selection(login, key, "login", "使用已有 Codex 登录，未验证额度", client, saved)
    if key and preference != "login":
        return Selection(login, key, "key", "使用已有 API Key，可能单独计费，未验证额度",
                         client if native else None, None if variable else saved, variable)
    message = {"login": "指定的 Codex 登录不可用，请登录 Codex 后重新检测，或切换认证方式",
               "key": "指定的 API Key 不可用，请切换认证方式或检查后台启动环境",
               "auto": "未检测到可用的 Codex 登录或 API Key，请先登录 Codex，再点重新检测"}[preference]
    return Selection(login, key, None, message)


@contextmanager
def session_home(choice, conversation):
    """仅让验签客户端将本次执行注册到 Codex。独立配置目录只留下原生会话文件。"""
    if not (choice and choice.client and choice.saved and conversation and conversation.task):
        yield None
        return
    root = conversation.path.with_suffix(".runs")/str(conversation.task)
    if root.parent.is_symlink() or root.is_symlink():
        raise ValueError("会话存储目录已变化")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=root, prefix="codex-")).resolve()
    conversation.home = folder
    conversation.index = choice.saved[0].parent
    try:
        yield folder
    finally:
        for item in folder.iterdir():
            if item.name == "sessions" and not item.is_symlink():
                continue
            if item.is_symlink() or not item.is_dir():
                item.unlink(missing_ok=True)
            else:
                shutil.rmtree(item, ignore_errors=True)
        if not any(folder.iterdir()):
            folder.rmdir()


def permissions(choice, scratch, write, home=None):
    rules = {":minimal": "read", ":workspace_roots": "write" if write else "read", str(scratch): "deny"}
    if choice.saved:
        rules[str(choice.saved[0])] = "deny"
        rules[str(choice.saved[0].with_name("auth.lock"))] = "deny"
    if home:
        rules[str(home)] = "deny"
        rules[str(choice.saved[0].parent)] = "deny"
    table = ",".join(json.dumps(k, ensure_ascii=False)+'="'+v+'"' for k, v in rules.items())
    return ["-c", 'default_permissions="ensemble"', "-c", "permissions.ensemble.filesystem={"+table+"}",
            "-c", "permissions.ensemble.network.enabled=false"]


def native_command(client, args, project, tmp, write, choice, home=None):
    """官方客户端用自身的系统沙箱隔离工具。macOS 不允许重复套用 sandbox-exec。"""
    scratch = Path(tmp).resolve()
    if Path(client) != choice.client or not _trusted(client):
        raise ValueError("Codex 客户端已变化，请重新检测")
    env = isolated_env(scratch, "/Library/Developer/CommandLineTools/usr/bin:/usr/bin:/bin", "codex")
    env["CODEX_HOME"] = str(scratch)
    # 先在没有凭据的临时环境验证同一权限配置。旧 CLI 忽略权限或系统拒绝沙箱时必须停下。
    try:
        with tempfile.TemporaryDirectory(prefix="ensemble-boundary-") as outside:
            checks = [scratch/"scope-check", Path(outside).resolve()/"scope-check"]
            for canary in checks:
                canary.write_bytes(b"check")
            probe = [client, "--no-daemon", "sandbox", *permissions(choice, scratch, write, home), "--", "/bin/sh",
                     "-c", 'test -r . && /bin/cat /dev/null && ! /bin/cat "$1" && ! /bin/cat "$2"', "check", *checks]
            subprocess.run(probe, cwd=project, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, check=True, timeout=8)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("无法验证 Codex 的项目隔离，请更新 Codex 并重新检测") from exc
    if choice.saved:
        source = choice.saved[0]
        if source.resolve() != source or _identity(source) != choice.saved:
            raise ValueError("Codex 登录已变化，请重新检测后再继续")
        # 多个临时会话共用官方客户端的刷新锁，避免同时改写同一份登录。
        lock = source.with_name("auth.lock")
        if lock.is_symlink() or lock.exists():
            _identity(lock)
        ((home or scratch)/"auth.lock").symlink_to(lock)
        ((home or scratch)/"auth.json").symlink_to(source)
    return [client, *args], env
