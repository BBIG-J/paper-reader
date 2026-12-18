# 校验案例库与跨脚本经验

> 本文件是 paper-reader 的按需参考；主流程见 `SKILL.md`。

### L3 校验案例库（原始条目）

> 下列条目是长期实测累积的踩坑记录，**只增不改、保持原顺序**。不要从头通读——按主题用下表定位：

| 主题 | 在案例库中搜这些锚点 |
|---|---|
| SVG 计数 / 越界 / 压盖 | `统计 rect rx=9`、`path 坐标解析`、`期望值必须按生成逻辑重算`、`图例末尾的 end-anchored` |
| 流程被降级成列表 | `SVG 之后不含 <ol>`、`contrib` / `limit` |
| 关键词回溯与假 FAIL | `连字符断行`、`HTML 转义还原`、`图内信息`、`实际呈现形态`、`术语校验词必须先在抽取全文里 search` |
| 溢出 / 破版 / 渲染 | `table-wrap`、`伪元素假溢出`、`cite-plain`、`grid-column: span 2`、`Chromium 对超长元素` |
| 长页面写入 / 文件操作 | `分段写入`、`67900 字符`、`assemble`、`同步盘`、`shell PATH` |
| 版式与裁切（按刊） | `RSC 双栏`、`Scheme 1`、`eTransportation`、`Energy Storage Materials`、`J. Energy Chem.`、`Applied Energy`、`Nature 系列版式`、`显式定框` |
| 数值与口径 | `两套统计口径`、`原文自相矛盾`、`越优方向`、`摘要的相对提升百分比` |
| 路径与中文 | `find_pdf()`、`encodeURI()` |
| 自动追加更新 | 文末「补充更新（自动维护）」区；索引见 [updates.md](updates.md) |

- 统计 `rect rx=9`（步骤）、`circle r=14`（编号）、`polygon`（菱形，**记得 +1 图例里的菱形图标**）、
  `rect rx=8`（分支卡，每张卡 2 个 rect）、`rect rx=23`（起止），与期望值比对；箭头 `marker-end` 数 = 主干连线 + 回路 + 图例 2 条
- 检查 SVG 之后不含 `<ol>` / `<li>`（防止流程被降级成列表）。
  **注意窗口别开太大**：3.3 节常配两张「为什么这样选型 / 为什么引入 XX」的解释卡
  （`two-col` 里的 `contrib` / `limit`，内部合法使用 `<ol>`），若落在 1200–1500 字符窗口内会**假 FAIL**。
  判定时先打印首个 `<ol>` 的 offset 与其前 200 字符，确认父容器是解释卡还是"步骤列表"；
  属于 `class` 含 `contrib` / `limit` 的容器即视为通过。
- HTML 标签平衡校验时，SVG 的 `path/circle/rect/line/polygon/polyline/use/stop/image` 等必须进 void 集合，否则误报未闭合
- **path 坐标解析必须按命令语义取值**：`H` 只取 x 比 VW，`V` 只取 y 比 VH，`M`/`L` 的坐标是**成对 (x, y)** 要交替比对。
  把所有数字统一按 x 比 VW 会把 `M290 1680` 里的 y=1680 误判成越界 —— 这是最容易出现的假 FAIL
- **期望值必须按生成逻辑重算，不要凭记忆填**。实测值算错的代价远小于期望值填错。直接把这段粘进校验脚本，**不要手填数字**：

  ```python
  # 全部期望值从 STAGES 现算（levels 整组只算 1 个节点，不是卡片数）
  seq    = [n for n in STAGES if n['type'] in ('start', 'step', 'diamond', 'levels', 'end')]
  cards  = sum(len(n['items']) for n in STAGES if n['type'] == 'levels')   # 分支卡总数
  n_dia  = sum(1 for n in STAGES if n['type'] == 'diamond')                # 菱形总数
  d_card = sum(1 for n in STAGES if n['type'] == 'diamond' and n.get('to_cards'))  # 接了卡的菱形数
  loops  = 3                                                               # 回路条数，按实际改

  exp = {
      'step_rect_rx9': len([n for n in STAGES if n['type'] == 'step']),    # 步骤节点
      'circle_r14'   : len([n for n in STAGES if n['type'] == 'step']),    # 编号圆
      'polygon'      : n_dia + 1,          # +1 = 图例里的菱形图标
      'rect_rx8'     : cards * 2,          # 每张卡 = 外框 + 标题条；无卡时为 0
      'rect_rx23'    : 2,                  # start + end
      # 主干箭头 ≠ 节点数−1：菱形→N 张卡产生 N 个箭头（每卡一个），levels→下一节点只产生 1 个
      'marker_end'   : (len(seq) - 1) - d_card + cards + loops + 2,        # 主干 + 回路 + 图例 2 条
  }
  ```

  **公式说明**：主干 = `(序列节点数 − 1) − 接卡菱形数 + 分支卡总数`。
  只有**一个**菱形接卡时，它退化为常见写法 `(节点数 − 1) + (卡数 − 1)`；有**两个及以上**接卡菱形时后者会多算，必须用上面的通式。

  | 实例 | N | 接卡菱形 | 卡数 | 回路 | 主干 | marker_end |
  |---|---:|---:|---:|---:|---:|---:|
  | DiscoRL | 15 | 1 | 3 | 3 | 14−1+3 = **16** | 16+3+2 = **21** |
  | 另一篇 | 16 | 2 | 5（2+3） | 3 | 15−2+5 = **18** | 18+3+2 = **23** |

  误按 17 节点算会得到 23 而假 FAIL —— **`levels` 千万别按卡片数计入节点数**。
  - **图例末尾的 end-anchored 统计文字会压到「主流程方向」**（实测：`共 19 个图形节点 · 11 个主步骤 · 3 处判断 · 3 条回路`
    宽 297pt、起点 663，而「主流程方向」结束于 x=715 → 重叠 52pt，文字糊在一起）。
    **硬规则：图例摘要的起点必须 >「主流程方向」文本右边界**。缩短为 `共 19 节点 · 11 步骤 · 3 判断 · 3 回路`（宽 220pt、起点 740）即安全。
    **生成器已内置「图例横向重叠检查」**：把各图例项按 `(x0, x0+text_w)` 排序求交，非空即 FAIL。
  - **图例计数必须按实际 STAGES 重算**，不能照抄设计稿：初版写「20 个图形节点 · 12 个主步骤」，
    实际 STAGES 只有 11 个 `step` + 3 菱形 + 3 卡 + 2 起止 = **19**。
    与 `marker-end` 期望同源——**都从 STAGES 现算**，不要凭记忆填。
- **扩展数据图 / 补充材料图要单独裁**：caption 正则只认行首 `Fig. / Figure`，
  "Extended Data Fig. N |" 命中不了；改用图像块 bbox 外扩定框（见 `crop_figures_caption.py` 坑 9）。
- **关键数字命中检查要先做 HTML 转义还原**：正文里写 `&gt; 10%`，检查串却是 `>10%` 会误报未命中
  （且大小写/空格也要一致）。复查时按转义后的形态（`&gt; 10%`）再比对一次
- **关键词回溯原文前必须合并 PDF 的连字符断行**：PDF 提取文本里长词会被切成 `mov-\ning`，
  直接 `'autoregressive integrated moving average' in full` 会**假 FAIL**。
  先归一化再匹配：`full_n = re.sub(r'-\s*\n\s*', '', full)`，再 `re.sub(r'\s+', ' ', full_n)`。
  实测本文正文用的是全称而非 `ARIMA` 缩写，两者都要在 HTML 里出现（写全称 + 括注缩写）。
- **关键词表要分两组：「正文可回溯」与「图内信息」**：
  作者常在**图里**标注 R²、相关系数、误差值，正文只写定性描述（本文 Fig.3g/h 标注
  `R² = 0.911 / correlation: -0.954`、`R² = 0.964 / 0.982`，正文仅说"high correlation coefficient as well as the R2"）。
  这类数字**只能从裁切后的图里读出**，不能进"原文可回溯"组（否则必然 4 个假 FAIL）。
  分组校验：正文组查 `full_n`，图内组只查 `html` 含该字符串即可，并在报告里注明来源为 Fig.N。
- **图内信息核对靠"读裁切图"这一步**：Step 1 裁完图后要**逐张读取裁切图**（或先拼一张 contact sheet
  快速扫一遍），既复核截断/污染，也把图内标注的关键数字抄进内容分析——这是正文提取拿不到的增量信息。
- **长 HTML 一次性写入文件可能被截断（实测在 67900 字符处断掉）**：
  写完必须 `tail -c 400 <file>` 确认结尾是 `</html>`，若断在半句，用局部编辑以"最后一段残缺文本"为
  `old_string` 补齐剩余部分（含 footer / script / 闭合标签）。
- **同步盘（百度网盘等）会短暂锁文件**：文件写入报
  `EBUSY: resource busy or locked, open '...'` 时，`sleep 2~3` 后原样重试即可成功，
  不要改写路径或另存新文件。生成大批产物前可先把临时脚本/截图放到系统临时目录
  （`<临时目录>/...`），只把最终 HTML 与 figures 留在同步盘目录。
- **校验关键词表必须来自原文实测，不许凭印象写**：先 grep 全文统计术语命中数（如 `t.count('XGBoost')`），
  只把命中 ≥1 的术语放进校验表。实测（aging matrix 论文）凭印象写了 XGBoost / Elastic Net / PCA / k-means，
  原文实际只用了 random forest + SHAP，导致 5 个假 FAIL
- **校验词必须用「实际呈现形态」**：正文中文化后，英文原词根本不会出现 ——
  `decision tree` / `5-min` / `300 data points` / `strain gauge` / `10,000 Hz` / `28th cycle` / `50% earlier`
  全部假 FAIL；应分别写成 `决策树` / `5 分钟` / `300 点` / `应变片` / `10 000 Hz`（或核对 HTML 里的写法）/ `第 28 圈` / `提前 50%`。
  原则：校验表里的每个词都要能在 HTML 里 grep 到，写表前先用 `h.count(k)` 自测一遍
- **「先图后结论」校验必须按 `<figure>` 块边界判定，不能用固定字符窗口**：
  初版逻辑「`class="fig-label"` 之后 2600 字符内找 `class="conclusion"`」会因 `fig-explain` 较长（> 2600 字符）而误报 FAIL。
  正确写法：`re.findall(r'<figure>(.*?)</figure>', h, re.S)`，逐块要求同时含 `figure-img` 与 `class="conclusion"`。
  另：graphical abstract（Fig.1 图形摘要）也要补一个 `conclusion` 块，保证 9 图 9 结论结构统一、校验无例外
- **「防溢出」的长 token 校验只统计拉丁串**：中文按字换行**没有溢出风险**，
  而 `re.findall(r'\S+', body)` 会把 100 字符的中文长句整块当成一个 token 而假 FAIL
  （实测命中 `圈）。这种"同体系内部的不一致性"正是…` 与 `国家自然科学基金（52107229）；…`）。
  正确口径：`re.findall(r'[A-Za-z0-9][A-Za-z0-9./:_\-@+%,()\[\]]*', body)`，阈值 60 字符。
  实测本篇最长拉丁 token = 46 字符（即 DOI 链接），校验通过。
- **术语校验词必须先在抽取全文里 `search` 一遍再定稿**（否则假 FAIL 三连）：
  实测 `capacity regeneration` → 原文实为 `capacity regenerates`；
  `ResBlock` → 原文实为 `residual block`（全文无 `ResBlock`）；
  `1.61 / 1.39 / 0.918` → **属 Table V 图内信息，全文文本不存在**（见上文「矢量表格」条）。
  纪律：**HTML 里的措辞要贴原文，校验表里的词要贴 HTML**，两边先对齐再跑脚本。
- **校验脚本的每一轮 FAIL 都要先判「是真问题还是口径问题」**：本篇 6 项 FAIL 里 4 项是口径问题
  （图内数字 ×3 + 中文长句 ×1）、2 项是真问题（HTML 措辞与原文不一致）。
  口径问题的正确处置是**修口径**（改校验表/正则），真问题的正确处置是**修 HTML**，
  两者混着改会把页面越改越偏。
- **RSC 双栏模板的图注悬挂缩进**：图注首行 x0 可能小于图像块左缘，`x0<=cx1+6 and x1>=cx0-6` 会漏配图号；
  `crop_figures_bbox.py` 已加 `cap_ok()`（wide 图放宽为 x 区间有交集），且题注下缘按题注实际横向范围续行，
  保证多行图注末行不被截断
- **Unix shell 偶发 PATH 损坏**（`ls/cd/dirname: command not found`）：命令前加 `export PATH="/usr/bin:/bin:$PATH"` 即恢复；Windows 下检查并修复 `PATH` 即可
- **Elsevier 系「Scheme 1」类非 Figure 编号的图**：`crop_figures_bbox.py` 的图号正则只认 `(Fig|FIGURE|Figure)\s*\.?\s*\d`，
  "Scheme 1." 会输出 `no-cap`（裁切本身不受影响，仍然完整）。交付时在 HTML 里手工写成
  `<span class="fig-label">Scheme 1 · xx</span>` 即可，不要以为裁切失败
- **eTransportation（Elsevier 单栏 A4，页宽 595pt）**：正文图是**真实光栅块**（`type==1`），
  直接 `crop_figures_bbox.py --dpi 220` 默认参数即可，实测 **8/8 完整**（Scheme 1 + Fig.1–7，
  内容 x 约 40–557 在默认外扩范围内，无需手工 `--x0/--x1`）。
  判据：先跑一次 `type==1` 探查，若每页有 1 个大图像块（宽 400–520pt）就用 bbox 法，
  只有页眉 logo 小图才转 `crop_figures_caption.py`
- **Energy Storage Materials（Elsevier 单栏 A4，页宽 595pt）**：与 eTransportation 同类，
  正文图为**真实光栅块**（`type==1`，宽 469–493pt），`crop_figures_bbox.py --dpi 220` **默认参数即 6/6 完整**
  （自动扩到 x[33.6, 563.8]）。p1 只有 4 个小块（期刊 logo 与 badge，8×8pt / 60×65pt），由 deco 过滤自动跳过。
- **同一个期刊、不同年份可能是不同版式——必须逐篇探查，不能按刊名套用**：
  实测 **J. Energy Chem. 68 (2022)**（Liu 2022）是**双栏 A4**（页宽 595pt、**栏分隔线 x≈306**），
  而 J. Energy Chem. 近期卷期（§单栏 Elsevier 条目）是单栏。判据：`len(get_text('dict')['blocks'])` 中大块宽度
  是否集中在 ~240pt（半栏）或跨栏；再核对 `get_drawings()` 里有无 x≈306 的竖线（`is_rule()` 可识别）。
  该篇的图/表分布：
  - **正文图为真实光栅块**（`type==1`）：Fig.1 半栏（241×280pt）、Fig.2/3/4 为宽块（340×392～485pt）；
  - **Table 1 是纯矢量**（页面无对应 `type==1` 块，只有 `get_drawings()` 里的 6 条横线，如 x[307,558] y[597,756]）。
  → **同一篇里"光栅图"和"矢量表"要分别处理**：光栅图走 bbox+题注定框；矢量表用 `get_drawings()` 求线框并集定框。
- **表格裁切必须避开题注（caption）尾行——上界取「题注块 bbox.y1 + 0.1」而非 `seed.y0 − PAD`**：
  Elsevier 的表格题注与表格顶线常常只隔不到 1pt，用统一的 `PAD` 外扩会把题注末行一起框进来。
  实测 J. Energy Chem. 68 (2022) Table 1：题注块 bbox = `(306.6, 572.2, 557.7, 595.8)`，表格顶线 y = **596.5**；
  原 `seed.y0 − 8 = 589` 把题注末行框入（图像顶部出现半行正文），改为 `seed y0 = 603.9 → clip y0 = 595.9` 后干净。
  **定位方法**：`for b in page.get_text('dict')['blocks']` 取文本块，找 `^Table\s*\d+` 的块，读它的 `bbox[3]`（底边）
  与表格线最小 y，取二者之间的安全值。注意题注块常是**两行合一块**，`bbox[3]` 才是真正的底线。
- **中文路径必须用 `find_pdf()` 解析，绝不可手录**（本类任务最高频的报错）：
  用户 `@` 的路径里中文目录名极易录错——实测把 `My EndNote Library.Data`（**点**）录成 `My EndNote Library Data`（**空格**），
  直接 `FileNotFoundError`。且文件名本身可能含中文与空格（如 `退化轨迹-...-A generalizable, data-driven o.pdf`）。
  固定做法：只保留到**目录**，用下面 3 行解析真实文件名：
  ```python
  import os
  def find_pdf(folder):
      hits = [f for f in os.listdir(folder) if f.lower().endswith('.pdf')]
      assert hits, 'no pdf in %s' % folder
      return os.path.join(folder, hits[0])
  ```
  报错排查顺序：① 用 `os.listdir` 打印父目录真实名字（区分 `.` 与空格）；② 确认是文件不是目录。
- **渲染级溢出检测（比目视更可靠）**：模型读不了截图时，用 Playwright 在 1280 / 768 / 420 三个视口
  执行 JS 自查：`document.documentElement.scrollWidth === clientWidth` 且
  遍历所有元素 `el.scrollWidth > el.clientWidth + 2 && !el.closest('.table-wrap')` 必须为空，
  同时 `document.images` 的 `naturalWidth !== 0`（无破图）。实测三视口全部零溢出
  - **JS 语法坑**：`document.images` 是 `HTMLCollection`，**没有 `.forEach`** → 必须写 `Array.from(document.images).forEach(...)`；
    改用 Python Playwright（`envs/default/Scripts/python.exe`，已装 playwright 1.62）时同理。
  - **伪元素假溢出**：用 `::after` + 负偏移做的装饰光晕（如 `.masthead::after{right:-90px;width:320px}`），
    即使父级 `overflow:hidden` 已把它裁剪、文档级 scrollWidth 不变，**元素自身 scrollWidth>clientWidth 仍会被 JS 标记**。
    → 把 `radial-gradient` 直接叠到元素自身的 `background` 上即可彻底消除。判定：若「文档级溢出=0 但某装饰容器被标记」，即属此类假阳性。
  - **排除容器**：`el.closest('.table-wrap') || el.closest('.svg-wrap')` 都要排除（这两者本就设计为可横向滚动）。
- **额外跑一次几何复核**：把所有回路/分支标签（fill 为 `ACC` 或 `GREEN['l']`）的文本框与
  所有 `rx=9/8/23` 节点框、所有菱形框做相交检测。生成器的自检只覆盖 `ACC` 色标签，
  绿色旁通标签需手动纳入，否则可能压在节点上
- **`<pre class="cite-plain">` 引用串缺 `white-space:pre-wrap` 会被卡片裁掉尾部（真实破版，三视口都会复现）**：
  `.card{overflow:hidden}` + `<pre>` 默认 `white-space:pre`（class 里只有 `word-break:break-word`，压不住 pre 的默认值）
  → 长引用串横向溢出、尾部被裁。**抓法**：溢出过滤不能只跳过 `pre` 自身——被跳过的 pre 的
  **祖先**（`.cite-plain-wrap` / `.card`）`scrollWidth` 会爆，所以必须保留"祖先链向上查"这一层。
  修法一行：`.cite-plain{white-space:pre-wrap;}`。**凡复用本 skill 的 CSS 模板都要检查这一条**。
- **摘要的相对提升百分比与正文绝对指标是两套口径，不能互推**（实测摘要写"精度提升 63.5% / 71.1%"，
  正文写"RMSE 2.3%→0.8% / 1.8%→1.1%"，两者算不回同一个数）：两个都引，各注明口径
  （"相对提升百分比" vs "绝对 RMSE"），并在口径说明卡里并列，不要替作者换算。
- **Energy Storage Materials（Elsevier 双栏 A4，2023, 57 卷）**：页 595.3×793.7、栏分隔 x≈306、
  版心 37.6–560，但正文图是**真实光栅块**（跨栏居中，宽 384–420pt）→ `crop_figures_bbox.py`
  默认参数 **9/9 全部完整**（Fig.1–9）；**表 Table 1–6 才是矢量/文本**，需按
  题注块 bbox + `h<1.8 且 w>30` 横线显式定框（左栏表 x[33,294]、跨栏表 x[33,562]，
  含脚注行时下界要再加 ~20pt，如 Table 3 y[46,238]）。**表数字用 `get_text('words')`
  按 y 聚类读最可靠**（列归属不会错，优于整块 `get_text`）。
- **IF 多源核验时警惕"站点口径混装"**：实测 Energy Storage Materials 官网 / journalseches /
  xueshu / haotougao / bowenkj / fabiao 6 源一致给 **19.3（2025 JCR）**，个别聚合站给 20.2
  是把 CiteScore 口径混进来了——**认准 ScienceDirect 官方页 + 3 个以上独立站一致**才定稿。
- **Journal of Energy Chemistry（Elsevier 双栏 A4，2024, 88 卷）图形碎块化**：页 595.3×793.7、
  版心 37.6–557.6，但**图形被拆成上百个碎块**（实测 p3 有 126 个 img block + 2630 条 drawing），
  且存在大量**负宽高的退化 img block**（bbox 如 `(2050.0,709.1,315.6,82.3)`，w/h 为负）
  → `crop_figures_bbox.py` 自动定框完全失效，**必须整篇显式定框**。配套三防线：
  ① `valid(bb) = (w>0.3 and h>0.3)` 过滤退化块（否则并集逻辑被负值炸掉）；
  ② `pollution()` 里题注块（`^(Fig\.|Table)\s` 开头）**不计入正文污染**——题注常落在裁切框内，
     会误报 POLLUT；
  ③ 页面常有**跨整版宽的白色背景矢量**（如 `(37.6,531.7,557.6,753.7)`），显式定框直接取
     x∈[33,562] 全版宽，别试图贴合内容。
- **同一指标在论文里可能有两套统计口径**（实测 Table 4 MAPE 0.61% 是逐样本加权、
  Table 5 MAPE 0.76% 是数据集等权，MaxAPE 3.94% 两表一致）：页面必须加"口径说明"卡
  把两个数并列注明，选型建议以 MaxAPE/SD 优先（一次 >15% 的离群估计即触发误诊）。
- **对比型论文的自认局限要如实呈现**：如超参数搜索不对等（基线模型每训练集随机搜索 20 轮、
  本文模型一次定死全部共用）、电压段选择经验性未做最优段搜索——"最优"结论的公平性边界
  写进局限性区，不要替作者回避。
- **Journal of Energy Storage（Elsevier 双栏 A4，2025, 128 卷）图形=矢量 + 少量光栅碎块**：
  页 595.3×793.7、**栏分隔 x≈306**、版心 37.6–557.6；正文图几乎全是 `get_drawings()` 矢量，
  只在图例/图标处夹 1–8 个小光栅块（<160pt）→ `crop_figures_caption.py` **只裁到 3/21**（只认出
  "图在页顶"的 Fig.6/15/16），**必须整篇显式定框**。定界方法：
  ① **矢量按列分组求并集**（L：x1≤300 / R：x0≥300 / W：横跨）——不分组会把左右栏混成一个
     横跨整页的并集，框必然错；
  ② 「题注 y 区间」+「相邻正文块底边」划 y 窗口；左栏对象 x∈[36,300]、跨栏对象 x∈[36,562]；
  ③ 题注（`^(Fig\.|Table|Algorithm)\s`）不计入正文污染。
  实测 18/18 一次裁成、零越界、零污染（Table 1–4 + Fig.1/2/3/4/5/6/7/8/9/11/12/13/15/16）。
- **复用 CSS 模板前必须 grep 类名清单逐类核对（静默失效，最容易被忽略的一类 bug）**：
  实测上一版交付 HTML 把 KPI 卡写成 `<div class="kv">/<div class="kl">`，而 CSS 只定义
  `.kpi .num` / `.kpi .lab`；`.subtitle`、`.badge.el` 同样是凭印象写出来的、CSS 里根本不存在。
  表现是**无报错、截图也"看得过去"，但数字没有大号加粗样式**。
  修法：切出 CSS 后先 `grep -o '\.[a-zA-Z0-9_.#-]\+{' ` 打一份类名清单，写 body 时逐个对照；
  正文用 `.cn-title`（不是 `.subtitle`）、KPI 用 `.num`/`.lab`、徽章只用 `.j/.if/.v/.oa`。
- **分段写长 HTML 时，闭合标签只由 assemble 脚本输出一次**：head 模板里写了 `</head>\n<body>\n`、
  分段文件 `_p1_body.html` 开头又写一份 → 拼出 `<head> 1 / </head> 2`、`  <body> 2 / </body> 1`。
  纪律：`_pN.html` 只放 body 片段，闭合标签全部交给 `_assemble.py`，并在拼接后 assert 计数。
- **SVG 校验里 `svg.count('viewBox') == 1` 是假 FAIL**：`<defs>` 中的 marker 也带
  `viewBox="0 0 10 10"`。正确口径：`len(re.findall(r'<svg[^>]*viewBox', svg)) == 1`。
- **回路标签放不下时，优先把回路移到"更靠左"的通道，而不是缩短文案**：左侧通道到节点左边界
  （x=290）的余量分别是 x=62→228px、x=96→194px、x=130→160px、x=158→132px。
  中文标签按 1.0em、ASCII 按 0.55em 粗估宽度，超过余量必然压在节点上（实测 165px 的标签在
  x=158 通道压框，移到 x=96 即通过）。
- **校验关键词要区分"原文形态"与"页面形态"的差异**：同一对象在两处可能写法不同——
  原文写 `18,650`（带逗号）而页面写 `18650`；原文写 `constant current` / `sliding window` /
  `Interquartile Range` / `differential voltage` / `incremental capacity` / `residual` / `Tongji`
  而页面全中文化。做法是**在 HTML 里补注英文原词**（"恒流（constant current, CC）"、
  "四分位距（Interquartile Range, IQR）"），数字则两边各按实际形态核对。

- **Nature 系列版式（Nat Mach Intell / Nat Energy 等）与 Elsevier 双栏的差异**：A4 595.3×790.9pt、
  栏分隔 x≈300、版心 41–555；正文图几乎**全矢量**（单页 `get_drawings()` 数百条、光栅块只有零星几个），
  没有现成图像可裁 → 必须走显式定框 + 矢量并集渲染那条路，`extract_figures.py` 这类"找图"脚本会空手而归。
- **原文自相矛盾时的定夺法（多方交叉投票）**：正文一句话与表格/图题/数据声明冲突时，不要二选一猜，
  用"Table + Data availability + 图题 + Discussion"四方交叉验证取多数；摘要中显式标注矛盾及所采口径
  （实测 Roman 2021 把 Group II/III 的充电协议写反，Table 1 + Data availability + Fig.4/5 + Discussion
  四处一致推翻正文那句）。
- **不确定性类论文的指标必须写清"越优方向"**：校准分 C 以 90% CI 为参考，**理想值是 90 而非 100**；
  锐度 Sh 是平均标准差、越小越锐；PEP 是"低于真实值的提前预测占比"、越高越保守。不写方向，读者会把
  C=100 误读成"完美校准"、把 Sh 大误读成"好"。
- **render 检测中 `.svg-wrap` 是 `overflow-x:auto` 且 `.svg-figure` 带 `min-width`** → 窄屏下 SVG 宽于
  容器是既定的横向滚动设计，不是越界；判定前必须读 `getComputedStyle(sw).overflowX`，auto/scroll 即放行。
- **多算法并行对比用 `levels` 节点（N 张卡）而不是 N 个 `step` 节点**：4 张卡只占 100px 高，
  4 个 step 要占 4×88=352px，且 levels 天然表达"并行分支 + 汇流"语义（上下各自动画汇流线）。
- **Elsevier 双栏（A4 595.3×793.7、栏分隔 x≈300）的全文提取必须按栏重排**：直接按 `y` 排序会把左右栏
  正文交错成一段读不通的文本（实测 68.6k 字符不可用）。做法是给每行打 `[W/L/R y]` 标签，分栏后各按 y 排序，
  再按 L→R 拼接（实测 83.1k 字符可用）。**W = x0<300 且 x1>300 的横跨行**（题注、表格标题）。
- **嵌入位图的"拼接体"不能用逐块裁切**：Elsevier 新版式的正文图多为 `blocks[type==1]` 整幅位图（好办），
  但框架示意图（Fig.1 类）常是「20+ 个小图标块 + 矢量文字」拼出来的，`crop_figures_bbox.py` 会切出 20 多个碎片。
  解法是**显式定框**（手工给每项的 page/x0/y0/x1/y1）+ **双重校验**：凡与裁切框交集 >30% 面积的图像块
  *或文本行* 必须完全落在框内，否则 FAIL。实测 21 项一次通过，且能同时防"切掉轴标签"。
- **表格裁切要去掉题注**：HTML 已有 `fig-label` + `fig-cap`，若裁切框含原题注，页面会出现两遍
  "Table 4 / The comparison of battery SOH estimation."。取 `y0 = 题注末行 y1 + 0.5` 即可。
  另：**表格 DPI 用 320**（原表常只有 250pt 宽，240dpi 在 1100px 容器里被放大 1.3× 会发虚），正文图仍用 240。
- **凡涉及表格数值，必须看图核对，不能只信文本层**：`get_text('dict')` 会把多行表头的列串在一起——
  实测把 Table 1 的「放电截止电压 2.7/2.5/2.2/2.5 V」误读成「电池容量 2.7/2.5/2.2/2.5 Ah」，
  并据此写出"差异只在容量"的错误解读，切图后才纠正（真实情况是容量全是 2 Ah，差异在放电截止电压=DoD）。
  表格类结论一律以渲染图为唯一依据。
- **Chromium 对超长元素的截图有上限（约 16384px）**：页面 31.5k、单节 25.4k 时 `element.screenshot()`
  会拼接错乱（同一段内容重复出现），据此判断"内容重复"会误判。**长页面校验用「scrollTo + 视口截图」**，
  或先用 `getBoundingClientRect().top` 打印各锚点纵坐标确认单调性。

### 裁切与写作经验（跨脚本，不属于任何单个脚本）

下列条目跨 `crop_figures_*.py` 与 HTML 写作两个环节，按主题累积。

**裁切与版式识别**

- **双栏页中部的矢量图：caption 脚本假设"图在页顶"会大量漏裁，改显式定框**（Applied Energy 2022 实测，
  `crop_figures_caption.py` 只裁到 4/13 —— Fig.2/3/4/5/6/9/10 都在栏中部）。定框流程：
  ① 以「真题注 y 区间」+「相邻正文块底边」划 y 窗口；② 窗口内取**按列分组**的非装饰矢量 rect 并集 +
  全部文本 span 并集（**不按列分组求并集会把左右栏混在一起**，实测 p5 union x1 被右栏撑到 549.6）；
  ③ 跨栏图 x 取 [36,562]、半栏图 x 取 [31–33,303]（左栏）或 [306,562]（右栏）。
  实测 13/13 一次裁成、零正文污染。
- **「Fig. N shows…」开头的正文块会伪装成题注**（实测 "Fig. 2 shows the voltage curves from 100% to 80% SOH…"
  是右栏正文段落块）。真题注的判据：**以句点收尾的单行短块、x0 居中或栏首**；正文段落块只用于划 y 上界。
- **同一篇里光栅图与矢量图并存**（实测 Applied Energy 2022 仅 Fig.3 是 type==1 光栅块 340×192pt，
  其余全矢量）：光栅块直接用 bbox + 轴标签外扩定框，不必套 caption 法。
- **同刊不同年份排版可能不同，必须逐篇探查**：Applied Energy 2024（375 卷）正文图以光栅为主，
  2022（322 卷）几乎全矢量——不能按刊名套用第 1 步的版式结论。
- **表格能否文本提取要逐篇验证**：同刊 2022 篇的 Table 1/2/3 全部可从文本层读数（与 2024 篇的
  矢量轮廓表格相反）；但**列序会被打乱**（实测 Table 1 的 Cell Number 列拆成两行、组行错位），
  写 HTML 前用裁切图放大核对列归属。

**数值呈现与写作**

- **原文数字自相矛盾时如实并列，不替作者圆场**（实测摘要/结论 RMSE 0.7745/1.0837/0.7208/1.5795% 与
  Table 2/3 明细 0.7888/1.1194/0.4416/1.5795% 仅 1/4 组一致）：3.4 设「口径说明」卡，
  正文以明细表为准、摘要口径并列注明。
- **`<b>` 与 `<strong>` 混用易闭合错配**（同一段落里 `<b>…</strong>`）→ 标签平衡校验能抓到；
  写作时**全文统一用一种强调标签**更稳。
- **分段写入时 `<div class="wrap">` 跨段**：p1 只写到 02 节，`.wrap` 的闭合必须记得补在
  最后一段（footer 之前），否则 div 计数 +1 失衡。
- **file:// URL 含中文路径时用 `encodeURI()`**，不要手工百分号编码（易错且报错只有
  ERR_FILE_NOT_FOUND，难排查）。
