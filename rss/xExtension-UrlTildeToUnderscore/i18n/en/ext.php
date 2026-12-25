<?php

return [
	'url_tilde_to_underscore' => [
		'description' => 'Replace ~ with _ in article URLs for the RSS feeds checked below.',
		'options_title' => 'Conversion Options',
		'convert_on_display' => 'Convert existing articles',
		'convert_on_display_label' => 'Also convert links when displaying articles',
		'convert_on_display_help' => 'New articles are converted before saving to the database. Enabling this also fixes already-fetched articles immediately when opened in FreshRSS.',
		'convert_encoded' => 'Convert URL-encoded %7E',
		'convert_encoded_label' => 'Also replace %7E and %7e with _',
		'convert_encoded_help' => 'Enable this if the feed URL-encodes ~ as %7E or %7e.',
		'convert_content_links' => 'Convert links in content',
		'convert_content_links_label' => 'Also replace ~ with _ in http(s) href/src links inside article content',
		'convert_content_links_help' => 'Only modifies http:// and https:// URLs inside href and src attributes; plain article text is untouched.',
		'feeds_title' => 'RSS Feeds to Convert',
		'no_feeds' => 'No subscribed RSS feeds found.',
		'search_placeholder' => 'Filter feeds by name or URL...',
		'select_all' => 'Select All',
		'deselect_all' => 'Deselect All',
		'selected_count' => 'Selected',
	],
];
