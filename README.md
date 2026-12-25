# 日常脚本

日常自动化、浏览器、数据采集、内容发布及工具脚本集合。

## 目录速览

| 目录 | 用途 |
| --- | --- |
| [chrome](./chrome/) | 浏览器插件和书签工具 |
| [clash verge](./clash%20verge/) | Clash Verge/Meta 脚本配置 |
| [copyBook](./copyBook/) | 小说爬虫与 Django 图书站点 |
| [douyu](./douyu/) | 斗鱼直播增强脚本及回归测试 |
| [mytools](./mytools/) | Windows 桌面工具集合 |
| [push_to_gzh](./push_to_gzh/) | Markdown 转公众号草稿 |
| [push_to_xiaohongshu](./push_to_xiaohongshu/) | 小红书图文自动发布 |
| [qinglong](./qinglong/) | 青龙面板定时任务脚本 |
| [rss](./rss/) | RSS/OPML 数据生成与公众号订阅 |
| [shortcuts](./shortcuts/) | macOS/iOS 快捷指令资源及构建脚本 |
| [sub](./sub/) | 代理订阅转换脚本 |
| [xiaohongshu](./xiaohongshu/) | 小红书内容搜索、导出与图片下载 |
| [xs](./xs/) | 香色闺阁书源、格式转换与 TTS 工具 |

## push_to_gzh

- 将 Markdown 转换为适合微信公众号的 HTML，并通过公众号 API 上传到草稿箱。
- `config.ini` 中的 `md_dir` 设置待推送文章目录。
- `app.py` 为启动入口。
- `bm_md_renderer.py` 使用 bm.md 服务转换 Markdown。
- `sync.py` 负责与微信公众号通信、上传图片并创建草稿。
- 使用前需在公众号后台配置 `APP_ID`、`APP_SECRET`，并将服务器出口 IP 加入白名单。

```powershell
cd push_to_gzh
python app.py
```

## push_to_xiaohongshu

- 基于 Selenium 实现小红书图文发布自动化。
- 支持填写文章文字、添加标签、上传图片。
- 支持将 HTML 页面渲染成图片后作为图片内容发布。

## copyBook

详细说明见 [copyBook/README.md](./copyBook/README.md)。

- 包含 Scrapy 小说爬虫和 Django 图书展示站点。
- 已包含 24hbook、beitai、shuqi 等站点爬虫及相关实验代码。
- 24hbook 输出 EPUB，beitai 输出 RAR，shuqi 爬取状态可能受站点变化影响。

## mytools

Windows 桌面工具，包含加解密、时间戳转换、PDF 合并、汇率计算及下载工具。

入口文件为 `main.py`。使用 PyInstaller 打包：

```powershell
cd mytools
pyinstaller.exe main.spec
```

运行前可根据本地需求修改 `config.ini` 和各模块中的资源路径。

## qinglong

青龙面板定时任务脚本：

- `qdii_parser.py`：抓取基金溢价率并通知 Zulip，可调整通知阈值和发送渠道。
- `hxsy.py`：iOS 收费应用网站签到。
- `weather_to_zulip.py`：获取 7/15 天天气并发送至 Zulip。
- `pm_analysis.py`：查询设备及 PM2.5 数据并分析温度等指标。

青龙环境中运行前，请在脚本或环境变量中配置对应接口地址、Cookie、Webhook 和通知目标。

## RSS

### follow

- `follow_to_opml.py` 读取 Follow API 导出的 JSON，提取可用 RSS 地址并生成 OPML。
- `output.opml` 为生成结果示例。

### gzh_to_rss

- 基于微信公众号聚合服务生成和更新 RSS。
- `blog_list_rss.py` 定时分析订阅列表并生成 RSS 文件。
- `get_list_opml.py` 生成公众号订阅 OPML。
- `rss.xml` 和 `rss.opml` 为生成结果示例。

### xExtension-UrlTildeToUnderscore

- FreshRSS 用户扩展插件，支持在配置页勾选指定的 RSS 订阅源，将文章地址中的 `~` 替换为 `_`（可选同时处理 `%7E` 及正文 `href`/`src` 链接）。
- 安装与使用说明见 [rss/xExtension-UrlTildeToUnderscore/README.md](./rss/xExtension-UrlTildeToUnderscore/README.md)。

## xiaohongshu

- `Spider.py` 支持按关键词和排序方式搜索小红书笔记，导出 CSV 并下载图片。
- `stream_pcap.py` 用于抓包流量或数据流分析相关实验。
- 使用前需自行抓取并在请求头中填写有效的 `Authorization` 等参数。
- 小红书接口可能随客户端版本变化而失效。

## xs

- `xbstools.py`：香色闺阁 XBS 与 JSON 相互转换。
- `ydstools.py`：阅读 YDS 与 JSON 相互转换。
- `convert_shuyuan_to_xs.py`：书源格式转换。
- `yd_to_xs.py`：阅读源转换为香色源。
- `url_check.py`：检测书源可用性，需要配合 `xbstools.py` 使用。
- `tts/`：封装 Azure、Ali 和 Edge TTS，并提供音色查询和 HTTP 服务。
- `test.js` 和 `test_re.py`：用于测试 JS 解析和正则处理逻辑。
- `data/` 包含书源和 CryptoJS 等解析示例。

## chrome

- `url_check/`：加载书签后检测书签是否可用并列出失效项。
- `cnn/`：展示 CNN Fear & Greed Index 曲线。
- `get-cookies/`：获取当前页面 Cookies，基于 Get-cookies.txt-LOCALLY 调整而来。
- `markdown/`：将 Markdown 内容转换为 Chrome 可导入的书签文件。
- `seckill/`：秒杀自动化插件实验，目前可能不完整。

各插件目录的使用方式为在 Chrome 或兼容浏览器的扩展管理页启用“加载已解压的扩展程序”。

## douyu

`douyuex.js` 是斗鱼直播增强脚本，主要包含直播间功能增强、背包和任务处理、星级活动等模块。

## sub

`sub/v2ray_sub.py` 可下载 Base64 或明文订阅，解析 VMess、Trojan、Shadowsocks 节点，并生成 V2Ray JSON 配置。

运行前请在脚本末尾的订阅地址参数中填写有效订阅：

```powershell
python sub\v2ray_sub.py
```

## clash verge

`clash verge/lazy_script.js` 为 Clash Verge/Meta 配置脚本：

- 按节点名称将代理分组为港、日、美、韩、新等地区。
- 自动生成“自动选择”和其他地区代理组。
- 设置中国 IP 直连、其余流量经自动选择组。

请在 Clash Verge 的脚本配置入口加载该文件，并按地区修正规则关键字。

## shortcuts

- `pickup-code/`：取件码提取快捷指令构建及签名脚本。
- `twitter/`：Twitter/X 媒体下载油猴脚本及快捷指令资源。
- `*.shortcut` 为可导入的 iOS/macOS 快捷指令文件。
