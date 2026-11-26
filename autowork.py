#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
autowork — 小型自动化交付工具包
纯标准库 + macOS 自带 sips，无需安装任何依赖。

子命令:
  rename    批量重命名（正则替换 / 加序号 / 扩展名规范化）
  dedupe    按内容找重复文件（可移动到回收目录）
  img       批量图片压缩 / 缩放 / 转格式
  csv       合并多个 CSV、去重、选列、过滤
  organize  按扩展名或修改月份归档
  big       列出最大文件（清理磁盘用）

设计原则: 所有会改动文件的命令默认 --dry-run 预览，确认后加 --apply 执行。
"""

import argparse
import csv
import hashlib
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

IMG_EXT = {".jpg", ".jpeg", ".png", ".heic", ".tif", ".tiff", ".bmp", ".gif", ".webp"}


def log(msg):
    print(msg, flush=True)


def iter_files(paths, exts=None, recursive=True):
    """展开文件列表，跳过隐藏文件和隐藏目录。"""
    for raw in paths:
        p = Path(raw).expanduser()
        if p.is_file():
            if exts is None or p.suffix.lower() in exts:
                yield p
        elif p.is_dir():
            it = p.rglob("*") if recursive else p.glob("*")
            for f in it:
                if not f.is_file():
                    continue
                rel_parts = f.relative_to(p).parts
                if any(part.startswith(".") for part in rel_parts):
                    continue
                if exts is None or f.suffix.lower() in exts:
                    yield f


def human(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.1f}{unit}" if unit != "B" else f"{int(n)}B"
        n /= 1024.0


def safe_target(target, taken):
    """避免重名覆盖：a.jpg -> a_1.jpg -> a_2.jpg"""
    if target not in taken and not target.exists():
        taken.add(target)
        return target
    stem, ext = target.stem, target.suffix
    i = 1
    while True:
        cand = target.with_name(f"{stem}_{i}{ext}")
        if cand not in taken and not cand.exists():
            taken.add(cand)
            return cand
        i += 1


# ---------------------------------------------------------------- rename
def cmd_rename(a):
    files = sorted(iter_files(a.paths, recursive=a.recursive))
    if a.exts:
        keep = {"." + e.strip(".").lower() for e in a.exts.split(",")}
        files = [f for f in files if f.suffix.lower() in keep]
    if not files:
        log("没有匹配的文件")
        return

    regex = re.compile(a.pattern) if a.pattern else None
    plan, taken = [], set()
    for i, f in enumerate(files):
        stem, ext = f.stem, f.suffix
        new = regex.sub(a.repl, stem) if regex else stem
        if a.seq == "prefix":
            new = f"{a.start + i:0{a.width}d}{a.join}{new}"
        elif a.seq == "suffix":
            new = f"{new}{a.join}{a.start + i:0{a.width}d}"
        if a.lower_ext:
            ext = ext.lower()
        if not new:
            log(f"跳过（结果为空名）: {f}")
            continue
        target = f.with_name(new + ext)
        if target == f:
            continue
        target = safe_target(target, taken)
        plan.append((f, target))

    if not plan:
        log("文件名无需变动")
        return
    for src, dst in plan:
        log(f"{src.name}  ->  {dst.name}")
    log(f"共 {len(plan)} 个文件")
    if not a.apply:
        log("\n[预览模式] 确认无误后加 --apply 执行")
        return
    for src, dst in plan:
        src.rename(dst)
    log("完成")


# ---------------------------------------------------------------- dedupe
def sha256(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            b = fh.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def cmd_dedupe(a):
    files = list(iter_files(a.paths, recursive=a.recursive))
    log(f"扫描 {len(files)} 个文件…")
    by_size = {}
    for f in files:
        try:
            by_size.setdefault(f.stat().st_size, []).append(f)
        except OSError:
            pass
    groups = []
    for size, group in by_size.items():
        if size == 0 or len(group) < 2:
            continue
        by_hash = {}
        for f in group:
            try:
                by_hash.setdefault(sha256(f), []).append(f)
            except OSError:
                pass
        for h, same in by_hash.items():
            if len(same) > 1:
                groups.append((size, sorted(same)))

    if not groups:
        log("没有重复文件")
        return

    total = 0
    for size, same in groups:
        total += size * (len(same) - 1)
        log(f"\n[{human(size)} x {len(same)}]")
        for f in same:
            log(f"   {f}")
        if a.move:
            for f in same[1:]:  # 保留第一个，其余移走
                dst = Path(a.move).expanduser() / f.name
                dst = safe_target(dst, set())
                if a.apply:
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(f), str(dst))
                log(f"   -> {'已移动' if a.apply else '将移动'}: {dst}")
    log(f"\n重复组 {len(groups)} 个，可回收 {human(total)}")
    if a.move and not a.apply:
        log("[预览模式] 加 --apply 执行移动")


# ---------------------------------------------------------------- img
def img_size(path):
    """返回 (宽, 高)，失败返回 (0, 0)"""
    r = subprocess.run(["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(path)],
                       capture_output=True)
    w = h = 0
    for line in r.stdout.decode(errors="ignore").splitlines():
        line = line.strip()
        if line.startswith("pixelWidth:"):
            w = int(line.split(":")[1])
        elif line.startswith("pixelHeight:"):
            h = int(line.split(":")[1])
    return w, h


def sips_one(src, dst, args):
    dst.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["sips", *args, str(src), "--out", str(dst)]
    r = subprocess.run(cmd, capture_output=True)
    return r.returncode == 0, r.stderr.decode(errors="ignore").strip()


def cmd_img(a):
    files = list(iter_files(a.paths, exts=IMG_EXT, recursive=a.recursive))
    if not files:
        log("没有找到图片")
        return
    outdir = Path(a.outdir).expanduser() if a.outdir else None
    root = Path(a.paths[0]).expanduser()
    ok = fail = 0
    for f in files:
        if outdir:
            base = f.parent.relative_to(root) if root.is_dir() and root in f.parents else Path(".")
            dst = outdir / base / f.name
        else:
            dst = f
        # 若转格式，改扩展名
        if a.format:
            dst = dst.with_suffix(".jpg" if a.format == "jpeg" else "." + a.format)
        args = []
        if a.max:
            w, h = img_size(f) if a.apply else (0, 0)
            # 只缩小不放大：小图只转格式，不动尺寸
            if not a.apply or max(w, h) > a.max:
                args += ["-Z", str(a.max)]
            else:
                log(f"跳过缩放（{w}x{h} 已小于 {a.max}）: {f.name}")
        if a.format:
            args += ["-s", "format", a.format]
        if a.quality and (a.format in (None, "jpeg")):
            args += ["-s", "formatOptions", str(a.quality)]
        if not args:
            if not (a.max or a.format):
                log("没有指定 --max / --format，无事可做")
                return
            log(f"跳过（无需缩小时已是目标格式）: {f.name}")
            continue
        if a.apply:
            good, err = sips_one(f, dst, args)
            if good:
                ok += 1
                log(f"OK  {f.name} -> {dst.name}  {human(dst.stat().st_size)}")
            else:
                fail += 1
                log(f"ERR {f.name}: {err}")
        else:
            log(f"将处理 {f.name} -> {dst}")
            ok += 1
    log(f"\n{'完成' if a.apply else '预览'}: 成功 {ok}, 失败 {fail}")
    if not a.apply:
        log("加 --apply 执行")


# ---------------------------------------------------------------- csv
def read_csv(path):
    with open(path, newline="", encoding="utf-8-sig", errors="replace") as fh:
        sample = fh.read(8192)
        fh.seek(0)
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        except csv.Error:
            dialect = csv.excel
        reader = csv.DictReader(fh, dialect=dialect)
        return reader.fieldnames or [], list(reader)


def cmd_csv(a):
    files = []
    for p in a.paths:
        pp = Path(p).expanduser()
        if pp.is_dir():
            files += sorted(pp.glob("*.csv"))
        else:
            files.append(pp)
    if not files:
        log("没有找到 CSV")
        return

    fields, rows = [], []
    for f in files:
        flds, rws = read_csv(f)
        log(f"读取 {f.name}: {len(rws)} 行, 列 {len(flds)}")
        for fl in flds:
            if fl not in fields:
                fields.append(fl)
        rows += rws

    if a.cols:
        want = [c.strip() for c in a.cols.split(",")]
        missing = [c for c in want if c not in fields]
        if missing:
            log(f"警告：以下列不存在 {missing}\n可用列：{fields}")
        fields = [c for c in want if c in fields]
        rows = [{k: r.get(k, "") for k in fields} for r in rows]

    if a.drop_empty:
        before = len(rows)
        rows = [r for r in rows if any((v or "").strip() for v in r.values())]
        log(f"删除空行 {before - len(rows)} 行")

    if a.filter_col:
        if a.filter_col not in fields:
            log(f"过滤列不存在: {a.filter_col}")
            return
        if a.filter_re:
            rx = re.compile(a.filter_re)
            rows = [r for r in rows if rx.search(r.get(a.filter_col, "") or "")]
        elif a.filter_eq is not None:
            rows = [r for r in rows if (r.get(a.filter_col) or "") == a.filter_eq]
        log(f"过滤后剩余 {len(rows)} 行")

    if a.dedupe_key:
        keys = [k.strip() for k in a.dedupe_key.split(",")]
        seen, uniq = set(), []
        for r in rows:
            k = tuple((r.get(x) or "").strip() for x in keys)
            if k in seen:
                continue
            seen.add(k)
            uniq.append(r)
        log(f"去重: {len(rows)} -> {len(uniq)}")
        rows = uniq

    if a.sort:
        rows.sort(key=lambda r: (r.get(a.sort) or ""))

    out = Path(a.out).expanduser() if a.out else Path("merged.csv")
    if not a.apply:
        log(f"\n[预览] 将输出 {len(rows)} 行 x {len(fields)} 列 -> {out}")
        for r in rows[:5]:
            log("   " + " | ".join((r.get(c) or "")[:20] for c in fields))
        log("加 --apply 写文件")
        return
    with open(out, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    log(f"已写入 {out}  ({len(rows)} 行)")


# ---------------------------------------------------------------- organize
def cmd_organize(a):
    files = list(iter_files(a.paths, recursive=a.recursive))
    if not files:
        log("没有文件")
        return
    root = Path(a.paths[0]).expanduser()
    outdir = Path(a.outdir).expanduser() if a.outdir else root
    plan = []
    for f in files:
        if a.by == "ext":
            sub = (f.suffix[1:].lower() or "noext")
        else:
            ts = f.stat().st_mtime
            sub = datetime.fromtimestamp(ts).strftime("%Y-%m")
        dst = outdir / sub / f.name
        if dst.resolve() == f.resolve():
            continue
        plan.append((f, dst))
    for src, dst in plan[:50]:
        log(f"{src.name}  ->  {dst.relative_to(outdir)}")
    if len(plan) > 50:
        log(f"… 另有 {len(plan) - 50} 个")
    log(f"共 {len(plan)} 个文件")
    if not a.apply:
        log("[预览] 加 --apply 执行（移动，不复制）")
        return
    for src, dst in plan:
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst = safe_target(dst, set())
        shutil.move(str(src), str(dst))
    log("完成")


# ---------------------------------------------------------------- big
def cmd_big(a):
    files = list(iter_files(a.paths, recursive=True))
    sized = []
    for f in files:
        try:
            sized.append((f.stat().st_size, f))
        except OSError:
            pass
    sized.sort(reverse=True)
    for size, f in sized[: a.top]:
        log(f"{human(size):>9}  {f}")
    log(f"\n共 {len(sized)} 个文件，合计 {human(sum(s for s, _ in sized))}")


# ---------------------------------------------------------------- CLI
def main():
    ap = argparse.ArgumentParser(prog="autowork", description="小型自动化交付工具包")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add_common(p):
        p.add_argument("paths", nargs="+", help="文件或目录")
        p.add_argument("-r", "--recursive", action="store_true", help="递归子目录")
        p.add_argument("--apply", action="store_true", help="真正执行（默认只预览）")

    p = sub.add_parser("rename", help="批量重命名")
    add_common(p)
    p.add_argument("--pattern", help="正则，作用于文件名主体（不含扩展名）")
    p.add_argument("--repl", default="", help="替换内容，可含 \\1 \\2")
    p.add_argument("--seq", choices=["prefix", "suffix"], help="加序号")
    p.add_argument("--start", type=int, default=1)
    p.add_argument("--width", type=int, default=3)
    p.add_argument("--join", default="_", help="序号与名字的连接符")
    p.add_argument("--lower-ext", action="store_true")
    p.add_argument("--exts", help="只处理这些扩展名，逗号分隔")

    p = sub.add_parser("dedupe", help="查找/清理重复文件")
    add_common(p)
    p.add_argument("--move", help="把多余的重复文件移到此目录")

    p = sub.add_parser("img", help="批量图片处理")
    add_common(p)
    p.add_argument("--max", type=int, help="最长边像素")
    p.add_argument("--format", choices=["jpeg", "png", "heic", "tiff"])
    p.add_argument("--quality", type=int, help="JPEG 质量 1-100")
    p.add_argument("--outdir", help="输出目录（默认原地覆盖）")

    p = sub.add_parser("csv", help="CSV 合并/去重/选列")
    p.add_argument("paths", nargs="+")
    p.add_argument("--out", default="merged.csv")
    p.add_argument("--cols")
    p.add_argument("--dedupe-key", help="按这些列去重，逗号分隔")
    p.add_argument("--filter-col")
    p.add_argument("--filter-re")
    p.add_argument("--filter-eq")
    p.add_argument("--drop-empty", action="store_true")
    p.add_argument("--sort")
    p.add_argument("--apply", action="store_true")

    p = sub.add_parser("organize", help="按扩展名/月份归档")
    add_common(p)
    p.add_argument("--by", choices=["ext", "month"], default="ext")
    p.add_argument("--outdir")

    p = sub.add_parser("big", help="最大文件排行")
    p.add_argument("paths", nargs="+")
    p.add_argument("--top", type=int, default=20)

    a = ap.parse_args()
    {"rename": cmd_rename, "dedupe": cmd_dedupe, "img": cmd_img,
     "csv": cmd_csv, "organize": cmd_organize, "big": cmd_big}[a.cmd](a)


if __name__ == "__main__":
    main()
