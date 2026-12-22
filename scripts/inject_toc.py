# -*- coding: utf-8 -*-
"""页内目录导航（TOC）注入器 —— Paper-Reader Step 4 结构规范的配套脚本。

用法：
    python inject_toc.py <html路径> [更多 html...]      # 就地注入（幂等）
    python inject_toc.py <html路径> --dry-run            # 只报告，不写盘
    python inject_toc.py <html路径> --min-items 4        # 标题少于 4 条则不注入
    python inject_toc.py <html路径> --remove             # 移除已注入的 TOC
    python inject_toc.py <html路径> --h2-only            # 只列三大区（标题过多时降级）

设计约束（与 SKILL.md「页面导航」条一一对应）：
  1. 零依赖：只注入内联 <style> / <script>，不引外部资源。
  2. 零 JS 可用：目录本身是原生 <a href="#id">，JS 只做「当前节高亮」的渐进增强。
  3. 幂等：CSS / HTML / JS 三块都用 PR-TOC 标记包裹，重跑=替换而非叠加。
  4. 不夺 id：<section id> / <h3 id> 已存在则复用，缺失才新建。
  5. 不破版：桌面侧栏 / 窄屏横条的目录容器自身 overflow-x:auto，绝不给文档造成横向溢出。

退出码：0 成功 / 2 参数或路径错误 / 3 无可注入标题（已跳过）
"""
import os
import re
import sys
from collections import Counter
from html import unescape
from pathlib import Path

from check_evidence import DOM, Node, classes, text_content

CSS_START = '/* PR-TOC:START */'
CSS_END = '/* PR-TOC:END */'
HTML_START = '<!-- PR-TOC:START -->'
HTML_END = '<!-- PR-TOC:END -->'
JS_START = '/* PR-TOC:JS:START */'
JS_END = '/* PR-TOC:JS:END */'
TOC_MODE_ATTR = 'data-toc-mode'
FULL_MODE = 'full'
COMPACT_MODE = 'h2-only'
TOP_LEVEL_COUNT = 3
SUBSECTION_NUMBERS = tuple(f"3.{number}" for number in range(1, 6))
SUBSECTION_LABEL = re.compile(r"\s*(3[.．][1-5])(?![\d.．])")


def toc_heading(tag, tokens, mode):
    return (tag == 'h2' and 'sec-title' in tokens
            or mode == FULL_MODE and tag == 'h3' and 'sub' in tokens)


def inspect_toc(html, *, required=False):
    """Check the same directory structure in source HTML and rendered DOM."""
    parser = DOM()
    parser.feed(html)
    parser.close()
    ids = Counter()
    headings = []
    navs = []

    def walk(node, sections=(), links=None):
        tokens = classes(node)
        node_id = node.attrs.get('id')
        if node_id:
            ids[node_id] += 1
        if node.tag == 'section':
            sections = (*sections, node)
        if 'toc' in tokens:
            links = []
            navs.append((node.attrs.get(TOC_MODE_ATTR, FULL_MODE), links))
        if links is None:
            if toc_heading(node.tag, tokens, FULL_MODE):
                heading_targets = {node_id} if node_id else set()
                if node.tag == 'h2' and sections and (section_id := sections[-1].attrs.get('id')):
                    heading_targets.add(section_id)
                headings.append((node, heading_targets, sections))
        elif node.tag == 'a':
            links.append(node.attrs.get('href') or '')
        for child in node.children:
            if isinstance(child, Node):
                walk(child, sections, links)

    walk(parser.root)
    mode, links = navs[0] if navs else (FULL_MODE, [])
    targets = [anchors for node, anchors, _ in headings if toc_heading(node.tag, classes(node), mode)]
    problems = []
    if required or navs:
        outline = [node.tag for node, _, _ in headings]
        if outline != ["h2"] * TOP_LEVEL_COUNT + ["h3"] * len(SUBSECTION_NUMBERS):
            problems.append("page must have three main headings followed by five subsections under the third")
        else:
            subsections = headings[TOP_LEVEL_COUNT:]
            titles = [" ".join(child if isinstance(child, str) else text_content(child)
                               for child in node.children) for node, _, _ in subsections]
            labels = [SUBSECTION_LABEL.match(title) for title in titles]
            numbers = tuple(match[1].replace("．", ".") if match else "" for match in labels)
            if numbers != SUBSECTION_NUMBERS:
                problems.append("subsection headings must be numbered 3.1 through 3.5 in order")
            containers = headings[TOP_LEVEL_COUNT - 1][2]
            if containers:
                # A standalone title band may introduce five sibling subsection cards.
                inside = [containers[-1] in chain for _, _, chain in subsections]
                if any(inside) and not all(inside):
                    problems.append("subsections must consistently be inside the third main section or follow its title band")
    if not navs:
        if required or len(targets) >= TOP_LEVEL_COUNT:
            problems.append('missing .toc')
    else:
        if len(navs) != 1:
            problems.append('expected one .toc')
        if mode not in (FULL_MODE, COMPACT_MODE):
            problems.append('unknown TOC mode: %s' % mode)
        anchors = [href[1:] for href in links if href.startswith('#') and href != '#']
        if (not targets or len(anchors) != len(links) or len(anchors) != len(targets)
                or any(anchor not in choices for anchor, choices in zip(anchors, targets))):
            problems.append('TOC links must match the selected headings in order')
        if len(set(anchors)) != len(anchors) or any(ids[anchor] != 1 for anchor in anchors):
            problems.append('TOC heading targets must have unique ids')
    return mode, len(targets), len(links), problems

CSS = """@S@
/* 左侧竖栏（>=961px）：.wrap 变两列栅格，目录占第 1 列并纵向 sticky；
   窄屏回退为顶部横向吸顶条（<=960px），见下方媒体查询。 */
.wrap{display:grid;grid-template-columns:198px minmax(0,1fr);column-gap:26px;align-items:start}
.toc{grid-column:1;grid-row:1/span 200;align-self:start;
     position:sticky;top:14px;z-index:50;background:#fff;
     border:1px solid var(--border);border-radius:8px;
     box-shadow:0 2px 8px rgba(30,91,140,.10);
     padding:8px 6px;max-height:calc(100vh - 28px);overflow:auto}
.toc ol{display:flex;flex-direction:column;gap:1px;
        margin:0;padding:0;list-style:none;overflow:visible}
.toc li{flex:0 0 auto}
.toc a{display:block;padding:5px 8px;font-size:12.5px;line-height:1.45;
       color:var(--muted);text-decoration:none;border-radius:6px;
       white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.toc a:hover{background:var(--light-blue);color:var(--primary-dark)}
.toc a[aria-current="true"]{background:var(--primary);color:#fff;font-weight:700}
.toc .tn{font-family:"Times New Roman",Georgia,serif;font-weight:700;
         margin-right:5px;opacity:.78}
section[id],h2[id],h3.sub[id]{scroll-margin-top:58px}
@media (min-width:961px){
  section[id],h2[id],h3.sub[id]{scroll-margin-top:22px}
}
@media (max-width:960px){
  .wrap{display:block}
  .toc{position:sticky;top:0;margin:0 0 14px;padding:0;
       max-height:none;overflow:visible}
  .toc ol{flex-direction:row;gap:2px;overflow-x:auto;-webkit-overflow-scrolling:touch;
          padding:6px 8px;scrollbar-width:thin}
  .toc a{max-width:200px}
}
@media (max-width:480px){
  .toc ol{padding:4px 6px}
  .toc a{font-size:11.5px;padding:4px 8px;max-width:150px}
}
@media print{.toc{display:none}}
@E@"""
CSS = CSS.replace('@S@', CSS_START).replace('@E@', CSS_END)

JS = """<script>
@S@
(function(){
  var links=[].slice.call(document.querySelectorAll('.toc a'));
  if(!links.length)return;
  var map={},targets=[];
  links.forEach(function(a){
    var id=a.getAttribute('href').slice(1);
    map[id]=a;
    targets.push({a:a,el:document.getElementById(id)});
  });
  function pick(id){links.forEach(function(a){a.removeAttribute('aria-current');});
    if(map[id]){map[id].setAttribute('aria-current','true');center(map[id]);}}
  function center(a){   // 仅窄屏横条模式需要：把高亮项滚进可视区中部
    var ol=a.parentElement&&a.parentElement.parentElement;
    if(!ol||ol.scrollWidth<=ol.clientWidth+2)return;
    var left=a.offsetLeft-(ol.clientWidth-a.offsetWidth)/2;
    if(Math.abs(ol.scrollLeft-left)>24){ol.scrollTo({left:left<0?0:left,behavior:'smooth'});}
  }
  /* 按「阅读线」判定当前节：取 DOM 顺序中最后一个 top<=120 的落点。
     不用 IntersectionObserver —— 多节同时进入判定带时回调顺序不确定，
     高亮会随机停在上一节（2026-11-03 实测）。 */
  var ticking=false;
  function spy(){
    ticking=false;
    var cur=null,i,el;
    for(i=0;i<targets.length;i++){
      el=targets[i].el;
      if(el&&el.getBoundingClientRect().top<=120){cur=targets[i].a;}
    }
    if(!cur){cur=links[0];}
    if(cur.getAttribute('aria-current')!=='true'){
      pick(cur.getAttribute('href').slice(1));
    }
  }
  function onScroll(){
    if(ticking)return;
    ticking=true;
    if(window.requestAnimationFrame){window.requestAnimationFrame(spy);}else{setTimeout(spy,60);}
  }
  window.addEventListener('scroll',onScroll,{passive:true});
  window.addEventListener('resize',onScroll);
  spy();
})();
@E@
</script>"""
JS = JS.replace('@S@', JS_START).replace('@E@', JS_END)


def strip_tags(s):
    """去掉小标签并还原实体，用于生成目录条目的纯文本。"""
    s = re.sub(r'<small\b[^>]*>.*?</small>', '', s, flags=re.S)
    s = re.sub(r'<span class="en"[^>]*>.*?</span>', '', s, flags=re.S)
    s = re.sub(r'<[^>]+>', '', s)
    s = s.replace('&amp;', '&').replace('&nbsp;', ' ')
    return re.sub(r'\s+', ' ', s).strip()


def label_of(text, limit=14):
    """标题 → 目录条目：破折号前截断，超长加省略号。"""
    text = re.split(r'\s*[—–]{1,2}\s*', text)[0].strip()
    text = text.rstrip('：:，,。.').strip()
    return text if len(text) <= limit else text[:limit].rstrip() + '…'


def collect(body, mode=FULL_MODE):
    """收集符合目录模式的标题和源位置。"""
    items = []
    pattern = re.compile(
        r'<(?P<tag>h2|h3)\b(?P<attr>[^>]*?)>(?P<inner>.*?)</(?P=tag)>',
        re.S | re.I)
    for m in pattern.finditer(body):
        start = DOM()
        start.feed('<%s%s>' % (m.group('tag'), m.group('attr')))
        tag = m.group('tag').lower()
        if not toc_heading(tag, classes(start.root.children[0]), mode):
            continue
        inner = m.group('inner')
        num = ''
        nm = re.search(r'<span class="num"[^>]*>(.*?)</span>', inner, re.S)
        if nm:
            num = strip_tags(nm.group(1))
        raw = strip_tags(inner)
        # 先剥编号、再判长：编号不能占用 14 字预算（2026-11-03 第 29 篇实测缺陷 ——
        # 「1研究内容一句话 & 核心指标」按 15 字判超长，本应 14 字恰好不截）
        n2 = re.match(r'^\s*(\d+(?:\.\d+)?)', raw)
        if not num and n2:
            num = n2.group(1)
        body_text = raw[n2.end():] if n2 else raw
        body_text = body_text.strip()
        # label 按「——」截断并限 14 字；title 保留「——」后的副题，否则悬停无增量信息
        label_src = re.split(r'\s*[—–]{1,2}\s*', body_text)[0].strip().rstrip('：:，,。.').strip()
        label_src = label_src or body_text
        text = label_of(label_src)
        items.append({'tag': tag, 'attr': m.group('attr'), 'start': m.start(), 'insert_id': m.end('attr'),
                      'num': num, 'text': text, 'full': body_text})
    return items


def ensure_ids(html, items):
    """为缺 id 的标题补 id（用章节号命名）；已有 id 复用。

    优先级：h2 若直接位于已命名的 <section id="x"> 内，直接复用该 section 的 id——
    这样锚点滚到 section 顶端、scroll-margin-top 生效，且不重复造 id。
    """
    sec_ids = {}
    id_attr = re.compile(r'\s+id\s*=\s*(["\'])(.*?)\1', re.I)
    for m in re.finditer(r'<section\b([^>]*)>(.*?)</section>', html, re.S | re.I):
        section_id = id_attr.search(m.group(1))
        if section_id and (headings := collect(m.group(2), mode=COMPACT_MODE)):
            sec_ids[m.start(2) + headings[0]['start']] = unescape(section_id.group(2))

    ids = []
    insertions = []
    used = {unescape(m.group(2)) for m in id_attr.finditer(html)}
    for idx, it in enumerate(items, 1):
        m = id_attr.search(it['attr'])
        if m:
            new_id = unescape(m.group(2))
        elif it['tag'] == 'h2' and it['start'] in sec_ids:
            new_id = sec_ids[it['start']]
        else:
            base = ('sec-' + it['num'].replace('.', '')) if it['num'] else ('sec-h%d' % idx)
            new_id, k = base, 2
            while new_id in used:
                new_id = '%s-%d' % (base, k)
                k += 1
            used.add(new_id)
            insertions.append((it['insert_id'], new_id))
        ids.append(new_id)
    for offset, new_id in reversed(insertions):
        html = html[:offset] + ' id="%s"' % new_id + html[offset:]
    return html, ids


def esc(s):
    """属性值转义：标题里常有 & 与引号。"""
    return (s.replace('&', '&amp;').replace('<', '&lt;')
             .replace('>', '&gt;').replace('"', '&quot;'))


def build_nav(items, ids, mode):
    lis = []
    for it, i in zip(items, ids):
        num = '<span class="tn">%s</span>' % it['num'] if it['num'] else ''
        lis.append('<li><a href="#%s" title="%s">%s%s</a></li>'
                   % (esc(i), esc(it.get('full') or it['text']), num, esc(it['text'])))
    return ('%s\n<nav class="toc" %s="%s" aria-label="页内导航">\n<ol>\n%s\n</ol>\n</nav>\n%s'
            % (HTML_START, TOC_MODE_ATTR, mode, '\n'.join(lis), HTML_END))


def remove_block(html, start, end):
    """删除标记块，并吃掉尾随换行，保证反复注入不累积空行。"""
    pat = r'[ \t]*' + re.escape(start) + r'.*?' + re.escape(end) + r'[ \t]*\n?'
    return re.sub(pat, '', html, flags=re.S)


def process(path, dry=False, min_items=3, remove=False, h2_only=False):
    path = Path(path)
    html = path.read_text(encoding='utf-8')
    orig_len = len(html)

    if remove:
        for s, e in ((CSS_START, CSS_END), (HTML_START, HTML_END), (JS_START, JS_END)):
            html = remove_block(html, s, e)
        html = re.sub(r'\n?<script>\s*</script>', '', html)
        html = re.sub(r'\n{3,}', '\n\n', html)
        # 剥离注入时新增的 id（本脚本只用 sec- 前缀，存量 44 篇实测该前缀命中 0 次）
        html = re.sub(r'\s+id="sec-[0-9A-Za-z_-]+"', '', html)
        if not dry:
            path.write_text(html, encoding='utf-8')
        print('REMOVED  %s  (%+d B)' % (os.path.basename(path), len(html) - orig_len))
        return 0

    # 先清旧块（幂等）
    for s, e in ((CSS_START, CSS_END), (HTML_START, HTML_END), (JS_START, JS_END)):
        html = remove_block(html, s, e)
    html = re.sub(r'\n?<script>\s*</script>', '', html)
    html = re.sub(r'\n{3,}', '\n\n', html)

    mode = COMPACT_MODE if h2_only else FULL_MODE
    items = collect(html, mode)
    if h2_only and len(items) != TOP_LEVEL_COUNT:
        print('ERROR    %s  三大区目录需要恰好 %d 个大区标题' % (os.path.basename(path), TOP_LEVEL_COUNT))
        return 2
    if len(items) < min_items:
        print('SKIP     %s  标题仅 %d 条（< %d）' % (os.path.basename(path), len(items), min_items))
        return 3

    html, ids = ensure_ids(html, items)
    nav = build_nav(items, ids, mode)

    if '</style>' not in html:
        print('ERROR    %s  缺少 </style>' % os.path.basename(path))
        return 2
    html = html.replace('</style>', CSS + '\n</style>', 1)

    # 插入点：`.wrap` 之后、masthead 之前 —— 目录必须首屏可见（2026-11-03 实测：
    # masthead 高 526–968px，挂在它后面时 900x650 及更小的窗口一进来根本看不到目录）
    m_wrap = re.search(r'<div[^>]*class="[^"]*\bwrap\b[^"]*"[^>]*>\s*', html)
    for m_pos in (m_wrap, re.search(r'<header\b', html),
                  re.search(r'<section id="overview">', html), re.search(r'<section\b', html)):
        if m_pos:
            pos = m_pos.end() if m_pos is m_wrap else m_pos.start()
            break
    else:
        print('ERROR    %s  找不到 .wrap / <header> / <section> 插入点' % os.path.basename(path))
        return 2
    html = html[:pos] + nav + html[pos:]

    html = re.sub(r'\n?</body>', lambda _: '\n' + JS + '\n</body>', html, count=1)

    _, _, _, problems = inspect_toc(html, required=True)
    if problems:
        print('ERROR    %s  %s' % (os.path.basename(path), '; '.join(problems)))
        return 2
    if not dry:
        path.write_text(html, encoding='utf-8')
    print('%-8s %s  %d 条 / %+d B' % ('DRY-RUN' if dry else 'OK',
                                      os.path.basename(path), len(items), len(html) - orig_len))
    for it, i in zip(items, ids):
        print('           #%-12s %s %s' % (i, it['num'], it['text']))
    return 0


def main(argv):
    if not argv or argv[0] in ('-h', '--help'):
        print(__doc__)
        return 2
    dry = '--dry-run' in argv
    h2_only = '--h2-only' in argv
    remove = '--remove' in argv
    min_items = 3
    if '--min-items' in argv:
        min_items = int(argv[argv.index('--min-items') + 1])
    paths = [a for a in argv if not a.startswith('--') and not a.isdigit()]
    rc = 0
    for p in paths:
        if not os.path.isfile(p):
            print('ERROR    找不到文件：%s' % p)
            rc = 2
            continue
        rc = max(rc, process(p, dry=dry, min_items=min_items, remove=remove, h2_only=h2_only))
    return rc


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
