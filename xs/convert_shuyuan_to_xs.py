# -*- coding: utf-8 -*-
r"""阅读(legado) 书源 -> 香色(xiangse) 书源 转换器。

搜索和详情简介默认将 “ ” 转成 「 」，--keep-desc-quotes 保留原样。
搜索规则为裸 a@href 时取首个链接；站点专用选择器和目录地址改写见同目录 site_rules.json。
错层小说网和 PO文屋仅在域名、目录入口和章节列表规则均匹配时改写目录地址。
无错书吧旧版目录降级为详情页的开始阅读及最新章节，不含完整目录；--report 记录该限制。
无错书吧正文需客户端支持 WebView，渲染后只读取 #booktxt 的直接子段落。
--webview auto（默认）按本地 webView 阶段布尔值、有效动静态样本、原生开关依次优先；
off 禁用，content 仅正文，all 强制四阶段。原生要求渲染时禁用会跳过，除非本地站点明确指定 false。
白羽搜索将已知表单改为带关键词的 GET；顶点详情优先读取正文区域，缺失时回退到页面元数据。
支持 bookUrl、tocUrl、chapterUrl 末尾的静态 webView 选项转移到下阶段，不执行自定义 webJs。
详情 init 支持静态 JSONPath 根、带引号和嵌套引用的 @put；HTML 模板可叠加作用域与末尾正则。
--webview-delay 0–30 秒（0 使用客户端默认值），--webview-report <文件> 记录开启阶段及潜在依赖。
--webview-probes <本地 JSON> 仅对手动指定的可信公开 GET 样本使用 curl 和独立 Chrome/Edge；
例如 {"https://example.org":{"chapterContent":"https://example.org/read/1"}}，也支持 searchBook、
bookDetail、chapterList。比较静态 XPath（不执行书源 JS），仅原文为空而渲染有效时建议开启。
浏览器执行站点脚本，不继承登录态；不提供样本时不启动浏览器。检测结果不代表客户端实测。
--html-samples 本地 UTF-8 JSON，按来源地址指定可信样本文件（相对清单目录），不联网、不执行脚本：
{"https://example.org":{"searchBook":"search.html","bookDetail":"detail.html","detailUrl":"https://example.org/book/1/",
"chapterList":"toc.html","searchPost":"post.html","searchGet":"get.html",
"searchRequest":{"url":"https://example.org/search","params":{"keyword":"{{key}}"}}}}
各项可选。GET/POST 样本须来自同一关键词，表单模板须完全一致且非空结果的书名和链接逐项相同才改 GET。
目录推导仅接受同源、入口和列表均验证的模板；--toc-overrides 也可指定 path:book-chapter、path:all-html、path:chapterlist。
模板见 template_rules.json，站点例外优先；无 init 的静态 HTML 详情按原规则优先补充 Open Graph 回退。

直接运行时使用默认远端书源，在脚本目录生成 xs_webview_auto.xbs、convert_report.txt 和 webview_report.txt。
默认开启 --allow-missing-metadata、--require-complete、--toc-bridge，可用对应的 --no- 选项关闭。
默认跳过转换失败或 XPath 语法错误的书源；已知降级分支和待客户端验证项写入报告。
--allow-missing-metadata 可舍弃无法转换的非必需元数据，--report 记录跳过和舍弃原因。
--require-complete 仅导出具有搜索、章节列表、章节链接和正文规则的书源，不代表联网实测。
同名书源追加序号，避免导出时覆盖。支持裸 Mozilla UA、简单 :has()、静态 HTML 多字段模板及换行 JS 方法链。
python .\convert_shuyuan_to_xs.py -o xs_remote.xbs --report xs_remote.txt
python .\convert_shuyuan_to_xs.py .\shuyuan.json -o xs_local.xbs --report xs_local.txt

字段契约取自 xs1.json / xs2.json 实测：
  - POST 用 {"POST":true, "httpParams":{...}}，GET 的 httpParams 作 query 参数
  - 简单的 legado HTML "||" 转为带条件的 XPath，保留首个非空分支
  - 支持 CSS :contains()、具名标签 :nth-of-type(n) 及常用的子元素位置伪类
  - 分类和最新章节的静态 && 按单值拼接，生成的字符串 XPath 仍需客户端验证
  - 支持正则清洗后接受限 result 表达式、meta 集合根和按 dt 过滤完整目录
  - --toc-overrides 可指定 JSON 文件：以站点 host 为键，值为已核实的 {{baseUrl}} 改写规则
  - 支持开放式列表索引 [n:]、字符串常量模板及单引号静态请求头
  - 支持列表倒序、JSON 多字段插值、单选择器插值和受限的 result 表达式，不执行输入脚本
  - 静态 getString/getElements 转选择器，单参数编码与时间格式化转香色 JS
  - URL 字段支持 legado 的 {$...} 插值；目录请求支持仅改写 baseUrl 的受限表达式
  - chapterList.requestInfo 的 result 是详情 URL，不能假定能读取详情页 HTML
  - --toc-bridge 实验性启用同源 HTML 目录中转：第 1 页只取入口，第 2 页起保留章节。
    依赖香色 DOM 后处理、空列表继续分页；多页目录还需原始响应及 XPathParserWithSource。
  - 字段 JS 的 baseUrl 映射到 params.responseUrl，支持受限切片、分割、捕获、URI 编解码和十六进制转义。
  - 整页单条搜索或单章列表缺少链接时使用当前响应地址；多条列表不推断链接。
  - 支持从链接提取数字 ID、按整数分桶并拼接封面或详情地址；textNodes 对应 /text()
"""
import argparse
import ast
import json
from pathlib import Path
import re
import sys
from urllib.parse import parse_qsl, quote, urljoin, urlsplit
from urllib.request import Request, urlopen

try:
    from xbstools import json2xbs
except ImportError:
    from .xbstools import json2xbs

try:
    from lxml import etree
except ImportError:
    etree = None

# DEFAULT_SOURCE_URL = (
#     "https://shuyuan-api.yiove.com/import/book-source-collection/fa456c32-1350-4e1e-855d-466eab42a041"
# )
DEFAULT_SOURCE_URL = (
    "https://shuyuan-api.yiove.com/import/book-source-collection/452b0928-417c-46c0-96db-d8c08a7cfb03"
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
    m = re.fullmatch(r"@put:\s*\{(.*)\}", init or "", re.S)
    if not m:
        return {}
    variables = {}
    body = m[1].strip()
    pos = 0
    while pos < len(body):
        entry = PUT_ENTRY.match(body, pos)
        if not entry:
            return {}
        pos = entry.end()
        key = entry[1] or entry[2] or entry[3]
        if key in variables:
            return {}
        variables[key] = ast.literal_eval(entry[4].replace(r'\/', '/'))
    return variables


def expand_get(rule, variables, stack=()):
    def sub(m):
        key = m.group(1)
        if key not in variables:
            raise Unsupported(f"@get:{{{key}}} 未在 init 中定义")
        if key in stack or len(stack) >= 12:
            raise Unsupported('详情变量循环引用或嵌套过深')
        value = variables[key]
        if value.count('@get:') > 1 or any(s in value for s in ('@js:', '<js>', '@put:')):
            raise Unsupported('变量仅支持静态单选择器引用')
        return expand_get(value, variables, stack + (key,))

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
        elif not stack and (rule.startswith(sep, i) or (sep == " " and char.isspace())):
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
    m = re.fullmatch(r"(.+?)\[\s*(\d+)\s*:\s*\]", token)
    if m:
        start = int(m.group(2)) + 1
        # Legado clamps an out-of-range slice start to the last element.
        return m.group(1), f"[position()>={start} or (last()<{start} and position()=last())]"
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
        variants = []
        for part in val.split('|'):
            optional = re.fullmatch(r'([\w:.-]*)([\w:-])\?([\w:.-]*)', part)
            if optional:
                variants.extend([optional[1] + optional[3], part.replace('?', '')])
            else:
                variants.append(part)
        conds = " or ".join(f'contains(@{attr}, "{v}")' for v in variants if v) or 'false()'
        return f"{node}[{conds}]"
    if op == "$=":
        return f'{node}[substring(@{attr}, string-length(@{attr}) - {len(val) - 1}) = "{val}"]'
    if op == "^=":
        return f'{node}[starts-with(@{attr}, "{val}")]'
    return f'{node}[contains(@{attr}, "{val}")]'


CSS_PSEUDO = re.compile(
    r"^([\w*#.-]*)(?::(contains)\(([^()]*)\)|:nth-child\(\s*([1-9]\d*)\s*\)"
    r"|:(first-child|last-child)|:not\(\s*:(first-child|last-child)\s*\))$"
)


def css_pseudo(token):
    """Translate the supported jsoup pseudo-classes, not arbitrary CSS expressions."""
    typed = re.fullmatch(r"([A-Za-z_][\w-]*)([.#][\w.#-]+)?:nth-of-type\(\s*([1-9]\d*)\s*\)", token)
    if typed:
        tag, qualifier, position = typed.groups()
        return tag + (qualifier or ""), f"[count(preceding-sibling::{tag}) = {int(position) - 1}]"
    has = re.fullmatch(r"([\w.#*-]*):has\(([A-Za-z_][\w-]*)\)", token)
    if has:
        return has[1] or "*", f"[descendant::{has[2]}]"
    match = CSS_PSEUDO.fullmatch(token)
    if not match:
        return token, ""
    selector, contains, text, nth, edge, excluded = match.groups()
    if contains:
        text = text.strip()
        if not text:
            raise Unsupported(":contains() 缺少查找文本")
        # XPath 1.0 只能用字符映射做大小写折叠；拒绝无法等价转换的非 ASCII 大小写。
        if "\\" in text or any(not ch.isascii() and ch.lower() != ch.upper() for ch in text):
            raise Unsupported(":contains() 含转义或非 ASCII 大小写字符")
        text = " ".join(text.split()).lower()
        upper = "".join(dict.fromkeys(ch.upper() for ch in text if ch.isascii() and ch.isalpha()))
        if '"' not in text:
            literal = f'"{text}"'
        else:
            literal = "concat(" + ", '\"', ".join(f'"{part}"' for part in text.split('"')) + ")"
        value = "normalize-space(.)"
        if upper:
            value = f'translate({value}, "{upper}", "{upper.lower()}")'
        condition = f"contains({value}, {literal})"
    elif nth:
        condition = f"count(preceding-sibling::*) = {int(nth) - 1}"
    else:
        axis = "preceding-sibling" if (edge or excluded) == "first-child" else "following-sibling"
        condition = f"{axis}::*" if excluded else f"not({axis}::*)"
    return selector or "*", f"[{condition}]"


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
    parts = []
    for group in split_top(token, ">"):
        if not group.strip():
            raise Unsupported(f"无效的子节点选择器 {token!r}")
        if parts:
            parts.append(">")
        parts.extend(part for part in split_top(group.strip(), " ") if part)
    path, pred = "", ""
    for i, part in enumerate(parts):
        if part == ">":
            continue
        name, p = split_index(part)
        name, pseudo = css_pseudo(name)
        if not pseudo and re.search(r":[\w-]+\(", name) and not attr_selector(name):
            raise Unsupported(f"无法识别的 CSS 伪类 {name!r}")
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
        node += pseudo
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
    explicit_css = base.lower().startswith('@css:')
    if explicit_css:
        base = base[5:]

    tokens = []
    for part in split_top(base, '@'):
        part = part.strip()
        if not part:
            continue
        if not explicit_css:
            if re.fullmatch(r'(?:class|id|tag)\.[\w-]+(?:\.\d+)?(?:\.tag\.[\w-]+(?:\.-?\d+)?)+', part):
                tokens.extend(re.split(r'\.(?=tag\.)', part))
                continue
            attr = re.fullmatch(r'(name|property)\.([\w:.-]+)', part)
            if attr and base.endswith('@content'):
                part = f'[{attr[1]}="{attr[2]}"]'
        tokens.append(part)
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
    return first_nonempty(paths)


def first_nonempty(paths):
    return " | ".join(
        [paths[0]] + [f"({path})[not({' | '.join(paths[:index])})]"
                      for index, path in enumerate(paths[1:], 1)]
    )


def html_template(rule, item_tag, root=''):
    parts = re.split(r"\{\{@@?([^{}]+)\}\}", rule)
    values = []
    for i, part in enumerate(parts):
        if i % 2:
            if (not part.endswith(("@text", "@content", "@title", "@alt", "@ownText"))
                    or part.startswith(("/", "$", "@xpath:"))
                    or any(op in part for op in ("##", "||", "&&", "%%", "~=", "～="))):
                raise Unsupported("HTML 插值仅支持静态单值文本或属性")
            values.append(f"string({rule_to_xpath(part, item_tag, root)})")
        elif part:
            if "{{" in part or "}}" in part or ('"' in part and "'" in part):
                raise Unsupported("不支持的 HTML 插值")
            quote = "'" if '"' in part else '"'
            values.append(quote + part + quote)
    return "concat(" + ", ".join(values) + ")"


def metadata_concat(base, item_tag, root):
    values = []
    for part in split_top(base, "&&"):
        part = part.strip()
        if (not part.endswith(("@text", "@content")) or part.startswith(("/", "$", "@xpath:"))
                or len(split_top(part, "||")) > 1 or "~=" in part or "～=" in part):
            raise Unsupported("仅支持单值文本或属性的静态 && 组合")
        path = rule_to_xpath(part, item_tag, root)
        values.append(f"string({path})")
    return "normalize-space(concat(" + ", ' ', ".join(values) + "))"


def regex_steps_to_js(steps, previous="", final_expr="result"):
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
        f"return {final_expr};"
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


JS_ESCAPE = r"""\\(?:["'\\/bfnrtv]|x[0-9a-fA-F]{2}|u[0-9a-fA-F]{4})"""
JS_STRING = rf"""(?:"(?:[^"\\\r\n\u2028\u2029]|{JS_ESCAPE})*"|'(?:[^'\\\r\n\u2028\u2029]|{JS_ESCAPE})*')"""
PUT_ENTRY = re.compile(rf'''\s*(?:"(\w+)"|'(\w+)'|(\w+))\s*:\s*({JS_STRING})\s*(?:,|$)''')
JS_REGEX = r"/(?!\*)(?:[^/\\\r\n\u2028\u2029]|\\[^\r\n\u2028\u2029])+/g?i?m?"
JS_REPLACE = rf"\.replace\(\s*(?:{JS_STRING}|{JS_REGEX})\s*,\s*{JS_STRING}\s*\)"
JS_SLICE = r"\.(?:substring|slice)\(\s*-?[0-9]+(?:\s*,\s*-?[0-9]+)?\s*\)"
JS_SPLIT = rf"\.split\({JS_STRING}\)(?:\[[0-9]+\]|\.pop\(\)|\.join\({JS_STRING}\))"
JS_METHOD = rf"(?:\.(?:trim|toString|toLowerCase|toUpperCase|reverse)\(\)|{JS_REPLACE}|{JS_SLICE}|{JS_SPLIT})"
JS_CHAIN = rf"(?:\s*{JS_METHOD})*"
JS_VALUE = rf"(?:result|baseUrl|String\((?:result|baseUrl)\)){JS_CHAIN}"
JS_TERM = rf"(?:{JS_STRING}|{JS_VALUE}|(?:decodeURI|decodeURIComponent|encodeURIComponent)\({JS_VALUE}\))"
JS_EXPR = re.compile(rf"(?:return[ \t]+|result\s*=\s*)?({JS_TERM}(?:\s*\+\s*{JS_TERM})*)\s*;?")
JAVA_SELECTOR = re.compile(
    r"""java\.(getString|getElements)\(\s*(['"])([^\\\r\n]+?)\2\s*\)"""
)
JSON_PATH = r"\$(?:\.[\w-]+|\[\d+\])+"
JSON_URL_SLOT = re.compile(r"\{(" + JSON_PATH + r")\}")
URL_FIELDS = (".bookUrl", ".chapterUrl", ".nextTocUrl", ".nextContentUrl")
TOC_URL_TERM = rf"(?:{JS_STRING}|(baseUrl)\b{JS_CHAIN})"
TOC_URL_EXPR = re.compile(rf"{TOC_URL_TERM}(?:\s*\+\s*{TOC_URL_TERM})*")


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


def json_template(rule, *, url=False):
    """香色 JSON 字段脚本中的 result 是当前记录，不是整份响应文本。"""
    parts = JSON_URL_SLOT.split(rule) if url else re.split(r"\{\{([^{}]+)\}\}", rule)
    terms, slots = [], []
    for index, part in enumerate(parts):
        if index % 2 == 0:
            if (url and ("{" in part or "}" in part)) or "{{" in part or "}}" in part:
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
        if url:
            terms.append(f"values[{len(slots)}]")
            slots.append(value)
        else:
            terms.append(f"((result) => result == null ? '' : ({transform}))({value})")
    if url:
        return (
            JSON_ROW_JS + f"const values = [{', '.join(slots)}];\n"
            "if (values.some(v => (typeof v !== 'string' && typeof v !== 'number') "
            "|| String(v).trim() === '')) return '';\n"
            f"return ({' + '.join(terms)});"
        )
    return JSON_ROW_JS + "return " + " + ".join(terms) + ";"


BUCKET_URL = re.compile(
    r"(?:var\s+id\s*=\s*result\.match\((?P<direct>/[^\r\n]+/)\)\[1\]"
    r"|r\s*=\s*result\.match\((?P<indirect>/[^\r\n]+/)\)\s*;?\s*id\s*=\s*r\[1\])"
    r"\s*;?\s*var\s+iid\s*=\s*parseInt\(id\s*/\s*([1-9]\d{0,8})\)\s*;\s*"
    rf"({JS_STRING}(?:\s*\+\s*(?:iid|id|{JS_STRING}))+?)\s*;?"
)


def bucket_url_expression(body):
    """仅接受数字 ID 捕获、整数分桶和字面量拼接，不执行输入脚本。"""
    match = BUCKET_URL.fullmatch(body)
    if not match:
        return None
    direct, indirect, divisor, template = match.groups()
    pattern = direct or indirect
    if pattern not in (r'/(\d+)\/?$/', r'/(\d+)\.html/', r'/_(\d+)/', r'/(\d+)$/'):
        return None
    return (f"(function(m) {{ if (!m) return ''; const id = m[1]; "
            f"const iid = parseInt(id / {divisor}); return {template}; "
            f"}})(String(result).match({pattern}))")


JS_TOKEN = re.compile(rf"{JS_STRING}|{JS_REGEX}|\bbaseUrl\b")


def field_expression(expr):
    # 只替换标识符，不能改写字符串和正则中的 baseUrl。
    for token in JS_TOKEN.finditer(expr):
        literal = token.group()
        if literal.startswith('/'):
            try:
                re.compile(literal[1:literal.rfind('/')])
            except re.error as e:
                raise Unsupported(f"无法校验 JS 正则: {e}") from e
    return JS_TOKEN.sub(lambda m: 'params.responseUrl' if m[0] == 'baseUrl' else m[0], expr)


FIELD_CAPTURE = re.compile(
    rf"(?:var|let|const)\s+([A-Za-z_]\w*)\s*=\s*(result|baseUrl)\.match\(({JS_REGEX})\)\s*;\s*"
    rf"(?:return[ \t]+)?(?:({JS_STRING})\s*\+\s*)?\1\[([1-9]\d*)\](?:\s*\+\s*({JS_STRING}))?\s*;?"
)


def capture_expression(match):
    _, source, literal, prefix, index, suffix = match.groups()
    pattern, flags = literal[1:].rsplit('/', 1)
    try:
        if 'g' in flags or len(index) > 5 or int(index) > re.compile(pattern).groups:
            raise Unsupported('无效的 JS 捕获组')
    except re.error as e:
        raise Unsupported(f'无法校验 JS 正则: {e}') from e
    value = 'params.responseUrl' if source == 'baseUrl' else 'result'
    parts = [part for part in (prefix, f'm[{index}]', suffix) if part]
    return (f"(function(m) {{ return m && m[{index}] != null ? {' + '.join(parts)} : ''; "
            f"}})(String({value}).match({literal}))")


def split_js_rule(rule, is_list=False):
    """只翻译已知可移植的表达式，不透传任意书源脚本。"""
    match = re.fullmatch(r"(.*?)(?:@js:(.*)|<js>(.*?)</js>)", rule, re.S)
    if match:
        selector, inline, block = match.groups()
        body = (inline or block or "").strip()
        if body.startswith("java.") or re.match(r"(?:return\s+|result\s*=\s*)java\.", body):
            return translate_java(selector.strip(), body, is_list)
        if selector.strip() and not is_list and (bucket := bucket_url_expression(body)):
            return selector.strip(), bucket
        if not is_list and (capture := FIELD_CAPTURE.fullmatch(body)):
            return selector.strip(), capture_expression(capture)
        expr = JS_EXPR.fullmatch(body)
        if not expr:
            raise Unsupported("JS 含未适配的表达式或外部依赖")
        return selector.strip(), field_expression(expr[1])
    if "@js:" in rule or "<js>" in rule or "</js>" in rule:
        raise Unsupported("不支持的混合 JS 规则")
    if "{{" in rule:
        constant = re.fullmatch(rf"\{{\{{\s*({JS_STRING})\s*\}}\}}", rule)
        if constant and not is_list:
            return "", constant[1]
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


# 只识别按最近标题切换状态的过滤器，不执行书源脚本。
FULL_TOC_FILTER = re.compile(r'''@js:\s*
    (?:var|let|const)\s+(?P<rows>\w+)\s*=\s*java\.getElements\(\s*
    (?P<selector_quote>['"])(?P<parent>[\w.@#-]+)@children(?P=selector_quote)\s*\)\s*;\s*
    (?:var|let)\s+(?P<flag>\w+)\s*=\s*false\s*;\s*
    (?P=rows)\.filter\(\s*function\s*\(\s*(?P<node>\w+)\s*\)\s*\{\s*
    (?:var|let|const)\s+(?P<html>\w+)\s*=\s*String\(\s*(?P=node)\s*\)\s*;\s*
    if\s*\(\s*/\^<(?P<header>[a-z][a-z0-9]*)\\b/i\.test\((?P=html)\)\s*\)\s*\{\s*
    (?P=flag)\s*=\s*(?P=html)\.indexOf\(\s*(?P<quote>['"])(?P<label>[^'"\\\r\n]+)(?P=quote)\s*\)
    \s*===\s*-1\s*;\s*\}\s*
    return\s+(?P=flag)\s*&&\s*/\^<(?P<item>[a-z][a-z0-9]*)\\b/i\.test\((?P=html)\)\s*;\s*
    \}\s*\)\s*;?''', re.X)


def filtered_toc_xpath(match):
    parent = rule_to_xpath(match['parent'])
    if not parent.startswith(('//', '(')) or match['header'] == match['item']:
        raise Unsupported('无法识别目录分组结构')
    return (f"{parent}/{match['item']}[preceding-sibling::{match['header']}[1]"
            f"[not(contains(., \"{match['label']}\"))]]")


def convert_rule(rule, issues, where, variables=None, item_tag="*", root=""):
    """legado 规则 -> 香色规则字符串，失败时记录到 issues 并返回 ''。"""
    if not rule or not str(rule).strip():
        return ""
    rule = str(rule)
    try:
        if variables:
            rule = expand_get(rule, variables)
        stripped = rule.strip()
        if root.startswith('$'):
            path, sep, suffix = stripped.partition('##')
            path = path.removeprefix('@json:').strip()
            if re.fullmatch(JSON_PATH, path):
                path = path[1:]
            elif re.fullmatch(r'[A-Za-z_]\w*(?:\.\w+|\[\d+\])*', path):
                path = '.' + path
            else:
                raise Unsupported('JSON 根节点内仅支持静态相对字段')
            stripped, root = root + path + sep + suffix, ''
        if where.endswith(".ruleContent.content"):
            stripped = stripped.replace("{{title}}", "{{chapter.title}}")
        if where.endswith(".ruleToc.chapterList") and (match := FULL_TOC_FILTER.fullmatch(stripped)):
            return filtered_toc_xpath(match)
        reverse = len(stripped) > 1 and stripped.startswith("-") and not stripped.startswith("--")
        is_list = where.endswith((".chapterList", ".bookList", ".init"))
        if (where.endswith(".ruleContent.content") and has_title_pattern(stripped)
                and "@js:" not in stripped and "<js>" not in stripped):
            rule, expr = stripped, ""
        elif (where.endswith(URL_FIELDS) and "{{" not in stripped
                and JSON_URL_SLOT.search(stripped) and not root):
            if not stripped.startswith(("http://", "https://", "/")) or re.search(
                r"[\s<>]|##|\|\||&&|%%|@js:|@(?:get|put):", stripped
            ):
                raise Unsupported("不支持的 JSON URL 插值格式")
            return json_template(stripped, url=True)
        elif (not is_list and stripped.count("{{") > 1
              and "@js:" not in stripped and "<js>" not in stripped):
            if '{{@' in stripped and where.endswith(('.kind', '.lastChapter', '.intro', '.author', '.name', '.chapterName', '.wordCount')):
                template, steps = parse_regex_suffix(stripped)
                if '{{' in stripped[len(template):] or template.count('{{') != stripped.count('}}'):
                    raise Unsupported('不支持插值内部的正则清洗')
                xpath = html_template(template, item_tag, root)
                return regex_steps_to_js(steps, xpath) if steps else xpath
            if root or '##' in stripped:
                raise Unsupported('不支持带作用域或正则的动态模板')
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
        if len(split_top(base, "%%")) > 1:
            raise Unsupported("不支持交替合并结果（%%）")
        branches = [branch for branch in split_top(base, "||") if branch.strip()]
        if len(split_top(base, "&&")) > 1:
            if not where.endswith((".kind", ".lastChapter")) or len(branches) != 1:
                raise Unsupported("仅支持分类和最新章节的静态 && 组合")
            xpath = metadata_concat(base, item_tag, root)
        elif len(branches) > 1:
            xpath = fallback_xpath(branches, item_tag, root, is_list)
        else:
            xpath = rule_to_xpath(branches[0], item_tag, root) if branches else ""
        if not xpath:
            raise Unsupported("缺少静态选择器")
        if steps:
            if expr and (is_list or not JS_EXPR.fullmatch(expr)):
                raise Unsupported("不支持该正则与 JS 组合")
            return regex_steps_to_js(steps, xpath, expr or "result")
        if expr:
            return f"{xpath}||@js:\nreturn {expr};"
        return xpath
    except Unsupported as e:
        issues.append(f"{where}: {e}，需人工改写 -> {rule}")
        return ""


# ---------------------------------------------------------------- 请求构造


TOC_URL_CAPTURE = re.compile(
    rf"(?:var|let|const)\s+([A-Za-z_$][\w$]*)\s*=\s*baseUrl\.match\(\s*({JS_REGEX})\s*\)\s*;"
    rf"\s*(?:return\s+)?({JS_STRING})\s*\+\s*\1\[([1-9]\d*)\]"
    rf"(?:\s*\+\s*({JS_STRING}))?"
)


CATALOG_PATHS = {
    'book-chapter': (r'/book/([\w-]+\.html)', '/book/chapter/$1'),
    'all-html': (r'/(\d+_\d+)/?', '/$1/all.html'),
    'chapterlist': (r'/book/([\w-]+)/?', '/chapterlist/$1/'),
}


def sample_catalog_rule(host, samples, toc_rule, toc_list):
    detail = urlsplit(samples['detailUrl'])
    origin = urlsplit(host)
    if (detail.scheme, detail.netloc) != (origin.scheme, origin.netloc) or not toc_list.startswith(('/', '(')):
        return None
    doc = samples['bookDetail']
    try:
        links = doc.xpath(rule_to_xpath(toc_rule))
        if not isinstance(links, list) or len(links) != 1 or not isinstance(links[0], str) or not links[0].strip():
            return None
        target = urlsplit(urljoin(detail.geturl(), links[0].strip()))
        if (target.scheme, target.netloc) != (detail.scheme, detail.netloc):
            return None
        if target.path == detail.path and target.query == detail.query and doc.xpath(toc_list):
            return 'baseUrl'
        if target.query or 'chapterList' not in samples or not samples['chapterList'].xpath(toc_list):
            return None
        for key, (pattern, replacement) in CATALOG_PATHS.items():
            match = re.fullmatch(pattern, detail.path)
            if match and target.path == replacement.replace('$1', match[1]):
                return 'path:' + key
    except (Unsupported, etree.XPathError):
        return None
    return None


def build_toc_request_info(rule):
    """仅转换以详情地址为输入的字符串表达式，不把 HTML result 当作网址。"""
    rule = rule.strip()
    if rule.startswith('path:') and rule[5:] in CATALOG_PATHS:
        pattern, replacement = CATALOG_PATHS[rule[5:]]
        return ('@js:\nconst m = String(result).match(/^(https?:\\/\\/[^/?#]+)?'
                + pattern.replace('/', r'\/') + r'(?:[?#].*)?$/);' + '\n'
                + "if (!m) throw new Error('Unexpected detail path');\n"
                + "return (m[1] || '') + " + json.dumps(replacement).replace('$1', '" + m[2] + "') + ';')
    match = re.fullmatch(r"(?:@js:(.*)|<js>(.*?)</js>)", rule, re.S)
    if match:
        body = (match[1] or match[2] or "").strip().removesuffix(";").strip()
        body = re.sub(r"^return\s+", "", body)
    else:
        template = re.fullmatch(r"([^{}\s<>,#]*)\{\{\s*(baseUrl.*?)\s*\}\}([^{}\s<>,#]*)", rule)
        if not template:
            return ""
        before, body, after = template.groups()
        if before and not before.startswith(("http://", "https://")):
            return ""
        body = f"{json.dumps(before)} + {body} + {json.dumps(after)}"
    capture = TOC_URL_CAPTURE.fullmatch(body) if match else None
    expr = TOC_URL_EXPR.fullmatch(body)
    if not capture and (not expr or not any(expr.groups())):
        return ""
    for token in re.finditer(rf"{JS_STRING}|{JS_REGEX}", body):
        literal = token.group()
        if literal.startswith("/"):
            try:
                re.compile(literal[1:literal.rfind("/")])
            except re.error:
                return ""
    request = (
        "@js:\nconst baseUrl = result;\n"
        "if (typeof baseUrl !== 'string' || !baseUrl) throw new Error('Missing detail URL');\n"
    )
    if capture:
        _, regex, prefix, index, suffix = capture.groups()
        if regex[regex.rfind("/") + 1:].startswith("g"):
            return ""
        return request + (
            f"const matched = baseUrl.match({regex});\n"
            f"if (!matched || !matched[{index}]) throw new Error('Missing catalog URL capture');\n"
            f"return {prefix} + matched[{index}]" + (f" + {suffix};" if suffix else ";")
        )
    return request + f"return ({body});"


def install_toc_bridge(rule, chapter, root):
    """详情作为目录第 1 页，只传递入口链接，不保留详情中的最新章节。"""
    if (chapter['responseFormatType'] != 'html' or not chapter.get('list')
            or not chapter.get('url') or not chapter.get('title')):
        return False
    slot = re.fullmatch(r'(https?://[^\s{}]+|/[^\s{}]*)\{\{@@([^{}]+@data-[\w-]+)\}\}([^\s{}]*)', rule)
    if slot:
        rule = slot[2]
    if any(marker in rule for marker in ('##', '{{', '@js:', '<js>', '@put:', '@get:', '&&', '%%')):
        return False
    branches = split_top(rule, '||')
    if not slot and not all(part.strip().endswith(('@href', '@content')) for part in branches):
        return False
    errors = []
    entry = convert_rule(rule, errors, 'ruleBookInfo.tocUrl', root=root)
    if errors or not entry.startswith(('/', '(')) or '||' in entry:
        return False
    following = chapter.get('nextPageUrl')
    if slot:
        if following:
            return False
        entry += ('||@js:\nif (!result) return "";\nreturn ' + json.dumps(slot[1])
                  + ' + encodeURIComponent(result) + ' + json.dumps(slot[3]) + ';')
    if following:
        if not following.startswith(('/', '(')) or '||' in following:
            return False
        if etree is None:
            return False
        try:
            etree.XPath(entry)
            etree.XPath(following)
        except etree.XPathSyntaxError:
            return False
        chapter['nextPageUrl'] = (
            '@js:\nconst xp = Number(params.pageIndex) === 1 ? ' + json.dumps(entry)
            + ' : ' + json.dumps(following) + ';\n'
            'const doc = params.nativeTool.XPathParserWithSource(result);\n'
            'const nodes = doc.queryWithXPath(xp);\n'
            'return nodes && nodes.length ? nodes[0].content() : "";'
        )
    else:
        chapter['nextPageUrl'] = entry
    chapter['moreKeys'] = {'maxPage': 201 if following else 2}
    chapter['JSParser'] = r'''function functionName(config, params, result) {
  const first = Number(params.pageIndex) === 1;
  if (!result || !params.pageIndex) throw new Error('Missing catalog page context');
  const page = {list: first ? [] : result.list, success: true};
  if (!Array.isArray(page.list)) throw new Error('Missing catalog list');
  let next = result.nextPageUrl;
  if (Array.isArray(next)) next = next[0];
  if (!first && config.moreKeys.maxPage === 2) next = '';
  if (next) {
    next = String(next).trim().split('#')[0];
    const base = params.responseUrl;
    const origin = base.match(/^https?:\/\/[^/?#]+/i)[0];
    if (!next || /[\\\x00-\x20]/.test(next)) throw new Error('Invalid catalog link');
    if (next.startsWith('//')) next = base.split(':')[0] + ':' + next;
    else if (next.startsWith('/')) next = origin + next;
    else if (next.startsWith('?')) next = base.split(/[?#]/)[0] + next;
    else if (!/^[a-z][\w+.-]*:/i.test(next)) {
      const path = base.split(/[?#]/)[0].slice(origin.length);
      next = origin + (path ? path.slice(0, path.lastIndexOf('/') + 1) : '/') + next;
    }
    if (!next.startsWith(origin + '/') || next === base.split('#')[0])
      throw new Error('Invalid catalog destination');
    page.nextPageUrl = next;
    page.more = page.autoRequestMore = true;
  } else if (first) throw new Error('Missing catalog link');
  return page;
}'''
    return True


def parse_static_headers(raw):
    """Accept static browser user agents and flat objects without evaluating JS."""
    if re.fullmatch(r"Mozilla/\d+(?:\.\d+)? [\x20-\x7e]+", raw) and not re.search(r"[{}<>]|@js:", raw):
        return {"User-Agent": raw}
    try:
        headers = json.loads(raw)
    except json.JSONDecodeError:
        entry = rf"{JS_STRING}\s*:\s*{JS_STRING}"
        if not re.fullmatch(rf"\s*\{{\s*{entry}(?:\s*,\s*{entry})*\s*,?\s*\}}\s*", raw):
            raise Unsupported("header 不是受支持的静态对象") from None
        # Match literal tokens before normalizing quotes so apostrophes in values survive.
        def decode_literal(token):
            return ast.literal_eval(token.replace(r"\/", "/"))

        try:
            headers = {decode_literal(k): decode_literal(v) for k, v in
                       re.findall(rf"({JS_STRING})\s*:\s*({JS_STRING})", raw)}
        except (ValueError, SyntaxError) as e:
            raise Unsupported("header 含无效字符串") from e
    if not isinstance(headers, dict) or any(
        not re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+", k)
        or not isinstance(v, str) or re.search(r"[\x00-\x08\x0a-\x1f\x7f]", v)
        for k, v in headers.items()
    ):
        raise Unsupported("header 必须是合法的 HTTP 字符串键值对象")
    return headers


def parse_search_url(search_url, *, options=None):
    """解析 legado searchUrl，返回 (url, method, params_dict)。"""
    search_url = (search_url or "").strip()
    if not search_url:
        return "", "GET", {}

    url, cfg = search_url, {}
    parts = split_top(search_url, ",")
    for index in range(1, len(parts)):
        if not parts[index].lstrip().startswith("{"):
            continue
        url = ",".join(parts[:index]).strip()
        raw = ",".join(parts[index:]).strip()
        try:
            cfg = json.loads(raw)
        except json.JSONDecodeError:
            try:
                cfg = json.loads(raw.replace("'", '"'))  # legado 允许单引号
            except json.JSONDecodeError:
                raise Unsupported("searchUrl 请求选项不是合法 JSON") from None
        break

    method = str(cfg.get("method", "GET")).upper()
    if method not in {"GET", "POST"}:
        raise Unsupported(f"searchUrl 请求方法未适配: {method}")
    body = cfg.get('body') or ''
    charset = str(cfg.get('charset') or 'utf-8').lower()
    try:
        if isinstance(body, dict) and all(isinstance(v, (str, int, float)) for v in body.values()):
            pairs = [(k, str(v)) for k, v in body.items()]
        elif isinstance(body, str) and not body.lstrip().startswith(('{', '[')):
            pairs = parse_qsl(body, keep_blank_values=True, encoding=charset, errors='strict')
        else:
            raise Unsupported('仅支持表单请求参数')
    except (UnicodeError, LookupError) as exc:
        raise Unsupported('表单参数编码无效') from exc
    params = dict(pairs)
    if len(params) != len(pairs):
        raise Unsupported('httpParams 无法保留重复表单键')
    if options is not None and charset not in ('utf8', 'utf-8'):
        options['searchCharset'] = charset
    flag = cfg.get('webView', False)
    if not isinstance(flag, (bool, str)) or str(flag).lower() not in ('true', 'false'):
        raise Unsupported('searchUrl webView 必须是布尔值')
    if str(flag).lower() == 'true':
        js_value(url)
        if set(cfg) - {'webView', 'method', 'body', 'charset'} or str(cfg.get('charset', 'UTF-8')).lower() not in ('utf-8', 'utf8'):
            raise Unsupported('searchUrl WebView 含未适配的参数或编码')
        if options is None:
            raise Unsupported('searchUrl 需要 WebView，未提供请求配置')
        options['searchBook'] = True
    return url, method, params


def load_html_samples(filename):
    manifest = Path(filename)
    data = json.loads(manifest.read_text(encoding='utf-8-sig'))
    if not isinstance(data, dict) or etree is None:
        raise ValueError('需要按书源地址分组的 JSON 对象和 lxml')
    for group in data.values():
        if not isinstance(group, dict):
            raise ValueError('样本组必须为对象')
        for key, value in group.items():
            if key in ('searchRequest', 'detailUrl'):
                if not isinstance(value, dict if key == 'searchRequest' else str):
                    raise ValueError(f'无效样本配置：{key}')
                continue
            if key not in ('searchBook', 'bookDetail', 'chapterList', 'searchPost', 'searchGet') or not isinstance(value, str):
                raise ValueError(f'无效样本字段：{key}')
            doc = etree.HTML((manifest.parent / value).read_text(encoding='utf-8-sig'))
            if doc is None:
                raise ValueError(f'空样本：{value}')
            group[key] = doc
    return data


def matching_search_samples(samples, rules, url, params):
    if (not any('{{key}}' in value for value in params.values())
            or samples.get('searchRequest') != {'url': url, 'params': params}):
        return False
    if not all(rules.get(k) and not any(mark in rules[k] for mark in ('##', '||', '@js:', '<js>', '{{'))
               for k in ('bookList', 'name', 'bookUrl')):
        return False
    try:
        rows = rule_to_xpath(rules['bookList'])
        fields = [rule_to_xpath(rules[k]) for k in ('name', 'bookUrl')]
        results = []
        for key in ('searchPost', 'searchGet'):
            records = []
            for row in samples[key].xpath(rows):
                if not isinstance(row, etree._Element):
                    return False
                tree = etree.ElementTree(row)
                record = tuple(tree.xpath(f'normalize-space({p})') for p in fields)
                if not all(record):
                    return False
                records.append(record)
            results.append(records)
        return bool(results[0]) and results[0] == results[1]
    except (Unsupported, etree.XPathError, TypeError):
        return False


def query_url(url, params):
    def encode(value):
        return ''.join(part if part in ('{{key}}', '{{page}}') else quote(part, safe='')
                       for part in re.split(r'(\{\{(?:key|page)\}\})', value))

    base, sep, fragment = url.partition('#')
    query = '&'.join(f'{quote(k, safe="")}={encode(v)}' for k, v in params.items())
    return base + ('&' if '?' in base else '?') + query + sep + fragment


def js_value(template, encode=False):
    """把含 {{key}}/{{page}} 的模板转成 JS 表达式。

    encode 仅用于直接拼进 URL 字符串的场景；httpParams 里的值香色会自己编码。
    """
    if re.search(r"@js:|</?js>|[{}]", re.sub(r"\{\{(?:key|page)\}\}", "", template), re.I):
        raise Unsupported("searchUrl 或请求参数含未适配的 JS 或模板；仅支持 {{key}} 和 {{page}}")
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
    try:
        url_expr = js_value(url, encode=True)
        if host and not url.startswith("http"):
            url_expr = js_value(urljoin(host + "/", url), encode=True)
        entries = ", ".join(
            f'{json.dumps(k, ensure_ascii=False)}: {js_value(v)}' for k, v in params.items()
        )
    except Unsupported as e:
        issues.append(f"{where}: {e}")
        return ""
    lines = ["@js:", f"let url = {url_expr};", "return {", '  "url": url,']
    if method == "POST":
        lines.append('  "POST": true,')
    if params:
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


SITE_RULES = json.loads(Path(__file__).with_name('site_rules.json').read_text(encoding='utf-8-sig'))


TEMPLATE_RULES = json.loads(Path(__file__).with_name('template_rules.json').read_text(encoding='utf-8-sig'))


def apply_site_rules(src, host, notes=None, samples=None):
    def matches(patch):
        return all((src.get(group) or {}).get(key) == value
                   for group, fields in patch['match'].items() for key, value in fields.items())

    result = src.copy()
    # 只有本地站点配置可启用 WebView，不信任远端同名字段。
    result['_webview'] = {}
    result['_searchQuery'] = None
    for template in TEMPLATE_RULES:
        stage, signature = next(iter(template['sample'].items()))
        doc = (samples or {}).get(stage)
        exact = 'match' in template and matches(template)
        if not exact and (doc is None or not doc.xpath(signature)):
            continue
        for group, fields in template['replace'].items():
            original = src.get(group) or {}
            if original.get('init') or any(str(original.get(k, '')).startswith(('$', '@js:', '<js>')) for k in fields):
                continue
            merged = original.copy()
            if exact:
                merged.update(fields)
            else:
                scope = etree.ElementTree(doc)
                if stage == 'searchBook':
                    rows = doc.xpath(rule_to_xpath(fields['bookList']))
                    if not rows:
                        continue
                    scope = etree.ElementTree(rows[0])
                for key, value in fields.items():
                    old = original.get(key)
                    context = doc if key == 'bookList' else scope
                    if not value or (old and any(mark in old for mark in ('@js:', '<js>', '||', '&&', '{{'))):
                        continue
                    try:
                        if old and context.xpath(rule_to_xpath(old)):
                            continue
                    except (Unsupported, etree.XPathError):
                        continue
                    if context.xpath(rule_to_xpath(value)):
                        merged[key] = value
            result[group] = merged
            if notes is not None and merged != original:
                notes.append(f"模板匹配：{host} {template['template']}")
    for site in SITE_RULES:
        if host not in site['hosts'] or not matches(site):
            continue
        for patch in [site, *site.get('optional', [])]:
            if matches(patch):
                if patch.get('contentWebView') is True:
                    result['_webview']['chapterContent'] = True
                result['_webview'].update(patch.get('webView', {}))
                if 'searchQuery' in patch:
                    result['_searchQuery'] = patch['searchQuery']
                if notes is not None and patch.get('note'):
                    notes.append(f"降级转换：{src.get('bookSourceName') or host} {patch['note']}")
                for group, fields in patch['replace'].items():
                    result[group] = {**(result.get(group) or {}), **fields}
    return result


WEBVIEW_STAGES = ('searchBook', 'bookDetail', 'chapterList', 'chapterContent')
VIEW_OPTION = r'''\s*,\s*\{\s*(?:"webView"|'webView'|webView)\s*:\s*(?:true|"true"|'true')\s*\}\s*'''
VIEW_SUFFIX = re.compile(rf'(?P<path>.+?)##\$##{VIEW_OPTION}', re.S)
VIEW_APPEND = re.compile(
    rf'''(?P<path>.*?)(?:@js:|<js>)\s*(?:return\s+)?(?P<value>String\(result\)|result|baseUrl)'''
    rf'''\s*\+\s*(?P<quote>['"]){VIEW_OPTION}(?P=quote)\s*;?\s*(?:</js>)?''', re.S)


def native_webviews(src, native):
    # 阅读把请求选项追加到上一阶段产出的 URL；香色必须把开关放在下一阶段。
    result = src.copy()
    for group, key, stage in [('ruleSearch', 'bookUrl', 'bookDetail'),
                              ('ruleExplore', 'bookUrl', 'bookDetail'),
                              ('ruleBookInfo', 'tocUrl', 'chapterList'),
                              ('ruleToc', 'chapterUrl', 'chapterContent')]:
        fields = src.get(group) or {}
        rule = fields.get(key)
        if not isinstance(rule, str) or 'webView' not in rule:
            continue
        match = VIEW_SUFFIX.fullmatch(rule.strip())
        if match:
            path = match['path'].strip()
        else:
            match = VIEW_APPEND.fullmatch(rule.strip())
            if not match:
                continue
            path = match['path'].strip()
            if match['value'] == 'baseUrl':
                if path or key != 'tocUrl':
                    continue
                path = 'baseUrl'
        if path:
            result[group] = dict(fields, **{key: path})
            native[stage] = True
    return result


def webview_request(request, delay):
    fields = 'webView: true' + (f', webViewJsDelay: {delay}' if delay else '')
    if not request:
        return '@js:\nreturn {url: result, httpHeaders: config.httpHeaders, ' + fields + '};'
    # 搜索返回请求对象，目录改写返回字符串。保留原始 POST、缓存和 URL 计算。
    return ('@js:\nconst req = (function() {\n' + request[4:] + '\n})();\n'
            'const options = typeof req === "string" ? {url:req, httpHeaders:config.httpHeaders} : req;\n'
            'return Object.assign(options, {' + fields + '});')


def configure_webviews(actions, src, native, mode, delay, probes, issues, log):
    import subprocess
    host = actions['searchBook']['host']
    name = src.get('bookSourceName') or host
    local = src['_webview']
    samples = (probes or {}).get(host, {})
    if mode not in ('auto', 'off', 'content', 'all'):
        raise ValueError('未知 WebView 模式')
    if not isinstance(delay, int) or not 0 <= delay <= 30:
        raise ValueError('WebView 延迟必须是 0–30 秒')
    for stage, action in actions.items():
        label = f'{name}.{stage}'
        detected = None
        if stage in samples:
            if __package__:
                from . import webview_probe as probe
            else:
                import webview_probe as probe
            try:
                url = samples[stage]
                if stage == 'searchBook' and '"POST": true' in action.get('requestInfo', ''):
                    raise ValueError('仅比较 GET 样本')
                probe.check_url(host, url)
                detected, summary = probe.compare(stage, action, probe.load_pages(url, delay))
                if log is not None:
                    decision = {True: '建议 WebView', False: '静态有效', None: '保留原配置'}[detected]
                    log.append(f'{label}: {summary}，{decision}')
            except (OSError, ValueError, subprocess.SubprocessError, etree.XPathError) as e:
                if log is not None:
                    log.append(f'{label}: 样本对比失败 ({type(e).__name__})')
        automatic = detected if detected is not None else native.get(stage, False)
        enabled = local.get(stage, automatic) if mode == 'auto' else (
            mode == 'all' or (mode == 'content' and stage == 'chapterContent'))
        if not enabled:
            if local.get(stage) is False:
                if log is not None:
                    log.append(f'{label}: 站点规则指定普通 HTTP 请求')
            elif native.get(stage) and not (mode == 'auto' and detected is False):
                issues.append(f'{label}: 原请求要求 WebView，当前设置已禁用')
            elif local.get(stage) and log is not None:
                log.append(f'{label}: 已禁用站点建议的 WebView')
            continue
        if stage == 'searchBook' and not action.get('requestInfo'):
            continue
        action['requestInfo'] = webview_request(action.get('requestInfo'), delay)
        if log is not None:
            reason = mode if mode != 'auto' else ('站点' if stage in local else '样本' if detected is not None else '原生')
            log.append(f'{label}: WebView ({reason}，延迟 {delay}s)')
    if log is not None:
        for key in ('searchUrl', 'ruleSearch', 'ruleBookInfo', 'ruleToc', 'ruleContent'):
            if key == 'searchUrl' and native.get('searchBook'):
                continue
            if re.search(r'webview|webjs|document\.(?:querySelector|getElementById)', str(src.get(key)), re.I):
                log.append(f'{name}.{key}: 含浏览器依赖，需核验；未移植原脚本')


DETAIL_META = {
    'bookName': ('name', 'og:novel:book_name', 'og:title'),
    'author': ('author', 'og:novel:author', 'author'),
    'cover': ('coverUrl', 'og:image'),
    'desc': ('intro', 'og:description', 'description'),
    'cat': ('kind', 'og:novel:category'),
    'lastChapterTitle': ('lastChapter', 'og:novel:latest_chapter_name', 'og:novel:lastest_chapter_name'),
}


def add_detail_fallbacks(action, rules):
    if action['responseFormatType'] != 'html' or rules.get('init'):
        return
    for field, (source, *names) in DETAIL_META.items():
        original = action.get(field, '')
        path, sep, script = original.partition('||@js:')
        rule = rules.get(source) or ''
        if (not path and rule) or any(mark in rule for mark in ('@js:', '<js>', '{{', '&&')):
            continue
        if path and (not path.startswith(('/', '(/')) or ' | ' in path):
            continue
        selectors = [f'//meta[@{"property" if name.startswith("og:") else "name"}="{name}"]/@content'
                     for name in names]
        paths = list(dict.fromkeys(([path] if path else []) + selectors))
        if len(paths) == 1 and path:
            continue
        action[field] = first_nonempty([f'({p})[normalize-space(.)]' for p in paths]) + sep + script


def search_rules(rules):
    if not re.fullmatch(r'(?:@css:)?(?:tag\.)?a@href', rules.get('bookUrl') or '', re.I):
        return rules
    result = dict(rules, bookUrl='a.0@href')
    if re.fullmatch(r'(?:@css:)?(?:tag\.)?a@text', rules.get('name') or '', re.I):
        result['name'] = 'a.0@text'
    return result


def convert_source(src, issues, *, metadata_warnings=None, toc_overrides=None, notes=None,
                   keep_desc_quotes=False, toc_bridge=False, webview='auto', webview_delay=0,
                   probes=None, webview_log=None, samples=None):
    name = (src.get("bookSourceName") or "").strip()
    # 阅读用 #🎃 等片段区分同站书源，香色会直接把相对路径拼接到 host 后。
    host = (src.get("bookSourceUrl") or "").strip().partition("#")[0].rstrip("/")
    where = name or host

    headers = {}
    raw_header = src.get("header")
    if raw_header:
        try:
            headers = parse_static_headers(raw_header)
        except (Unsupported, TypeError) as e:
            issues.append(f"{where}: {e}")

    native = {}
    samples = (samples or {}).get(host, {})
    src = native_webviews(apply_site_rules(src, host, notes, samples), native)
    rs = search_rules(src.get("ruleSearch") or {})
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
        if re.fullmatch(JSON_PATH, init):
            detail_root = init
        elif init == "meta":
            detail_root = "//meta"
        elif re.fullmatch(r"(?:tag\.|id\.|class\.|[.#])[\w-]+", init):
            detail_root = f"({rule_to_xpath(init)})[1]"
        else:
            issues.append(f"{where}: ruleBookInfo.init 不是可限定作用域的静态根节点 -> {init}")

    def cv(rule, field, use_vars=False, item_tag="*"):
        field_issues = issues
        if metadata_warnings is not None and field.rsplit(".", 1)[-1] in OPTIONAL_METADATA:
            field_issues = metadata_warnings
        if (field.endswith(".lastChapter") and isinstance(rule, str)
                and not any(marker in rule for marker in ("##", "@js:", "<js>", "{{", "&&", "%%"))):
            branches = split_top(rule, "||")
            if len(branches) == 2 and re.fullmatch(r"\$\.[\w-]+@tag\.[\w.-]+@href", branches[0]) and branches[1].endswith("@text"):
                if notes is not None:
                    notes.append(f"降级转换：{where}.{field} 丢弃混合语法分支 {branches[0]}")
                rule = branches[1]
        value = convert_rule(
            rule, field_issues, f"{where}.{field}", variables if use_vars else None, item_tag,
            detail_root if use_vars else "",
        )
        if notes is not None and value.startswith(("normalize-space(concat(", "concat(")):
            notes.append(f"待验证：{where}.{field} 使用字符串 XPath，请在香色确认拼接结果")
        return value

    search_where = f"{where}.searchUrl"
    try:
        url, method, params = parse_search_url(src.get("searchUrl", ""), options=native)
    except Unsupported as e:
        issues.append(f"{search_where}: {e}")
        search_request = ""
    else:
        query = src['_searchQuery']
        if native.get('searchCharset') and notes is not None:
            notes.append(f"待验证：{where} 搜索声明 {native['searchCharset']}，客户端动态参数编码需核验")
        if method == 'POST' and not native.get('searchCharset'):
            verified = query and url == query['url'] and params == query['params']
            if not verified and 'searchPost' in samples and 'searchGet' in samples:
                verified = matching_search_samples(samples, rs, urljoin(host + '/', url), params)
                if notes is not None:
                    notes.append(f"{where} 搜索样本：" + ('结果一致，改用 GET' if verified else '无法确认一致，保留 POST'))
            if verified:
                url = query_url(url, params)
                method, params = 'GET', {}
        search_request = build_request_info(host, url, method, params, issues, search_where)
    search_list = cv(rs.get("bookList"), "ruleSearch.bookList")
    # 整页单条结果未指定链接时，阅读沿用当前响应地址。
    if (rs.get('bookList') in ('body', 'tag.body', 'tag.html') and not rs.get('bookUrl')
            and rs.get('name') and src.get('searchUrl')):
        rs = dict(rs, bookUrl='@js:baseUrl')
    s_tag = infer_item_tag(search_list)
    search_book = build_action(
        "searchBook",
        host,
        headers,
        {
            "requestInfo": search_request,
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

    if rb or samples.get('bookDetail') is not None:
        add_detail_fallbacks(book_detail, rb)
    if not keep_desc_quotes:
        for action in (search_book, book_detail):
            if action.get("desc"):
                action["desc"] = regex_steps_to_js([("“", "「"), ("”", "」")], action["desc"])

    toc_list = cv(rt.get("chapterList"), "ruleToc.chapterList")
    t_tag = infer_item_tag(toc_list)
    if (rt.get('chapterList') in ('body', 'tag.body', 'tag.html') and not rt.get('chapterUrl')
            and rt.get('chapterName') and rc.get('content') and not rt.get('nextTocUrl')):
        rt = dict(rt, chapterUrl='@js:baseUrl')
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
    toc_rule = (rb.get("tocUrl") or "").strip()
    if variables and '@get:' in toc_rule and host not in (toc_overrides or {}):
        try:
            toc_rule = expand_get(toc_rule, variables)
        except Unsupported as e:
            issues.append(f'{where}.ruleBookInfo.tocUrl: {e}')
            toc_rule = ''
    if toc_rule and 'bookDetail' in samples and samples.get('detailUrl') and host not in (toc_overrides or {}):
        inferred = sample_catalog_rule(host, samples, toc_rule, toc_list)
        if inferred:
            toc_rule = inferred
            if notes is not None:
                notes.append(f'{where} 样本确认目录：{inferred}')
    if host in (toc_overrides or {}) and (src.get("ruleBookInfo") or {}).get("tocUrl"):
        toc_rule = toc_overrides[host]
        if notes is not None:
            notes.append(f"待验证：{where} 使用自定义目录地址规则")
    if toc_rule and toc_rule != "baseUrl":
        toc_request = build_toc_request_info(toc_rule)
        if toc_request:
            chapter_list["requestInfo"] = toc_request
        elif toc_bridge and install_toc_bridge(toc_rule, chapter_list, detail_root):
            if notes is not None:
                notes.append(f"待验证：{where} 使用详情页中转目录，需客户端支持空列表继续分页及 JSParser")
        else:
            issues.append(
                f"{where}: ruleBookInfo.tocUrl 无法仅由详情 URL 推导，未自动转换 -> {rb['tocUrl']}"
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
        replace_regex = replace_regex.replace("{{title}}", "{{chapter.title}}")
        raw = replace_regex if replace_regex.startswith("##") else "##" + replace_regex
        _, steps = parse_regex_suffix(raw)
        if "@js:" in raw or "<js>" in raw or ("{{" in raw and not has_title_pattern(raw)):
            issues.append(f"{where}: replaceRegex 含未适配的动态规则")
        elif steps:
            content = regex_steps_to_js(steps, content)

    chapter_content = build_action("chapterContent", host, headers, {"content": content})
    actions = {'searchBook': search_book, 'bookDetail': book_detail,
               'chapterList': chapter_list, 'chapterContent': chapter_content}
    configure_webviews(actions, src, native, webview, webview_delay, probes, issues,
                       webview_log if webview_log is not None else notes)
    if rc.get('webJs'):
        issues.append(f'{where}.ruleContent.webJs: 依赖阅读自定义浏览器脚本，未自动执行')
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


def missing_reading_fields(src, converted):
    required = {
        'searchBook': ('requestInfo', 'list', 'bookName', 'detailUrl'),
        'chapterList': ('list', 'title', 'url'),
        'chapterContent': ('content',),
    }
    missing = [] if (src.get('searchUrl') or '').strip() else ['searchUrl']
    return missing + [f'{action}.{key}' for action, fields in required.items()
                      for key in fields if not converted[action].get(key)]


def add_source(result, name, converted, notes):
    key = name
    index = 1
    while key in result:
        index += 1
        key = f'{name} ({index})'
    if key != name:
        notes.append(f'同名书源：{name} 已重命名为 {key}')
        converted['sourceName'] = key
    result[key] = converted


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="阅读(legado)书源 -> 香色书源")
    parser.add_argument(
        "input", nargs="?", default=DEFAULT_SOURCE_URL, help="远端书源 URL 或本地 JSON 路径"
    )
    parser.add_argument(
        "-o", "--output", default=str(Path(__file__).resolve().with_name("xs_webview_auto.xbs")),
        help="输出路径（默认：脚本目录下的 xs_webview_auto.xbs）"
    )
    parser.add_argument("--report", default=str(Path(__file__).resolve().with_name("convert_report.txt")),
                        help="转换报告路径（默认：脚本目录下的 convert_report.txt）")
    parser.add_argument(
        "--allow-missing-metadata", action=argparse.BooleanOptionalAction, default=True,
        help="允许舍弃无法转换的非必需元数据（默认开启）",
    )
    parser.add_argument("--require-complete", action=argparse.BooleanOptionalAction, default=True,
                        help="要求搜索、目录、章节链接和正文规则齐全（默认开启）")
    parser.add_argument("--toc-bridge", action=argparse.BooleanOptionalAction, default=True,
                        help="实验性：通过详情页分页中转同源 HTML 目录链接（默认开启）")
    parser.add_argument("--only", help="只输出指定书源，多个用逗号分隔")
    parser.add_argument("--keep-desc-quotes", action="store_true", help="保留搜索和详情简介的原始中文双引号")
    parser.add_argument("--toc-overrides", help='本地 JSON 映射，例如 {"https://example.org":"{{baseUrl}}/toc"}；同页用 baseUrl')
    parser.add_argument('--webview', choices=('auto', 'off', 'content', 'all'), default='auto',
                        help='按原生/站点/样本配置、关闭、只渲染正文或强制四阶段渲染')
    parser.add_argument('--webview-delay', type=int, default=0, metavar='SECONDS', help='WebView 延迟秒数，0–30')
    parser.add_argument('--webview-report', metavar='FILE', default=str(Path(__file__).resolve().with_name('webview_report.txt')),
                        help='WebView 决策和样本统计（默认：脚本目录下的 webview_report.txt）')
    parser.add_argument('--webview-probes', metavar='JSON', help='仅对本地指定的可信同源 GET 样本执行浏览器对比')
    parser.add_argument('--html-samples', metavar='JSON', help='可信本地 HTML 样本清单，用于模板、目录及 GET/POST 对比')
    args = parser.parse_args()
    try:
        samples = load_html_samples(args.html_samples) if args.html_samples else {}
    except (OSError, ValueError) as exc:
        parser.error(f'读取 HTML 样本失败: {exc}')
    if args.webview_report and any(Path(args.webview_report).resolve() == Path(p).resolve()
                                   for p in (args.output, args.report, args.webview_probes, args.input)
                                   if p and not p.startswith(('http:', 'https:'))):
        parser.error('WebView 报告不能与输入、输出或其他报告同名')
    if not 0 <= args.webview_delay <= 30:
        parser.error('--webview-delay 必须在 0–30 秒之间')
    probes = {}
    if args.webview_probes:
        try:
            probes = json.loads(Path(args.webview_probes).read_text(encoding='utf-8-sig'))
        except (OSError, ValueError) as e:
            parser.error(f'读取样本失败: {e}')
        if not isinstance(probes, dict) or any(
            not isinstance(samples, dict) or any(k not in WEBVIEW_STAGES or not isinstance(v, str)
                                                 for k, v in samples.items()) for samples in probes.values()
        ):
            parser.error('样本格式应为 {"https://example.org":{"chapterContent":"https://example.org/1"}}')
    webview_log = []

    toc_overrides = {}
    if args.toc_overrides:
        try:
            with open(args.toc_overrides, encoding="utf-8-sig") as f:
                overrides = json.load(f)
        except (OSError, ValueError) as e:
            parser.error(f"读取目录映射失败: {e}")
        if not isinstance(overrides, dict):
            parser.error("目录映射必须是 JSON 对象")
        for host, rule in overrides.items():
            if (not re.fullmatch(r"https?://[^/\s]+/?", host) or not isinstance(rule, str)
                    or (rule.strip() != "baseUrl" and not build_toc_request_info(rule))):
                parser.error(f"无效的目录映射: {host}")
            toc_overrides[host.rstrip("/")] = rule.strip()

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
    notes = []
    for src in sources:
        source_issues, source_notes, source_webview = [], [], []
        metadata_warnings = [] if args.allow_missing_metadata else None
        name, converted = convert_source(src, source_issues, metadata_warnings=metadata_warnings,
                                         toc_overrides=toc_overrides, notes=source_notes,
                                         keep_desc_quotes=args.keep_desc_quotes, toc_bridge=args.toc_bridge,
                                         webview=args.webview, webview_delay=args.webview_delay,
                                         probes=probes, webview_log=source_webview, samples=samples)
        if not name:
            source_issues.append(f"跳过无 bookSourceName 的书源: {src.get('bookSourceUrl')}")
        else:
            bad += validate({name: converted}, source_issues)
        if args.require_complete and not source_issues:
            missing_fields = missing_reading_fields(src, converted)
            if missing_fields:
                source_issues.append(f"{name}: 缺少阅读字段 {', '.join(missing_fields)}")
        if source_issues:
            webview_log.extend(f'[跳过] {item}' for item in source_webview)
            skipped += 1
            issues.extend(source_issues)
            issues.extend(metadata_warnings or [])
            continue
        add_source(result, name, converted, notes)
        decisions = [item.replace(name, converted['sourceName'], 1) for item in source_webview]
        webview_log.extend(f'[导出] {item}' for item in decisions)
        if not args.webview_report:
            notes.extend(decisions)
        warnings.extend(metadata_warnings or [])
        notes.extend(source_notes)

    if args.webview_report:
        Path(args.webview_report).write_text('\n'.join(webview_log), encoding='utf-8')
        print(f'WebView 清单已写入 {args.webview_report}')
    if result:
        save_xbs(result, args.output)
        print(f"已导出 {len(result)} 个书源 -> {args.output}")
    else:
        print("没有符合条件的书源，未写入输出文件", file=sys.stderr)
    print(f"跳过 {skipped} 个书源，共 {len(issues)} 项问题，其中 XPath 语法错误 {bad} 条")
    if warnings:
        print(f"已导出书源中舍弃 {len(warnings)} 个非必需元数据字段")
    report = issues + [f"舍弃非必需元数据: {warning}" for warning in warnings] + notes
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
