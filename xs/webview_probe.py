"""仅对用户指定的同源公开 GET 样本比较原始 HTML 和浏览器 DOM，不执行书源脚本。"""
import ipaddress
import os
import socket
from pathlib import Path
import shutil
import subprocess
import tempfile
from urllib.parse import urlsplit

from lxml import etree


FIELDS = {'searchBook': 'list', 'bookDetail': 'bookName', 'chapterList': 'list', 'chapterContent': 'content'}


def check_url(host, url):
    parsed = urlsplit(url)
    if (parsed.scheme not in ('http', 'https') or parsed.username is not None or not parsed.hostname
            or parsed.netloc != urlsplit(host).netloc or parsed.scheme != urlsplit(host).scheme
            or not parsed.hostname[-1].isalpha()
            or '.' not in parsed.hostname or parsed.hostname.endswith(('.local', '.localhost', '.internal'))
            or any(ch.isspace() or ch == '\\' for ch in url)):
        raise ValueError('样本必须为与书源同源的公开 HTTP(S) 网址')
    addresses = socket.getaddrinfo(parsed.hostname, parsed.port or 443)
    if not addresses or any(not ipaddress.ip_address(item[4][0]).is_global for item in addresses):
        raise ValueError('仅允许公开网络样本')


def load_pages(url, delay):
    browser = next((p for p in [shutil.which('chrome'), shutil.which('msedge'), shutil.which('chromium'),
                               os.path.join(os.getenv('ProgramFiles', ''), r'Google\Chrome\Application\chrome.exe'),
                               os.path.join(os.getenv('ProgramFiles(x86)', ''), r'Microsoft\Edge\Application\msedge.exe')]
                    if p and Path(p).is_absolute() and Path(p).is_file()), None)
    if not browser:
        raise ValueError('未找到 Chrome/Edge')
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        commands = [
            ['curl', '-q', '-fsS', '--globoff', '--max-time', '15', '--max-filesize', '8388608', '-A', 'Mozilla/5.0', url],
            [browser, '--headless=new', '--no-first-run', '--disable-extensions', '--disable-sync',
             '--user-data-dir=' + profile, '--virtual-time-budget=' + str(max(5000, delay * 1000)), '--dump-dom', url],
        ]
        return [subprocess.check_output(cmd, stderr=subprocess.DEVNULL, timeout=40) for cmd in commands]


def measure(html, xpath):
    doc = etree.HTML(html)
    if doc is None or doc.xpath('//*[@id="main-frame-error"]'):
        raise ValueError('页面为空或浏览器加载失败')
    for node in doc.xpath('//noscript|//script|//style'):
        node.getparent().remove(node)
    nodes = doc.xpath(xpath)
    if not isinstance(nodes, list):
        nodes = [nodes]
    text = ''.join(''.join(n.itertext()) if isinstance(n, etree._Element) else str(n) for n in nodes)
    return len(nodes), len(''.join(text.split()))


def compare(stage, action, pages):
    xpath = action.get(FIELDS[stage], '').partition('||@js:')[0]
    if not xpath.startswith(('/', '(')) or action.get('responseFormatType') != 'html':
        raise ValueError('仅支持静态 HTML XPath 样本')
    raw, dom = (measure(page, xpath) for page in pages)
    summary = f'节点/字符 {raw[0]}/{raw[1]} → {dom[0]}/{dom[1]}'
    if stage == 'searchBook' and any('无搜索结果' in ''.join(etree.HTML(page).xpath('//body//text()[not(parent::script or parent::style)]')) for page in pages):
        return None, summary + '，无搜索结果，需换关键词核验'
    minimum = 40 if stage == 'chapterContent' else 1
    if raw[1] >= minimum:
        return False, summary
    if dom[1] >= minimum:
        return True, summary
    return None, summary + '，样本不足，需核验'
