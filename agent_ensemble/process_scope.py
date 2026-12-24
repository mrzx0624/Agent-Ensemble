"""进程边界。隔离在 exec 之前生效，子进程继承，不支持时拒绝运行。"""
from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import subprocess
import sys

_MAC = "/usr/bin/sandbox-exec"
_BWRAP = "/usr/bin/bwrap"
_CLT = "/Library/Developer/CommandLineTools"
_RUNTIME = ("/usr/bin", "/bin", "/usr/lib", "/usr/share")
_BUNDLES = {"codex": "/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents",
            "dsh": "/Applications/DeepSeek Harness.app/Contents"}
_ERROR = "无法建立项目进程隔离，请检查系统支持和嵌套沙箱权限。已停止，不会以本机完整权限重试"


def _mac(root, scratch, exe, write, agent, *, login_file=None):
    # 路径全部通过参数传递，不将用户输入拼进沙箱规则。
    args = [_MAC]
    rules = ["(version 1)", "(deny default)", '(import "dyld-support.sb")', "(allow process-fork sysctl-read)",
             "(allow signal (target self))",
             '(allow file-read* (literal "/dev/random") (literal "/dev/urandom"))',
             '(allow file-read* file-write-data (literal "/dev/null"))']

    def grant(path, *, tree=True, writable=False, execute=False):
        key = "P"+str(len(args))
        args.extend(["-D", key+"="+str(path)])
        ops = "file-read*" + (" file-write*" if writable else "")
        if execute:
            ops += " process-exec file-map-executable"
        rules.append(f'(allow file-read-metadata (path-ancestors (param "{key}")))')
        rules.append(f'(allow {ops} ({"subpath" if tree else "literal"} (param "{key}")))')

    for path in (*_RUNTIME, _CLT, "/System/Library", "/System/Volumes/Preboot/Cryptexes/OS/usr/lib"):
        grant(path, execute=True)
    grant(exe, tree=False, execute=True)
    grant(root, writable=write, execute=True)
    grant(scratch, writable=True, execute=True)
    if agent in _BUNDLES:
        bundle = Path(_BUNDLES[agent])
        if exe.is_relative_to(bundle):
            grant(bundle, execute=True)
        if agent == "codex":
            rules.append('(allow file-read-metadata (literal "/etc"))')
        if login_file is not None:
            # login status 仅看指定凭据，不能联网、改写登录或读取其他个人配置。
            grant(login_file, tree=False)
            return [*args, "-p", "\n".join(rules)]
        # 仅联网的原生客户端需要 TLS 与系统 DNS。验证、外部程序均不放行网络。
        rules.extend(['(allow network-outbound (remote tcp "*:443"))',
                      '(allow mach-lookup (global-name "com.apple.system.opendirectoryd.libinfo")'
                      ' (global-name "com.apple.trustd.agent") (global-name "com.apple.trustd"))',
                      '(allow network-outbound (literal "/private/var/run/mDNSResponder"))',
                      '(allow file-read* (subpath "/private/etc/ssl"))'])
    return [*args, "-p", "\n".join(rules)]


def _linux(root, scratch, exe, write, agent):
    args = [_BWRAP, "--die-with-parent", "--unshare-all", "--cap-drop", "ALL", "--new-session",
            "--dev", "/dev", "--clearenv"]
    # 运行时和已指定程序只读挂载，未挂载的宿主目录不可见。
    runtime = [*_RUNTIME, "/lib", "/lib64", "/etc/ld.so.cache"]
    if agent in _BUNDLES:
        args.append("--share-net")
        runtime += ["/etc/hosts", "/etc/resolv.conf", "/etc/nsswitch.conf", "/etc/ssl/certs"]
    for path in runtime:
        if Path(path).exists():
            args.extend(["--ro-bind", path, path])
    if not any(exe.is_relative_to(p) for p in (*runtime, root)):
        args.extend(["--ro-bind", str(exe), str(exe)])
    args.extend(["--bind", str(scratch), str(scratch), "--bind" if write else "--ro-bind",
                 str(root), str(root), "--remount-ro", "/", "--chdir", str(root)])
    return args


def isolated_env(scratch, path, agent):
    temp = scratch
    if agent == "codex":
        temp = scratch / "tmp"
        temp.mkdir(mode=0o700)
    return dict(HOME=str(scratch), TMPDIR=str(temp), TMP=str(temp), TEMP=str(temp), PATH=path, LANG="en_US.UTF-8",
                PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", GIT_OPTIONAL_LOCKS="0",
                GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                AGENT_ENSEMBLE_ASK_ACTIVE="1", WANLAI_ASK_ACTIVE="1")


def scoped_command(argv, cwd, tmp, *, write=False, agent=None):
    """仅允许当前副本、私有临时目录、受信任程序与必要运行时。"""
    root, scratch = Path(cwd).resolve(strict=True), Path(tmp).resolve(strict=True)
    if (not root.is_dir() or not scratch.is_dir() or root == Path("/") or root.is_relative_to(scratch)
            or scratch.is_relative_to(root) or Path(cwd).is_symlink() or Path(tmp).is_symlink()):
        raise ValueError("项目或隔离目录不安全")
    if sys.platform == "darwin":
        build, path = _mac, _CLT+"/usr/bin:/usr/bin:/bin"
    elif sys.platform.startswith("linux"):
        build, path = _linux, "/usr/bin:/bin"
    else:
        raise ValueError(_ERROR)
    first = os.fspath(argv[0])
    name = root/first if "/" in first else shutil.which(first, path=path)
    if not name:
        raise ValueError("未找到项目副本内或系统自带的程序")
    exe = Path(name).resolve(strict=True)
    if agent is None and exe != Path(sys.executable).resolve() and not any(
            exe.is_relative_to(base) for base in (root, *path.split(":"))):
        raise ValueError("验证程序超出项目和系统运行时范围")
    env = isolated_env(scratch, path, agent)
    prefix = build(root, scratch, exe, write, agent)
    if build is _linux:
        for key, value in env.items():
            prefix.extend(["--setenv", key, value])
    try:
        # 先验证同一组规则确实能加载。找不到工具、权限受限或已处于不允许嵌套的沙箱时停止。
        subprocess.run([*prefix, "/usr/bin/true"], cwd=root, env=env, check=True, timeout=5,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(_ERROR) from exc
    return [*prefix, str(exe), *argv[1:]], env


@contextmanager
def client_command(command, env, client_env):
    """Linux 的密钥只经过匿名描述符。禁止放入 argv、环境转储或文件。"""
    if not client_env or command[0] != _BWRAP:
        yield command, {**env, **client_env}, ()
        return
    if not hasattr(os, "memfd_create"):
        raise ValueError(_ERROR)
    with os.fdopen(os.memfd_create("agent-settings"), "wb") as stream:
        for key, value in client_env.items():
            stream.write(b"--setenv\0"+os.fsencode(key)+b"\0"+os.fsencode(value)+b"\0")
        stream.seek(0)
        fd = stream.fileno()
        # --clearenv 后只加本次手选客户端的设置，不向执行器和验证程序传递。
        offset = command.index("--clearenv")+1
        yield [*command[:offset], "--args", str(fd), *command[offset:]], env, (fd,)
