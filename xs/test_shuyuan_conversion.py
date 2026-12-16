import json
import subprocess
import unittest

if __package__:
    from . import convert_shuyuan_to_xs as converter
else:
    import convert_shuyuan_to_xs as converter


class ShuyuanConversionTest(unittest.TestCase):
    def test_search_options_are_split_after_nested_template(self):
        template = '{{java.get(source.getKey(), {}).headers("Location")[0]}}/search/'
        raw = template + ',{"method":"POST","body":"searchkey={{key}}"}'
        self.assertEqual(converter.parse_search_url(raw),
                         (template, 'POST', {'searchkey': '{{key}}'}))
        issues = []
        _, result = converter.convert_source({'bookSourceName': 'demo',
                                             'bookSourceUrl': 'https://example.org',
                                             'searchUrl': raw}, issues)
        self.assertNotIn('requestInfo', result['searchBook'])
        self.assertTrue(any('未适配的 JS 或模板' in issue for issue in issues))

    def test_search_request_keeps_static_url_and_post_templates(self):
        raw = '/search?q={{key}}&page={{page}},{"method":"POST","body":"k={{key}}"}'
        issues = []
        script = converter.build_request_info('https://example.org', *converter.parse_search_url(raw),
                                              issues, 'demo.searchUrl')
        self.assertEqual(issues, [])
        output = subprocess.check_output(['node', '-e',
            'const params={keyWord:"a & b",pageIndex:2},config={httpHeaders:{}};'
            'console.log(JSON.stringify((function(){' + script[4:] + '})()));'])
        request = json.loads(output)
        self.assertEqual(request['url'], 'https://example.org/search?q=a%20%26%20b&page=2')
        self.assertEqual(request['httpParams'], {'k': 'a & b'})
        self.assertIs(request['POST'], True)

    def test_unsupported_search_request_does_not_fall_back_to_get(self):
        for raw in ('/search,\n{"method":}', '/search,{"webView":true}',
                    '/search,{"method":"POST","body":"key={{makeKey()}}"}',
                    '/search?q={{key}broken'):
            with self.subTest(raw=raw):
                issues = []
                _, result = converter.convert_source({'bookSourceName': 'demo', 'searchUrl': raw}, issues)
                self.assertNotIn('requestInfo', result['searchBook'])
                self.assertEqual(len(issues), 1)

    def run_field_js(self, rule, result):
        self.assertTrue(rule.startswith('@js:'))
        return json.loads(subprocess.check_output(
            ['node', '-e', 'console.log(JSON.stringify((function(result) {' + rule[4:]
             + '})(' + json.dumps(result) + ')));'],
        ))

    def test_json_url_slots_keep_json_action_and_handle_missing_values(self):
        source = {'bookSourceName': 'demo', 'ruleSearch': {
            'bookUrl': 'https://example.org/{$.book.id}/{$.parts[0]}',
        }}
        issues = []
        _, result = converter.convert_source(source, issues)
        self.assertEqual(issues, [])
        search = result['searchBook']
        self.assertEqual(search['responseFormatType'], 'json')
        self.assertEqual(self.run_field_js(search['detailUrl'], {'book': {'id': 0}, 'parts': ['intro']}),
                         'https://example.org/0/intro')
        self.assertEqual(self.run_field_js(search['detailUrl'], {'book': {'id': 1}}), '')

    def test_json_url_template_does_not_accept_mixed_rules(self):
        issues = []
        rule = '/book/{$.id},{}'
        self.assertEqual(converter.convert_rule(rule, issues, 'demo.ruleSearch.bookUrl'), '')
        self.assertEqual(len(issues), 1)

    def test_toc_request_rewrites_detail_url_without_reading_html(self):
        for rule, expected in (
            ("@js:baseUrl.replace('/book/', '/toc/')", 'https://example.org/toc/7'),
            ("{{baseUrl.replace(/book/, 'toc')}}", 'https://example.org/toc/7'),
            ('{{baseUrl}}/catalog/', 'https://example.org/book/7/catalog/'),
        ):
            with self.subTest(rule=rule):
                issues = []
                _, result = converter.convert_source({'bookSourceName': 'demo', 'ruleBookInfo': {
                    'tocUrl': rule,
                }}, issues)
                self.assertEqual(issues, [])
                self.assertEqual(self.run_field_js(result['chapterList']['requestInfo'],
                                                   'https://example.org/book/7'), expected)

    def test_toc_request_rejects_dependencies_on_html_or_source_state(self):
        for rule in ('id.catalog@href', '@js:result.replace("old", "new")',
                     '@js:java.getString("a@href")', '{{baseUrl}},{}'):
            with self.subTest(rule=rule):
                self.assertEqual(converter.build_toc_request_info(rule), '')

    def test_toc_request_can_extract_id_from_detail_url(self):
        rule = r"""@js:var id = baseUrl.match(/\/book\/(\d+)/);
            'https://example.org/toc/' + id[1]"""
        request = converter.build_toc_request_info(rule)
        self.assertEqual(self.run_field_js(request, 'https://example.org/book/123'),
                         'https://example.org/toc/123')
        self.assertEqual(converter.build_toc_request_info(rule.replace('/);', '/g);')), '')

    def test_toc_base_url_uses_default_request(self):
        issues = []
        _, result = converter.convert_source({'bookSourceName': 'demo', 'ruleBookInfo': {
            'tocUrl': ' baseUrl ',
        }}, issues)
        self.assertEqual(issues, [])
        self.assertNotIn('requestInfo', result['chapterList'])

    def test_constant_chapter_title(self):
        issues = []
        output = converter.convert_rule("{{'Complete'}}", issues, 'demo.ruleToc.chapterName')
        self.assertEqual(issues, [])
        self.assertEqual(self.run_field_js(output, {}), 'Complete')

    def test_single_quoted_headers_preserve_values_without_executing_scripts(self):
        source = {'bookSourceName': 'demo', 'header': "{'User-Agent': \"Reader's UA\",}"}
        issues = []
        _, result = converter.convert_source(source, issues)
        self.assertEqual(issues, [])
        self.assertEqual(result['chapterList']['httpHeaders'], {'User-Agent': "Reader's UA"})
        for raw in ("{'User-Agent': getUA()}", '{"X-Test":"one\\r\\ntwo"}'):
            with self.subTest(raw=raw), self.assertRaises(converter.Unsupported):
                converter.parse_static_headers(raw)

    def evaluate(self, rule, field, html):
        issues = []
        xpath = converter.convert_rule(rule, issues, field)
        self.assertEqual(issues, [])
        return converter.etree.HTML(html).xpath(xpath)

    def test_contains_filters_nested_text_and_preserves_fallback(self):
        rule = '@css:nav > a:contains(Next @ page)@href||id.backup@href'
        backup = '<a id="backup" href="/backup">Backup</a>'
        html = '<nav><a href="/toc">TOC</a><a href="/2"><b>NEXT</b> @ page</a></nav>'
        self.assertEqual(self.evaluate(rule, 'demo.nextContentUrl', backup + html), ['/2'])
        self.assertEqual(self.evaluate(rule, 'demo.nextContentUrl', backup), ['/backup'])

    def test_child_position_counts_all_element_siblings(self):
        html = '<div><p>First</p><!-- ignored --><h2>Second</h2><p>Third</p><p>Fourth</p></div>'
        for rule, expected in [('p:nth-child(3)', ['Third']),
                               ('p:not(:first-child)', ['Third', 'Fourth'])]:
            with self.subTest(rule=rule):
                nodes = self.evaluate('div > ' + rule, 'demo.bookList', html)
                self.assertEqual([node.text for node in nodes], expected)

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

    def test_open_index_slice_keeps_tail_and_clamps_out_of_range(self):
        html = '<p><a>A</a><a>B</a><a>C</a><a>D</a></p>'
        for rule, expected in [('p a[2:]', ['C', 'D']), ('p a[8:]', ['D'])]:
            with self.subTest(rule=rule):
                nodes = self.evaluate(rule, 'demo.bookList', html)
                self.assertEqual([node.text for node in nodes], expected)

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

    def test_typed_position_counts_same_tag_even_without_matching_class(self):
        nodes = self.evaluate('@css:p.hit:nth-of-type(2) a@text', 'demo.name',
                              '<p>first</p><b/><p class="hit"><a>second</a></p>')
        self.assertEqual([node.text for node in nodes], ['second'])

    def test_meta_collection_and_branch_order(self):
        source = {'bookSourceName': 'demo', 'ruleBookInfo': {
            'init': 'meta', 'kind': '[property="category"]@content&&[property="status"]@content'}}
        issues = []
        _, result = converter.convert_source(source, issues)
        self.assertEqual(issues, [])
        doc = converter.etree.HTML('<meta property="status" content="完结">'
                                   '<meta property="category" content="科幻">')
        self.assertEqual(doc.xpath(result['bookDetail']['cat']), '科幻 完结')

    def test_full_toc_filter_resets_at_each_heading(self):
        html = ('<div class="listmain"><dl><dd>before</dd><dt>最新章节</dt><dd>dup</dd>'
                '<dt>卷一</dt><dd>A</dd><dt>最新章节</dt><dd>dup</dd><dt>卷二</dt><dd>B</dd></dl></div>')
        rule = r'''@js:const rows = java.getElements('class.listmain@tag.dl@children');
            let include = false;
            rows.filter(function (row) {
                const markup = String(row);
                if (/^<dt\b/i.test(markup)) { include = markup.indexOf('最新章节') === -1; }
                return include && /^<dd\b/i.test(markup);
            });'''
        nodes = self.evaluate(rule, 'demo.ruleToc.chapterList', html)
        variant = rule.replace('class.listmain@tag.dl', 'id.index').replace('最新章节', '最近更新')
        other = self.evaluate(variant, 'demo.ruleToc.chapterList',
                              '<dl id="index"><dt>最近更新</dt><dd>X</dd><dt>正文</dt><dd>Y</dd></dl>')
        self.assertEqual([node.text for node in other], ['Y'])
        issues = []
        self.assertFalse(converter.convert_rule(rule + 'other();', issues, 'demo.ruleToc.chapterList'))
        self.assertEqual([node.text for node in nodes], ['A', 'B'])

    def test_mixed_metadata_fallback_is_reported(self):
        source = {'bookSourceName': 'demo', 'ruleBookInfo': {
            'lastChapter': '$.info@tag.p.2@href||class.new@tag.a@text'}}
        issues, notes = [], []
        _, result = converter.convert_source(source, issues, notes=notes)
        self.assertEqual(issues, [])
        self.assertIn('$.info', notes[0])
        doc = converter.etree.HTML('<div class="new"><a>Latest</a></div>')
        self.assertEqual(doc.xpath(result['bookDetail']['lastChapterTitle'])[0].text, 'Latest')

    def test_regex_before_restricted_js(self):
        issues = []
        rule = 'p@text##old##middle@js:result.replace(/middle/g,"new")'
        value = converter.convert_rule(rule, issues, 'demo.ruleBookInfo.intro')
        self.assertEqual(issues, [])
        script = value.split('||@js:')[1]
        output = subprocess.check_output(['node', '-e', 'console.log((function(result){' + script + '})("old"))'])
        self.assertEqual(output.strip(), b'new')
        self.assertFalse(converter.convert_rule('p@text##old@js:java.ajax(result)', issues, 'demo.intro'))

    def test_yingsx_description_preserves_quoted_words(self):
        source = {'bookSourceUrl': 'https://www.yingsx.com',
                  'ruleBookInfo': {'intro': 'id.intro@p@text'}}
        issues = []
        _, result = converter.convert_source(source, issues)
        selector, script = result['bookDetail']['desc'].split('||@js:')
        text = '“灵异”或者“超自然事件”'
        code = 'console.log((function(result){' + script + '})(' + json.dumps(text) + '))'
        output = subprocess.check_output(['node', '-e', code], encoding='utf-8')
        self.assertEqual(output.strip(), '「灵异」或者「超自然事件」')
        source['bookSourceUrl'] = 'https://example.org'
        source['ruleSearch'] = {'intro': 'p@text##广告'}
        _, other = converter.convert_source(source, issues)
        self.assertEqual(other['bookDetail']['desc'], result['bookDetail']['desc'])
        search_js = other['searchBook']['desc'].split('||@js:')[1]
        code = 'console.log((function(result){' + search_js + '})(' + json.dumps('广告' + text) + '))'
        self.assertEqual(subprocess.check_output(['node', '-e', code], encoding='utf-8').strip(),
                         '「灵异」或者「超自然事件」')
        _, original = converter.convert_source(source, issues, keep_desc_quotes=True)
        self.assertEqual(original['bookDetail']['desc'], selector)
        self.assertNotIn('「', original['searchBook']['desc'])
        self.assertEqual(issues, [])

    def test_yingsx_detail_excludes_latest_chapter_link(self):
        source = {'bookSourceUrl': 'https://www.yingsx.com', 'ruleSearch': {
            'bookList': '.novelslist2@li!0', 'name': 'a@text', 'bookUrl': 'a@href'},
            'ruleToc': {'chapterUrl': 'a@href'}}
        issues = []
        _, result = converter.convert_source(source, issues)
        self.assertEqual(issues, [])
        search = result['searchBook']
        row = converter.etree.HTML('<li><span><a href="/56_56890/">书名</a></span>'
                                   '<span><a href="/56_56890/26250756.html">最新章节</a></span></li>')
        self.assertEqual(row.xpath(search['detailUrl']), ['/56_56890/'])
        self.assertEqual([a.text for a in row.xpath(search['bookName'])], ['书名'])
        chapter = converter.etree.HTML('<dd><a href="/56_56890/26250756.html">章节</a></dd>')
        self.assertEqual(chapter.xpath(result['chapterList']['url']), ['/56_56890/26250756.html'])

    def test_search_first_anchor_respects_explicit_index(self):
        row = converter.etree.HTML('<div><a href="/book">A</a><a href="/latest">B</a></div>')
        for rule, expected in [('tag.a@href', '/book'), ('a.1@href', '/latest')]:
            source = {'bookSourceUrl': 'https://example.org', 'ruleSearch': {'bookUrl': rule}}
            issues = []
            _, result = converter.convert_source(source, issues)
            self.assertEqual(issues, [])
            self.assertEqual(row.xpath(result['searchBook']['detailUrl']), [expected])

    def test_source_fragment_is_not_part_of_request_base(self):
        for suffix in ('#🎃', '/#', '/#variant'):
            with self.subTest(suffix=suffix):
                issues = []
                name, result = converter.convert_source({
                    'bookSourceName': '快眼看书🎃', 'bookSourceUrl': 'http://www.booksky.cc' + suffix,
                    'searchUrl': '/search?q={{key}}',
                }, issues)
                self.assertEqual(issues, [])
                self.assertEqual(name, '快眼看书🎃')
                self.assertEqual(result['sourceUrl'], 'http://www.booksky.cc')
                self.assertIn('http://www.booksky.cc/search?q=', result['searchBook']['requestInfo'])
                for action in ('searchBook', 'bookDetail', 'chapterList', 'chapterContent'):
                    self.assertEqual(result[action]['host'] + '/33274.html', 'http://www.booksky.cc/33274.html')

    def test_catalog_override_is_host_scoped(self):
        source = {'bookSourceName': 'demo', 'bookSourceUrl': 'https://example.org/',
                  'ruleBookInfo': {'tocUrl': 'id.toc@href'}}
        issues = []
        _, result = converter.convert_source(source, issues, toc_overrides={'https://example.org': '{{baseUrl}}/toc'})
        self.assertEqual(issues, [])
        self.assertIn('/toc', result['chapterList']['requestInfo'])
        converter.convert_source(source, issues, toc_overrides={'https://other.org': 'baseUrl'})
        self.assertEqual(len(issues), 1)

    def test_libahao_uses_full_catalog_only(self):
        source = {'bookSourceName': 'demo', 'bookSourceUrl': 'https://m.libahao.com',
                  'ruleBookInfo': {'tocUrl': '[property="og:novel:read_url"]@content'},
                  'ruleToc': {'chapterList': '.chapter-list.1@a'}}
        issues = []
        _, result = converter.convert_source(source, issues)
        self.assertEqual(issues, [])
        doc = converter.etree.HTML('<ul><li><a>recent</a></li></ul><section id="catalog"><ol><li><a>A</a></li></ol></section>')
        self.assertEqual([a.text for a in doc.xpath(result['chapterList']['list'])], ['A'])
        self.assertEqual(source['ruleToc']['chapterList'], '.chapter-list.1@a')

    def test_relaxed_mode_only_omits_optional_metadata(self):
        source = {'bookSourceName': 'demo', 'ruleBookInfo': {
            'lastChapter': 'id.list@a.0@text%%id.info@p.-2@text##stale||old',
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
