# -*- coding: utf-8 -*-
"""
caption 锚定裁切器 —— 用于「矢量图为主、图像块(type==1)法失效」的 PDF（典型：Wiley / Advanced Science 系，
正文图常被嵌入为矢量 path，而非光栅图像块，crop_figures_bbox.py 会只找到页眉 logo）。

原理：图通常位于每页顶部，题注(caption)在图下方、以 "Figure N." 开头。
      用 caption 块锚定下边界，向上到页眉下方作为上边界，x 取内容区全宽。

用法：
    python crop_figures_caption.py <pdf路径> <输出目录> [--dpi 220] [--x0 46] [--x1 548] [--top 46]
    python crop_figures_caption.py <pdf路径> <输出目录> --include-caption

默认裁切框止于题注上缘上方 4pt，避免 HTML 中“题注重复”；需要连题注一起核对时再加
`--include-caption`。

输出：page_N_figure_M.png（语义命名需另加 NAMING 映射）+ figures_manifest.txt
      每张裁完核对「内容 bbox ⊆ 裁切框」，避免截断。

关键坑（踩过）：
 1) 正文里 "Figure 1a1" / "Figure 2a1,b1" 这类引用也会匹配 "Figure"，
    必须加双重过滤：text 以 "Figure + 数字 + 句点" 开头（正则 ^Figure\\s*\\d+\\.\\s）且行 x0 < 90（真 caption 在左栏起始）。
 2) caption 可能分多行/多块，用「连续行间距 ≤ 15pt」向下扫描确定末行。
 3) 图上边界用 get_drawings() 的 rect 并集（排除页眉 y<50，页眉 logo 通常在 y=24–45）。
 4) 内容边界 x 有时略超 x1（浮点精度），裁切框 x 留 2–3pt 余量即可。
 5) **Nature 系 caption 是 "Fig. N | Title" 格式**（带竖线，不是 "Figure N."），
    原正则 `^Figure\\s*\\d+\\.\\s` 匹配不到。现已统一为 `^(?:Figure|Fig\\.?)\\s*(\\d+)\\s*[.|]\\s`，
    两种格式通吃，且 "Fig. 2a1,b1" 这类正文引用仍会被正确排除（数字后不是 . 或 |）。
 6) **get_drawings() 会混入页面装饰分隔线**（Nature 系每页 3 条 521.6×0.3pt 横线，
    分别在页眉 / 栏分隔 / 页脚），会把"内容 bbox"撑到整版心 x[39.7, 561.3]，
    导致**每张图都误报 TRUNCATED**。必须用 is_rule() 过滤极扁或极窄的装饰线。
  7) `--top` 是裁切框上边界的**绝对下限**（页眉安全线），不是"紧贴图顶"。
    实际 y0 = max(top, 内容最小 y - 8)。A4 单栏（Nature）图常从 y≈48.8 起，
    此时 top 必须降到 46，否则会切掉图顶 20pt；Wiley 双栏图在正文中部时 top 不起作用。
  8) **被 clip-path 裁剪过的矢量路径，其 rect 会远超页面**（第三种假 FAIL）：
    Nature 主文 Fig.2（6 张光栅子图 + 大量矢量曲线）里，置信区间阴影的 `get_drawings()` rect
    宽达 1521pt、x1=1646.8，而页宽只有 595 → 内容 bbox 被撑到整页宽，裁切框被迫外扩到 595 并误报
    TRUNCATED。已内置 `is_outlier()`：凡超出页面边界 20pt 以上的 rect 一律剔除（真图内容不可能在页外）。
    实测：修复前 Nature 主文 4 图中 1 张误报；修复后 4/4 完整，且其他论文回归无影响。
  9) **扩展数据图（Extended Data Fig.）不会被 caption 正则命中**（标题是 "Extended Data Fig. N | "，
    行首是 "Extended" 不是 "Fig."），需按「图像块 bbox + caption 末行」手工定框。
    这类图常是整块光栅图，直接用 `p.get_text('dict')` 的 `type==1` bbox 外扩即可，
    并核对 `图像块 bbox ⊆ 裁切框`。
"""
import fitz, re, sys, os, argparse

def caption_end(p, y0):
    """从 caption 首行 y0 向下扫描连续行（间距≤15pt），返回末行 y1。"""
    lines = []
    for b in p.get_text('dict')['blocks']:
        if b['type'] != 0:
            continue
        for ln in b.get('lines', []):
            bb = ln['bbox']
            # 注意：A4 单栏（Nature 系）正文左边界约 39.7，下限必须 < 39.7，否则 caption 续行全被过滤
            if bb[0] < 545 and bb[0] > 20:
                lines.append((bb[1], bb[3], ''.join(s['text'] for s in ln['spans']).strip()))
    cand = [l for l in lines if l[0] >= y0 - 1 and l[0] <= y0 + 70]
    if not cand:
        return y0
    cand.sort(key=lambda l: l[0])
    end = cand[0][1]
    for k in range(1, len(cand)):
        if cand[k][0] - cand[k - 1][1] <= 15:
            end = cand[k][1]
        else:
            break
    return end

def is_rule(r):
    """页面装饰分隔线判定：极扁（h<1.2 且 w>300）或极窄（w<1.2 且 h>300）。
    get_drawings() 会把页眉线 / 栏分隔线 / 页脚线算进来，撑爆"内容 bbox"，
    导致每张图都误报 TRUNCATED。必须在求并集前过滤掉。"""
    w, h = r[2] - r[0], r[3] - r[1]
    return (h < 1.2 and w > 300) or (w < 1.2 and h > 300)

def is_bg(dr):
    """大块白色填充矩形（表格 / 图的背景底板）判定。

    Elsevier 单栏 PDF（如 J. Energy Chem.）常用一个与版心等宽的白色矩形做表格或图的底板，
    它会被计入"内容 bbox"并把范围撑到版心边界 x[37.6, 557.6]，导致误报 TRUNCATED。
    真图内容由光栅块或其内部绘图决定，滤掉纯白底板不会缩小有效范围。
    """
    r = dr['rect']
    f = dr.get('fill')
    if not isinstance(f, (tuple, list)) or len(f) != 3:
        return False
    if min(f) < 0.98:            # 只滤纯白
        return False
    return (r.width * r.height) > 4000

def is_outlier(r, page):
    """被 clip-path 裁剪过的矢量路径，其未裁剪 bbox 会远超页面（实测 Nature 置信区间阴影
    的 rect 宽达 1521pt、x1=1646.8，而页宽仅 595）。这类"越界路径"会把内容 bbox 撑破，
    导致裁切框被撑到整页宽并误报 TRUNCATED。凡超出页面边界 20pt 以上一律剔除。"""
    W, H = page.rect.width, page.rect.height
    return r[0] < -20 or r[1] < -20 or r[2] > W + 20 or r[3] > H + 20

def content_bbox(p, cy, top=50):
    """caption 上方、页眉下方(top)的内容 bbox（绘图 + 光栅块并集，已过滤装饰线）。"""
    rects = []
    for dr in p.get_drawings():
        r = dr['rect']
        rr = (r.x0, r.y0, r.x1, r.y1)
        if r.y1 < cy and r.y0 > top and not is_rule(rr) \
                and not is_bg(dr) and not is_outlier(rr, p):
            rects.append(rr)
    for b in p.get_text('dict')['blocks']:
        if b['type'] == 1:
            bb = b['bbox']
            if bb[3] < cy and bb[1] > top:
                rects.append((bb[0], bb[1], bb[2], bb[3]))
    if not rects:
        return None
    return (min(r[0] for r in rects), min(r[1] for r in rects),
            max(r[2] for r in rects), max(r[3] for r in rects))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('pdf')
    ap.add_argument('outdir')
    ap.add_argument('--dpi', type=int, default=220)
    ap.add_argument('--x0', type=float, default=46)
    ap.add_argument('--x1', type=float, default=548)
    ap.add_argument('--no-auto-x', dest='auto_x', action='store_false',
                    help='关闭 x 范围自动外扩（默认开启：检测到内容超出 [--x0,--x1] 时自动放宽到内容边界 ±3pt）')
    ap.add_argument('--top', type=float, default=46)   # 上边界的绝对下限（页眉安全线），A4 单栏用 46
    ap.add_argument('--include-caption', action='store_true',
                    help='把题注也裁进图里（默认排除，图号仍会识别并写入清单）')
    args = ap.parse_args()

    d = fitz.open(args.pdf)
    zoom = args.dpi / 72
    mat = fitz.Matrix(zoom, zoom)
    os.makedirs(args.outdir, exist_ok=True)

    manifest = []
    for i, p in enumerate(d):
        for b in p.get_text('dict')['blocks']:
            if b['type'] != 0:
                continue
            hit = None
            for ln in b.get('lines', []):
                t = ''.join(s['text'] for s in ln['spans']).strip()
                # 通吃 "Figure N. "（Wiley）与 "Fig. N | "（Nature）；"Fig. 2a1,b1" 等正文引用不会误匹配
                m = re.match(r'^(?:Figure|Fig\.?)\s*(\d+)\s*[.|]\s', t)
                if m and ln['bbox'][0] < 90:
                    hit = (int(m.group(1)), t[:40])
                    break
            if not hit:
                continue
            n, caption_head = hit
            cap_y0 = b['bbox'][1]
            cap_y1 = caption_end(p, cap_y0)
            cb = content_bbox(p, cap_y0, top=50)
            # 裁切框：上边界取「内容最小 y - 8」与「--top」的较大者（保底不碰页眉）
            y0 = max(args.top, (cb[1] - 8) if cb else args.top)
            x0, x1 = args.x0, args.x1
            y1 = (cap_y1 + 3) if args.include_caption else (cap_y0 - 4)
            # x 范围自动外扩（默认开）：默认框 [46,548] 是按 Elsevier 双栏版心定的，
            # Nature A4 单栏的整版图常到 x≈562、Elsevier 单栏到 x≈552，
            # 不扩就会把右侧面板切掉并误报 TRUNCATED。检测到内容更宽时自动放宽。
            if args.auto_x and cb:
                x0 = min(x0, cb[0] - 3)
                x1 = max(x1, cb[2] + 3)
                x0 = max(0.0, x0)
                x1 = min(p.rect.width, x1)
            clip = fitz.Rect(x0, y0, x1, y1)
            pix = p.get_pixmap(matrix=mat, clip=clip)
            fn = 'page_%d_figure_%d.png' % (i + 1, n)
            pix.save(os.path.join(args.outdir, fn))
            # 完整性核对
            ok = True
            if cb:
                content_limit = cap_y0 if args.include_caption else y1
                ok = (cb[0] >= x0 - 0.5 and cb[2] <= x1 + 0.5
                      and cb[1] >= y0 - 0.5 and cb[3] <= content_limit + 0.5)
            manifest.append((fn, 'Fig.%d' % n, ok, '%dx%d' % (pix.width, pix.height),
                             (round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)), caption_head))

    with open(os.path.join(args.outdir, 'figures_manifest.txt'), 'w', encoding='utf-8') as f:
        f.write('file\tlabel\tcomplete\tpixels\tclip(x0,y0,x1,y1)\tcaption\n')
        for row in manifest:
            f.write('\t'.join(str(x) for x in row) + '\n')

    print('共裁切 %d 张图' % len(manifest))
    for row in manifest:
        print('  %-22s %-7s 完整=%s %-10s clip=%s' % (row[0], row[1], row[2], row[3], row[4]))

if __name__ == '__main__':
    main()
