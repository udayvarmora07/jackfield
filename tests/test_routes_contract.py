"""Behavior contracts for the shell router and shared command search."""
import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
from pathlib import Path
import re
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parent.parent


def run_js(body):
    script = r"""
const fs=require('fs'),vm=require('vm');
const ctx={window:{Sneck:{},SkillsV2Model:{toolIds:['install','settings'],toolItems:[]}}, URLSearchParams,
  location:{hash:''},history:{state:null,replaceState(_s,_t,href){ctx.location.hash=href}}};
vm.createContext(ctx);
for(const f of ['router.js','palette.js']) vm.runInContext(fs.readFileSync('sneck/webui/'+f,'utf8'),ctx);
const R=ctx.window.Sneck.router,P=ctx.window.Sneck.palette;
""" + body
    result = subprocess.run(['node', '-e', script], cwd=ROOT, text=True, capture_output=True, check=True)
    return json.loads(result.stdout)


@unittest.skipUnless(shutil.which('node'), 'node is required')
class ShellRouteTests(unittest.TestCase):
    def test_architecture_route_tables_match_the_router(self):
        spec = (ROOT / 'docs/redesign-build/04-frontend-architecture.md').read_text(encoding='utf-8')
        canonical, legacy = spec.split('## Routes\n', 1)[1].split('**[SPEC]** Legacy redirects', 1)

        def example(href):
            return href.replace('<name>', 'edit').replace('<tool-id>', 'install').replace('<id>', 'install')

        patterns = re.findall(r'^\| `(#/[^\x60]*)` \| ', canonical, re.M)
        canonical_hrefs = [example(href) for href in patterns]
        aliases = [[example(old), example(new)] for old, new in re.findall(
            r'^\| `(#/[^\x60]*)`(?:, [^|]+)? \| `(#/[^\x60]*)` \|', legacy.split('## State')[0], re.M)]
        result = run_js(f"""
const canonical={json.dumps(canonical_hrefs)}.map(href=>R.parseRoute(href));
const legacy={json.dumps(aliases)}.map(([old, expected])=>[R.parseRoute(old).href,expected]);
console.log(JSON.stringify({{canonical,legacy}}));""")
        self.assertGreaterEqual(len(canonical_hrefs), 11)
        self.assertGreaterEqual(len(aliases), 8)
        self.assertTrue(all(route['page'] != 'missing' for route in result['canonical']))
        self.assertEqual([route['href'] for route in result['canonical']], canonical_hrefs)
        for actual, expected in result['legacy']:
            self.assertEqual(actual, expected)

    def test_help_page_route_and_search_entry(self):
        result = run_js("""
const route=R.parseRoute('#/help');
const hit=P.search('help',[],x=>x,[],()=>true).flatMap(group=>group.items||[]).filter(item=>item.path==='#/help');
console.log(JSON.stringify({route,hit:hit.length}));""")
        self.assertEqual(result['route']['page'], 'help')
        self.assertEqual(result['route']['href'], '#/help')
        self.assertEqual(result['hit'], 1)

    def test_aliases_replace_and_preserve_query(self):
        rows = run_js("""
const cases=['','#/','#/home','#/map','#/inbox','#/recovery','#/tools','#/tools/settings',
 '#/tools/install','#/skill/a%20b/edit?view=file'];
const rows=cases.map(hash=>{ctx.location.hash=hash;const route=R.current();R.replace(route.href);return {route,hash:ctx.location.hash}});
console.log(JSON.stringify(rows));""")
        expected = ['#/skills', '#/skills', '#/skills', '#/skills', '#/attention', '#/trash', '#/advanced',
                    '#/settings', '#/advanced/install', '#/skills/a%20b/edit?view=file']
        self.assertEqual([r['hash'] for r in rows], expected)
        self.assertEqual(rows[-1]['route']['name'], 'a b')
        self.assertTrue(rows[-1]['route']['file'])

    def test_url_state_and_malformed_names(self):
        result = run_js("""
const hashes=['#/skills?view=agents&q=a+b&agent=codex&only=problems&sel=one',
 '#/skills?view=map','#/skills/%','#/skills/%2F','#/skills/%5c','#/skills/..',
 '#/skills/%00','#/skills/one/edit/extra','#/advanced/unknown'];
console.log(JSON.stringify(hashes.map(h=>R.parseRoute(h))));""")
        self.assertEqual({k: result[0][k] for k in ('page','search','agent','only','selected')},
                         {'page':'skills','search':'a b','agent':'codex','only':'problems','selected':'one'})
        self.assertEqual(result[0]['href'], '#/skills?q=a+b&agent=codex&only=problems&sel=one')
        self.assertIsNone(result[0]['view'])
        self.assertEqual(result[1]['page'], 'skills')
        self.assertEqual(result[1]['href'], '#/skills')
        self.assertTrue(all(route['page'] == 'missing' for route in result[2:]))
        retired = run_js("""
const views=['shelf','instances','agents','map','unknown'];
console.log(JSON.stringify(views.map(view=>R.parseRoute('#/skills?view='+view+'&q=a%20b'))));""")
        for route in retired:
            self.assertEqual(route['page'], 'skills')
            self.assertIsNone(route['view'])
            self.assertEqual(route['search'], 'a b')
            self.assertEqual(route['href'], '#/skills?q=a+b')

    def test_palette_search_respects_disabled_tools_and_encodes_names(self):
        result = run_js("""
const skills=[{name:'alpha beta',description:'Writer',category:'text',tools:[{scope:'codex'}]}];
const tools=[{id:'install',commandLabel:'Install a skill',name:'Install',text:'Add'},
{id:'hidden',commandLabel:'Hidden command',name:'Hidden',text:'Hidden'}];
const search=q=>P.search(q,skills,x=>x,tools,id=>id!=='hidden');
console.log(JSON.stringify({skill:search('alpha'),hidden:search('hidden'),install:search('install'),
 guess:P.closeName('alpah', [{name:'alpha',description:''}])}));""")
        self.assertEqual(result['skill'][0]['items'][0]['path'], '#/skills/alpha%20beta')
        self.assertEqual([group['title'] for group in result['skill']][1], 'Actions')
        self.assertEqual(result['skill'][1]['items'][0]['path'], '#/skills?q=alpha')
        self.assertEqual(result['hidden'], [])
        self.assertTrue(any(item['path'] == '#/advanced/install' for group in result['install'] for item in group['items']))
        self.assertEqual(result['guess']['name'], 'alpha')

    def test_palette_ranks_direct_matches_without_losing_agent_matches(self):
        result = run_js("""
const row=(name,description='',category='',scope='claude')=>
  ({name,description,category,tools:[{scope}]});
const skills=[...Array.from({length:6},(_,i)=>row('unrelated-'+i)),
  row('decode-helper','','','other'), row('description-hit','Code review','','other'),
  row('Code-first','','','other'), row('mixed','review'), row('category-hit','','code taxonomy','other')];
const search=q=>P.search(q,skills,id=>id==='claude'?'Claude Code':'Other',[],()=>true);
console.log(JSON.stringify({code:search('CODE'),mixed:search('code review'),
  category:search('taxonomy'),empty:search('')}));""")
        code = result['code'][0]['items']
        self.assertEqual([item['label'] for item in code[:5]],
                         ['Code-first', 'decode-helper', 'description-hit', 'unrelated-0', 'unrelated-1'])
        # "Show all" is an action, listed under Actions as on the search board.
        show_all = result['code'][1]['items'][0]
        self.assertEqual(result['code'][1]['title'], 'Actions')
        self.assertEqual(show_all['label'], 'Show all 11 matches in Skills')
        self.assertEqual(show_all['path'], '#/skills?q=CODE')
        mixed = result['mixed'][0]['items']
        self.assertEqual([item['label'] for item in mixed], ['description-hit', 'mixed'])
        self.assertEqual(result['mixed'][1]['items'][0]['label'], 'Show all 2 matches in Skills')
        self.assertEqual(result['category'][0]['items'][0]['label'], 'category-hit')
        self.assertEqual([item['label'] for item in result['empty'][0]['items']],
                         ['unrelated-0', 'unrelated-1', 'unrelated-2', 'unrelated-3', 'unrelated-4'])

