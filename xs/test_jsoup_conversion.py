import json
import subprocess
import unittest

if __package__:
    from . import convert_shuyuan_to_xs as converter
else:
    import convert_shuyuan_to_xs as converter


class JsoupConversionTest(unittest.TestCase):
    def test_content_and_pagination(self):
        source = {
            "bookSourceName": "demo",
            "bookSourceUrl": "https://example.org",
            "ruleContent": {
                "content": r"""@js:var doc = org.jsoup.Jsoup.parse(result);
var content = String(doc.select('.story').html());
content = content.replace(/<b style="color:#ff0000[^"]*"[^>]*>[^<]*<\/b>/g, '');
content = content.replace(/<a [^>]*rel="next"[^>]*>[\s\S]*?<\/a>/g, '');
content;""",
                "nextContentUrl": ".pager a@href",
            },
        }
        issues = []
        _, converted = converter.convert_source(source, issues)
        self.assertEqual(issues, [])
        cfg = converted["chapterContent"]
        for label, expected in [("下一页", ["/2"]), ("下一章", [])]:
            with self.subTest(label=label):
                doc = converter.etree.HTML(
                    '<div class="story"><p>first</p><b style="color:#ff0000;">ad</b>'
                    '<b>second</b><a rel="next">skip</a></div>'
                    f'<nav class="pager"><a href="/2">{label}</a></nav>'
                )
                text = doc.xpath(cfg["content"])
                links = doc.xpath(cfg["nextPageUrl"])
                self.assertEqual(text, ["first", "second"])
                self.assertEqual(links, expected)
                script = cfg["JSParser"] + """
const [config, content, nextPageUrl] = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const page = functionName(config, {}, {content, nextPageUrl});
console.log(JSON.stringify(page));
"""
                page = json.loads(subprocess.check_output(
                    ["node", "-e", script], input=json.dumps([cfg, text, links]).encode()
                ))
                self.assertEqual(page["content"], "first\nsecond")
                self.assertEqual(page.get("nextPageUrl"), "/2" if expected else None)
                self.assertEqual(bool(page.get("autoRequestMore")), bool(expected))
