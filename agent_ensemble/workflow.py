"""在事务内检查任务版本、会话分工和验收条件。"""
import hashlib
import json
import os
import re
import stat
from contextlib import ExitStack, closing, contextmanager
from datetime import datetime, timezone
from progress import task_db, check_store, project_dir, resume_info

TITLE = "万籁有声 · Agent Ensemble"
LEVELS = ("只读调研", "局部修改", "独立复核", "跨模块协作")
# 前端以同一顺序预览，最终分工以任务库判定为准。仅使用 Python 与 JS 共有的正则语法。
ROUTE_RULES = [
    [0,"明确要求只读，不授予写入范围","^(?:请|帮我|先|\\s)*只读|仅限只读|只读(?:调研|排查|检查|模式下|分析|查看)|仅(?:需)?(?:调研|研究|分析|排查|查看|审查|评估)|不(?:要|允许|用|需|得)?(?:修改|改动|改写|改|写入|动)(?:任何|项目|源码|代码|文件|仓库)|read[- ]only|do not (?:edit|change|modify)"],
    [0,"目标是查明原因或整理依据","^(?:请|帮我|先|麻烦|\\s)*(?:调研|研究|解释|查阅|比较|对比|分析|排查|查看|查找|归纳|梳理|总结|查询|定位|阅读|评估|预测|预估|估算|为什么|如何|predict|forecast|estimate|investigate|research|explain|compare|summarize|analy[sz]e|find out)(?!.*(?:并修|并改|并实|并更|并重|并新|并优|并提|并在|然后|(?:再|后|请|帮我|并|[。！？；，,、 ])(?:修复|实现|修改|新增|更新|重构|补充|优化|完善|添加|调整|解决)|\\band (?:fix|implement|update|change)\\b))"],
    [3,"存在跨模块交接，需要拆分与集成验证","跨(?:多个|多)?(?:模块|端|项目|服务|平台|系统|组件|仓库)|多(?:个)?(?:模块|服务|系统|仓库)|前后端|全栈|端到端|联调|全链路|并行开发|微服务|全局重构|分布式|cross[- ](?:module|service)|full[- ]stack|end[- ]to[- ]end"],
    [3,"界面和服务需要共同验证","^(?=.*(?:前端|客户端|页面|界面|frontend|front-end|web ?ui|\\bui\\b))(?=.*(?:后端|服务端|数据库|服务层|接口|backend|back-end|\\bapi\\b))"],
    [3,"涉及多个独立组件或数据层","^(?=.*(?:服务端|后端|接口|\\bapi\\b|backend))(?=.*(?:数据库|存储层|数据层|表结构|database|schema))|^(?=.*日志流)(?=.*时间线)"],
    [2,"涉及行为、兼容性或回归风险","复核|评审|审计|互测|回归|重构|故障|异常|超时|重连|重试|退出码|崩溃|性能|并发|竞态|幂等|缓存|鉴权|登录|认证|权限|安全|加密|凭据|生产(?:环境|数据|部署)|发布|上线|迁移|数据丢失|兼容|协议|去重|事务|回滚|回退|导入导出|\\b(?:bug|regression|review|audit|refactor|auth|security|race|migration|compatibility|concurrency|timeout|crash)\\b"],
    [2,"多项验收条件需要独立核对","(?:[^。；;]*[。；;]){3}"],
    [1,"改动范围明确，完成后就地验证","文案|提示文字|样式|拼写|错别字|错字|颜色|间距|排版|注释|标点|改名|重命名|说明文档|\\b(?:typo|copywriting|spacing|readme)\\b"],
    [2,"修复行为需要独立复验","修复|\\bfix\\b"],
    [2,"目标涉及业务行为或多步改动","添加功能|新增功能|完整实现|数据同步|增加测试|批量|导出|导入|删除|覆盖|重试|集成|切换|合并|转换|解析|优化算法|限流|调度|架构|拆分|\\b(?:integrate|implement|delete|replace)\\b"]
]


def infer_route(title, check, high=False, count=0):
    checks = "；".join(line.strip().rstrip("。；;") for line in check.splitlines() if line.strip())
    text = " ".join((title+" "+checks).lower().split())
    level, reason = next(((n, why) for n, why, pattern in ROUTE_RULES if re.search(pattern, text, re.ASCII)),
                         (1, "单一目标，先做局部验证"))
    if level == 0:
        return level, reason
    if count >= 2 and level < 3:
        return 3, "需要汇合多项前置交付"
    if level < 2 and len([s for s in check.splitlines() if s.strip()]) >= 3:
        return 2, "多项验收条件需要独立核对"
    if (count or high) and level < 2:
        return 2, "高影响任务需要独立监督" if high else "依赖前置交付，需要独立复核"
    return level, reason


def prompt_risk(text):
    """确定会影响外部系统或不可逆的请求先交监督，规划阶段仍可追加拦截。"""
    return bool(re.search(r"(?:删除|清空|销毁|重置|覆盖|迁移).{0,10}(?:生产|线上|正式环境|数据库|全部数据)|"
                          r"(?:生产|线上|正式环境).{0,8}(?:删库|清空|删除|部署|发布|迁移)|高影响|先.{0,4}独立监督|"
                          r"(?:部署|发布|推送)\s*(?:到|至)?\s*(?:生产|线上|正式环境|远程|github)|强制推送|"
                          r"\b(?:drop (?:database|table)|git push|push (?:--force|to github)|deploy to prod(?:uction)?)\b",
                          text, re.I))


_FORECAST = re.compile(r"^(?:请|帮我|先|麻烦|\s)*(?:预测|预估|估算|predict\b|forecast\b|estimate\b|"
                       r"[\u4e00-\u9fff]{0,9}明[天日][\u4e00-\u9fff]{0,9}天气(?:预报)?(?:如何|怎么样|怎样)?(?:[？?。，,]|$))", re.I)


def intent_text(text):
    """只用于判断意图。按键名称、控件标签和明确引用的错误信息保留在实际问题中。"""
    text = re.sub(r"""(?:点击|点按|选择|打开|按下|点的是|按的是|按了)\s*[‘“「"']?\s*"""
                  r"""(?:删除|修改|部署|写入|delete|edit|deploy|write)\s*[’”」"']?\s*(?:按钮|菜单|选项|键)""",
                  "界面控件", text, flags=re.I)
    text = re.sub(r"[‘“「](?:删除|修改|部署|写入)[’”」](?:按钮|菜单|选项)", "界面控件", text)
    return re.sub(r"""(?:报错|提示|错误信息|错误消息|日志显示|error message)\s*[:：]?\s*[‘“「"']?"""
                  r"""(?:write failed|delete failed|写入失败|删除失败)(?=$|\.(?:\s|$)|[,;:!?，。；：！？’”」"'])""",
                  "错误提示", text, flags=re.I)


def prompt_plan(text, agent, high=False, *, read_only=False):
    """本机确定本轮的权限上限和预期产物。具体步骤与证据由执行会话结合项目细化。"""
    text = " ".join(text.lower().split())
    if high or prompt_risk(text):
        return "hold", "等待独立监督核对范围、停止条件和恢复方案"
    if not agent or re.search(r"^(?:请|帮我|麻烦|\s)*(?:只|仅|先)(?:需|要)?(?:登记|记录|记下|保存任务)|"
                              r"(?:只|仅)(?:登记|记录)(?:任务|需求|待办)|"
                              r"(?:别|不要|暂不|先不|无需|不必|禁止)(?:直接|马上|实际|现在)?(?:执行|启动|(?:调用|运行)\s*(?:模型|agent))|"
                              r"(?:等|待)我(?:确认|同意|批准)|\b(?:save only|(?:do not|don't) (?:run|execute|start))\b", text):
        return "save", "需求记录和验收条件，留待接手"

    # 限制针对整个请求生效。验收示例中的动作不能单独触发改动。
    limited = re.search(r"(?:仅|只)(?:需|要|做|进行)?(?:分析|查看|检查|排查|给|提供|输出|说明|建议|读)|"
                        r"(?:不要|不用|不必|无需|禁止|不得|暂不|别|不)(?:直接|实际|动手|再|做出?|进行)?(?:任何)?"
                        r"(?:修改|更改|改|动|写|编辑|实施|实现|生成补丁)|"
                        r"\b(?:don['’]t|do not|never) (?:\w+ )?(?:edit|change|modify|write|implement)|"
                        r"\b(?:no (?:code )?(?:changes|edits|modifications)|analysis only|without (?:changing|editing|modifying))\b", text)
    goal = re.split(r"(?:验收(?:标准|条件|要求)?|预期结果|acceptance criteria)\s*[：:]", intent_text(text), 1)[0]
    # 区分「如何修复」「给出修复方案」与「定位后修复」「更新 README」。
    change = re.search(
        r"(?:^|[，,。；;！？!?、：:\s]|并且?|再|后|同时|顺便|直接|请|帮我|需要|希望|麻烦|一起|想办法|给[^，。；]{1,24}(?=添加|增加|新增))"
        r"(?:修复|修正|改正|解决|修改|更新|补充|补齐|补全|新增|添加|增加|实现|开发|创建|新建|编写|"
        r"写一?个|写一份|补写|补上|完善|优化|重构|重写|调整|适配|替换|移除|删除|清理|重命名|生成补丁|"
        r"fix\b|implement\b|add\b|update\b|edit\b|change\b|refactor\b|remove\b|rename\b|write\b|create\b|replace\b)"
        r"(?!方案|建议|思路|步骤|方法|指南|计划)|改为|改成|换成|改掉|改一下", goal)
    question = re.search(r"(?:如何|怎么|是否|怎样|能否|为什么|想知道|\bhow (?:to|can|do|should)|"
                         r"\b(?:explain|review|why|should i|what if)\b)[^，,。；;！？!?]*$",
                         goal[:change.start()]) if change else False
    query_only = re.search(r"(?:哪些|什么|多少|哪里|了吗|了没有|对不对|吗|any suggestions)[^，。；,!?？]*[?？]?\s*$|"
                           r"(?:写|生成|给出|输出).{0,12}(?:分析报告|审查报告|评审报告|建议书|方案)[。！. ]*$", goal)
    if change and not (limited or question or query_only) and infer_route(text, "")[0] != 0:
        if agent != "codex":
            return "read", "修改建议、涉及文件和验证步骤（DSH 仅支持只读）"
        if read_only:
            return "read", "修改建议、涉及文件和验证步骤"
        if re.search(r"readme|文档|说明书|操作指引|documentation", goal):
            return "patch", "候选补丁、文档更新和核对结果"
        if re.search(r"单测|用例|测试|\btests?\b", goal):
            return "patch", "候选补丁、测试用例和验证结果"
        return "patch", "候选补丁、改动说明和验证结果"
    if _FORECAST.match(goal):
        return "read", "预测结果、数据依据、方法和不确定性"
    if re.search(r"排查|复现|定位|原因|为什么|故障|诊断|debug|diagnos|root cause", goal):
        return "read", "原因分析、定位依据和复现步骤"
    if re.search(r"评审|审查|审计|review|audit", goal):
        return "read", "按影响排序的问题、位置和修复建议"
    if re.search(r"对比|比较|选型|compare", goal):
        return "read", "方案对比、取舍依据和建议"
    if re.search(r"怎么|如何|方案|建议|设计|思路|how to", goal):
        return "read", "实施建议、涉及范围和验证步骤"
    return "read", "分析结论、可核实的依据和待确认项"


def execution_goal(task):
    """用户主动启动已保存的任务时，仅去掉登记前缀。原始需求与其他限制保留。"""
    text = task.get("prompt", task["title"])
    return re.sub(r"^(?:请|帮我|麻烦|\s)*(?:(?:只|仅|先)(?:需|要)?(?:登记|记录|记下|保存任务)|save only\b)"
                  r"[\s，,。；;:：、]*", "", text, count=1, flags=re.I).strip()


def prompt_fields(text, level):
    """在本机整理首句和显式验收项。保留原文供执行和评审，不为命名调用模型。"""
    first = re.split(r"[\n\r。！？!?；;]|\.(?=\s|$)", text, maxsplit=1)[0]
    first = re.sub(r"^\s*(?:#+\s*|(?:目标|任务|需求)\s*[：:]\s*|请|帮我|麻烦)+", "", first)
    title = " ".join((first.strip() or text).split())
    if len(title.encode("utf-16-le")) > 112:
        title = title.encode("utf-16-le")[:110].decode("utf-16-le", "ignore").rstrip()+"…"
    match = re.search(r"(?:^|[。；;\n，,])\s*(?:#+\s*)?(?:验收(?:条件|标准|要求)?|(?:预期|期望)(?:结果|行为)?|"
                      r"acceptance criteria)\s*(?:[：:]|\n)\s*(.+)", text, re.I | re.S)
    if match:
        lines = [re.sub(r"^\s*(?:[-*•]|\d+[.、)])\s+", "", line).strip() for line in match[1].splitlines()]
        explicit = "\n".join(line for line in lines if line)
        if explicit and len(explicit.encode("utf-16-le")) <= 1400 and explicit.count("\n") < 12:
            return title, explicit
    if level == 0 and _FORECAST.match(text):
        method = ("比较不同方法的假设和结果，" if re.search(r"多种|多个|不同|对比|比较|multiple|compare", text, re.I)
                  else "说明采用的方法，")
        return title, "核对预测对象、范围、时间和数据来源。"+method+"标明不确定性。缺少必要数据时列出缺口，不给出无依据的数值。"
    checks = ("给出可定位的依据和结论，注明无法确认的部分。",
              "逐项对照预期，提供可复验的结果和未完成项。",
              "核对目标场景和一个边界或回归场景，列出预期、实测及缺口。",
              "逐项核对各模块及接口衔接，给出端到端验证依据和未覆盖项。")
    return title, f"按原始需求核对「{title}」，{checks[level]}"


SERVER_ID = "agent-ensemble"
TOOL_PREFIX = SERVER_ID.replace("-", "_") + "_"

ACTIONS = {
    "create": ("创建任务", "统筹"), "claim": ("领取", "开发"),
    "release": ("停写交接", "开发"), "submit": ("交付", "开发"),
    "approve": ("复核通过", "评审"), "reject": ("退回", "评审"),
    "inspect": ("开工核验", "监督"), "audit": ("终验核验", "监督"),
    "finish": ("验收", "统筹"), "note": ("交接", "协作"), "flag": ("升级风险", "协作"),
}
NEXT = {"hold": ["inspect"], "ready": ["claim"], "active": ["submit", "release"],
        "review": ["approve", "reject"], "audit": ["audit", "reject"],
        "accept": ["finish", "reject"], "stopping": ["release"], "done": []}

# 显示名不参与身份校验，只在读取时转换。兼容早期的角色标签。
_ROLES = {
    "负责人": "统筹", "分析师": "分析", "开发者": "开发", "评审人": "评审",
    "监督员": "监督", "领域专家": "顾问", "协作者": "协作", "规划师": "规划",
    "调度员": "调度", "验证员": "验证", "测试工程师": "测试",
}
_NAMES = {"统筹": "云舟", "分析": "知微", "评审": "明澈", "监督": "持衡", "顾问": "闻溪",
          "架构": "经纬", "集成": "合川", "互测": "观澜", "协商": "闻溪", "验收设计": "明澈",
          "规划": "云舟", "测试": "观澜", "调度": "系统", "验证": "系统", "提醒": "系统"}
# 覆盖单次规划最多十二步，名字仅用于区分分工，具体职责取自会话的模块。
_CODING = ("行简", "修远", "景初", "望舒", "怀瑾", "思齐", "清和", "知行",
           "言蹊", "见山", "时雨", "允中")


def role_label(role):
    role = _ROLES.get(role, role)
    name = _NAMES.get(role)
    return f"{name} · {role}" if name else role


DEVELOPMENT_LABELS = tuple(f"{name} · 开发" for name in _CODING)


class RoleNames:
    """只在读取本任务时分配署名。分工按首次登记排序，人工会话仍按首次出现排序。"""
    def __init__(self):
        self.team = {}
        self.coding = {}

    def developer(self, key):
        # 步骤号为整数，和人工会话的字符串 ID 分开，避免把同名 ID 当成一次重做。
        index = self.coding.setdefault(key, len(self.coding))
        return DEVELOPMENT_LABELS[index] if index < len(DEVELOPMENT_LABELS) else "开发"

    def member(self, item):
        agent, step = item.get("agent"), item.get("step")
        role = _ROLES.get(item.get("role"), item.get("role") or "")
        if not (agent and type(step) is int and step > 0 and role):
            return role_label(role)
        key = agent.casefold(), step
        if (key, role) not in self.team:
            self.team[key, role] = self.developer(key) if role == "开发" else role_label(role)
        return self.team[key, role]

    def register(self, event):
        for item in event.get("team") or ():
            self.member(item)


_CONTROL_NOTES = {"pause":"暂停任务", "resume":"恢复任务", "terminate":"取消任务", "reopen":"恢复已取消的任务",
                  "delete":"移入回收站", "restore":"从回收站恢复"}


def display_events(task, start=0, count=None, *, names=None):
    """回放翻页之前的分工，避免并行结果按完成顺序重新署名。"""
    names = names or RoleNames()
    bindings = {}
    previous = {}
    for i, e in enumerate(task["events"]):
        if count is not None and i >= start + count:
            break
        names.register(e)
        role = _ROLES.get(e["role"], e["role"])
        actor = (e["agent"].casefold(), e["ref"].casefold())
        if role == "协作":
            role = previous.get(actor, role)
        previous[actor] = role
        if role in ("分析", "开发") and actor[0] == "local" and re.fullmatch(r"run-[a-f0-9]{16}", actor[1]):
            label = role_label("调度")
        elif role == "开发":
            # 仅执行器登记的实际贡献且有对应分工时绑定步骤，普通备注不能靠正文改名。
            if e.get("contributor"):
                step = re.match(r"步骤 ([1-9][0-9]{0,8}) (?:受阻 )?· ", e.get("note", ""))
                if step:
                    key = actor[0], int(step[1])
                    if (key, role) in names.team:
                        bindings[actor] = key
            label = names.developer(bindings.get(actor, actor))
        else:
            label = role_label(role)
        if i >= start:
            # 按操作类型展示历史控制记录，保留原始记录及用户备注。
            item = dict(e, role=label)
            if e.get("control") in ("terminate", "reopen"):
                item["note"] = _CONTROL_NOTES[e["control"]]
            yield item


def string(n, desc=""):
    return dict(type="string", minLength=1, maxLength=n, description=desc)


def integer(minimum=1, **more):
    return dict(type="integer", minimum=minimum, **more)


def tool(name, desc, required, **fields):
    return dict(name=TOOL_PREFIX + name, description=desc, inputSchema=dict(
        type="object", properties=fields, required=required, additionalProperties=False))


ACTOR = dict(agent=string(24, "Codex、DSH 或其他客户端名"),
             ref=string(180, "真实会话 ID，Codex 用 UUID。人工操作用 Local 和本地署名。"))
TOOLS = [
    tool("list", "每次列 20 个任务，after 为上一页末尾 ID。传 id 查详情和最近 8 条交接，after 改为交接序号。", [],
         id=integer(), after=integer(0)),
    tool("create", "仅登记任务。提供 prompt 自动整理名称和验收，或同时提供 title 和 check。高影响单独设 high。",
         ["agent", "ref"], **ACTOR, prompt=string(4000, "完整任务要求，不能与 title、check 同传"),
         title=string(56), check=string(700, "范围、成功条件、禁区"),
         high=dict(type="boolean"), parent=integer(description="实施中父任务 ID，子任务独立验收"),
         depends_on=dict(type="array", items=integer(), minItems=1, maxItems=12, uniqueItems=True,
                         description="同一父任务下已有的前置任务 ID，全部按版本验收后才可领取")),
    tool("step", "按最新 rev 推进。claim 领取任务，release 停写，submit 交付，approve 独立复验，reject 退回，"
         "inspect/audit 独立监督，finish 由统筹验收，note 直接交接，flag 升级风险。仅登记可见依据。",
         ["id", "rev", "action", "agent", "ref", "note"], **ACTOR, id=integer(), rev=integer(),
         action=dict(type="string", enum=list(ACTIONS)[1:]), note=string(700, "版本、证据和下一步"),
         reply_to=integer(description="note 可指定承接的事件序号"), role=string(24, "note 的角色"),
         sources=dict(type="array", items=integer(), minItems=1, maxItems=12, uniqueItems=True,
                      description="note 承接的本任务事件序号，与 reply_to 二选一"),
         artifact=string(160, "submit 可绑定产物标识，requires_artifact 时必填。approve/audit/finish 须回传核对的标识"),
         delivery=integer(description="已绑定时，approve/audit/finish 须指明本任务对应的 submit 序号，区别于 rev"),
         scope=string(140, "claim 独占的逻辑范围名，跨任务同名互斥，L0 除外")),
]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def validate(name, args):
    spec = next((t["inputSchema"] for t in TOOLS if t["name"] == name), None)
    require(spec and isinstance(args, dict), "未知工具或无效参数")
    # 兼容已经保存的旧版调用。新客户端不再收到手选协作方式的字段。
    if name == TOOL_PREFIX+"create" and "level" in args:
        spec = dict(spec, properties=dict(spec["properties"], level=integer(0, maximum=3)))
    require(not (args.keys() - spec["properties"].keys()), "有不支持的参数")
    if name == TOOL_PREFIX+"create":
        if "prompt" in args:
            require(not ({"title","check","level"} & args.keys()), "提供提示词后不能同时指定名称、验收条件或协作方式")
        else:
            require("title" in args and "check" in args, "请提供提示词，或同时填写任务名称和验收条件")
    for key in spec["required"]:
        require(key in args, "缺少 " + key)
    data = args.copy()
    for key, value in args.items():
        s = spec["properties"][key]
        if s["type"] == "integer":
            ok = type(value) is int and s["minimum"] <= value <= s.get("maximum", 2**63-1)
        elif s["type"] == "boolean":
            ok = type(value) is bool
        elif s["type"] == "array":
            ok = (isinstance(value, list) and s["minItems"] <= len(value) <= s["maxItems"]
                  and all(type(n) is int and 1 <= n <= 2**63-1 for n in value)
                  and len(set(value)) == len(value))
        else:
            ok = (isinstance(value, str) and value.strip() and "\0" not in value and
                  (value in s["enum"] if "enum" in s else len(value.encode("utf-16-le")) <= 2*s["maxLength"]))
            if ok:
                data[key] = value.strip()
        require(ok, key + " 无效或过长")
    if "agent" in data:
        key = data["agent"].casefold()
        data["agent"] = {"codex": "Codex", "dsh": "DSH"}.get(key, data["agent"])
        pattern = r"[\da-fA-F]{8}(?:-[\da-fA-F]{4}){3}-[\da-fA-F]{12}" if key == "codex" else r"[-A-Za-z0-9_.@+~]{1,180}"
        require(re.fullmatch(pattern, data["ref"], re.ASCII), "请使用真实会话 ID，Codex 需 UUID")
    return data


def event(t, a, action, **metadata):
    _, role = ACTIONS[action]
    if t["level"] == 0 and action in ("claim", "submit", "release"):
        role = "分析"
    rev = len(t["events"])
    if "sources" in a:
        require("reply_to" not in a, "请在 sources 与 reply_to 中选择一项")
        require(max(a["sources"]) <= rev, "承接序号不存在")
        if len(a["sources"]) > 1:
            metadata["sources"] = a["sources"]
        reply = a["sources"][-1]
    else:
        reply = a.get("reply_to", rev)
    if "sources" in a or "reply_to" in a:
        metadata["linked"] = True
    require(reply <= rev, "承接序号不存在")
    t["events"].append(dict(seq=rev+1, parent=reply, action=action, role=a.get("role", role),
                            agent=a["agent"], ref=a["ref"], note=a.get("note", t["check"]),
                            at=datetime.now(timezone.utc).isoformat(timespec="microseconds"), **metadata))


def subtree(db, task_id):
    if _listed(db, "task_trash", task_id):
        return []
    rows = db.execute("""WITH RECURSIVE tree(id) AS (
        SELECT ? UNION ALL SELECT tasks.id FROM tasks JOIN tree ON tasks.parent=tree.id)
        SELECT data FROM tasks JOIN tree USING(id) ORDER BY id""", (task_id,))
    return [json.loads(row[0]) for row in rows]


def save(db, t):
    db.execute("UPDATE tasks SET parent=?,state=?,scope=?,data=? WHERE id=?",
               (t["parent"], t["state"], t["scope"], json.dumps(t, ensure_ascii=False), t["id"]))


def current_delivery(t):
    # 退回或升级风险立即失效。普通留言会推进 rev，但不改变交付序号。
    if t["state"] in ("review", "audit", "accept", "done"):
        last = next((e for e in reversed(t["events"]) if e["action"] == "submit"), None)
        if last and "artifact" in last:
            return dict(delivery=last["seq"], artifact=last["artifact"])
    return {}


def needs_version(t):
    return t.get("requires_artifact") or t["level"] == 3 or t["high"] or bool(t.get("depends_on"))


def mark_version_required(db, t):
    if not t.get("requires_artifact"):
        t["requires_artifact"] = True
        save(db, t)


def source_delivery(t):
    proof = current_delivery(t)
    if t["state"] == "done":
        final = t["events"][-1]
        if final["action"] != "finish" or not proof.items() <= final.items():
            return {}
    return proof


def pending(ids, receipts):
    """任务和计划步骤共用放行规则。仅认可上层校验过的验收凭据或完成回执。"""
    return [i for i in ids if i not in receipts]


def dependencies(t, db, detail=False):
    """只信任同级任务最终验收的产物。前置不可后加，已验收任务不可换版。"""
    ids = t.get("depends_on", [])
    if not ids or db is None:
        return ids, []
    slots = ",".join("?" for _ in ids)
    rows = db.execute(f"SELECT id,data FROM tasks WHERE parent=? AND state='done' AND id IN ({slots})",
                      (t["parent"], *ids))
    accepted = {}
    for ident, raw in rows:
        source = json.loads(raw)
        proof = source_delivery(source)
        if proof and source["state"] == "done":
            accepted[ident] = dict(id=ident, **proof)
            if detail:
                submitted = source["events"][proof["delivery"]-1]
                note = submitted["note"]
                if (submitted["agent"] == "Local" and submitted["ref"].startswith("run-")
                        and note.startswith("基线 ")):
                    # 自动回执的前两行是本机用量和产物路径。只把实际结论交给下游。
                    note = note.partition("\n")[2].partition("\n")[2]
                accepted[ident].update(title=source["title"], note=note)
    return pending(ids, accepted), [accepted[i] for i in ids if i in accepted]


def rejected_artifacts(t):
    for e in t["events"]:
        if e["action"] == "reject" and e.get("artifact"):
            yield e["artifact"]
        if e.get("cross_verdict") == "reject":
            yield e["cross_artifact"]


def delivery_fields(t, a):
    fields = {k: a[k] for k in ("delivery", "artifact") if k in a}
    if a["action"] == "submit":
        require("delivery" not in fields, "交付序号由系统生成")
        require("artifact" in fields or not needs_version(t), "本次交付须填写产物版本 artifact")
        if fields:
            if fields["artifact"].startswith("sha256:"):
                require(fields["artifact"] not in rejected_artifacts(t), "返工没有进展，不能重复交付已退回的内容")
            fields["delivery"] = len(t["events"])+1
            t["requires_artifact"] = True
    elif a["action"] in ("approve", "audit", "finish", "reject"):
        current = current_delivery(t)
        if a["action"] == "reject" and not fields:
            return current
        require(fields == current, "请核对最近一次交付的 delivery 和 artifact")
    else:
        require(not fields, "当前操作不能指定交付序号或产物标识")
    return fields


def change(t, a, db, recover=False, *, contributor=False, independent=False):
    state, action = t["state"], a["action"]
    require(not t.get("control"), "任务已暂停或取消，不能操作")
    actor = [a["agent"].casefold(), a["ref"].casefold()]
    require(a["rev"] == len(t["events"]), f"版本已变，请先刷新 {TOOL_PREFIX}list")
    require(state != "done" and action in NEXT[state]+["note", "flag"], "当前状态不能执行此操作")
    require(action == "note" or not {"role", "reply_to", "sources"}.intersection(a), "仅 note 可设置角色和上游")
    require(action == "claim" or "scope" not in a, "仅 claim 可设置独占范围")
    if action in ("claim", "submit") and t.get("depends_on"):
        waiting, _ = dependencies(t, db)
        require(not waiting, "请先按版本验收前置任务 " + "、".join(f"#{i}" for i in waiting))
    metadata = delivery_fields(t, a)
    if contributor:
        require(state == "active", "仅在任务执行期间登记实际工作会话")
        metadata["contributor"] = True
    if contributor or action in ("inspect", "audit", "approve", "reject", "claim"):
        family = subtree(db, t["root"])
        if action == "inspect":
            by_id = {m["id"]: m for m in family}
            parent = t["parent"]
            while parent:
                require(by_id[parent]["state"] not in ("hold", "stopping"), "上游任务须先停写并完成开工核验")
                parent = by_id[parent]["parent"]
        if action not in ("inspect", "audit"):
            require(all(actor not in m["supervisors"] for m in family), "监督不能兼任任务树中的执行或评审")
    if (contributor or action == "claim") and actor not in t["authors"]:
        t["authors"].append(actor)
    if action in ("inspect", "audit"):
        require(all(actor not in [m["lead"]]+m["authors"]+m["reviewers"] for m in family),
                "监督须独立于整个任务树中的统筹、实施和评审会话")
        if actor not in t["supervisors"]:
            t["supervisors"].append(actor)
        t["state"] = "ready" if action == "inspect" else "accept"
    elif action == "claim":
        if t["level"]:
            scope = a.get("scope", "").casefold()
            require(scope, "请用 scope 指定独占范围名")
            holder = db.execute("SELECT id FROM tasks WHERE scope=?", (scope,)).fetchone()
            if holder:
                raise ValueError(f"范围已被领取，占用任务 #{holder[0]}")
            t["scope"] = scope
            metadata["scope"] = scope
        t.update(owner=actor, state="active")
    elif action in ("submit", "release"):
        if recover:
            require(actor == t["lead"] and action == "release", "仅原统筹会话可依据外部停写证据收回范围")
            metadata["recovered"] = True
            a = dict(a, role="统筹", note="已确认终止并收回权限 · "+a["note"])
        else:
            require(actor == t["owner"], "只能由当前执行会话交付或确认停写")
        if action == "submit":
            require(not db.execute("SELECT 1 FROM tasks WHERE parent=? AND state!='done'", (t["id"],)).fetchone(),
                    "请先验收子任务")
            if independent:
                t["independent"] = True
            review = t["level"] >= 2 or t["high"] or t["returns"] or t.get("independent")
            state = "review" if review else "accept"
        else:
            state = "hold" if t["high"] else "ready"
        t.update(owner=None, scope=None, state=state)
    elif action in ("approve", "reject"):
        if action == "approve" or actor != t["lead"]:
            require(all(actor not in m["authors"] for m in subtree(db, t["id"])), "参与实现的会话不能复核自己的工作")
            if actor not in t["reviewers"]:
                t["reviewers"].append(actor)
        if action == "reject":
            t["returns"] += 1
            t["high"] |= t["returns"] >= 2
            t["state"] = "hold" if t["high"] else "ready"
        else:
            t["state"] = "audit" if t["high"] else "accept"
    elif action == "flag":
        # 保留原占用，必须等在任会话明确停写。
        t.update(high=True, state="stopping" if t["owner"] else "hold")
        for child in subtree(db, t["id"])[1:]:
            if child["state"] != "done":
                # 上游风险升级取代单任务暂停。只能经独立监督重新放行，不能按原断点自行继续。
                child.pop("control", None)
                child.update(high=True, state="stopping" if child["owner"] else "hold")
                event(child, dict(a, note=f"上游 #{t['id']} 升级风险 · "+a["note"]), "flag")
                save(db, child)
    elif action == "finish":
        require(actor == t["lead"], "请由原统筹会话验收")
        t["state"] = "done"
    event(t, a, action, **metadata)


def control_rev(t):
    """普通留言允许跨版本跟进，暂停、恢复等控制记录必须使旧操作失效。"""
    return next(e["seq"] for e in reversed(t["events"]) if e["action"] != "note"
                or e.get("contributor") or e.get("planned_level") or e.get("control"))


def run_status(task):
    """只改变展示。普通备注不能盖住中断原因，也不能把手动交还误报成运行失败。"""
    if task.get("control") or task["state"] not in ("ready", "review"):
        return {}
    for event in reversed(task["events"]):
        if event.get("control") in ("delete", "restore"):
            continue
        if (event["action"] in ("release", "note") and event["agent"] == "Local"
                and re.fullmatch(r"run-[0-9a-f]{16}", event["ref"]) and event["note"].startswith("运行停止")):
            kind = "needs_input" if "待补充 · " in event["note"] else "interrupted"
            return dict(interruption=kind, interruption_seq=event["seq"])
        if event["action"] != "note" or event.get("control") or event.get("contributor"):
            break
    return {}


def automatic_claim(t):
    return next((e.get("automatic", False) for e in reversed(t["events"]) if e["action"] == "claim"), False)


def summary(t, db=None, *, detail=False):
    out = {k: t[k] for k in ("id", "title", "parent", "state", "level", "high", "returns", "scope", "owner")}
    if t.get("route_reason"):
        out["route_reason"] = t["route_reason"]
    if detail and t["state"] == "active" and automatic_claim(t):
        out["automatic_claim"] = True
    if detail and t["returns"]:
        out["rejected_artifacts"] = list(rejected_artifacts(t))
    if detail:
        for key in ("prompt", "deliverable"):
            if key in t:
                out[key] = t[key]
        if t.get("launch_issue") and len(t["events"]) == 1:
            out["launch_issue"] = t["launch_issue"]
    if t.get("team") and t["state"] == "active":
        out["team"] = t["team"]
    if t.get("independent"):
        out["independent"] = True
    if needs_version(t):
        out["requires_artifact"] = True
    waiting, inputs = dependencies(t, db, detail)
    actions = [action for action in NEXT[t["state"]] if not waiting or action not in ("claim", "submit")]
    if t.get("control"):
        out["control"] = t["control"]
        actions = []
    return dict(out, rev=len(t["events"]), control_rev=control_rev(t), level_name=LEVELS[t["level"]],
                next=actions, depends_on=t.get("depends_on", []), waiting_for=waiting, inputs=inputs,
                **current_delivery(t))


def read(db, task_id, *, trashed=False):
    require(_listed(db, "task_trash", task_id) == trashed, "任务不存在")
    row = db.execute("SELECT data FROM tasks WHERE id=?", (task_id,)).fetchone()
    require(row, "任务不存在")
    return json.loads(row[0])


def has_table(db, name):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())


def _listed(db, name, task_id):
    return has_table(db, name) and bool(db.execute(f"SELECT 1 FROM {name} WHERE task=?", (task_id,)).fetchone())


def visible_tasks(db, after=0, *, newest=False):
    """兼容旧库。归档以整棵任务树为单位，原始记录仍可按编号追溯。"""
    if not has_table(db, "tasks"):
        return ()
    query = "SELECT data FROM tasks WHERE id>?"
    for table in ("task_archive", "task_trash"):
        if has_table(db, table):
            query += f" AND id NOT IN (SELECT task FROM {table})"
    return db.execute(query+(" ORDER BY id DESC" if newest else " ORDER BY id LIMIT 20"), (after,))


@contextmanager
def _run_directory(path, ident):
    """逐层打开任务目录。拒绝跟随链接或与独立运行进程争用锁。"""
    import fcntl
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    with ExitStack() as stack:
        try:
            parent = os.open(path.with_suffix(".runs"), flags)
            stack.callback(os.close, parent)
            folder = os.open(str(ident), flags, dir_fd=parent)
            stack.callback(os.close, folder)
        except FileNotFoundError:
            yield None
            return
        locked = None
        try:
            lock = os.open(".lock", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
        except FileNotFoundError:
            pass
        else:
            stack.callback(os.close, lock)
            locked = os.fstat(lock)
            require(stat.S_ISREG(locked.st_mode) and locked.st_nlink == 1, "任务运行锁无效")
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("该任务仍有运行中的会话，请稍后重试") from None
        yield parent, folder, locked


def _unlink_delivery(folder, name, digest):
    """只删除仍匹配提交摘要的单链接常规文件。读取上限与交付预览相同。"""
    if not digest:
        return False
    with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder), "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 5*1024*1024:
            return False
        if hashlib.sha256(stream.read(info.st_size + 1)).hexdigest() != digest:
            return False
        current = os.stat(name, dir_fd=folder, follow_symlinks=False)
        if not os.path.samestat(info, current) or info.st_ctime_ns != current.st_ctime_ns:
            return False
        os.unlink(name, dir_fd=folder)
        return True


def _clean_delivery(path, ident, original, deliveries):
    """只清理本任务在本地生成的交付文件，不解析记录里的路径或递归删除目录。"""
    with _run_directory(path, ident) as pair:
        if pair is None:
            return
        parent, folder, locked = pair
        require(os.path.samestat(original, os.fstat(folder)), "任务目录已变化")
        incomplete = False
        for name in os.listdir(folder):
            match = re.fullmatch(r"(run-[0-9a-f]{16}-[0-9a-f]{16})\.(?:md|patch)", name)
            if not match:
                continue
            try:
                if not _unlink_delivery(folder, name, deliveries.get(match[1])):
                    incomplete = True
            except OSError:
                incomplete = True
        if locked and not locked.st_size:
            current = os.stat(".lock", dir_fd=folder, follow_symlinks=False)
            if not current.st_size and current.st_nlink == 1 and os.path.samestat(locked, current):
                os.unlink(".lock", dir_fd=folder)
        require(not incomplete, "部分交付文件已变化或无法清理")
        # 老任务目录可能包含独立的 Codex 本地历史或用户文件，始终保留。
        if not os.listdir(folder) and os.path.samestat(original, os.stat(str(ident), dir_fd=parent, follow_symlinks=False)):
            os.rmdir(str(ident), dir_fd=parent)


class Board:
    def __init__(self, path):
        self._path = path

    @property
    def path(self):
        return check_store(self._path)

    def prompt_receipt(self, key, known=None):
        """任务暂停、终止或移出回收站后，旧回执不能再表示正在执行。"""
        if not self.path.is_file():
            return (None, None, None, False) if known else None
        with closing(task_db(self.path.absolute().as_uri()+"?mode=rw", uri=True)) as db:
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            if known:
                signature, ident, rev = known
            else:
                if not has_table(db, "prompt_receipts"):
                    return
                receipt = db.execute("SELECT signature,task FROM prompt_receipts WHERE key=?", (key,)).fetchone()
                if not receipt:
                    return
                signature, ident = receipt
                rev = None
            row = db.execute("SELECT state FROM tasks WHERE id=?", (ident,)).fetchone()
            if not row:
                return None, None, None, False
            state = row[0]
            if _listed(db, "task_trash", ident):
                state = "trash"
            elif _listed(db, "task_archive", ident):
                state = "archive"
            # 取消归档不留索引行，但任务仍为已完成。恢复后新发起的执行不受旧事件影响。
            reusable = rev is not None and state not in ("trash", "archive", "done")
            if reusable:
                data, = db.execute("SELECT data FROM tasks WHERE id=?", (ident,)).fetchone()
                reusable = not any(e.get("control") in ("pause","terminate","restore")
                                   for e in json.loads(data)["events"][rev:])
            return signature, ident, state, reusable

    def control(self, ident, rev, action):
        """已停写的单任务控制。保留工作状态与断点，用调度记录推进版本。"""
        require(type(ident) is int and 0 < ident < 2**63 and self.path.is_file(), "任务编号无效")
        require(type(rev) is int and rev > 0, "任务版本无效")
        require(isinstance(action, str) and action in _CONTROL_NOTES, "任务控制操作无效")
        with closing(task_db(self.path.absolute().as_uri()+"?mode=rw", uri=True)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            require(has_table(db, "tasks"), "任务不存在")
            t = read(db, ident, trashed=action == "restore")
            require(len(t["events"]) == rev, "任务版本已变，请刷新后重试")
            require(not _listed(db, "task_archive", ident), "已归档任务须先取消归档")
            require(not t["owner"] and not t["scope"] and t["state"] not in ("active", "stopping"),
                    "请先确认执行会话已停写并释放占用")
            require(not db.execute("SELECT 1 FROM tasks WHERE parent=?", (ident,)).fetchone(),
                    "已拆分的父任务不能单独操作")
            if action in ("delete", "restore", "terminate", "reopen"):
                require(not t["parent"], "子任务仅支持暂停和恢复")
            if action in ("pause", "terminate"):
                require(t["state"] in ("ready", "review"), "仅待执行或待复核的任务可以暂停或取消")
                require(not t.get("control") or action == "terminate" and t["control"] == "paused",
                        "任务已暂停或取消")
                t["control"] = "paused" if action == "pause" else "terminated"
            elif action in ("resume", "reopen"):
                expected = "paused" if action == "resume" else "terminated"
                require(t["state"] in ("ready","review") and t.get("control") == expected,
                        "任务状态已变化，请刷新后重试")
                del t["control"]
            event(t, dict(agent="Local", ref="control", role="调度", note=_CONTROL_NOTES[action]), "note", control=action)
            if action == "delete":
                db.execute("CREATE TABLE IF NOT EXISTS task_trash(task INTEGER PRIMARY KEY,rev INTEGER,title TEXT,at TEXT)")
                db.execute("INSERT INTO task_trash VALUES(?,?,?,?)", (ident,rev+1,t["title"],t["events"][-1]["at"]))
            elif action == "restore":
                db.execute("DELETE FROM task_trash WHERE task=?", (ident,))
            save(db, t)
            return dict(id=ident, rev=len(t["events"]), state=t["state"], control=t.get("control"))

    def trash(self):
        """只读回收站索引，不加载已删除任务的会话和交付内容。"""
        if not self.path.is_file():
            return []
        with closing(task_db(self.path.absolute().as_uri()+"?mode=rw", uri=True)) as db:
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            if not has_table(db, "task_trash"):
                return []
            rows = db.execute("SELECT task,rev,title,at FROM task_trash ORDER BY at DESC,task DESC")
            return [dict(id=i, rev=rev, title=title, at=at) for i,rev,title,at in rows]

    def purge(self, items, *, running=()):
        """校验整批确认快照后一次性删除。任务库成功提交后再清理独立交付文件。"""
        require(isinstance(items, list) and 0 < len(items) <= 10000, "请确认要永久删除的任务，每次最多一万项")
        requested = {}
        for item in items:
            require(isinstance(item, dict) and set(item) == {"id", "rev"} and
                    all(type(n) is int and 0 < n < 2**63 for n in item.values()), "请核对任务编号和版本")
            ident = item["id"]
            require(ident not in requested, "任务编号重复")
            require(ident not in running, "请等待任务停止")
            requested[ident] = item["rev"]
        require(self.path.is_file() and not self.path.is_symlink() and not self.path.parent.is_symlink()
                and self.path.stat().st_nlink == 1, "请检查任务库路径")
        folders = {}
        result = dict(removed=list(requested))
        with closing(task_db(self.path.absolute().as_uri()+"?mode=rw", uri=True)) as db, db:
            db.execute("PRAGMA secure_delete=ON")
            db.execute("BEGIN IMMEDIATE")
            require(has_table(db, "task_trash") and has_table(db, "tasks"), "回收站中没有该任务")
            parents = {row[0] for row in db.execute("SELECT DISTINCT parent FROM tasks WHERE parent IS NOT NULL")}
            for ident, rev in requested.items():
                t = read(db, ident, trashed=True)
                row = db.execute("SELECT rev FROM task_trash WHERE task=?", (ident,)).fetchone()
                require(row == (rev,) and len(t["events"]) == rev and t["events"][-1].get("control") == "delete",
                        "任务版本已变，请重新打开回收站")
                require(t["id"] == ident and not t["parent"] and ident not in parents and
                        not _listed(db, "task_archive", ident), "只能永久删除回收站中的独立任务")
                require(not t["owner"] and not t["scope"] and t["state"] not in ("active", "stopping"),
                        "请等待执行会话停止")
                if os.name != "posix":
                    require(not (self.path.with_suffix(".runs") / str(ident)).exists(),
                            "当前平台无法安全清理任务运行目录")
                    continue
                try:
                    with _run_directory(self.path, ident) as pair:
                        if pair:
                            deliveries = {e["ref"]+"-"+e["artifact"][7:23]: e["artifact"][7:]
                                          for e in t["events"] if e["action"] == "submit" and e["agent"] == "Local"
                                          and re.fullmatch("sha256:[0-9a-f]{64}", e.get("artifact", ""))}
                            folders[ident] = os.fstat(pair[1]), deliveries
                except OSError:
                    raise ValueError("无法安全打开任务运行目录，请检查权限或符号链接") from None
            # 旧库的 INTEGER PRIMARY KEY 会重用刚删除的最大编号。只记编号上界，不留任务内容。
            db.execute("CREATE TABLE IF NOT EXISTS task_sequence(slot INTEGER PRIMARY KEY, last_id INTEGER NOT NULL)")
            db.execute("""INSERT INTO task_sequence VALUES(1,?) ON CONFLICT(slot)
                          DO UPDATE SET last_id=max(last_id,excluded.last_id)""", (max(requested),))
            db.execute("CREATE TEMP TABLE selected(task INTEGER PRIMARY KEY)")
            db.executemany("INSERT INTO selected VALUES(?)", ((i,) for i in requested))
            if has_table(db, "prompt_receipts"):
                # 只留随机请求编号的摘要，防止旧窗口在清空后重建任务。
                db.execute("UPDATE prompt_receipts SET task=NULL,signature=NULL WHERE task IN (SELECT task FROM selected)")
            for table in ("run_progress", "role_sessions", "practice_samples", "task_trash"):
                if has_table(db, table):
                    db.execute(f"DELETE FROM {table} WHERE task IN (SELECT task FROM selected)")
            if has_table(db, "practice_methods"):
                from practice import forget_tasks
                forget_tasks(db, requested)
            db.execute("DELETE FROM tasks WHERE id IN (SELECT task FROM selected)")
        for ident, (original, deliveries) in folders.items():
            try:
                _clean_delivery(self.path, ident, original, deliveries)
            except (OSError, ValueError):
                result["cleanupIncomplete"] = True
        return result

    def archive(self, task_id=None, *, restore=False):
        require(type(restore) is bool, "恢复标记无效")
        if task_id is None:
            require(not restore, "恢复需要任务编号")
            if not self.path.is_file():
                return []
            with closing(task_db(self.path.absolute().as_uri()+"?mode=ro", uri=True)) as db:
                if not has_table(db, "task_archive"):
                    return []
                rows = db.execute("""SELECT t.id,t.data,a.at,COUNT(*) FROM task_archive a
                    JOIN tasks t ON t.id=a.root GROUP BY a.root ORDER BY a.at DESC""")
                return [dict(id=i, title=json.loads(d)["title"], at=at, count=n) for i,d,at,n in rows]
        require(type(task_id) is int and 0 < task_id < 2**63 and self.path.is_file(), "任务编号无效")
        with closing(task_db(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            family = subtree(db, task_id) if has_table(db, "tasks") else []
            require(family and not family[0]["parent"], "请指定顶层任务")
            require(all(t["state"] == "done" for t in family), "仅可归档整组已验收任务")
            db.execute("CREATE TABLE IF NOT EXISTS task_archive(task INTEGER PRIMARY KEY, root INTEGER, at TEXT)")
            archived = db.execute("SELECT 1 FROM task_archive WHERE task=?", (task_id,)).fetchone()
            require(bool(archived) == restore, "归档状态已变化，请刷新")
            if restore:
                db.execute("DELETE FROM task_archive WHERE root=?", (task_id,))
            else:
                at = datetime.now(timezone.utc).isoformat()
                db.executemany("INSERT INTO task_archive VALUES(?,?,?)", ((t["id"],task_id,at) for t in family))
            return dict(id=task_id, count=len(family), archived=not restore)

    def invoke(self, name, args, *, recover=False, contributor=False, independent=False, follow_notes=False,
               review_detail=None, team=None, cross=None, planned_level=None, inference=None, launch=None, launch_issue=None,
               receipt=None, reclaim_owner=None, completion=None):
        a = validate(name, args)
        action = name.removeprefix(TOOL_PREFIX)
        require(not recover or a.get("action") == "release", "恢复操作只接受 release")
        require(not contributor or a.get("action") == "note", "登记工作会话只接受 note")
        require(not independent or a.get("action") == "submit", "强制独立复核只接受 submit")
        require(completion is None or follow_notes and a.get("action") == "approve" and inference is not None,
                "自动完成只接受执行器的独立复核结果")
        require(review_detail is None or a.get("action") in ("approve", "reject")
                or (follow_notes and contributor and a.get("role") in ("验收设计", "互测")), "仅复核可补充完整证据")
        if not self.path.exists():
            if action == "list" and "id" not in a:
                return {"tasks": []}
            require(action == "create", "任务不存在")
            if self.path.parent.name == ".agent-ensemble":
                project_dir(self.path.parent.parent)
            else:
                self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with closing(task_db(self.path)) as db, db:
            if action == "create":
                db.execute("CREATE TABLE IF NOT EXISTS tasks (id INTEGER PRIMARY KEY, parent INTEGER, "
                           "state TEXT, scope TEXT UNIQUE, data TEXT)")
            db.execute("BEGIN" if action == "list" else "BEGIN IMMEDIATE")
            if action == "list":
                if "id" not in a:
                    rows = visible_tasks(db, a.get("after", 0))
                    return {"tasks": [summary(json.loads(r[0]), db) for r in rows]}
                t = read(db, a["id"])
                start = a.get("after", max(0, len(t["events"])-8))
                children = db.execute("SELECT id,state FROM tasks WHERE parent=?", (t["id"],))
                progress = resume_info(db, t)
                return dict(summary(t, db, detail=True), **progress, check=t["check"], lead=t["lead"],
                            children=dict(children), events=list(display_events(t, start, 8)))
            if action == "create":
                high = a.get("high", False)
                lead = [a["agent"].casefold(), a["ref"].casefold()]
                ids = a.get("depends_on", [])
                require(not ids or "parent" in a, "仅子任务可指定前置任务")
                if "parent" in a:
                    parent = read(db, a["parent"])
                    require(not parent.get("control") and parent["state"] == "active" and lead in (parent["lead"], parent["owner"]),
                            "父任务执行期间，仅统筹或当前执行会话可拆分任务")
                    high |= parent["high"]
                    mark_version_required(db, parent)
                    # 只有此前创建的兄弟任务可作为前置，不允许自环、祖先或跨树依赖。
                    for ident in ids:
                        source = read(db, ident)
                        require(source["parent"] == parent["id"], "前置任务必须同属一个父任务")
                        require(not source.get("control"), "不能引用已暂停或已取消的前置任务")
                        if source["state"] in ("review", "audit", "accept", "done"):
                            require(source_delivery(source), f"前置任务 #{ident} 缺少一致的交付版本，请选用有版本的任务")
                        else:
                            mark_version_required(db, source)
                if "prompt" in a:
                    high |= prompt_risk(a["prompt"])
                    level, reason = infer_route(a["prompt"], "", high, len(ids))
                    # 只读建议不应显示为「局部修改」。保留跨模块和有风险任务的复核要求。
                    if launch and launch[0] == "read" and level == 1:
                        level, reason = 0, "本次只提供分析或建议，不生成补丁"
                    a["title"], a["check"] = prompt_fields(a["prompt"], level)
                else:
                    level, reason = infer_route(a["title"], a["check"], high, len(ids))
                if has_table(db, "task_sequence"):
                    previous = db.execute("""SELECT max(last_id,coalesce((SELECT max(id) FROM tasks),0))
                                             FROM task_sequence WHERE slot=1""").fetchone()[0]
                    require(previous < 2**63 - 1, "任务编号已用尽")
                    task_id = previous + 1
                    db.execute("INSERT INTO tasks(id) VALUES(?)", (task_id,))
                else:
                    task_id = db.execute("INSERT INTO tasks DEFAULT VALUES").lastrowid
                if receipt is not None:
                    # 与创建任务同一事务。即使进程在启动执行器前退出，重试也只能找回原任务。
                    db.execute("""CREATE TABLE IF NOT EXISTS prompt_receipts (
                                  key BLOB PRIMARY KEY, signature BLOB, task INTEGER) WITHOUT ROWID""")
                    inserted = db.execute("INSERT OR IGNORE INTO prompt_receipts VALUES(?,?,?)", (*receipt, task_id))
                    require(inserted.rowcount == 1, "该请求已提交，请核对原任务")
                t = dict(id=task_id, parent=a.get("parent"), root=parent["root"] if "parent" in a else task_id,
                         upstream=len(parent["events"]) if "parent" in a else 0, depends_on=ids,
                         lead=lead, title=a["title"], check=a["check"],
                         level=a.get("level", level), high=high, state="hold" if high else "ready", returns=0,
                         owner=None, scope=None, authors=[], reviewers=[], supervisors=[], events=[])
                if "prompt" in a:
                    t["prompt"] = a["prompt"]
                    if launch:
                        t["deliverable"] = launch[1]
                        if launch_issue:
                            t["launch_issue"] = launch_issue
                if "level" not in a or a["level"] == level:
                    t["route_reason"] = reason
                event(t, a, "create")
            else:
                t = read(db, a["id"])
                if reclaim_owner is not None:
                    # 新建子任务不会修改父任务版本，必须在释放范围的写事务里检查。
                    require(a["rev"] == len(t["events"]), "任务版本已变，请刷新")
                    require(recover and t["state"] == "active" and not t["high"] and not t["parent"]
                            and t["owner"] == ["local", reclaim_owner] and automatic_claim(t)
                            and (not t["level"] or t["scope"] == f"run/{t['id']}")
                            and not db.execute("SELECT 1 FROM tasks WHERE parent=?", (t["id"],)).fetchone(),
                            "只可收回原项目中异常停止的独立自动任务")
                if launch:
                    require(follow_notes and a["action"] == "claim" and a["rev"] == len(t["events"]),
                            "版本已变，请刷新后重新执行")
                    t["deliverable"] = launch[1]
                    t.pop("launch_issue", None)
                # 仅本机执行器可在事务内跨过普通留言。外部调用仍须提交完整的最新 rev。
                if follow_notes:
                    if a["action"] != "release":
                        require(not db.execute("SELECT 1 FROM tasks WHERE parent=?", (t["id"],)).fetchone(),
                                "已拆分子任务，停止自主执行")
                    if control_rev(t) <= a["rev"] <= len(t["events"]):
                        a["rev"] = len(t["events"])
                change(t, a, db, recover, contributor=contributor, independent=independent)
                if follow_notes and a["action"] == "claim":
                    t["events"][-1]["automatic"] = True
                if inference is not None:
                    require(follow_notes and a["action"] in ("note", "approve", "reject", "flag"),
                            "仅内部执行会话可以登记模型记录")
                    t["events"][-1]["inference"] = inference
                if planned_level is not None and planned_level > t["level"]:
                    require(follow_notes and t["state"] == "active" and a["action"] == "note"
                            and 0 < t["level"] < planned_level <= 3, "不能更改只读范围或撤销复核")
                    t.update(level=planned_level, route_reason="规划发现多步依赖或额外复核要求")
                    t["events"][-1]["planned_level"] = planned_level
                if cross is not None:
                    require(follow_notes and contributor and a.get("role") == "互测", "互测证据限内部只读核验")
                    digest, verdict = cross
                    require(digest not in rejected_artifacts(t), "返工没有进展，不能重复互测已退回的内容")
                    t["events"][-1].update(cross_artifact=digest, cross_verdict=verdict)
                    t["requires_artifact"] = True
                    if verdict == "reject":
                        t["returns"] += 1
                        if t["returns"] >= 2:
                            t.update(high=True, state="stopping")
                if team is not None:
                    require(follow_notes and a["action"] == "note" and t["state"] == "active", "仅执行中可更新模块分工")
                    t["team"] = t["events"][-1]["team"] = team
                elif t["state"] != "active":
                    t.pop("team", None)
                if review_detail is not None:
                    t["events"][-1]["review_detail"] = review_detail
                if completion is not None:
                    # 复核与完成在同一次写事务内提交。原统筹、交付文件或任务树变化时整体回滚。
                    from conversations import delivery
                    ref, note = completion
                    require(not t["high"] and not t["parent"] and automatic_claim(t) and t["state"] == "accept",
                            "此任务须按原协作流程验收")
                    proof = current_delivery(t)
                    require(proof and delivery(self.path, dict(t, **proof)), "交付文件已更改或缺失，不能自动完成")
                    change(t, dict(action="finish", agent="Local", ref=ref, note=note,
                                   rev=len(t["events"]), **proof), db)
                    t["events"][-1]["automatic"] = True
            save(db, t)
            return summary(t, db)

    def export(self, task_id):
        require(self.path.is_file(), "任务不存在")
        with closing(task_db(self.path)) as db:
            db.execute("BEGIN")
            tasks = subtree(db, task_id)
        require(tasks, "任务不存在")
        events = [(t, e) for t in tasks for e in display_events(t)]
        # 时钟回拨时仍确保同任务前序及父任务排在前面。
        times = {}
        for t, e in events:
            previous = (t["id"], e["seq"]-1) if e["seq"] > 1 else (t["parent"], t["upstream"])
            times[t["id"], e["seq"]] = max(e["at"], times.get(previous, ""))
        ordered = sorted(events, key=lambda pair: times[pair[0]["id"], pair[1]["seq"]])
        rows, ids = [], {}
        for t, e in ordered:
            item = {key: e[key] for key in ("agent", "ref", "parent", "role", "note")}
            if "inference" in e:
                item["inference"] = e["inference"]
            if e["parent"]:
                item["parent"] = ids[t["id"], e["parent"]]
                if "sources" in e:
                    item["sources"] = [ids[t["id"], n] for n in e["sources"]]
            elif t["id"] != task_id:
                item["parent"] = ids[t["parent"], t["upstream"]]
            ids[t["id"], e["seq"]] = len(rows)+1
            item["title"] = ACTIONS[e["action"]][0] + " · " + t["title"]
            rows.append(item)
        return rows
