#!/usr/bin/env python3
"""TODO Strata - turn the TODO/FIXME/HACK comments in a codebase into a geological cross-section.

Usage: python todo_strata.py [path] [-o strata.html] [--json]
Age comes from `git blame` when available, otherwise from file modification time.
No dependencies beyond Python 3.9+.
"""
import argparse, ast, html, io, json, os, re, statistics, subprocess, sys, time, tokenize

# A marker only counts when it sits inside a comment: after #, //, /*, --, <!--,
# or on a line that starts with * (block-comment continuation). This keeps strings
# such as ['TODO', 'placeholder'] or regexes that merely mention TODO from matching.
COMMENT = r'(?:#|(?<!:)//|/\*|--|<!--|^\s*\*)'
PAT = re.compile(COMMENT + r'.*?(?:\b(TODO|FIXME|HACK|XXX)\b|(?<=@)(todo|fixme)\b)[:\s(]*(.*)')
# Inside a Python docstring a marker counts when it starts a line (after optional opening
# quotes) and is written as "TODO:", "TODO(name):" or "@todo". Prose such as "TODO Strata
# finds..." or "this is no TODO" is ignored.
DOC_PAT = re.compile(r'^\s*(?:[rRuUbBfF]{0,2}(?:"""|\'\'\'))?\s*'
                     r'(?:(TODO|FIXME|HACK|XXX)(?:\([^)\n]*\))?:|@(todo|fixme)\b)\s*(.*)')
MAX_BYTES = 1_000_000  # skip huge/generated files
SKIP_DIRS = {'.git', 'node_modules', '.venv', 'venv', '__pycache__', 'dist', 'build', '.next'}
EXTS = {'.py', '.js', '.ts', '.tsx', '.jsx', '.java', '.kt', '.go', '.rs', '.c', '.h', '.cpp',
        '.cs', '.rb', '.php', '.swift', '.sh', '.ps1', '.sql', '.html', '.css', '.vue', '.md'}
DAY = 86400
# (name, max age in days, color, description)
LAYERS = [
    ('Topsoil', 7, '#8d6e4a', 'Fresh. Still in good intentions.'),
    ('Subsoil', 30, '#7a5c3c', 'A month old. Probably still meant.'),
    ('Sediment', 180, '#6a6d73', 'Compacting under newer code.'),
    ('Bedrock', 365, '#4e5560', 'Part of the landscape now.'),
    ('Fossil bed', 10**9, '#3b3347', 'Nobody remembers who wrote this, or why.'),
]


def git_times(path):
    """Return {lineno: (epoch, author)} for a file via git blame, or None."""
    try:
        out = subprocess.run(['git', 'blame', '--line-porcelain', '--', os.path.basename(path)],
                             cwd=os.path.dirname(path) or '.', capture_output=True, text=True,
                             encoding='utf-8', errors='replace', timeout=30)
    except Exception:
        return None
    if out.returncode != 0:
        return None
    res, cur, author, t = {}, 0, '?', 0
    for line in out.stdout.splitlines():
        m = re.match(r'^[0-9a-f]{40} \d+ (\d+)', line)
        if m:
            cur = int(m.group(1))
        elif line.startswith('author '):
            author = line[7:]
        elif line.startswith('author-time '):
            t = int(line[12:])
            res[cur] = (t, author)
    return res


def scan(root):
    found, now = [], time.time()
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if d not in SKIP_DIRS]
        for fn in fns:
            if os.path.splitext(fn)[1].lower() not in EXTS:
                continue
            p = os.path.join(dp, fn)
            try:
                if os.path.getsize(p) > MAX_BYTES:
                    continue
                with open(p, encoding='utf-8', errors='replace') as fh:
                    lines = fh.read().splitlines()
            except OSError:
                continue
            if lines and any('<title>TODO Strata</title>' in l for l in lines[:5]):
                continue  # one of our own reports
            hits = find_markers(lines, fn)
            if not hits:
                continue
            # 태그를 찾은 파일에만 Git 조회를 실행한다. 줄별 커밋 시간이 없는 항목에는 파일 수정 시간을 대신 사용하므로 모든 표시 날짜가 실제 태그 작성일이라는 뜻은 아니다.
            blame = git_times(p)
            mtime = os.path.getmtime(p)
            for i, kind, text in hits:
                t, who = blame.get(i, (mtime, '?')) if blame else (mtime, '(mtime)')
                found.append(dict(file=os.path.relpath(p, root), line=i, kind=kind, text=text,
                                  age=max(0, (now - t) / DAY), author=who))
    return found


def _clean(text):
    text = re.sub(r'\s*(-->|\*/|"""|\'\'\')\s*$', '', text).strip()
    return text or '(no description)'


def find_markers(lines, filename=''):
    """Return [(lineno, KIND, text)] for markers in comments, plus Python docstrings."""
    hits = {}
    is_py = filename.lower().endswith('.py')
    source = '\n'.join(lines) if is_py else ''
    if is_py:
        # 파이썬에서는 토크나이저로 문자열 속 주석 기호를 제외한다. docstring은 일반 주석과 의도가 달라 첫 문장에 위치한 문자열만 별도 분석한다.
        comments = python_comments(source)
    else:
        comments = enumerate(lines, 1)
    for i, comment in comments:
        m = PAT.search(comment)
        if m:
            hits[i] = ((m.group(1) or m.group(2)).upper(), _clean(m.group(3)))
    if is_py:
        for i, kind, text in docstring_markers(source, lines):
            # 같은 줄이 두 경로에서 잡히면 기존 주석 결과를 유지한다. 보고서에서 파일의 한 줄을 두 건으로 세지 않기 위한 병합이다.
            hits.setdefault(i, (kind, text))
    return [(i, k, t) for i, (k, t) in sorted(hits.items())]


# 파이썬 파일에서 단순히 글자를 검색하는 것과 주석 토큰을 찾아 보는 것은 다릅니다.
# 예를 들어 문자열 안에 주석 기호가 있어도 실제 주석은 아닙니다. 문서 문자열 처리는 별도 함수에서 읽으세요.
def python_comments(source):
    """Yield comment tokens, ignoring comment-like text inside Python string literals."""
    try:
        for tok in tokenize.generate_tokens(io.StringIO(source).readline):
            if tok.type == tokenize.COMMENT:
                yield tok.start[0], tok.string
    except (SyntaxError, tokenize.TokenError):
        # Keep comments parsed before an unterminated expression or indentation error.
        return


def docstring_markers(source, lines):
    """Markers that start a line inside a module/class/function docstring."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return []
    out = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        first = node.body[0] if node.body else None
        if not (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
                and isinstance(first.value.value, str)):
            continue
        for i in range(first.lineno, (first.end_lineno or first.lineno) + 1):
            m = DOC_PAT.match(lines[i - 1])
            if m:
                out.append((i, (m.group(1) or m.group(2)).upper(), _clean(m.group(3))))
    return out


def layer_of(age):
    for L in LAYERS:
        if age <= L[1]:
            return L


def human(days):
    if days < 1:
        return 'today'
    if days < 60:
        return f'{int(days)}d'
    if days < 730:
        return f'{int(days / 30)}mo'
    return f'{days / 365:.1f}y'


def render(items, root):
    items.sort(key=lambda x: x['age'])
    total = len(items) or 1
    med = statistics.median([i['age'] for i in items]) if items else 0
    oldest = items[-1] if items else None
    bands = []
    for name, mx, color, desc in LAYERS:
        grp = [i for i in items if layer_of(i['age'])[0] == name]
        height = 70 + 260 * len(grp) / total
        cards = ''.join(
            f'<div class="c"><b>{html.escape(i["kind"])}</b> {html.escape(i["text"])}'
            f'<small>{html.escape(i["file"])}:{i["line"]} &middot; {human(i["age"])} &middot; '
            f'{html.escape(i["author"])}</small></div>' for i in grp)
        bands.append(
            f'<section style="background:{color};min-height:{height:.0f}px">'
            f'<h2>{name} <span>{len(grp)} &middot; {100 * len(grp) // total}%</span></h2>'
            f'<p>{desc}</p><div class="g">{cards}</div></section>')
    obit = ''
    if oldest and oldest['age'] > 365:
        obit = (f'<p class="o">Oldest fossil: &ldquo;{html.escape(oldest["text"])}&rdquo; in '
                f'{html.escape(oldest["file"])}, laid down {human(oldest["age"])} ago.</p>')
    return f'''<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width">
<title>TODO Strata</title><style>
body{{margin:0;font:14px system-ui,sans-serif;background:#1c1a1f;color:#eee}}
header{{padding:24px 20px;text-align:center}} header h1{{margin:0 0 6px}}
.o{{font-style:italic;opacity:.8;margin:6px 0 0}} code{{word-break:break-all}}
section{{padding:16px 20px;border-top:3px solid #0006}} h2{{margin:0;font-size:18px}}
h2 span{{font-weight:400;opacity:.7;font-size:13px;margin-left:8px}} p{{margin:2px 0 10px;opacity:.75}}
.g{{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:8px}}
.c{{background:#0004;padding:8px 10px;border-radius:6px}} .c b{{color:#ffd479;margin-right:4px}}
.c small{{display:block;opacity:.6;margin-top:3px;font-size:11px}}
</style><header><h1>TODO Strata</h1>
<div>{len(items)} TODOs in <code>{html.escape(os.path.abspath(root))}</code> &middot; median age {human(med)}</div>{obit}</header>
{''.join(bands)}'''


def to_json(items, root):
    """Machine-readable report: summary per layer plus every item, oldest first."""
    items = sorted(items, key=lambda x: -x['age'])
    rows = [dict(file=i['file'].replace(os.sep, '/'), line=i['line'], kind=i['kind'],
                 text=i['text'], author=i['author'], age_days=round(i['age'], 1),
                 layer=layer_of(i['age'])[0]) for i in items]
    ages = [i['age'] for i in items]
    return dict(
        root=os.path.abspath(root),
        total=len(rows),
        median_age_days=round(statistics.median(ages), 1) if ages else None,
        layers=[dict(name=n, max_age_days=None if mx >= 10**9 else mx,
                     count=sum(1 for r in rows if r['layer'] == n))
                for n, mx, *_ in LAYERS],
        items=rows)


def main():
    ap = argparse.ArgumentParser(description='Render TODO/FIXME comments as geological layers.')
    ap.add_argument('path', nargs='?', default='.')
    ap.add_argument('-o', '--out', help='HTML report path (default: strata.html, or none with --json)')
    ap.add_argument('--json', action='store_true',
                    help='print a JSON report to stdout instead of the text summary')
    a = ap.parse_args()
    if not os.path.isdir(a.path):
        ap.error(f'not a directory: {a.path}')
    items = scan(a.path)
    if a.json:
        if a.out:
            with open(a.out, 'w', encoding='utf-8') as f:
                f.write(render(items, a.path))
        # ASCII-only output survives any shell redirect encoding (e.g. PowerShell 5.1 `>`)
        print(json.dumps(to_json(items, a.path), indent=2, ensure_ascii=True))
        return
    out = a.out or 'strata.html'
    with open(out, 'w', encoding='utf-8') as f:
        f.write(render(items, a.path))
    print(f'{len(items)} TODOs -> {out}')
    for name, *_ in LAYERS:
        n = sum(1 for i in items if layer_of(i['age'])[0] == name)
        print(f'  {name:<10} {"#" * n} {n}')


if __name__ == '__main__':
    sys.exit(main())
