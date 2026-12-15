import unittest

if __package__:
    from . import convert_shuyuan_to_xs as converter
else:
    import convert_shuyuan_to_xs as converter


class ShuyuanConversionTest(unittest.TestCase):
    def evaluate(self, rule, field, html):
        issues = []
        xpath = converter.convert_rule(rule, issues, field)
        self.assertEqual(issues, [])
        return converter.etree.HTML(html).xpath(xpath)

    def test_fallback_prefers_first_nonempty_branch(self):
        rule = 'id.preferred@a@href||class.backup@a@href||'
        backup = '<div class="backup"><a href="/backup">Backup</a></div>'
        for links, expected in [
            ('<a href="/first">First</a><a href="/second">Second</a>', ['/first', '/second']),
            ('<a href=" ">Missing</a>', ['/backup']),
            ('', ['/backup']),
        ]:
            with self.subTest(links=links):
                self.assertEqual(self.evaluate(
                    rule, 'demo.ruleSearch.bookUrl', backup + f'<div id="preferred">{links}</div>'
                ), expected)

    def test_fallback_list_preserves_priority_and_skips_empty_alternative(self):
        html = '<ul><li>Backup</li></ul><section><dl>First</dl><dl>Second</dl></section>'
        nodes = self.evaluate('tag.section@dl||tag.ul@li||', 'demo.ruleSearch.bookList', html)
        self.assertEqual([node.text for node in nodes], ['First', 'Second'])

    def test_fallback_ignores_branch_markers_in_attributes(self):
        html = '<a data-mode="a||b&&c">First</a><span>Backup</span>'
        nodes = self.evaluate('a[data-mode="a||b&&c"]@text||span@text', 'demo.name', html)
        self.assertEqual([node.text for node in nodes], ['First'])

    def test_excluded_toc_indices(self):
        items = ''.join(f'<li><a href="/{n}">{n}</a></li>' for n in range(6))
        self.assertEqual(self.evaluate(
            'class.pages@tag.ul@tag.li.!0:1:-1@tag.a@href',
            'demo.ruleToc.nextTocUrl', f'<div class="pages"><ul>{items}</ul></div>',
        ), ['/2', '/3', '/4'])

    def test_init_limits_details_to_first_root(self):
        source = {'bookSourceName': 'demo', 'ruleBookInfo': {
            'init': 'tag.main', 'name': '.title@text', 'coverUrl': 'href',
        }}
        doc = converter.etree.HTML(
            '<h1 class="title">Outside</h1><main href="/cover"><h1 class="title">Inside</h1></main>'
            '<main><h1 class="title">Other root</h1></main>'
        )
        issues = []
        _, result = converter.convert_source(source, issues)
        self.assertEqual(issues, [])
        self.assertEqual([node.text for node in doc.xpath(result['bookDetail']['bookName'])], ['Inside'])
        self.assertEqual(doc.xpath(result['bookDetail']['cover']), ['/cover'])

    def test_relaxed_mode_only_omits_optional_metadata(self):
        source = {'bookSourceName': 'demo', 'ruleBookInfo': {
            'lastChapter': 'id.list@a.0@text&&id.info@p.-2@text##stale||old',
            'tocUrl': 'id.toc@href',
        }}
        strict_issues = []
        converter.convert_source(source, strict_issues)
        self.assertEqual(len(strict_issues), 2)

        issues, warnings = [], []
        _, result = converter.convert_source(source, issues, metadata_warnings=warnings)
        self.assertEqual(len(issues), 1)
        self.assertIn('ruleBookInfo.tocUrl', issues[0])
        self.assertEqual(len(warnings), 1)
        self.assertIn('ruleBookInfo.lastChapter', warnings[0])
        self.assertNotIn('lastChapterTitle', result['bookDetail'])


if __name__ == '__main__':
    unittest.main()
