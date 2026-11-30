import os, sys, subprocess, importlib
from html.parser import HTMLParser
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from common import to_dark

OUT = os.path.join(os.path.dirname(HERE), 'canvas', 'project')
os.makedirs(OUT, exist_ok=True)
mods = [m for m in sys.argv[1:]] or ['pages_add']
VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'source', 'track', 'wbr', 'path', 'circle', 'rect', 'line', 'polyline', 'polygon', 'ellipse'}


class Bal(HTMLParser):
    def __init__(s):
        super().__init__(); s.st = []; s.err = []
    def handle_starttag(s, t, a):
        if t not in VOID: s.st.append((t, s.getpos()))
    def handle_startendtag(s, t, a): pass
    def handle_endtag(s, t):
        if t in VOID: return
        if not s.st or s.st[-1][0] != t:
            s.err.append(f'close </{t}> at {s.getpos()} but open {s.st[-1] if s.st else None}'); return
        s.st.pop()


written = []
for mod in mods:
    m = importlib.import_module(mod)
    for (name, html, props) in m.PAGES:
        b = Bal(); b.feed(html[html.index('<x-dc>'):html.index('</x-dc>') + 7])
        if b.err or b.st:
            print(name, 'MARKUP', b.err[:3], b.st[-3:])
        outs = [(name, html)]
        if name.startswith('TA-'):
            outs.append(to_dark(name, html))
        for n, h in outs:
            open(os.path.join(OUT, n), 'w').write(h)
            written.append(n)
bad = 0
for n in written:
    if n.startswith('TD-'): continue
    r = subprocess.run(['node', os.path.join(HERE, 'check.js'), os.path.join(OUT, n)], capture_output=True, text=True)
    out = (r.stdout + r.stderr).strip()
    if r.returncode: bad += 1; print(out)
print(f'{len(written)} files written, {bad} with problems')
