<?php

return [
	'url_tilde_to_underscore' => [
		'description' => '对下方勾选的 RSS 源中的文章地址执行转换，将 ~ 替换为 _。',
		'options_title' => '转换选项',
		'convert_on_display' => '兼容历史文章',
		'convert_on_display_label' => '文章展示时也执行地址转换',
		'convert_on_display_help' => '新抓取的文章会在入库前自动转换并保存；勾选此项后，安装插件前已抓取的历史文章在 FreshRSS 中打开时也会立即生效。',
		'convert_encoded' => '转换 URL 编码',
		'convert_encoded_label' => '同时将 %7E / %7e 替换为 _',
		'convert_encoded_help' => '如果 RSS 源将 ~ 编码为 %7E 或 %7e，请勾选此项。',
		'convert_content_links' => '转换正文链接',
		'convert_content_links_label' => '同时转换文章正文中的 http(s) href / src 链接',
		'convert_content_links_help' => '仅处理 HTML 中 href 与 src 属性里的 http:// 和 https:// 链接，不会修改正文中的普通文字。',
		'feeds_title' => '需要转换地址的 RSS 源',
		'no_feeds' => '当前没有已订阅的 RSS 源。',
		'search_placeholder' => '按订阅源名称或地址筛选...',
		'select_all' => '全选',
		'deselect_all' => '取消全选',
		'selected_count' => '已勾选',
	],
];
