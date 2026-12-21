# -*- coding: utf-8 -*-
"""
按「图像块 bbox + 同栏题注」精确裁切论文插图（首选方案）。

用法：
    python crop_figures_bbox.py <pdf路径> <输出目录> [--dpi 220]

相比 scripts/extract_figures.py 的优势：
  * extract_figures.py 依赖「文字密度」启发式，遇到多图同页 / 半栏图混入邻栏正文会裁错；
    本脚本直接用 PDF 的真实图像块几何（blocks[type==1].bbox）定位，不会漏裁也不会多裁。
  * 自动识别图号（Fig.N），可直接用于 HTML 的 <span class="fig-label">。
  * 逐张核对「图像块 bbox ⊆ 裁切框」，发现截断会明确报出。

参数：
    --dpi N    渲染分辨率，默认 220（大图建议 200~240）
    --include-caption  把题注也裁进图里（默认排除；图号仍会从题注识别并写入清单）
    --pad N    图像块外扩 pt 数，默认 8

输出：
    <输出目录>/page_<页>_figure_<序号>.png
    <输出目录>/figures_manifest.txt   每行：文件名 | 图号 | 是否完整 | 像素尺寸 | 裁切框 | 题注首行

默认裁切框止于题注上方 4pt，避免 HTML 中“题注重复”；需要连题注一起核对时再加
`--include-caption`。
"""
import fitz, os, re, io, sys

if '--help' in sys.argv or '-h' in sys.argv:
    print(__doc__)
    sys.exit(0)

args = []
# 同时支持 `--dpi 100` 与 `--dpi=100` 两种写法（早期只支持后者：`a.split()[1]` 在
# 空格分隔时会取到空串而**静默回落到默认值**，导致"明明传了小 dpi 却仍渲染 220dpi"）。
VALUE_OPTS = ('--dpi', '--pad', '--x0', '--x1', '--top', '--bottom')
opts, _argv, _i = {}, sys.argv[1:], 0
while _i < len(_argv):
    _a = _argv[_i]
    if _a.startswith('--'):
        if '=' in _a:
            _k, _v = _a.split('=', 1)
        else:
            _k = _a
            _v = ''
            if _k in VALUE_OPTS and _i + 1 < len(_argv) and not _argv[_i + 1].startswith('--'):
                _v = _argv[_i + 1]
                _i += 1
        opts[_k] = _v
    else:
        args.append(_a)
    _i += 1
if len(args) < 2:
    print(__doc__)
    sys.exit(1)

PDF = args[0]
OUT = args[1]
DPI = int(opts.get('--dpi', 220) or 220)
PAD = int(opts.get('--pad', 8) or 8)
INCLUDE_CAP = '--include-caption' in sys.argv
CAP_GAP = 60      # 题注搜索窗口（pt）
LINE_GAP = 14     # 题注连续行判定（pt）
MIN_W, MIN_H = 120, 40   # 跳过页眉页脚装饰图

# 可选：显式命名映射 {(页码, 图像块索引): '文件名'}。留空则自动用 page_N_figure_M
NAMING = {}

os.makedirs(OUT, exist_ok=True)
doc = fitz.open(PDF)
zoom = DPI / 72.0
mat = fitz.Matrix(zoom, zoom)


def all_lines(page):
    ls = []
    for b in page.get_text('dict')['blocks']:
        if b['type'] != 0:
            continue
        for l in b['lines']:
            s = ''.join(sp['text'] for sp in l['spans'])
            if s.strip():
                ls.append((l['bbox'][1], l['bbox'][0], l['bbox'][2], s))
    return ls


def cap_ok(x0, x1, cx0, cx1, wide):
    """题注行的横向过滤。

    常规情况：题注与图在同一栏，要求行的横向区间与图的 clip x 区间有重叠。
    **RSC / 通栏图特例**（踩过的坑）：图是居中通栏（如 RSC 的图 x=105~490），
    而题注按正文整幅排版、起点在版心左边界（x0=42.5）——题注比图更宽、起点在图的左边，
    重叠判定依然成立；但 RSC 会把「Fig. 1」做成**独立的一行短文本**（x0=42.5, x1=60.3），
    这条短行的 x1 远小于图的左边界，重叠判定失败 → 报 (no-cap)，裁切框不含题注。
    故对「通栏图 + 短行」放宽：只要求行的起点不在图的右侧即可。
    """
    if x0 <= cx1 + 6 and x1 >= cx0 - 6:
        return True
    return bool(wide) and (x1 - x0) <= 100 and x0 <= cx1 + 6 and x0 >= 20


def caption_end(lines, cx0, cx1, img_y1, page_h, wide=False):
    """在图像块下方找同栏 FIGURE/Fig. N 题注。

    返回 (题注首行 y0, 题注末行下缘 y, 题注 x0, 题注 x1)；没有题注返回 None。
    """
    cands = [y for (y, x0, x1, s) in lines
             if re.match(r'\s*(Fig|FIGURE|Figure)\s*\.?\s*\d', s)
             and img_y1 - 5 <= y <= min(img_y1 + CAP_GAP, page_h - 10)
             and cap_ok(x0, x1, cx0, cx1, wide)]
    if not cands:
        return None
    cap_start = min(cands)
    ys = sorted(set(round(y, 1) for (y, x0, x1, s) in lines
                    if cap_start - 2 <= y <= cap_start + 60
                    and cap_ok(x0, x1, cx0, cx1, wide)))
    end, last = cap_start, cap_start
    for y in ys:
        if y - last <= LINE_GAP:
            end, last = y, y
        else:
            break
    # 题注的横向范围（RSC 通栏图：题注按整幅排版 42.5~552.8，比居中通栏的图更宽，
    # 只按图的 bbox 定 clip 会把题注左右切掉一节）——返回 x 范围供调用方外扩
    xs = [(x0, x1) for (y, x0, x1, s) in lines if cap_start - 2 <= y <= end + 2]
    cap_x0 = min(x for x, _ in xs) if xs else None
    cap_x1 = max(x for _, x in xs) if xs else None
    return cap_start, end + 11, cap_x0, cap_x1


records = []
for pi in range(doc.page_count):
    page = doc[pi]
    pr = page.rect
    d = page.get_text('dict')
    imgs = [b['bbox'] for b in d['blocks'] if b['type'] == 1]
    lines = all_lines(page)
    for idx, (x0, y0, x1, y1) in enumerate(imgs):
        if (x1 - x0) < MIN_W or (y1 - y0) < MIN_H:
            print('  skip deco  p%d #%d  %s' % (pi + 1, idx, [round(v, 1) for v in (x0, y0, x1, y1)]))
            continue
        # 跨栏判定：宽度足够大，或横向跨过栏分隔线(~306)
        wide = (x1 - x0) > 250 or (x0 < 300 and x1 > 315)
        if wide:
            cx0, cx1 = max(0, x0 - PAD), min(pr.width, x1 + PAD)
        else:
            cx0, cx1 = max(0, x0 - PAD), min(pr.width, x1 + PAD)
            if x0 < 310:
                cx1 = min(cx1, 306)
            else:
                cx0 = max(cx0, 308)
        cy0 = max(0, y0 - PAD)
        ce = caption_end(lines, cx0, cx1, y1, pr.height, wide)
        cap_y0 = cap_y1 = cap_x0 = cap_x1 = None
        if ce:
            cap_y0, cap_y1, cap_x0, cap_x1 = ce
        if ce and INCLUDE_CAP:
            if cap_x0 is not None:
                # 题注比图更宽时（通栏图 + 整幅题注），把 clip 外扩到题注范围，避免题注被左右切掉
                cx0 = max(0.0, min(cx0, cap_x0 - 4))
                cx1 = min(pr.width, max(cx1, cap_x1 + 4))
        if ce and INCLUDE_CAP:
            cy1 = min(pr.height, cap_y1 + 4)
        elif ce:
            # 默认排除题注：止于题注上缘上方 4pt，但不截断图像块本身
            cy1 = min(pr.height, max(y1, cap_y0 - 4))
        else:
            cy1 = min(pr.height, y1 + PAD)
        clip = fitz.Rect(cx0, cy0, cx1, cy1)
        ok = (clip.x0 <= x0 + 0.01 and clip.y0 <= y0 + 0.01
              and clip.x1 >= x1 - 0.01 and clip.y1 >= y1 - 0.01)
        # 图号：即使题注不裁进图，也仍从题注行识别并写入清单
        lab, lab_txt = '', ''
        if ce:
            cap_lo, cap_hi = cap_y0 - 2, cap_y1
        else:
            cap_lo, cap_hi = y1 - 5, min(y1 + CAP_GAP, pr.height - 10)
        caps_in = [(y, s) for (y, lx0, lx1, s) in lines
                   if re.match(r'\s*(Fig|FIGURE|Figure)\s*\.?\s*\d', s)
                   and cap_lo <= y <= cap_hi
                   and cap_ok(lx0, lx1, cx0, cx1, wide)]
        if caps_in:
            y_cap, s_cap = min(caps_in)
            m = re.match(r'\s*(Fig|FIGURE|Figure)\s*\.?\s*(\d+)', s_cap)
            lab, lab_txt = 'Fig.' + m.group(2), re.sub(r'\s+', ' ', s_cap)[:90]
        key = NAMING.get((pi + 1, idx), 'page_%d_figure_%d' % (pi + 1, idx))
        name = key + '.png'
        pix = page.get_pixmap(matrix=mat, clip=clip)
        pix.save(os.path.join(OUT, name))
        records.append((name, lab, ok, pix.width, pix.height,
                        [round(v, 1) for v in (cx0, cy0, cx1, cy1)], lab_txt))
        print('%-28s %-7s 完整=%s  %4dx%-4d clip=%s  %s'
              % (name, lab or '(no-cap)', ok, pix.width, pix.height,
                 [round(v, 1) for v in (cx0, cy0, cx1, cy1)], lab_txt))

print('\n总计 %d 张' % len(records))
bad = [r[0] for r in records if not r[2]]
print('截断风险:', bad if bad else '无')

# ---------------------------------------------------------------------------
# 拼合图 / 碎块图预警（Applied Energy 实测坑，务必保留）
#   ① 多块拼合：一张图由 2 个大光栅块 + 若干细碎块拼成，脚本按「单块」处理 → 只裁到一部分
#      （实测 Fig.1 = 2 大块 + 4 细碎块，裁出 838×405 且只含左半）。
#   ② 碎块成图：整张图由几十个碎块构成，全部被 MIN_W/MIN_H 当装饰滤除 → 整张图凭空消失
#      （实测 Fig.4 = 76 个碎块，清单里完全缺失）。
#   判据：把同页所有 type==1 块按「外扩 tol 后相交」聚簇，簇内 ≥2 块且并集已达图尺寸
#        → 报「疑似拼合图」；被滤除的小块 ≥4 个且并集已达图尺寸 → 报「疑似整图漏裁」。
# ---------------------------------------------------------------------------
def _cluster(boxes, tol=12.0):
    rest, out = [list(b) for b in boxes], []
    while rest:
        cur = rest.pop(0); members = 1; changed = True
        while changed:
            changed = False
            keep = []
            for b in rest:
                if (b[0] <= cur[2] + tol and cur[0] <= b[2] + tol
                        and b[1] <= cur[3] + tol and cur[1] <= b[3] + tol):
                    cur = [min(cur[0], b[0]), min(cur[1], b[1]),
                           max(cur[2], b[2]), max(cur[3], b[3])]
                    members += 1; changed = True
                else:
                    keep.append(b)
            rest = keep
        out.append((cur, members))
    return out


print('\n== 拼合图 / 碎块图预警 ==')
warned = 0
for pi in range(doc.page_count):
    page = doc[pi]
    boxes = [b['bbox'] for b in page.get_text('dict')['blocks'] if b['type'] == 1]
    if not boxes:
        continue
    for u, n in _cluster(boxes):
        uw, uh = u[2] - u[0], u[3] - u[1]
        if n >= 2 and uw >= MIN_W and uh >= MIN_H:
            print('  p%-3d %2d 个块聚成 1 簇，并集 %.0fx%.0fpt %s → 疑似拼合图，建议改用显式定框'
                  % (pi + 1, n, uw, uh, [round(v, 1) for v in u]))
            warned += 1
    small = [b for b in boxes if (b[2] - b[0]) < MIN_W or (b[3] - b[1]) < MIN_H]
    if len(small) >= 4:
        su = [min(b[0] for b in small), min(b[1] for b in small),
              max(b[2] for b in small), max(b[3] for b in small)]
        if (su[2] - su[0]) >= MIN_W and (su[3] - su[1]) >= MIN_H:
            print('  p%-3d %2d 个小块被 MIN_W/MIN_H 滤除，但其并集 %.0fx%.0fpt 已达图尺寸'
                  ' → 疑似整图漏裁，请手工定框' % (pi + 1, len(small), su[2] - su[0], su[3] - su[1]))
            warned += 1
if not warned:
    print('  无（本页组中未发现多块拼合 / 碎块成图）')

mf = os.path.join(OUT, 'figures_manifest.txt')
with io.open(mf, 'w', encoding='utf-8') as f:
    f.write('文件名 | 图号 | 完整 | 像素 | 裁切框 | 题注首行\n')
    for r in records:
        f.write('%s | %s | %s | %dx%d | %s | %s\n' % (r[0], r[1] or '-', r[2], r[3], r[4], r[5], r[6]))
print('清单已写出:', mf)
