# -*- coding: utf-8 -*-
"""
通用方法流程图 SVG 生成器（用于 visual-abstract-paper 的 3.3 创新方法框架）。

用法：
    python build_flow_svg.py [输出文件路径]
    # 默认写到 ./_flow_svg.txt，随后把内容替换进 HTML 的自绘 SVG 位置

适配新论文：只改下方 STAGES 常量即可，Y 坐标与画布高度全部自动累加。
节点类型：start（起始胶囊）/ step（圆角矩形步骤）/ diamond（判断菱形）
          levels（并排分支卡）/ end（结束胶囊）
副标题中用 {xx} 表示下标，例如 "ΔP{min} / ΔP{ref}"，会自动转成 SVG tspan。
注意：SVG 不支持 <sub>/<sup>/<br>/<div>/<span>，必须走 tspan 方案。

改新论文时要动的地方（其余都会自动排布）：
 1) STAGES：阶段名 / note / 节点列表
 2) 文件末尾的「反馈回路」段：按索引取节点，回路走 LOOP 图层
    - 阶段间长回路：LEFT_CH（62）；阶段内短回路：LEFT_CH2（118）
    - 分支卡自迭代回路：卡片下方 U 型绕行（M cx-60,ybot V ybot+26 H cx+60 V ybot），
      并给该 levels 节点设 gap=86 留出标签空间；不要走右侧通道，标签会压在卡片上
 3) 图例末尾的「共 N 个图形节点 · M 个主步骤 · K 处判断 · L 条回路」计数

LOOP 图层在节点之后绘制（svg.extend(body) 之后再 svg.extend(LOOP)），
因此回路虚线可以跨过阶段标题带；主流程线仍走中间通道 (CX)，不会被标题带遮挡。
规则：
 1) 全部流程步骤均为 SVG 图形元素（起始/步骤/判断菱形/分支卡/结束），无文字列表降级
 2) Y 坐标按节点数自动累加，画布高度动态扩展
 3) 生成后自检：节点不重叠、文字不溢出、节点数与步骤表逐一对应
"""
import re, io, math, sys

# ---------------- 画布与布局常量 ----------------
W          = 980
CX         = 490          # 主干中心
NODE_W     = 400
NODE_X     = CX - NODE_W // 2      # 290
NODE_H     = 58
DIAM_H     = 80
LEVELS_H   = 100
GAP        = 30           # 纵向间距
BAND_X, BAND_W, BAND_H = 20, 940, 32   # 阶段标题条（中间留通道给连接线）
BAND_L_W   = 400          # 标题条左段宽
BAND_GAP   = 130          # 中间通道宽
LEFT_CH    = 92           # 左侧反馈回路通道（标签 anchor=end 时可用 84px ≈ 8 汉字）
RIGHT_CH   = 940          # 右侧反馈回路通道
PAD_TOP    = 10
LEG_H      = 26

# ---------------- 配色（浅蓝学术风） ----------------
BLUE  = dict(l='#185fa5', d='#0c447c', b='#e6f1fb')
GOLD  = dict(l='#b88a1a', d='#8a5a00', b='#fff3d6')
GREEN = dict(l='#1d6b3a', d='#14612f', b='#e0f3e8')
RED   = dict(l='#b8431f', d='#9a3412', b='#fcf3ee')
PURP  = dict(l='#5b4b8a', d='#4a3c73', b='#efeaf7')
INK   = '#1e5b8c'
ACC   = '#c95a3a'
CN    = "'Microsoft YaHei','PingFang SC','Hiragino Sans GB',sans-serif"
EN    = "'Times New Roman',Georgia,'Microsoft YaHei','PingFang SC',sans-serif"

# ---------------- 流程步骤表（与原文逐一对应） ----------------
STAGES = [
 dict(name='阶段一 · 可控析锂状态构建', band='blue',
      note='输出：带 DLi 标签的标定压力信号',
      nodes=[
        dict(t='start', n='S', title='低 N/P 电池体系构建', sub='N/P = 0.65（降低石墨阳极面载量）', c=BLUE),
        dict(t='step', n='①', title='分组过充循环协议', sub='截止容量 Q · 1.15Q · 1.25Q · 1.35Q · 1.50Q 共五组', c=BLUE),
        dict(t='step', n='②', title='定期插入 C/10 标定循环', sub='恒压夹具原位同步采集电压 V 与膨胀压力 ΔP', c=BLUE),
        dict(t='step', n='③', title='DLi 定量定义（Eq.1）', sub='DLi = (Q{0} − Q{n}) / Q{n} × 100%（基于标定容量）', c=BLUE),
      ]),
 dict(name='阶段二 · 压力信号解耦与特征提取', band='gold',
      note='输出：非破坏 DLi 诊断模型',
      nodes=[
        dict(t='step', n='④', title='压力归一化', sub='各标定循环 ΔP 减去初始值 → 相对膨胀压力（0 kPa 基准）', c=BLUE),
        dict(t='step', n='⑤', title='力学解耦分解（Fig.5）', sub='ΔP{cell} = ΔP{an} + ΔP{ca}（XRD 晶格体积 + 力学分解）', c=BLUE),
        dict(t='step', n='⑥', title='曲线对齐（Eq.2）', sub='ΔP{FC} 水平轴平移，对齐 A2→A3 关键拐点 → ΔP′{FC}', c=GOLD),
        dict(t='step', n='⑦', title='差分提取（Eq.3）', sub='ΔP″{FC}(x) 突出析锂残余压力变化，抑制可逆嵌脱锂贡献', c=GOLD),
        dict(t='step', n='⑧', title='候选特征池构建', sub='ΔP{min} · ΔP{mean} · ΔP{var} · ΔP{kurt} · ΔP{skew} · DTW', c=GOLD),
        dict(t='diamond', n='◇', title='相关性筛选（Fig.7c）', sub='入选 DTW + ΔP{min}，剔除其余 4 项', c=PURP, hw=205),
        dict(t='step', n='⑨', title='DLi 诊断模型（Eq.4）', sub='DLi = 4.18 + 0.025·DTW − 11.23·(ΔP{min}/ΔP{ref})　R² = 0.90', c=GREEN),
      ]),
 dict(name='阶段三 · 多尺度实验验证', band='green',
      note='输出：DLi ↔ 热安全的量化映射',
      nodes=[
        dict(t='step', n='⑩', title='后处理表征验证（形貌/化学）', sub='光学 + 表面 SEM + 截面 CP-SEM + XPS 深度剖析（0 / 30 nm）', c=GREEN),
        dict(t='step', n='⑪', title='ARC 热安全测试（5 块新电池）', sub='1C 充至 Q~1.4Q → T{f}（0.02 °C/min）、T{2}（1 °C/s）', c=GREEN),
        dict(t='step', n='⑫', title='T_f − DLi 分段关系建立', sub='0–20% 缓降 · 20–30% 加速降 · >30% 进入极低区', c=GOLD),
      ]),
 dict(name='阶段四 · 安全分级与 BMS 决策', band='red',
      note='输出：三级安全等级 + 管理策略',
      nodes=[
        dict(t='diamond', n='◇', title='DLi 区间判定', sub='以 DLi = 20% 与 DLi = 30% 为安全边界', c=PURP, hw=215),
        dict(t='levels', c=None, items=[
            dict(n='L1', t='Level I · 低风险', k='DLi < 20%', v='T{f} 缓降 150.6 → 130.7 °C（−1.0 °C / 1%）', a='监测 + 温和降额：限高倍率充电、减少高 SOC 驻留', col=GREEN),
            dict(n='L2', t='Level II · 中风险', k='20% ≤ DLi < 30%', v='T{f} 加速降 130.7 → 101.1 °C（−3.0 °C / 1%）', a='预警 + 降额：限高功率运行、高温降载、重复诊断', col=GOLD),
            dict(n='L3', t='Level III · 高风险', k='DLi ≥ 30%', v='T{f} 进入极低区 76 – 101 °C，干预窗口窄', a='停用 / 故障安全隔离：避免高温或高功率下继续使用', col=RED),
        ]),
        dict(t='step', n='⑬', title='跨尺度验证（商业 12 Ah LFP）', sub='CV_1 基线 + CV_2/3/4（4C 循环 5 / 10 / 30 圈）+ ARC 对照', c=BLUE),
        dict(t='diamond', n='◇', title='一致性判定', sub='预测 DLi 与安全等级 vs ARC 实测热行为', c=PURP, hw=200),
        dict(t='end', n='E', title='BMS 周期性诊断模块输出', sub='分级结果驱动电池管理策略', c=GREEN),
      ]),
]

# ---------------- 工具函数 ----------------
def esc(s):
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')

def sub_text(s, size, family=EN):
    """把 {xx} 转成 SVG 下标 tspan（SVG 不支持 <sub>）"""
    parts = re.split(r'\{([^}]*)\}', s)
    out = []
    for i, p in enumerate(parts):
        if i % 2 == 0:
            if p:
                out.append(esc(p))
        else:
            out.append('<tspan font-size="%.1f" dy="2.8">%s</tspan>' % (size * 0.70, esc(p)))
            out.append('<tspan dy="-2.8"/>')
    return ''.join(out)

def text_w(s, size):
    """粗估文本宽度：中文/全角按 1.0em，其余按 0.55em"""
    s = re.sub(r'\{|\}', '', s)
    w = 0.0
    for ch in s:
        if ord(ch) > 0x2E80:
            w += size * 1.0
        elif ch in 'Δμαβγ':
            w += size * 0.66
        else:
            w += size * 0.55
    return w

# ---------------- 纵向布局计算 ----------------
y = PAD_TOP + LEG_H + 14          # 图例区之后
placed = []                        # (type, y0, y1, label)
stage_bands = []
node_index = {}                    # 编号 -> (cx, cy, x0, x1, y0, y1)

for st in STAGES:
    band_y = y
    st['_band_y'] = band_y
    y = band_y + BAND_H + 20
    for nd in st['nodes']:
        if nd['t'] == 'step':
            h = NODE_H
        elif nd['t'] == 'diamond':
            h = DIAM_H
        elif nd['t'] == 'levels':
            h = LEVELS_H
        else:                       # start / end
            h = 46
        nd['_y'] = y
        nd['_h'] = h
        y += h + nd.get('gap', GAP)      # 节点可设 gap= 自定义下方间距
    y -= GAP                        # 末尾不留多余间距
    st['_bottom'] = y
    y += 34                         # 阶段之间额外留白

H = y + 6

# ---------------- 绘制 ----------------
defs = []
body = []

defs.append(
 '<marker id="aB" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
 '<path d="M2 1.2 L8.4 5 L2 8.8" fill="none" stroke="%s" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></marker>' % INK)
defs.append(
 '<marker id="aA" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
 '<path d="M2 1.2 L8.4 5 L2 8.8" fill="none" stroke="%s" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></marker>' % ACC)
defs.append(
 '<marker id="aG" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
 '<path d="M2 1.2 L8.4 5 L2 8.8" fill="none" stroke="%s" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></marker>' % GREEN['l'])

# --- 图例 ---
lg = ['<g font-family="%s" font-size="11">' % CN]
lg.append('<rect x="20" y="%d" width="46" height="20" rx="10" fill="#1e5b8c"/>' % (PAD_TOP + 3))
lg.append('<text x="74" y="%d" fill="#33475b">起始 / 终止</text>' % (PAD_TOP + 17))
lg.append('<rect x="164" y="%d" width="46" height="20" rx="5" fill="%s" stroke="%s"/>' % (PAD_TOP + 3, BLUE['b'], BLUE['l']))
lg.append('<text x="218" y="%d" fill="#33475b">处理步骤</text>' % (PAD_TOP + 17))
lg.append('<polygon points="%d,%d %d,%d %d,%d %d,%d" fill="%s" stroke="%s" stroke-width="1.2"/>' % (
    330, PAD_TOP + 3, 356, PAD_TOP + 13, 330, PAD_TOP + 23, 304, PAD_TOP + 13, PURP['b'], PURP['l']))
lg.append('<text x="366" y="%d" fill="#33475b">判断 / 分支</text>' % (PAD_TOP + 17))
lg.append('<path d="M486 %d h44" fill="none" stroke="%s" stroke-width="1.6" marker-end="url(#aA)" stroke-dasharray="4 3"/>' % (PAD_TOP + 13, ACC))
lg.append('<text x="536" y="%d" fill="#33475b">反馈回路</text>' % (PAD_TOP + 17))
lg.append('<path d="M620 %d h30" fill="none" stroke="%s" stroke-width="1.6" marker-end="url(#aB)"/>' % (PAD_TOP + 13, INK))
lg.append('<text x="660" y="%d" fill="#33475b">主流程方向</text>' % (PAD_TOP + 17))
lg.append('<text x="%d" y="%d" text-anchor="end" font-size="11" fill="#7a8b99" data-evidence-ignore="true">共 21 节点 · 13 步骤 · 3 判断 · 2 回路</text>' % (960, PAD_TOP + 17))
lg.append('</g>')
body.append('\n'.join(lg))

# --- 阶段与节点 ---
all_nodes = []       # 顺序表，用于连线
for st in STAGES:
    col = dict(blue=BLUE, gold=GOLD, green=GREEN, red=RED)[st['band']]
    by = st['_band_y']
    # 标题条：左右两段，中间留通道
    body.append('<rect x="%d" y="%d" width="%d" height="%d" rx="6" fill="%s" stroke="%s" stroke-width="0.8"/>'
                % (BAND_X, by, BAND_L_W, BAND_H, col['b'], col['l']))
    body.append('<text x="%d" y="%d" font-family="%s" font-size="13.5" font-weight="700" fill="%s">%s</text>'
                % (BAND_X + 12, by + 21, CN, col['d'], esc(st['name'])))
    rx0 = BAND_X + BAND_L_W + BAND_GAP
    body.append('<rect x="%d" y="%d" width="%d" height="%d" rx="6" fill="#fbfcfe" stroke="%s" stroke-width="0.6" stroke-dasharray="4 3"/>'
                % (rx0, by, BAND_X + BAND_W - rx0, BAND_H, col['l']))
    body.append('<text x="%d" y="%d" font-family="%s" font-size="11" fill="%s">%s</text>'
                % (rx0 + 12, by + 20, CN, col['l'], esc(st['note'])))

    for nd in st['nodes']:
        yy, hh = nd['_y'], nd['_h']
        c = nd.get('c') or BLUE
        t = nd['t']

        if t == 'start' or t == 'end':
            # 宽度自适应：副标题不得溢出胶囊（浅色字落在白底上会看不见）
            _tw = text_w('%s　%s' % (nd['n'], nd['title']), 13.5)
            _sw = text_w(nd['sub'], 10.5)
            bw = int(max(280, _tw + 44, _sw + 46))
            bw = min(bw, BAND_W - 40)
            bx = CX - bw // 2
            fill = INK if t == 'start' else GREEN['l']
            body.append('<rect x="%d" y="%d" width="%d" height="%d" rx="23" fill="%s"/>' % (bx, yy, bw, hh, fill))
            body.append('<text x="%d" y="%d" text-anchor="middle" font-family="%s" font-size="13.5" font-weight="700" fill="#fff">%s　%s</text>'
                        % (CX, yy + 21, CN, nd['n'], esc(nd['title'])))
            body.append('<text x="%d" y="%d" text-anchor="middle" font-family="%s" font-size="10.5" fill="%s">%s</text>'
                        % (CX, yy + 38, EN, '#dbe9f5' if t == 'start' else '#dcefdf', sub_text(nd['sub'], 10.5)))
            nd['_cx'], nd['_cy'] = CX, yy + hh / 2
            nd['_box'] = (bx, yy, bx + bw, yy + hh)

        elif t == 'step':
            x0 = NODE_X
            body.append('<rect x="%d" y="%d" width="%d" height="%d" rx="9" fill="%s" stroke="%s" stroke-width="1"/>'
                        % (x0, yy, NODE_W, hh, c['b'], c['l']))
            body.append('<circle cx="%d" cy="%d" r="14" fill="%s"/>' % (x0 + 27, yy + 29, c['l']))
            body.append('<text x="%d" y="%d" text-anchor="middle" font-family="%s" font-size="13" font-weight="700" fill="#fff">%s</text>'
                        % (x0 + 27, yy + 34, CN, nd['n']))
            body.append('<text x="%d" y="%d" font-family="%s" font-size="13.2" font-weight="600" fill="%s">%s</text>'
                        % (x0 + 50, yy + 25, CN, c['d'], esc(nd['title'])))
            body.append('<text x="%d" y="%d" font-family="%s" font-size="10.5" fill="%s">%s</text>'
                        % (x0 + 50, yy + 43, EN, c['l'], sub_text(nd['sub'], 10.5)))
            nd['_cx'], nd['_cy'] = CX, yy + hh / 2
            nd['_box'] = (x0, yy, x0 + NODE_W, yy + hh)

        elif t == 'diamond':
            hw = nd.get('hw', 200)
            pts = '%d,%d %d,%d %d,%d %d,%d' % (CX, yy, CX + hw, yy + hh / 2, CX, yy + hh, CX - hw, yy + hh / 2)
            body.append('<polygon points="%s" fill="%s" stroke="%s" stroke-width="1.4"/>' % (pts, c['b'], c['l']))
            body.append('<text x="%d" y="%d" text-anchor="middle" font-family="%s" font-size="12.8" font-weight="700" fill="%s">◇ %s</text>'
                        % (CX, yy + 33, CN, c['d'], esc(nd['title'])))
            body.append('<text x="%d" y="%d" text-anchor="middle" font-family="%s" font-size="10.3" fill="%s">%s</text>'
                        % (CX, yy + 50, EN, c['l'], sub_text(nd['sub'], 10.3)))
            # 判断分支的「是」不放在菱形内（会挤在下尖），改标在下行出边旁
            nd['_cx'], nd['_cy'] = CX, yy + hh / 2
            nd['_box'] = (CX - hw, yy, CX + hw, yy + hh)

        elif t == 'levels':
            n = len(nd['items'])
            gap = 14
            cw = (BAND_W - gap * (n - 1)) // n
            for i, it in enumerate(nd['items']):
                x0 = BAND_X + i * (cw + gap)
                cc = it['col']
                body.append('<rect x="%d" y="%d" width="%d" height="%d" rx="8" fill="%s" stroke="%s" stroke-width="1.1"/>'
                            % (x0, yy, cw, hh, cc['b'], cc['l']))
                body.append('<rect x="%d" y="%d" width="%d" height="%d" rx="8" fill="%s"/>' % (x0, yy, cw, 22, cc['l']))
                body.append('<text x="%d" y="%d" font-family="%s" font-size="12.2" font-weight="700" fill="#fff">%s</text>'
                            % (x0 + 11, yy + 15, CN, esc(it['t'])))
                body.append('<text x="%d" y="%d" text-anchor="end" font-family="%s" font-size="11.5" font-weight="700" fill="#fff">%s</text>'
                            % (x0 + cw - 11, yy + 15, EN, sub_text(it['k'], 11.5)))
                body.append('<text x="%d" y="%d" font-family="%s" font-size="10.3" fill="%s">%s</text>'
                            % (x0 + 11, yy + 42, EN, cc['l'], sub_text(it['v'], 10.3)))
                body.append('<text x="%d" y="%d" font-family="%s" font-size="10" fill="%s">%s</text>'
                            % (x0 + 11, yy + 62, CN, cc['d'], esc('→ ' + it['a'])))
                it['_cx'] = x0 + cw // 2
                it['_top'] = yy
                it['_bot'] = yy + hh
            nd['_box'] = (BAND_X, yy, BAND_X + BAND_W, yy + hh)
            nd['_cy'] = yy + hh / 2

        all_nodes.append((st, nd))

# ---------------- 连线 ----------------
LINE = []
def vert(x, y1, y2, mk='aB', col=INK, dash=None):
    d = '' if not dash else ' stroke-dasharray="%s"' % dash
    LINE.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="%s" stroke-width="1.6" marker-end="url(#%s)"%s/>'
                % (x, y1, x, y2, col, mk, d))

def poly(d, mk='aB', col=INK, dash=None):
    da = '' if not dash else ' stroke-dasharray="%s"' % dash
    LINE.append('<path d="%s" fill="none" stroke="%s" stroke-width="1.6" marker-end="url(#%s)"%s/>' % (d, col, mk, da))

seq = [nd for _, nd in all_nodes]
for i in range(len(seq) - 1):
    a, b = seq[i], seq[i + 1]
    ay = a['_box'][3] if a['t'] != 'levels' else a['_box'][3]
    byy = b['_box'][1] if b['t'] != 'levels' else b['_box'][1]
    def yn_tag(dy=20):
        LINE.append('<text x="%d" y="%d" font-family="%s" font-size="10.5" font-weight="600" fill="#5f6b7a">\u662f</text>'
                    % (CX + 7, ay + dy, CN))

    if b['t'] == 'levels':
        # 菱形 → 三张等级卡
        ymid = ay + 15
        for it in b['items']:
            poly('M%d %d V%d H%d V%d' % (CX, ay, ymid, it['_cx'], byy))
        if a['t'] == 'diamond':
            yn_tag()
    elif a['t'] == 'levels':
        # 三张等级卡 → 汇流到下一节点
        ymid = ay + 18
        xs = [it['_cx'] for it in a['items']]
        x0, x1 = min(xs), max(xs)
        for xx in xs:
            LINE.append('<path d="M%d %d V%d" fill="none" stroke="%s" stroke-width="1.6"/>' % (xx, ay, ymid, INK))
        LINE.append('<path d="M%d %d H%d" fill="none" stroke="%s" stroke-width="1.6"/>' % (x0, ymid, x1, INK))
        vert(CX, ymid, byy)
    else:
        vert(CX, ay, byy)
        if a['t'] == 'diamond':
            yn_tag()

# ---------------- 反馈回路图层（在节点之后绘制，可跨过阶段标题带） ----------------
LOOP_L = []   # 回路线：画在节点之前，穿过阶段标题带时被标题带自然遮断（线让字）
LOOP_T = []   # 回路标签：画在节点之后，保证不被节点/标题带遮挡

def lpoly(d, mk='aA', col=ACC, dash='5 3'):
    LOOP_L.append('<path d="' + d + '" fill="none" stroke="' + col +
                '" stroke-width="1.6" marker-end="url(#' + mk + ')" stroke-dasharray="' + dash + '"/>')

def ltext(x, y, txt, col=ACC, fs=10.3, anchor='start', weight='600'):
    LOOP_T.append('<text x="%d" y="%d" text-anchor="%s" font-family="%s" font-size="%s" font-weight="%s" fill="%s">%s</text>'
                % (x, y, anchor, CN, fs, weight, col, txt))

# 反馈回路 1：③ C/10 标定 → ② 过充循环（循环往复）
s1 = STAGES[0]['nodes']
n2, n3 = s1[2], s1[3] if len(s1) > 3 else (None, None)
# 编号：S=0, ①=1, ②=2, ③=3
n_loop_to = s1[2]['_box']      # ② 过充循环
n_loop_from = s1[3]['_box']    # ③ 标定循环
y_from = s1[3]['_cy']
y_to = s1[2]['_cy']
lpoly('M%d %d H%d V%d H%d' % (n_loop_from[0], y_from, LEFT_CH, y_to, n_loop_to[0]),
     mk='aA', col=ACC, dash='5 3')
body.append('<text x="%d" y="%d" font-family="%s" font-size="10.5" fill="%s">循环往复：每 N 次过充</text>'
            % (LEFT_CH - 6, (y_from + y_to) // 2 - 6, CN, ACC))
body.append('<text x="%d" y="%d" font-family="%s" font-size="10.5" fill="%s">插入一次 C/10 标定</text>'
            % (LEFT_CH - 6, (y_from + y_to) // 2 + 8, CN, ACC))

# 反馈回路 2：一致性判定（否）→ ⑨ 诊断模型（重新标定 ΔP_ref）
st4 = STAGES[3]['nodes']
d_cons = st4[-2]              # ◇ 一致性判定
n_model = STAGES[1]['nodes'][6]   # ⑨ DLi 诊断模型
y_c = d_cons['_cy']
y_m = n_model['_cy']
lpoly('M%d %d H%d V%d H%d' % (d_cons['_box'][2], y_c, RIGHT_CH, y_m, n_model['_box'][2]),
     mk='aA', col=ACC, dash='5 3')
body.append('<text x="%d" y="%d" text-anchor="end" font-family="%s" font-size="10.5" font-weight="600" fill="%s">否 → 重新标定 ΔP</text>'
            % (RIGHT_CH - 8, y_m - 62, CN, ACC))
body.append('<text x="%d" y="%d" text-anchor="end" font-family="%s" font-size="10.5" font-weight="600" fill="%s">（换型号时必做）</text>'
            % (RIGHT_CH - 8, y_m - 48, CN, ACC))
body.append('<text x="%d" y="%d" text-anchor="end" font-family="%s" font-size="10.5" font-weight="600" fill="%s">否 →</text>'
            % (RIGHT_CH - 8, y_c - 8, CN, ACC))
body.append('<text x="%d" y="%d" font-family="%s" font-size="10.5" font-weight="600" fill="%s">是 ↓</text>'
            % (d_cons['_box'][2] + 22, y_c + 4, CN, GREEN['l']))

svg = []
svg.append('<svg class="svg-figure" viewBox="0 0 %d %d" role="img" xmlns="http://www.w3.org/2000/svg" '
           'preserveAspectRatio="xMidYMid meet" font-family="%s">' % (W, H, CN))
svg.append('<title>关键方法全流程：压力信号 → 析锂程度 DLi → 热安全等级</title>')
svg.append('<desc>起始(低N/P电池构建) → 过充循环 → C/10标定 → DLi定义 → 压力归一化 → 力学解耦 → 曲线对齐 → 差分提取 → '
           '候选特征 → 相关性筛选 → DLi诊断模型 → 后处理表征 → ARC测试 → Tf-DLi分段 → DLi区间判定 → 三级安全等级 → '
           '跨尺度验证 → 一致性判定 → BMS决策输出；含 2 条反馈回路。</desc>')
svg.append('<defs>%s</defs>' % ''.join(defs))
svg.append('<rect x="0" y="0" width="%d" height="%d" fill="#ffffff"/>' % (W, H))
svg.append('<!-- 连接线（先画线，保证箭头不被节点遮挡） -->')
svg.extend(LINE)
svg.append('<!-- 反馈回路线（在节点之前：跨阶段标题带时被自然遮断，不压标题文字） -->')
svg.extend(LOOP_L)
svg.append('<!-- 节点 -->')
svg.extend(body)
svg.append('<!-- 反馈回路标签（在节点之后：保证不被压盖） -->')
svg.extend(LOOP_T)
svg.append('</svg>')

out = '\n'.join(svg)

# ---------------- 自检 ----------------
print('画布尺寸: %d x %d' % (W, H))
print('阶段数: %d' % len(STAGES))
total_steps = sum(1 for st in STAGES for n in st['nodes'] if n['t'] == 'step')
total_diam = sum(1 for st in STAGES for n in st['nodes'] if n['t'] == 'diamond')
total_lv = sum(len(n['items']) for st in STAGES for n in st['nodes'] if n['t'] == 'levels')
total_se = sum(1 for st in STAGES for n in st['nodes'] if n['t'] in ('start', 'end'))
print('节点统计: 步骤 %d + 判断 %d + 分支卡 %d + 起止 %d = 图形节点 %d'
      % (total_steps, total_diam, total_lv, total_se, total_steps + total_diam + total_lv + total_se))

# 重叠检查
boxes = []
for st in STAGES:
    for nd in st['nodes']:
        if nd['t'] == 'levels':
            continue
        boxes.append((nd['_box'][1], nd['_box'][3], nd.get('n', 'levels')))
boxes.sort()
ov = []
for i in range(len(boxes) - 1):
    if boxes[i][1] > boxes[i + 1][0]:
        ov.append((boxes[i], boxes[i + 1]))
print('纵向重叠检查:', 'OK（无重叠）' if not ov else 'FAIL %s' % ov)

# 文字溢出检查
warn = []
for st in STAGES:
    for nd in st['nodes']:
        if nd['t'] == 'step':
            avail = NODE_W - 50 - 12
            w1 = text_w(nd['title'], 13.2)
            w2 = text_w(re.sub(r'[{}]', '', nd['sub']), 10.5)
            if w1 > avail: warn.append('标题溢出 %s: %.0f > %d' % (nd['n'], w1, avail))
            if w2 > avail: warn.append('副标题溢出 %s: %.0f > %d' % (nd['n'], w2, avail))
        elif nd['t'] == 'diamond':
            hw = nd.get('hw', 200)
            avail = hw * 1.35
            w1 = text_w('◇ ' + nd['title'], 12.8)
            w2 = text_w(re.sub(r'[{}]', '', nd['sub']), 10.3)
            if w1 > avail: warn.append('菱形标题溢出 %s: %.0f > %.0f' % (nd['title'], w1, avail))
            if w2 > avail: warn.append('菱形副标题溢出 %s: %.0f > %.0f' % (nd['title'], w2, avail))
        elif nd['t'] == 'levels':
            nn = len(nd['items'])
            cw = (BAND_W - 14 * (nn - 1)) // nn
            avail = cw - 22
            for it in nd['items']:
                for label, txt, fs in (('标题', it['t'], 12.2), ('阈值', re.sub(r'[{}]', '', it['k']), 11.5),
                                       ('数值', re.sub(r'[{}]', '', it['v']), 10.3), ('动作', it['a'], 10)):
                    wt = text_w(txt, fs)
                    if wt > avail:
                        warn.append('等级卡[%s] %s 溢出: %.0f > %d' % (it['n'], label, wt, avail))
print('文字溢出检查:', 'OK（无溢出）' if not warn else '')
for w in warn:
    print('   !', w)

# 回路标签 vs 节点框 重叠检查
def _tw(t, fs):
    return sum(fs if ord(c) > 0x2E80 else (fs * 0.66 if c in 'Δμαβγ' else fs * 0.55) for c in t)

_boxes = [(float(m.group(1)), float(m.group(2)),
           float(m.group(1)) + float(m.group(3)), float(m.group(2)) + float(m.group(4)))
          for m in re.finditer(r'<rect x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)" rx="(?:9|8|23)"',
                               out)]
_ov = []
for m in re.finditer(r'<text x="([\d.]+)" y="([\d.]+)" text-anchor="(\w+)" font-family="[^"]*" '
                     r'font-size="([\d.]+)" font-weight="\d+" fill="%s">(.*?)</text>' % ACC, out):
    x, y, anc, fs, t = float(m.group(1)), float(m.group(2)), m.group(3), float(m.group(4)), m.group(5)
    w = _tw(t, fs)
    x0 = x - w / 2 if anc == 'middle' else (x - w if anc == 'end' else x)
    y0, y1 = y - fs * 0.85, y + fs * 0.25
    for (bx0, by0, bx1, by1) in _boxes:
        if x0 < bx1 and x0 + w > bx0 and y0 < by1 and y1 > by0:
            _ov.append((t[:20], round(x0), round(y0)))
print('回路标签压盖节点检查:', 'OK（无重叠）' if not _ov else 'FAIL %s' % _ov)

# 图例横向重叠检查（end-anchored 的统计文字最容易压到“主流程方向”）
_lg_m = re.search(r'<g font-family="[^"]*" font-size="11">(.*?)</g>', out, re.S)
if _lg_m:
    _leg = []
    for m in re.finditer(r'<text x="([\d.]+)" y="([\d.]+)"([^>]*)>(.*?)</text>', _lg_m.group(1)):
        x0 = float(m.group(1)); attrs = m.group(3); txt = re.sub(r'<[^>]+>', '', m.group(4))
        fs_m = re.search(r'font-size="([\d.]+)"', attrs)
        fs = float(fs_m.group(1)) if fs_m else 11.0
        anc_m = re.search(r'text-anchor="(\w+)"', attrs)
        anc = anc_m.group(1) if anc_m else 'start'
        w = _tw(txt, fs)
        xa = x0 - w if anc == 'end' else (x0 - w / 2 if anc == 'middle' else x0)
        _leg.append((round(xa, 1), round(xa + w, 1), txt))
    _leg.sort()
    _lo = [(_leg[i][2], _leg[i + 1][2]) for i in range(len(_leg) - 1) if _leg[i][1] > _leg[i + 1][0] + 0.5]
    print('图例横向重叠检查:', 'OK' if not _lo else 'FAIL %s' % _lo)
    if _lo:
        print('   → 缩短图例末尾统计文字，或把“主流程方向”左移')

OUT_PATH = sys.argv[1] if len(sys.argv) > 1 else '_flow_svg.txt'
io.open(OUT_PATH, 'w', encoding='utf-8').write(out)
print('\n已写出 %s  (%d 字符)' % (OUT_PATH, len(out)))
