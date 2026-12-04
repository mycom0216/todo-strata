import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import todo_strata as ts  # noqa: E402

DAY = 86400


def match(line):
    m = ts.PAT.search(line)
    return (m.group(1) or m.group(2)).upper() if m else None


class PatternTests(unittest.TestCase):
    def test_comments_match(self):
        cases = {
            '# TODO: python comment': 'TODO',
            'y = 1  # FIXME inline': 'FIXME',
            '// HACK: slash comment': 'HACK',
            '/* XXX block */': 'XXX',
            ' * @todo block continuation': 'TODO',
            'x = 1 -- XXX sql style': 'XXX',
            '<!-- TODO: html comment -->': 'TODO',
        }
        for line, kind in cases.items():
            with self.subTest(line=line):
                self.assertEqual(match(line), kind)

    def test_non_comments_are_ignored(self):
        for line in [
            "bad = ['TODO', 'placeholder']",
            "re.search(r'(?i)TODO|lorem', t)",
            'url = "http://example.com/TODO"',
            "const s = 'TODO in a string';",
            '# todo lowercase prose',
            'x = 1',
        ]:
            with self.subTest(line=line):
                self.assertIsNone(match(line))


class DocstringTests(unittest.TestCase):
    def markers(self, src):
        return [(i, k, t) for i, k, t in ts.find_markers(src.splitlines(), 'm.py')]

    def test_docstring_markers_are_found(self):
        src = (
            '"""Module doc.\n'
            '\n'
            'TODO: split this module\n'
            '"""\n'
            'class A:\n'
            '    """FIXME(kim): rename this class"""\n'
            '    def f(self):\n'
            "        '''\n"
            '        @todo handle errors\n'
            "        '''\n"
            'async def g():\n'
            '    """HACK: remove after migration"""\n'
        )
        self.assertEqual(self.markers(src), [
            (3, 'TODO', 'split this module'),
            (6, 'FIXME', 'rename this class'),
            (9, 'TODO', 'handle errors'),
            (12, 'HACK', 'remove after migration'),
        ])

    def test_prose_and_non_docstrings_are_ignored(self):
        src = (
            '"""TODO Strata turns comments into layers.\n'
            'There is no TODO: here mid-line, and no XXX either.\n'
            '"""\n'
            'x = """\n'
            'TODO: this is data, not a docstring\n'
            '"""\n'
            'def f():\n'
            '    s = "TODO: string"\n'
            '    return s\n'
        )
        self.assertEqual(self.markers(src), [])

    def test_comment_and_docstring_on_same_line_are_not_duplicated(self):
        src = 'def f():\n    """TODO: once"""  # TODO: twice\n'
        self.assertEqual(len(self.markers(src)), 1)

    def test_comment_like_text_inside_python_strings_is_ignored(self):
        src = 'label = "# TODO: label"\nblob = """\n# FIXME: data\n"""\n# TODO: real'
        self.assertEqual(self.markers(src), [(5, 'TODO', 'real')])

    def test_syntax_errors_fall_back_to_comments_only(self):
        src = 'def broken(:\n    # TODO: still found\n'
        self.assertEqual(self.markers(src), [(2, 'TODO', 'still found')])

    def test_docstrings_only_apply_to_python_files(self):
        lines = ['"""', 'TODO: not python', '"""']
        self.assertEqual(ts.find_markers(lines, 'a.js'), [])


class HelperTests(unittest.TestCase):
    def test_layer_boundaries(self):
        expected = [(0, 'Topsoil'), (7, 'Topsoil'), (8, 'Subsoil'), (30, 'Subsoil'),
                    (31, 'Sediment'), (180, 'Sediment'), (181, 'Bedrock'),
                    (365, 'Bedrock'), (366, 'Fossil bed'), (5000, 'Fossil bed')]
        for age, name in expected:
            with self.subTest(age=age):
                self.assertEqual(ts.layer_of(age)[0], name)

    def test_human(self):
        self.assertEqual(ts.human(0.5), 'today')
        self.assertEqual(ts.human(10), '10d')
        self.assertEqual(ts.human(200), '6mo')
        self.assertEqual(ts.human(365 * 3), '3.0y')


class ScanTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def write(self, name, text, age_days=None):
        p = os.path.join(self.dir, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf-8') as f:
            f.write(text)
        if age_days is not None:
            t = time.time() - age_days * DAY
            os.utime(p, (t, t))
        return p

    def test_mtime_fallback_outside_git(self):
        self.write('a.py', '# TODO: fresh\n', age_days=3)
        self.write('b.js', '// HACK: old\n', age_days=900)
        items = {i['kind']: i for i in ts.scan(self.dir)}
        self.assertEqual(ts.layer_of(items['TODO']['age'])[0], 'Topsoil')
        self.assertEqual(ts.layer_of(items['HACK']['age'])[0], 'Fossil bed')

    def test_skips_dirs_big_files_and_own_reports(self):
        self.write('node_modules/x.js', '// TODO: vendored\n')
        self.write('big.js', 'a' * (ts.MAX_BYTES + 1) + '\n// TODO: huge\n')
        self.write('report.html', '<!doctype html>\n<title>TODO Strata</title>\n<!-- TODO: self -->\n')
        self.write('ok.py', '# TODO: real\n')
        items = ts.scan(self.dir)
        self.assertEqual([i['text'] for i in items], ['real'])

    def test_html_comment_text_is_trimmed(self):
        self.write('p.html', '<!-- TODO: fix layout -->\n')
        self.assertEqual(ts.scan(self.dir)[0]['text'], 'fix layout')

    def test_render_escapes_html(self):
        self.write('a.py', '# TODO: <script>alert(1)</script>\n')
        out = ts.render(ts.scan(self.dir), self.dir)
        self.assertNotIn('<script>alert(1)</script>', out)
        self.assertIn('&lt;script&gt;', out)


class CliTests(unittest.TestCase):
    SCRIPT = os.path.join(os.path.dirname(__file__), '..', 'todo_strata.py')

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.src = os.path.join(self.dir, 'src')
        os.makedirs(self.src)
        self.write('a.py', '# TODO: 한글 설명\n', 3)
        self.write('b.js', '// HACK: old\n', 900)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def write(self, name, text, age_days):
        p = os.path.join(self.src, name)
        with open(p, 'w', encoding='utf-8') as f:
            f.write(text)
        t = time.time() - age_days * DAY
        os.utime(p, (t, t))

    def run_cli(self, *args):
        return subprocess.run([sys.executable, self.SCRIPT, *args], cwd=self.dir,
                              capture_output=True, check=True)

    def test_json_output(self):
        import json
        out = self.run_cli('src', '--json').stdout
        out.decode('ascii')  # must be pure ASCII so shell redirects cannot mangle it
        data = json.loads(out)
        self.assertEqual(data['total'], 2)
        self.assertEqual([i['kind'] for i in data['items']], ['HACK', 'TODO'])  # oldest first
        self.assertEqual(data['items'][0]['layer'], 'Fossil bed')
        self.assertEqual(data['items'][1]['text'], '한글 설명')
        self.assertEqual({l['name']: l['count'] for l in data['layers']},
                         {'Topsoil': 1, 'Subsoil': 0, 'Sediment': 0, 'Bedrock': 0, 'Fossil bed': 1})
        self.assertIsNone(data['layers'][-1]['max_age_days'])
        self.assertEqual(data['items'][0]['file'], 'b.js')
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'strata.html')))

    def test_json_with_out_also_writes_html(self):
        self.run_cli('src', '--json', '-o', 'r.html')
        self.assertTrue(os.path.exists(os.path.join(self.dir, 'r.html')))

    def test_json_empty_project(self):
        import json
        empty = os.path.join(self.dir, 'empty')
        os.makedirs(empty)
        data = json.loads(self.run_cli('empty', '--json').stdout)
        self.assertEqual((data['total'], data['median_age_days'], data['items']), (0, None, []))

    def test_invalid_scan_path_is_an_error_not_an_empty_report(self):
        for path in ('missing', os.path.join('src', 'a.py')):
            with self.subTest(path=path):
                result = subprocess.run([sys.executable, self.SCRIPT, path, '--json'],
                                        cwd=self.dir, capture_output=True)
                self.assertEqual(result.returncode, 2)
                self.assertFalse(result.stdout)
                self.assertIn(b'not a directory', result.stderr)

    def test_default_mode_unchanged(self):
        out = self.run_cli('src').stdout.decode()
        self.assertIn('2 TODOs -> strata.html', out)
        self.assertTrue(os.path.exists(os.path.join(self.dir, 'strata.html')))


@unittest.skipUnless(shutil.which('git'), 'git not installed')
class GitBlameTests(unittest.TestCase):
    def test_age_and_author_come_from_git_blame(self):
        d = tempfile.mkdtemp()
        try:
            def git(*args, date=None, name='Tester'):
                env = dict(os.environ)
                if date:
                    env['GIT_AUTHOR_DATE'] = env['GIT_COMMITTER_DATE'] = date
                subprocess.run(['git', '-c', f'user.name={name}', '-c', 'user.email=t@example.com',
                                '-c', 'core.autocrlf=false', *args],
                               cwd=d, env=env, check=True, capture_output=True)

            path = os.path.join(d, 'a.py')
            git('init', '-q')
            with open(path, 'w', newline='\n') as f:
                f.write('# TODO: ancient\nx = 1\n')
            git('add', '-A')
            git('commit', '-q', '-m', 'one', date='2020-01-10T10:00:00', name='Old')
            with open(path, 'a', newline='\n') as f:
                f.write('# FIXME: new\n')
            git('commit', '-q', '-am', 'two', name='New')

            items = {i['kind']: i for i in ts.scan(d)}
            self.assertEqual(items['TODO']['author'], 'Old')
            self.assertEqual(ts.layer_of(items['TODO']['age'])[0], 'Fossil bed')
            self.assertEqual(items['FIXME']['author'], 'New')
            self.assertEqual(ts.layer_of(items['FIXME']['age'])[0], 'Topsoil')
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
