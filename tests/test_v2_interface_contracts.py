"""Contracts for the web interface (``sneck/webui``).

Behavioural checks run the checked-in ``model.js`` under Node with the real
``domain.js``; the served checks go over real HTTP.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
V2 = ROOT / "sneck" / "webui"
DOMAIN_JS = ROOT / "sneck" / "webui" / "domain.js"


def _node(body: str):
    """Load domain.js and model.js into a Node vm and return ``body``'s JSON."""
    script = (
        "const vm=require('vm'),fs=require('fs');"
        "const loadSneck=require('./tests/fixtures/load_sneck.cjs');"
        "const ctx={window:{},console,Blob,FormData,URLSearchParams,location:{hash:''},localStorage:{getItem(){return null;}}};ctx.window.window=ctx.window;vm.createContext(ctx);"
        # A test that replaces Domain.api gets a Domain.post that goes through the replacement.
        "{let d;Object.defineProperty(ctx.window,'SkillManagerDomain',{configurable:true,get:()=>d,"
        "set:v=>{d=v&&v.api?{...v,post:(u,b)=>v.api(u,{method:'POST',body:b===undefined?undefined:JSON.stringify(b)})}:v;}});}"
        "vm.runInContext(fs.readFileSync('sneck/webui/static/vendor/markdown-it.umd.min.js','utf8'),ctx);"
        f"vm.runInContext(fs.readFileSync({json.dumps(str(DOMAIN_JS))},'utf8'),ctx);"
        f"vm.runInContext(fs.readFileSync({json.dumps(str(V2 / 'model.js'))},'utf8'),ctx);"
        "const M=ctx.window.SkillsV2Model;"
        f"const out=(function(){{{body}}})();"
        "Promise.resolve(out).then(value=>console.log(JSON.stringify(value)))"
        ".catch(error=>{console.error(error);process.exit(1);});"
    )
    res = subprocess.run(["node", "-e", script], capture_output=True, encoding="utf-8", check=True, cwd=str(ROOT))
    return json.loads(res.stdout)


NODE = shutil.which("node") is not None
HELPERS = r"""
const scopes=[
 {id:'claude-code',label:'Claude Code',kind:'agent',exists:true,writable:true,consumer:'claude-code',path:'/h/.claude/skills'},
 {id:'codex',label:'Codex',kind:'agent',exists:true,writable:true,consumer:'codex',path:'/h/.codex/skills'},
 {id:'opencode',label:'OpenCode',kind:'agent',exists:true,writable:true,consumer:'opencode',path:'/h/.config/opencode/skills'}];
let n=0;
const rec=(name,scope,over)=>Object.assign({name,scope,scope_label:scope,description:'d',category:'uncategorized',
 body:'b',tokens:100,content_hash:'h1',physical_path:'/p/'+scope+'/'+name,path:'/p/'+scope+'/'+name,
 instance_states:['active'],disabled:0,malformed:false,addressable:true,decode_error:''},over||{});
"""

# The lazy-body methods an app.js context needs; bound from the real component so
# a test exercises the shipped implementation rather than a copy of it.
BODY_CONTEXT_JS = (
    "const BODY_METHODS=['bodyKey','bodyReady','bodyOf','bodyErrorOf','applyBody','bodyFetchable',"
    "'bodyPairKey','modelCopies','bodyPairs','bodyDuplicated','pairCopies','bodiesByPath','duplicateBodyMap',"
    "'namedBody','ensureBodies','replaceBodyRead','settleBodyRead','retryBodies','readerRouteOptions','showSkillView','resetScreenFeedback','leaveScreen'];"
    "const bodyContext=(M,extra)=>{"
    "const context=Object.assign({toasts:[], live:'', screenVisit:0},extra||{});"
    "if(!context.bodies)context.bodies={};"
    "if(!context.bodyInflight)context.bodyInflight={};"
    "if(!context.bodyErrors)context.bodyErrors={};"
    "if(!context.friendly)context.friendly=M.friendly;"
    "if(!context.updatePageTitle)context.updatePageTitle=()=>{};"
    "if(context.route?.page==='skill')Object.assign(context.route,{name:context.skill.name,href:'#/skills/'+context.skill.name});"
    "for(const key of BODY_METHODS)if(context[key]===undefined)context[key]=M[key];"
    "return context;};"
)


@unittest.skipUnless(NODE, "node is required")
class ModelStatusTests(unittest.TestCase):
    def _status(self, records_js: str):
        return _node(HELPERS + f"const m=M.build({records_js},scopes);"
                     "return Object.fromEntries(m.skills.map(s=>[s.name,s.status.label]));")

    def test_matching_copies_are_working(self):
        out = self._status("[rec('a','claude-code'),rec('a','codex')]")
        self.assertEqual(out, {"a": "Working"})

    def test_differing_copies_are_named_without_claiming_an_older_one(self):
        out = self._status("[rec('a','claude-code'),rec('a','codex',{content_hash:'h2'})]")
        self.assertEqual(out, {"a": "Copies differ"})

    def test_a_refused_symlink_is_not_a_damaged_skill(self):
        # The agent reads a linked skill fine; this tool just will not follow it.
        out = self._status(
            "[rec('a','claude-code',{malformed:true,instance_states:['invalid'],"
            "decode_error:'skill path escapes managed root'})]")
        self.assertEqual(out, {"a": "Linked elsewhere"})

    def test_a_damaged_document_cannot_be_read(self):
        out = self._status(
            "[rec('a','codex',{malformed:true,instance_states:['invalid'],decode_error:'bad frontmatter'})]")
        self.assertEqual(out, {"a": "Can't be read"})

    def test_system_files_in_a_skills_folder_are_not_skills(self):
        out = self._status(
            "[rec('README.md','codex',{malformed:true,addressable:false,instance_states:['invalid','unaddressable']}),"
            "rec('.system','codex',{malformed:true,addressable:false,instance_states:['invalid','unaddressable']})]")
        self.assertEqual(out, {"README.md": "Not a skill", ".system": "Not a skill"})

    def test_disabled_everywhere_is_turned_off(self):
        out = self._status(
            "[rec('a','codex',{disabled:1,instance_states:['disabled']}),"
            "rec('a','claude-code',{disabled:1,instance_states:['disabled']})]")
        self.assertEqual(out, {"a": "Turned off"})

    def test_native_off_evidence_stays_separate_from_file_enabled_state(self):
        out = _node(HELPERS + """
        const native={effective_state:'unknown',partial:true,sources:[{source:'user',status:'ok',declared:'off'}]};
        const c=M.build([rec('a','claude-code',{native_state:native})],scopes).skills[0].copies[0];
        return {state:c.state,native:c.record.native_state};""")
        self.assertEqual(out["state"], "on")
        self.assertEqual(out["native"]["effective_state"], "unknown")
        self.assertEqual(out["native"]["sources"][0]["declared"], "off")

    def test_aliases_of_one_physical_document_count_once(self):
        out = _node(HELPERS + "const r=[rec('a','claude-code'),rec('a','claude-code')];"
                    "const m=M.build(r,scopes);return m.skills[0].copies.length;")
        self.assertEqual(out, 1)


@unittest.skipUnless(NODE, "node is required")
class ModelProblemTests(unittest.TestCase):
    def test_reference_is_the_majority_and_a_tie_is_ambiguous(self):
        out = _node(HELPERS + """
        const maj=M.build([rec('a','claude-code'),rec('a','codex',{content_hash:'h2'}),rec('a','opencode')],scopes).skills[0];
        const tie=M.build([rec('a','claude-code'),rec('a','codex',{content_hash:'h2'})],scopes).skills[0];
        return {majority:maj.ref.holders.map(c=>c.scope), majAmbig:maj.ref.ambiguous,
                differing:maj.differing.map(c=>c.scope), tieAmbig:tie.ref.ambiguous};""")
        self.assertEqual(out["majority"], ["claude-code", "opencode"])
        self.assertFalse(out["majAmbig"])
        self.assertEqual(out["differing"], ["codex"])
        self.assertTrue(out["tieAmbig"])

    def test_only_a_damaged_document_with_a_working_copy_is_auto_fixable(self):
        out = _node(HELPERS + """
        const m=M.build([
          rec('dmg','claude-code'),
          rec('dmg','codex',{malformed:true,instance_states:['invalid'],decode_error:'bad'}),
          rec('lnk','claude-code'),
          rec('lnk','codex',{malformed:true,instance_states:['invalid'],decode_error:'escapes managed root'}),
          rec('badname','codex',{addressable:false,instance_states:['unaddressable'],malformed:true}),
          rec('badname','claude-code')],scopes);
        return m.problems.map(p=>({id:p.id,fixable:!!p.fixable,key:p.key}));""")
        by = {p["id"]: p for p in out}
        self.assertTrue(by["bad:dmg"]["fixable"])
        self.assertNotIn("bad:lnk", by)  # a link is a notice, never an error
        self.assertFalse(by["bad:badname"]["fixable"])  # needs a rename on disk
        self.assertTrue(any(p["id"].startswith("link:") for p in out))

    def test_each_distinct_text_gets_a_letter_and_a_is_the_majority(self):
        out = _node(HELPERS + """
        const s=M.build([rec('a','claude-code'),rec('a','codex',{content_hash:'h2'}),rec('a','opencode')],scopes).skills[0];
        return Object.fromEntries(s.copies.map(c=>[c.scope,c.version]));""")
        self.assertEqual(out, {"claude-code": "A", "codex": "B", "opencode": "A"})

    def test_an_undecodable_copy_is_never_offered_an_automatic_overwrite(self):
        # This screen's text Undo cannot restore binary bytes, so no automatic fix.
        out = _node(HELPERS + """
        const m=M.build([rec('u','claude-code'),
          rec('u','codex',{malformed:true,instance_states:['invalid'],decode_error:"'utf-8' codec can't decode byte 0xff"})],scopes);
        const p=m.problems.find(x=>x.id==='bad:u'); return {fixable:p.fixable, action:p.action, short:p.short};""")
        self.assertFalse(out["fixable"])
        self.assertEqual(out["action"], "Show me how")
        self.assertEqual(out["short"], "Not readable text")

    def test_a_sole_unreadable_copy_says_what_the_top_of_the_file_looks_like(self):
        # UX round 3, finding 22: "repair the first lines by hand" named no lines.
        out = _node(HELPERS + """
        const m=M.build([rec('solo','codex',{malformed:true,instance_states:['invalid'],decode_error:'bad frontmatter'})],scopes);
        const p=m.problems.find(x=>x.id==='bad:solo'); return {fixable:p.fixable, how:p.how};""")
        self.assertFalse(out["fixable"])
        for part in ("three dashes", "name:", "description:"):
            self.assertIn(part, out["how"])

    def test_mixed_damaged_targets_do_not_offer_text_undo_for_binary_bytes(self):
        out = _node(HELPERS + """
        const m=M.build([rec('u','claude-code',{malformed:true,instance_states:['invalid'],decode_error:'bad frontmatter'}),
          rec('u','codex',{malformed:true,instance_states:['invalid'],decode_error:'not valid UTF-8'}),
          rec('u','opencode')],scopes);
        const p=m.problems.find(x=>x.id==='bad:u');return {fixable:p.fixable,short:p.short};""")
        self.assertFalse(out["fixable"])
        self.assertEqual(out["short"], "Not readable text")

    def test_a_refused_link_cannot_be_the_source_of_a_repair(self):
        out = _node(HELPERS + """
        const m=M.build([rec('u','claude-code',{malformed:true,instance_states:['invalid'],decode_error:'bad frontmatter'}),
          rec('u','codex',{malformed:true,instance_states:['invalid'],decode_error:'skill path escapes managed root'})],scopes);
        return m.problems.find(x=>x.id==='bad:u').fixable;""")
        self.assertFalse(out)

    def test_problems_are_ordered_serious_first(self):
        out = _node(HELPERS + """
        const m=M.build([rec('a','claude-code'),rec('a','codex',{content_hash:'h2'}),
          rec('z','codex',{malformed:true,instance_states:['invalid'],decode_error:'bad'}),rec('z','claude-code')],scopes);
        return m.problems.map(p=>p.key);""")
        self.assertEqual(out, sorted(out, key={"bad": 0, "warn": 1, "info": 2}.get))
        self.assertEqual(out[0], "bad")

    def test_an_unreachable_agent_folder_is_not_listed(self):
        out = _node(HELPERS + "const m=M.build([],scopes.concat([{id:'cursor',label:'Cursor',kind:'agent',exists:false}]));"
                    "return m.agents.map(a=>a.id);")
        self.assertNotIn("cursor", out)
        self.assertIn("codex", out)


class AgentIconTests(unittest.TestCase):
    """Each agent shows its maker's own icon from a local data URI; the places are Lucide masks. The fallback keeps
    readable initials."""

    @unittest.skipUnless(NODE, "node is required")
    def test_scope_ids_map_to_well_formed_local_icons(self):
        import base64
        from urllib.parse import unquote
        from xml.etree import ElementTree

        ids = ["claude-code", "codex", "cursor", "gemini", "antigravity", "opencode", "commandcode",
               "agents", "project-agents", "custom-kilo", "global", "unknown"]
        agents = _node("return " + json.dumps(ids) + ".map(id=>M.agentMark(id));")
        marks = [agent["mark"] for agent in agents]
        self.assertTrue(all(agent["initials"] for agent in agents if not agent["mark"]), agents)
        self.assertEqual(marks, ["CC", "CX", "Cursor", "Gemini", "Antigravity", "OC", "Command Code",
                                 "SH", "PJ", "Custom agent", None, None])
        sheet = (V2 / "system.css").read_text(encoding="utf-8")
        places = {"SH", "PJ", "Custom agent"}
        for mark in filter(None, marks):
            if mark in places:
                match = re.search(r'\[data-a="' + re.escape(mark) + r'"\][^{]*\{--agi:url\("data:image/svg\+xml,([^"]+)"', sheet)
                self.assertIsNotNone(match, mark)
                svg = ElementTree.fromstring(unquote(match[1]))
                self.assertEqual(svg.tag, "{http://www.w3.org/2000/svg}svg")
                self.assertEqual(len(svg.get("viewBox").split()), 4)
                self.assertTrue(all(element.tag.rsplit("}", 1)[-1] in {"svg", "g", "path", "rect", "circle"}
                                    for element in svg.iter()), mark)
                continue
            # an agent's own file, as a local base64 picture (light, and dark where the maker has a second file)
            pictures = re.findall(r'\[data-a="' + re.escape(mark) + r'"\][^{]*\{--agp:url\("data:image/(svg\+xml|png);base64,([^"]+)"', sheet)
            self.assertTrue(pictures, mark)
            for kind, payload in pictures:
                raw = base64.b64decode(payload)
                if kind == "png":
                    self.assertTrue(raw.startswith(b"\x89PNG\r\n\x1a\n"), mark)
                    continue
                svg = ElementTree.fromstring(raw)
                self.assertEqual(svg.tag, "{http://www.w3.org/2000/svg}svg", mark)
                self.assertEqual(len(svg.get("viewBox").split()), 4, mark)
                for element in svg.iter():
                    name = element.tag.rsplit("}", 1)[-1]
                    self.assertNotIn(name, {"script", "foreignObject", "image", "use", "style"}, mark)
                    self.assertFalse([a for a in element.attrib if a.lower().startswith("on") or a.endswith("href")], mark)


class BrandMarkTests(unittest.TestCase):
    def test_logo_and_favicon_are_well_formed(self):
        # A malformed SVG (e.g. "--" inside an XML comment) decodes to a 0x0
        # image with no console error, so parse it as XML here.
        import xml.etree.ElementTree as ElementTree
        for name in ("logo.svg", "favicon.svg"):
            with self.subTest(name=name):
                root = ElementTree.parse(V2 / name).getroot()
                self.assertEqual(root.tag, "{http://www.w3.org/2000/svg}svg")
                self.assertTrue(root.get("viewBox"))
        page = (V2 / "index.html").read_text(encoding="utf-8")
        self.assertIn('<link rel="icon" href="favicon.svg" type="image/svg+xml">', page)
        self.assertIn('<link rel="icon" href="favicon.ico" sizes="16x16 32x32">', page)
        self.assertIn('<link rel="apple-touch-icon" href="apple-touch-icon.png">', page)
        self.assertNotIn('rel="manifest"', page, "a local tool, not an installable app")
        for name, magic in (("favicon.ico", b"\x00\x00\x01\x00"), ("apple-touch-icon.png", b"\x89PNG\r\n\x1a\n")):
            with self.subTest(name=name):
                self.assertTrue((V2 / name).read_bytes().startswith(magic))


class RenderSafetyTests(unittest.TestCase):
    PAYLOADS = [
        "<script>alert(1)</script>", "<img src=x onerror=alert(1)>", "**<b onmouseover=x>** y",
        "[x](javascript:alert(1))", "`<svg onload=alert(1)>`", "```\n<iframe src=//evil></iframe>\n```",
        "> <a href=\"javascript:1\">k</a>", "- <style>*{}</style>", "# \"><script>1</script>",
    ]

    def test_hostile_skill_text_is_escaped_to_inert_text(self):
        out = _node(HELPERS + f"const P={json.dumps(self.PAYLOADS)};return P.map(p=>M.renderDoc(p, new Set()));")
        for html in out:
            tags = set(re.findall(r"<\s*/?\s*([a-zA-Z0-9]+)", html))
            self.assertLessEqual(tags, {"p", "h1", "ul", "ol", "li", "blockquote", "strong", "em", "code", "pre", "mark"},
                                 f"unexpected tag in {html!r}")
            self.assertNotRegex(html, r"<[^>]+\son\w+\s*=")  # no live event-handler attribute

    def test_links_and_italics_render_as_safe_text(self):
        out = _node(HELPERS + "return M.renderDoc('see [docs](https://x.test/a) and *this*', new Set());")
        self.assertNotIn("<a", out)
        self.assertIn("<code>https://x.test/a</code>", out)
        self.assertIn("<em>this</em>", out)

    def test_a_link_address_with_parentheses_is_shown_whole(self):
        out = _node(HELPERS + "return M.renderDoc('see [wiki](https://x.test/Foo_(bar)) now', new Set());")
        self.assertIn("<code>https://x.test/Foo_(bar)</code> now", out)
        self.assertNotIn("<a", out)

    def test_a_marked_line_is_highlighted_and_nothing_else(self):
        out = _node(HELPERS + "return M.renderDoc('one\\n\\ntwo', new Set(['two']));")
        self.assertIn("<mark>", out)
        self.assertEqual(out.count("<mark>"), 1)

    def test_markdown_structure_and_changed_table_row(self):
        doc = (
            "## Steps\r\n\r\n- [x] Ready\r\n\r\n  3. Nested\r\n\r\n"
            "Name & Tools | Result\r\n:--- | ---:\r\n"
            "`a\\|b` | **passed**\r\n"
            "other | ~~skipped~~\r\n\r\n"
            "> one line\r\n> continued\r\n\r\n"
            "---\r\n\r\n"
            "~~~sh\r\nprintf '<point>'\r\n~~~"
        )
        row = "`a\\|b` | **passed**"
        html = _node(HELPERS + f"return M.renderDoc({json.dumps(doc)}, new Set([{json.dumps(row)}]));")
        self.assertIn("<h2>Steps</h2>", html)
        self.assertIn('type="checkbox" disabled checked', html)
        self.assertIn('<ol start="3">', html)
        self.assertIn('<th scope="col" role="columnheader" class="md-align-right">Result</th>', html)
        self.assertIn('<tr class="md-marked" role="row">', html)
        self.assertIn(
            '<div class="md-column-label" aria-hidden="true">Name &amp; Tools</div><code>a|b</code>',
            html,
        )
        self.assertEqual(html.count("md-marked"), 1)
        self.assertIn("<code>a|b</code>", html)
        self.assertIn("<strong>passed</strong>", html)
        self.assertIn("<s>skipped</s>", html)
        self.assertIn("<p>one line\ncontinued</p>", html)
        self.assertIn("<hr>", html)
        self.assertIn('class="language-sh">printf \'&lt;point&gt;\'', html)

    def test_a_long_table_header_is_cut_by_character_not_by_utf16_unit(self):
        header = "\U0001F600" * 70  # 140 UTF-16 units but 70 characters
        doc = f"{header} | b\n--- | ---\nx | y\n"
        html = _node(HELPERS + f"return M.renderDoc({json.dumps(doc)}, new Set());")
        label = html.split('<div class="md-column-label" aria-hidden="true">', 1)[1].split("</div>", 1)[0]
        self.assertEqual(label, header)  # 70 characters fit in the 120-character bound
        long_header = "\U0001F600" * 130
        doc = f"{long_header} | b\n--- | ---\nx | y\n"
        html = _node(HELPERS + f"return M.renderDoc({json.dumps(doc)}, new Set());")
        label = html.split('<div class="md-column-label" aria-hidden="true">', 1)[1].split("</div>", 1)[0]
        self.assertEqual(label, "\U0001F600" * 119 + "…")
        self.assertNotRegex(label, "[\ud800-\udfff]")

    def test_images_and_large_documents_stay_inert(self):
        html = _node(HELPERS + """return {
          image: M.renderDoc('![<look>](https://example.test/pixel.png)'),
          large: M.renderDoc('x'.repeat(512 * 1024) + '<img src=x>'),
        };""")
        self.assertIn("&lt;look&gt;", html["image"])
        self.assertNotIn("<img", html["image"])
        self.assertNotIn("pixel.png", html["image"])
        self.assertIn("too large for formatted preview", html["large"])
        self.assertIn("&lt;img src=x&gt;", html["large"])

    def test_version_excerpts_start_where_the_versions_differ(self):
        out = _node(HELPERS + r"""
        const head = '---\nname: x\n---\n# Title\nIntro line\nShared line\n';
        return {
          differ: M.differingExcerpts([head + 'Use tabs\nA\nB', head + 'Use spaces\nA\nB']),
          early: M.differingExcerpts(['One\nTwo', 'Other\nTwo']),
          shorter: M.differingExcerpts([head + 'Extra', head.trimEnd()]),
          same: M.differingExcerpts(['---\na: 1\n---\nBody', '---\na: 2\n---\nBody']),
        };""")
        self.assertEqual(out["differ"], ["…\nShared line\nUse tabs\nA", "…\nShared line\nUse spaces\nA"])
        self.assertEqual(out["early"], ["One\nTwo", "Other\nTwo"])  # a difference on line 1 has no leading ellipsis
        self.assertEqual(out["shorter"][0], "…\nShared line\nExtra")
        self.assertEqual(out["shorter"][1], "…\nShared line")
        self.assertEqual(out["same"], ["", ""])  # identical text: the screen says so instead of repeating it

    def test_the_testing_section_words_each_state_of_a_skill(self):
        out = _node(HELPERS + """
        const run={with_skill_pass_rate:5/6,cases:6,without_skill_pass_rate:0.5,without_skill_cases:6,verdict:'helps'};
        const base={present:true,issues:[],cases:[{},{}]};
        return {
          none: M.testSummary({present:false,issues:[],cases:[]}),
          broken: M.testSummary({present:true,issues:[{level:'error',message:'bad json'}],cases:[]}),
          empty: M.testSummary({present:true,issues:[],cases:[]}),
          unrun: M.testSummary(base),
          run: M.testSummary({...base,latest:run}),
          alone: M.testSummary({...base,latest:{...run,without_skill_pass_rate:null,without_skill_cases:0,verdict:'ungraded'}}),
        };""")
        self.assertEqual([False, False, False, True, True, True], [out[k]["canRun"] for k in
                         ("none", "broken", "empty", "unrun", "run", "alone")])
        self.assertIn("add them to evals/evals.json", out["none"]["text"])
        self.assertTrue(out["broken"]["text"].endswith(": bad json"))
        self.assertEqual("2 test cases. No saved result yet.", out["unrun"]["text"])
        self.assertEqual("With the skill, 5 of 6 cases passed; without it, 3 of 6 cases. The skill helped.",
                         out["run"]["text"])
        self.assertEqual("With the skill, 5 of 6 cases passed.", out["alone"]["text"])

    def test_diff_reports_changes_and_survives_large_inputs(self):
        out = _node(HELPERS + """
        const small=M.diffLines(['a','b','c'],['a','x','c']).map(l=>l.t+':'+l.x);
        const big=Array.from({length:3000},(_,i)=>'line '+i).join('\\n');
        const t0=Date.now();const d=M.diffLines(big.split('\\n'),big.split('\\n').reverse());
        return {small, bigLines:d.length, ms:Date.now()-t0};""")
        self.assertIn("del:b", out["small"])
        self.assertIn("add:x", out["small"])
        self.assertLess(out["ms"], 5000)  # the cell budget degrades to a plain replace, never a hang

    def test_document_preview_preserves_source_lines_and_bounds_large_diffs(self):
        out = _node(HELPERS + r"""
        const a = '---\ndescription: before\n---\n# Heading\n\n-  Keep Markdown';
        const b = '---\ndescription: after\n---\n# Heading\n-  Keep Markdown';
        return { preview:M.documentPreview(a,b), capped:M.documentPreview(a,b,2),
          same:M.documentPreview('', ''), endings:M.documentPreview('a\r\nb', 'a\nb'),
          large:M.documentPreview('a\n'.repeat(2000),'b\n'.repeat(2000)),
          longLine:M.documentPreview('', 'x'.repeat(4097)) };""")
        rows = out["preview"]["rows"]
        self.assertEqual(rows[1]["before"], {"number": 2, "text": "description: before", "kind": "del"})
        self.assertEqual(rows[1]["after"], {"number": 2, "text": "description: after", "kind": "add"})
        self.assertEqual(rows[-1]["before"], {"number": 5, "text": "", "kind": "del"})
        self.assertEqual(out["capped"]["omitted"], 2)
        self.assertEqual(out["same"]["status"], "same")
        self.assertEqual(out["endings"]["status"], "line-endings")
        self.assertEqual(out["large"]["status"], "too-large")
        self.assertEqual(out["longLine"]["status"], "too-large")


@unittest.skipUnless(NODE, "node is required")
class ErrorPresentationTests(unittest.TestCase):
    def test_library_errors_are_actionable_and_private_paths_are_removed(self):
        source = json.dumps(str(V2 / "app.js"))
        out = _node(f"""
        ctx.Vue={{createApp(options){{ctx.options=options;return {{component(){{}},mount(){{}}}};}},markRaw:x=>x}};
        loadSneck(ctx, {source});
        return ['Traceback /home/private/secret', 'PermissionError: [Errno 13] /home/private/file',
          'invalid archive: ReadError /tmp/private/upload', "skill '/home/private/demo' changed since review"]
          .map(message=>ctx.options.methods.friendly(message));""")
        for text in out:
            self.assertNotRegex(text, r"/home/|/tmp/|Traceback|PermissionError|ReadError|Errno")
        self.assertIn("backup archive", out[2])
        self.assertIn("changed since review", out[3])


@unittest.skipUnless(NODE, "node is required")
class SyncUndoTests(unittest.TestCase):
    def test_sync_undo_requires_complete_unambiguous_snapshot_coverage(self):
        source = json.dumps(str(V2 / "app.js"))
        out = _node(f"""
        let mode='',posts=0;
        ctx.window.SkillManagerDomain={{...ctx.window.SkillManagerDomain,api:async(url,options={{}})=>{{
          if(options.method==='POST'){{posts++;return {{synced:['codex','opencode']}};}}
          if(url.includes('scope=opencode') && mode==='missing-prior') throw new Error('missing');
          return {{disabled:1,decode_error:mode==='binary'?'not valid UTF-8':''}};
        }}}};
        ctx.Vue={{createApp(options){{ctx.options=options;return {{component(){{}},mount(){{}}}};}},markRaw:x=>x}};
        loadSneck(ctx, {source});
        return (async()=>{{
          const results=[];
          for(mode of ['normal','new-target','missing-prior','post-failure','before-failure','stale','ambiguous','binary']){{
            const counts={{}};posts=0;
            const context={{snapshotIds:async(_name,scope)=>{{
              const call=counts[scope]=(counts[scope]||0)+1;
              if(mode==='before-failure' && call===1) throw new Error('read failed');
              if(mode==='post-failure' && scope==='opencode' && call===2) throw new Error('read failed');
              if(call===1 || (scope==='opencode' && (mode==='new-target' || mode==='stale'))) return ['old'];
              return mode==='ambiguous'?['old','new','another']:['old','new'];
            }}}};
            try{{const result=await ctx.options.methods.doSync.call(context,'sample','claude-code',['codex','opencode']);
              results.push({{mode,posts,undo:!!ctx.options.methods.undoFor.call({{}},'sample',[result])}});
            }}catch(e){{results.push({{mode,posts,error:e.message}});}}
          }}
          return results;
        }})();""")
        self.assertTrue(out[0]["undo"])
        for result in out[1:]:
            with self.subTest(mode=result["mode"]):
                if result["mode"] == "before-failure":
                    self.assertEqual(result["posts"], 0)
                    self.assertEqual(result["error"], "read failed")
                else:
                    self.assertFalse(result["undo"])
                    self.assertEqual(result["posts"], 1)

    def _restore(self, initially_disabled, was_disabled, fail_restore=False):
        source = json.dumps(str(V2 / "app.js"))
        return _node(f"""
        const calls=[];let disabled={json.dumps(initially_disabled)};
        ctx.window.SkillManagerDomain={{...ctx.window.SkillManagerDomain,api:async(url,options={{}})=>{{
          calls.push([options.method||'GET',url]);
          if(url.includes('/enable?')) disabled=false;
          else if(url.includes('/disable?')) disabled=true;
          else if(url.includes('/api/trash/') && {json.dumps(fail_restore)}) throw new Error('restore failed');
          return {{disabled}};
        }}}};
        ctx.Vue={{createApp(options){{ctx.options=options;return {{component(){{}},mount(){{}}}};}},markRaw:x=>x}};
        loadSneck(ctx, {source});
        return (async()=>{{
          let error='';
          try{{await ctx.options.methods.restoreSyncText('sample','codex','snapshot-1',{json.dumps(was_disabled)});}}
          catch(e){{error=e.message;}}
          return {{disabled,calls,error}};
        }})();""")

    def test_undo_restores_disabled_target_state_after_enabled_source_sync(self):
        out = self._restore(False, True)
        self.assertTrue(out["disabled"])
        self.assertEqual(out["error"], "")
        self.assertIn("/disable?", out["calls"][-1][1])

    def test_undo_temporarily_enables_a_disabled_copy_for_text_restore(self):
        out = self._restore(True, False)
        self.assertFalse(out["disabled"])
        self.assertIn("/enable?", out["calls"][1][1])
        self.assertIn("/api/trash/", out["calls"][2][1])

    def test_failed_undo_restores_state_before_undo_attempt(self):
        out = self._restore(True, False, fail_restore=True)
        self.assertTrue(out["disabled"])
        self.assertEqual(out["error"], "restore failed")
        self.assertIn("/disable?", out["calls"][-1][1])


@unittest.skipUnless(NODE, "node is required")
class BodyLazyLoadTests(unittest.TestCase):
    """The list omits document bodies; a body is read only where one is needed."""

    APP = json.dumps(str(V2 / "app.js"))

    def _app(self, body: str):
        return _node(
            "ctx.Vue={createApp(options){ctx.options=options;return {component(){},mount(){}};},markRaw:x=>x};"
            f"loadSneck(ctx, {self.APP});"
            + BODY_CONTEXT_JS +
            f"return (async()=>{{{body}}})();")

    def test_review_time_ai_pieces_follow_the_ai_assist_switch(self):
        # These show only inside a review or comparison, where a page sweep with AI off does not reach them.
        found = 0
        for name, tag in (("tool-center.js", "ai-briefing"), ("tool-center.js", "ai-compare"), ("ui-doc.js", "ai-copy-brief")):
            source = (ROOT / "sneck" / "webui" / name).read_text(encoding="utf-8")
            for element in re.findall(rf"<{tag}\s[^>]*>", source):
                found += 1
                self.assertRegex(element, r'v-if="ai(On|Available)\b', name)
        self.assertEqual(4, found)

    def test_similar_skills_list_each_other_skill_once_with_its_closest_match(self):
        out = self._app("""
        const C=ctx.options.computed;
        const pair=(a,b,similarity,tokens=[])=>({category:'near-duplicate',instances:[{name:a},{name:b}],
          evidence:{similarity,shared_description_tokens:tokens}});
        const report={findings:[pair('mine','far',0.3),pair('close','mine',0.5,['and','for','review','the','diff']),
          pair('mine','close',0.4),pair('other','pair',0.9),{category:'oversized',instances:[{name:'mine'}]}],
          degraded:[{section:'near-duplicate'}]};
        const of=(name,hints)=>{
          const h={attentionHints:hints,attentionHintsKey:'7',route:{page:'skill',name,screen:''},checkedAt:7};
          for(const key of ['readerHintKey','readerHintReport','readerSimilar'])
            Object.defineProperty(h,key,{get:()=>C[key].call(h),configurable:true});
          return h.readerSimilar;
        };
        return {mine:of('mine',report),none:of('mine',{findings:[]}),unread:of('mine',null),
          keys:['inbox','skill','skills'].map(page=>C.attentionHintKey.call({route:{page},checkedAt:7})),
          wanted:['inbox','skill','skills'].map(page=>C.attentionHintsWantedKey.call({route:{page},checkedAt:7})),
          reader:['inbox','skill','skills'].map(page=>C.readerHintKey.call({route:{page,screen:''},checkedAt:7}))};""")
        self.assertEqual(["close", "far"], [row["name"] for row in out["mine"]["rows"]])
        self.assertEqual("50% text match; descriptions share review, diff", out["mine"]["rows"][0]["why"])
        self.assertTrue(out["mine"]["partial"])
        self.assertEqual({"rows": [], "partial": False}, out["none"])
        self.assertIsNone(out["unread"])
        self.assertEqual(["7", "", ""], out["keys"])
        self.assertEqual(["7", "7", ""], out["wanted"])
        self.assertEqual(["", "7", ""], out["reader"])

    def test_reader_hints_wait_for_request_and_reuse_one_data_version(self):
        out = self._app_with_stub("return ctx.next(url);", r"""
        const C=ctx.options.computed,M=ctx.options.methods,pending=[];
        ctx.next=url=>new Promise((resolve,reject)=>pending.push({url,resolve,reject}));
        const make=(over={})=>{
          const h=Object.assign(ctx.options.data(),{route:{page:'skill',name:'mine',screen:''},checkedAt:7},over);
          for(const key of ['attentionHintKey','attentionHintsWantedKey','readerHintKey','readerHintReport','readerHintsLoading','readerHintsError','readerSimilar'])
            Object.defineProperty(h,key,{get:()=>C[key].call(h),configurable:true});
          for(const key of ['loadAttentionHints','checkReaderSimilar']) h[key]=M[key].bind(h);
          return h;
        };
        const pair=(a,b,similarity)=>({category:'near-duplicate',instances:[{name:a},{name:b}],evidence:{similarity,shared_description_tokens:['review']}});
        const h=make();
        const idle={similar:h.readerSimilar,loading:h.readerHintsLoading,error:h.readerHintsError,calls:calls.slice()};
        const started=h.checkReaderSimilar(); const pStart=pending[pending.length-1];
        h.checkReaderSimilar();
        const checking={similar:h.readerSimilar,loading:h.readerHintsLoading,error:h.readerHintsError,calls:calls.slice()};
        pStart.resolve({hygiene:{findings:[pair('mine','other',0.6)],degraded:[]}});
        await started;
        const loaded={rows:h.readerSimilar.rows.map(row=>row.name),loading:h.readerHintsLoading,error:h.readerHintsError,key:h.attentionHintsKey,calls:calls.slice()};
        h.checkReaderSimilar();
        const cachedCalls=calls.slice();
        h.route={page:'skill',name:'other',screen:''};
        h.checkReaderSimilar();
        const switched={rows:h.readerSimilar.rows.map(row=>row.name),calls:calls.length};
        const inbox=make({route:{page:'inbox'},checkedAt:9});
        const inboxLoad=inbox.loadAttentionHints(); const pInbox=pending[pending.length-1];
        pInbox.resolve({hygiene:{findings:[],degraded:[]}});
        await inboxLoad;
        inbox.route={page:'skill',name:'mine',screen:''};
        const reused={similar:!!inbox.readerSimilar,rows:inbox.readerSimilar.rows.length,calls:calls.length,loading:inbox.readerHintsLoading};
        return {idle,checking,loaded,cachedCalls,switched,reused};""")
        self.assertEqual(out["idle"], {"similar": None, "loading": False, "error": False, "calls": []})
        self.assertEqual(out["checking"], {"similar": None, "loading": True, "error": False,
                                           "calls": ["/api/doctor?scope=all&hygiene=1&hints=1"]})
        self.assertEqual(out["loaded"]["rows"], ["other"])
        self.assertFalse(out["loaded"]["loading"])
        self.assertFalse(out["loaded"]["error"])
        self.assertEqual(out["loaded"]["key"], "7")
        self.assertEqual(len(out["loaded"]["calls"]), 1)
        self.assertEqual(out["cachedCalls"], ["/api/doctor?scope=all&hygiene=1&hints=1"])
        self.assertEqual(out["switched"], {"rows": ["mine"], "calls": 1})
        self.assertEqual(out["reused"], {"similar": True, "rows": 0, "calls": 2, "loading": False})

    def test_reader_hints_discard_late_and_closed_requests(self):
        out = self._app_with_stub("return ctx.next(url);", r"""
        const C=ctx.options.computed,M=ctx.options.methods,pending=[];
        ctx.next=url=>new Promise((resolve,reject)=>pending.push({url,resolve,reject}));
        const take=()=>pending[pending.length-1];
        const make=(over={})=>{
          const h=Object.assign(ctx.options.data(),{route:{page:'skill',name:'mine',screen:''},checkedAt:7},over);
          for(const key of ['attentionHintKey','attentionHintsWantedKey','readerHintKey','readerHintReport','readerHintsLoading','readerHintsError','readerSimilar'])
            Object.defineProperty(h,key,{get:()=>C[key].call(h),configurable:true});
          for(const key of ['loadAttentionHints','checkReaderSimilar']) h[key]=M[key].bind(h);
          return h;
        };
        const pair=(a,b,similarity)=>({category:'near-duplicate',instances:[{name:a},{name:b}],evidence:{similarity,shared_description_tokens:[]}});
        const h=make();
        const old=h.checkReaderSimilar(); const pOld=take();
        h.checkedAt=8;
        const duringRefresh={loading:h.readerHintsLoading,similar:h.readerSimilar};
        pOld.resolve({hygiene:{findings:[pair('mine','old',0.9)]}});
        await old;
        const afterOld={key:h.attentionHintsKey,similar:h.readerSimilar,loading:h.readerHintsLoading,error:h.readerHintsError};
        const fresh=h.checkReaderSimilar(); const pFresh=take();
        pFresh.resolve({hygiene:{findings:[pair('mine','new',0.2)]}});
        await fresh;
        const freshAfter={rows:h.readerSimilar.rows.map(row=>row.name),key:h.attentionHintsKey,loading:h.readerHintsLoading};
        const g=make();
        const slow=g.loadAttentionHints('7'); const pSlow=take();
        g.checkedAt=8;
        const fast=g.checkReaderSimilar(); const pFast=take();
        pFast.resolve({hygiene:{findings:[pair('mine','winner',0.7)]}});
        await fast;
        pSlow.reject(new Error('stale failure'));
        await slow;
        const ordered={rows:g.readerSimilar.rows.map(row=>row.name),key:g.attentionHintsKey,error:g.readerHintsError,loading:g.readerHintsLoading};
        const c=make();
        const closed=c.checkReaderSimilar(); const pClosed=take();
        c.route={page:'skills'};
        pClosed.resolve({hygiene:{findings:[pair('mine','gone',0.5)]}});
        await closed;
        const afterClose={key:c.attentionHintsKey,loading:c.readerHintsLoading,error:c.readerHintsError};
        c.route={page:'skill',name:'mine',screen:''};
        const reopened={similar:c.readerSimilar,loading:c.readerHintsLoading,error:c.readerHintsError};
        const d=make();
        const first=d.loadAttentionHints('7'); const pFirst=take();
        const second=d.loadAttentionHints('7'); const pSecond=take();
        pSecond.resolve({hygiene:{findings:[pair('mine','second',0.8)]}});
        await second;
        pFirst.resolve({hygiene:{findings:[pair('mine','first',0.1)]}});
        await first;
        const sameVersion={rows:d.readerSimilar.rows.map(row=>row.name),key:d.attentionHintsKey,loading:d.readerHintsLoading};
        return {duringRefresh,afterOld,freshAfter,ordered,afterClose,reopened,sameVersion};""")
        self.assertEqual(out["duringRefresh"], {"loading": False, "similar": None})
        self.assertEqual(out["afterOld"], {"key": "", "similar": None, "loading": False, "error": False})
        self.assertEqual(out["freshAfter"], {"rows": ["new"], "key": "8", "loading": False})
        self.assertEqual(out["ordered"], {"rows": ["winner"], "key": "8", "error": False, "loading": False})
        self.assertEqual(out["afterClose"], {"key": "", "loading": False, "error": False})
        self.assertEqual(out["reopened"], {"similar": None, "loading": False, "error": False})
        self.assertEqual(out["sameVersion"], {"rows": ["second"], "key": "7", "loading": False})

    def test_reader_hints_surface_failure_and_retry(self):
        out = self._app_with_stub("return ctx.next(url);", r"""
        const C=ctx.options.computed,M=ctx.options.methods,pending=[];
        ctx.next=url=>new Promise((resolve,reject)=>pending.push({url,resolve,reject}));
        const take=()=>pending[pending.length-1];
        const h=Object.assign(ctx.options.data(),{route:{page:'skill',name:'mine',screen:''},checkedAt:7});
        for(const key of ['attentionHintsWantedKey','readerHintKey','readerHintReport','readerHintsLoading','readerHintsError','readerSimilar'])
          Object.defineProperty(h,key,{get:()=>C[key].call(h),configurable:true});
        for(const key of ['loadAttentionHints','checkReaderSimilar']) h[key]=M[key].bind(h);
        const first=h.checkReaderSimilar(); const pFirst=take();
        pFirst.reject(new Error('doctor unavailable'));
        await first;
        const failed={similar:h.readerSimilar,error:h.readerHintsError,loading:h.readerHintsLoading,key:h.attentionHintsKey,calls:calls.slice()};
        const retry=h.checkReaderSimilar(); const pRetry=take();
        const retrying={error:h.readerHintsError,loading:h.readerHintsLoading};
        pRetry.resolve({});
        await retry;
        const emptyEnvelope={similar:h.readerSimilar,error:h.readerHintsError,loading:h.readerHintsLoading,key:h.attentionHintsKey};
        const third=h.checkReaderSimilar(); const pThird=take();
        pThird.resolve({hygiene:{findings:[],degraded:[]}});
        await third;
        const loaded={rows:h.readerSimilar.rows.length,error:h.readerHintsError,loading:h.readerHintsLoading,calls:calls.length};
        h.checkReaderSimilar();
        return {failed,retrying,emptyEnvelope,loaded,afterCache:calls.length};""")
        self.assertEqual(out["failed"], {"similar": None, "error": True, "loading": False, "key": "7",
                                         "calls": ["/api/doctor?scope=all&hygiene=1&hints=1"]})
        self.assertEqual(out["retrying"], {"error": False, "loading": True})
        self.assertEqual(out["emptyEnvelope"], {"similar": None, "error": True, "loading": False, "key": "7"})
        self.assertEqual(out["loaded"], {"rows": 0, "error": False, "loading": False, "calls": 3})
        self.assertEqual(out["afterCache"], 3)

    def test_small_library_reader_hints_load_on_arrival_without_flashing_or_duplicates(self):
        out = self._app_with_stub("return ctx.next(url);", r"""
        const C=ctx.options.computed,M=ctx.options.methods,W=ctx.options.watch,pending=[];
        ctx.next=url=>new Promise((resolve,reject)=>pending.push({url,resolve,reject}));
        const take=()=>pending[pending.length-1];
        const keys=['attentionHintsWantedKey','readerHintKey','readerHintsLarge','readerHintsAutoKey','readerHintReport','readerHintsLoading','readerHintsError','readerSimilar'];
        const make=(over={})=>{
          const h=Object.assign(ctx.options.data(),{route:{page:'skill',name:'mine',screen:''},checkedAt:7,shelfSkills:Array(50)},over);
          for(const key of keys) Object.defineProperty(h,key,{get:()=>C[key].call(h),configurable:true});
          for(const key of ['loadAttentionHints','checkReaderSimilar']) h[key]=M[key].bind(h);
          return h;
        };
        const pair=(a,b,similarity)=>({category:'near-duplicate',instances:[{name:a},{name:b}],evidence:{similarity,shared_description_tokens:[]}});
        const h=make();
        const autoKey={small:h.readerHintsAutoKey,atLimit:make({shelfSkills:Array(1000)}).readerHintsAutoKey,
          large:make({shelfSkills:Array(1001)}).readerHintsAutoKey,offPage:make({route:{page:'skills'}}).readerHintsAutoKey};
        const before={loading:h.readerHintsLoading,similar:h.readerSimilar,calls:calls.slice()};
        W.readerHintsAutoKey.call(h);
        const firstFrame={loading:h.readerHintsLoading,similar:h.readerSimilar,error:h.readerHintsError,calls:calls.slice()};
        const pStart=take();
        M.checkReaderSimilar.call(h);
        W.readerHintsAutoKey.call(h);
        const duplicateCalls=calls.slice();
        h.route={page:'skill',name:'other',screen:''};
        const switchedKey=h.readerHintsAutoKey;
        M.checkReaderSimilar.call(h);
        const switchCalls=calls.slice();
        pStart.resolve({hygiene:{findings:[pair('mine','other',0.7)],degraded:[]}});
        await new Promise(resolve=>setImmediate(resolve));
        const loaded={loading:h.readerHintsLoading,error:h.readerHintsError,rows:h.readerSimilar.rows.map(row=>row.name),calls:calls.length};
        return {autoKey,before,firstFrame,duplicateCalls,switchedKey,switchCalls,loaded};""")
        self.assertEqual(out["autoKey"], {"small": "7", "atLimit": "7", "large": "", "offPage": ""})
        self.assertEqual(out["before"], {"loading": False, "similar": None, "calls": []})
        self.assertEqual(out["firstFrame"], {"loading": True, "similar": None, "error": False,
                                             "calls": ["/api/doctor?scope=all&hygiene=1&hints=1"]})
        self.assertEqual(len(out["duplicateCalls"]), 1)
        self.assertEqual(out["switchedKey"], "7")
        self.assertEqual(len(out["switchCalls"]), 1)
        self.assertEqual(out["loaded"], {"loading": False, "error": False, "rows": ["mine"], "calls": 1})

    def test_large_library_reader_hints_wait_for_the_button(self):
        out = self._app_with_stub("return ctx.next(url);", r"""
        const C=ctx.options.computed,M=ctx.options.methods,W=ctx.options.watch,pending=[];
        ctx.next=url=>new Promise((resolve,reject)=>pending.push({url,resolve,reject}));
        const take=()=>pending[pending.length-1];
        const keys=['attentionHintsWantedKey','readerHintKey','readerHintsLarge','readerHintsAutoKey','readerHintReport','readerHintsLoading','readerHintsError','readerSimilar'];
        const h=Object.assign(ctx.options.data(),{route:{page:'skill',name:'mine',screen:''},checkedAt:7,shelfSkills:Array(1001)});
        for(const key of keys) Object.defineProperty(h,key,{get:()=>C[key].call(h),configurable:true});
        for(const key of ['loadAttentionHints','checkReaderSimilar']) h[key]=M[key].bind(h);
        const autoKey=h.readerHintsAutoKey;
        W.readerHintsAutoKey.call(h);
        const idle={similar:h.readerSimilar,loading:h.readerHintsLoading,error:h.readerHintsError,large:h.readerHintsLarge,calls:calls.slice()};
        const started=h.checkReaderSimilar(); const p=take();
        const checking={loading:h.readerHintsLoading,large:h.readerHintsLarge,calls:calls.slice()};
        p.resolve({hygiene:{findings:[],degraded:[]}});
        await started;
        const loaded={similar:!!h.readerSimilar,rows:h.readerSimilar.rows.length,error:h.readerHintsError,loading:h.readerHintsLoading,calls:calls.length};
        h.checkReaderSimilar();
        return {autoKey,idle,checking,loaded,afterCache:calls.length};""")
        self.assertEqual(out["autoKey"], "")
        self.assertEqual(out["idle"], {"similar": None, "loading": False, "error": False, "large": True, "calls": []})
        self.assertEqual(out["checking"], {"loading": True, "large": True, "calls": ["/api/doctor?scope=all&hygiene=1&hints=1"]})
        self.assertEqual(out["loaded"], {"similar": True, "rows": 0, "error": False, "loading": False, "calls": 1})
        self.assertEqual(out["afterCache"], 1)

    def test_a_copy_without_a_body_is_not_an_empty_document(self):
        out = _node(HELPERS + """
        const strip=(r)=>{const c={...r};delete c.body;return c;};
        const full=M.build([rec('a','claude-code')],scopes).skills[0].copies[0];
        const lite=M.build([strip(rec('a','claude-code'))],scopes).skills[0].copies[0];
        const same=M.build([strip(rec('a','claude-code')),strip(rec('a','codex'))],scopes).skills[0].status.label;
        const diff=M.build([strip(rec('a','claude-code')),strip(rec('a','codex',{content_hash:'h2'}))],scopes).skills[0].status.label;
        return {full:{loaded:full.bodyLoaded,body:full.body},lite:{loaded:lite.bodyLoaded,body:lite.body,hash:lite.hash},same,diff};""")
        self.assertTrue(out["full"]["loaded"])
        self.assertEqual(out["full"]["body"], "b")
        self.assertFalse(out["lite"]["loaded"])
        self.assertEqual(out["lite"]["body"], "")
        self.assertEqual(out["lite"]["hash"], "h1")
        # Grouping stays keyed on content_hash, never on body presence.
        self.assertEqual(out["same"], "Working")
        self.assertEqual(out["diff"], "Copies differ")

    def test_one_request_serves_two_concurrent_callers_and_a_changed_hash_refetches(self):
        out = self._app_with_api("""
        const M=ctx.options.methods;
        const context=bodyContext(M,{});
        const copy={name:'a',scope:'codex',hash:'h1',body:'',bodyLoaded:false};
        await Promise.all([M.ensureBodies.call(context,[copy]),M.ensureBodies.call(context,[copy])]);
        const first={calls:calls.slice(),body:copy.body,loaded:copy.bodyLoaded,keyed:context.bodies[M.bodyKey.call(context,copy)]};
        copy.hash='h2';copy.bodyLoaded=false;
        await M.ensureBodies.call(context,[copy]);
        return {first,calls:calls.slice(),second:copy.body};""")
        self.assertEqual(len(out["first"]["calls"]), 1)
        self.assertIn("/api/skills/a?scope=codex", out["first"]["calls"][0])
        self.assertEqual(out["first"]["body"], "DOC 1")
        self.assertTrue(out["first"]["loaded"])
        self.assertEqual(out["first"]["keyed"], "DOC 1")
        self.assertEqual(len(out["calls"]), 2)  # a changed content_hash refetches
        self.assertEqual(out["second"], "DOC 2")

    def test_retry_reads_afresh_instead_of_joining_an_earlier_failing_read(self):
        """An explicit Retry must not wait on a read issued before it was pressed.

        Both settle orders are covered: the stale read failing after, and
        before, the retry has answered."""
        out = self._app_with_stub(
            "return new Promise((res,rej)=>{calls[calls.length-1]={url,fresh:!!(options&&options.fresh),res,rej};});",
            """
        const M=ctx.options.methods;
        const tick=()=>new Promise(r=>setTimeout(r,0));
        const run=async(staleFirst)=>{
          calls.length=0;
          const context=bodyContext(M,{});
          const copy={name:'a',scope:'codex',hash:'h1',body:'',bodyLoaded:false};
          const watcher=M.ensureBodies.call(context,[copy]);
          const retry=M.retryBodies.call(context,[copy]);
          const joined=M.ensureBodies.call(context,[copy]);
          const issued=calls.map(c=>({url:c.url,fresh:c.fresh}));
          let errorWhileRetrying=null;
          if(staleFirst){calls[0].rej(new Error('Fixture read unavailable'));await tick();
            errorWhileRetrying=M.bodyErrorOf.call(context,copy);}
          calls[1].res({name:'a',scope:'codex',body:'GOOD'});
          await retry;
          if(!staleFirst)calls[0].rej(new Error('Fixture read unavailable'));
          await Promise.all([watcher,joined]);
          return {issued,errorWhileRetrying,body:copy.body,loaded:copy.bodyLoaded,
            error:M.bodyErrorOf.call(context,copy),inflight:Object.keys(context.bodyInflight).length};
        };
        return {staleLast:await run(false),staleFirst:await run(true)};""")
        for order, result in out.items():
            with self.subTest(order=order):
                self.assertEqual([c["fresh"] for c in result["issued"]], [False, True])
                self.assertTrue(all("/api/skills/a?scope=codex" in c["url"] for c in result["issued"]))
                self.assertEqual(result["body"], "GOOD")
                self.assertTrue(result["loaded"])
                self.assertEqual(result["error"], "")
                self.assertEqual(result["inflight"], 0)
        self.assertEqual(out["staleFirst"]["errorWhileRetrying"], "")

    def _app_with_api(self, body: str):
        return _node(
            "let calls=[];"
            "ctx.window.SkillManagerDomain={...ctx.window.SkillManagerDomain,"
            "api:async(url)=>{calls.push(url);return {name:'a',scope:'codex',body:'DOC '+(calls.length)};}};"
            "ctx.Vue={createApp(options){ctx.options=options;return {component(){},mount(){}};},markRaw:x=>x};"
            f"loadSneck(ctx, {self.APP});"
            + BODY_CONTEXT_JS +
            f"return (async()=>{{{body}}})();")

    def _app_with_stub(self, api_js: str, body: str):
        """Run ``body`` against app.js whose ``api`` is the caller's stub."""
        return _node(
            "let calls=[];"
            "ctx.window.SkillManagerDomain={...ctx.window.SkillManagerDomain,"
            "api:async(url,options)=>{calls.push(url);" + api_js + "}};"
            "ctx.Vue={createApp(options){ctx.options=options;return {component(){},mount(){}};},markRaw:x=>x};"
            f"loadSneck(ctx, {self.APP});"
            + BODY_CONTEXT_JS +
            f"return (async()=>{{{body}}})();")

    def test_opening_the_editor_waits_for_the_document(self):
        out = self._app("""
        const M=ctx.options.methods;
        const strip=(r)=>{const c={...r};delete c.body;return c;};
        const copy=Object.assign(strip({name:'a',scope:'codex',description:'d',content_hash:'h1',tokens:5,
          record:{category:'c',version:'',license:'',compatibility:'',allowed_tools:''}}),{body:'# Body\\n',bodyLoaded:false});
        const skill={name:'a',copies:[copy]};
        const editPlaces=new Map([['codex',{scope:'codex',copy,evidence:'original'}]]);
        const context=bodyContext(M,{skill,refCopy:copy,route:{page:'skill'},edit:null,readCopyPath:'',editPlaces,
          toast(){},$nextTick(){},
          ensureBodies:async function(cs){cs[0].body='# Body\\n';cs[0].bodyLoaded=true;this.bodies[this.bodyKey(cs[0])]='# Body\\n';}});
        await M.startEdit.call(context);
        return {body:context.edit&&context.edit.body,name:context.edit&&context.edit.name};""")
        self.assertEqual(out["name"], "a")  # never opens on an unloaded body
        self.assertEqual(out["body"], "# Body\n")

    def test_description_limit_counts_code_points_like_the_backend(self):
        # 600 emoji are 1,200 UTF-16 units but 600 characters; 1,025 is one over.
        out = self._app("""
        const C=ctx.options.computed, emoji=n=>'\\u{1F600}'.repeat(n);
        const form=desc=>({dialog:{form:{name:'',desc,scope:'codex'}},m:null});
        const edit=desc=>({edit:{desc}});
        return {max:M.MAX_DESCRIPTION,
          dialogOk:C.formErrors.call(form(emoji(600))).desc||'',dialogOver:C.formErrors.call(form(emoji(1025))).desc||'',
          editOk:C.editError.call(edit(emoji(600))),editOver:C.editError.call(edit(emoji(1025))),
          counted:C.descCount.call(edit(emoji(600))),shown:C.descMax()};""")
        self.assertEqual((out["dialogOk"], out["editOk"]), ("", ""))
        self.assertIn("1024", out["dialogOver"])
        self.assertIn("1024", out["editOver"])
        self.assertEqual(out["max"], 1024)
        self.assertEqual((out["counted"], out["shown"]), (600, 1024))

    def test_navigating_away_during_the_fetch_does_not_open_the_editor(self):
        out = self._app("""
        const M=ctx.options.methods;
        const copy={name:'a',scope:'codex',hash:'h1',body:'',bodyLoaded:false,description:'d',record:{}};
        const skill={name:'a',copies:[copy]};
        const context=bodyContext(M,{skill,refCopy:copy,route:{page:'skill'},edit:null,readCopyPath:'',
          toast(){},$nextTick(){},
          ensureBodies:async function(){this.skill={name:'b',copies:[]};this.route={page:'skills'};}});
        await M.startEdit.call(context);
        return context.edit;""")
        self.assertIsNone(out)

    def test_editor_does_not_open_when_the_document_cannot_be_read(self):
        out = self._app("""
        const M=ctx.options.methods;
        const copy={name:'a',scope:'codex',hash:'h1',body:'',bodyLoaded:false,description:'d',record:{}};
        const skill={name:'a',copies:[copy]};
        let toastText='';
        const context=bodyContext(M,{skill,refCopy:copy,route:{page:'skill'},edit:null,readCopyPath:'',
          toast(t){toastText=t;},$nextTick(){},
          ensureBodies:async function(){this.bodyErrors[this.bodyKey(copy)]='The document could not be read.';}});
        await M.startEdit.call(context);
        return {edit:context.edit,toast:toastText};""")
        self.assertIsNone(out["edit"])
        self.assertIn("could not be read", out["toast"])

    def test_partial_editor_additions_leave_the_source_available_for_retry(self):
        out = self._app_with_stub(
            "if(url==='/api/sync'){const request=JSON.parse(options.body);"
            "if(request.from_scope!=='claude-code'||request.edit.expected.content_hash!=='h1'||"
            "request.edit.destinations.codex!=='/physical/codex'||"
            "request.edit.destinations.opencode!=='/h/.config/opencode/skills'||"
            "request.edit.body!=='Edited'||request.to_scopes.join()!=='codex,opencode')throw Error('wrong sync');"
            "return {synced:['codex'],skipped:[{scope:'opencode',reason:'occupied'}],"
            "installed:{codex:{path:'/p/codex/a',tree_hash:'whole-folder'}}};}"
            "if(url==='/api/skills/a?scope=codex'&&options?.method==='DELETE'&&"
            "JSON.parse(options.body).expected.tree_hash==='whole-folder')return {};"
            "throw Error('unexpected request '+url);", HELPERS + """
        const methods=ctx.options.methods, observed=scopes.map(scope=>({...scope,availability:'writable'}));
        observed[1].physical_root='/physical/codex';
        const model=M.build([rec('a','claude-code')],observed), skill=model.skills[0], copy=skill.copies[0];
        let undo, message;
        const context=bodyContext(methods,{m:model,skill,scopes:observed,editTargets:[copy],homeTail:path=>path,
          editError:'',editDirty:true,agentOf:id=>model.agent(id),busy:false,refresh:async()=>{},
          checkEditTarget:async()=>{},toast(text,options){message=text;undo=options.undo;}});
        for(const name of ['editPlaceChanged','editFields','saveNewEditCopies','reportEditResult'])context[name]=methods[name];
        context.editPlaces=ctx.options.computed.editPlaces.call(context);
        const places=[...context.editPlaces.values()];
        const draft={name:'a',copy,desc:'d',baseDesc:'d',body:'Edited',baseBody:'b',metadata:{},baseMetadata:{},places,
          targets:places.map(({scope})=>scope),initialTargets:Object.fromEntries(places.map(({scope,evidence})=>[scope,evidence]))};
        context.edit=draft;
        context.editTargetChanged=ctx.options.computed.editTargetChanged.call(context);
        await methods.saveEdit.call(context);
        await undo();
        return {calls,targets:draft.targets,body:context.edit.body,message,busy:context.busy};""")
        self.assertEqual(out["calls"], ["/api/sync", "/api/skills/a?scope=codex"])
        self.assertEqual(out["targets"], ["claude-code", "opencode"])
        self.assertEqual(out["body"], "Edited")
        self.assertIn("saved to 1 place", out["message"])
        self.assertIn("OpenCode", out["message"])
        self.assertFalse(out["busy"])

    def test_a_linked_copy_is_explained_instead_of_loading_forever(self):
        # A copy this tool refuses to follow is never requested, so waiting for
        # its body would keep "Loading document…" on screen forever.
        out = self._app_with_stub(
            "throw new Error('a linked copy must not be requested: '+url);", """
        const M=ctx.options.methods;
        const copy={name:'a',scope:'codex',state:'link',kind:'linked',hash:'',path:'/p/codex/a',
          body:'',bodyLoaded:false,description:'d',record:{addressable:true}};
        const base=bodyContext(M,{skill:{name:'a',copies:[copy]},refCopy:copy,m:null,editable:true});
        const pending=ctx.options.computed.docPending.call(base);
        const why=ctx.options.computed.docWhy.call(base);
        const context=bodyContext(M,{skill:base.skill,refCopy:copy,m:null,editable:true,docWhy:why});
        const canEdit=ctx.options.computed.canEdit.call(context);
        const editWhy=ctx.options.computed.editWhy.call(context);
        await M.ensureBodies.call(context,[copy]);
        return {pending,why,canEdit,editWhy,calls,loaded:copy.bodyLoaded,body:copy.body};""")
        self.assertFalse(out["pending"])
        self.assertEqual(out["why"]["title"], "Linked outside its folder")
        self.assertIn("does not follow", out["why"]["text"])
        self.assertFalse(out["canEdit"])
        self.assertIn("Linked outside its folder", out["editWhy"])
        self.assertEqual(out["calls"], [])
        self.assertFalse(out["loaded"])
        self.assertEqual(out["body"], "")

    def test_an_unaddressable_copy_is_explained_instead_of_loading_forever(self):
        out = self._app_with_stub(
            "throw new Error('an unaddressable copy must not be requested: '+url);", """
        const M=ctx.options.methods;
        const copy={name:'Bad Name',scope:'codex',state:'broken',kind:'unaddressable',hash:'',
          path:'/p/codex/Bad Name',body:'',bodyLoaded:false,description:'d',record:{addressable:false}};
        const context=bodyContext(M,{skill:{name:'Bad Name',copies:[copy]},refCopy:copy,m:null,editable:false});
        const pending=ctx.options.computed.docPending.call(context);
        const why=ctx.options.computed.docWhy.call(context);
        await M.ensureBodies.call(context,[copy]);
        return {pending,why,calls,loaded:copy.bodyLoaded,canEdit:ctx.options.computed.canEdit.call(context)};""")
        self.assertFalse(out["pending"])
        self.assertEqual(out["why"]["title"], "Unusual folder name")
        self.assertFalse(out["canEdit"])
        self.assertEqual(out["calls"], [])
        self.assertFalse(out["loaded"])

    def test_a_readable_copy_still_waits_for_its_document(self):
        out = self._app("""
        const M=ctx.options.methods;
        const copy={name:'a',scope:'codex',hash:'h1',body:'',bodyLoaded:false,record:{}};
        const context=bodyContext(M,{skill:{name:'a',copies:[copy]},refCopy:copy,m:null});
        return {pending:ctx.options.computed.docPending.call(context),why:ctx.options.computed.docWhy.call(context)};""")
        self.assertTrue(out["pending"])
        self.assertIsNone(out["why"])

    def _duplicates(self, rows: str, records: str):
        return self._app_with_stub(rows, HELPERS + f"""
        const strip=(r)=>{{const c={{...r}};delete c.body;return c;}};
        const m=M.build(({records}).map(strip),scopes);
        const A=ctx.options.methods;
        const copies=m.skills[0].copies;
        const context=bodyContext(A,{{m}});
        await A.ensureBodies.call(context,copies);
        return {{calls,bodies:Object.fromEntries(copies.map(c=>[c.path,c.body])),
          loaded:Object.fromEntries(copies.map(c=>[c.path,c.bodyLoaded])),
          errors:Object.fromEntries(copies.map(c=>[c.path,context.bodyErrors[A.bodyKey(c)]||'']))}};""")

    def test_two_copies_of_one_name_in_one_scope_read_their_own_bodies(self):
        # The list route is name-addressed, so a name read would serve one
        # document to both copies and a diff would compare a body with itself.
        out = self._duplicates(
            "if(url.indexOf('/api/skills?')===0)return ["
            "{name:'a',scope:'opencode',physical_path:'/p/one/a',body:'ONE'},"
            "{name:'a',scope:'opencode',physical_path:'/p/two/a',body:'TWO'}];"
            "throw new Error('unexpected '+url);",
            "[rec('a','opencode',{content_hash:'h1',physical_path:'/p/one/a',path:'/p/one/a'}),"
            "rec('a','opencode',{content_hash:'h2',physical_path:'/p/two/a',path:'/p/two/a'})]")
        self.assertEqual(len(out["calls"]), 1)
        self.assertIn("/api/skills?scope=opencode&q=a", out["calls"][0])
        self.assertEqual(out["bodies"], {"/p/one/a": "ONE", "/p/two/a": "TWO"})
        self.assertEqual(out["loaded"], {"/p/one/a": True, "/p/two/a": True})
        self.assertEqual(out["errors"], {"/p/one/a": "", "/p/two/a": ""})

    def test_an_unmatched_duplicate_copy_keeps_an_error_instead_of_a_guess(self):
        out = self._duplicates(
            "if(url.indexOf('/api/skills?')===0)return ["
            "{name:'a',scope:'opencode',physical_path:'/p/one/a',body:'ONE'}];"
            "throw new Error('unexpected '+url);",
            "[rec('a','opencode',{content_hash:'h1',physical_path:'/p/one/a',path:'/p/one/a'}),"
            "rec('a','opencode',{content_hash:'h2',physical_path:'/p/two/a',path:'/p/two/a'})]")
        self.assertEqual(out["bodies"], {"/p/one/a": "ONE", "/p/two/a": ""})
        self.assertEqual(out["loaded"], {"/p/one/a": True, "/p/two/a": False})
        self.assertEqual(out["errors"]["/p/one/a"], "")
        self.assertIn("could not be matched to a single document", out["errors"]["/p/two/a"])

    def test_a_unique_copy_keeps_the_name_addressed_read(self):
        out = self._duplicates(
            "if(url.indexOf('/api/skills?')===0)return ["
            "{name:'a',scope:'opencode',physical_path:'/p/one/a',body:'ONE'},"
            "{name:'a',scope:'opencode',physical_path:'/p/two/a',body:'TWO'}];"
            "if(url.indexOf('/api/skills/a?scope=codex')===0)return {name:'a',scope:'codex',body:'CX'};"
            "throw new Error('unexpected '+url);",
            "[rec('a','opencode',{content_hash:'h1',physical_path:'/p/one/a',path:'/p/one/a'}),"
            "rec('a','opencode',{content_hash:'h2',physical_path:'/p/two/a',path:'/p/two/a'}),"
            "rec('a','codex',{content_hash:'h3',physical_path:'/p/codex/a',path:'/p/codex/a'})]")
        self.assertEqual(len([u for u in out["calls"] if u.startswith("/api/skills?")]), 1)
        self.assertIn("/api/skills/a?scope=codex", out["calls"])
        self.assertEqual(out["bodies"], {"/p/one/a": "ONE", "/p/two/a": "TWO", "/p/codex/a": "CX"})

    def test_the_editor_survives_an_equal_named_refresh_but_not_a_different_skill(self):
        # A periodic re-read replaces `skill` with a new object for the same
        # name; comparing objects would silently drop the editor.
        out = self._app("""
        const M=ctx.options.methods;
        const run=async(nextSkill)=>{
          const copy={name:'a',scope:'codex',hash:'h1',body:'',bodyLoaded:false,description:'d',record:{}};
          const context=bodyContext(M,{skill:{name:'a',copies:[copy]},refCopy:copy,route:{page:'skill'},edit:null,
            readCopyPath:'',editPlaces:new Map([['codex',{scope:'codex',copy,evidence:'original'}]]),toast(){},$nextTick(){},
            ensureBodies:async function(cs){cs[0].body='# Body\\n';cs[0].bodyLoaded=true;this.skill=nextSkill();}});
          await M.startEdit.call(context);
          return {name:context.edit&&context.edit.name,body:context.edit&&context.edit.body};
        };
        return {same:await run(()=>({name:'a',copies:[]})),other:await run(()=>({name:'b',copies:[]}))};""")
        self.assertEqual(out["same"]["name"], "a")
        self.assertEqual(out["same"]["body"], "# Body\n")
        self.assertIsNone(out["other"]["name"])

    def test_lazy_body_arrival_updates_reactive_reader_accessors(self):
        out = _node(
            "vm.runInContext(fs.readFileSync('sneck/webui/static/vendor/vue.global.prod.js','utf8'),ctx);"
            "ctx.Vue={...ctx.Vue,createApp(options){ctx.options=options;return {component(){},mount(){}};}};"
            f"loadSneck(ctx, {self.APP});" + BODY_CONTEXT_JS + """
            const methods=ctx.options.methods;
            const copy={name:'a',scope:'codex',hash:'h1',bodyLoaded:false};
            const context=bodyContext(methods,{bodies:ctx.Vue.reactive({})});
            const key=context.bodyKey(copy);
            const route=ctx.Vue.reactive({name:'a'});
            const ready=ctx.Vue.computed(()=>(route.name,context.bodyReady(copy)));
            const body=ctx.Vue.computed(()=>(route.name,context.bodyOf(copy)));
            const before={ready:ready.value,body:body.value};
            context.bodies[key]='';
            const empty={ready:ready.value,body:body.value};
            context.bodies[key]='Loaded document';
            return {before,empty,loaded:{ready:ready.value,body:body.value}};
            """)
        self.assertEqual(out, {
            "before": {"ready": False, "body": ""},
            "empty": {"ready": True, "body": ""},
            "loaded": {"ready": True, "body": "Loaded document"},
        })

    def test_a_dropped_backup_must_look_like_an_archive(self):
        out = self._app_with_api("""
        const M=ctx.options.methods;const c={importFile:null,importReject:'',clearImportReview:M.clearImportReview};
        const r={};
        M.pickImport.call(c,[{name:'notes.txt'}]);r.bad=[c.importFile,c.importReject];
        M.pickImport.call(c,[{name:'Backup.TAR.GZ'}]);r.good=[c.importFile&&c.importFile.name,c.importReject];
        M.pickImport.call(c,[]);r.none=[c.importFile,c.importReject];
        return r;""")
        self.assertIsNone(out["bad"][0])
        self.assertIn("not a backup file", out["bad"][1])
        self.assertEqual(out["good"], ["Backup.TAR.GZ", ""])  # case-insensitive
        self.assertEqual(out["none"], [None, ""])

    def test_startup_list_request_omits_document_bodies(self):
        out = self._app_with_stub("""
          if (url.startsWith('/api/skills?')) return [];
          if (url === '/api/scopes') return [];
          if (url.startsWith('/api/history')) return [];
          throw Error('Unexpected request: ' + url);
        """, """
          const m=ctx.options.methods;
          const context={refreshGen:0,route:{page:'skills'},m:null,records:[],diskChanges:[],
            friendly:m.friendly,loadTracking(){},loadTrash(){},loadCatalog(){},primeBodies(){},
            loadSkillHistory(){},loadReaderEvals(){},showRouteScreen(){}};
          const success=await m.refresh.call(context,{});
          return {calls,success,error:context.loadError};
        """)
        self.assertTrue(out['success'], out['error'])
        self.assertIn('/api/skills?scope=all&body=0&slim=1', out['calls'])

    def test_archive_receipt_keeps_server_details_and_blocks_file_changes_during_upload(self):
        out = self._app_with_stub("""
        if(url.includes('preview=1')) return {plan_id:'reviewed',entries:[{name:'good',action:'add',place:'library'}]};
        if(!url.includes('plan_id=reviewed')) throw new Error('A reviewed plan is required');
        return {imported:['good'], skipped:['failed: Recovery files retained at /fixture/backup'],
          skipped_full:['templates/existing.md'], restored_trash:['copy'],
          restored_templates:['one.md','two.md'], restored_catalog:true};""", """
        const methods=ctx.options.methods;
        const file={name:'receipt.tar.gz'};
        ctx.document={getElementById(){return null;}};
        const c={importFile:file,importFull:true,importForce:true,busy:false,
          archiveImportRequest:methods.archiveImportRequest,clearImportReview:methods.clearImportReview,
          refresh:async()=>{},friendly:message=>message};
        await methods.doImport.call(c);
        const callsBeforePreview=calls.length;
        await methods.previewImport.call(c);
        const ongoing=methods.doImport.call(c);
        methods.pickImport.call(c,[{name:'different.zip'}]);
        const unchanged=c.importFile===file;
        await methods.doImport.call(c);
        await ongoing;
        return {result:c.importResult, summary:ctx.window.SkillManagerDomain.archiveImportSummary(c.importResult),
          unchanged,busy:c.busy,file:c.importFile,announced:c.live,calls,callsBeforePreview};""")
        self.assertTrue(out["unchanged"])
        self.assertFalse(out["busy"])
        self.assertIsNone(out["file"])
        self.assertEqual(out["callsBeforePreview"], 0)
        self.assertEqual(out["calls"], ["/api/import?filename=receipt.tar.gz&force=1&full=1&preview=1",
                                       "/api/import?filename=receipt.tar.gz&force=1&full=1&plan_id=reviewed"])
        self.assertEqual(out["summary"], "1 skill imported. Restored 1 trash entry, 2 templates, catalog metadata. 2 skipped.")
        self.assertEqual(out["announced"], out["summary"])
        self.assertEqual(out["result"]["skipped"], ["failed: Recovery files retained at /fixture/backup"])


@unittest.skipUnless(NODE, "node is required")
class TransportTests(unittest.TestCase):
    """Mutating requests declare JSON; forms and files keep their own type."""

    def test_content_type_is_added_only_where_it_belongs(self):
        out = _node("""
        const D = ctx.window.SkillManagerDomain; let seen;
        ctx.fetch = async (url, opts) => { seen = opts; return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({}) }; };
        const ct = async (o) => { await D.api("/x", o); return (seen.headers || {})["Content-Type"] || null; };
        return (async () => ({
          get: await ct({}),
          bodylessPost: await ct({ method: "POST" }),
          del: await ct({ method: "DELETE" }),
          kept: await ct({ method: "POST", headers: { "content-type": "text/x" } }),
          keptLower: (await D.api("/x", { method: "POST", headers: { "content-type": "text/x" } }), seen.headers["content-type"]),
          blob: await ct({ method: "PUT", body: new Blob(["x"]) }),
          form: await ct({ method: "POST", body: new FormData() }),
        }))();""")
        self.assertIsNone(out["get"])
        self.assertEqual(out["bodylessPost"], "application/json")
        self.assertEqual(out["del"], "application/json")
        self.assertIsNone(out["kept"])
        self.assertEqual(out["keptLower"], "text/x")
        self.assertIsNone(out["blob"])
        self.assertIsNone(out["form"])


class InterfaceSourceTests(unittest.TestCase):
    def setUp(self):
        self.html = (V2 / "index.html").read_text(encoding="utf-8")
        self.css = (V2 / "styles.css").read_text(encoding="utf-8")
        self.app = (V2 / "app.js").read_text(encoding="utf-8")

    def test_no_inline_script_and_no_external_resource(self):
        self.assertNotRegex(self.html, r"<script(?![^>]*\bsrc=)[^>]*>")
        # The one outside address is a link the user may follow, never a fetch.
        link = "https://microsoft.github.io/apm/reference/cli/audit/"
        sources = [(V2 / name).read_text(encoding="utf-8") for name in ("index.html", "tokens.css", "system.css", "layout.css", "tools.css", "styles.css")]
        sources += [path.read_text(encoding="utf-8").replace(f'href="{link}"', "") for path in V2.glob("*.js")]
        for text in sources:
            self.assertNotRegex(text, r"https?://(?!www\.w3\.org)", "no runtime fetch from another origin")

    def test_html_is_injected_only_from_the_escaped_renderer_or_constant_icons(self):
        scripts = "".join(path.read_text(encoding="utf-8") for path in V2.glob("*.js"))
        sites = re.findall(r'v-html="([^"]+)"', self.html + scripts)
        self.assertEqual(sorted(set(sites)), ["docHtml", "layout.icon", "path", "renderDoc(edit.body)", "themeIcon"])
        # layout.icon is the constant Lucide markup of the three starter layouts, never text from a skill
        starters = (V2 / "screen-new.js").read_text(encoding="utf-8")
        for markup in re.findall(r'icon: "((?:[^"\\]|\\.)*)"', starters):
            self.assertRegex(json.loads('"' + markup + '"'), r'^(?:<path d="[^"<>]*"/>|<rect [^<>]*/>|<circle [^<>]*/>)+$')

    def test_every_asset_it_references_exists(self):
        for src in re.findall(r'\s(?:src|href)="([^"#]+)"', self.html):
            if src.startswith(("/", "http", "#", "data:")):
                continue
            self.assertTrue((V2 / src).resolve().exists(), f"missing {src}")

    def test_dialog_declares_modal_accessibility(self):
        self.assertIn('<jf-sheet labelled-by="dlg-t"', self.html)
        self.assertIn('role="dialog" aria-modal="true"', (V2 / "ui-core.js").read_text(encoding="utf-8"))



class ServedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import os

        from sneck.store import Store
        from sneck.webapp import WebAppServer

        # Isolate HOME as well as the data root: scope-aware routes read the
        # real agent folders otherwise (see test_web_client_contracts).
        cls._old = {k: os.environ.get(k) for k in ("HOME", "SNECK_DATA")}
        cls.tmp = tempfile.TemporaryDirectory()
        os.environ["HOME"] = cls.tmp.name
        data = Path(cls.tmp.name) / "data"
        data.mkdir(mode=0o700)
        os.environ["SNECK_DATA"] = str(data)
        cls.store = Store()
        cls.store.init_db()
        cls.server = WebAppServer(cls.store, port=0)
        cls.port = cls.server.httpd.server_port
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        import os

        cls.server.shutdown()
        cls.thread.join(timeout=5)
        cls.server.httpd.server_close()
        cls.tmp.cleanup()
        for key, value in cls._old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def _get(self, path):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}")
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, r.headers.get("Content-Type", ""), r.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.headers.get("Content-Type", ""), exc.read()

    def test_body_zero_list_projection_keeps_identity_and_size_fields(self):
        import os

        # A global Store row never carries a body; an agent-scope row does, so
        # this uses a scope instance to prove the flag actually removes one.
        folder = Path(os.environ["HOME"]) / ".claude" / "skills" / "payload-instance"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "SKILL.md").write_text(
            "---\nname: payload-instance\ndescription: Prove the list projection.\n---\n\n# Body\n\nText.\n",
            encoding="utf-8")
        try:
            status, _, raw = self._get("/api/skills?scope=all&body=1")
            self.assertEqual(status, 200)
            full = next(r for r in json.loads(raw) if r.get("name") == "payload-instance")
            self.assertIn("body", full)
            status, _, raw = self._get("/api/skills?scope=all&body=0")
            self.assertEqual(status, 200)
            row = next(r for r in json.loads(raw) if r.get("name") == "payload-instance")
            self.assertNotIn("body", row)
            self.assertIn("content_hash", row)
            self.assertIn("tokens", row)
        finally:
            shutil.rmtree(folder.parent, ignore_errors=True)

    def test_slim_list_projection_drops_only_unread_fields(self):
        import os

        folder = Path(os.environ["HOME"]) / ".claude" / "skills" / "slim-instance"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "SKILL.md").write_text(
            "---\nname: slim-instance\ndescription: Prove the slim projection.\n"
            "version: 1.0.0\nlicense: MIT\n---\n\n# Body\n\nText.\n",
            encoding="utf-8")
        # The full default body-less agent row, pinned: slim must remove
        # exactly the unread subset and nothing else (added_at/updated_at
        # only occur on global rows and are pinned in test_webapp.py).
        default_keys = {
            "addressable", "category", "chars", "consumer", "content_hash",
            "decode_error", "description", "disabled", "discovery_recursive",
            "document_conflict", "document_missing", "effective_state",
            "encoding_error", "instance_state", "instance_states", "license",
            "malformed", "metadata_hash", "missing_required", "name",
            "native_state", "observed_at", "path", "physical_path",
            "physical_root", "provenance", "root_availability", "scope",
            "scope_label", "status", "tags", "tokens", "tokens_method",
            "tokens_pct", "version",
        }
        slim_omitted = {
            "provenance", "physical_root", "metadata_hash", "observed_at",
            "root_availability", "discovery_recursive", "tokens_method",
            "tokens_pct", "effective_state", "encoding_error",
            "document_conflict", "missing_required",
        }
        try:
            status, _, raw = self._get("/api/skills?scope=all&body=0")
            self.assertEqual(status, 200)
            default = next(r for r in json.loads(raw) if r.get("name") == "slim-instance")
            self.assertEqual(set(default), default_keys)
            self.assertEqual(set(default["native_state"]),
                             {"consumer", "effective_state", "partial", "reason", "sources"})

            status, _, raw_slim = self._get("/api/skills?scope=all&body=0&slim=1")
            self.assertEqual(status, 200)
            slim = next(r for r in json.loads(raw_slim) if r.get("name") == "slim-instance")
            self.assertEqual(set(slim), default_keys - slim_omitted)
            self.assertEqual(set(slim["native_state"]), {"consumer", "reason", "sources"})
            for key, value in slim.items():
                if key == "native_state":
                    for sub, subvalue in value.items():
                        self.assertEqual(subvalue, default["native_state"][sub], sub)
                else:
                    self.assertEqual(value, default[key], key)
            self.assertLess(len(raw_slim), len(raw))

            status, _, raw_full = self._get("/api/skills?scope=all&body=1&slim=1")
            self.assertEqual(status, 200)
            full = next(r for r in json.loads(raw_full) if r.get("name") == "slim-instance")
            self.assertIn("body", full)
            self.assertNotIn("provenance", full)
            self.assertNotIn("effective_state", full["native_state"])

            # A slim answer must not shrink the next default answer.
            status, _, raw_again = self._get("/api/skills?scope=all&body=0")
            again = next(r for r in json.loads(raw_again) if r.get("name") == "slim-instance")
            self.assertEqual(set(again), default_keys)

            for path in ("/api/skills?scope=all&slim=2",
                         "/api/skills?scope=all&slim=",
                         "/api/skills?scope=all&slim=1&slim=0"):
                status, _, raw_bad = self._get(path)
                self.assertEqual(status, 400, path)
                self.assertIn("slim", json.loads(raw_bad)["error"])
        finally:
            shutil.rmtree(folder.parent, ignore_errors=True)

    def test_the_interface_and_its_assets_are_served(self):
        status, ctype, page = self._get("/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", ctype)
        referenced = ["/" + ref for ref in re.findall(r'\s(?:src|href)="([^"#:]+\.\w+)"', page.decode("utf-8"))]
        self.assertIn("/compiled/app.js", referenced)
        kinds = {".js": "javascript", ".css": "text/css", ".svg": "image/svg+xml", ".woff2": "font/woff2",
                 ".ico": "image/x-icon", ".png": "image/png"}
        # /v2/... are asset links saved while the interface lived at /v2/.
        for path in (*referenced, "/logo.svg", "/static/fonts/IBMPlexSans-400-latin.woff2", "/v2/app.js"):
            with self.subTest(path=path):
                status, ctype, body = self._get(path)
                self.assertEqual(status, 200)
                self.assertIn(kinds[Path(path).suffix], ctype)
                self.assertTrue(body)

    def test_traversal_out_of_the_interface_directory_is_refused(self):
        for path in ("/../../pyproject.toml", "/%2e%2e/%2e%2e/pyproject.toml", "/..%2f..%2fpyproject.toml",
                     "/v2/../../pyproject.toml", "/v2/%2e%2e/%2e%2e/pyproject.toml", "/v2/..%2f..%2fpyproject.toml"):
            status, _, body = self._get(path)
            self.assertEqual(status, 404, path)
            self.assertNotIn(b"[project]", body)

    def test_a_path_component_too_long_for_the_filesystem_is_404(self):
        status, _, body = self._get("/" + "a" * 300)
        self.assertEqual(status, 404)
        self.assertEqual(b"not found", body)

    def test_entry_redirects_keep_queries_and_use_only_fixed_local_paths(self):
        import http.client

        # Retired addresses (the interface's old /v2/ home and the removed
        # classic interface) open the interface at /, keeping the query string;
        # browsers carry the #fragment route across the redirect.
        # 307, not 308: Python 3.10's urllib does not follow 308.
        for path, expected, status in (
                ("/index.html?x=1", "/?x=1", 307), ("/v2?x=1", "/?x=1", 307),
                ("/v2/?window=claude&x=1", "/?window=claude&x=1", 307), ("/v2/index.html", "/", 307),
                ("/classic?x=1", "/?x=1", 307), ("/classic/", "/", 307), ("/classic/index.html", "/", 307)):
            with self.subTest(path=path):
                connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
                try:
                    connection.request("GET", path)
                    response = connection.getresponse()
                    self.assertEqual(response.status, status)
                    self.assertEqual(response.getheader("Location"), expected)
                    self.assertNotIn("immutable", response.getheader("Cache-Control") or "")
                    self.assertEqual(response.read(), b"")
                finally:
                    connection.close()


if __name__ == "__main__":
    unittest.main()
