# -*- coding: utf-8 -*-
"""阅读(legado) 书源 -> 香色(xiangse) 书源 转换器。

默认仅导出转换和 XPath 校验均无提示的书源。
--allow-missing-metadata 可舍弃无法转换的非必需元数据，--report 记录跳过和舍弃原因。

字段契约取自 xs1.json / xs2.json 实测：
  - POST 用 {"POST":true, "httpParams":{...}}，GET 的 httpParams 作 query 参数
  - 简单的 legado HTML "||" 转为带条件的 XPath，保留首个非空分支
  - 支持列表倒序、JSON 多字段插值、单选择器插值和受限的 result 表达式，不执行输入脚本
  - 静态 getString/getElements 转选择器，单参数编码与时间格式化转香色 JS
  - requestInfo 里 result 是上一步的 detailUrl 字符串，拿不到 HTML
  - 字段 XPath 一律以 // 开头，textNodes 对应 /text()
"""
import argparse
import json
import re
import sys
from urllib.parse import urljoin
from urllib.request import Request, urlopen

try:
    from xbstools import json2xbs
except ImportError:
    from .xbstools import json2xbs

try:
    from lxml import etree
except ImportError:
    etree = None

DEFAULT_SOURCE_URL = (
    "https://shuyuan-api.yiove.com/import/book-source-collection/"
    "452b0928-417c-46c0-96db-d8c08a7cfb03"
)


# ---------------------------------------------------------------- 规则解析

# legado 取值方式 -> XPath 后缀
VALUE_TOKENS = {
    "text": "",
    "html": "",
    "all": "",
    "textnodes": "/text()",
    "owntext": "/text()",
    "owetext": "/text()",  # legado 书源里常见的拼写错误
}
ATTR_TOKENS = {"href", "src", "content", "value", "title", "alt", "name", "id", "class"}


class Unsupported(Exception):
    """规则用到了香色无法表达的 legado 特性。"""


# 带这些片段的规则混用了 legado 自有语法，不能当 JSONPath 透传
LEGADO_HINT = re.compile(
    r"@(tag|class|id|text)\.|@(text|html|textNodes|ownText|href|src|content)\b", re.I
)


def parse_put_vars(init):
    """从 ruleBookInfo.init 的 @put:{k:"rule"} 里提取变量表。"""
    m = re.search(r"@put:\s*\{(.*)\}", init or "", re.S)
    if not m:
        return {}
    return dict(re.findall(r'(\w+)\s*:\s*"((?:[^"\\]|\\.)*)"', m.group(1)))


def expand_get(rule, variables):
    def sub(m):
        key = m.group(1)
        if key not in variables:
            raise Unsupported(f"@get:{{{key}}} 未在 init 中定义")
        return variables[key]

    return re.sub(r"@get:\{(\w+)\}", sub, rule)


def split_top(rule, sep):
    """按分隔符拆分，跳过模板、选择器谓词和函数参数内部。"""
    parts, stack, quote, i, start = [], [], "", 0, 0
    pairs = {"{": "}", "[": "]", "(": ")"}
    while i < len(rule):
        char = rule[i]
        if quote:
            if char == "\\":
                i += 2
                continue
            if char == quote:
                quote = ""
        elif stack and char in "\"'":
            quote = char
        elif char in pairs:
            stack.append(pairs[char])
        elif stack and char == stack[-1]:
            stack.pop()
        elif not stack and rule.startswith(sep, i):
            parts.append(rule[start:i])
            i += len(sep)
            start = i
            continue
        i += 1
    parts.append(rule[start:])
    return parts


def parse_regex_suffix(rule):
    """拆出 '规则##查找##替换' 中的正则清洗步骤，返回 (base, [(pattern, repl), ...])。"""
    segs = rule.split("##")
    base = segs[0]
    steps, i = [], 1
    while i < len(segs):
        pattern = segs[i]
        repl = segs[i + 1] if i + 1 < len(segs) else ""
        if pattern:
            steps.append((pattern, repl))
        i += 2
    return base, steps


def class_predicate(names):
    """精确的 class 匹配，避免 contains 把 s2x 也匹配进来。"""
    conds = [
        f'contains(concat(" ", normalize-space(@class), " "), " {n} ")' for n in names
    ]
    return "[" + " and ".join(conds) + "]"


def index_predicate(idx_list, exclude):
    conds = []
    for raw in idx_list:
        n = int(raw)
        if n >= 0:
            conds.append(f"position()={n + 1}")
        elif n == -1:
            conds.append("position()=last()")
        else:
            conds.append(f"position()=last(){n + 1}")
    joined = " or ".join(conds)
    return f"[not({joined})]" if exclude else f"[{joined}]"


def split_index(token):
    """从 'li!0:1' / 'p.1:2' / 'span.0' / 'a[-1]' 拆出 (名称, 索引谓词)。"""
    m = re.match(r"^(.*?)\.?!(-?\d+(?::-?\d+)*)$", token)
    if m:
        return m.group(1), index_predicate(m.group(2).split(":"), exclude=True)
    m = re.match(r"^(.*?)\[(-?\d+)\]$", token)
    if m:
        return m.group(1), index_predicate([m.group(2)], exclude=False)
    m = re.match(r"^(.*?)\.(-?\d+(?::-?\d+)*)$", token)
    if m:
        return m.group(1), index_predicate(m.group(2).split(":"), exclude=False)
    return token, ""


def attr_selector(token):
    """meta[property="og:image"] / [property~=a|b] / [property$=name] -> XPath。"""
    token = token.replace("～", "~")  # 书源里常混入全角波浪号
    m = re.fullmatch(
        r"""([A-Za-z_][\w-]*|\*)?\[([A-Za-z_][\w.-]*)(?:\s*([~$^*]?=)\s*(["']?)([^"'\]]*)\4)?\]""",
        token,
    )
    if not m:
        return None
    tag, attr, op, _, val = m.groups()
    node = f"//{tag or '*'}"
    if not op:
        return f"{node}[@{attr}]"
    if op == "=":
        return f'{node}[@{attr}="{val}"]'
    if op == "~=":
        conds = " or ".join(f'contains(@{attr}, "{v}")' for v in val.split("|"))
        return f"{node}[{conds}]"
    if op == "$=":
        return f'{node}[substring(@{attr}, string-length(@{attr}) - {len(val) - 1}) = "{val}"]'
    if op == "^=":
        return f'{node}[starts-with(@{attr}, "{val}")]'
    return f'{node}[contains(@{attr}, "{val}")]'


def token_to_xpath(token):
    """把一个 legado 选择器片段转成 (节点路径, 索引谓词)。"""
    token = token.strip()
    if not token:
        return "", ""

    attr_xp = attr_selector(token)
    if attr_xp:
        return attr_xp, ""

    # class./id./tag. 前缀是 legado 自有语法，空格属于名字（多 class）
    if token.startswith("class."):
        name, pred = split_index(token[6:])
        return f"//*{class_predicate(name.split())}", pred
    if token.startswith("id."):
        name, pred = split_index(token[3:])
        return f'//*[@id="{name}"]', pred
    if token.startswith("tag."):
        name, pred = split_index(token[4:])
        if name != "*" and not re.match(r"^[A-Za-z_][\w-]*$", name):
            raise Unsupported(f"无法识别的标签选择器 {token!r}")
        return f"//{name}", pred
    if token.startswith("text."):
        return f'//*[contains(text(), "{token[5:]}")]', ""

    # CSS 中空格匹配后代，> 只匹配直接子节点。
    parts = re.sub(r"\s*>\s*", " > ", token).split()
    path, pred = "", ""
    for i, part in enumerate(parts):
        if part == ">":
            if not i or i == len(parts) - 1 or parts[i - 1] == ">":
                raise Unsupported(f"无效的子节点选择器 {token!r}")
            continue
        name, p = split_index(part)
        attr_xp = attr_selector(name)
        if attr_xp:
            node = attr_xp
        elif name.startswith("."):
            node = f"//*{class_predicate(name[1:].split('.'))}"
        elif name.startswith("#"):
            node = f'//*[@id="{name[1:]}"]'
        elif not name or name == "*":
            node = "//*"
        else:
            m = re.match(r"^([A-Za-z_][\w-]*)([.#].+)?$", name)
            if not m:
                raise Unsupported(f"无法识别的选择器片段 {name!r}")
            tag, rest = m.group(1), m.group(2)
            node = f"//{tag}"
            if rest and rest.startswith("."):
                node += class_predicate(rest[1:].split("."))
            elif rest:
                node += f'[@id="{rest[1:]}"]'
        path += node[1:] if i and parts[i - 1] == ">" else node
        if i == len(parts) - 1:
            pred = p
        elif p:
            path = f"({path}){p}"
    return path, pred


def rule_to_xpath(rule, item_tag="*", root=""):
    """把单条(不含 || &&)的 legado 规则转成 XPath。

    item_tag 是列表项的标签名，用于 chapterName:"text" 这种只有取值、没有选择器的规则。
    """
    base, _ = parse_regex_suffix(rule)
    base = base.strip()
    if not base:
        return ""

    if "@js:" in base or "<js>" in base or "{{" in base:
        raise Unsupported("规则内含 JS 表达式")
    if "@get:" in base or "@put:" in base:
        raise Unsupported("规则使用 @put/@get 变量")

    # legado 本身也支持 XPath / JSONPath，这类规则直接透传
    if base.lower().startswith("@json:"):
        base = base[6:].strip()
        if not base.startswith(("$.", "$[")):
            raise Unsupported("无法识别的 JSONPath")
    if base.startswith(("$.", "$[")) and not LEGADO_HINT.search(base):
        if root:
            raise Unsupported("解析根节点内的 JSONPath")
        return base
    if base.lower().startswith("@xpath:") or base.startswith(("//", "/html")):
        if root:
            raise Unsupported("解析根节点内的原生 XPath")
        xp = base[7:].strip() if base.startswith("@") else base
        if xp.endswith("/html()"):
            xp = xp[:-7]
        if etree is not None:
            try:
                etree.XPath(xp)
            except etree.XPathSyntaxError as e:
                raise Unsupported(f"原书源 XPath 语法错误({e})")
        return xp
    if base.lower().startswith("@css:"):
        base = base[5:]

    tokens = [t for t in split_top(base, "@") if t.strip()]
    xpath, suffix = root, ""
    for i, token in enumerate(tokens):
        low = token.strip().lower()
        if low in VALUE_TOKENS:
            suffix = VALUE_TOKENS[low]
            continue
        if i == len(tokens) - 1 and (low in ATTR_TOKENS or low.startswith("data-")):
            suffix = f"/@{token.strip()}"
            continue
        node, pred = token_to_xpath(token)
        if not node:
            continue
        # legado 的 "a@class.gr" 是在 a 自身及后代里筛选，不是取 a 的后代
        if xpath and node.startswith("//*["):
            node = "/descendant-or-self::" + node[2:]
        xpath += node
        if pred:
            xpath = f"({xpath}){pred}"
    if not xpath and item_tag is None:
        raise Unsupported("多分支列表下的字段缺少显式选择器")
    return (xpath or f"//{item_tag}") + suffix


def fallback_xpath(branches, item_tag, root, is_list):
    """选择首个非空 HTML 分支；不能用裸并集，因为它会同时返回多个分支。"""
    paths = []
    for branch in branches:
        rule = branch.strip()
        if rule.startswith(("/", "$.", "$[")) or rule.lower().startswith(("@xpath:", "@json:")):
            raise Unsupported("多分支仅支持静态 HTML 选择器")
        path = rule_to_xpath(rule, item_tag, root)
        token = rule.rsplit("@", 1)[-1].strip().lower()
        if not is_list and token not in {"html", "all"}:
            if token == "text" or path.endswith("/text()") or re.search(r"/@[\w-]+$", path):
                path = f"({path})[normalize-space(.)]"
            else:
                raise Unsupported("无法判断多分支字段的取值方式")
        paths.append(path)
    return " | ".join(
        [paths[0]] + [f"({path})[not({' | '.join(paths[:index])})]"
                      for index, path in enumerate(paths[1:], 1)]
    )


def regex_steps_to_js(steps, previous=""):
    """legado 的 ##正则 是顺序执行的多次替换，逐条生成 replace。"""
    lines = []
    if any("{{chapter.title}}" in pattern for pattern, _ in steps):
        lines.append(
            r"  const title = params.queryInfo.title ? String(params.queryInfo.title)"
            r".replace(/[.*+?^${}()|[\]\\]/g, '\\$&') : '(?!)';"
        )
    for pattern, repl in steps:
        pattern_js = " + title + ".join(
            json.dumps(part, ensure_ascii=False) for part in pattern.split("{{chapter.title}}")
        )
        regex = f'new RegExp({pattern_js}, "g")'
        lines.append(f"  result = result.replace({regex}, {json.dumps(repl, ensure_ascii=False)});")
    body = "\n".join(lines)
    selector, marker, script = previous.partition("@js:")
    if marker:
        prefix = f"{selector}@js:\nresult = (function(result) {{\n{script}\n}})(result);\n"
    else:
        prefix = f"{selector}||@js:\n" if selector else "@js:\n"
    return (
        f"{prefix}"
        "if (typeof result === 'string') {\n"
        f"{body}\n"
        "}\n"
        "return result;"
    )


def has_title_pattern(rule):
    _, steps = parse_regex_suffix(rule)
    return (
        any("{{chapter.title}}" in pattern for pattern, _ in steps)
        and all("{{" not in repl for _, repl in steps)
        and "{{" not in rule.replace("{{chapter.title}}", "")
        and "{{" not in rule.partition("##")[0]
    )


def infer_item_tag(list_xpath):
    """从 list 的 XPath 末段推断列表项标签名。"""
    selector = (list_xpath or "").partition("||@js:")[0]
    if " | " in selector:
        return None
    tags = re.findall(r"//([\w-]+|\*)", selector)
    return tags[-1] if tags else "*"


JS_STRING = r"""(?:"(?:[^"\\\r\n]|\\["'\\/bfnrt])*"|'(?:[^'\\\r\n]|\\["'\\/bfnrt])*')"""
JS_REGEX = r"/(?!\*)(?:[^/\\\r\n\u2028\u2029]|\\[^\r\n\u2028\u2029])+/g?i?m?"
JS_REPLACE = rf"\.replace\(\s*(?:{JS_STRING}|{JS_REGEX})\s*,\s*{JS_STRING}\s*\)"
JS_METHOD = rf"(?:\.(?:trim|toString|toLowerCase|toUpperCase|reverse)\(\)|{JS_REPLACE})"
JS_TERM = rf"(?:{JS_STRING}|result{JS_METHOD}*)"
JS_EXPR = re.compile(rf"(?:return[ \t]+|result\s*=\s*)?({JS_TERM}(?:\s*\+\s*{JS_TERM})*)\s*;?")
JAVA_SELECTOR = re.compile(
    r"""java\.(getString|getElements)\(\s*(['"])([^\\\r\n]+?)\2\s*\)"""
)
JSON_PATH = r"\$(?:\.[\w-]+|\[\d+\])+"


def translate_java(selector, body, is_list):
    """只转换完整匹配的阅读调用，不替换脚本内部的任意代码片段。"""
    body = re.sub(r"^(?:return\s+|result\s*=\s*)", "", body.strip()).removesuffix(";").strip()
    if not selector:
        match = JAVA_SELECTOR.fullmatch(body)
        if match and (match[1] == "getElements") == is_list:
            path = match[3].removeprefix("@@")
            if path and match[2] not in path and not any(x in path for x in ("@js:", "<js>", "{{")):
                return path, ""

        match = re.fullmatch(
            rf"""java\.getString\((['"])({JSON_PATH})\1\)\s*==\s*({JS_STRING})\s*\?\s*({JS_STRING})\s*:\s*({JS_STRING})""",
            body,
        )
        if match:
            return match[2], f"String(result) === {match[3]} ? {match[4]} : {match[5]}"

    encode = re.fullmatch(r"java\.(md5Encode|base64Encode)\(\s*result\s*\)", body)
    if encode:
        return selector, f"params.nativeTool.{encode[1]}(String(result))"

    timestamp = re.fullmatch(r"java\.timeFormat\(\s*(.*?)\s*\)", body)
    if timestamp:
        arg = timestamp[1]
        seconds = re.search(r"""\s*(?:\*\s*1000|\+\s*(["'])000\1)$""", arg)
        if seconds:
            arg = arg[:seconds.start()]
        if not selector:
            path = re.fullmatch(r"\{\{(" + JSON_PATH + r")\}\}", arg)
            getter = JAVA_SELECTOR.fullmatch(arg)
            if path:
                selector = path[1]
            elif getter and getter[1] == "getString" and re.fullmatch(JSON_PATH, getter[3]):
                selector = getter[3]
            else:
                raise Unsupported("无法确定时间戳来源")
        elif arg != "result":
            raise Unsupported("不支持的时间戳表达式")
        scale = " * 1000" if seconds else ""
        return selector, (
            "(function(d) {\n"
            "  if (isNaN(d.getTime())) return '';\n"
            "  const pad = n => ('0' + n).slice(-2);\n"
            "  return d.getFullYear() + '/' + pad(d.getMonth()+1) + '/' + pad(d.getDate())"
            " + ' ' + pad(d.getHours()) + ':' + pad(d.getMinutes());\n"
            f"}})(new Date(Number(result){scale}))"
        )
    raise Unsupported("未适配的阅读 API 或复合脚本")


JSON_ROW_JS = "@js:\nconst row = result;\n"


def json_template(rule):
    """香色 JSON 字段脚本中的 result 是当前记录，不是整份响应文本。"""
    parts = re.split(r"\{\{([^{}]+)\}\}", rule)
    terms = []
    for index, part in enumerate(parts):
        if index % 2 == 0:
            if "{{" in part or "}}" in part:
                raise Unsupported("不完整的模板")
            terms.append(json.dumps(part, ensure_ascii=False))
            continue
        path, expr = part.strip(), ""
        if path.startswith("java."):
            path, expr = translate_java("", path, False)
        if not re.fullmatch(JSON_PATH, path):
            raise Unsupported("不支持的 JSON 插值")
        keys = re.findall(r"[\w-]+", path)
        value = f"{json.dumps(keys)}.reduce((v, k) => v == null ? undefined : v[k], row)"
        transform = expr or "result"
        terms.append(f"((result) => result == null ? '' : ({transform}))({value})")
    return JSON_ROW_JS + "return " + " + ".join(terms) + ";"


def split_js_rule(rule, is_list=False):
    """只翻译已知可移植的表达式，不透传任意书源脚本。"""
    match = re.fullmatch(r"(.*?)(?:@js:(.*)|<js>(.*?)</js>)", rule, re.S)
    if match:
        selector, inline, block = match.groups()
        body = (inline or block or "").strip()
        if body.startswith("java.") or re.match(r"(?:return\s+|result\s*=\s*)java\.", body):
            return translate_java(selector.strip(), body, is_list)
        expr = JS_EXPR.fullmatch(body)
        if not expr:
            raise Unsupported("JS 含未适配的表达式或外部依赖")
        for token in re.finditer(rf"{JS_STRING}|{JS_REGEX}", expr.group(1)):
            literal = token.group()
            if literal.startswith("/"):
                try:
                    re.compile(literal[1:literal.rfind("/")])
                except re.error as e:
                    raise Unsupported(f"无法校验 JS 正则: {e}") from e
        return selector.strip(), expr.group(1)
    if "@js:" in rule or "<js>" in rule or "</js>" in rule:
        raise Unsupported("不支持的混合 JS 规则")
    if "{{" in rule:
        selector = re.fullmatch(r"([^{}]*)\{\{@@([^{}]+)\}\}([^{}]*)", rule)
        if selector:
            before, path, after = selector.groups()
            if not before and not after:
                return path, ""
            if "##" not in rule:
                return path, f"{json.dumps(before)} + result + {json.dumps(after)}"
        if "##" in rule:
            raise Unsupported("动态模板与正则清洗组合")
        call = re.fullmatch(r"([^{}]*)\{\{\s*(java\.[^{}]+)\}\}([^{}]*)", rule)
        if call:
            before, body, after = call.groups()
            path, expr = translate_java("", body, is_list)
            if before or after:
                expr = f"{json.dumps(before)} + ({expr or 'result'}) + {json.dumps(after)}"
            return path, expr
        match = re.fullmatch(
            r"([^{}]*)\{\{\s*(" + JSON_PATH + r")\s*\}\}([^{}]*)", rule
        )
        if not match:
            raise Unsupported("不支持的动态模板")
        before, path, after = match.groups()
        if not before and not after:
            return path, ""
        return path, f"{json.dumps(before)} + result + {json.dumps(after)}"
    if re.search(r"\bjava\.\w+\s*\(", rule):
        raise Unsupported("未适配的阅读 API")
    return rule, ""


def convert_rule(rule, issues, where, variables=None, item_tag="*", root=""):
    """legado 规则 -> 香色规则字符串，失败时记录到 issues 并返回 ''。"""
    if not rule or not str(rule).strip():
        return ""
    rule = str(rule)
    try:
        if variables:
            rule = expand_get(rule, variables)
        stripped = rule.strip()
        reverse = len(stripped) > 1 and stripped.startswith("-") and not stripped.startswith("--")
        is_list = where.endswith((".chapterList", ".bookList", ".init"))
        if (where.endswith(".ruleContent.content") and has_title_pattern(stripped)
                and "@js:" not in stripped and "<js>" not in stripped):
            rule, expr = stripped, ""
        elif (not is_list and stripped.count("{{") > 1 and "##" not in stripped
              and "@js:" not in stripped and "<js>" not in stripped):
            if root:
                raise Unsupported("解析根节点内的动态模板")
            return json_template(stripped)
        else:
            rule, expr = split_js_rule(stripped[1:] if reverse else stripped, is_list)
        if reverse:
            if expr or not is_list:
                raise Unsupported("不支持的倒序规则")
            expr = "result.reverse()"
        if expr and not rule:
            if root:
                raise Unsupported("解析根节点内的独立 JS")
            return f"@js:\nreturn {expr};"
        base, steps = parse_regex_suffix(rule)
        if len(split_top(base, "&&")) > 1 or len(split_top(base, "%%")) > 1:
            raise Unsupported("不支持按分支顺序合并或交替结果（&& / %%）")
        branches = [branch for branch in split_top(base, "||") if branch.strip()]
        if len(branches) > 1:
            xpath = fallback_xpath(branches, item_tag, root, is_list)
        else:
            xpath = rule_to_xpath(branches[0], item_tag, root) if branches else ""
        if not xpath:
            raise Unsupported("缺少静态选择器")
        if steps:
            if expr:
                raise Unsupported("正则清洗与 JS 后处理组合")
            return regex_steps_to_js(steps, xpath)
        if expr:
            return f"{xpath}||@js:\nreturn {expr};"
        return xpath
    except Unsupported as e:
        issues.append(f"{where}: {e}，需人工改写 -> {rule}")
        return ""


# ---------------------------------------------------------------- 请求构造


def parse_search_url(search_url):
    """解析 legado searchUrl，返回 (url, method, params_dict)。"""
    search_url = (search_url or "").strip()
    if not search_url:
        return "", "GET", {}

    url, cfg = search_url, {}
    m = re.search(r",\s*(\{.*\})\s*$", search_url, re.S)
    if m:
        url = search_url[: m.start()]
        raw = m.group(1)
        try:
            cfg = json.loads(raw)
        except json.JSONDecodeError:
            try:
                cfg = json.loads(raw.replace("'", '"'))  # legado 允许单引号
            except json.JSONDecodeError:
                cfg = {}

    method = str(cfg.get("method", "GET")).upper()
    params = {}
    for pair in str(cfg.get("body") or "").split("&"):
        if "=" in pair:
            k, v = pair.split("=", 1)
            params[k] = v
    return url, method, params


def js_value(template, encode=False):
    """把含 {{key}}/{{page}} 的模板转成 JS 表达式。

    encode 仅用于直接拼进 URL 字符串的场景；httpParams 里的值香色会自己编码。
    """
    if "{{" not in template:
        return json.dumps(template, ensure_ascii=False)
    key = "${encodeURIComponent(params.keyWord)}" if encode else "${params.keyWord}"
    expr = (
        template.replace("\\", "\\\\")
        .replace("`", "\\`")
        .replace("{{key}}", key)
        .replace("{{page}}", "${params.pageIndex}")
    )
    return f"`{expr}`"


def build_request_info(host, url, method, params, issues, where):
    if "<js>" in url or "@js:" in url:
        issues.append(f"{where}: searchUrl 内含 JS，需人工改写 -> {url}")
        return ""

    # 书源里的相对地址写法不统一(有的带 /、有的不带)，统一拼成绝对地址
    absolute = urljoin(host + "/", url) if host and not url.startswith("http") else url

    lines = ["@js:", f"let url = {js_value(absolute, encode=True)};", "return {", '  "url": url,']
    if method == "POST":
        lines.append('  "POST": true,')
    if params:
        entries = ", ".join(f'"{k}": {js_value(v)}' for k, v in params.items())
        lines.append(f'  "httpParams": {{{entries}}},')
    lines.append('  "httpHeaders": config.httpHeaders,')
    lines.append('  "cacheTime": 600')
    lines.append("};")
    return "\n".join(lines)


def parse_explore(explore_url):
    """legado exploreUrl -> [(标题, url模板)]，支持 '名称::url' 与 JSON 数组两种写法。"""
    explore_url = (explore_url or "").strip()
    if not explore_url:
        return []
    if explore_url.startswith("["):
        try:
            return [(i.get("title", ""), i.get("url", "")) for i in json.loads(explore_url)]
        except (json.JSONDecodeError, AttributeError):
            return []
    items = []
    for line in explore_url.splitlines():
        if "::" in line:
            title, url = line.split("::", 1)
            items.append((title.strip(), url.strip()))
    return items


# ---------------------------------------------------------------- 书源装配

SOURCE_TYPE_MAP = {0: "text", 1: "audio", 2: "image", 3: "file"}


def jsoup_content_parser(rule, next_xpath):
    """把 Jsoup 的容器和标签过滤编译到 DOM 字段，JSParser 负责组装正文与分页。"""
    match = re.fullmatch(
        r"@js:\s*var doc\s*=\s*org\.jsoup\.Jsoup\.parse\(result\);\s*"
        r"""var content\s*=\s*String\(doc\.select\((['"])([#.][\w-]+)\1\)\.html\(\)\);\s*"""
        r"(.+?)\s*content;?", rule.strip(), re.S,
    )
    if not match or (next_xpath and (not next_xpath.startswith("/") or "||" in next_xpath)):
        return None
    xpath = rule_to_xpath(match[2]) + "//text()[normalize-space(translate(., '\u3000\u00a0', ''))]"
    for statement in match[3].splitlines():
        step = re.fullmatch(
            rf"""content\s*=\s*content\.replace\(({JS_REGEX}),\s*(['"])\2\);""",
            statement.strip(),
        )
        if not step:
            return None
        # 仅映射能用祖先节点条件表达的删除规则，不在整页上执行正文正则。
        tag = re.fullmatch(
            r'/<([a-z]\w*) (?:\[\^>\]\*)?([\w-]+)="([\w: #;-]+)(\[\^"\]\*)?"'
            r'\[\^>\]\*>(\[\^<\]\*|\[\\s\\S\]\*\?)<\\/\1>/g', step[1]
        )
        if not tag:
            return None
        name, attr, value, prefix, body = tag.groups()
        condition = f"starts-with(@{attr}, '{value}')" if prefix else f"@{attr}='{value}'"
        if body == "[^<]*":
            condition += " and not(*)"
        xpath += f"[not(ancestor::{name}[{condition}])]"
    if next_xpath.endswith("/@href"):
        next_xpath = next_xpath[:-6] + "[not(contains(., '下一章'))]/@href"
    return xpath, next_xpath, r"""function functionName(config, params, result) {
  var text, next;
  if (result && typeof result.content !== 'undefined') {
    text = result.content;
    next = result.nextPageUrl;
  } else if (typeof result === 'string' && params.nativeTool && params.nativeTool.XPathParserWithSource) {
    var doc = params.nativeTool.XPathParserWithSource(result);
    var nodes = doc.queryWithXPath(config.content);
    text = [];
    for (var i = 0; nodes && i < nodes.length; i++) text.push(nodes[i].content());
    var links = config.nextPageUrl && doc.queryWithXPath(config.nextPageUrl);
    if (links && links.length) next = links[0].content();
  } else {
    throw new Error('JSParser: expected DOM content or HTML with XPathParserWithSource, got ' + typeof result);
  }
  if (Array.isArray(text)) text = text.join('\n');
  if (typeof text !== 'string' || !text.trim()) throw new Error('JSParser: empty chapter content');
  var page = {content: text, success: true};
  if (Array.isArray(next)) next = next[0];
  if (next) {
    page.nextPageUrl = next;
    page.more = page.autoRequestMore = true;
  }
  return page;
}"""


def build_action(action_id, host, headers, fields):
    is_json = any(isinstance(v, str) and v.startswith(("$.", "$[", JSON_ROW_JS)) for v in fields.values())
    action = {
        "actionID": action_id,
        "host": host,
        "parserID": "DOM",
        "responseFormatType": "json" if is_json else "html",
        "validConfig": "",
    }
    if headers:
        action["httpHeaders"] = headers
    action.update({k: v for k, v in fields.items() if v})
    return action


OPTIONAL_METADATA = {"author", "coverUrl", "intro", "kind", "wordCount", "lastChapter", "updateTime"}


def convert_source(src, issues, *, metadata_warnings=None):
    name = (src.get("bookSourceName") or "").strip()
    host = (src.get("bookSourceUrl") or "").rstrip("/")
    where = name or host

    headers = {}
    raw_header = src.get("header")
    if raw_header:
        try:
            headers = json.loads(raw_header)
        except (json.JSONDecodeError, TypeError):
            issues.append(f"{where}: header 不是合法 JSON，已忽略 -> {raw_header}")

    rs = src.get("ruleSearch") or {}
    rb = src.get("ruleBookInfo") or {}
    rt = src.get("ruleToc") or {}
    rc = src.get("ruleContent") or {}

    init = (rb.get("init") or "").strip()
    variables = parse_put_vars(init)
    detail_root = ""
    if "@put:" in init and not variables:
        issues.append(f"{where}: ruleBookInfo.init 的 @put 解析失败，bookDetail 字段需人工改写 -> {init}")
    elif init and not variables:
        # init 取第一个匹配节点作为详情字段的解析根。
        if re.fullmatch(r"(?:tag\.|id\.|class\.)[\w-]+", init):
            detail_root = f"({rule_to_xpath(init)})[1]"
        else:
            issues.append(f"{where}: ruleBookInfo.init 不是可限定作用域的静态根节点 -> {init}")

    def cv(rule, field, use_vars=False, item_tag="*"):
        field_issues = issues
        if metadata_warnings is not None and field.rsplit(".", 1)[-1] in OPTIONAL_METADATA:
            field_issues = metadata_warnings
        return convert_rule(
            rule, field_issues, f"{where}.{field}", variables if use_vars else None, item_tag,
            detail_root if use_vars else "",
        )

    url, method, params = parse_search_url(src.get("searchUrl", ""))
    search_list = cv(rs.get("bookList"), "ruleSearch.bookList")
    s_tag = infer_item_tag(search_list)
    search_book = build_action(
        "searchBook",
        host,
        headers,
        {
            "requestInfo": build_request_info(host, url, method, params, issues, f"{where}.searchUrl"),
            "list": search_list,
            "bookName": cv(rs.get("name"), "ruleSearch.name", item_tag=s_tag),
            "author": cv(rs.get("author"), "ruleSearch.author", item_tag=s_tag),
            "cover": cv(rs.get("coverUrl"), "ruleSearch.coverUrl", item_tag=s_tag),
            "detailUrl": cv(rs.get("bookUrl"), "ruleSearch.bookUrl", item_tag=s_tag),
            "desc": cv(rs.get("intro"), "ruleSearch.intro", item_tag=s_tag),
            "cat": cv(rs.get("kind"), "ruleSearch.kind", item_tag=s_tag),
            "wordCount": cv(rs.get("wordCount"), "ruleSearch.wordCount", item_tag=s_tag),
            "lastChapterTitle": cv(rs.get("lastChapter"), "ruleSearch.lastChapter", item_tag=s_tag),
        },
    )

    book_detail = build_action(
        "bookDetail",
        host,
        headers,
        {
            "bookName": cv(rb.get("name"), "ruleBookInfo.name", True),
            "author": cv(rb.get("author"), "ruleBookInfo.author", True),
            "cover": cv(rb.get("coverUrl"), "ruleBookInfo.coverUrl", True),
            "desc": cv(rb.get("intro"), "ruleBookInfo.intro", True),
            "cat": cv(rb.get("kind"), "ruleBookInfo.kind", True),
            "wordCount": cv(rb.get("wordCount"), "ruleBookInfo.wordCount", True),
            "lastChapterTitle": cv(rb.get("lastChapter"), "ruleBookInfo.lastChapter", True),
        },
    )

    toc_list = cv(rt.get("chapterList"), "ruleToc.chapterList")
    t_tag = infer_item_tag(toc_list)
    chapter_list = build_action(
        "chapterList",
        host,
        headers,
        {
            "list": toc_list,
            "title": cv(rt.get("chapterName"), "ruleToc.chapterName", item_tag=t_tag),
            "url": cv(rt.get("chapterUrl"), "ruleToc.chapterUrl", item_tag=t_tag),
            "updateTime": cv(rt.get("updateTime"), "ruleToc.updateTime", item_tag=t_tag),
        },
    )
    next_toc = cv(rt.get("nextTocUrl"), "ruleToc.nextTocUrl")
    if next_toc:
        chapter_list["nextPageUrl"] = next_toc
        chapter_list["moreKeys"] = {"maxPage": 200}
    if rb.get("tocUrl"):
        issues.append(
            f"{where}: ruleBookInfo.tocUrl 需要详情页 HTML，未自动转换；"
            f"如目录地址能由详情地址推导，可人工配置 chapterList.requestInfo -> {rb['tocUrl']}"
        )

    next_content = cv(rc.get("nextContentUrl"), "ruleContent.nextContentUrl")
    replace_regex = rc.get("replaceRegex")
    raw_content = rc.get("content")
    compiled = None
    if isinstance(raw_content, str) and not replace_regex:
        compiled = jsoup_content_parser(raw_content, next_content)
    if compiled:
        content, next_content, parser = compiled
    else:
        content = cv(raw_content, "ruleContent.content")
    if content and replace_regex:
        raw = replace_regex if replace_regex.startswith("##") else "##" + replace_regex
        _, steps = parse_regex_suffix(raw)
        if "@js:" in raw or "<js>" in raw or ("{{" in raw and not has_title_pattern(raw)):
            issues.append(f"{where}: replaceRegex 含未适配的动态规则")
        elif steps:
            content = regex_steps_to_js(steps, content)

    chapter_content = build_action("chapterContent", host, headers, {"content": content})
    if compiled:
        chapter_content["JSParser"] = parser
    if next_content:
        chapter_content["nextPageUrl"] = next_content
        chapter_content["moreKeys"] = {"maxPage": 50}

    book_world = {}
    explore_items = parse_explore(src.get("exploreUrl"))
    if explore_items:
        if any("@js:" in url or "<js>" in url for _, url in explore_items):
            issues.append(f"{where}.exploreUrl: 发现页地址内含未适配的 JS")
        re_ = src.get("ruleExplore") or {}
        filters = "_type\n" + "\n".join(f"{t}::{u}" for t, u in explore_items)
        explore_list = cv(re_.get("bookList"), "ruleExplore.bookList")
        e_tag = infer_item_tag(explore_list)
        book_world["分类"] = build_action(
            "bookWorld",
            host,
            headers,
            {
                "requestInfo": (
                    "@js:\n"
                    "let { _type } = params.filters;\n"
                    "let url = _type.replace(/\\{\\{page\\}\\}/g, params.pageIndex);\n"
                    'return { "url": url, "httpHeaders": config.httpHeaders, "cacheTime": 600 };'
                ),
                "list": explore_list,
                "bookName": cv(re_.get("name"), "ruleExplore.name", item_tag=e_tag),
                "author": cv(re_.get("author"), "ruleExplore.author", item_tag=e_tag),
                "cover": cv(re_.get("coverUrl"), "ruleExplore.coverUrl", item_tag=e_tag),
                "detailUrl": cv(re_.get("bookUrl"), "ruleExplore.bookUrl", item_tag=e_tag),
                "moreKeys": {"pageSize": 20, "requestFilters": filters},
                "_sIndex": 0,
            },
        )

    def stub(action_id):
        return {"actionID": action_id, "parserID": "DOM"}

    return name, {
        "enable": 1 if src.get("enabled", True) else 0,
        "sourceName": name,
        "sourceUrl": host,
        "sourceType": SOURCE_TYPE_MAP.get(src.get("bookSourceType", 0), "text"),
        "weight": "9999",
        "miniAppVersion": "2.53.2",
        "lastModifyTime": str(src.get("lastUpdateTime", 0))[:10] + ".0",
        "httpHeaders": headers,
        "searchBook": search_book,
        "bookDetail": book_detail,
        "chapterList": chapter_list,
        "chapterContent": chapter_content,
        "bookWorld": book_world,
        "shudanList": {},
        "shudanDetail": stub("shudanDetail"),
        "searchShudan": stub("searchShudan"),
        "relatedWord": stub("relatedWord"),
        "shupingList": stub("shupingList"),
        "shupingHome": stub("shupingHome"),
    }


# ---------------------------------------------------------------- 校验 & 入口

SKIP_VALIDATE = {
    "actionID", "host", "parserID", "responseFormatType", "validConfig",
    "sourceName", "sourceUrl", "sourceType", "weight", "miniAppVersion",
    "lastModifyTime", "requestInfo", "JSParser",
}


def validate(result, issues):
    """用 lxml 编译每条 XPath，语法错的直接报出来。"""
    if etree is None:
        issues.append("未安装 lxml，跳过 XPath 语法校验")
        return 0
    bad = 0
    for name, src in result.items():
        for action, cfg in src.items():
            if not isinstance(cfg, dict) or action == "httpHeaders":
                continue
            groups = (
                [(f"bookWorld.{k}", v) for k, v in cfg.items()]
                if action == "bookWorld"
                else [(action, cfg)]
            )
            for label, group in groups:
                for field, value in group.items():
                    if field in SKIP_VALIDATE or not isinstance(value, str):
                        continue
                    xpath = value.partition("||@js:")[0].strip()
                    if not xpath or xpath.startswith(("@js:", "$")):
                        continue
                    try:
                        etree.XPath(xpath)
                    except etree.XPathSyntaxError as e:
                        bad += 1
                        issues.append(f"{name}.{label}.{field}: XPath 语法错误({e}) -> {xpath}")
    return bad


def load_sources(source):
    """从远端 URL 下载或读取本地书源 JSON。"""
    if source.startswith(("http://", "https://")):
        req = Request(source, headers={"User-Agent": "Mozilla/5.0"})
        with urlopen(req, timeout=60) as resp:
            raw = resp.read().decode("utf-8-sig")
        sources = json.loads(raw)
    else:
        with open(source, encoding="utf-8-sig") as f:
            sources = json.load(f)
    return [sources] if isinstance(sources, dict) else sources


def save_xbs(result, output_path):
    """将香色书源 JSON 加密并写入 .xbs 文件。"""
    payload = json.dumps(result, ensure_ascii=False, indent=2).encode("utf-8")
    encrypted, error = json2xbs(payload)
    if error:
        raise RuntimeError(f"加密 XBS 失败: {error}")
    with open(output_path, "wb") as f:
        f.write(encrypted)


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="阅读(legado)书源 -> 香色书源")
    parser.add_argument(
        "input", nargs="?", default=DEFAULT_SOURCE_URL, help="远端书源 URL 或本地 JSON 路径"
    )
    parser.add_argument(
        "-o", "--output", default="shuyuan_converted_xs.xbs", help="输出的 .xbs 文件路径"
    )
    parser.add_argument("--report", help="把跳过书源和舍弃元数据字段的原因写入该文件")
    parser.add_argument(
        "--allow-missing-metadata", action="store_true",
        help="不因非必需元数据规则无法转换而跳过书源；目录、正文等仍必须通过校验",
    )
    parser.add_argument("--only", help="只输出指定书源，多个用逗号分隔")
    args = parser.parse_args()

    sources = load_sources(args.input)

    if args.only:
        wanted = [n.strip() for n in args.only.split(",")]
        found = {(s.get("bookSourceName") or "").strip() for s in sources}
        missing = [n for n in wanted if n not in found]
        if missing:
            print(f"未找到书源: {missing}", file=sys.stderr)
        order = {n: i for i, n in enumerate(wanted)}
        sources = [s for s in sources if (s.get("bookSourceName") or "").strip() in order]
        sources.sort(key=lambda s: order[(s.get("bookSourceName") or "").strip()])

    if etree is None:
        parser.error("未安装 lxml，无法校验 XPath，未导出书源")

    issues, result, warnings = [], {}, []
    skipped = bad = 0
    for src in sources:
        source_issues = []
        metadata_warnings = [] if args.allow_missing_metadata else None
        name, converted = convert_source(src, source_issues, metadata_warnings=metadata_warnings)
        if not name:
            source_issues.append(f"跳过无 bookSourceName 的书源: {src.get('bookSourceUrl')}")
        else:
            bad += validate({name: converted}, source_issues)
        if source_issues:
            skipped += 1
            issues.extend(source_issues)
            issues.extend(metadata_warnings or [])
            continue
        result[name] = converted
        warnings.extend(metadata_warnings or [])

    if result:
        save_xbs(result, args.output)
        print(f"已导出 {len(result)} 个书源 -> {args.output}")
    else:
        print("没有符合条件的书源，未写入输出文件", file=sys.stderr)
    print(f"跳过 {skipped} 个书源，共 {len(issues)} 项问题，其中 XPath 语法错误 {bad} 条")
    if warnings:
        print(f"已导出书源中舍弃 {len(warnings)} 个非必需元数据字段")
    report = issues + [f"舍弃非必需元数据: {warning}" for warning in warnings]
    if args.report:
        with open(args.report, "w", encoding="utf-8") as f:
            f.write("\n".join(report))
        print(f"清单已写入 {args.report}")
    else:
        for item in report:
            print("  -", item)
    return 0 if result else 1


if __name__ == "__main__":
    sys.exit(main())
