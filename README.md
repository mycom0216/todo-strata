# TODO Strata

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

- Needs only Python 3.8+ (no packages).
- Age comes from `git blame` (so authors are shown too). Outside a git repo it falls back to the file's modification time.
- Writes one self-contained HTML report and prints a text summary.
- Skips `.git`, `node_modules`, build folders, files over 1 MB, and its own earlier reports.

## License

MIT, see [LICENSE](LICENSE).

## Notes

- Only the uppercase markers are matched (plus `@todo` / `@fixme`), so the word "todo" in prose is ignored.
- A marker counts only inside a comment (after `#`, `//`, `/*`, `--`, `<!--`, or on a `*` continuation line). `'TODO'` in a string or regex is ignored. Python docstrings and `;`/`%` comment styles are not recognised.
- Tested on a small repo with back-dated commits (blame path) and on plain folders (mtime path).
