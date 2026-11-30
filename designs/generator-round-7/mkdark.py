"""Make the dark twin of a hand-written main-screen board (A01..A16, ATA-01..09)."""
import re, sys, os
def dark_name(n):
    if n.startswith('ATA-'): return 'ATD-' + n[4:]
    if n.startswith('TA-'): return 'TD-' + n[3:]
    m = re.match(r'A(\d\d-)', n)
    if m: return 'D' + n[1:]
    return n
def to_dark(html):
    html = re.sub(r'\b((?:ATA|TA)-[\w.-]+?\.dc\.html|A\d\d-[\w.-]+?\.dc\.html)', lambda m: dark_name(m.group(1)), html)
    html = html.replace('"dark":{"editor":"boolean","default":false}', '"dark":{"editor":"boolean","default":true}')
    html = html.replace('this.props.dark ?? false', 'this.props.dark ?? true')
    html = html.replace('"dark": {"editor": "boolean", "default": false}', '"dark": {"editor": "boolean", "default": true}')
    # static phone / state sheets carry the dark palette as a class
    m = re.search(r'<div class="(ph|st)" style=', html)
    if m and DARK_VARS not in html:
        k = m.group(1)
        html = re.sub(r'(<title>[^<]*)(</title>)', r'\1, dark\2', html, count=1)
        html = html.replace('</style>', '.%s.dark{%s}\n</style>' % (k, DARK_VARS), 1) if False else html
        html = html.replace(m.group(0), '<div class="%s dark" style=' % k, 1)
        html = _insert_dark_css(html, k)
    return html
DARK_VARS = '--bg:#121211;--surface:#1A1A19;--raise:#222220;--line:#2C2C2A;--line2:#242422;--ink:#EDEDEA;--ink2:#CFCFCA;--mute:#B0B0A9;--faint:#77776F;--faint-text:#9A9A93;--acc:#8CAEFF;--acc-ink:#0C1430;--acc-soft:#1C2540;--warn:#F2B866;--warn-mk:#F2A33C;--warn-soft:#241B10;--warn-line:#4A3517;--bad:#FF9C8F'
def _insert_dark_css(html, k):
    lines = html.split('\n')
    return '\n'.join(lines[:15] + ['.%s.dark{%s}' % (k, DARK_VARS)] + lines[15:])
def _unused():
    return html
if __name__ == '__main__':
    src, dst = sys.argv[1], sys.argv[2]
    for f in sys.argv[3:]:
        h = to_dark(open(os.path.join(src, f)).read())
        open(os.path.join(dst, dark_name(f)), 'w').write(h)
