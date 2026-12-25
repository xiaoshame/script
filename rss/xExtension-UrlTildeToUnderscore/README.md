# xExtension-UrlTildeToUnderscore

FreshRSS 用户级插件：对勾选的 RSS 订阅源中的文章地址执行转换，将 `~` 替换为 `_`。

## 功能特性

- **按 RSS 源勾选生效**：在扩展配置页按分类展示当前用户所有已订阅的 RSS 源，支持关键词筛选、全选/取消全选以及按分类一键勾选，仅对勾选的 RSS 源执行地址转换。
- **新文章入库自动转换**：通过 `entry_before_insert` / `entry_before_update` 钩子在新文章写入数据库前完成转换，同时保留原始文章 `hash`，避免每次刷新重复误判为文章更新；第三方客户端（GReader / Fever API）也可直接获取转换后的地址。
- **历史文章即时生效**：默认开启 `entry_before_display` 展示期转换，安装插件前已抓取的文章无需重新拉取即可正常跳转。
- **可选扩展转换**：
  - 支持同时将 URL 编码的 `%7E` / `%7e` 替换为 `_`。
  - 支持同时替换文章正文 HTML 中 `href` 与 `src` 属性里的 `http(s)` 链接（不修改正文普通文字）。

## 安装方式

1. 将整个 `xExtension-UrlTildeToUnderscore` 目录复制到 FreshRSS 的扩展目录：
   - 源码部署：`<FreshRSS根目录>/extensions/xExtension-UrlTildeToUnderscore`
   - Docker 部署（官方镜像）：挂载卷对应的 `extensions/xExtension-UrlTildeToUnderscore` 目录（例如 `/var/www/FreshRSS/extensions/xExtension-UrlTildeToUnderscore`）
2. 登录 FreshRSS，进入 **配置 → 扩展**（Settings → Extensions）。
3. 在「用户扩展」中找到 **URL Tilde To Underscore**，点击启用。
4. 点击该扩展右侧的 **配置（齿轮图标）**，勾选需要转换地址的 RSS 源并点击提交保存。
