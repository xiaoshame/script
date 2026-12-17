import json
import subprocess
import unittest

if __package__:
    from . import convert_shuyuan_to_xs as converter
else:
    import convert_shuyuan_to_xs as converter


class ShuyuanConversionTest(unittest.TestCase):
    def test_batch_preserves_duplicate_names_and_flags_empty_sources(self):
        result, notes = {}, []
        for name in ('demo', 'demo (2)', 'demo'):
            _, converted = converter.convert_source({'bookSourceName': name}, [])
            self.assertIn('chapterContent.content', converter.missing_reading_fields({}, converted))
            converter.add_source(result, name, converted, notes)
        self.assertEqual(list(result), ['demo', 'demo (2)', 'demo (3)'])
        self.assertEqual(result['demo (3)']['sourceName'], 'demo (3)')

    def test_numeric_bucket_templates(self):
        for capture in (r'var id = result.match(/(\d+)\/?$/)[1];',
                        'r=result.match(/_(\\d+)/)\nid=r[1]\n'):
            rule = 'a@href@js:' + capture + "var iid = parseInt(id/1000); '/'+iid+'_'+id+'/'"
            issues = []
            converted = converter.convert_rule(rule, issues, 'demo.ruleExplore.bookUrl')
            self.assertFalse(issues)
            script = converted.split('||')[1]
            self.assertEqual(self.run_field_js(script, '/x_12345/'), '/12_12345/')
            self.assertEqual(self.run_field_js(script, '/none/'), '')
            self.assertFalse(converter.convert_rule(rule + '+other()', issues, 'demo.ruleExplore.bookUrl'))

    def test_static_html_slots_and_descendant_filter(self):
        doc = converter.etree.HTML('<ul><li>skip</li><li><b><a>A</a></b><i>B</i></li></ul>')
        issues = []
        path = converter.convert_rule('ul li:has(a)', issues, 'demo.ruleSearch.bookList')
        self.assertEqual(len(doc.xpath(path)), 1)
        template = converter.convert_rule('{{@@a@text}},{{@@i@text}}', issues, 'demo.ruleBookInfo.kind')
        self.assertEqual(doc.xpath(template), 'A,B')
        self.assertFalse(issues)
        self.assertFalse(converter.convert_rule('{{@@a@text}}{{java.get()}}', issues, 'demo.ruleBookInfo.kind'))

    def test_multiline_chain_and_static_browser_header(self):
        ua = 'Mozilla/5.0 (Windows NT 10.0) Chrome/123.0'
        self.assertEqual(converter.parse_static_headers(ua), {'User-Agent': ua})
        with self.assertRaises(converter.Unsupported):
            converter.parse_static_headers(ua + '\r\nX: injected')
        issues = []
        rule = converter.convert_rule("@js:String(result)\n.trim()\n.replace(/a/g,'b')", issues, 'demo.name')
        self.assertEqual(self.run_field_js(rule, ' aa '), 'bb')
        self.assertFalse(issues)
        self.assertFalse(converter.convert_rule('@js:result\n.eval()', issues, 'demo.name'))

    def test_title_alias_is_limited_to_content_patterns(self):
        issues = []
        rule = converter.convert_rule('p@text##{{title}}', issues, 'demo.ruleContent.content')
        self.assertEqual(rule, converter.convert_rule('p@text##{{chapter.title}}', issues, 'demo.ruleContent.content'))
        self.assertFalse(issues)
        self.assertFalse(converter.convert_rule('p@text##{{title}}', issues, 'demo.name'))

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

    def test_native_webview_options_move_to_destination_and_keep_post(self):
        src = {'bookSourceName': 'demo', 'bookSourceUrl': 'https://example.org',
               'searchUrl': '/s,{"method":"POST","body":"q={{key}}","webView":true}',
               'ruleSearch': {'bookUrl': "a@href##$##,{'webView': true}"},
               'ruleBookInfo': {'tocUrl': '''<js>baseUrl+',{"webView":true}'</js>'''},
               'ruleToc': {'chapterUrl': '''a@href<js>String(result)+',{"webView":true}'</js>'''}}
        issues = []
        _, out = converter.convert_source(src, issues, webview_delay=3)
        self.assertFalse(issues)
        for stage in converter.WEBVIEW_STAGES:
            code = out[stage]['requestInfo'][4:]
            req = self.run_field_js('@js:const config={httpHeaders:{A:"B"}},params={keyWord:"a & b"};' + code, 'detail')
            self.assertTrue(req['webView'])
            self.assertEqual(req['webViewJsDelay'], 3)
            self.assertEqual(req['httpHeaders'], {'A': 'B'})
            if stage == 'searchBook':
                self.assertTrue(req['POST'])
                self.assertEqual(req['httpParams'], {'q': 'a & b'})
                self.assertEqual(req['url'], 'https://example.org/s')
        self.assertEqual(out['chapterList']['url'], '//a/@href')
        self.assertNotIn('webView', out['searchBook']['detailUrl'])
        converter.convert_source(src, issues, webview='off')
        self.assertTrue(issues)

    def test_webview_modes_preserve_toc_rewrite(self):
        src = {'bookSourceName': 'demo', 'ruleBookInfo': {'tocUrl': '{{baseUrl}}/toc'}}
        for mode in ('content', 'all', 'off'):
            issues = []
            _, out = converter.convert_source(src, issues, webview=mode)
            self.assertFalse(issues)
            enabled = {stage for stage in converter.WEBVIEW_STAGES if 'webView' in out[stage].get('requestInfo', '')}
            self.assertEqual(enabled, {'all': set(converter.WEBVIEW_STAGES), 'off': set(),
                                       'content': {'chapterContent'}}[mode])
            if mode == 'all':
                script = out['chapterList']['requestInfo'][4:]
                self.assertEqual(self.run_field_js('@js:const config={};' + script, 'book')['url'], 'book/toc')

    def test_scoped_templates_and_static_aliases(self):
        issues = []
        src = {'bookSourceName': 'demo', 'ruleBookInfo': {'init': '.main',
               'intro': '{{@@h1@text}} / {{@b@title}}##old##new'}}
        _, out = converter.convert_source(src, issues, keep_desc_quotes=True)
        path, js = out['bookDetail']['desc'].split('||@js:')
        doc = converter.etree.HTML('<h1>outside</h1><div class="main"><h1>old</h1><b title="B"></b></div>')
        self.assertEqual(self.run_field_js('@js:' + js, doc.xpath(path)), 'new / B')
        src['ruleBookInfo'] = {'init': '''@put:{"a":"@get:{b}",b:'h1@text'}''', 'name': '@get:{a}'}
        _, out = converter.convert_source(src, issues)
        self.assertEqual(out['bookDetail']['bookName'], '//h1')
        src['ruleBookInfo'] = {'init': '$.data', 'name': '$.title'}
        _, out = converter.convert_source(src, issues)
        self.assertEqual(out['bookDetail']['bookName'], '$.data.title')
        self.assertFalse(issues)
        with self.assertRaises(converter.Unsupported):
            converter.expand_get('@get:{a}', {'a': '@get:{a}'})

    def test_webview_probe_ignores_noscript_and_static_pages(self):
        from unittest.mock import patch
        if __package__:
            from . import webview_probe as probe
        else:
            import webview_probe as probe
        host = 'https://example.org'
        src = {'bookSourceName': 'demo', 'bookSourceUrl': host, 'ruleContent': {'content': 'id.body@text'}}
        raw = '<div id="body"><noscript>enable JS</noscript></div>'
        dom = '<div id="body">' + 'x'*50 + '</div>'
        for static in (True, False):
            log = []
            with patch.object(probe, 'check_url'), patch.object(probe, 'load_pages', return_value=[dom if static else raw, dom]):
                _, out = converter.convert_source(src, [], probes={host: {'chapterContent': host + '/1'}}, webview_log=log)
            self.assertEqual('requestInfo' in out['chapterContent'], not static)
            self.assertTrue(log)
        with self.assertRaises(ValueError):
            probe.check_url(host, 'https://other.org/1')

    def test_unsupported_search_request_does_not_fall_back_to_get(self):
        for raw in ('/search,\n{"method":}', '/search,{"webView":true,"webJs":"other()"}',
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

    def test_response_url_and_escaped_literals(self):
        issues = []
        rule = converter.convert_rule(
            r'''@js:decodeURI(baseUrl.split("/").pop()) + "\x2f\u4e66" + "baseUrl"''', issues, 'demo.name')
        script = "const params={responseUrl:'https://example.org/a%20b'};" + rule[4:]
        self.assertEqual(self.run_field_js('@js:' + script, ''), 'a b/书baseUrl')
        capture = converter.convert_rule(r'''@js:let m=result.match(/id=(\d+)/); return '/'+m[1]''',
                                         issues, 'demo.bookUrl')
        self.assertEqual(self.run_field_js(capture, 'id=12'), '/12')
        self.assertEqual(self.run_field_js(capture, 'none'), '')
        self.assertFalse(issues)
        for bad in (r'@js:"\x2z"', '@js:baseUrl.split("/").constructor()',
                    r'@js:let m=result.match(/(x)/g); m[1]', '@js:result.slice(1);other()'):
            self.assertFalse(converter.convert_rule(bad, issues, 'demo.name'))

    def test_toc_bridge_filters_preview_and_stops(self):
        src = {'bookSourceName': 'demo', 'ruleBookInfo': {'tocUrl': 'text.目录@href'},
               'ruleToc': {'chapterList': 'li a', 'chapterName': 'text', 'chapterUrl': 'href'}}
        issues = []
        _, out = converter.convert_source(src, issues, toc_bridge=True)
        self.assertFalse(issues)
        cfg = out['chapterList']
        doc = converter.etree.HTML('<a href="list.html">目录</a>')
        self.assertEqual(doc.xpath(cfg['nextPageUrl']), ['list.html'])
        code = cfg['JSParser'] + '''
const cfg = {moreKeys: {maxPage: 2}};
const run = (pageIndex, nextPageUrl) => functionName(cfg,
  {pageIndex, responseUrl:'https://demo.org/book/1'}, {list:[1], nextPageUrl});
for (const link of ['//other.org/toc', 'javascript:void(0)', '/book/1', '']) {
  let rejected = false;
  try { run(1, link); } catch (e) { rejected = true; }
  if (!rejected) throw Error(link);
}
console.log(JSON.stringify([run(1,['list.html']),run(2,'list.html')]));'''
        first, last = json.loads(subprocess.check_output(['node', '-e', code]))
        self.assertEqual(first['list'], [])
        self.assertEqual(first['nextPageUrl'], 'https://demo.org/book/list.html')
        self.assertEqual(last['list'], [1])
        self.assertNotIn('nextPageUrl', last)
        src['ruleToc']['nextTocUrl'] = 'a.next@href'
        _, out = converter.convert_source(src, issues, toc_bridge=True)
        script = out['chapterList']['nextPageUrl'][4:]
        code = '''const run = (pageIndex) => {
const result = '', params = {pageIndex, nativeTool: {XPathParserWithSource: () => ({
  queryWithXPath: xp => [{content: () => xp}]
})}};
''' + script + '''}; console.log(JSON.stringify([run(1),run(2)]));'''
        paths = json.loads(subprocess.check_output(['node', '-e', code]))
        self.assertEqual(paths, [cfg['nextPageUrl'], converter.rule_to_xpath('a.next@href')])
        self.assertFalse(issues)

    def test_single_page_links_use_response_url(self):
        src = {'bookSourceName': 'demo', 'searchUrl': '/{{key}}',
               'ruleSearch': {'bookList': 'body', 'name': 'h1@text'},
               'ruleToc': {'chapterList': 'body', 'chapterName': 'h1@text'},
               'ruleContent': {'content': 'p@text'}}
        _, out = converter.convert_source(src, [])
        for action, field in [('searchBook', 'detailUrl'), ('chapterList', 'url')]:
            self.assertIn('params.responseUrl', out[action][field])
        src['ruleToc']['chapterList'] = 'li'
        _, out = converter.convert_source(src, [])
        self.assertNotIn('url', out['chapterList'])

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

    def test_cuoceng_mobile_direct_catalog_precedes_bridge(self):
        host = 'https://m.cuoceng.com'
        src = {'bookSourceName': 'demo', 'bookSourceUrl': host,
               'ruleBookInfo': {'tocUrl': 'text.查看全部章节@href'},
               'ruleToc': {'chapterList': '#allchapter dd a[title]', 'chapterName': '@text',
                           'chapterUrl': '@href', 'nextTocUrl': '#linkNext@href'}}
        issues = []
        _, out = converter.convert_source(src, issues, toc_bridge=True)
        self.assertFalse(issues)
        cfg = out['chapterList']
        self.assertNotIn('JSParser', cfg)
        self.assertEqual(self.run_field_js(cfg['requestInfo'], host + '/book/a-1.html'),
                         host + '/book/chapter/a-1.html')
        doc = converter.etree.HTML('<div id="allchapter"><dl><dd><a title="A" href="/1">A</a></dd>'
                                   '<dd><a href="/other">Other</a></dd></dl></div><a id="linkNext" href="/2">Next</a>')
        self.assertEqual([a.text for a in doc.xpath(cfg['list'])], ['A'])
        self.assertEqual(doc.xpath(cfg['nextPageUrl']), ['/2'])

    def test_separate_catalog_pages(self):
        for host, toc, chapters, detail, catalog in (
            ('https://m.cuoceng.org', 'id.allchapter@tag.a.3@href', 'id.allchapter@tag.dl@tag.dd@tag.a',
             '/book/abc-123.html?from=search', '/book/chapter/abc-123.html'),
            ('https://m.powenwu16.com', 'text.查看完整目录@href', '.directoryArea p!0@a',
             '/58_58892/', '/58_58892/all.html'),
        ):
            with self.subTest(host=host):
                source = {'bookSourceName': 'demo', 'bookSourceUrl': host + '/',
                          'ruleBookInfo': {'tocUrl': toc}, 'ruleToc': {'chapterList': chapters}}
                issues = []
                _, result = converter.convert_source(source, issues)
                self.assertEqual(issues, [])
                request = result['chapterList']['requestInfo']
                self.assertEqual(self.run_field_js(request, host + detail), host + catalog)
                source['ruleToc']['chapterList'] = 'ul@li'
                converter.convert_source(source, issues)
                self.assertTrue(any('ruleBookInfo.tocUrl' in issue for issue in issues))

    def test_generic_selectors_and_detail_fallbacks(self):
        doc = converter.etree.HTML('<meta property="og:title" content="Fallback">'
                                   '<meta name="description" content="Description">'
                                   '<meta property="og:novel:lastest_chapter_name" content="Latest">'
                                   '<div class="odd"><a>A</a><a>B</a></div><h1>Original</h1>')
        for rule, expected in [('class.odd.tag.a.1@text', 'B'), ('name.description@content', 'Description'),
                               ('property.og:title@content', 'Fallback'),
                               ('[property~=las?test_chapter_name]@content', 'Latest')]:
            self.assertEqual(doc.xpath('string(' + converter.rule_to_xpath(rule) + ')'), expected)
        _, out = converter.convert_source({'ruleBookInfo': {'name': 'h1@text', 'intro': '.missing@text'}}, [])
        cfg = out['bookDetail']
        self.assertEqual([e.text for e in doc.xpath(cfg['bookName'])], ['Original'])
        self.assertEqual(doc.xpath(cfg['desc'].split('||')[0]), ['Description'])
        self.assertEqual(doc.xpath(cfg['lastChapterTitle']), ['Latest'])
        doc.find('.//h1').text = '  '
        self.assertEqual(doc.xpath(cfg['bookName']), ['Fallback'])

    def test_sample_verified_search_and_form_decoding(self):
        host = 'https://example.org'
        src = {'bookSourceUrl': host, 'searchUrl': '/s,{"method":"POST","body":"q={{key}}&type=a%26b+c"}',
               'ruleSearch': {'bookList': 'li', 'name': 'a@text', 'bookUrl': 'a@href'}}
        samples = {'searchRequest': {'url': host + '/s', 'params': {'q': '{{key}}', 'type': 'a&b c'}}}
        html = '<ul><li><a href="/1">A</a></li><li><a href="/2">B</a></li></ul>'
        samples['searchPost'] = converter.etree.HTML(html)
        for other, post in [(html, False), (html.replace('/2', '/3'), True), ('<p>empty</p>', True)]:
            samples['searchGet'] = converter.etree.HTML(other)
            _, out = converter.convert_source(src, [], samples={host: samples})
            js = out['searchBook']['requestInfo']
            req = self.run_field_js('@js:const config={}, params={keyWord:"a+b"};' + js[4:], '')
            self.assertEqual(bool(req.get('POST')), post)
            if post:
                self.assertEqual(req['httpParams'], {'q': 'a+b', 'type': 'a&b c'})
            else:
                self.assertEqual(req['url'], host + '/s?q=a%2Bb&type=a%26b%20c')

    def test_sample_template_and_verified_catalog_on_unknown_host(self):
        host = 'https://mirror.example.org'
        samples = {'searchBook': converter.etree.HTML('<table><tr id="nr"><td class="odd"><a href="/book/1/">A</a></td>'
                   '<td class="even"><a>Latest</a></td><td class="odd">Writer</td></tr></table>'),
                   'detailUrl': host + '/book/1/', 'bookDetail': converter.etree.HTML('<a id="toc" href="/chapterlist/1/">All</a>'),
                   'chapterList': converter.etree.HTML('<ul><li><a href="1.html">First</a></li></ul>')}
        src = {'bookSourceUrl': host, 'ruleSearch': {'name': '.obsolete@text', 'bookUrl': 'a@href'},
               'ruleBookInfo': {'tocUrl': 'id.toc@href'}, 'ruleToc': {'chapterList': 'li'}}
        issues = []
        _, out = converter.convert_source(src, issues, samples={host: samples})
        self.assertFalse(issues)
        self.assertEqual(samples['searchBook'].xpath('string(' + out['searchBook']['author'] + ')'), 'Writer')
        self.assertEqual(self.run_field_js(out['chapterList']['requestInfo'], host + '/book/2/'), host + '/chapterlist/2/')
        samples['bookDetail'] = converter.etree.HTML('<a id="toc" href="https://other.org/chapterlist/1/">All</a>')
        converter.convert_source(src, issues, samples={host: samples})
        self.assertTrue(any('tocUrl' in i for i in issues))

    def test_webview_static_override_and_inconclusive_samples(self):
        from unittest.mock import patch
        if __package__:
            from . import webview_probe as probe
        else:
            import webview_probe as probe
        host = 'https://example.org'
        src = {'bookSourceUrl': host, 'searchUrl': '/s,{"webView":true}', 'ruleSearch': {'bookList': 'li'}}
        for raw, dom, enabled in [('<li>A</li>', '<p>error</p>', False), ('<p>empty</p>', '<p>empty</p>', True)]:
            issues = []
            with patch.object(probe, 'check_url'), patch.object(probe, 'load_pages', return_value=[raw, dom]):
                _, out = converter.convert_source(src, issues, probes={host: {'searchBook': host + '/s'}})
            self.assertFalse(issues)
            self.assertEqual('webView' in out['searchBook']['requestInfo'], enabled)

    def test_baiyu_search_query_and_result_fields(self):
        src = {'bookSourceName': 'demo', 'bookSourceUrl': 'https://www.xiaoxiaoshuo8.com',
               'searchUrl': 'https://m.xiaoxiaoshuo8.com/s.php,{"method":"POST","body":"keyword={{key}}&t=1","webView":true}',
               'ruleSearch': {'bookList': 'div.hot_sale', 'bookUrl': 'a@href', 'name': 'p.title@text'}}
        issues = []
        _, out = converter.convert_source(src, issues)
        self.assertFalse(issues)
        cfg = out['searchBook']
        req = self.run_field_js('@js:const config={},params={keyWord:"银龙 & b"};' + cfg['requestInfo'][4:], '')
        self.assertNotIn('POST', req)
        self.assertNotIn('webView', req)
        self.assertNotIn('httpParams', req)
        self.assertEqual(req['url'], 'https://m.xiaoxiaoshuo8.com/s.php?keyword=%E9%93%B6%E9%BE%99%20%26%20b&t=1')
        src['searchUrl'] = src['searchUrl'].replace('t=1', 't=2')
        _, other = converter.convert_source(src, issues)
        self.assertIn('"POST": true', other['searchBook']['requestInfo'])
        doc = converter.etree.HTML('<div class="hot_sale extra"><a href="/0_1/"><p class="title">A</p>'
                                   '<p class="author">类型 | 作者：甲</p><p class="author">连载 | 更新：B</p></a></div>')
        row, = doc.xpath(cfg['list'])
        for key, expected in [('author', '甲'), ('cat', '类型'), ('lastChapterTitle', 'B')]:
            path, script = cfg[key].split('||@js:')
            self.assertEqual(self.run_field_js('@js:' + script, row.xpath('string(' + path + ')')), expected)
        empty = converter.etree.HTML('<div class="recommend mybook"><div class="tips">无搜索结果！</div></div>')
        self.assertEqual(empty.xpath(cfg['list']), [])

    def test_dingdian_search_and_detail(self):
        src = {'bookSourceUrl': 'https://www.x23us.us',
               'ruleSearch': {'bookList': 'id.nr', 'name': 'class.odd.tag.a.0@text',
                              'author': 'class.odd.tag.a.1@text'},
               'ruleBookInfo': {'name': '[property="og:novel:book_name"]@content', 'intro': 'name.description@content'}}
        issues = []
        _, out = converter.convert_source(src, issues)
        self.assertFalse(issues)
        row = converter.etree.HTML('<tr id="nr"><td class="odd"><a>都市雄杰</a></td>'
                                   '<td class="even"><a>更新</a></td><td class="odd">喜欢果冻</td></tr>')
        doc = converter.etree.HTML('<div id="info"><h1>都市雄杰</h1>'
                                   '<p>作者：<a href="/modules/article/authorarticle.php?author=喜欢果冻">喜欢果冻</a></p>'
                                   '<p>最新：<a href="32806314.html" title="最新章节">第六二七章 还是老子的外孙乖</a></p>'
                                   '<div id="intro">&nbsp;&nbsp;简介   </div></div>')
        cfg = out['bookDetail']
        for field, expected in [('bookName', '都市雄杰'), ('author', '喜欢果冻')]:
            self.assertEqual(row.xpath('string(' + out['searchBook'][field] + ')'), expected)
            self.assertEqual(doc.xpath('string(' + cfg[field] + ')'), expected)
        self.assertEqual(doc.xpath('string(' + cfg['lastChapterTitle'] + ')'), '第六二七章 还是老子的外孙乖')
        path, script = cfg['desc'].split('||@js:')
        text = doc.xpath('string(' + path + ')')
        self.assertTrue(text.strip())
        self.assertEqual(self.run_field_js('@js:' + script, text), text.strip())

    def test_dingdian_head_only_description(self):
        src = {'bookSourceName': 'demo', 'bookSourceUrl': 'https://www.x23us.us',
               'ruleSearch': {'bookUrl': 'a@href##$##,{"webView":true}'},
               'ruleBookInfo': {'name': '[property="og:novel:book_name"]@content', 'intro': 'name.description@content'}}
        issues = []
        _, out = converter.convert_source(src, issues)
        self.assertFalse(issues)
        cfg = out['bookDetail']
        self.assertNotIn('requestInfo', cfg)
        path = cfg['desc'].partition('||@js:')[0]
        for extra, expected in [('', 'fallback'), ('<meta property="og:description" content="main">', 'main')]:
            doc = converter.etree.HTML('<head><meta name="description" content="fallback">' + extra + '</head>')
            self.assertEqual(doc.xpath(path), [expected])

    def test_wcshuba_detail_without_metadata(self):
        host = 'https://www.wcshuba.com'
        src = {'bookSourceName': 'demo', 'bookSourceUrl': host,
               'ruleSearch': {'bookList': '.content > dl', 'bookUrl': 'dt.cover-wrapper a@href'},
               'ruleBookInfo': {'tocUrl': '.bookchaptermore@href'}}
        issues = []
        _, out = converter.convert_source(src, issues, toc_bridge=True)
        self.assertFalse(issues)
        doc = converter.etree.HTML('''<meta property="og:image" content="cover.webp">
            <h1 class="hero-title">Book</h1><div class="hero-sub">
            <span><a href="/sort/1/">Genre</a></span><span><a href="/author/a/">Writer</a></span>
            <span>12万字</span></div><div class="intro-box"><p>Intro</p></div>
            <ul class="chap-grid"><li><a>New</a></li><li><a>Old</a></li></ul>
            <a href="/author/b/">Other</a>''')
        for key, expected in {'bookName': 'Book', 'cover': 'cover.webp', 'author': 'Writer',
                              'cat': 'Genre', 'wordCount': '12万字', 'desc': 'Intro', 'lastChapterTitle': 'New'}.items():
            path = out['bookDetail'][key].partition('||@js:')[0]
            self.assertEqual(doc.xpath(f'string({path})'), expected, key)
        self.assertEqual(self.run_field_js(out['chapterList']['requestInfo'], host + '/book/1.html'),
                         host + '/chapterlist/1.html')

    def test_wcshuba_content_requires_rendered_paragraphs(self):
        src = {'bookSourceName': 'demo', 'bookSourceUrl': 'https://www.wcshuba.com',
               'ruleSearch': {'bookList': '.content > dl', 'bookUrl': 'dt.cover-wrapper a@href'},
               'ruleContent': {'content': '.content@html'}}
        issues = []
        _, out = converter.convert_source(src, issues)
        self.assertFalse(issues)
        cfg = out['chapterContent']
        request = self.run_field_js('@js:const config = {};' + cfg['requestInfo'][4:], '/read/1/2.html')
        self.assertEqual(request, {'url': '/read/1/2.html', 'webView': True})
        doc = converter.etree.HTML('''<div id="booktxt"><div><noscript><p>Enable JS</p></noscript></div>
            <p>A</p><p>B</p></div><p>Footer</p>''')
        self.assertEqual([p.text for p in doc.xpath(cfg['content'])], ['A', 'B'])
        src.update(bookSourceUrl='https://example.org', _content_webview=True)
        _, other = converter.convert_source(src, [])
        self.assertNotIn('requestInfo', other['chapterContent'])

    def test_wcshuba_partial_catalog_only_uses_real_links(self):
        src = {'bookSourceName': 'demo', 'bookSourceUrl': 'https://www.wcshuba.com',
               'ruleSearch': {'bookList': '.content > dl', 'bookUrl': 'dt.cover-wrapper a@href'},
               'ruleBookInfo': {'tocUrl': '.bookchaptermore@href'},
               'ruleToc': {'chapterList': '.bookchapter>ul>li', 'chapterUrl': 'a@href',
                           'nextTocUrl': 'a:contains(下一页)@href'}, 'ruleContent': {'content': '.content@html'}}
        issues, notes = [], []
        _, out = converter.convert_source(src, issues, notes=notes, toc_bridge=True)
        self.assertFalse(issues)
        self.assertIn('非完整目录', ''.join(notes))
        cfg = out['chapterList']
        self.assertNotIn('requestInfo', cfg)
        self.assertNotIn('nextPageUrl', cfg)
        doc = converter.etree.HTML('''<div class="hero-actions"><a href="/read/1/1.html">Start</a>
            <a href="/chapterlist/1.html">All</a></div><ul class="chap-grid">
            <li><a href="/read/1/2.html">New</a></li><li><a href="javascript:;">Skip</a></li>
            <li><a href="/read/1/1.html">Duplicate</a></li></ul><a href="/read/2/1.html">Other</a>''')
        rows = [converter.etree.ElementTree(a) for a in doc.xpath(cfg['list'])]
        self.assertEqual([r.xpath(cfg['url'])[0] for r in rows], ['/read/1/1.html', '/read/1/2.html'])
        self.assertEqual([r.xpath(cfg['title'])[0].text for r in rows], ['Start', 'New'])

    def test_wcshuba_search_cards(self):
        src = {'bookSourceName': 'demo', 'bookSourceUrl': 'https://www.wcshuba.com',
               'ruleSearch': {'bookList': '.content > dl', 'bookUrl': 'dt.cover-wrapper a@href'}}
        issues = []
        _, out = converter.convert_source(src, issues)
        self.assertFalse(issues)
        cfg = out['searchBook']
        doc = converter.etree.HTML('''<article class="book-item">outside</article>
            <div class="book-grid"><article class="book-item">
            <a class="book-cover"><img src="cover.webp"></a>
            <h2 class="book-name"><a href="/book/1.html">Book</a></h2>
            <p class="book-desc">Description</p><div class="book-foot"><a>Author</a></div>
            </article></div>''')
        row, = doc.xpath(cfg['list'])
        card = converter.etree.ElementTree(row)
        for field, expected in {'bookName': 'Book', 'detailUrl': '/book/1.html', 'author': 'Author',
                                'desc': 'Description', 'cover': 'cover.webp'}.items():
            xpath = cfg[field].partition('||@js:')[0]
            self.assertEqual(card.xpath(f'string({xpath})'), expected)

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
