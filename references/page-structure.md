# 摘要页面结构与样式

> 本文件是 paper-reader 的按需参考；主流程见 `SKILL.md`。

内容字段与图文映射见[内容分析](content.md)，数字和结论标记见[证据台账](evidence.md)。

## 页面导航

每篇摘要须注入一条页内目录。正文遵循下方[三个大区的结构](#step-4-design-html-structure)，两种目录模式共用同一正文。

目录样式由 `inject_toc.py` 生成，直接使用脚本注入的样式。

- **≥961px**：`.wrap` 改两列栅格 `198px minmax(0,1fr)`、列距 26px，目录占第 1 列，
  `position:sticky; top:14px; align-self:start`，`grid-row:1/span 200` 让吸附区间覆盖全页。masthead 和正文排在第 2 列。
- **≤960px**：`.wrap` 回落 `display:block`，目录以 `position:sticky; top:0` 吸附在顶部。
  `.toc ol` 用 `overflow-x:auto` 在容器内横向滚动，条目用 `flex:0 0 auto`，链接用 `white-space:nowrap`。

| 项 | 规定 |
|---|---|
| DOM 位置 | 目录是 `.wrap` 的第一个子元素，masthead 紧随其后并保持普通流布局。 |
| 条目来源 | `full` 按 DOM 顺序收录三个 `h2.sec-title` 和五个 `h3.sub`，共 8 项。`h2-only` 只收录三个 `h2.sec-title`。 |
| 条目文本 | 去掉 `<small>`（英文副题）与 `<span class="en">`；**先去编号再计长**——编号不占 14 字预算（2026-11-03 实测：`1研究内容一句话 & 核心指标` 被按 15 字判超长、误加 `…`，实为 14 字恰好不截）；遇 `——` 截断；超 14 字加 `…`；**`title` 写编号之后的完整标题（含 `——` 后副题），不是截断结果**，否则悬停与标签同样长、等于没有 tooltip |
| 锚点 id | 先复用标题自己的 id，`h2` 没有 id 时可复用所在的 `<section id>`。仍缺失时按章节号生成，如 `sec-31`；同名冲突依次加 `-2`、`-3`。 |
| 锚点留白 | 注入脚本设置 `scroll-margin-top`，桌面侧栏为 **22px**，窄屏横条为 **58px**。 |
| 跳转与高亮 | 原生 `<a href="#id">` 支持无 JS 跳转。JS 按滚动位置取 DOM 顺序中最后一个 `top ≤ 120` 的落点，更新 `aria-current` 并在窄屏自动居中。 |
| 打印 | `@media print{.toc{display:none}}` |
| z-index | 固定 `50`：高于 section 卡片，低于任何浮层 |

沿用[交付校验流程](validation.md)的任务入口注入目录。脚本通过 `PR-TOC` 标记定位旧目录，重复运行时替换旧内容，并在 `.toc` 上写入 `data-toc-mode`。

- `--dry-run` 预览条目，`--h2-only` 生成三大区目录。默认完整模式识别到的标题少于 3 个时跳过注入，退出码为 3。
- `--remove` 移除目录、注入的 CSS 和 JS，并清理 `sec-*` 形式的 id。为保留自定义锚点，手写 id 应使用其他前缀。
- 静态检查、浏览器验收和放行条件见[渲染校验](validation.md#渲染校验)及[目录与锚点](validation.md#目录与锚点)。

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

### Step 4: Design HTML structure

**页面结构规范（必须遵循，用户明确要求）**——单文件 HTML 按以下**三个**大区组织，分区之间用独立标题带分隔：

1. **论文信息总览**放在首个大区。使用文献信息、关键词和关键指标卡。
2. **核心工作概述**用独立卡片呈现一句话概括。
3. **流程化拆解区**含五个按 3.1–3.5 排列的独立子节，使用中英双语标题。五个子节可置于第三大区容器内，也可作为同级卡片接在第三大区标题带之后。
   - **3.1 研究背景**可放相关原图。
   - **3.2 实验方法**可放装置图、流程图或综述的证据链汇总表。
   - **3.3 创新方法框架**放置自绘 SVG。可补充原论文的相关裁图，绘制遵循 [SVG 规则](svg-rules.md#完整性要求最常见的失败点)。
   - **3.4 关键结果**先放已核对的图或表，再放对应的结论说明。没有可用图表时用文字 KPI 卡。结论容器遵循[证据标记](evidence.md#页面标记)。
   - **3.5 贡献与局限性**采用双栏对照布局。

#### 核心公式的展示

按方法内容在 3.2 或 3.3 就地插入公式，后续可引用首次出现的位置。从原 PDF 的公式区域高清裁切，完整保留原式编号（如有）、多行表达式和公式内的条件。矢量页可从 300 DPI 起按清晰度调整，避免裁入邻栏正文。公式本体直接使用裁图，无需转录。

图片存放在 `figures/`，通过相对路径引用。将裁图作为方法介绍中的独立图像块，沿用 `.figure-img` 图片样式，替代文本用方法名称或原式编号定位。图下紧接[解读](content.md#核心公式解读)。在窄屏保持整式可读，宽式可在局部横向滚动。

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
- 裁切图使用 `figures/xxx.png` 相对路径。图表下方的说明按[图文映射](content.md#图文映射)编写。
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
