# 论文分析与页面结构

> 本文件是 paper-reader 的按需参考；主流程见 `SKILL.md`。

### Step 2: Analyze paper content

Extract the following items for the visual abstract:
- Title (English + Chinese translation)
- Authors, affiliations, corresponding authors
- Journal / venue, year, volume, DOI, publication date
  - **IF 必须取最新 JCR 年度，且多源交叉验证**（≥3 个独立来源一致才写入页面）。
    单一聚合站会把上一年的值标成当前年度（实测 journalsimpactfactors 把 Joule 35.4 标为「2025 metric year」，
    而 ablesci / goingpub / ooir / mdwiki / 图书馆公告 5 源一致给出 **37.1（2025 JCR，2026-06 发布）**）。
    页面徽章写 `IF <最新值>（<JCR 年度>，Q1，<学科> <排名>）`，必要时在正文补一句「上一年度 <旧值>」。
- TL;DR: one-sentence summary of the problem, method, and key result
- Research problem / motivation (core pain points)
- Experimental methods (battery test protocol, dataset, train/test split)
- Innovative method framework (data analysis, modeling, ML/DL architecture, novel algorithms, mechanisms)
- Key results with numbers (RMSE, MAPE, R², improvement percentages, etc.) and original figure/table references (e.g. Fig. 5, Table 4)
- Conclusions
- Contributions (3–5 bullet points)
- Limitations & future work (2–4 bullet points)
- Citation string

Keep numbers faithful to the paper. If an exact value is not available, approximate or use the stated improvement percentage rather than inventing raw values.

### Step 3: Match figures to key conclusions and metrics

This is the core design rule. **Match each cropped figure to a specific key conclusion or core metric — never insert a figure where there is no genuine connection.**

1. Re-read the key conclusions and core metrics from Step 2. Identify which claims would benefit from visual support.
2. Review each `figure_crop` entry in `extraction_summary.json` (use `page_N_full.png` for context). Ask: "Does this figure substantiate a specific conclusion or metric?"
3. Map each included figure to its conclusion/metric, then write a caption that states:
   - a **label chip** (图N / Fig.N) if the figure number was captured
   - a **detailed explanation** of how it substantiates the conclusion/metric（用户明确要求：**无需标注原文来源/章节位置**，但必须对图表所支撑的结果或结论给出详细说明，措辞用「支撑的结论：」「图表展示：」「装置说明：」等引导词开头）
4. Skip figures that cannot be mapped to any conclusion or metric — do not force inclusion.
5. All image paths use relative notation: `figures/xxx.png`.

**图文顺序（用户明确要求）**：关键结果（3.4）必须遵循**「先图/表、后结论」**——先放裁切图/表格，再放一个 `<div class="conclusion">`（带「结论」标签的强调块）给出结论文字。

#### 页面导航（TOC，2026-11-03 新增；缺失 = P1，遮挡标题 = P0）

本页固定有 8 个落点（三大区 + 3.1–3.5），而实测 44 篇的字符数中位 **5.7 万**、最长 **11.9 万**（≈1.8 万像素高）。
**长页面没有页内导航 = 交付缺陷**，每篇都必须带一条目录。

**形态：桌面左侧竖栏 + 窄屏顶部横条**（2026-11-03 按用户要求由「只做横条」改为左侧竖栏）：

- **≥961px**：`.wrap` 改两列栅格 `198px minmax(0,1fr)`、列距 26px，目录占第 1 列，
  `position:sticky; top:14px; align-self:start`，`grid-row:1/span 200` 让吸附区间覆盖全页。
  正文由 1152px 收窄到 926px（实测本文 13 张表零内部滚动、SVG 比例不变）。
- **≤960px**：`.wrap` 回落 `display:block`，目录变回顶部横条、`ol` 横向滚动。
  **不要把竖栏硬塞进窄屏**——900px 视口下正文只剩 628px，`min-width:760px` 的表必须内部滚动。
- 不做抽屉/浮层：要额外一层 JS 与焦点管理，收益不抵风险。
- 两栏时 **masthead 也跟着进第 2 列**（不跨栏），否则目录会从报头下方才开始，首屏又看不见（硬边界 5）。

| 项 | 规定 |
|---|---|
| DOM 位置 | `.wrap` 的**第一个子元素**（栅格第 1 列），masthead 与全部 section 排在第 2 列。sticky 从首屏起生效。**不要放到 masthead 之后**——masthead 实测高 526–968px，放后面在 900×650 / 768×700 / 420×700 三种常见窗口一进来就看不见目录（2026-11-03 用户实测反馈） |
| 条目来源 | 只扫 `<h2 class="sec-title">` 与 `<h3 class="sub">`；**不扫 `<h4>`、不扫 SVG 里的 `<text>`**（会捞进节点标签）；按 DOM 顺序，不重排 |
| 条目文本 | 去掉 `<small>`（英文副题）与 `<span class="en">`；**先去编号再计长**——编号不占 14 字预算（2026-11-03 实测：`1研究内容一句话 & 核心指标` 被按 15 字判超长、误加 `…`，实为 14 字恰好不截）；遇 `——` 截断；超 14 字加 `…`；**`title` 写编号之后的完整标题（含 `——` 后副题），不是截断结果**，否则悬停与标签同样长、等于没有 tooltip |
| 锚点 id | 优先**复用父 `<section id>`**（如 `overview` / `core` / `s31`）；缺失时按章节号生成 `sec-31`；**已有 id 一律不覆盖**；同名冲突依次加 `-2`、`-3` |
| 遮挡防护 | 由注入脚本自动加 `scroll-margin-top`：窄屏横条为 **58px**，桌面侧栏（≥961px）为 **22px**。不要手工改成全局固定值；缺它标题会被目录条压住 |
| 无 JS 可用 | 目录本身是原生 `<a href="#id">`；JS 只做 `aria-current` 高亮 + 窄屏自动居中，**删掉 `<script>` 后仍可点击跳转** |
| 打印 | `@media print{.toc{display:none}}` |
| z-index | 固定 `50`：高于 section 卡片，低于任何浮层 |

**一条命令注入**（幂等，三块用 `PR-TOC` 标记包裹，重跑=替换而非叠加）：

```bash
python scripts/inject_toc.py <html路径>            # 注入 / 重建
python scripts/inject_toc.py <html路径> --dry-run   # 只列条目，不写盘
python scripts/inject_toc.py <html路径> --h2-only   # 条目 >10 时降级为三大区
python scripts/inject_toc.py <html路径> --remove    # 整体移除
```

**产物形态（脚本原样输出，不要手写）**：

```html
<!-- PR-TOC:START -->
<nav class="toc" aria-label="页内导航">
<ol>
<li><a href="#overview" title="研究内容一句话 &amp; 核心指标"><span class="tn">1</span>研究内容一句话 &amp; 核心指标</a></li>
<li><a href="#sec-31" title="研究背景"><span class="tn">3.1</span>研究背景</a></li>
</ol>
</nav>
<!-- PR-TOC:END -->
```

**四条硬边界**：

1. **标题少于 3 条不注入**——短页面加目录反而添乱；脚本自动跳过并返回 `exit=3`，不要当成失败。
2. **不要让 masthead 也 sticky**。目录条已吸顶，头图再吸顶会吃掉近 300px 视口，三视口必破。
3. **`.toc ol` 必须自带 `overflow-x:auto`**，`li{flex:0 0 auto}` + `a{white-space:nowrap}`。
   目录一旦把文档撑出横向滚动，L2 第 18 项（三视口溢出）直接 P0 FAIL。
4. **回滚必须干净**：`--remove` 会连同 CSS / JS / 目录条与注入的 `sec-*` 形式 id 一并剥离
   （实测「注入 → 移除」后与原始文件逐字节一致，三次重复注入 md5 不变）。
   因此**不要给标题手写 `sec-` 开头的 id**，会与回滚逻辑冲突。
5. **目录必须首屏可见（P0）**：侧栏模式判据 `nav.top ≤ 40` 且 `nav.right ≤ 正文 left`（横向不压正文）；
   横条模式判据 `nav.top + nav.height ≤ 120`。masthead 高度随视口变窄单调变高（1280→526px，420→968px），
   任何「先看报头、滚下去才见目录」的排法在小窗口都等于**没有导航**。
6. **高亮按阅读线判定，不用 `IntersectionObserver`**：多节同时进入判定带时回调顺序不确定，
   实测 5 节错 4 节（滚到 3.3 却高亮 3.2）。改为 `scroll` + `requestAnimationFrame` 节流，
   取 DOM 顺序中**最后一个 `top ≤ 120`** 的落点；无 JS 时目录仍可点，只是没有高亮。

**柱状图/条形图的标签↔数值配对（易错）**：PDF 文本提取顺序常被栏、图、文本框打乱，
直接按"出现顺序"把标签和数值配对会配错（实测把「Small agents 8.7」误配成「无 y,z 预测 8.7」）。
**必须按坐标配对**：用 `page.get_text('dict')` 取出每个 span 的 `bbox`，
把标签行与数值行按 `y` 就近配对（同一条形的标签与数值 `y` 相差 < 2pt）。
判据自校验：配对结果应大致单调（递减/递增），且与正文的文字描述一致。

### Step 4: Design HTML structure

**页面结构规范（必须遵循，用户明确要求）**——单文件 HTML 按以下**三个**大区组织，分区之间用独立标题带分隔：

> **不再生成「引用格式」区（2026-10-24 用户明确要求，长期生效）**：不写 BibTeX 代码块、不写标准引用串、
> 不附 GB/T 7714 / APA / MLA / Chicago / IEEE / Vancouver 对照表、不放复制按钮。
> 引用串只在对话回复里给，不写进 HTML；页脚可保留 DOI / 代码链接的 pill。
> 校验时 L2 也不再检查引用区（原第 4 区相关项全部跳过）。

1. **论文信息总览**：期刊名称 + 影响因子 + 接收/录用/在线时间 + 作者 + 机构 + DOI；关键词标签 + 细分领域；核心研究内容一句话 + 先进性能指标卡片（用数字/指标做 KPI 小卡）。
2. **核心工作概述**：独立卡片，用**一句话**精炼描述核心工作。
3. **流程化拆解区**：严格按以下 5 个子节做结构化总结，每节编号 `3.1`–`3.5`、中英双语标题、独立卡片：
   - **3.1 研究背景** — 凝练核心痛点问题（原文有物理/背景图可裁切至本节）
   - **3.2 实验方法** — 电池测试方案、ML 训练/测试方案等（原文有装置/流程图可裁切至本节）。
     **综述类论文**：本节改写为「研究方法：文献检索与筛选 → 纳入/排除准则 → 变量提取 → 效应量定义」，
     并给出证据链汇总表（原文 Table 1–N 各覆盖什么主题），代替"实验方案"
   - **3.3 创新方法框架** — 数据分析/建模/ML-DL 架构/创新算法/新颖发现；**自绘 SVG 流程或架构图说明**，原文有相关图可裁切补充。
     **画法按论文类型二选一**：实验 / 机理类走下方「3.3 展开」的 **A**，数据驱动 / ML 建模类走 **B**，两套模板不可互换
   - **3.4 关键结果** — 通过裁切引用原文结果图/表，**遵循「先图/表、后结论」顺序**（图/表在前，结论强调块在后），**确保每个论点都有图表支撑**
   - **3.5 贡献与局限性** — 双栏对照
4. ~~**引用格式**~~ —— **已取消，不要生成**。保留本节仅为历史记录：若哪天用户要求恢复，
   写法是「标准引用串 + BibTeX 代码块 + 一键复制按钮（各自独立 `<pre id>` + `data-target` 按钮）+ 6–8 行格式对照表」；
   注意 Springer Nature 的 Nat. Commun. 官方 BibTeX 含 `number = {1}`、`publisher = {Nature Portfolio}`，
   属**官方形态**，不要当错误"修正"掉。
   复制按钮**必须放在 `<pre>` 上方的独立工具条里**（`.cite-bar{display:flex;justify-content:flex-end}`），
   不要用 `position:absolute` 压进 `<pre>`——长引用串的第一行会顶到按钮左缘，视觉上像被压住。

#### 3.3 展开：两类论文的框架画法

`3.3` 是本页最容易画错的一节。**先判类型、再动手**：两类论文的"创新框架"语义完全不同，套错模板会导致节点与原文环节对不上。

**A. 实验 / 机理类论文（没有 ML 模型）** —— 框架是**实验闭环**，不要硬套"数据 → 特征 → 模型"三段式。推荐 4 阶段：

```
阶段一 平台/工装构建（自研装置、变量梯度设置、干扰解耦设计）
阶段二 同步原位测量与无损诊断（循环协议 + 双通道信号解析 + 判定菱形）
阶段三 多尺度后处理表征（分材料/分界面/分电极，每个尺度一个步骤节点）
阶段四 机理建模与路径归类（理论判定菱形 → levels 分支卡列出各条路径 → 外推验证）
```

要点：
① 判定菱形放在"无损诊断"末尾与"机理归类"开头，形成两处判断；
② `levels` 分支卡用来列出论文的核心分类结论（如"欠压 / 最优 / 过压"三条降解路径），每张卡写「机制 → 证据 → 后果」，比正文列表直观得多；
③ 反馈回路按原文实际存在的迭代/闭环画，不按数量硬凑：循环协议内的往复、表征证据 ↔ 在线信号互证、实验参数补档重跑——原文有的才画；
④ **长回路必须从「阶段四 levels 之前」的菱形出发**——levels 横跨整幅，回路不能跨过它。

**B. 数据驱动 / 机器学习建模类论文** —— 框架是**数据 → 特征 → 模型 → 归因 的闭环**，勿照抄实验类的"表征闭环"。推荐 4 阶段：

```
阶段一 数据平台与特征化（多体系样本集合 → 原始信号采集 → 分解/变换 → 低维物理特征提取）
阶段二 单样本在线外推与可靠性判定（拟合/外推特征轨迹 → 判定菱形：数据量是否足够）
阶段三 约束映射与预测输出（约束回归/模型映射 → 轨迹预测 → 目标指标预测，如 EOL）
阶段四 机理解读、归因与泛化（特征贡献分解 → 归因判定菱形 → levels 分支卡列主导机制/失效路径 → 跨体系验证）
```

要点：
① **阶段一必须体现"样本多样性"**（曾实测：35 只正极 / 负极 / 电解液 / 倍率各异的电池），这是"可泛化"结论的支撑，不是可选细节；
② **阶段二放第一个菱形**（外推是否可靠 → 触发"自判断预警"），**阶段三末尾是纯预测输出**（轨迹 + EOL 两个指标节点），中间不要再插判定；
③ **阶段四的 levels 分支卡要同时承载"机理归类"与"失效条件"两类结论**——实测三条卡 = 内阻累积主导 / 相变形状主导 / 预测失效（数据量不足 or 机制切换），比只列机理更完整，也正好把"何时失效"那一节接住；
④ 反馈回路只画论文实际存在的迭代，例如**在线更新**（新数据回灌 → 更新外推与回归模型）、**自判断预警**（特征–目标相关性转弱 → 回到相关检验）、**机制切换重训**（归因判定 → 回到数据采集/重训）、**实测回填校准**（新样本实测值 → 回到特征外推起点）——没有的不要编；
⑤ 论文自造的术语**原样保留**（如 `trend_mean` / `seasonality_area`）——它们既是节点副标题的关键词，也是 HTML 正文与校验关键词表的锚点。

同时遵循以下 **anti-clipping layout rules**：

- `<!DOCTYPE html>` with `<meta charset="UTF-8">` and `<meta name="viewport" content="width=device-width, initial-scale=1.0">`
- Inline CSS in `<style>` using CSS variables for a light-blue academic theme
- Font stacks: `"Microsoft YaHei"` for Chinese, `"Times New Roman"` for English
- Container `.wrap` max-width ~1200px, centered, with responsive padding
- `body { word-wrap: break-word; overflow-x: hidden; }` to prevent horizontal overflow
- `html { scroll-behavior: smooth; }`
- Header/masthead with gradient blue background, journal badge, title (EN + CN), authors, affiliations, meta grid
  - Use `font-size: clamp(...)` for titles so they scale down on narrow screens without clipping
- Cropped figures (`<img src="figures/xxx.png">`) each matched to a key conclusion/metric, with an annotated caption below
- Contributions & limitations in a two-column layout
- Citation box with copy button (small inline JavaScript allowed)
- Footer with source pills

**Figure annotation rules (every cropped figure must have):**
- A label chip (图N / Fig.N) if the figure number was captured
- A detailed explanation of how it substantiates the key conclusion or metric（**不需要标注原文来源/章节位置**，用「支撑的结论：」「图表展示：」「装置说明：」等引导词开头）
- 关键结果区遵循「先图/表、后结论」：图/表在前，`<div class="conclusion">`（结论强调块）在后
- 每个 `.conclusion` 与 `.fig-explain` 都带 `data-claim="C01"`（可多 id，空格分隔），claim 纯文本与 `evidence.json` 对应；没有证据的强结论必须降级或删掉。规则见 [evidence.md](evidence.md)。

**Critical anti-clipping CSS rules (must be included):**

1. Tables: wrap every `<table>` in a `<div class="table-wrap">` with `overflow-x: auto; -webkit-overflow-scrolling: touch;` so wide tables can scroll horizontally on small screens.
2. Figures: every cropped `<img>` must have `class="figure-img"`, `width: 100%; height: auto; max-width: 100%; display: block;` so it scales down without clipping.
3. Big numbers: use `word-break: break-all;` on metric values so long numbers do not overflow.
4. Text: set `word-wrap: break-word;` on body and long text blocks.
5. Responsive breakpoints:
   - `@media (max-width: 768px)`: reduce padding, stack two-column grids, make tables scrollable.
   - `@media (max-width: 480px)`: stack metric cards 2 per row, move citation button below text.
6. Citation box: add right padding or reserve space for the copy button so the text is not overlapped; use `word-break: break-word;`.
7. Section cards: add `overflow: hidden;` to prevent child elements from breaking rounded corners.
8. Long unbreakable tokens (DOI / 长数字 / 连字符串) inside a **fixed-width grid cell**: `overflow-wrap: anywhere`
   会在此类值上断出**孤立单字符**（DOI 尾部的 `w` 单独占一行）。给该值单加一个小字号类
   `.v.long{font-size:12px; letter-spacing:-.15px;}` 让它单行容纳，比放任折行更整洁（判定用 `Range.getClientRects().length`）。
9. **TOC（页内目录，2026-11-03 新增）**：实际样式由 `scripts/inject_toc.py` 注入，不要手写一份覆盖它：
   - 桌面（≥961px）：`.wrap` 为 `grid-template-columns:198px minmax(0,1fr)`，目录在左列，`position:sticky; top:14px; z-index:50`，`grid-row:1/span 200`；
   - 窄屏：`.wrap` 回落 `display:block`，目录变顶部横条、`ol` 横向滚动；
   - 锚点用 `section[id],h2[id],h3.sub[id]{scroll-margin-top:58px}`（窄屏）与桌面 `22px`；
   - 目录容器用 `.toc ol{display:flex;overflow-x:auto}` + `.toc li{flex:0 0 auto}` + `.toc a{white-space:nowrap}`，否则 420px 下长目录会把文档撑出横向滚动。
   不要写成全局 `.toc{top:0}`——那会把左侧竖栏贴在视口顶端 0，且与脚本的 `top:14px` 冲突。`z-index` 固定 50，不要参与卡片层级竞争。

Use cropped original figures for illustrations. No external fonts or libraries; cropped figures are referenced via relative paths (`figures/xxx.png`).

## Style and quality rules

**约束优先级（全文通用，先读这段）**：本 skill 用了大量「必须 / 严禁 / 不要 / 务必」。它们**不是同一权重**，按三级解读：

- **P0 —— 违反即交付失败，无例外**：占位符未解析就开跑；裁切不完整（图像块 ⊄ 裁切框 / 正文污染 > 0）；图表数字与原文不符；三视口出现横向溢出或破图；自绘 SVG 缺步骤或缺回路。
- **P1 —— 违反会返工，但可救**：图号 chip 缺失或错位；关键结果未遵循「先图/表、后结论」；3.3 用错 A/B 模板；页面漏掉 3.1–3.5 任一子节。
- **P2 —— 风格偏好，可权衡**：配色细节、字号、卡片圆角、文案措辞、图例摘要的措辞长短。

遇到两条约束冲突时，**按 P0 > P1 > P2 取舍**，不要在 P2 上反复改；P0 项一律不得以「版面更好看」为由妥协。

- Light-blue academic journal style with deep blue (#1e5b8c) primary, soft blue backgrounds, and white cards.
- Figure-based: use cropped original figures matched to key conclusions and core metrics, each annotated with a label chip (Fig.N) and a detailed explanation of the conclusion it substantiates（无需标注原文来源/章节位置）；关键结果遵循「先图/表、后结论」。
- Chinese interface with bilingual titles.
- Numbers must be faithful to the paper.
- No external CSS/JS/fonts; everything inline except cropped figures referenced relatively.
- Responsive layout with CSS Grid/Flexbox and `@media` breakpoints.
- **No content clipping**: every table must be horizontally scrollable, every figure must scale, every long text must wrap, and every section must fully display on desktop and mobile.
- **图片宽度按原图版式分流（控制页面高度）**：整幅跨栏图（横宽比 > 1.6）用 `.figure-img` 全宽；原论文里是**单栏竖图**（横宽比 < 1.2，如 Fig.2 相关柱状图、KAN 结构图、箱线图）一律加 `narrow` 类（`max-width:620px`），否则 1100px 宽的竖图会把页面拉到 2 万像素以上。实测第 29 篇给 3 张竖图加 `narrow` 后页面从 19,605 px 降到 17,657 px。
- **双栏并排的表要 `align-items:start`**：`.two-col` 里放两个 `.table-wrap` 时，默认 `stretch` 会让短表被撑到与长表等高，底部留一片空白。
