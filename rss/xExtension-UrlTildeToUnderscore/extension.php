<?php
declare(strict_types=1);

/**
 * FreshRSS Extension: URL Tilde To Underscore
 *
 * Replaces `~` with `_` in article URLs for user-selected RSS feeds.
 */
final class UrlTildeToUnderscoreExtension extends Minz_Extension {
	private const CONFIG_FEED_IDS = 'feed_ids';
	private const CONFIG_CONVERT_ENCODED = 'convert_encoded';
	private const CONFIG_CONVERT_CONTENT_LINKS = 'convert_content_links';
	private const CONFIG_CONVERT_ON_DISPLAY = 'convert_on_display';

	/** @var array<int, true>|null */
	private ?array $selectedFeedMap = null;

	public function init(): void {
		parent::init();
		$this->registerTranslates();

		if (PHP_SAPI !== 'cli' && (Minz_Request::controllerName() === 'extension' || ($_GET['c'] ?? '') === 'extension')) {
			$this->loadConfigureAssets();
		}

		$this->registerHook('entry_before_insert', [$this, 'onEntryBeforeInsert']);
		$this->registerHook('entry_before_update', [$this, 'onEntryBeforeInsert']);
		$this->registerHook('entry_before_display', [$this, 'onEntryBeforeDisplay']);
	}

	public function handleConfigureAction(): void {
		parent::handleConfigureAction();
		$this->registerTranslates();
		$this->loadConfigureAssets();

		if (Minz_Request::isPost()) {
			$rawFeedIds = method_exists('Minz_Request', 'paramArray')
				? Minz_Request::paramArray('feed_ids', true)
				: (isset($_POST['feed_ids']) && is_array($_POST['feed_ids']) ? $_POST['feed_ids'] : []);

			$feedIds = [];
			foreach ($rawFeedIds as $id) {
				if (is_numeric($id)) {
					$intId = (int)$id;
					if ($intId > 0) {
						$feedIds[$intId] = $intId;
					}
				}
			}

			$config = [
				self::CONFIG_FEED_IDS => array_values($feedIds),
				self::CONFIG_CONVERT_ON_DISPLAY => Minz_Request::paramBoolean('convert_on_display'),
				self::CONFIG_CONVERT_ENCODED => Minz_Request::paramBoolean('convert_encoded'),
				self::CONFIG_CONVERT_CONTENT_LINKS => Minz_Request::paramBoolean('convert_content_links'),
			];

			/** @phpstan-ignore method.deprecated */
			$this->setUserConfiguration($config);
			$this->selectedFeedMap = null;
		}
	}

	private function loadConfigureAssets(): void {
		Minz_View::appendStyle($this->getFileUrl('configure.css'));
		Minz_View::appendScript($this->getFileUrl('configure.js'));
	}

	/**
	 * @return mixed
	 */
	private function readConfig(string $key, $default = null) {
		/** @phpstan-ignore method.deprecated */
		$value = $this->getUserConfigurationValue($key);
		return $value !== null ? $value : $default;
	}

	/**
	 * @return list<int>
	 */
	public function getSelectedFeedIds(): array {
		$raw = $this->readConfig(self::CONFIG_FEED_IDS, []);
		if (!is_array($raw)) {
			return [];
		}

		$result = [];
		foreach ($raw as $id) {
			if (is_numeric($id)) {
				$intId = (int)$id;
				if ($intId > 0) {
					$result[$intId] = $intId;
				}
			}
		}

		return array_values($result);
	}

	/**
	 * @return array<int, true>
	 */
	private function getSelectedFeedMap(): array {
		if ($this->selectedFeedMap === null) {
			$this->selectedFeedMap = [];
			foreach ($this->getSelectedFeedIds() as $feedId) {
				$this->selectedFeedMap[$feedId] = true;
			}
		}
		return $this->selectedFeedMap;
	}

	public function isFeedSelected(int $feedId): bool {
		if ($feedId <= 0) {
			return false;
		}
		$map = $this->getSelectedFeedMap();
		return isset($map[$feedId]);
	}

	public function shouldConvertOnDisplay(): bool {
		$value = $this->readConfig(self::CONFIG_CONVERT_ON_DISPLAY, true);
		return $value === true || $value === 1 || $value === '1';
	}

	public function shouldConvertEncoded(): bool {
		$value = $this->readConfig(self::CONFIG_CONVERT_ENCODED, false);
		return $value === true || $value === 1 || $value === '1';
	}

	public function shouldConvertContentLinks(): bool {
		$value = $this->readConfig(self::CONFIG_CONVERT_CONTENT_LINKS, false);
		return $value === true || $value === 1 || $value === '1';
	}

	/**
	 * @return array<int, FreshRSS_Category>
	 */
	public function getCategoriesWithFeeds(): array {
		try {
			$catDAO = FreshRSS_Factory::createCategoryDao();
			return $catDAO->listCategories(true, false);
		} catch (\Throwable $e) {
			Minz_Log::warning('[UrlTildeToUnderscore] Failed to load feeds: ' . $e->getMessage());
			return [];
		}
	}

	public function onEntryBeforeInsert(FreshRSS_Entry $entry): FreshRSS_Entry {
		return $this->transformEntry($entry, true);
	}

	public function onEntryBeforeDisplay(FreshRSS_Entry $entry): FreshRSS_Entry {
		if (!$this->shouldConvertOnDisplay()) {
			return $entry;
		}
		return $this->transformEntry($entry, false);
	}

	private function transformEntry(FreshRSS_Entry $entry, bool $preserveHash): FreshRSS_Entry {
		if (!$this->isFeedSelected($entry->feedId())) {
			return $entry;
		}

		// Preserve upstream entry hash before mutating link/content so FreshRSS
		// does not treat unchanged entries as updated on every feed refresh.
		$originalHash = $preserveHash ? $entry->hash() : '';
		$changed = false;

		$link = $entry->link(false);
		if ($link !== '') {
			$convertedLink = $this->replaceTildeInUrl($link);
			if ($convertedLink !== $link) {
				$entry->_link($convertedLink);
				$changed = true;
			}
		}

		if ($this->shouldConvertContentLinks()) {
			$content = $entry->content(false);
			if ($content !== '') {
				$convertedContent = $this->replaceTildeInHtmlUrls($content);
				if ($convertedContent !== $content) {
					$entry->_content($convertedContent);
					$changed = true;
				}
			}
		}

		if ($changed && $preserveHash && $originalHash !== '') {
			$entry->_hash($originalHash);
		}

		return $entry;
	}

	public function replaceTildeInUrl(string $url): string {
		if ($this->shouldConvertEncoded()) {
			return str_replace(['~', '%7E', '%7e'], '_', $url);
		}
		return str_replace('~', '_', $url);
	}

	public function replaceTildeInHtmlUrls(string $html): string {
		if (
			strpos($html, '~') === false
			&& (!$this->shouldConvertEncoded() || stripos($html, '%7e') === false)
		) {
			return $html;
		}

		$result = preg_replace_callback(
			'/\b(href|src)(\s*=\s*)(["\'])(https?:\/\/[^"\']+)\3/i',
			function (array $matches): string {
				$convertedUrl = $this->replaceTildeInUrl($matches[4]);
				return $matches[1] . $matches[2] . $matches[3] . $convertedUrl . $matches[3];
			},
			$html
		);

		return is_string($result) ? $result : $html;
	}
}
