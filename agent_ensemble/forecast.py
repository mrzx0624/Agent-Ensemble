"""明日天气的只读资料。仅处理用户直接提出的预报问题，不把任务原文或副本交给资料源。"""
from datetime import datetime, timedelta, timezone
from http.client import HTTPSConnection, HTTPException
import json
import math
import re
from urllib.parse import urlencode


# 限定整句。代码分析、示例、指定离线计算或用户已经提供数据的请求走普通只读流程。
_REQUEST = re.compile(
    r"(?:请|帮我|麻烦|查一下|查查|查询|预报|预测|一下|看看)*"
    r"(?P<before>[\u4e00-\u9fff]{2,9}?)?明[天日](?:的)?"
    r"(?P<after>[\u4e00-\u9fff]{2,9}?)?(?:的)?天气(?:预报)?(?:怎么样|怎样|如何|情况)?"
    r"[，,。？?]*(?:(?:请)?(?:使用|用|比较|对比)?(?:多种|不同|两种)(?:算法|模型)(?:预测|对比|比较)?)?[。？?]*")
# 地名先在本机精确匹配。绝不把未知的短句交给地理编码服务试探。
_CITIES = frozenset("""
北京 上海 天津 重庆 香港 澳门 台北 新北 台中 台南 高雄
石家庄 唐山 秦皇岛 邯郸 邢台 保定 张家口 承德 沧州 廊坊 衡水
太原 大同 阳泉 长治 晋城 朔州 晋中 运城 忻州 临汾 吕梁
呼和浩特 包头 乌海 赤峰 通辽 鄂尔多斯 呼伦贝尔 巴彦淖尔 乌兰察布
沈阳 大连 鞍山 抚顺 本溪 丹东 锦州 营口 阜新 辽阳 盘锦 铁岭 朝阳 葫芦岛
长春 吉林 四平 辽源 通化 白山 松原 白城 哈尔滨 齐齐哈尔 鸡西 鹤岗 双鸭山 大庆 伊春 佳木斯 七台河 牡丹江 黑河 绥化
南京 无锡 徐州 常州 苏州 南通 连云港 淮安 盐城 扬州 镇江 泰州 宿迁
杭州 宁波 温州 嘉兴 湖州 绍兴 金华 衢州 舟山 台州 丽水
合肥 芜湖 蚌埠 淮南 马鞍山 淮北 铜陵 安庆 黄山 滁州 阜阳 宿州 六安 亳州 池州 宣城
福州 厦门 莆田 三明 泉州 漳州 南平 龙岩 宁德 南昌 景德镇 萍乡 九江 新余 鹰潭 赣州 吉安 宜春 抚州 上饶
济南 青岛 淄博 枣庄 东营 烟台 潍坊 济宁 泰安 威海 日照 临沂 德州 聊城 滨州 菏泽
郑州 开封 洛阳 平顶山 安阳 鹤壁 新乡 焦作 濮阳 许昌 漯河 三门峡 南阳 商丘 信阳 周口 驻马店
武汉 黄石 十堰 宜昌 襄阳 鄂州 荆门 孝感 黄冈 咸宁 随州 荆州 恩施
长沙 株洲 湘潭 衡阳 邵阳 岳阳 常德 张家界 益阳 郴州 永州 怀化 娄底
广州 韶关 深圳 珠海 汕头 佛山 江门 湛江 茂名 肇庆 惠州 梅州 汕尾 河源 阳江 清远 东莞 中山 潮州 揭阳 云浮
南宁 柳州 桂林 梧州 北海 防城港 钦州 贵港 玉林 百色 贺州 河池 来宾 崇左 海口 三亚 三沙 儋州
成都 自贡 攀枝花 泸州 德阳 绵阳 广元 遂宁 内江 乐山 南充 眉山 宜宾 广安 达州 雅安 巴中 资阳
贵阳 六盘水 遵义 安顺 毕节 铜仁 昆明 曲靖 玉溪 保山 昭通 丽江 普洱 临沧 大理 西双版纳
拉萨 日喀则 昌都 林芝 山南 那曲 西安 铜川 宝鸡 咸阳 渭南 延安 汉中 榆林 安康 商洛
兰州 嘉峪关 金昌 白银 天水 武威 张掖 平凉 酒泉 庆阳 定西 陇南 西宁 海东
银川 石嘴山 吴忠 固原 中卫 乌鲁木齐 克拉玛依 吐鲁番 哈密 喀什 阿克苏 伊宁 库尔勒
""".split())
_MODELS = (("gfs_seamless", "GFS"), ("ecmwf_ifs025", "ECMWF IFS"))


def city(text):
    text = re.sub(r"^(?:(?:城市|地点|位置|地区)\s*[:：是]|我在|我住在)\s*", "", text.strip()).rstrip("。")
    name = text.removesuffix("市")
    return name if name in _CITIES else None


def request(text):
    """None 表示不适用，空串表示明确定义了时间但未指定城市。"""
    match = _REQUEST.fullmatch("".join(text.split()))
    if not match or match["before"] and match["after"]:
        return None
    place = match["before"] or match["after"]
    return city(place) if place else ""


def asks_city(question):
    return bool(re.search(r"城市|区县|地点|地区|位置|地名|哪个市|哪座城", question))


def _get(host, path, params):
    # 固定 HTTPS 服务，不跟随重定向，不发送 Cookie、项目路径、原始提问和模型输出。
    connection = HTTPSConnection(host, timeout=4)
    try:
        connection.request("GET", path+"?"+urlencode(params))
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError
        raw = response.read(65537)
        if len(raw) > 65536:
            raise ValueError
        return json.loads(raw)
    finally:
        connection.close()


def _number(value, low, high):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError
    return value


def lookup(place, stop):
    """返回两套数值预报的可验证摘要，缺测、地点歧义和服务异常时不推算数值。"""
    if place not in _CITIES or stop.is_set():
        return None
    try:
        geo = _get("geocoding-api.open-meteo.com", "/v1/search",
                   dict(name=place, language="zh", count=10))
        cities, towns = set(), set()
        for item in geo["results"]:
            if not item["feature_code"].startswith("PPL") or item["name"].removesuffix("市") != place:
                continue
            # “杭州”等城市可能有同名居民点。先找行政中心，多个同名中心不猜测。
            group = cities if item["feature_code"].startswith(("PPLC","PPLA")) else towns
            group.add((round(_number(item["latitude"], -90, 90), 2),
                       round(_number(item["longitude"], -180, 180), 2)))
        locations = cities or towns
        if len(locations) != 1 or stop.is_set():
            return None
        lat, lon = locations.pop()
        fields = ("temperature_2m_min", "temperature_2m_max", "precipitation_sum")
        report = _get("api.open-meteo.com", "/v1/forecast",
                      dict(latitude=lat, longitude=lon, timezone="auto", forecast_days=2,
                           models=",".join(k for k,_ in _MODELS), daily=",".join(fields)))
        offset = _number(report["utc_offset_seconds"], -43200, 50400)
        tomorrow = (datetime.now(timezone.utc) + timedelta(seconds=offset,days=1)).date().isoformat()
        daily = report["daily"]
        if daily["time"][1] != tomorrow:
            return None
        lines = [f"{place} · 当地 {tomorrow} · Open-Meteo https://open-meteo.com/ （数值预报，非实测）"]
        for model, label in _MODELS:
            low, high, rain = (daily[f"{field}_{model}"][1] for field in fields)
            _number(low,-100,70)
            _number(high,low,70)
            _number(rain,0,3000)
            lines.append(f"{label} · {low}～{high} °C，降水 {rain} mm")
        return "\n".join(lines)
    except (OSError, HTTPException, ValueError, KeyError, IndexError, TypeError, AttributeError, OverflowError, RecursionError):
        return None
