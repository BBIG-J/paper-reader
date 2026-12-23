---
name: paper-reader
description: "paper-reader / 论文可视摘要 / 把论文提炼成可视摘要 / 文献提炼 / PDF 论文总结 / 把论文画成一张图 / 文献速读卡片。把学术论文 PDF 提炼成单文件 HTML 可视摘要：浅蓝学术风、裁切原图、中英双语标题、中文界面；覆盖 PDF 抽取、图形裁切、内容分析、自绘 SVG 流程图与严格布局校验。Machine-independent and host-independent：不使用写死的机器路径或专有工具名，适用于 Codex、Claude Code、Antigravity 及 DSH 等支持脚本执行的 agent。"
metadata:
  version: 7.0.3
---

# Paper-Reader

把学术论文 PDF 转成一份单文件 HTML 可视摘要。页面使用**裁切后的原论文图表**（不是手绘示意图）支撑关键结论与核心指标，浅蓝学术期刊风格，所有 CSS/JS 内联，可用任意浏览器打开。

> **路径约定**：`scripts/...`、`references/...`、`requirements*.txt` 均相对本 skill 所在目录。PDF 取用户指定的位置，交付和临时目录取最终确认配置。先按宿主方式定位 skill 目录，生成物保存在任务指定目录。

## 适用性

适用于：用户要求「论文可视摘要 / 单页图解摘要 / 把论文画成一张图 / 文献速读卡片 / 把 PDF 提炼为 HTML」。

不适用或需先处理：

- 输入不是 PDF → 先转 PDF。
- 扫描版 / 纯图片 PDF（`len(page.get_text()) < 50`）→ 先 OCR 出文本层。
- 无插图的纯理论短文（全文图 < 3 张）→ 用普通文字摘要。
- 非中英文论文 → 先翻译再进入流程。
- 超长综述 / 书章（> 100 页或 > 15 张图表）→ 拆成总览页 + 分主题多页。

交付**一个 HTML、一个 `figures/` 目录和一份 `evidence.json`（内部审计台账）**。路径及临时文件管理见[交付与日志](references/validation.md#交付与日志)。

## 开工配置与执行

开始预检前，必须读取[开工配置与执行的详细流程](references/host-adapters.md#单次配置)。

- 项目默认配置保存在 `.paper-reader/workspace.json`。新会话首次使用项目配置指定的 Python 或确认 MinerU 时，由用户核对。同一会话后续调用沿用有效确认。
- 预检和使用任务配置时传入宿主提供的同一 `--session-id`。Codex 使用 `CODEX_THREAD_ID`。无法取得稳定 ID 时省略参数，表单确认仅对本次任务有效。
- 首次调用或预检有待核对项时，打开本地浏览器表单。用户主动修改工作区默认配置时，即使预检为 `summary`，也打开编辑表单。
- **表单必须由用户本人填写、选择并提交最终确认。禁止 Agent 代填、代选、代确认或代提交。**
- 表单从首次展示起计时 30 分钟，刷新沿用原截止时间。收到本次表单中用户的完整确认后才继续。每篇论文开工前向用户展示最终配置摘要，并用同一配置执行。
- **用户取消即结束本次 Paper-Reader 会话。** 用户点击「取消本次任务」或在最终确认前直接关闭表单时，告知本次任务已取消并结束本轮回复。禁止继续解析、改为本地解析、上传或自动重启。用户主动发起新任务后才能再次开工。
- MinerU 沿用已确认的接口和范围。首次启用或接口不可用时，按 [MinerU 核对流程](references/host-adapters.md#可选增强mineru)等待用户确认后再继续。

## 工作流

| 步骤 | 产物 | 通过判据 | 细则 |
|---|---|---|---|
| 1 提取与裁图 | 全文文本、`figures/*.png`、`figures_manifest.txt` | 图像块完整包含；正文/题注污染为 0；图号正确 | [references/cropping.md](references/cropping.md) |
| 2 内容分析 | 题名/作者/期刊/IF/TL;DR/方法/结果/结论/贡献/局限、`evidence.json` | 数字和结论可追溯，计算值有标注，IF 经多源核对 | [references/content.md](references/content.md)、[references/evidence.md](references/evidence.md) |
| 3 图 ↔ 结论/指标 | 图文映射与图下说明 | 逐张完成图文核对 | [图文映射](references/content.md#图文映射) |
| 4 页面设计 | 3 大区 + 3.1–3.5 + SVG + 页内目录 | 3.3 有 SVG；目录与选定模式的标题和锚点一致 | [references/page-structure.md](references/page-structure.md)、[references/svg-rules.md](references/svg-rules.md) |
| 5 写 HTML + 校验 | 单文件 HTML + `figures/` + `evidence.json` | 证据台账、静态与 SVG 校验通过，按确认配置决定是否做渲染校验 | [references/validation.md](references/validation.md) |
| 6 交付与日志 | 展示最终文件；按配置写日志；可选回流 references；清理任务临时目录 | 文件可打开，交付和日志位置与确认配置一致 | [交付与日志](references/validation.md#交付与日志) |

**开工前自检**：PDF 可读且非扫描版；真实路径存在；版式（单/双栏、光栅/矢量）；图形类型；表格可提取性；论文类型（实验/机理 → 3.3-A，数据/ML → 3.3-B）；是否综述；输出目录与任务专属临时目录已建；环境自检已通过；预估页面是否 > 6 万字符（超长则分段写）。脚本与裁切坑见 [references/cropping.md](references/cropping.md)。

## 不可违反的规则

按 **P0 > P1 > P2** 取舍。P0 项不得以「版面更好看」为由妥协。

**P0**

1. 环境未自检、Python/裁图依赖不可用就开跑。
2. 裁切不完整（图像块未完全包含）、正文污染 > 0；未经用户要求却裁入原题注。
3. [证据校验](references/evidence.md)未通过。证据失败阻止交付。
4. 三视口（1280 / 768 / 420）出现横向溢出或破图；目录未首屏可见、遮挡标题或条目锚点失效。
5. 3.3 的节点、连线或触发条件与原文不符，或自绘 SVG 未通过 `verify_svg.py`。
6. 页面缺少 3.1–3.5 任一子节，或关键结果未遵循「先图/表、后结论」。每张保留的图表下方必须同时说明**图表展示什么**和**从中能读出什么（支撑的结论）**，按[图文映射](references/content.md#图文映射)核对后交付。

7. 作者自定义或新提出且属于核心方法的公式，须在对应方法介绍处展示原 PDF 高清裁图并解读。漏式、裁图不完整或未完成解读时暂停交付。见[核心公式解读](references/content.md#核心公式解读)。

**P1**

- 图号 chip 缺失或错位。
- 目录未注入或条目与选定模式不匹配。
- 题注包含原文来源/章节位置（项目偏好为**不标注**来源，写清支撑结论即可）。

**P2**

- 配色细节、字号、卡片圆角、图例措辞长短。

## 固定页面结构（不得增删大区）

三个大区，分区之间用独立标题带分隔：

1. **论文信息总览**：期刊、最新 JCR 影响因子（多源核验）、收/录/在线时间、作者、机构、DOI、关键词与细分领域；核心研究内容一句话 + 性能指标 KPI 卡。
2. **核心工作概述**：独立卡片，一句话精炼核心工作。
3. **流程化拆解区**：严格 3.1–3.5，每节中英双语标题、独立卡片：
   - 3.1 研究背景
   - 3.2 实验方法（综述类改为「研究方法：检索与筛选 → 纳入/排除 → 变量 → 效应量」）
   - 3.3 创新方法框架（自绘 SVG，见 [SVG 规则](references/svg-rules.md)）
   - 3.4 关键结果（**先图/表、后结论**，无图可改表格或文字卡）
   - 3.5 贡献与局限性（双栏对照）

**不生成「引用格式」区。** 用户需要引用时按[引用串规则](references/content.md#引用串)处理。

**页内目录**：按[交付校验流程](references/validation.md)注入。桌面为左侧竖栏，窄屏为顶部横条。目录须首屏可见、可跳转且不遮挡标题。详细规则见 [references/page-structure.md](references/page-structure.md)。

## 图形与裁切

- 图像块法（`crop_figures_bbox.py`）与矢量题注法（`crop_figures_caption.py`）都**默认不含原题注**：页面已用 `fig-label`/`fig-cap` 重写图题，裁入原题注会重复。
- 需要保留原题注（如自检需要）时显式加 `--include-caption`。
- 同一篇可能光栅图与矢量图并存，必须逐页选法。
- 表格文字不可提取时裁切原图；裁切后逐张目视核对图号、完整性与正文污染。
- 原图宽高比 > 1.6 用全宽 `.figure-img`；单栏竖图加 `.figure-img.narrow` 限宽。
- 图号与题注按[图文映射](references/content.md#图文映射)填写。

## 3.3 自绘 SVG

按原文绘制完整方法流程。允许线性流程，禁止补造判断、分支或反馈回路，也不得把原文步骤移到图下代替节点。绘制和原文对照按 [SVG 规则](references/svg-rules.md)执行，交付前通过[校验流程](references/validation.md)。

## 校验（交付前）

按[交付校验流程](references/validation.md)完成证据台账、静态 L2、SVG 与适用的渲染校验。所有技能脚本均通过已确认的任务配置执行。交付时报告各项实际结果及跳过原因。

## 交付与日志

按[交付与日志](references/validation.md#交付与日志)生成和展示交付物、按最终配置写日志，并清理或保留本次任务的临时目录。可复用经验按[维护说明](references/maintenance.md)回流。

## References（按需加载）

| 文件 | 内容 |
|---|---|
| [references/cropping.md](references/cropping.md) | PDF 文本/版式/图形识别、两个裁切脚本的全部参数与各刊版式实测 |
| [references/content.md](references/content.md) | 内容结构化、IF 多源核验、图 ↔ 结论映射、引用串处理 |
| [references/evidence.md](references/evidence.md) | 证据台账、`data-claim`、数值全形态追溯与失败处置 |
| [references/page-structure.md](references/page-structure.md) | 页面结构、CSS 反裁切规则、响应式、目录注入与锚点 |
| [references/svg-rules.md](references/svg-rules.md) | SVG 节点与原文对照、生成器、回路画法与语法陷阱 |
| [references/validation.md](references/validation.md) | 假 FAIL 判据总表、L1–L3 校验口径、渲染级自查 |
| [references/case-library.md](references/case-library.md) | 跨刊裁切案例库与经验教训（按主题检索，不必通读） |
| [references/scripts.md](references/scripts.md) | 脚本清单、参数、退出码与静默降级行为 |
| [references/maintenance.md](references/maintenance.md) | 版本规则、references 更新机制、changelog、备份与回滚 |
| [references/updates.md](references/updates.md) | 自动维护的 references 更新索引（由 `updates.json` 生成） |
| [references/host-adapters.md](references/host-adapters.md) | Codex / Claude Code / Antigravity / DSH 等宿主适配与安装 |

## 迁移提示

- 机器路径、IDE 专属路径与工具名已移除；所有运行时路径由 `scripts/check_env.py` 解析。
- 裁切默认排除原题注，与项目 2026-11-26 起的偏好一致。
- 影响因子、目录、SVG 等细节规则保留在 references 中。
- 版本、更新与备份约定见 [references/maintenance.md](references/maintenance.md)；维护后运行 `python scripts/update_references.py check` 验证版本与生成索引一致。
