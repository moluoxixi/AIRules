"""Business assertions shared by the read-only map and task receipts."""
from datetime import datetime
from http import HTTPStatus
import json
import re
from unicodedata import normalize


# Process, runner and HTTP metadata alone do not describe a product result.
METADATA = {
    "exit", "exitcode", "exitstatus", "return", "returncode", "rc", "code", "processstatus", "commandstatus",
    "command", "cmd", "stdout", "stderr", "protocol", "path", "endpoint", "server",
    "time", "timestamp", "method", "request", "requestmethod", "url", "uri", "http", "httpcode", "httpstatus",
    "httpstatuscode", "statuscode", "responsecode", "responsestatus", "requeststatus", "statusmessage",
    "requestid", "requesturl", "requestpath", "statustext", "reasonphrase", "headers", "requestheaders",
    "responseheaders", "charset", "etag", "cachecontrol", "connection", "keepalive", "transferencoding",
    "encoding", "host", "origin", "referer", "useragent", "cookie", "setcookie", "authorization", "accept",
    "acceptencoding", "acceptlanguage", "lastmodified", "expires", "vary", "via",
    "allow", "upgrade", "trailer", "warning", "refresh", "forwarded", "retryafter",
    "acceptranges", "contentsecuritypolicy", "digest", "signature", "ratelimit",
    "deployment", "deployed", "deploy", "release", "released", "deploymentstatus", "deploystatus", "releasestatus",
    "deploymentversion", "deployversion", "deployedversion", "releaseversion",
    "请求头", "响应头", "协议", "连接", "连接方式", "字节", "字节数", "长度", "请求长度", "响应长度",
    "ok", "pass", "passed", "success", "completed", "executed",
    "进程退出码", "退出码", "返回码", "状态码", "请求方法", "命令", "执行成功", "命令成功", "耗时",
    "响应状态", "响应码", "请求状态", "请求成功", "响应成功", "命令状态", "进程状态", "执行状态",
}
# An explicit business object disambiguates names also used as HTTP headers.
# The actual headers container and protocol/command fields stay excluded at all depths.
AMBIGUOUS_HEADERS = {"priority", "location", "date", "age", "link", "range"}
GENERIC = {"status", "result", "results", "value", "response", "data", "message", "body", "payload", "output",
           "状态", "结果", "内容", "响应", "返回", "数据"}
# Translated fields are just as ambiguous as bare HTTP names. Recognize
# product shorthand in either language, and keep arbitrary project fields
# under an explicit business object, outside the transport envelope.
BUSINESS = {"business", "业务"}
SHORTHAND = {
    "amount", "total", "subtotal", "totalamount", "price", "cost", "balance", "quantity", "discount",
    "count", "pending", "attempts", "notificationcount", "recipients", "recipient", "inbox",
    "authorized", "allowed", "enabled", "canwithdraw", "state", "status", "orderstatus", "applicationstatus",
    "account", "alias", "note",
    "金额", "总额", "总金额", "小计", "价格", "费用", "余额", "数量", "折扣", "次数", "待处理", "待办",
    "通知次数", "收件人", "收件箱", "已授权", "允许", "启用", "可撤回", "订单状态", "申请状态", "充电桩状态",
    "账号", "别名", "备注", "订单", "列表", "写入", "界面提示",
}
KNOWN_FIELDS = SHORTHAND | GENERIC | BUSINESS
TIME_UNIT = r"(?:[munµ]?s|(?:milli|micro|nano)?sec(?:ond)?s?|[毫微纳]?秒)"
TIMING = r"(?:request|response|http|请求|响应)?(?:elapsed|duration|latency|time(?:taken)?|耗时|用时|时间)"
BYTE_UNIT = r"(?:[kmgt]?i?b(?:ytes?)?|字节)"
WIRE = r"(?:网络|接口|请求|响应|返回|传输|报文|http|api|request|response)"
WIRE_FIELD = re.compile(
    rf"{WIRE}+(?:状态码?|码|延迟|时长|速率|速度|字节数?|大小|长度|头|编号|标识|方法|路径|地址|id|url|status|code|{TIMING})"
    rf"(?:{TIME_UNIT}|{BYTE_UNIT}|http)?")
LENGTH = (r"(?:request|response|content|download|upload|sent|received)?(?:body|payload)?"
          r"(?:length|size|bytes?|bytecount|bytelength|(?:size|length)(?:in)?bytes|bytes(?:received|sent|transferred))"
          r"|(?:请求|响应|返回|接收|发送|传输|报文)(?:体|内容|正文)?(?:长度|大小|字节数?)")
ATTRIBUTE = re.compile(r"(?<![\w-])([\w-]+)\s*[:=：]\s*(?:\{[^{}\n]*\}|[^\s,，;；。]+)"
                       rf"(?:\s+(?:{BYTE_UNIT}|{TIME_UNIT})(?![a-z]))?", re.I)


def field_name(key, *, explicit=False, response=False):
    """Use the same field boundaries for JSON and key=value pairs in a trace."""
    key = normalize("NFKC", key)
    name = re.sub(r"[\W_]", "", key.casefold())
    if (name in METADATA or (not explicit and (name in AMBIGUOUS_HEADERS or key.isascii() and "-" in key))
            or key.casefold().startswith(("x-", "sec-", "access-control-", "proxy-"))
            or name.startswith(("http", "请求头", "响应头", "部署", "发布", "上线"))
            or WIRE_FIELD.fullmatch(name)
            or re.fullmatch(rf"{TIMING}(?:{TIME_UNIT})?", name)
            or re.fullmatch(LENGTH, name)
            or re.fullmatch(r"content(?:type|length|encoding|language|range|location|disposition)", name)
            or name.endswith(("exitcode", "returncode", "exitstatus", "statuscode", "httpstatus",
                              "responsestatus", "退出码", "状态码"))):
        return ""
    if not explicit and (name not in KNOWN_FIELDS or re.search(r"[^\w ]", key)):
        # Unknown fields cannot prove a pass or be silently dismissed in a
        # potentially contradictory response.
        if response:
            raise ValueError("响应含义不明确，请把响应头放在 headers、业务字段放在 business 对象中")
        return ""
    return name


# Strip only transport signals and their connecting words. A business result
# following the request (e.g. "GET /list 返回 HTTP 200，待办 0 项") still counts.
HTTP_REASONS = "|".join(re.escape(status.phrase) for status in HTTPStatus)
HTTP_TRACE = re.compile(r"^\s*(?:https?(?:/\d+(?:\.\d+)?)?\s+\d{3}\b|(?:GET|HEAD|POST|PUT|PATCH|DELETE|OPTIONS)"
                        r"\s+(?:/|https?://)|[\w-]+:\s+)", re.I | re.ASCII)
HTTP_REASON = re.compile(HTTP_REASONS, re.I)

# Only a whole affirmative statement proves a deployment. Neither that fact
# nor a pending, failed or qualified deployment is a product observation.
DEPLOYED = re.compile(
    r"(?:(?:已(?:成功)?|成功)(?:部署|发布|上线)(?:成功|完成)?|(?:部署|发布|上线)(?:成功|完成)"
    r"|(?:successfully\s+)?(?:deployed|released)(?:\s+successfully)?"
    r"|(?:deployment|release)\s+(?:succeeded|successful|completed?))"
    r"(?:\s*(?:(?:版本|version|release|v)\s*)?\d+(?:\.\d+)*)?[。.!！]?", re.I)
DEPLOYMENT_LABEL = re.compile(
    r"(?:(?:已|[尚还仍]?(?:未能?|没有)|待|准备|计划|正在)?(?:成功)?(?:部署|发布|上线)(?:成功|完成|失败|中)?"
    r"|(?:(?:not(?:\s+yet)?|failed\s+to|successfully)\s+)?(?:un)?(?:deploy(?:ed|ment)?|released?))"
    r"(?=$|[\W\d]|版本|v(?:ersion)?\s*\d)", re.I)
ENDPOINT = re.compile(r"(?<![a-z0-9])(?:https?://|/)(?:(?!返回|响应|回读|显示)[^\s，。；,])*", re.I)
TRANSPORT = re.compile(
    r"(?<![a-z])(?:GET|HEAD|POST|PUT|PATCH|DELETE|OPTIONS|TRACE|CONNECT)(?![a-z])"
    r"|https?(?:/\d+(?:\.\d+)?)?"
    r"|(?:application|text|audio|video|image|font|multipart|model|message)/[\w.+-]+"
    rf"|(?<!\d)\d+(?:\.\d+)?\s*{TIME_UNIT}(?![a-z])"
    rf"|(?<!\d)\d+(?:\.\d+)?(?:\s*-)?\s*{BYTE_UNIT}(?![a-z])"
    rf"|(?<![a-z])(?:content[-_ ]?length|{LENGTH})(?:\s*(?:为|is))?\s*\d+(?:\.\d+)?(?:\s*{BYTE_UNIT})?(?![a-z])"
    r"|(?:body|payload|响应体|返回体)[\s:=：]*(?:empty|null|为空|空)(?![a-z])"
    rf"|(?<!\d)[1-5]\d\d(?!\d)(?:\s+(?:{HTTP_REASONS}))?"
    r"|(?:command\s*)?(?:exit(?:ed)?|return)(?:\s*(?:with|status|code))*[\s:=]*-?\d+"
    r"|(?:command|process)\s+(?:succeeded|failed|completed|successful|success|ok)\b"
    r"|(?:命令|进程)?(?:退出码?|执行成功|返回码)[\s:=：]*-?\d*"
    rf"|(?:仅|只)?(?:{WIRE}|执行|运行|调用|命令)(?:成功|失败|完成|正常|超时|通过|错误)"
    r"|(?<![a-z])(?:ok|pass(?:ed)?|success)(?![a-z])|成功|通过", re.I)
CONNECTORS = re.compile(
    r"[\W_]+|response|request|status|code|method|result|readback|return(?:ed|s)?|received|server|message|is|was|with"
    rf"|{TIMING}|took|sent|transferred|downloaded|uploaded|length|size|body|payload|响应体?|请求体?|返回体?"
    r"|状态|结果|方法|回读|收到|接口|网络|传输|调用|消息|服务端|长度|大小|为|是|码", re.I)


def unique(pairs):
    row = {}
    for name, value in pairs:
        if name in row:
            raise ValueError("业务断言的字段重复")
        row[name] = value
    return row


def transport_only(text, *, response=False, deployment=False):
    text = text.strip()
    if text.startswith(("{", "[")):
        try:
            data = json.loads(text, object_pairs_hook=unique)
        except ValueError:
            if response:
                raise ValueError("响应无法解析，不能排除与业务实况冲突，请核对原件") from None
            return True
        if response and (not isinstance(data, dict) or not complete(data)):
            raise ValueError("响应缺少可核对的业务字段或值，请核对原件")
        return not complete(data) or business(data, response=response) is None
    text = normalize("NFKC", text)
    if not deployment and (DEPLOYED.fullmatch(text) or DEPLOYMENT_LABEL.match(text)):
        return True
    prose = ATTRIBUTE.sub(lambda m: m[0] if field_name(m[1], response=response) else " ", text)
    rest, paths = ENDPOINT.subn(" ", prose)
    rest, signals = TRANSPORT.subn(" ", rest)
    return bool(prose != text or paths or signals) and not CONNECTORS.sub("", rest)


def complete(value, *, explicit=False):
    if isinstance(value, dict):
        for key, child in value.items():
            if not isinstance(key, str) or not key.strip():
                return False
            # A nested business key inside headers must not re-enable nullable fields.
            field = field_name(key, explicit=explicit) if explicit is not None else ""
            if not field:
                domain = None
            elif field in BUSINESS:
                domain = isinstance(child, dict)
            else:
                domain = explicit and (field not in GENERIC or field == "value" or isinstance(child, dict))
            if not complete(child, explicit=domain):
                return False
        return bool(value)
    if isinstance(value, list):
        return all(complete(v, explicit=explicit) for v in value)
    if explicit and (value is None or value == ""):
        return True
    return value is not None and (not isinstance(value, str) or bool(value.strip()))


def business(value, name="response", *, explicit=False, response=False):
    """Preserve explicit nulls in business objects without retaining filtered metadata."""
    if not name:
        return None
    if isinstance(value, dict):
        result = {}
        for key, child in value.items():
            field = field_name(key, explicit=explicit, response=response)
            if not field:
                continue
            if field in BUSINESS:
                if not isinstance(child, dict):
                    continue
            item = business(child, field, explicit=explicit or field in BUSINESS, response=response)
            if item is not None or explicit and child is None:
                result[key] = item
        return result or None
    generic = name in GENERIC and not (explicit and name == "value")
    if isinstance(value, list):
        if not value and not generic:
            return []  # An empty recipient list is an observed outcome.
        return [item for child in value
                if (item := business(child, name, explicit=explicit, response=response)) is not None
                or explicit and child is None] or None
    if generic and name not in ("status", "状态"):
        return None
    if isinstance(value, str):
        text = value.strip()
        if text.isdecimal():
            return None if generic else value
        if generic and (text.casefold() in ("empty", "null", "为空", "空") or HTTP_REASON.fullmatch(text)):
            return None
        if HTTP_TRACE.match(text) or transport_only(value):
            return None
    elif generic:
        return None
    return value


def check_real(record):
    for key in ("environment", "mode", "kind", "actual", "readback", "write", "feedback", "response"):
        value = record.get(key, "")
        # A JSON result embedded in a log can use ASCII escapes for the same labels.
        if isinstance(value, str) and "\\u" in value:
            try:
                value = json.loads(value, object_pairs_hook=unique)
            except ValueError:
                pass  # A plain-text label need not be JSON.
        label = re.sub(r"[\s_-]", "", str(value).casefold())
        if label == "桩" or any(word in label for word in (
                "mock", "模拟", "stub", "simulat", "测试桩", "接口桩", "服务桩", "打桩", "桩环境", "桩服务", "桩数据",
                "替身", "演练", "仿真", "dryrun", "fake", "dummy")):
            raise ValueError("模拟环境不能证明真实结果")


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def stated(text):
    """An approved, readable key/value list or JSON object is itself the typed oracle."""
    def pair(part):
        name, sep, raw = part.partition("：")
        raw = raw.strip()
        if not sep or not name.strip() or not raw:
            raise ValueError
        try:
            value = json.loads(raw, object_pairs_hook=unique)
        except json.JSONDecodeError:
            if raw.startswith(('"', "{", "[")):
                raise
            value = raw
        return name.strip(), value

    try:
        text = text.strip()
        if text.startswith("{"):
            row = json.loads(text, object_pairs_hook=unique)
        else:
            row = unique(pair(part) for part in text.split("；"))
        if not isinstance(row, dict) or not complete(row) or business(row) is None:
            raise ValueError
        canonical(row)  # Reject non-finite numbers even at design time.
        return row
    except (ValueError, RecursionError):
        raise ValueError('业务断言需要可核对的字段和值，如「申请状态：待审；通知次数：0」，'
                         '自定义字段可写成 {"business":{"customField":0}}') from None


def has_input(record):
    return isinstance(record.get("input"), str) and bool(record["input"].strip())


def same_fields(left, right):
    """Compare object fields recursively, allowing observed list lengths to differ."""
    if isinstance(left, dict) or isinstance(right, dict):
        return (isinstance(left, dict) and isinstance(right, dict)
                and left.keys() == right.keys()
                and all(same_fields(left[k], right[k]) for k in left))
    if isinstance(left, list) and isinstance(right, list):
        return all(same_fields(a, b) for a, b in zip(left, right))
    return True


def matches_detail(detail, actual):
    """Object fields may be partial; arrays and scalar values must match exactly."""
    if isinstance(detail, dict):
        return (isinstance(actual, dict)
                and all(k in actual and matches_detail(v, actual[k])
                        for k, v in detail.items()))
    return canonical(detail) == canonical(actual)


def check_assertion(record, status):
    """The specimen, its human-readable results and its typed values must agree."""
    fields = ("expected", "actual", "readback")
    if not has_input(record) or not all(isinstance(record.get(k), str) and record[k].strip()
                                        for k in ("environment", "at", *fields)):
        raise ValueError("缺少环境、输入、预期、实况、时间或回读")
    check_real(record)
    values = record.get("assertion")
    if isinstance(values, dict):
        check_real(values)
    if transport_only(record["readback"]):
        raise ValueError('缺少业务回读，请分开记录请求信息和业务字段，如 {"business":{"customField":0}}')
    if datetime.fromisoformat(record["at"].replace("Z", "+00:00")).tzinfo is None:
        raise ValueError("未明确核验时区")
    if status not in ("pass", "fail"):
        raise ValueError("没有可判定的实测结果")
    if not isinstance(values, dict):
        raise ValueError("缺少可核对的业务断言")
    outcomes = []
    for field in fields:
        row = values.get(field)
        if not isinstance(row, dict) or not complete(row):
            raise ValueError("业务断言或回读缺少可核对的字段")
        outcome = business(row)
        if outcome is None:
            raise ValueError("执行状态不能代替业务断言，请把自定义业务字段放在 business 对象中")
        outcomes.append(outcome)
    expected, actual, readback = (values[k] for k in fields)
    if not (same_fields(expected, actual)
            and same_fields(expected, readback)
            and same_fields(actual, readback)):
        raise ValueError("业务断言或回读缺少可核对的字段")
    results = {k: canonical(values[k]) for k in fields}
    if (status == "pass") != (len(set(results.values())) == 1):
        raise ValueError("预期、实际和回读与所报结论不符，待复验")
    if status == "fail" and len({canonical(row) for row in outcomes}) == 1:
        raise ValueError("只有执行或请求信息不同，缺少业务断言差异")
    for key in fields:
        if canonical(stated(record[key])) != results[key]:
            raise ValueError("预期、实况或回读与对应业务断言不一致，请核对原件")
    # A write and a UI indication can answer different questions. Each names
    # its own observed fields, never a substitute for the independent readback.
    for key in ("write", "feedback", "response"):
        if key not in record:
            continue
        text = record[key]
        if not isinstance(text, str) or not text.strip():
            raise ValueError("写入、反馈或响应缺少业务实况")
        if key == "response" and transport_only(text, response=True):
            continue
        detail = stated(text)
        if not matches_detail(detail, actual):
            raise ValueError("写入、反馈或响应与业务实况不一致，请核对原件")
    return {k: v[:600] for k, v in results.items()}
