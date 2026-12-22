# 摘要页面结构与样式

> 本文件是 paper-reader 的按需参考；主流程见 `SKILL.md`。

内容字段与图文映射见[内容分析](content.md)，数字和结论标记见[证据台账](evidence.md)。

## 页面导航

正文包含三大区和 3.1–3.5。默认目录有 8 个落点，也可使用仅列三大区的模式。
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
| 条目来源 | `full` 按 DOM 顺序收录 `h2.sec-title` 和 `h3.sub`，`h2-only` 按同一顺序只收录三个 `h2.sec-title`。正文子节保留。 |
| 条目文本 | 去掉 `<small>`（英文副题）与 `<span class="en">`；**先去编号再计长**——编号不占 14 字预算（2026-11-03 实测：`1研究内容一句话 & 核心指标` 被按 15 字判超长、误加 `…`，实为 14 字恰好不截）；遇 `——` 截断；超 14 字加 `…`；**`title` 写编号之后的完整标题（含 `——` 后副题），不是截断结果**，否则悬停与标签同样长、等于没有 tooltip |
| 锚点 id | 先复用标题自己的 id，`h2` 没有 id 时可复用所在的 `<section id>`。仍缺失时按章节号生成，如 `sec-31`；同名冲突依次加 `-2`、`-3`。 |
| 遮挡防护 | 由注入脚本自动加 `scroll-margin-top`：窄屏横条为 **58px**，桌面侧栏（≥961px）为 **22px**。不要手工改成全局固定值；缺它标题会被目录条压住 |
| 无 JS 可用 | 目录本身是原生 `<a href="#id">`；JS 只做 `aria-current` 高亮 + 窄屏自动居中，**删掉 `<script>` 后仍可点击跳转** |
| 打印 | `@media print{.toc{display:none}}` |
| z-index | 固定 `50`：高于 section 卡片，低于任何浮层 |

**注入目录**：沿用[交付校验流程](validation.md)中的任务入口。脚本通过 `PR-TOC` 标记定位旧目录，重复运行会替换旧内容。

`--dry-run` 预览条目，`--h2-only` 生成三大区目录，`--remove` 移除已注入的目录。生成器在 `.toc` 上写入 `data-toc-mode`，L2 和渲染按同一模式核对链接顺序及唯一锚点。旧目录缺少模式标记时按 `full` 校验；旧三大区目录用 `--h2-only` 重新注入。

**产物形态（脚本原样输出，不要手写）**：

```html
<!-- PR-TOC:START -->
<nav class="toc" data-toc-mode="full" aria-label="页内导航">
<ol>
<li><a href="#overview" title="研究内容一句话 &amp; 核心指标"><span class="tn">1</span>研究内容一句话 &amp; 核心指标</a></li>
<li><a href="#sec-31" title="研究背景"><span class="tn">3.1</span>研究背景</a></li>
</ol>
</nav>
<!-- PR-TOC:END -->
```

**四条硬边界**：

1. 独立运行时，默认模式不足 3 个标题会跳过注入（退出码 3）。正式摘要必须有目录，遇到跳过时先补齐可识别的标题。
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

### Step 4: Design HTML structure

**页面结构规范（必须遵循，用户明确要求）**——单文件 HTML 按以下**三个**大区组织，分区之间用独立标题带分隔：

1. **论文信息总览**放在首个大区。使用文献信息、关键词和关键指标卡。
2. **核心工作概述**用独立卡片呈现一句话概括。
3. **流程化拆解区**含五个独立子节，编号为 3.1–3.5，使用中英双语标题。
   - **3.1 研究背景**可放相关原图。
   - **3.2 实验方法**可放装置图、流程图或综述的证据链汇总表。
   - **3.3 创新方法框架**放置自绘 SVG。可补充原论文的相关裁图，绘制遵循 [SVG 规则](svg-rules.md#完整性要求最常见的失败点)。
   - **3.4 关键结果**先放已核对的图或表，再放对应的结论说明。没有可用图表时用文字 KPI 卡。结论容器遵循[证据标记](evidence.md#页面标记)。
   - **3.5 贡献与局限性**采用双栏对照布局。

#### 3.3 展开：两类论文的绘图示例

- **A. 实验或机理论文**：可用「实验准备 → 原位测量 → 后处理表征 → 机理验证」展示原文步骤。各阶段可按原文合并或扩展。只有实际作为方法流程的条件或路径才画成判断或分支。
- **B. 数据驱动或机器学习论文**：可用「数据采集 → 特征构建 → 建模 → 评估」展示原文步骤。原文描述在线更新、条件筛选或重训时，按实际触发条件与返回位置绘制。

阶段名、数量、判断位置与分支均为示例。线性流程可直接用顺序箭头连接原文步骤。节点中的论文术语按原文保留。

同时遵循以下 **anti-clipping layout rules**：

- `<!DOCTYPE html>` with `<meta charset="UTF-8">` and `<meta name="viewport" content="width=device-width, initial-scale=1.0">`
- Inline CSS in `<style>` using CSS variables for a light-blue academic theme
- Font stacks: `"Microsoft YaHei"` for Chinese, `"Times New Roman"` for English
- Container `.wrap` max-width ~1200px, centered, with responsive padding
- `body { word-wrap: break-word; overflow-x: hidden; }` to prevent horizontal overflow
- `html { scroll-behavior: smooth; }`
- Header/masthead with gradient blue background, journal badge, title (EN + CN), authors, affiliations, meta grid
  - Use `font-size: clamp(...)` for titles so they scale down on narrow screens without clipping
- 裁切图使用 `figures/xxx.png` 相对路径，图下放对应的说明。
- Contributions & limitations in a two-column layout
- 页脚链接按[引用串规则](content.md#引用串)呈现。

**Critical anti-clipping CSS rules (must be included):**

1. Tables: wrap every `<table>` in a `<div class="table-wrap">` with `overflow-x: auto; -webkit-overflow-scrolling: touch;` so wide tables can scroll horizontally on small screens.
2. Figures: every cropped `<img>` must have `class="figure-img"`, `width: 100%; height: auto; max-width: 100%; display: block;` so it scales down without clipping.
3. Big numbers: use `word-break: break-all;` on metric values so long numbers do not overflow.
4. Text: set `word-wrap: break-word;` on body and long text blocks.
5. Responsive breakpoints:
   - `@media (max-width: 768px)`: reduce padding, stack two-column grids, make tables scrollable.
   - `@media (max-width: 480px)`: stack metric cards 2 per row.
6. Section cards: add `overflow: hidden;` to prevent child elements from breaking rounded corners.
7. Long unbreakable tokens (DOI / 长数字 / 连字符串) inside a **fixed-width grid cell**: `overflow-wrap: anywhere`
   会在此类值上断出**孤立单字符**（DOI 尾部的 `w` 单独占一行）。给该值单加一个小字号类
   `.v.long{font-size:12px; letter-spacing:-.15px;}` 让它单行容纳，比放任折行更整洁（判定用 `Range.getClientRects().length`）。
8. **TOC（页内目录，2026-11-03 新增）**：实际样式由 `scripts/inject_toc.py` 注入，不要手写一份覆盖它：
   - 桌面（≥961px）：`.wrap` 为 `grid-template-columns:198px minmax(0,1fr)`，目录在左列，`position:sticky; top:14px; z-index:50`，`grid-row:1/span 200`；
   - 窄屏：`.wrap` 回落 `display:block`，目录变顶部横条、`ol` 横向滚动；
   - 锚点用 `section[id],h2[id],h3.sub[id]{scroll-margin-top:58px}`（窄屏）与桌面 `22px`；
   - 目录容器用 `.toc ol{display:flex;overflow-x:auto}` + `.toc li{flex:0 0 auto}` + `.toc a{white-space:nowrap}`，否则 420px 下长目录会把文档撑出横向滚动。
   不要写成全局 `.toc{top:0}`——那会把左侧竖栏贴在视口顶端 0，且与脚本的 `top:14px` 冲突。`z-index` 固定 50，不要参与卡片层级竞争。

Use cropped original figures for illustrations. No external fonts or libraries; cropped figures are referenced via relative paths (`figures/xxx.png`).

## Style and quality rules

**约束优先级（全文通用，先读这段）**：P0/P1 的完整定义与清单以 [SKILL.md](../SKILL.md)「不可违反的规则」为准；本文件不重复维护优先级列表，避免与主文件漂移。页面结构与样式相关的 P2 偏好（配色细节、字号、卡片圆角、文案措辞、图例摘要长短）可在此处权衡。

- Light-blue academic journal style with deep blue (#1e5b8c) primary, soft blue backgrounds, and white cards.
- Chinese interface with bilingual titles.
- No external CSS/JS/fonts; everything inline except cropped figures referenced relatively.
- Responsive layout with CSS Grid/Flexbox and `@media` breakpoints.
- **No content clipping**: every table must be horizontally scrollable, every figure must scale, every long text must wrap, and every section must fully display on desktop and mobile.
- **图片宽度按原图版式分流（控制页面高度）**：整幅跨栏图（横宽比 > 1.6）用 `.figure-img` 全宽；原论文里是**单栏竖图**（横宽比 < 1.2，如 Fig.2 相关柱状图、KAN 结构图、箱线图）一律加 `narrow` 类（`max-width:620px`），否则 1100px 宽的竖图会把页面拉到 2 万像素以上。实测第 29 篇给 3 张竖图加 `narrow` 后页面从 19,605 px 降到 17,657 px。
- **双栏并排的表要 `align-items:start`**：`.two-col` 里放两个 `.table-wrap` 时，默认 `stretch` 会让短表被撑到与长表等高，底部留一片空白。
