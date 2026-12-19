# -*- coding: utf-8 -*-
"""Paper-Reader 可选增强分支：MinerU 预解析（自托管服务）。

用途
----
把「正文抽取 / 表格读数 / 一图多子图归组」三件事交给 MinerU，产出规整中间件，
供 SKILL.md 的 Step 1 直接消费；**图片裁切仍然由 PyMuPDF 完成**（服务端只给框、不给像素）。

定位
----
可选增强，**不是替代品**。主流程不调用本脚本；不可达时全程退回 pdfplumber / fitz 链路，
不产生任何副作用。

服务地址
--------
通过环境变量 `PAPER_READER_MINERU_URL` 或命令行 `--url` 传入；
不配置时脚本保持离线，不发起任何网络请求。地址没有硬编码默认值。

用法
----
    # 只探活（check_env.py --parser 内部就是调这个）
    python mineru_parse.py --probe --json

    # 完整流程：上传 → 解析 → 落盘中间件
    python mineru_parse.py <pdf路径> --out <输出目录>

    # 指定档位 / 保留原始返回
    python mineru_parse.py <pdf路径> --out <dir> --tier standard --keep-raw

    # 指定服务地址（也可通过环境变量 PAPER_READER_MINERU_URL）
    python mineru_parse.py --probe --json --url http://mineru.example:8000

产物（<out> 目录下）
--------------------
    mineru.middle.json   服务端原始 middle_json（schema docvortex.middle 2.0）
    mineru.md            markdown 原文（含 base64 图，体积大）
    mineru_clean.md      清洗后正文：剥掉误标粗体、图片换成 ![](#fig-N)、去掉页眉页码页脚
    mineru_blocks.json   规整块列表：bbox 已换算成 pt，带 type / 阅读序号 / 是否正文
    mineru_tables.json   表格：图号 + 题注 + pt 框 + HTML（含 rowspan/colspan）+ 表注
    mineru_figures.json  图：按主题注归组的子图集合 + 并集 pt 框（供 fitz 裁切做初值）
    mineru_manifest.txt  人可读摘要

退出码
------
    0 = 成功
    2 = 服务不可达（调用方应静默回退现有链路）
    3 = 上传或解析失败
    4 = 参数错误 / 输入文件不存在
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

# ---------------------------------------------------------------- 服务地址
def _resolve_url(url=None):
    """解析服务地址：显式参数 > PAPER_READER_MINERU_URL；都没有则报错。"""
    value = (url or os.environ.get("PAPER_READER_MINERU_URL") or "").strip()
    if not value:
        raise RuntimeError(
            "未配置 MinerU 服务地址，请设置 PAPER_READER_MINERU_URL 或传 --url"
        )
    return value.rstrip("/")

DEFAULT_TIER = "standard"          # flash 丢表格与公式，advanced 把表降级成管道表
DEFAULT_FORMATS = ["markdown", "middle_json"]
UA = "MinerU-PaperReader/1.0"

# 视为「正文」的块类型（其余类型默认丢弃）
BODY_TYPES = ("text", "doc_title", "paragraph_title", "equation")
# 直接丢弃的噪声类型
DROP_TYPES = ("header", "page_number", "page_footnote", "footer")
# 参考文献单独成组，不进正文
REF_TYPES = ("ref_text",)
# 宽或高小于该值（pt）的图块视为装饰图标（logo / "Check for updates"），不参与分组
MIN_FIG_PT = 60.0
# 建议裁切框的四向外扩量（pt）
CLIP_PAD = 4.0

_CAPTION_KINDS = ("chart_caption", "image_caption", "table_caption")
_FIG_LABEL = re.compile(r"(?:^|\b)(?:Fig(?:ure)?\.?)\s*(\d+)\s*[.|:]", re.I)
_TAB_LABEL = re.compile(r"(?:^|\b)Table\s*(\d+)\s*[.|:]", re.I)


# ---------------------------------------------------------------- HTTP 层
def _curl(method, url, data=None, ctype=None, timeout=120):
    """urllib 被服务端 403 时的兜底通道（服务端会拒掉默认 User-Agent）。"""
    exe = shutil.which("curl")
    if not exe:
        raise RuntimeError("urllib 被拒且系统无 curl，无法继续")
    cmd = [exe, "-sS", "-m", str(timeout), "-X", method, url]
    if ctype:
        cmd += ["-H", "Content-Type: " + ctype]
    tmp = None
    try:
        if data is not None:
            if isinstance(data, (bytes, bytearray)) and len(data) > 4096:
                import tempfile
                fd, tmp = tempfile.mkstemp(suffix=".bin")
                with os.fdopen(fd, "wb") as f:
                    f.write(data)
                cmd += ["--data-binary", "@" + tmp]
            else:
                cmd += ["--data-binary", "@-"]
        p = subprocess.run(cmd, input=(None if tmp else data),
                           capture_output=True, timeout=timeout + 10)
        return 0 if p.returncode == 0 else p.returncode, p.stdout
    finally:
        if tmp and os.path.exists(tmp):
            os.unlink(tmp)


def http(method, path, data=None, ctype=None, timeout=120, url=None):
    """返回 (status, body_bytes)。优先 urllib（带自定义 UA），403/异常时回退 curl。"""
    base = _resolve_url(url)
    full = base + path
    headers = {"User-Agent": UA}
    if ctype:
        headers["Content-Type"] = ctype
    req = urllib.request.Request(full, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        body = e.read()
        if e.code in (401, 403):
            code, out = _curl(method, full, data, ctype, timeout)
            if code == 0:
                return 200, out
        return e.code, body
    except Exception:
        code, out = _curl(method, full, data, ctype, timeout)
        return (200 if code == 0 else code), out


def _json(body):
    try:
        return json.loads(body.decode("utf-8"))
    except Exception:
        return None


# ---------------------------------------------------------------- 三个动作
def probe(url=None, timeout=4):
    """探活。返回 dict：{ok, url, version, output_formats, sources, error}"""
    try:
        resolved = _resolve_url(url)
    except Exception as e:
        return {"ok": False, "url": None, "version": None,
                "output_formats": [], "sources": [], "error": str(e)}
    info = {"ok": False, "url": resolved, "version": None,
            "output_formats": [], "sources": [], "error": None}
    try:
        st, body = http("GET", "/v1/health", timeout=timeout, url=url)
        d = _json(body)
        if st == 200 and isinstance(d, dict) and d.get("status") == "ok":
            info["ok"] = True
            info["version"] = d.get("version")
            feat = d.get("features") or {}
            info["output_formats"] = feat.get("output_formats") or []
            info["sources"] = feat.get("sources") or []
        else:
            info["error"] = "health 返回 %s" % st
    except Exception as e:
        info["error"] = "%s: %s" % (type(e).__name__, e)
    return info


def upload(pdf_path, url=None, timeout=300):
    """三步上传，返回 (file_id, 元信息)。"""
    size = os.path.getsize(pdf_path)
    h = hashlib.sha256()
    with open(pdf_path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    sha = h.hexdigest()

    payload = {"filename": os.path.basename(pdf_path), "bytes": size,
               "mime_type": "application/pdf", "purpose": "parse", "sha256sum": sha}
    st, body = http("POST", "/v1/uploads", json.dumps(payload).encode(), "application/json", 30, url)
    d = _json(body)
    if st != 200 or not isinstance(d, dict):
        raise RuntimeError("create_upload 失败 (%s): %s" % (st, body[:300]))
    uid = d["id"]

    # 服务端按 sha256 去重：同一文件二次提交会直接返回 status=completed 的 upload，
    # 此时再 PUT 会报 409 upload_already_terminal，必须跳过上传步骤直接复用。
    reused = (d.get("status") == "completed")
    if reused:
        fid = (d.get("file") or {}).get("id")
        if not fid:   # 回执里没带 file 对象时补一次详情
            st2, b2 = http("GET", "/v1/uploads/%s" % uid, timeout=30, url=url)
            d2 = _json(b2) or {}
            fid = (d2.get("file") or {}).get("id")
        if not fid:
            raise RuntimeError("upload 已存在但取不到 file id: %s" % body[:300])
        return fid, {"bytes": size, "sha256": sha, "upload_id": uid, "reused": True}

    # Content-Type 必须用服务端回执里 upload_headers 给的值
    ct = (d.get("upload_headers") or {}).get("Content-Type") or "application/pdf"
    with open(pdf_path, "rb") as f:
        blob = f.read()
    st, body = http("PUT", "/v1/uploads/%s/content" % uid, blob, ct, timeout, url)
    if st != 200:
        raise RuntimeError("put_content 失败 (%s): %s" % (st, body[:300]))

    st, body = http("POST", "/v1/uploads/%s/complete" % uid,
                    json.dumps({"sha256sum": sha}).encode(), "application/json", 60, url)
    d = _json(body)
    if st != 200 or not isinstance(d, dict):
        raise RuntimeError("complete 失败 (%s): %s" % (st, body[:300]))
    fid = (d.get("file") or {}).get("id") or d.get("id")
    if not fid:
        raise RuntimeError("complete 未返回 file id: %s" % body[:300])
    return fid, {"bytes": size, "sha256": sha, "upload_id": uid, "reused": False}


def parse(file_id, tier=DEFAULT_TIER, formats=None, url=None, timeout=600):
    payload = {"files": [{"source": {"type": "file_id", "file_id": file_id}}],
               "tier": tier, "ocr_mode": "auto",
               "output_formats": list(formats or DEFAULT_FORMATS)}
    t0 = time.time()
    st, body = http("POST", "/v1/file_parse", json.dumps(payload).encode(),
                    "application/json", timeout, url)
    dt = time.time() - t0
    d = _json(body)
    if st != 200 or not isinstance(d, dict):
        raise RuntimeError("file_parse 失败 (%s): %s" % (st, body[:300]))
    return d, dt


# ---------------------------------------------------------------- 规整中间件
def _page_pt(middle, page_idx):
    """从 extensions.docvortex_layout 取页面 pt 尺寸，取不到则退回 A4。"""
    lay = ((middle.get("extensions") or {}).get("docvortex_layout") or {}).get("pages") or []
    for p in lay:
        if p.get("page_idx") == page_idx:
            return float(p.get("width_pt") or 595.276), float(p.get("height_pt") or 793.701)
    return 595.276, 793.701


def _to_pt(bbox, w, h):
    """归一化 [0,1] → pt。负数/超界一律夹回页内。"""
    if not bbox or len(bbox) != 4:
        return None
    x0, y0, x1, y1 = bbox
    return [round(max(0.0, x0) * w, 2), round(max(0.0, y0) * h, 2),
            round(min(1.0, x1) * w, 2), round(min(1.0, y1) * h, 2)]


def _plain(content):
    """把 content 数组拍平成纯文本。"""
    if isinstance(content, str):
        return content
    out = []
    for c in content or []:
        if isinstance(c, dict):
            v = c.get("content")
            if isinstance(v, str):
                out.append(v)
            elif isinstance(v, list):
                out.append(_plain(v))
    return "".join(out).strip()


def _caption_text(content):
    """取 caption 里的文字（caption 的 content 是再一层的数组）。"""
    if isinstance(content, str):
        return content.strip()
    out = []
    for c in content or []:
        if isinstance(c, dict):
            v = c.get("content")
            if isinstance(v, str):
                out.append(v)
            elif isinstance(v, list):
                out.append(_plain(v))
    return " ".join(x for x in out if x).strip()


def build_blocks(middle):
    """规整块列表：pt 坐标 + 分类标签，保持服务端给的阅读序号。"""
    blocks = []
    for pg in middle.get("pages") or []:
        pi = pg.get("page_idx", 0)
        w, h = _page_pt(middle, pi)
        for b in pg.get("blocks") or []:
            t = b.get("type")
            text = ""
            if t in ("text", "doc_title", "paragraph_title", "ref_text"):
                text = _plain(b.get("content"))
            elif t == "equation":
                c = b.get("content")
                text = c if isinstance(c, str) else _plain(c)
            elif t in ("chart", "image", "table"):
                for sub in b.get("content") or []:
                    if isinstance(sub, dict) and sub.get("type") in _CAPTION_KINDS:
                        text += _caption_text(sub.get("content")) + " "
                text = text.strip()
            blocks.append({
                "page": pi + 1,                 # 1-based，与 fitz 页码口径一致
                "page_idx": pi,                 # 0-based，给 fitz d[pno] 用
                "page_pt": [w, h],
                "index": b.get("index"),
                "type": t,
                "level": b.get("level"),
                "bbox_pt": _to_pt(b.get("bbox"), w, h),
                "is_body": t in BODY_TYPES,
                "is_noise": t in DROP_TYPES,
                "is_ref": t in REF_TYPES,
                "text": text,
            })
    blocks.sort(key=lambda x: (x["page_idx"], x["index"] if x["index"] is not None else 0))
    return blocks


def build_tables(middle):
    """表格：图号 / 题注 / pt 框 / HTML / 表注。HTML 保留 rowspan、colspan。

    注意「题注串块」：相邻两表的题注可能被并进同一个 table block
    （实测出现 `Table 3` → 标题 → `Table 4` → 标题 四个 caption 挤在一块，
    而真正的 Table 4 表体在下一个 block 里且自己没有编号）。
    因此只认**第一个** caption 的编号作为本表编号，其后出现的编号记为 next_hint
    传给下一张表，绝不让它覆盖本表编号。
    """
    tables = []
    prev_hint = None
    for pg in middle.get("pages") or []:
        pi = pg.get("page_idx", 0)
        w, h = _page_pt(middle, pi)
        for b in pg.get("blocks") or []:
            if b.get("type") != "table":
                continue
            label, caption, html, footnotes, next_hint = None, [], "", [], None
            seen_first = False
            for sub in b.get("content") or []:
                st = sub.get("type")
                if st == "table_caption":
                    txt = _caption_text(sub.get("content"))
                    m = re.match(r"^Table\s*(\d+)\s*$", txt, re.I) or _TAB_LABEL.match(txt)
                    if m and not seen_first and label is None:
                        label = "Table %s" % m.group(1)
                        seen_first = True
                    elif m:
                        next_hint = "Table %s" % m.group(1)   # 属于下一张表
                    else:
                        caption.append(txt)
                        seen_first = True
                elif st == "table_body":
                    html = sub.get("content") if isinstance(sub.get("content"), str) else ""
                elif st == "table_footnote":
                    footnotes.append(_caption_text(sub.get("content")))
            if not label and not caption and not html:
                continue
            if label is None and prev_hint:          # 承接上一张表串过来的编号
                label = prev_hint
            prev_hint = next_hint
            cap_txt = " ".join(x for x in caption if x).strip()

            # 如实标注识别质量：服务端并不总是把编号认出来，下游需要知道哪些要人工核对
            warn = []
            if label is None:
                warn.append("无编号·需人工核对")
            if re.match(r"^\(?[a-h]\)?$", cap_txt):
                warn.append("疑似子图被误判为表")
            if re.match(r"^\(?continued\)?$", cap_txt, re.I):
                warn.append("跨页续表")
            if html.count("<tr") < 2:
                warn.append("表体仅 %d 行·疑似误判" % html.count("<tr"))

            tables.append({
                "label": label,
                "page": pi + 1,
                "page_idx": pi,
                "caption": cap_txt,
                "footnotes": footnotes,
                "bbox_pt": _to_pt(b.get("bbox"), w, h),
                "html": html,
                "has_rowspan": ('rowspan' in html),
                "has_colspan": ('colspan' in html),
                "warn": warn,
            })
    return tables


def build_figures(middle):
    """按主题注 `Fig. N.` 把子图聚成一个 figure，并给出并集 pt 框。

    服务端给的是**子图级**框（Fig.1 会被拆成 (a)~(i) 九块），且主题注的位置不固定：
      - 多数期刊：题注在整幅图**下方** → 题注挂在最后一个子图块上，或独立成 text 块；
      - 少数版式：题注在图**上方**。
    因此用「子图先攒、遇题注结组」的做法：
      无主题注的图块进 pending；一旦遇到题注，就把 pending + 该块合成一组；
      若题注先于图块出现（pending 为空），记作 hint 交给紧随其后的图块。
    题注可能是 `chart_caption` / `image_caption`，也可能是普通 `text` 段落
    （实测本文 Fig.7 就属于后者），两类都要认。
    并集框只作 fitz 裁切的**初值**：不含题注。下游默认把下界停在题注首行上方 4pt；仅在用户明确要求保留题注时，再按 caption_bbox_pt 下延到题注末行并留 4~8pt 余量。
    """
    figs, pending, hint = [], [], None

    def _flush_group(members, label, page_idx, page, caption, cap_box):
        box = None
        for mem in members:
            bb = mem["bbox_pt"]
            if not bb:
                continue
            box = bb[:] if box is None else [min(box[0], bb[0]), min(box[1], bb[1]),
                                             max(box[2], bb[2]), max(box[3], bb[3])]
        figs.append({
            "label": label, "page": page, "page_idx": page_idx, "caption": caption,
            "members": members,
            "bbox_pt": [round(v, 2) for v in box] if box else None,
            "caption_bbox_pt": [round(v, 2) for v in cap_box] if cap_box else None,
            "member_count": len(members),
        })

    for pg in middle.get("pages") or []:
        pi = pg.get("page_idx", 0)
        w, h = _page_pt(middle, pi)
        blocks = sorted(pg.get("blocks") or [],
                        key=lambda x: (x.get("index") if x.get("index") is not None else 0))
        for b in blocks:
            bt = b.get("type")
            if bt in ("chart", "image"):
                box = _to_pt(b.get("bbox"), w, h)
                # 装饰性小图标（"Check for updates"、logo）低于阈值直接丢弃
                if box and (box[2] - box[0] < MIN_FIG_PT or box[3] - box[1] < MIN_FIG_PT):
                    continue
                main_cap, sub_cap, cap_box = None, "", None
                for sub in b.get("content") or []:
                    if isinstance(sub, dict) and sub.get("type") in ("chart_caption", "image_caption"):
                        txt = _caption_text(sub.get("content"))
                        if _FIG_LABEL.search(txt):
                            main_cap = txt
                            cap_box = _to_pt(sub.get("bbox"), w, h)
                        else:
                            sub_cap = (sub_cap + " " + txt).strip()
                member = {"page_idx": pi, "index": b.get("index"), "type": bt,
                          "bbox_pt": box, "sub_caption": sub_cap}
                label_src, lb_box = main_cap, cap_box
                if not label_src and hint:
                    label_src, lb_box, hint = hint[0], hint[1], None
                if label_src:
                    m = _FIG_LABEL.search(label_src)
                    _flush_group(pending + [member],
                                 ("Fig. %s" % m.group(1)) if m else None,
                                 pi, pi + 1, label_src, lb_box)
                    pending = []
                else:
                    pending.append(member)
                continue

            # 普通正文段落里也可能藏着主题注（实测 Fig.7）
            if bt == "text":
                txt = _plain(b.get("content"))
                m = re.match(r"^\s*Fig(?:ure)?\.?\s*(\d+)\s*\.\s", txt)
                if m and len(txt) > 40:
                    lbl = "Fig. %s" % m.group(1)
                    tbox = _to_pt(b.get("bbox"), w, h)
                    if pending:
                        _flush_group(pending, lbl, pi, pi + 1, txt, tbox)
                        pending = []
                    else:
                        hint = (txt, tbox)     # 题注在图上方，留给下一块
                continue

            # 表格打断图块的累积，避免把两页的两个图并成一组。
            # 但「子图被误判成表」的块不能打断——实测 p10 的 (a)/(b) 把 Fig.7 切成两半。
            if bt == "table":
                cap_t = " ".join(_caption_text(s.get("content"))
                                 for s in (b.get("content") or [])
                                 if isinstance(s, dict) and s.get("type") == "table_caption").strip()
                body_t = ""
                for s in b.get("content") or []:
                    if isinstance(s, dict) and s.get("type") == "table_body" and isinstance(s.get("content"), str):
                        body_t = s["content"]
                        break
                if re.match(r"^\(?[a-h]\)?$", cap_t) or body_t.count("<tr") < 2:
                    continue          # 可疑误判，视同不存在
                if pending:
                    _flush_group(pending, None, pi, pi + 1, "", None)
                    pending = []
                hint = None

        if pending:          # 换页即结算，避免跨页误并
            _flush_group(pending, None, pi, pi + 1, "", None)
            pending = []

    for f in figs:
        f["member_count"] = len(f["members"])
        f["column"], f["suggest_clip_pt"] = _suggest_clip(f, _page_pt(middle, f["page_idx"]))
        f["warn"] = [] if f["label"] else ["无主题注·需人工定号"]
    return figs


def _suggest_clip(figs, page_pt):
    """根据图并集与题注框给出建议裁切框，并夹回所在栏。

    MinerU 的图 bbox 只框绘图区，**不含坐标轴标签与题注的横向范围**——
    实测 Fig.2 / Fig.4 直接外扩 4pt 会把 `(a)` 和题注首尾字母切掉。
    因此横向取「图并集 ∪ 题注」后再夹回所在栏。纵向默认只取图并集，
    **不把题注纳入**；只有需要保留原题注的调用方，才按 caption_bbox_pt 自行下延。

    单栏夹取用页宽比例而非写死 306：左栏上界 0.495W、右栏下界 0.505W，
    中间 1% 留作栏缝缓冲。跨栏图不夹。
    """
    w, h = page_pt
    fig = figs.get("bbox_pt")
    cap = figs.get("caption_bbox_pt")
    if not fig:
        return None, None
    LEFT_EDGE, RIGHT_EDGE = 0.495 * w, 0.505 * w
    if fig[2] <= LEFT_EDGE:
        col = "left"
    elif fig[0] >= RIGHT_EDGE:
        col = "right"
    else:
        col = "span"

    x0, y0, x1, y1 = fig
    if cap:
        x0, x1 = min(x0, cap[0]), max(x1, cap[2])
    x0, y0, x1, y1 = x0 - CLIP_PAD, y0 - CLIP_PAD, x1 + CLIP_PAD, y1 + CLIP_PAD
    if col == "left":
        x0, x1 = max(0.0, x0), min(x1, LEFT_EDGE + 6)
    elif col == "right":
        x0, x1 = max(x0, RIGHT_EDGE - 6), min(x1, w)
    else:
        x0, x1 = max(0.0, x0), min(x1, w)
    return col, [round(max(0.0, x0), 2), round(max(0.0, y0), 2),
                 round(min(w, x1), 2), round(min(h, y1), 2)]


def clean_markdown(md):
    """剥掉误标粗体与页眉页脚段落，把 base64 图换成占位引用。

    服务端对本文 PDF 的 bold 误标率达 67.9%，正文每段都包了 **...**，
    不清洗会让下游生成全篇加粗的页面，因此这里统一剥离。
    """
    txt = re.sub(r"!\[[^\]]*\]\(data:image/[a-z]+;base64,[A-Za-z0-9+/=]+\)",
                 "<!-- 图:见 mineru_figures.json -->", md)
    txt = re.sub(r"<small><span class=\"docvortex-page-footnote\"[^>]*>.*?</span></small>\s*", "", txt, flags=re.S)
    # 只保留成对且居中的粗体（**词** 这类短强调），整段粗体一律拆掉
    def _unbold(m):
        inner = m.group(1)
        return m.group(0) if len(inner) <= 40 else inner
    txt = re.sub(r"\*\*([^*]+)\*\*", _unbold, txt)
    txt = re.sub(r"\n{3,}", "\n\n", txt)
    return txt.strip() + "\n"


def write_manifest(path, info, blocks, tables, figs, raw, dt):
    W = 27
    lines = []
    lines.append("MinerU 预解析清单")
    lines.append("=" * 66)
    lines.append("服务地址      : %s" % info["url"])
    lines.append("服务版本      : %s" % info.get("version"))
    lines.append("档位 / 模式   : %s / %s" % (info.get("tier"), info.get("parse_mode")))
    lines.append("耗时          : %.1f s" % dt)
    lines.append("页数          : %s" % raw.get("page_count"))
    lines.append("")
    from collections import Counter
    cnt = Counter(b["type"] for b in blocks)
    lines.append("块类型统计    : " + ", ".join("%s %d" % (k, v) for k, v in cnt.most_common()))
    lines.append("")
    lines.append("-" * 66)
    lines.append("表格（%d 张，含合并单元格的会标 span）" % len(tables))
    lines.append("-" * 66)
    for t in tables:
        bb = t["bbox_pt"] or [0, 0, 0, 0]
        span = "/".join(filter(None, ["rowspan" if t["has_rowspan"] else "",
                                      "colspan" if t["has_colspan"] else ""])) or "无合并"
        lines.append("%-10s p%-3s 框[%6.1f %6.1f %6.1f %6.1f]  %s" %
                     (t["label"] or "(无号)", t["page"], bb[0], bb[1], bb[2], bb[3], span))
        if t.get("warn"):
            lines.append("%*s! %s" % (W, "", " / ".join(t["warn"])))
        lines.append("%*s%s" % (W, "", (t["caption"] or "")[:70]))
    lines.append("")
    lines.append("-" * 66)
    lines.append("图（%d 组；并集框与建议框均不含题注，仅供 fitz 定框做初值）" % len(figs))
    lines.append("-" * 66)
    for f in figs:
        bb = f["bbox_pt"] or [0, 0, 0, 0]
        sc = f.get("suggest_clip_pt") or [0, 0, 0, 0]
        lines.append("%-10s p%-3s 子图 %d 个  并集[%6.1f %6.1f %6.1f %6.1f]" %
                     (f["label"] or "(无号)", f["page"], f["member_count"], bb[0], bb[1], bb[2], bb[3]))
        lines.append("%*s建议框[%6.1f %6.1f %6.1f %6.1f]  %s 栏" %
                     (W, "", sc[0], sc[1], sc[2], sc[3], f.get("column") or "?"))
        if f.get("warn"):
            lines.append("%*s! %s" % (W, "", " / ".join(f["warn"])))
        if f["caption"]:
            lines.append("%*s%s" % (W, "", f["caption"][:70]))
    lines.append("")
    lines.append("提示：图片像素必须由 PyMuPDF 以 300dpi 渲染，服务端内嵌图仅约 150dpi 且已被拆成子图。")
    lines.append("      默认直接取「建议框」（不含题注）；若需原题注，再按 caption_bbox_pt 下延到题注末行。")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


# ---------------------------------------------------------------- 主流程
def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    ap = argparse.ArgumentParser(description="MinerU 预解析（Paper-Reader 可选增强分支）")
    ap.add_argument("pdf", nargs="?", help="待解析 PDF 路径")
    ap.add_argument("--out", help="输出目录（默认与 PDF 同级的 mineru_out/）")
    ap.add_argument("--tier", default=DEFAULT_TIER,
                    choices=["flash", "basic", "standard", "advanced"],
                    help="解析档位，默认 standard（flash 丢表格与公式，advanced 会把表降级成管道表）")
    ap.add_argument("--probe", action="store_true", help="只探活，不解析")
    ap.add_argument("--json", action="store_true", help="探活时输出 JSON")
    ap.add_argument("--keep-raw", action="store_true", help="保留服务端原始返回 dump")
    ap.add_argument("--url", default=None,
                    help="MinerU 服务地址（默认读 PAPER_READER_MINERU_URL）")
    a = ap.parse_args()

    if a.probe:
        info = probe(a.url)
        if a.json:
            print(json.dumps(info, ensure_ascii=False))
        else:
            print("[MinerU] %s" % (info["url"] or "(未配置)"))
            print("  可达    : %s" % ("是" if info["ok"] else "否 (%s)" % info["error"]))
            if info["ok"]:
                print("  版本    : %s" % info["version"])
                print("  输出格式: %s" % ", ".join(info["output_formats"]))
                print("  输入源  : %s" % ", ".join(info["sources"]))
        return 0 if info["ok"] else 2

    if not a.pdf:
        ap.error("需要 PDF 路径（或用 --probe 只探活）")
    pdf = a.pdf
    if not os.path.isfile(pdf):
        print("[错误] 文件不存在: %s" % pdf, file=sys.stderr)
        return 4

    out = a.out or os.path.join(os.path.dirname(os.path.abspath(pdf)), "mineru_out")
    os.makedirs(out, exist_ok=True)

    info = probe(a.url)
    if not info["ok"]:
        print("[MinerU] 不可达（%s）—— 请回退 pdfplumber/fitz 链路" % info["error"], file=sys.stderr)
        return 2

    try:
        t_up = time.time()
        fid, meta = upload(pdf, a.url)
        up_dt = time.time() - t_up
        print("[1/3] 上传%s %.1fs  file_id=%s" %
              ("复用（sha256 命中）" if meta.get("reused") else "完成", up_dt, fid))
        res, dt = parse(fid, a.tier, DEFAULT_FORMATS, a.url)
    except Exception as e:
        print("[错误] %s" % e, file=sys.stderr)
        return 3

    fdesc = (res.get("files") or [{}])[0]
    if fdesc.get("status") != "completed":
        print("[错误] 解析未完成，状态=%s  %s" % (fdesc.get("status"), fdesc.get("error")), file=sys.stderr)
        return 3
    content = fdesc.get("content") or {}
    md = content.get("markdown") or ""
    middle = content.get("middle_json")
    if isinstance(middle, str):
        middle = json.loads(middle)
    if not isinstance(middle, dict):
        print("[错误] 返回里没有 middle_json（检查 output_formats）", file=sys.stderr)
        return 3
    print("[2/3] 解析完成 %.1fs  markdown %.1f KB  middle_json %.1f KB" %
          (dt, len(md) / 1024.0, len(json.dumps(middle)) / 1024.0))

    blocks = build_blocks(middle)
    tables = build_tables(middle)
    figs = build_figures(middle)
    doc = (middle.get("metadata") or {}).get("document") or {}
    ext = (middle.get("extensions") or {}).get("mineru") or {}
    src = {"url": info["url"], "version": info["version"], "tier": a.tier,
           "parse_mode": ext.get("parse_mode"), "elapsed_s": round(dt, 1),
           "page_count": doc.get("page_count"), "sha256": meta["sha256"],
           "file_id": fid, "bytes": meta["bytes"]}

    def dump(name, obj):
        with open(os.path.join(out, name), "w", encoding="utf-8") as f:
            f.write(obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, indent=1))

    dump("mineru.middle.json", middle)
    dump("mineru.md", md)
    dump("mineru_clean.md", clean_markdown(md))
    dump("mineru_blocks.json", {"source": src, "blocks": blocks})
    dump("mineru_tables.json", {"source": src, "tables": tables})
    dump("mineru_figures.json", {"source": src, "figures": figs})
    write_manifest(os.path.join(out, "mineru_manifest.txt"), src, blocks, tables, figs, doc, dt)
    if a.keep_raw:
        dump("mineru_raw.json", res)

    n_body = sum(1 for b in blocks if b["is_body"])
    print("[3/3] 中间件已写入 %s" % out)
    print("      正文块 %d / 表格 %d 张 / 图 %d 组（子图 %d）/ 丢弃噪声 %d" %
          (n_body, len(tables), len(figs), sum(f["member_count"] for f in figs),
           sum(1 for b in blocks if b["is_noise"])))
    n_warn = sum(1 for t in tables if t.get("warn")) + sum(1 for f in figs if f.get("warn"))
    if n_warn:
        print("      ! %d 项条目级警告（编号缺失 / 疑似误判），见 manifest 中以 ! 开头的行" % n_warn)
    print("      下一步：用 mineru_figures.json 的 suggest_clip_pt 直接定框，fitz 以 300dpi 渲染")
    return 0


if __name__ == "__main__":
    sys.exit(main())
