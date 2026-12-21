# -*- coding: utf-8 -*-
"""自绘 SVG 流程图专项校验 + 节点↔原文步骤逐一对应自查

用法：
    python verify_svg.py <html文件路径>
    # 或设环境变量：PAPER_READER_HTML=<html文件路径> python verify_svg.py

校验项：SVG 内禁用 HTML 标签（sub/sup/br/div/span）、图形节点计数（自解析一致性）、
        坐标越界、marker 定义与引用、编号连续性、节点清单自解析、文字列表降级检查。

通用性：本脚本**不含任何单篇论文的期望值**。图形节点数一律从 SVG 自身解析，
        再按「结构一致性」判定（编号圆数 == 步骤矩形数、起止胶囊 == 2 等）。
        若需硬判定「图形节点数 == 原文环节数」，用 `--steps N` 显式传入；
        不传则只列出自解析清单，由人工对照原文环节。

可迁移性：本文件不含任何机器路径 —— DEFAULT_HTML 从环境变量读取，默认为空，
未给参数时直接提示用法并退出（退出码 2），不会去读一个不存在的旧机器路径。
"""
import io, re, os, sys

DEFAULT_HTML = os.environ.get('PAPER_READER_HTML', '')

# ---- 参数解析：位置参数 = HTML 路径；--steps N = 原文环节数（可选硬判据）----
STEPS = None
_pos = []
_i = 1
while _i < len(sys.argv):
    _a = sys.argv[_i]
    if _a == '--steps' and _i + 1 < len(sys.argv):
        STEPS = int(sys.argv[_i + 1]); _i += 2
    elif _a.startswith('--steps='):
        STEPS = int(_a.split('=', 1)[1]); _i += 1
    else:
        _pos.append(_a); _i += 1

HP = _pos[0] if _pos else DEFAULT_HTML
if not HP:
    print('用法：python verify_svg.py <html文件路径> [--steps N]')
    print('  或：PAPER_READER_HTML=<html文件路径> python verify_svg.py')
    print('  --steps N：原文关键环节数，给出则硬判「图形节点数 == N」，否则只列清单')
    sys.exit(2)
s = io.open(HP, encoding='utf-8').read()
m = re.search(r'<svg class="svg-figure".*?</svg>', s, re.S)
svg = m.group(0)
ok = True

vb = re.search(r'viewBox="0 0 (\d+) (\d+)"', svg)
VW, VH = int(vb.group(1)), int(vb.group(2))
print('viewBox: %d x %d' % (VW, VH))

# ---- 1. SVG 内禁用 HTML 标签 ----
print('\n[1] SVG 内部标签合规性')
for tag in ['<sub>', '<sup>', '<br', '<div', '<span']:
    n = svg.count(tag)
    print('     %-8s = %d %s' % (tag, n, 'OK' if n == 0 else 'FAIL（SVG 不渲染）'))
    if n: ok = False
print('     tspan 下标数 =', svg.count('<tspan font-size='), '(应 > 0)')

# ---- 2. 图形节点计数（全部自解析 + 结构一致性判定，无硬编码期望值）----
print('\n[2] 图形节点计数')
n_rect_round = len(re.findall(r'<rect[^>]*rx="9"', svg))          # 步骤节点
n_circle = len(re.findall(r'<circle[^>]*r="14"', svg))            # 编号圆
n_diam = len(re.findall(r'<polygon points="[^"]+"[^>]*stroke-width="1.4"', svg))  # 判断菱形
n_caps = len(re.findall(r'<rect[^>]*rx="23"', svg))               # 起止胶囊
n_level_hdr = len(re.findall(r'<rect[^>]*height="22" rx="8"', svg))  # 等级卡色头
n_level_body = len(re.findall(r'<rect[^>]*height="100"', svg))    # 等级卡主体
# levels 组数：同组所有卡共享同一个 y，按 y 去重即组数（一篇可有多组 levels）
_level_ys = re.findall(r'<rect x="[\d.]+" y="([\d.]+)" width="[\d.]+" height="100"', svg)
n_level_groups = len(set(round(float(_y), 1) for _y in _level_ys))
n_level_groups = n_level_groups or (1 if n_level_body else 0)
n_arrow = len(re.findall(r'marker-end="url\(#', svg))
print('     步骤矩形 rx=9     =', n_rect_round)
print('     编号圆   r=14     =', n_circle)
print('     判断菱形          =', n_diam)
print('     起止胶囊 rx=23    =', n_caps)
print('     等级卡主体        =', n_level_body, '（0 = 无 levels 段）')
print('     等级卡组数        =', n_level_groups, '（每组由一个菱形引出）')
print('     连线箭头 marker   =', n_arrow)

# 结构一致性（这些关系对任何一篇论文都成立，与具体环节数无关）
if n_circle != n_rect_round:
    print('     ! 编号圆(%d) != 步骤矩形(%d)：每个步骤节点必须恰好一个编号圆'
          % (n_circle, n_rect_round)); ok = False
if n_caps != 2:
    print('     ! 起止胶囊 = %d，应为 2（start + end）' % n_caps); ok = False
if n_diam < 1:
    print('     ! 判断菱形 = 0：方法框架图至少要有 1 处判断'); ok = False
if n_level_body and n_level_hdr != n_level_body:
    print('     ! 等级卡色头(%d) != 主体(%d)：每张分支卡一个标题条 + 一个主体'
          % (n_level_hdr, n_level_body)); ok = False

# 两种口径：卡片口径（给人看）/ 序列口径（算箭头用，levels 整组算 1 个节点）
total_cards = n_rect_round + n_diam + n_caps + n_level_body
seq_len = n_rect_round + n_diam + n_caps + n_level_groups
print('     → 图形节点总数（卡片口径）  = %d' % total_cards)
print('     → 主流程序列长度（levels 整组算 1）= %d' % seq_len)

# 期望箭头数：主干 = (序列长度-1) - 接卡菱形数 + 分支卡数；+ 图例 2 条 + 回路数
# 接卡菱形数 = levels 组数（每个菱形引出一组卡）
main_arrows = (seq_len - 1) - n_level_groups + n_level_body
print('     主干箭头（下限，未含回路）= %d；实际 marker - 2 图例 = %d'
      % (main_arrows, n_arrow - 2))
if n_arrow - 2 < main_arrows:
    print('     ! 箭头数少于主干所需：疑似漏连'); ok = False

# 可选硬判据：图形节点数 == 原文环节数
if STEPS is not None:
    if seq_len != STEPS:
        print('     ! --steps %d 与序列长度 %d 不符' % (STEPS, seq_len)); ok = False
    else:
        print('     OK 序列长度 == --steps %d' % STEPS)
else:
    print('     （未给 --steps，跳过「节点数 == 原文环节数」硬判定）')

# ---- 3. 坐标越界检查 ----
print('\n[3] 坐标越界检查')
bad = []
for mm in re.finditer(r'<rect x="(-?[\d.]+)" y="(-?[\d.]+)" width="([\d.]+)" height="([\d.]+)"', svg):
    x, y, w, h = map(float, mm.groups())
    if x < 0 or y < 0 or x + w > VW or y + h > VH:
        bad.append('rect(%.0f,%.0f,%.0f,%.0f)' % (x, y, w, h))
for mm in re.finditer(r'<text x="(-?[\d.]+)" y="(-?[\d.]+)"', svg):
    x, y = float(mm.group(1)), float(mm.group(2))
    if x < 0 or x > VW or y < 0 or y > VH:
        bad.append('text(%.0f,%.0f)' % (x, y))
for mm in re.finditer(r'<polygon points="([^"]+)"', svg):
    for pt in mm.group(1).split():
        px, py = map(float, pt.split(','))
        if px < 0 or px > VW or py < 0 or py > VH:
            bad.append('polygon pt(%.0f,%.0f)' % (px, py))
for mm in re.finditer(r'<line x1="(-?[\d.]+)" y1="(-?[\d.]+)" x2="(-?[\d.]+)" y2="(-?[\d.]+)"', svg):
    v = list(map(float, mm.groups()))
    if min(v) < 0 or v[0] > VW or v[2] > VW or v[1] > VH or v[3] > VH:
        bad.append('line%s' % (tuple(int(i) for i in v),))
# path 按 SVG 路径命令解析：M x y（绝对）、V y（纵坐标）、H x（横坐标）
for mm in re.finditer(r'<path d="([^"]+)"', svg):
    d = mm.group(1)
    for cm in re.finditer(r'M\s*(-?[\d.]+)\s+(-?[\d.]+)', d):
        x, y = float(cm.group(1)), float(cm.group(2))
        if not (0 <= x <= VW and 0 <= y <= VH):
            bad.append('path M(%.0f,%.0f)' % (x, y))
    for cm in re.finditer(r'(?<![A-Za-z])V\s*(-?[\d.]+)', d):
        y = float(cm.group(1))
        if not (0 <= y <= VH):
            bad.append('path V(%.0f)' % y)
    for cm in re.finditer(r'(?<![A-Za-z])H\s*(-?[\d.]+)', d):
        x = float(cm.group(1))
        if not (0 <= x <= VW):
            bad.append('path H(%.0f)' % x)
print('     越界元素 =', len(bad), bad[:5])
if bad: ok = False

# ---- 4. marker 定义与引用 ----
print('\n[4] marker 定义与引用')
defs = set(re.findall(r'<marker id="([^"]+)"', svg))
refs = set(re.findall(r'marker-end="url\(#([^)]+)\)', svg))
print('     定义 =', sorted(defs))
print('     引用 =', sorted(refs))
if not refs <= defs:
    print('     ! 存在未定义引用:', refs - defs); ok = False

# ---- 5. 编号连续性 ----
print('\n[5] 主步骤编号连续性')
nums = re.findall(r'font-weight="700" fill="#fff">([\d①-⑳]+)</text>', svg)
print('     编号 =', nums)

# ---- 6. 节点清单自解析（不做数量硬判据，供人工对照原文环节）----
print('\n[6] 图形节点清单（自解析，逐个核对是否对应原文环节）')
NODE_OPEN = re.compile(r'<rect[^>]*rx="(?:9|23)"[^>]*/>|<polygon[^>]*stroke-width="1\.4"[^>]*/>')
_marks = [(mm.start(), mm.group(0)) for mm in NODE_OPEN.finditer(svg)]
nodes = []
for _idx, (_pos, _tag) in enumerate(_marks):
    _end = _marks[_idx + 1][0] if _idx + 1 < len(_marks) else len(svg)
    chunk = svg[_pos:_end]
    kind = '起止' if 'rx="23"' in _tag else ('判断' if _tag.startswith('<polygon') else '步骤')
    no, title = '', ''
    for tm in re.finditer(r'<text[^>]*>([^<]*)</text>', chunk):
        txt, full = tm.group(1).strip(), tm.group(0)
        if not txt:
            continue
        if not no and 'fill="#fff"' in full and len(txt) <= 3:
            no = txt
        elif not title and ('font-weight="600"' in full or 'font-weight="700"' in full) \
                and txt != no:
            title = txt
    nodes.append((kind, no, title))

for _i, (_kind, _no, _title) in enumerate(nodes, 1):
    print('     %2d. [%s] %-3s %s' % (_i, _kind, _no, _title))
print('     自解析节点 %d 个（卡片口径 %d / 序列口径 %d）'
      % (len(nodes), total_cards, seq_len))
if STEPS is not None:
    print('     原文环节 %d 个 ↔ 序列 %d 个：%s'
          % (STEPS, seq_len, 'OK（逐一对应）' if STEPS == seq_len else 'FAIL 数量不符'))
else:
    print('     未给 --steps：数量不硬判，请人工确认上面每个节点都能落到原文某处')
print('     ※ 若清单里出现与本文无关的节点，说明 SVG 混入了上一篇的内容，必须重画')

# ---- 7. 确认无「文字列表降级」 ----
print('\n[7] 文字列表降级检查（SVG 之后不得出现流程列表）')
tail = s[m.end():]
nxt = tail[:1200]
has_ol = '<ol' in nxt or re.search(r'^\s*<li>', nxt, re.M)
print('     SVG 后 1200 字符内含 <ol>/<li> =', has_ol, 'OK' if not has_ol else 'FAIL')
if has_ol: ok = False

print('\n=== SVG 总判定: %s ===' % ('PASS' if ok else 'NEED FIX'))
