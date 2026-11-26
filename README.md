# autowork

A zero-dependency batch file automation CLI for macOS. One file, Python standard library only,
nothing to install.

**Design rule: no command touches a file until you pass `--apply`.** Every operation prints the
full plan first, so you can read exactly what is about to happen before it happens.

```bash
chmod +x autowork.py
./autowork.py --help
```

## Why this exists

A lot of real work is not interesting code, it is "rename these 400 photos", "merge three
spreadsheets and drop the duplicates", "compress this folder until it fits in a chat app". The
hard part is not writing the loop. The hard part is that one wrong flag destroys someone's files.

So every command runs in two phases:

1. **Preview** (default) - prints what would change, changes nothing.
2. **Apply** (`--apply`) - actually does it.

If you cannot read the preview and agree with every line, you do not run phase two.

## Commands

| Command | What it does |
| --- | --- |
| `rename` | Batch rename: regex replace, sequence prefixes (`001_`, `002_`), lowercase extensions, per-extension filtering |
| `dedupe` | Find duplicates **by content hash**, not by filename. Reports by default, optionally moves extras aside |
| `img` | Batch resize / convert / recompress using macOS `sips`. Never upscales |
| `csv` | Merge many CSVs, dedupe by key columns, drop empty rows, select or filter columns. Writes UTF-8-BOM so Chinese text opens cleanly in Excel |
| `organize` | Sort a folder into subfolders by extension or by month |
| `big` | Largest-file report, for when a disk is full |

## Examples

```bash
# Strip "(1)", "(2)" suffixes and lowercase every extension
./autowork.py rename ./photos -r --pattern ' \(\d+\)' --repl '' --lower-ext --apply

# Add 001_ 002_ prefixes, three-digit zero padding
./autowork.py rename ./scans -r --seq prefix --width 3 --join _ --apply

# Find duplicates by content across a whole tree (preview only)
./autowork.py dedupe ~/Downloads -r

# Compress to 1600px on the long edge, JPEG q85, output elsewhere, originals untouched
./autowork.py img ./photos --max 1600 --format jpeg --quality 85 --outdir ./out --apply

# Merge CSVs, dedupe on name+phone, drop empty rows
./autowork.py csv ./sheets --dedupe-key name,phone --drop-empty --out merged.csv --apply

# Sort a messy folder by file type
./autowork.py organize ~/Desktop --by ext --outdir ~/sorted --apply
```

## Safety model

- Destructive operations (`rename`, `organize`, `dedupe --move`) always preview first.
- `img` keeps originals unless you tell it otherwise; output goes to `--outdir` by default.
- Deduplication compares **content**, so two files with the same name but different content are
  never treated as duplicates.
- Nothing is deleted. Duplicates are moved to a folder you choose, and you empty it yourself.

## Scope

This does not touch video or PDF. Those need `ffmpeg` and `qpdf`, and pretending one script
handles them well would be a lie.

Tested on Python 3.12 / macOS (Apple silicon).

---

中文文档：[README.zh-CN.md](README.zh-CN.md)
