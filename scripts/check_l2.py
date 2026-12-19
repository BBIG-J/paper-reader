# -*- coding: utf-8 -*-
"""Paper-Reader L2 逐项口径表校验（23 项，第 17/18/22 项交渲染层）

用法：
    python check_l2.py <html> <mineru_clean.md> [--evidence=evidence.json]
                        [--allow-no-evidence] [--terms=...]

设计纪律（照 L1 通则）：
  · 期望值全部按生成逻辑现算，不硬编码任何单篇数字
  · 窗口一律按块边界切（<figure>…</figure>），不用固定字符窗口
  · 图内数字不在提取全文里硬查，须由 evidence.json 的 figure/table numbers 承载；正文数字回溯查 mineru_clean.md
  · 新任务先跑 check_evidence.py；本脚本会自动读取 HTML 同目录的
    evidence.json，也可用 --evidence=... 显式指定。
  · 默认必须提供台账（缺台账 → 第 23 项 FAIL）；只有核对历史旧页面时，
    才显式加 --allow-no-evidence 降级为 WARN。
"""
import io, os, re, sys, json


def _cli(argv):
    evidence = None
    allow_no_evidence = False
    positional = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a.startswith('--evidence='):
            evidence = a.split('=', 1)[1]
        elif a == '--evidence' and i + 1 < len(argv):
            evidence = argv[i + 1]
            i += 1
        elif a == '--allow-no-evidence':
            allow_no_evidence = True
        elif a.startswith('--'):
            # --terms=... and other option flags are handled below.
            if a.startswith('--terms='):
                pass
            else:
                sys.stderr.write('unknown option ignored: %s\\n' % a)
        else:
            positional.append(a)
        i += 1
    return evidence, positional, allow_no_evidence


_evidence_arg, _positional, _allow_no_evidence = _cli(sys.argv[1:])
if not _positional:
    sys.stderr.write(
        'usage: check_l2.py <html> <mineru_clean.md> [--evidence=evidence.json] '
        '[--allow-no-evidence]\\n'
    )
    sys.exit(2)
HP = _positional[0]
MP = _positional[1] if len(_positional) > 1 else ''
if not _evidence_arg:
    _candidate = os.path.join(os.path.dirname(os.path.abspath(HP)), 'evidence.json')
    if os.path.isfile(_candidate):
        _evidence_arg = _candidate

h = io.open(HP, encoding='utf-8').read()
full = io.open(MP, encoding='utf-8').read() if MP else ''
# 连字符断行归一化（PDF 常见 mov-\ning）
full_n = re.sub(r'-\s*\n\s*', '', full)
full_n = re.sub(r'\s+', ' ', full_n)

ms = re.search(r'<svg class="svg-figure".*?</svg>', h, re.S)
svg = ms.group(0) if ms else ''

rows = []


def rec(no, name, ok, detail):
    if isinstance(ok, str) and ok in ('PASS', 'FAIL', 'WARN'):
        st = ok
    else:
        st = None if ok is None else ('PASS' if ok else 'FAIL')
    rows.append((no, name, st, detail))


# ============ 1–6 SVG 图形计数 ============
n_rect9 = len(re.findall(r'<rect[^>]*rx="9"', svg))
n_circ14 = len(re.findall(r'<circle[^>]*r="14"', svg))
n_poly = svg.count('<polygon')
n_diam = len(re.findall(r'<polygon[^>]*stroke-width="1\.4"', svg))
n_r8 = len(re.findall(r'<rect[^>]*rx="8"', svg))
n_r23 = len(re.findall(r'<rect[^>]*rx="23"', svg))
n_mark = len(re.findall(r'marker-end="url\(#', svg))
n_card = len(re.findall(r'<rect[^>]*height="100"', svg))
n_cardhdr = len(re.findall(r'<rect[^>]*height="22" rx="8"', svg))
_ys = re.findall(r'<rect[^>]*y="([\d.]+)"[^>]*height="100"', svg)
n_grp = len(set(_ys)) or (1 if n_card else 0)

# 图例区 = 顶部含 width="46" height="20" 图例色块的 <g>
# （不能用 y="23"：图例文字基线是 y=27，样例线在 d 属性里，只有色块 y=13 可靠）
leg = None
for gm in re.finditer(r'<g[^>]*>(.*?)</g>', svg, re.S):
    if 'width="46"' in gm.group(1) and 'height="20"' in gm.group(1):
        leg = gm
        break
n_leg_arrow = len(re.findall(r'marker-end="url\(#', leg.group(1))) if leg else 0
n_leg_poly = leg.group(1).count('<polygon') if leg else 0

rec(1, 'rect rx=9（步骤节点）', n_rect9 == n_circ14 and n_rect9 > 0,
    'rx=9 %d / 编号圆 %d' % (n_rect9, n_circ14))
rec(2, 'circle r=14（编号圆）', n_circ14 == n_rect9 and n_circ14 > 0,
    'r=14 %d' % n_circ14)
rec(3, 'polygon = 菱形数 + 1（图例图标）', n_poly == n_diam + n_leg_poly,
    'polygon %d = 菱形 %d + 图例 %d' % (n_poly, n_diam, n_leg_poly))
rec(4, 'rect rx=8 = 分支卡数 × 2', n_r8 == n_card * 2 and n_cardhdr == n_card,
    'rx=8 %d = 卡 %d ×2；色头 %d' % (n_r8, n_card, n_cardhdr))
rec(5, 'rect rx=23 = 2（起止胶囊）', n_r23 == 2, 'rx=23 %d' % n_r23)

# 主干 = (序列长度-1) - 接卡菱形数 + 分支卡数；序列长度 levels 整组算 1
seq_len = n_rect9 + n_diam + n_r23 + n_grp
main_arrows = (seq_len - 1) - n_grp + n_card
loops = n_mark - main_arrows - n_leg_arrow
rec(6, 'marker-end = 主干 + 回路 + 图例箭头',
    n_mark == main_arrows + loops + n_leg_arrow and loops >= 0,
    'marker %d = 主干 %d + 回路 %d + 图例 %d（序列长 %d）'
    % (n_mark, main_arrows, loops, n_leg_arrow, seq_len))

# ============ 7 SVG 之后不得出现步骤列表 ============
# 口径（2026-11-03 修订）：白名单不能只认 contrib/limit —— 实测 29 篇里解释卡类名有
# panel / why / why-grid / card-box / col-card / contrib-box / card / contrib 共 8 种。
# 判据改为三选一：① class 含解释卡关键词 ② 祖先链上有 .two-col（解释卡恒两栏对照）
#                ③ 所在 section 的 h3 标题含「贡献/局限/结论/为什么/取舍/启示/对比」
CARD_KW = ('contrib', 'limit', 'why', 'panel', 'card', 'col-card')
HEAD_KW = ('贡献', '局限', '结论', '为什么', '取舍', '启示', '对比', '可带走', '要打折')
tail = h[ms.end():] if ms else h
first_ol = tail.find('<ol')
bad7, d7 = False, 'SVG 后无 <ol>'
if first_ol >= 0:
    prev = tail[:first_ol]
    cls_prev = re.findall(r'class="([^"]*)"', prev)
    hit_kw = [c for c in cls_prev[-8:] if any(k in c for k in CARD_KW)]
    hit_two = [c for c in cls_prev[-8:] if 'two-col' in c]
    # 最近的 h3/h4 标题
    heads = re.findall(r'<h[34][^>]*>(.*?)</h[34]>', prev, re.S)
    head = re.sub(r'<[^>]+>', '', heads[-1]) if heads else ''
    hit_head = [k for k in HEAD_KW if k in head]
    ok = bool(hit_kw or hit_two or hit_head)
    bad7 = not ok
    d7 = ('首个 <ol> @%d｜卡类名 %s｜two-col %s｜标题「%s」→ %s'
          % (first_ol, hit_kw[:2], bool(hit_two), head[:16], '放行' if ok else '非法'))
rec(7, 'SVG 之后不含步骤列表', not bad7, d7)

# ============ 8 viewBox 数量 ============
n_vb = len(re.findall(r'<svg[^>]*viewBox', svg))
rec(8, 'viewBox == 1（限定 <svg 正则）', n_vb == 1, 'viewBox %d' % n_vb)

# ============ 9 标签平衡 ============
VOID = set('area base br col embed hr img input link meta param source track wbr '
           'path circle rect line polygon polyline use stop image ellipse'.split())
# <script>/<style> 的内容按原始文本处理（浏览器就是这么做的）：
# JS 里的 `i<targets.length` 会被朴素的标签正则当成 <targets> 开标签 → 假 FAIL
_bal = re.sub(r'(<script\b[^>]*>).*?(</script>)', r'\1\2', h, flags=re.S)
_bal = re.sub(r'(<style\b[^>]*>).*?(</style>)', r'\1\2', _bal, flags=re.S)
stack, bad9, msg9 = [], [], ''
for m in re.finditer(r'<(/?)([a-zA-Z][\w:-]*)([^>]*?)(/?)>', _bal):
    close, tag, attr, selfc = m.group(1), m.group(2).lower(), m.group(3), m.group(4)
    if tag in ('!doctype', 'br', 'meta', 'link', 'img', 'input', 'hr'):
        continue
    if tag in VOID or selfc == '/':
        continue
    if close:
        if stack and stack[-1][0] == tag:
            stack.pop()
        else:
            bad9.append('多余 </%s> @%d' % (tag, m.start()))
    else:
        stack.append((tag, m.start()))
if stack:
    bad9.append('未闭合 %s' % [t for t, _ in stack[:5]])
rec(9, 'HTML 标签平衡（void 含 SVG 标签）', not bad9,
    '问题 %d %s' % (len(bad9), bad9[:3]))

# ============ 10 path 坐标越界 ============
vb = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', svg)
VW, VH = (float(vb.group(1)), float(vb.group(2))) if vb else (0, 0)
bad10 = []
for mm in re.finditer(r'<path d="([^"]+)"', svg):
    d = mm.group(1)
    for cm in re.finditer(r'M\s*(-?[\d.]+)[ ,]+(-?[\d.]+)', d):
        x, y = float(cm.group(1)), float(cm.group(2))
        if not (0 <= x <= VW and 0 <= y <= VH):
            bad10.append('M(%.0f,%.0f)' % (x, y))
    for cm in re.finditer(r'(?<![A-Za-z])V\s*(-?[\d.]+)', d):
        y = float(cm.group(1))
        if not (0 <= y <= VH):
            bad10.append('V(%.0f)' % y)
    for cm in re.finditer(r'(?<![A-Za-z])H\s*(-?[\d.]+)', d):
        x = float(cm.group(1))
        if not (0 <= x <= VW):
            bad10.append('H(%.0f)' % x)
rec(10, 'path 坐标越界（按命令语义）', not bad10,
    'viewBox %.0fx%.0f，越界 %d %s' % (VW, VH, len(bad10), bad10[:3]))


# ============ 11 图例横向重叠 ============
def tw(s, fs):
    """粗估文本宽度：CJK 全角 1.0em，其余 0.55em"""
    w = 0.0
    for ch in s:
        w += fs * (1.0 if ord(ch) > 0x2E80 else 0.55)
    return w


items = []
if leg:
    for mm in re.finditer(r'<text x="([\d.]+)" y="([\d.]+)"([^>]*)>(.*?)</text>',
                          leg.group(1), re.S):
        x, y, attr, txt = float(mm.group(1)), float(mm.group(2)), mm.group(3), mm.group(4)
        txt = re.sub(r'<[^>]+>', '', txt).strip()
        if not txt:
            continue
        fs = float(re.search(r'font-size="([\d.]+)"', attr).group(1)) if 'font-size' in attr else 11.0
        w = tw(txt, fs)
        x0 = x - w if 'text-anchor="end"' in attr else x
        items.append((x0, x0 + w, txt))
items.sort()
ov = []
for i in range(len(items) - 1):
    a, b = items[i], items[i + 1]
    if b[0] < a[1] - 0.5:
        ov.append('%s ⨯ %s (%.0f>%.0f)' % (a[2][:8], b[2][:8], a[1], b[0]))
rec(11, '图例项横向不重叠', not ov,
    '%d 项，重叠 %d %s' % (len(items), len(ov), ov[:2]))

# ============ 12 关键数字命中（HTML 转义还原 + 回溯原文） ============
body = re.sub(r'<script.*?</script>', '', h, flags=re.S)
body = re.sub(r'<style.*?</style>', '', body, flags=re.S)
text = re.sub(r'<[^>]+>', ' ', body)
text = text.replace('&gt;', '>').replace('&lt;', '<').replace('&amp;', '&').replace('&nbsp;', ' ')
text = re.sub(r'\s+', ' ', text)

# 有证据台账时，由 check_evidence 统一扫描所有数值形态（整数、百分比、
# 两位小数、多位小数、科学计数法、负值）；只有旧页面才退回三位小数。
_ev = None
if _evidence_arg:
    try:
        import check_evidence as _ce
        _ev = _ce.validate(HP, MP, _evidence_arg)
    except Exception as _exc:
        _ev = {
            'ok': False,
            'errors': ['evidence checker failed: %s' % _exc],
            'warnings': [],
            'stats': {},
        }
if _ev is not None:
    _miss = _ev.get('stats', {}).get('missing_page_numbers', [])
    _num_bad = [
        e for e in _ev.get('errors', [])
        if ('number' in e.lower() or 'numeric' in e.lower())
    ]
    rec(12, '关键数字（全数值形态，evidence）', not _miss and not _num_bad,
        '页面数字缺失 %d %s；台账数值问题 %d %s'
        % (len(_miss), _miss[:5], len(_num_bad), _num_bad[:2]))
else:
    # 三位小数：旧页面兼容口径；新任务必须用 check_evidence.py。
    # 边界守卫：arXiv 编号 2610.28480 里的 "0.284" 只是子串，不算独立三位小数
    nums3 = sorted(set(re.findall(r'(?<![\d.])\d\.\d{3}(?!\d)', text)))
    miss3 = [x for x in nums3 if x not in full_n]
    rec(12, '关键数字命中（旧口径：仅三位小数）', not miss3,
        '三位小数 %d 个，原文缺失 %d %s'
        % (len(nums3), len(miss3), miss3[:5]))

# ============ 13 术语回溯原文 ============
# 术语表必须由调用方按本篇论文指定，禁止内置单篇术语（会产生假 FAIL）
terms = []
for _a in sys.argv[1:]:
    if _a.startswith('--terms='):
        terms = [t.strip() for t in _a.split('=', 1)[1].split(',') if t.strip()]
miss13 = [t for t in terms if t.lower() not in full_n.lower()]
if not terms:
    rec(13, '术语回溯原文（连字符归一化）', 'WARN',
        '未提供术语表，跳过；可用 --terms=A,B,C 指定')
else:
    rec(13, '术语回溯原文（连字符归一化）', not miss13,
        '%d 个术语，缺失 %s' % (len(terms), miss13))

# ============ 14 中文长 token 溢出 ============
LAT = re.compile(r'[A-Za-z0-9][A-Za-z0-9./:_\-@+%,()\[\]]{30,}')
longs = sorted(set(LAT.findall(text)), key=len, reverse=True)
bad14 = [t for t in longs if len(t) >= 60]
rec(14, '拉丁长 token < 60', not bad14,
    '≥60 的 %d 个 %s' % (len(bad14), [t[:40] + '…' for t in bad14[:2]]))

# ============ 15 先图/表、后结论（块边界） ============
CONCL = ('fig-explain', 'conclusion', 'concl', 'key-finding')
figs = re.findall(r'<figure\b.*?</figure>', h, re.S)
bad15 = []
for i, f in enumerate(figs, 1):
    ip = f.find('figure-img')
    cp = min([f.find(c) for c in CONCL if f.find(c) >= 0] or [-1])
    if ip < 0:
        bad15.append('F%d 无 figure-img' % i)
    elif cp < 0:
        bad15.append('F%d 无结论容器' % i)
    elif cp < ip:
        bad15.append('F%d 结论在图上' % i)
rec(15, '先图后结论（figure 块边界）', not bad15,
    '%d 个 figure，问题 %d %s' % (len(figs), len(bad15), bad15[:3]))

# ============ 16 @media 断点数 ============
n_media = len(re.findall(r'@media', h))
bps = re.findall(r'@media[^{]*?(\d+)px', h)
rec(16, '@media 断点 ≥ 1', n_media >= 1,
    '@media %d 个，断点 %s' % (n_media, sorted(set(bps))))

# ============ 17/18 渲染层 ============
rec(17, '破图检测', None, '→ 渲染层 verify_render.py')
rec(18, '三视口溢出', None, '→ 渲染层 verify_render.py')

# ============ 19 fig-label 齐全 ============
n_img = len(re.findall(r'<img[^>]*figure-img|<img', h))
labels = re.findall(r'class="fig-label([^"]*)"', h)
n_figtag = len([c for c in labels if 't' not in c.split()])
n_tabtag = len([c for c in labels if 't' in c.split()])
n_figblock = len(figs)
rec(19, 'fig-label 数 == 图数（不含表）', n_figtag == n_figblock,
    'fig-label %d / figure %d；表标签 %d；<img> %d'
    % (n_figtag, n_figblock, n_tabtag, n_img))

# ============ 20 回路标签 vs 节点框相交 ============
# 节点框 = 步骤 / 起止 / 菱形 / 分支卡
boxes = []
for mm in re.finditer(r'<rect x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)"'
                      r'[^>]*rx="(9|23|8)"', svg):
    x, y, w, hh = map(float, mm.groups()[:4])
    boxes.append((x, y, x + w, y + hh))
for mm in re.finditer(r'<polygon points="([\d.,\s]+)"[^>]*stroke-width="1\.4"', svg):
    pts = [tuple(map(float, p.split(','))) for p in mm.group(1).split()]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    boxes.append((min(xs), min(ys), max(xs), max(ys)))

# 回路标签：fill 属回路色系，且文本以圈号/回退语义开头 —— 用文本内容精确匹配
scan = svg.replace(leg.group(0), '') if leg else svg   # 图例里的「迭代回路」不算回路标签
# 判别口径（2026-11-09 修正）：只看「回路色 fill=#c95a3a」的文本。
# 旧口径用「圈号开头 或 含『回』」判，会把 step 节点的编号字形（①②③…）与含「回」的节点标题
# （如「回放缓冲 B」「自回归窗口」）全部捞进来，实测 13 处假 FAIL——它们的框内相交是理所当然的。
_NUMGLYPH = re.compile(r'^[①②③④⑤⑥⑦⑧⑨⑩]+$')
_LOOP_TXT_ALL = re.findall(
    r'<text x="([\d.]+)" y="([\d.]+)"([^>]*)>([^<]+)</text>', scan, re.S)
LOOP_TXT = [mt for mt in _LOOP_TXT_ALL
            if 'fill="#c95a3a"' in mt[2].lower() and not _NUMGLYPH.match(mt[3].strip())]
hits = []
for x, y, attr, txt in LOOP_TXT:
    if 'text-anchor' in attr and 'end' in attr:
        pass
    x, y = float(x), float(y)
    fs = float(re.search(r'font-size="([\d.]+)"', attr).group(1)) if 'font-size' in attr else 10.5
    w = tw(txt.strip(), fs)
    x0 = x - w if 'text-anchor="end"' in attr else x
    bb = (x0, y - fs * 0.85, x0 + w, y + fs * 0.25)
    for bx in boxes:
        if not (bb[2] <= bx[0] or bb[0] >= bx[2] or bb[3] <= bx[1] or bb[1] >= bx[3]):
            hits.append('%s ⨯ box(%.0f,%.0f)' % (txt.strip()[:10], bx[0], bx[1]))
if not LOOP_TXT:
    rec(20, '回路标签 vs 节点框 不压盖', 'WARN',
        '未识别到 fill=#c95a3a 的回路标签（配色可能不同），请目视复核')
else:
    rec(20, '回路标签 vs 节点框 不压盖', not hits,
        '回路标签 %d 个，压盖 %d %s' % (len(LOOP_TXT), len(hits), hits[:2]))

# ============ 21 静态 / 22 渲染层 ============
n_toc = len(re.findall(r'<div class="toc"[^>]*>', h)) or len(re.findall(r'class="toc"', h))
# Item 21 is about TOC entries only. Count anchors inside the injected TOC
# block, not unrelated in-page links (back-to-top, footnotes, etc.).
toc_match = re.search(
    r'<!--\s*PR-TOC:START\s*-->(.*?)<!--\s*PR-TOC:END\s*-->', h, re.S
)
if not toc_match:
    toc_match = re.search(
        r"""<(?:nav|div)[^>]*\bclass=["'][^"']*\btoc\b[^"']*["'][^>]*>(.*?)</(?:nav|div)>""",
        h, re.S | re.I,
    )
n_toc_a = (
    len(re.findall(r'<a\s[^>]*href="#[^"]+"', toc_match.group(1), re.I))
    if toc_match else 0
)
n_h2 = len(re.findall(r'<h2[^>]*class="[^"]*sec-title', h)) or len(re.findall(r'<h2', h))
n_h3 = len(re.findall(r'<h3[^>]*class="[^"]*\bsub\b', h))
rec(21, '目录条目 ↔ 标题数', n_toc_a == n_h2 + n_h3 and n_toc >= 1,
    '目录链接 %d == h2 %d + h3 %d（渲染层再验锚点存在/唯一）' % (n_toc_a, n_h2, n_h3))
rec(22, '锚点遮挡', None, '→ 渲染层 verify_render.py')

# ============ 23 claim → 证据台账 ============
if _ev is not None:
    _errs = _ev.get('errors', [])
    _st = _ev.get('stats', {})
    rec(23, 'claim → 证据台账', _ev.get('ok'),
        'claim %d / 页面 data-claim %d / 错误 %d %s'
        % (_st.get('claims', 0), _st.get('page_claim_ids', 0),
           len(_errs), _errs[:2]))
else:
    if _allow_no_evidence:
        rec(23, 'claim → 证据台账', 'WARN',
            '未提供 evidence.json；--allow-no-evidence 仅作历史页面兼容')
    else:
        rec(23, 'claim → 证据台账', False,
            '未提供 evidence.json；新任务必须生成并运行 check_evidence.py')

# ============ 输出 ============
print('=' * 88)
print('L2 逐项口径表（23 项）  %s' % HP.replace('\\', '/').split('/')[-1])
print('=' * 88)
nf = 0
for no, name, st, detail in rows:
    mark = {'PASS': 'PASS', 'FAIL': 'FAIL', 'WARN': 'WARN', None: 'REND'}[st]
    if st == 'FAIL':
        nf += 1
    print('%2d  %-4s %-32s %s' % (no, mark, name, detail))
print('-' * 88)
print('静态项 FAIL = %d；第 17/18/22 项标记 REND，交 verify_render.py（三视口 + 吸顶 + 锚点遮挡）；第 21 项静态计数，渲染层再核锚点' % nf)
sys.exit(1 if nf else 0)
