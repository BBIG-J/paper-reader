# -*- coding: utf-8 -*-
"""
PDF 图表裁切提取器（迁移自 daily-literature-poster 的 extract_pdf.py）。

核心思路：pdfplumber + PyMuPDF 混合策略。
- pdfplumber: 版面分析（嵌入图片/矢量元素/图注锚定/文字密度过滤），得到精确 bbox
- PyMuPDF: 高 DPI 整页渲染 + 按 bbox 精确裁切

相对原版的三处增强：
1. 章节定位：识别每一页所属章节标题，让裁切图表与原文章节一一对应
2. 图注捕获：在原有「图表编号（Fig.N / 图N）」基础上，同时保留完整图注文本
3. label 优化：英文输出 "Fig.N"，中文输出 "图N"，不再出现 "图.3" 之类的不自然写法

用法:
  python extract_figures.py <pdf_path> --output <output_dir> [--max-pages 15] [--dpi 250] [--include-caption]

产出:
  <output_dir>/figures/page_N_full.png       整页渲染图（上下文参考）
  <output_dir>/figures/page_N_figure_M.png   精确裁切的图表
  <output_dir>/extraction_summary.json       图表清单（含 page/label/section/caption）

默认不含原题注；只有显式加 `--include-caption` 才把题注裁入。
"""
import argparse
import json
import re
import sys
from pathlib import Path
from io import BytesIO

try:
    import fitz  # PyMuPDF
except ImportError:
    print("请安装 PyMuPDF: pip install pymupdf")
    sys.exit(1)

try:
    import pdfplumber
except ImportError:
    print("请安装 pdfplumber: pip install pdfplumber")
    sys.exit(1)

try:
    from PIL import Image
except ImportError:
    print("请安装 Pillow: pip install Pillow")
    sys.exit(1)

CROP_PADDING = 8
MERGE_THRESHOLD = 25
MIN_FIG_AREA = 15000
MIN_FIG_W = 80
MIN_FIG_H = 80

# 章节标题识别模式（编号标题 + 无编号标题，中英文）
# 注意：编号标题须处理「数字 + 点号 + 空格」格式（如 "2. Model description"）；
# 无编号标题只保留多词/明确词，避免误匹配表格表头单列（如 Table 1 的 "Method"）。
SECTION_PATTERNS = [
    # 编号标题：标题文字限定 2~48 字符，避免把正文编号步骤（如 "5. The capacity ... is computed"）误判为章节标题
    re.compile(r'^\s*(\d+(?:\.\d+)*)\.?\s+([A-Z][A-Za-z\s\-&]{2,48})$'),
    re.compile(r'^\s*(\d+(?:\.\d+)*)\.?\s+([\u4e00-\u9fff][\u4e00-\u9fff\s]{1,30})$'),
    re.compile(
        r'^\s*(Abstract|Introduction|Methodology|Methods\s+and\s+Materials|'
        r'Materials\s+and\s+Methods|Experimental\s+Section|Results\s+and\s+Discussion|'
        r'Conclusion|Conclusions|Summary|References|Acknowledgments?|Supplementary\s+Materials?)[\s.:]*$',
        re.IGNORECASE,
    ),
    re.compile(r'^\s*(摘要|引言|绪论|方法|实验|结果与讨论|结论|总结|参考文献|致谢|附录)[\s:：]*$'),
]


def detect_sections(doc, max_pages: int) -> dict:
    """扫描 PDF 每一页，识别每页所属章节标题，返回 {page_index: section_title}。

    逻辑：维护「当前章节」状态，遇到新章节标题则更新；某页无标题时继承前一页的章节。
    """
    section_map = {}
    current_section = None
    for i in range(min(max_pages, len(doc))):
        text = doc[i].get_text() or ""
        found = None
        for line in text.split("\n"):
            line = line.strip()
            if not line or len(line) > 80:
                continue
            for pat in SECTION_PATTERNS:
                if pat.match(line):
                    found = line
                    break
            if found:
                break
        if found:
            current_section = found
        section_map[i] = current_section
    return section_map


def find_captions_pdfplumber(page) -> list[dict]:
    """用 pdfplumber 识别图注（caption）文本块。

    行分组用 round(top*2)/2 聚类：caption 标签（"Fig."）与正文的 top 常有 0.02pt
    量级的微差，若按 top 排序会错位（正文排在标签前）。聚类后行内按 x0 排序，
    可保证 "Fig. 1. xxx" 正确成行。
    """
    words = page.extract_words(extra_attrs=["size", "fontname"])
    if not words:
        return []

    # 按 top 聚类成行（round 到 0.5 容忍微差），行内按 x0 排序
    line_map = {}
    for w in words:
        key = round(w["top"] * 2) / 2
        line_map.setdefault(key, []).append(w)
    lines = [sorted(line_map[k], key=lambda w: w["x0"]) for k in sorted(line_map.keys())]

    captions = []
    for idx, line_words in enumerate(lines):
        text = " ".join(w["text"] for w in line_words).strip()
        m = re.match(r'^(Fig\.?|Figure|图)\s*(\d+[a-z]?)', text, re.IGNORECASE)
        if not m:
            continue

        x0 = min(w["x0"] for w in line_words)
        x1 = max(w["x1"] for w in line_words)
        top = min(w["top"] for w in line_words)
        bottom = max(w["bottom"] for w in line_words)

        # 扩展 caption 到后续行（caption 常多行）
        for next_line in lines[idx + 1:idx + 4]:
            next_text = " ".join(w["text"] for w in next_line).strip()
            if not next_text or next_text.startswith(("1.", "2.", "[", "©")):
                break
            if len(next_text) > 15:
                bottom = max(w["bottom"] for w in next_line)
                x0 = min(x0, min(w["x0"] for w in next_line))
                x1 = max(x1, max(w["x1"] for w in next_line))
                text += " " + next_text
            else:
                break

        # label 生成：英文 Fig.N，中文 图N
        kind = m.group(1)
        num = m.group(2)
        label = f"Fig.{num}" if kind.lower().startswith("fig") else f"图{num}"

        captions.append({
            "label": label,
            "x0": x0, "top": top, "x1": x1, "bottom": bottom,
            "text": text[:200],
        })
    return captions


def merge_nearby_bboxes(bboxes, threshold=MERGE_THRESHOLD):
    """合并相邻/重叠的 bbox，避免同一图表被拆成多个碎片"""
    if not bboxes:
        return []
    bboxes = sorted(bboxes, key=lambda b: (b[1], b[0]))
    merged = [list(bboxes[0])]
    for b in bboxes[1:]:
        last = merged[-1]
        h_overlap = b[0] <= last[2] + threshold and last[0] <= b[2] + threshold
        v_overlap = b[1] <= last[3] + threshold and last[1] <= b[3] + threshold
        if h_overlap and v_overlap:
            last[0] = min(last[0], b[0])
            last[1] = min(last[1], b[1])
            last[2] = max(last[2], b[2])
            last[3] = max(last[3], b[3])
        else:
            merged.append(list(b))
    return [tuple(m) for m in merged]


def get_figure_regions_pdfplumber(page, page_w, page_h, text_words, include_caption=False) -> list[dict]:
    """用 pdfplumber 获取精确的图表区域（含图注锚定与文字密度过滤）"""
    regions = []

    # 1. 嵌入图片
    for img in page.images:
        w, h = img["width"], img["height"]
        if w < 30 or h < 30:
            continue
        regions.append((img["x0"], img["top"], img["x1"], img["bottom"]))

    # 2. 矢量图形（rects + curves + lines）
    for rect in page.rects:
        if rect["width"] < 10 or rect["height"] < 10:
            continue
        regions.append((rect["x0"], rect["top"], rect["x1"], rect["bottom"]))

    for curve in page.curves:
        if "x0" in curve and "top" in curve:
            w, h = curve.get("width", 0), curve.get("height", 0)
            if w > 10 and h > 10:
                regions.append((curve["x0"], curve["top"], curve["x1"], curve["bottom"]))

    for line in page.lines:
        w = abs(line["x1"] - line["x0"])
        h = abs(line["bottom"] - line["top"])
        if w > 20 and h > 20:
            regions.append((min(line["x0"], line["x1"]), min(line["top"], line["bottom"]),
                            max(line["x0"], line["x1"]), max(line["top"], line["bottom"])))

    if not regions:
        return []

    merged = merge_nearby_bboxes(regions, threshold=50)
    captions = find_captions_pdfplumber(page)
    word_boxes = [(w["x0"], w["top"], w["x1"], w["bottom"]) for w in text_words]

    valid = []
    for b in merged:
        x0, y0, x1, y1 = b
        w, h = x1 - x0, y1 - y0
        if w * h < MIN_FIG_AREA or w < MIN_FIG_W or h < MIN_FIG_H:
            continue
        if w > page_w * 0.95 and h < 30:
            continue

        # 图注锚定（先于文字密度过滤）：caption 紧接在 bbox 下方
        cap_label = None
        cap_text = ""
        cap_top = None
        for cap in captions:
            if cap["top"] >= y1 - 10 and cap["top"] <= y1 + 60:
                cap_top = cap["top"]
                if include_caption:
                    y1 = max(y1, cap["bottom"])
                cap_label = cap["label"]
                cap_text = cap["text"]
                break

        # 文字密度过滤：仅对「无 caption 锚定」的 region（正文段落）严格过滤。
        # 有 caption 锚定 = 是图，即使内部含坐标轴文字也保留。
        if cap_label is None:
            words_inside = 0
            for wx0, wt, wx1, wb in word_boxes:
                cx, cy = (wx0 + wx1) / 2, (wt + wb) / 2
                if x0 <= cx <= x1 and y0 <= cy <= y1:
                    words_inside += 1
            if words_inside > 30:
                continue

        # padding
        x0 = max(0, x0 - CROP_PADDING)
        y0 = max(0, y0 - CROP_PADDING)
        x1 = min(page_w, x1 + CROP_PADDING)
        y1 = min(page_h, y1 + CROP_PADDING)
        if cap_top is not None and not include_caption:
            y1 = min(y1, cap_top - 4)

        w, h = x1 - x0, y1 - y0
        if w * h < MIN_FIG_AREA:
            continue

        valid.append({
            "bbox": (x0, y0, x1, y1),
            "width": w, "height": h, "area": w * h,
            "label": cap_label,
            "caption": cap_text,
        })

    valid.sort(key=lambda v: v["bbox"][1])
    return valid


def extract_figures(pdf_path, output_dir, max_pages=15, dpi=250, include_caption=False):
    """主流程：整页渲染 + pdfplumber 版面分析 + PyMuPDF 精确裁切"""
    fig_dir = Path(output_dir) / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)

    figures = []
    stats = {"full_renders": 0, "cropped": 0, "pages": 0}

    fitz_doc = fitz.open(pdf_path)
    plumber_doc = pdfplumber.open(pdf_path)

    total_pages = min(max_pages, len(fitz_doc))
    section_map = detect_sections(fitz_doc, total_pages)

    for page_num in range(total_pages):
        page_idx = page_num + 1
        stats["pages"] += 1

        # 1. 整页渲染
        fitz_page = fitz_doc[page_num]
        try:
            pix = fitz_page.get_pixmap(dpi=dpi)
            full_bytes = pix.tobytes("png")
            full_fname = f"page_{page_idx}_full.png"
            (fig_dir / full_fname).write_bytes(full_bytes)
            stats["full_renders"] += 1
            full_img = Image.open(BytesIO(full_bytes))
            figures.append({
                "page": page_idx, "filename": full_fname,
                "path": str(fig_dir / full_fname), "type": "page_full",
                "width": full_img.width, "height": full_img.height,
                "label": None, "caption": "", "section": section_map.get(page_num),
            })
        except Exception as e:
            print(f"  [警告] 第{page_idx}页渲染失败: {e}")
            continue

        # 2. pdfplumber 版面分析 → 精确裁切
        plumb_page = plumber_doc.pages[page_num]
        page_w = float(plumb_page.width)
        page_h = float(plumb_page.height)
        text_words = plumb_page.extract_words()
        regions = get_figure_regions_pdfplumber(
            plumb_page, page_w, page_h, text_words, include_caption=include_caption
        )

        for i, region in enumerate(regions[:6]):
            try:
                bbox = region["bbox"]
                scale_x = full_img.width / page_w
                scale_y = full_img.height / page_h
                crop_box = (
                    int(bbox[0] * scale_x),
                    int(bbox[1] * scale_y),
                    int(bbox[2] * scale_x),
                    int(bbox[3] * scale_y),
                )
                cropped = full_img.crop(crop_box)
                if cropped.width < MIN_FIG_W or cropped.height < MIN_FIG_H:
                    continue
                if cropped.width > 2000:
                    ratio = 2000 / cropped.width
                    cropped = cropped.resize((2000, int(cropped.height * ratio)), Image.LANCZOS)

                crop_fname = f"page_{page_idx}_figure_{i + 1}.png"
                cropped.save(str(fig_dir / crop_fname), "PNG", optimize=True)
                stats["cropped"] += 1
                figures.append({
                    "page": page_idx, "filename": crop_fname,
                    "path": str(fig_dir / crop_fname), "type": "figure_crop",
                    "width": cropped.width, "height": cropped.height,
                    "label": region.get("label"),
                    "caption": region.get("caption", ""),
                    "section": section_map.get(page_num),
                })
            except Exception:
                continue

    fitz_doc.close()
    plumber_doc.close()
    return {"figures": figures, "stats": stats}


def main():
    parser = argparse.ArgumentParser(description="PDF 图表裁切提取器（pdfplumber+PyMuPDF）")
    parser.add_argument("pdf_path", help="PDF 文件路径")
    parser.add_argument("--output", "-o", required=True, help="输出目录")
    parser.add_argument("--max-pages", type=int, default=15)
    parser.add_argument("--dpi", type=int, default=250)
    parser.add_argument(
        "--include-caption", action="store_true",
        help="把原题注一并裁入（默认排除；仅用户明确要求时使用）",
    )

    args = parser.parse_args()
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    if not Path(args.pdf_path).exists():
        print(json.dumps({"error": f"PDF not found: {args.pdf_path}"}, ensure_ascii=False))
        return

    print("🖼️  图表裁切提取（pdfplumber+PyMuPDF）...")
    result = extract_figures(
        args.pdf_path, str(output_dir), args.max_pages, args.dpi,
        include_caption=args.include_caption,
    )
    s = result["stats"]
    print(f"   → 整页渲染 {s['full_renders']} 页, 精确裁切 {s['cropped']} 张图表")

    # 写出摘要（含图表清单与章节对应关系）
    summary = {
        "pdf_path": args.pdf_path,
        "version": "v3-migrated",
        "figure_stats": s,
        "figures": result["figures"],
    }
    summary_path = output_dir / "extraction_summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")

    # 仅列出裁切图表（供后续 AI 对应关键结论使用）
    crops = [f for f in result["figures"] if f["type"] == "figure_crop"]
    print("\n✅ 图表裁切完成！")
    for f in crops:
        loc = f.get("section") or "（未定位章节）"
        lab = f.get("label") or "（无编号）"
        print(f"   {f['filename']}  ·  {lab}  ·  第{f['page']}页  ·  {loc}")
    print(f"\n摘要文件: {summary_path}")


if __name__ == "__main__":
    main()
