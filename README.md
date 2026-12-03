# TODO Strata

[![tests](https://github.com/mycom0216/todo-strata/actions/workflows/test.yml/badge.svg?branch=master)](https://github.com/mycom0216/todo-strata/actions/workflows/test.yml)
[![release](https://img.shields.io/github/v/release/mycom0216/todo-strata)](https://github.com/mycom0216/todo-strata/releases/latest)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Turn the `TODO` / `FIXME` / `HACK` / `XXX` (and `@todo`) comments in a codebase into a
geological cross-section: the older a TODO, the deeper the layer.

| Layer | Age |
|---|---|
| Topsoil | up to 7 days |
| Subsoil | up to 30 days |
| Sediment | up to 180 days |
| Bedrock | up to 1 year |
| Fossil bed | older than 1 year |

## Usage

```
python todo_strata.py [path] [-o strata.html]
```

### Examples

Scan the current folder and write `strata.html`:

```
python todo_strata.py
```

Scan another project and choose the report name:

```
python todo_strata.py ~/code/my-app -o my-app.html
```

Print a machine-readable JSON report to stdout (no HTML is written unless you also pass `-o`):

```
python todo_strata.py ~/code/my-app --json > strata.json
```

The JSON has `root`, `total`, `median_age_days`, a `layers` summary and an `items` list
(oldest first) with `file`, `line`, `kind`, `text`, `author`, `age_days` and `layer`. The output is
pure ASCII (non-ASCII text is escaped as `\uXXXX`), so redirecting it never mangles the encoding.
For example, fail a CI job when more than 10 TODOs sit in the Fossil bed:

```
python todo_strata.py . --json | python -c "import json,sys; d=json.load(sys.stdin); sys.exit(d['layers'][-1]['count'] > 10)"
```

Then open the HTML file in any browser. Each layer lists its TODOs as cards with
`file:line`, age and author.

Example console output (illustrative):

```
42 TODOs -> my-app.html
  Topsoil    ##### 5
  Subsoil    ######## 8
  Sediment   ########## 10
  Bedrock    ####### 7
  Fossil bed ############ 12
```

The `demo/` folder holds a few sample files to try it on. Outside a git repo, ages come
from file modification times, so a fresh clone of `demo/` will show everything as Topsoil.
Run it on a real git project to see the layers spread out.

### Details

- Needs only Python 3.9+ (no packages). CI runs the tests on 3.9 to 3.13 and on Windows.
- Age comes from `git blame` (so authors are shown too). Outside a git repo it falls back to the file's modification time.
- Writes one self-contained HTML report and prints a text summary.
- Skips `.git`, `node_modules`, build folders, files over 1 MB, and its own earlier reports.

## License

MIT, see [LICENSE](LICENSE).

## Notes

- Only the uppercase markers are matched (plus `@todo` / `@fixme`), so the word "todo" in prose is ignored.
- A marker counts only inside a comment (after `#`, `//`, `/*`, `--`, `<!--`, or on a `*` continuation line). `'TODO'` in a string or regex is ignored. In Python files, a marker at the start of a line inside a module/class/function docstring also counts when written as `TODO:`, `TODO(name):` or `@todo` (prose like "TODO Strata finds..." does not). `;`/`%` comment styles are not recognised.
- Tested on a small repo with back-dated commits (blame path) and on plain folders (mtime path).
