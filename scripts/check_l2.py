# -*- coding: utf-8 -*-
"""Paper-Reader L2 逐项口径表校验（23 项，第 17/18/22 项交渲染层）

用法：
    python check_l2.py <html> <paper_text.txt> [--evidence=evidence.json]
                        [--allow-no-evidence] [--terms=...]

设计纪律（照 L1 通则）：
  · 期望值全部按生成逻辑现算，不硬编码任何单篇数字
  · 窗口一律按块边界切（<figure>…</figure>），不用固定字符窗口
  · 正文、图表与派生值使用同一证据台账，见 references/evidence.md。
  · 新任务先跑 check_evidence.py；本脚本会自动读取 HTML 同目录的
    evidence.json，也可用 --evidence=... 显式指定。
  · 默认必须提供台账（缺台账 → 第 23 项 FAIL）；只有核对历史旧页面时，
    才显式加 --allow-no-evidence 降级为 WARN。
"""
import io, os, re, sys, json

import check_evidence as evidence_checker
from flow_svg_checks import coordinates, has_value, inspect_flow
from flow_svg_legend import svg_nodes
from inject_toc import inspect_toc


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
        'usage: check_l2.py <html> <paper_text.txt> [--evidence=evidence.json] '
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

flow = inspect_flow(h)
rows = []


def rec(no, name, ok, detail):
    if isinstance(ok, str) and ok in ('PASS', 'FAIL', 'WARN'):
        st = ok
    else:
        st = None if ok is None else ('PASS' if ok else 'FAIL')
    rows.append((no, name, st, detail))


# ============ 1–8 方法 SVG 结构与列表 ==========
for number in range(1, 9):
    rec(number, *flow.checks[number])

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
rec(9, 'HTML 与 SVG 标签合规', not bad9 and not flow.forbidden_tags,
    '闭合问题 %d %s；SVG 禁用标签 %s' % (len(bad9), bad9[:3], flow.forbidden_tags))

# ============ 10 SVG 坐标范围 ============
rec(10, *flow.checks[10])


# ============ 11 图例横向重叠 ============
def tw(s, fs):
    """粗估文本宽度：CJK 全角 1.0em，其余 0.55em"""
    w = 0.0
    for ch in s:
        w += fs * (1.0 if ord(ch) > 0x2E80 else 0.55)
    return w


legend_nodes = set(svg_nodes(flow.legend)) if flow.legend else set()


def text_positions(nodes):
    for node in nodes:
        if node.tag != 'text':
            continue
        try:
            x, y = next(coordinates(node))
            font = float(node.attrs.get('font-size', 11))
        except (ValueError, IndexError, StopIteration):
            continue  # 几何格式问题由第 10 项报告。
        label = evidence_checker.text_content(node).strip()
        if label:
            yield x, y, font, node.attrs, label


def left_edge(x, width, attrs):
    anchor = attrs.get('text-anchor')
    return x - width if anchor == 'end' else x - width / 2 if anchor == 'middle' else x


items = []
for x, _, font, attrs, label in text_positions(node for node in flow.nodes if node in legend_nodes):
    width = tw(label, font)
    left = left_edge(x, width, attrs)
    items.append((left, left + width, label))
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
        _ev = evidence_checker.validate(HP, MP, _evidence_arg)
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
        if ('number' in e.lower() or 'numeric' in e.lower() or ' calculation:' in e)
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
def element_classes(node):
    for child in node.children:
        if (isinstance(child, evidence_checker.Node)
                and not evidence_checker.excluded(child, evidence_checker.SKIP_TAGS)):
            yield evidence_checker.classes(child)
            yield from element_classes(child)


figs = re.findall(r'<figure\b.*?</figure>', h, re.S)
bad15 = []
for i, f in enumerate(figs, 1):
    parser = evidence_checker.DOM()
    parser.feed(f)
    class_order = list(element_classes(parser.root))
    ip = next((n for n, tokens in enumerate(class_order) if 'figure-img' in tokens), -1)
    cp = next((n for n, tokens in enumerate(class_order)
               if tokens & evidence_checker.CLAIM_CONTAINER_CLASSES), -1)
    if ip < 0:
        bad15.append('F%d 无 figure-img' % i)
    elif cp < 0:
        bad15.append('F%d 无结论容器' % i)
    elif cp <= ip:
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
# 节点框使用和第 10 项相同的坐标解析，图例元素单独排除。
flow_nodes = [node for node in flow.nodes if node not in legend_nodes]
boxes = []
for node in flow_nodes:
    if not (any(has_value(node, 'rect', 'rx', radius) for radius in (8, 9, 23))
            or has_value(node, 'polygon', 'stroke-width', 1.4)):
        continue
    try:
        points = list(coordinates(node))
    except (ValueError, IndexError):
        continue
    if points:
        xs, ys = zip(*points)
        boxes.append((min(xs), min(ys), max(xs), max(ys)))

# 回路色的文字才参与检查。图内步骤编号和图例不参与。
_NUMGLYPH = re.compile(r'^[①-⑳]+$')
LOOP_TXT = [(x, y, font, attrs, text) for x, y, font, attrs, text in text_positions(flow_nodes)
            if (attrs.get('fill') or '').lower() == '#c95a3a' and not _NUMGLYPH.fullmatch(text)]
hits = []
for x, y, font, attrs, text in LOOP_TXT:
    width = tw(text, font)
    x0 = left_edge(x, width, attrs)
    bb = (x0, y - font * 0.85, x0 + width, y + font * 0.25)
    for bx in boxes:
        if not (bb[2] <= bx[0] or bb[0] >= bx[2] or bb[3] <= bx[1] or bb[1] >= bx[3]):
            hits.append('%s ⨯ box(%.0f,%.0f)' % (text[:10], bx[0], bx[1]))
if not LOOP_TXT:
    if flow.steps > 0 and flow.extra_arrows == 0:
        rec(20, '回路标签 vs 节点框 不压盖', True, '仅有主干箭头，无回路标签')
    else:
        rec(20, '回路标签 vs 节点框 不压盖', 'WARN',
            '未识别到 fill=#c95a3a 的回路标签（配色可能不同），请目视复核')
else:
    rec(20, '回路标签 vs 节点框 不压盖', not hits,
        '回路标签 %d 个，压盖 %d %s' % (len(LOOP_TXT), len(hits), hits[:2]))

# ============ 21 静态 / 22 渲染层 ============
toc_mode, toc_headings, toc_links, toc_problems = inspect_toc(h, required=True)
rec(21, '目录模式、条目与锚点', not toc_problems,
    '%s：链接 %d / 预期 %d。%s' % (toc_mode, toc_links, toc_headings, '；'.join(toc_problems)))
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
print('静态项 FAIL = %d；第 17/18/22 项标记 REND，交 verify_render.py（三视口 + 吸顶 + 锚点遮挡）；第 21 项核对目录结构' % nf)
sys.exit(1 if nf else 0)
