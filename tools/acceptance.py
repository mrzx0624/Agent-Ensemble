#!/usr/bin/env python3
"""离线工程验收。python3 -B tools/acceptance.py [--pyz 文件] [--rounds 3]

临时 Git 仓库、共享 SQLite 和只读 external 子进程。只测编排、隔离与复核，
不联网、不调用模型，不代表真实业务代码的生成质量或模型吞吐量。
"""
import argparse
import ast
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile
import time

MODULES, WIDTH = 12, 84
COUNT = MODULES * WIDTH
TOTAL = COUNT * (COUNT + 1) // 2
GOAL = "核对所有模块的文件数和 VALUE 总和"
CHECK = "每个模块恰有 84 个源文件\n跨模块统计值等于连续正整数之和"
# 清点 → 六组分片 → 三组汇总 → 全局汇总 → 双路核对
AFTER = [[], *[[1] for _ in range(6)], [2, 3], [4, 5], [6, 7], [8, 9, 10], [1, 11]]
SOURCES = [f"m{i:02d}" for i in range(MODULES)]
EXPECTED = [f"{COUNT} files", f"sum={TOTAL}"]


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def files(module):
    paths = sorted(Path(module).glob("*.py"))
    check(len(paths) == WIDTH, f"{module} 文件数不符")
    return paths


@lru_cache(maxsize=COUNT)
def resolve(path):
    """沿模块导入链静态求值，仅接受夹具的两种声明。"""
    text = path.read_text()
    literal = re.fullmatch(r"VALUE = (\d+)\n", text)
    if literal:
        return int(literal[1])
    ref = re.fullmatch(r"from (m\d+)\.(item\d+) import VALUE as BASE\nVALUE = BASE \+ (\d+)\n", text)
    check(ref, f"{path} 无效")
    return resolve(Path(ref[1])/(ref[2]+".py")) + int(ref[3])


def analyze(step, prompt):
    """真实消费上游回执，拒绝遗漏、多发或串入其他分支的数据。"""
    match = re.search(r"上游证据：([^\n]+)", prompt)
    refs = json.loads(match[1]) if match else {}
    values = {int(i): int(text.split("=")[1]) for i, text in refs.items() if text.startswith(f"S{i}=")}
    check(set(values) == set(AFTER[step-1]) and len(values) == len(refs), f"步骤 {step} 上游错误")
    if step == 1:
        value = sum(len(files(m)) for m in SOURCES)
    elif step <= 7:
        check(values[1] == COUNT, "清点失败")
        pair = SOURCES[2*step-4:2*step-2]
        value = sum(resolve(p) for m in pair for p in files(m))
        time.sleep(.4)  # 模拟外部处理耗时，让并行槽在快速机器上也有重叠窗口。
    elif step < 12:
        value = sum(values.values())
    else:
        check(values == {1: COUNT, 11: TOTAL}, "总量核对失败")
        value = values[11]
    return dict(status="done", result=f"S{step}={value}")


def verify(role, prompt):
    # 互测从语法树提取赋值，评审从字节核对全量文件和序列，两者不复用分析结果。
    paths = [p for module in SOURCES for p in files(module)]
    if role == "互测":
        method = "按拓扑序遍历语法树，解析导入与赋值"
        table = {}
        for p in paths:
            body = ast.parse(p.read_bytes()).body
            value = body[-1].value
            number = (ast.literal_eval(value) if len(body) == 1 else
                      table[body[0].module] + ast.literal_eval(value.right))
            table[f"{p.parent}.{p.stem}"] = number
        numbers = list(table.values())
    else:
        method = "逐字节核对导入来源、增量和文件序号"
        numbers = []
        for i, p in enumerate(paths):
            module, offset = divmod(i, WIDTH)
            source = (f"from m{module-1:02d}.item{offset:03d} import VALUE as BASE\nVALUE = BASE + {WIDTH}\n"
                      if module else f"VALUE = {i+1}\n")
            check(p.read_bytes() == source.encode(), f"{p} 内容错误")
            numbers.append(i+1)
    count, total = len(numbers), sum(numbers)
    observed = [f"{count} files", f"sum={total}"]
    pairs = [sum(numbers[i:i+2*WIDTH]) for i in range(0, count, 2*WIDTH)]
    sums = [sum(pairs[i:i+2]) for i in range(0, len(pairs), 2)]
    results = [count, *pairs, *sums, total, total]
    report = [f"S{i}={n}" for i, n in enumerate(results, 1)]
    actual_rows = re.findall(r"^S\d+=\d+$", prompt, re.M)
    check(observed == EXPECTED and actual_rows == report, "报告不符")
    artifact = re.search(r"交付标识：(sha256:[a-f0-9]{64})", prompt)[1]
    checks = [dict(id=i, method=method, expected=e, observed=o, passed=True)
              for i, (e, o) in enumerate(zip(EXPECTED, observed), 1)]
    answer = dict(artifact=artifact, decision="pass", checks=checks, gaps=[])
    if role == "互测":
        answer["covered"] = list(range(1, len(AFTER)+1))
    else:
        check("step_checks" in prompt, "评审未要求逐步核验")
        answer["step_checks"] = [
            dict(id=i, method=f"复算步骤 {i} 并核对报告行", expected=row, observed=actual, passed=True)
            for i, (row, actual) in enumerate(zip(report, actual_rows), 1)]
    return answer


def executor(block):
    start = time.clock_gettime_ns(time.CLOCK_MONOTONIC)
    store = Path(__file__).parent/"project/.agent-ensemble"
    for path in (Path.cwd(), Path.home(), Path(os.environ["TMPDIR"])):
        check(store in path.parents, "会话或工作副本超出项目目录")
    check(not Path(".agent-ensemble").exists(), "任务数据被复制到源码副本")
    req = json.load(sys.stdin)
    check(req["mode"] == "read-only" and req["protocol"] == "agent-ensemble/1", "只接受只读协议")
    role, prompt = req["role"], req["prompt"]
    if role == "规划":
        tag = "plan"
        steps = [dict(goal=f"分片核验 {i}", module=f"分片 {i}", files=[], after=deps) for i, deps in enumerate(AFTER, 1)]
        answer = dict(level=3, high=False, steps=steps)
    elif role == "验收设计":
        tag = "design"
        answer = dict(cases=[dict(id=1, method="逐模块清点 Python 文件", expected=EXPECTED[0]),
                             dict(id=2, method="求和并对照等差数列公式", expected=EXPECTED[1])])
    elif role == "协商":
        tag = "reply"
        subtotal = sum(resolve(p) for m in SOURCES[:4] for p in files(m))
        check(f"S8={subtotal}" in prompt, "协商未交接正确的上游证据")
        answer = f"分片 8 含 m00 至 m03，共 {4*WIDTH} 个文件"
    elif role == "分析":
        step = int(re.search(r"只负责本步：分片核验 (\d+)", prompt)[1])
        if block and step == 2:
            tag, answer = "blocked", dict(status="blocked", result="注入分片暂不可用")
        elif step == 11 and f"分片 8 含 m00 至 m03，共 {4*WIDTH} 个文件" not in prompt:
            tag, answer = "ask", dict(status="consult", peer=8, question="分片 8 覆盖哪些模块及多少文件？")
        else:
            tag, answer = f"s{step}", analyze(step, prompt)
    else:
        tag = {"互测": "cross", "评审": "review"}[role]
        answer = verify(role, prompt)
    session = f"{tag}.{os.getpid()}.{start}.{time.clock_gettime_ns(time.CLOCK_MONOTONIC)}"
    text = answer if isinstance(answer, str) else json.dumps(answer)
    print(json.dumps(dict(protocol=req["protocol"], session=session, text=text, tokens=0)))


def fixture(root):
    project = root/"project"
    project.mkdir()
    for index, module in enumerate(SOURCES):
        (project/module).mkdir()
        for i in range(WIDTH):
            source = f"VALUE = {i+1}\n"
            if index:
                source = f"from {SOURCES[index-1]}.item{i:03d} import VALUE as BASE\nVALUE = BASE + {WIDTH}\n"
            (project/module/f"item{i:03d}.py").write_text(source)
    for phase in ("block", "ok"):
        path = root/phase
        # 执行器只读自身和获准的副本，不能从另一个目录再加载验收脚本。
        source = Path(__file__).read_text(encoding="utf-8")
        path.write_text("#!"+sys.executable+"\n"+source.replace('if __name__ == "__main__":\n',
                        'if __name__ == "__main__":\n    sys.argv += ["--worker", '+repr(phase)+']\n'))
        path.chmod(0o700)
    return project


def benchmark(root, cli, rounds):
    started = time.monotonic()
    project = fixture(root)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "PYTHON"))}
    env.update(AGENT_ENSEMBLE_HOME=str(root/"state"), GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_AUTHOR_DATE="2001-01-01T00:00:00Z", GIT_COMMITTER_DATE="2001-01-01T00:00:00Z",
               TMPDIR=str(root), PYTHONUTF8="1")

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=project, env=env, text=True).strip()

    git("init", "-q", "--template=")
    git("add", ".")
    git("-c", "user.name=Fixture", "-c", "user.email=test@example.invalid", "commit", "-qm", "fixture")
    head = git("rev-parse", "HEAD")

    def invoke(*args, fails=None):
        proc = subprocess.run([sys.executable, "-B", cli, "--project", project, *map(str, args)],
                              cwd=root, env=env, text=True, capture_output=True, timeout=240)
        if fails:
            check(proc.returncode and fails in proc.stderr, f"应拦截 {fails}，得到 {proc.stderr or proc.stdout}")
        else:
            check(proc.returncode == 0, proc.stderr)
            return json.loads(proc.stdout)

    def run(*args, block=False, fails=None):
        return invoke("run", *args, "--agent", "external", "--executor", root/("block" if block else "ok"),
                      "--jobs", 3, "--max-calls", 32, "--rigorous", "--priority", "normal",
                      "--reserve-tokens", 100, "--max-tokens", 5000, fails=fails)

    def create(**kwargs):
        return invoke("create", json.dumps(dict(agent="Local", ref="lead", title=GOAL, check=CHECK, **kwargs)))

    def step(t, action, fails=None, **kwargs):
        data = dict(agent="Local", ref="lead", action=action, id=t["id"], rev=t["rev"], note=GOAL, **kwargs)
        return invoke("step", json.dumps(data), fails=fails)

    def sessions(task):
        events = invoke("export", task)
        refs = []
        for event in events:
            if event["agent"] != "External":
                continue
            tag = event["ref"].split(".")[0]
            if re.fullmatch(r"s\d+", tag) and tag != "s1":
                upstream = [f"s{i}" for i in AFTER[int(tag[1:])-1]]
                if tag == "s11":
                    upstream.append("reply")
                ids = event.get("sources", [event["parent"]])
                check([events[i-1]["ref"].split(".")[0] for i in ids] == upstream, f"{tag} 承接记录断裂")
            refs.append(event["ref"])
        return refs

    begin = time.monotonic()
    parent = step(create(), "claim", scope="root")
    source = create(parent=parent["id"])["id"]
    child = create(parent=parent["id"], depends_on=[source])
    run(source, block=True, fails="注入分片暂不可用")
    prior = sessions(source)
    check({s.split(".")[0] for s in prior} == {"design", "plan", "blocked", "s1", "s3", "s4", "s5",
                                               "s6", "s7", "s9", "s10"}, "受阻下游误放行或无关分支未完成")
    completed = sum(ref.startswith("s") for ref in prior)
    resumed = run(source, "--resume")
    check(resumed["state"] == "accept", "未进入验收")
    step(child, "claim", scope="downstream", fails="前置")
    run(child["id"], fails="前置")
    proof = dict(artifact=resumed["artifact"], delivery=resumed["delivery"])
    step(resumed, "finish", delivery=proof["delivery"], artifact="stale", fails="artifact")
    step(resumed, "finish", **proof)
    current = invoke("list", child["id"])
    check(not current["waiting_for"] and all(current["inputs"][0][k] == v for k, v in proof.items()), "解锁版本错误")
    downstream = step(current, "claim", scope="downstream")
    check(downstream["state"] == "active", "验收后仍未放行")
    digest = "sha256:"+hashlib.sha256(Path(resumed["path"]).read_bytes()).hexdigest()
    check(digest == proof["artifact"], "实际交付与验收标识不符")
    step(parent, "submit", artifact=digest, fails="子任务")
    for task in (downstream, parent):
        submitted = step(task, "submit", artifact=digest)
        check(submitted["level"] == 3 and submitted["state"] == "review", "跨模块任务缺少自动分工或独立复核")
        binding = dict(artifact=digest, delivery=submitted["delivery"])
        step(submitted, "finish", fails="当前状态", **binding)
        reviewed = invoke("step", json.dumps(dict(agent="Local", ref="fixture-review",
                          id=task["id"], rev=submitted["rev"], action="approve",
                          note="独立对照报告内容和交付摘要", **binding)))
        done = step(reviewed, "finish", **binding)
        check(done["state"] == "done", "任务树未完成验收")
    recovery_seconds = round(time.monotonic()-begin, 2)

    def repeat(i):
        before = time.monotonic()
        output = run("--goal", f"{GOAL} · {i}", "--check", CHECK, "--auto-finish")
        check(output["state"] == "done", "未自动验收")
        return output, before, time.monotonic()

    with ThreadPoolExecutor(max_workers=2) as pool:
        runs = list(pool.map(repeat, range(1, rounds)))
    check(max(r[1] for r in runs[:2]) < min(r[2] for r in runs[:2]), "两个 CLI 未并发运行")
    all_sessions = set()
    store = project/".agent-ensemble"
    for result in [resumed, *(r[0] for r in runs)]:
        delivery = Path(result["path"]).resolve(strict=True)
        check(delivery.parent == store/"tasks.runs"/str(result["id"]), "交付文件不在项目任务目录")
        report = delivery.read_bytes()
        check(result["base"] == head and result["artifact"] == resumed["artifact"]
              == "sha256:"+hashlib.sha256(report).hexdigest(), "基线或交付摘要漂移")
        refs = sessions(result["id"])
        tags = [ref.split(".")[0] for ref in refs]
        wanted = {"design", "plan", "ask", "reply", "cross", "review", *(f"s{i}" for i in range(1, 13))}
        if result is resumed:
            check(refs[:len(prior)] == prior, "历史会话改变")
            wanted.add("blocked")
        check(len(refs) == len(wanted) == result["calls"] and set(tags) == wanted, f"会话数量错误 {tags}")
        ordered = ["design", "s1", "s8", "ask", "reply", "s11", "s12", "cross", "review"]
        check([tag for tag in tags if tag in ordered] == ordered, f"会话顺序错误 {tags}")
        check(result["rigorous"] and result["tokens"] == 0 and not result.get("warning"), "模式、预算或持久化错误")
        check(not all_sessions.intersection(refs), "复用了历史会话")
        all_sessions.update(refs)
    check(git("rev-parse", "HEAD") == head and not git("status", "--porcelain"), "基线被修改")
    check(git("status", "--porcelain", "--ignored") == "!! .agent-ensemble/", "任务目录未被忽略或存在其他残留")
    # 对照外部进程生存区间，独立于调度器自报的并行度。
    timeline = []
    for ref in all_sessions:
        _, _, start, end = ref.split(".")
        timeline.extend([(int(start), 1), (int(end), -1)])
    live = peak = 0
    for _, delta in sorted(timeline):
        live += delta
        peak = max(live, peak)
    check(2 <= peak <= 3, f"全局并行峰值异常 {peak}")
    db = store/"tasks.sqlite3"
    check(db.resolve(strict=True) == db and not list(store.glob("ensemble-*")), "任务库路径异常或临时副本未清理")
    for pattern in ("*.sqlite3*", "*.runs"):
        check(not list((root/"state").rglob(pattern)), "全局目录残留任务数据")
    with closing(sqlite3.connect(db)) as connection:
        check(connection.execute("pragma integrity_check").fetchall() == [("ok",)], "任务库损坏")
        chats = {task for (task,) in connection.execute("SELECT DISTINCT task FROM role_sessions")}
        check(chats == {resumed["id"], *(r[0]["id"] for r in runs)}, "项目任务库缺少角色聊天")
    return dict(passed=True, modules=MODULES, files=COUNT, steps=len(AFTER), rounds=rounds,
                isolated_sessions=len(all_sessions), blocked=1, reused_steps=completed, resumed_steps=len(AFTER)-completed,
                parallel_cli=2, peak_workers=peak,
                recovery_seconds=recovery_seconds, repeat_seconds=[round(end-start, 2) for _, start, end in runs],
                elapsed_seconds=round(time.monotonic()-started, 2), artifact=resumed["artifact"], clean=True)


def check_experience(root, cli):
    """复用控制台交互和 HTTP 用例，打包后也要覆盖同一条用户路径。"""
    import unittest
    import zipfile

    source = root/"agent_ensemble"
    if cli != source/"cli.py":
        with zipfile.ZipFile(cli) as package:
            for name in ("agent_ensemble/console.js", "agent_ensemble/console.html",
                         "agent_ensemble/topology.js", "万籁有声.html"):
                check(package.read(name) == (root/name).read_bytes(), f"安装包中的 {name} 与待验收源码不一致")
    subprocess.run(["node", source/"test_console.cjs"], stdout=sys.stderr, check=True)
    sys.path.insert(0, str(source))
    try:
        from test_service import ServiceTest

        class ConsoleTest(ServiceTest):
            entry = cli

        suite = unittest.defaultTestLoader.loadTestsFromTestCase(ConsoleTest)
        result = unittest.TextTestRunner().run(suite)
        check(result.testsRun and result.wasSuccessful() and not result.skipped, "控制台测试未完整通过")
        return dict(console_logic=True, service_tests=result.testsRun)
    finally:
        sys.path.pop(0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pyz", type=Path, help="验收指定的完整单文件包，默认验收源码")
    parser.add_argument("--experience", action="store_true", help="同时验证控制台交互和后台接口，需要 Node.js 和本机回环")
    parser.add_argument("--rounds", type=int, default=3, help="总轮次，至少三轮，首轮注入受阻后恢复")
    args = parser.parse_args()
    if args.rounds < 3:
        parser.error("至少三轮")
    root = Path(__file__).resolve().parents[1]
    cli = (args.pyz or root/"agent_ensemble/cli.py").resolve(strict=True)
    experience = check_experience(root, cli) if args.experience else {}
    with tempfile.TemporaryDirectory(prefix="ensemble-accept-") as tmp:
        result = benchmark(Path(tmp).resolve(), cli, args.rounds)
        print(json.dumps({**result, **experience}, indent=2))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        executor(sys.argv[2] == "block")
    else:
        main()
