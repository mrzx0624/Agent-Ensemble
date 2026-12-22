"""一次运行只读一次所选客户端的能力。策略不改客户端、写权限、验收门槛或预算。"""
import os
from pathlib import Path
import re

from projects import _index
from workflow import ROUTE_RULES

EFFORTS = ("low", "medium", "high", "xhigh", "max")
DSH = (("deepseek-flash", "low"), ("deepseek-flash", "high"),
       ("deepseek-v4-pro", "high"), ("deepseek-v4-pro", "max"), ("deepseek-v4-pro", "max"))
MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}")
# 常规和复杂任务的起始档位。每一步单独决策，验收不随预算降档。
BASE = {"规划": (1, 2), "分析": (0, 2), "开发": (1, 2), "协商": (0, 1),
        "验收设计": (2, 3), "互测": (1, 2), "评审": (2, 3)}


def complexity(level, goal):
    # 只读是权限边界。只读排查同样可能涉及跨模块、并发及回归风险。
    if level >= 2:
        return level
    text = " ".join(goal.lower().split())
    for n, _, pattern in ROUTE_RULES:
        if n and re.search(pattern, text, re.ASCII):
            return n if n >= 2 else level
    return level


def codex_catalog():
    """只用本机可见、支持推理档位的模型。不加载项目配置，不请求远端目录。"""
    try:
        home = Path(os.environ.get("CODEX_HOME") or Path.home()/".codex").expanduser()
        items = _index(home/"models_cache.json").get("models")
    except (OSError, ValueError, RuntimeError):
        return []
    choices = []
    if isinstance(items, list):
        for item in items:
            if not isinstance(item, dict) or item.get("visibility") != "list" or item.get("supported_in_api") is False:
                continue
            name, options = item.get("slug"), item.get("supported_reasoning_levels")
            if not isinstance(name, str) or not MODEL_ID.fullmatch(name) or not isinstance(options, list):
                continue
            levels = [EFFORTS.index(o["effort"]) for o in options
                      if isinstance(o, dict) and o.get("effort") in EFFORTS]
            if levels:
                priority = item.get("priority")
                choices.append((priority if type(priority) is int else 10000, name, levels))
    return sorted(choices, key=lambda item: item[0])


def codex_choice(catalog, rank):
    # 同类优先目录中靠前的模型。不从描述文字猜价格，未识别的系列按目录排序。
    def kind(name):
        if re.search(r"-(mini|luna)(-|$)", name):
            return 0
        return 1 if re.search(r"-sol(-|$)", name) else 2

    def score(item):
        family = kind(item[1])
        desired = min(2, rank)
        # 关键检查优先满足强度下限。普通步骤优先同类，缺少轻量模型时使用通用模型。
        gap = max(0, rank-max(item[2])) if rank >= 2 else max(0, min(item[2])-rank)
        return gap, abs(family-desired), family < desired

    _, model, levels = min(catalog, key=score)
    selected = min(levels, key=lambda n: (n < rank if rank >= 2 else n > rank, abs(rank-n)))
    return model, EFFORTS[selected]


class Router:
    def __init__(self):
        self.catalog = None
        self.history = {}

    def models(self, agent):
        """手动调整和自动分配共用这次运行的能力快照。"""
        if agent == "codex":
            if self.catalog is None:
                self.catalog = codex_catalog()
            return {name: [EFFORTS[i] for i in sorted(set(levels))] for _, name, levels in self.catalog}
        result = {}
        if agent == "dsh":
            for name, effort in dict.fromkeys(DSH):
                result.setdefault(name, []).append(effort)
        return result

    def choose(self, agent, role, level, *, step=0, merge=False, tight=False, strict=False, goal="",
               repair=False, clarified=False, finishing=False, preview=False):
        if agent == "external":
            return dict(model="", effort="", reason="模型与强度由外部程序管理")
        key = f"{agent}/{role}/{step}"
        prior = self.history.get(key)
        complex_task = level >= 2 or strict
        rank = BASE[role][complex_task]
        reasons = [("严格验收" if strict else ("只读调研", "局部任务", "回归风险", "跨模块")[level])+" · "+role]
        if level == 3 and role == "规划":
            rank = 3
            reasons.append("先核对模块边界")
        if strict and level == 3 and role == "评审":
            rank = 4
        # 只调整当前执行步骤，保留整项任务的验收强度与依赖关系。
        if goal and not merge:
            risk = complexity(0, goal)
            if risk >= 2 and rank < 2:
                rank = 2
                reasons.append("本步骤涉及回归风险")
            elif not risk and complex_task and not strict and any(
                    n == 1 and re.search(pattern, goal.lower(), re.ASCII) for n, _, pattern in ROUTE_RULES):
                rank = BASE[role][0]
                reasons.append("本步骤仅涉及局部调整")
        if merge:
            rank = max(rank, 2)
            reasons.append("汇合多项前置结果")
        after_consult = clarified and prior and not prior.get("clarified")
        if after_consult:
            rank = max(rank, prior["rank"])
            reasons.append("根据上游答复继续")
        elif repair or prior:
            last = prior["rank"] if prior else rank
            rank = min(4, max(2, rank, last+1))
            reasons.append("处理退回或验证失败" if repair else "同一步重新执行")
        elif not merge and role in ("协商", "分析", "开发"):
            if tight and rank:
                rank -= 1
                reasons.append("余量偏低，保留复核预算")
            elif finishing and role == "分析" and rank > 1:
                rank -= 1
                reasons.append("前置已完成，收尾核对")
        if agent == "codex":
            if self.catalog is None:
                self.catalog = codex_catalog()
            if not self.catalog:
                return dict(model="", effort="", reason="未找到可用的本机模型目录，沿用 Codex 默认配置")
            model, effort = codex_choice(self.catalog, rank)
            if effort != EFFORTS[rank]:
                reasons.append("按模型可用档位调整")
        else:
            model, effort = DSH[rank]
        label = model+" · "+effort
        result = dict(model=model, effort=effort, reason="，".join(reasons))
        if prior and prior["label"] != label:
            result["previous"] = prior["label"]
        if not preview:
            self.history[key] = dict(rank=rank, label=label, clarified=clarified)
        return result
