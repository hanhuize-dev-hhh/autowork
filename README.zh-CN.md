# autowork — 小型自动化交付工具

零依赖（只用 Python 标准库 + macOS 自带 `sips`），不需要 pip install。

设计原则：**默认只预览，不动文件**；确认后加 `--apply` 才执行。

```bash
chmod +x autowork.py
./autowork.py --help
```

## 1. 批量重命名

```bash
# 去掉文件名里的 "(1)"、"(2)" 尾巴，扩展名统一小写
./autowork.py rename ./照片 -r --pattern ' \(\d+\)' --repl '' --lower-ext --apply

# 统一加序号前缀 001_ 002_
./autowork.py rename ./扫描件 -r --seq prefix --width 3 --join _ --apply

# 只处理 jpg/png 的正则替换（把空格换成下划线）
./autowork.py rename ./图 -r --pattern '[ ]+' --repl '_' --exts jpg,png --apply
```

## 2. 重复文件清理

```bash
# 按内容比对（不是按文件名），只报告
./autowork.py dedupe ~/下载 -r

# 把重复的移到回收目录，保留每个文件的第一份
./autowork.py dedupe ~/下载 -r --move ~/待删 --apply
```

## 3. 图片压缩 / 缩放 / 转格式

```bash
# 最长边压到 1600，转 JPG 质量 85，输出到新目录（原图不动）
./autowork.py img ./图 --max 1600 --format jpeg --quality 85 --outdir ./输出 --apply

# 只压缩不缩放
./autowork.py img ./图 --quality 70 --outdir ./输出 --apply
```

只缩不放：本来比 `--max` 小的图不会被放大。

## 4. CSV 清洗 / 合并

```bash
# 合并目录下所有 csv，按 姓名+手机 去重，删空行
./autowork.py csv ./表格 --dedupe-key 姓名,手机 --drop-empty --out 合并.csv --apply

# 只保留指定列并按城市筛选
./autowork.py csv ./表格 --cols 姓名,城市,金额 --filter-col 城市 --filter-eq 北京 --apply

# 正则过滤
./autowork.py csv ./表格 --filter-col 备注 --filter-re '退款|退货' --apply
```

输出为 UTF-8-BOM，Windows Excel 打开中文不乱码。

## 5. 按类型/月份归档

```bash
./autowork.py organize ~/桌面 --by ext --outdir ~/归好的 --apply
./autowork.py organize ./照片 --by month --apply
```

## 6. 找大文件

```bash
./autowork.py big ~ --top 30
```

## 常见交付场景速查

| 客户说 | 命令 |
| --- | --- |
| 这几百张图太大，帮我压到能发微信 | `img --max 1600 --format jpeg --quality 80` |
| 文件名乱七八糟，要统一成 001 002 | `rename --seq prefix` |
| 三个 Excel 合一个，重复的删掉 | `csv --dedupe-key 手机` |
| 硬盘满了，先看看什么最占地方 | `big --top 30` |
| 一堆文件堆桌面，按类型分好 | `organize --by ext` |

## 注意事项

- 会改动文件的命令一律先预览，看完再 `--apply`。
- `rename` / `organize` / `dedupe --move` 是**移动**操作，先在副本上试一遍再上真数据。
- `img` 不加 `--outdir` 会原地生成新文件，原图保留。
- 需要处理视频、PDF 时本工具不覆盖，另配 `ffmpeg` / `qpdf`。
