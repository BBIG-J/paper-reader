---
name: paper-reader
description: "paper-reader / 论文可视摘要 / 把论文提炼成可视摘要 / 文献提炼 / PDF 论文总结 / 把论文画成一张图 / 文献速读卡片。把学术论文 PDF 提炼成单文件 HTML 可视摘要：浅蓝学术风、裁切原图、中英双语标题、中文界面；覆盖 PDF 抽取、图形裁切、内容分析、自绘 SVG 流程图与严格布局校验。Machine-independent and host-independent：不使用写死的机器路径或专有工具名，适用于 Codex、Claude Code、Antigravity 及 DSH 等支持脚本执行的 agent。"
metadata:
  version: 6.0.0
---

# Paper-Reader

把学术论文 PDF 转成一份单文件 HTML 可视摘要。页面使用**裁切后的原论文图表**（不是手绘示意图）支撑关键结论与核心指标，浅蓝学术期刊风格，所有 CSS/JS 内联，可用任意浏览器打开。

> **路径约定**：本文件中的 `scripts/...`、`references/...`、`requirements*.txt` 均相对本 skill 所在目录；PDF、工作区与输出目录相对用户当前工作区。若当前目录不是 skill 目录，先按宿主方式定位 skill 目录，再调用脚本；不要把生成物写进 skill 目录。

## 适用性

适用于：用户要求「论文可视摘要 / 单页图解摘要 / 把论文画成一张图 / 文献速读卡片 / 把 PDF 提炼为 HTML」。

不适用或需先处理：

- 输入不是 PDF → 先转 PDF。
- 扫描版 / 纯图片 PDF（`len(page.get_text()) < 50`）→ 先 OCR 出文本层。
- 无插图的纯理论短文（全文图 < 3 张）→ 用普通文字摘要。
- 非中英文论文 → 先翻译再进入流程。
- 超长综述 / 书章（> 100 页或 > 15 张图表）→ 拆成总览页 + 分主题多页。

输出目录只保留**一个 HTML + 一个 figures 目录 + 一个 evidence.json（内部审计台账）**，放在当前工作区下以 `可视摘要_<短主题>_<第一作者><年份>/` 命名的文件夹内。抽取全文文本（`paper_text.txt`）放在本次任务专属临时目录，不进入交付目录。

## 开工配置与执行

1. 建立本次专属临时目录，使用可启动的 Python 运行 `check_env.py`。`<检查脚本>` 指 skill 的 `scripts/check_env.py`，`<配置文件>` 位于本次临时目录。传工作区根目录和用户交给本次任务解析的 PDF。预检绑定该文件的实际路径和内容摘要，不解析正文、不探测 MinerU、不上传。

   ```text
   python <检查脚本> --json --workspace <工作区> --pdf <PDF> --save-config <配置文件> --temp-dir <任务临时目录>
   ```

   宿主有稳定会话标识时，首次预检和后续刷新均传 `--session-id <当前会话标识>`，同一工作区与会话的后续论文沿用该标识。会话以宿主标识为准。

2. **首次调用或有待核对项时，运行 `--use-config <配置文件> --review-form` 打开技能自带的本地浏览器表单。** 适用条件为 `review.status=required`、`mineru.review_required=true` 或 `mineru.reconfigure_required=true`。表单展示预检生效值、来源、就绪状态和回退原因，允许选择「使用当前配置」「修改本次配置」「保存为工作区默认」。修改配置后由表单重跑预检。宿主等待这条命令返回成功后才继续任务。若由宿主打开浏览器，可加 `--form-no-open` 并打开命令输出的本地链接。

   若返回 `python_confirmation_required: true`，表单先显示候选路径及来源。用户可在表单确认启动该解释器，或指定本次解释器并刷新预览。工作区默认解释器在其路径确认前保持未启动。

   `state_directory.status=unavailable` 时，仍显示可取得的预检结果和目录错误。让用户在表单选择「本次仅本地解析」，或指定工作区外的有效状态目录后刷新预览。仅本地解析时保持 MinerU 关闭。若工作区默认 Python 的确认也无法读取，先修正状态目录，或在表单明确指定可信的本次解释器。

3. **首次确认 MinerU 的开关、接口和适用范围。** 初始关闭。启用时在表单确认候选接口或填写新接口。表单展示最终生效值和来源，并告知用户，启用后会把所选范围内交给 Paper-Reader 解析的论文发往该接口。提供会话标识时可选择当前会话或工作区，否则只提供工作区范围。

   表单自首次展示起等待 30 分钟，显示截止时间，刷新和分步确认共享该截止时间。等待期间暂停读论文正文、裁图、探活和上传。超时、关闭、取消、宿主或表单服务中断／重启时终止本次任务，作废未完成的表单并拒绝迟到的提交。无法提供本地浏览器表单时也终止任务。告知终止原因，重新发起时作新任务处理。预选项和部分确认均不能代替完整提交。

   技能入口验证提交是否对应最新预览、任务状态和截止时间，收齐后直接记录选择。若范围配置已被另一张表单更新，当前表单失效，须新建任务重新预检。

4. **每篇论文开始解析前，向用户展示最终生效的配置摘要。** 有待核对项时，等表单成功结束再读取配置。始终运行 `--use-config <配置文件> --summary` 并把输出展示在对话或宿主可见界面，然后使用同一配置开始解析。摘要包含 PDF、Python 版本和路径、浏览器及渲染状态、交付和临时目录、日志、宿主状态目录、MinerU 开关、接口、确认范围和探活状态，并列出来源及适用的回退原因。

   后续论文沿用已确认的 MinerU 开关与接口。启用时经任务入口运行 `mineru_parse.py <PDF>`。脚本在探活或上传前校验实际 PDF 与任务绑定一致，逐篇记录结果。换论文使用新的任务配置，复用既有 MinerU 确认，无需逐篇确认。尚无范围确认、用户要求更换接口或改变开关时，打开本地浏览器表单。

   已确认接口不可用且任务状态为 `mineru.reconfigure_required=true` 时，调用同一 `--review-form`。用户可重试原接口，更换接口并确认适用范围，或本次仅本地解析并保留已有范围设置。故障表单同样使用 30 分钟时限。若刷新后工作区状态变为 `required`，在同一表单完成工作区核对。恢复执行前重新生成摘要并向用户展示变化项。

   本机解释器、渲染能力、交付根目录或日志设置意外变化时会回到 `required`；用户已明确指定的本次覆盖按此次选择执行。日志目录和临时目录可覆盖，每份论文按约定在 `OUTPUT_DIR` 下创建命名的交付子目录。后续脚本通过同一配置启动，`<已选 Python>` 取 `placeholders.PY`。自写临时脚本与依赖安装也用该解释器。

   ```text
   <已选 Python> <检查脚本> --use-config <配置文件> --summary
   <已选 Python> <检查脚本> --use-config <配置文件> --run extract_pdf_text_fitz.py <PDF> <全文文本>
   ```

| 项 | 本次覆盖 | 未覆盖时 |
|---|---|---|
| Python | `--python` | 工作区默认 → `PAPER_READER_PYTHON` → 当前解释器 → PATH |
| 浏览器 | `--chrome`、`--no-render` 或 `--render` | 工作区默认 → `CHROME_PATH` → Playwright 缓存 → PATH；预检只判定组件是否找到 |
| 交付根目录与临时目录 | `--output-dir`、`--temp-dir` | 交付根目录取工作区默认或当前工作区；临时目录为本次专属目录 |
| 日志 | `--write-log`、`--no-log`、`--memory-dir` | 可保存工作区默认，初始关闭。无目录偏好时取 `PAPER_READER_MEMORY_DIR` 或工作区默认位置 |
| 宿主状态目录 | `--state-dir` 或在本地表单修正 | `PAPER_READER_STATE_DIR` → 用户主目录下的 `.paper-reader` |
| MinerU | `--mineru` 或 `--no-mineru`，`--mineru-url` 指定接口 | 优先沿用已确认的会话或工作区设置。确认前默认关闭，旧工作区默认和环境变量可提供候选地址 |

工作区的 `.paper-reader/workspace.json` 记录核对基线，选择「保存为工作区默认」时也保存通用配置默认值。某项配置首次使用单次覆盖时，首次取消覆盖会核对该项的常规生效值，再建立基线。解释器确认与 MinerU 范围确认保存在工作区外的宿主状态目录。各篇 PDF 的临时目录、探活与上传记录保留在各自任务中。[宿主调用、依赖和覆盖用法](references/host-adapters.md)

## 工作流

| 步骤 | 产物 | 通过判据 | 细则 |
|---|---|---|---|
| 1 提取与裁图 | 全文文本、`figures/*.png`、`figures_manifest.txt` | 图像块完整包含；正文/题注污染为 0；图号正确 | [references/cropping.md](references/cropping.md) |
| 2 内容分析 | 题名/作者/期刊/IF/TL;DR/方法/结果/结论/贡献/局限、`evidence.json` | 每个数字可回溯原文；每个 claim 有证据与台账；IF 多源一致 | [references/content.md](references/content.md)、[references/evidence.md](references/evidence.md) |
| 3 图 ↔ 结论/指标 | 映射表 | 每张图对应一条结论或指标；不硬塞图 | [references/content.md](references/content.md) |
| 4 页面设计 | 3 大区 + 3.1–3.5 + SVG + 页内目录 | 3.3 有 SVG；目录条目 = 标题数 | [references/page-structure.md](references/page-structure.md)、[references/svg-rules.md](references/svg-rules.md) |
| 5 写 HTML + 校验 | 单文件 HTML + `figures/` + `evidence.json` | 证据台账校验 + 静态校验 + 可用时渲染自查全通过 | [references/validation.md](references/validation.md) |
| 6 交付与日志 | 展示最终文件；可选写日志；可选回流 references；清理任务临时目录 | 文件可打开；日志（若启用）落盘；回流的条目经证据支持；临时产物按规则清理或保留 | 见下 |

**开工前自检**：PDF 可读且非扫描版；真实路径存在；版式（单/双栏、光栅/矢量）；图形类型；表格可提取性；论文类型（实验/机理 → 3.3-A，数据/ML → 3.3-B）；是否综述；输出目录与任务专属临时目录已建；环境自检已通过；预估页面是否 > 6 万字符（超长则分段写）；MinerU 按已确认的开关和接口运行，接口不可用时按开工配置中的故障表单处理。脚本与裁切坑见 [references/cropping.md](references/cropping.md)。

## 不可违反的规则

按 **P0 > P1 > P2** 取舍。P0 项不得以「版面更好看」为由妥协。

**P0**

1. 环境未自检、Python/裁图依赖不可用就开跑。
2. 裁切不完整（图像块未完全包含）、正文污染 > 0；未经用户要求却裁入原题注。
3. 图表数字与原文不符；数字无法回溯原文、已核对裁图或 `evidence.json` 的显式声明。
4. 三视口（1280 / 768 / 420）出现横向溢出或破图；目录未首屏可见、遮挡标题或条目锚点失效。
5. 3.3 缺少原文章节环节，或原文存在的迭代/回退/闭环未画；自绘 SVG 未过 `verify_svg.py`。
6. 页面缺少 3.1–3.5 任一子节；关键结果未遵循「先图/表、后结论」。
7. claim 没有 evidence；`.conclusion` / `.fig-explain` 未带 `data-claim`；台账与页面 claim id 对不上。

**P1**

- 图号 chip 缺失或错位；每张图缺「支撑的结论」说明。
- 3.3 用错 A/B 模板；目录未注入或条目数不匹配。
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
   - 3.3 创新方法框架（实验/机理 → A 模板；数据/ML → B 模板；自绘 SVG，见 [references/svg-rules.md](references/svg-rules.md)）
   - 3.4 关键结果（**先图/表、后结论**，每图配 `fig-label` + 结论说明；claim 容器带 `data-claim` 指向 `evidence.json`；无图可改表格/文字卡）
   - 3.5 贡献与局限性（双栏对照）

**不生成「引用格式」区**：不写 BibTeX、不写标准引用串、不做格式对照表、不放复制按钮。引用串如需给，放在对话回复里；页脚只保留 DOI/代码链接 pill。历史原因，CSS 中的 `.cite-*` 类可保留，但页面不得出现引用区。

**页内目录**：HTML 完成后运行 `python scripts/inject_toc.py <html>`。桌面为左侧竖栏（sticky top 14px），窄屏为顶部横条。目录必须首屏可见、点击可跳转、不被目录遮挡；调用前先用 `--dry-run` 看条目。若标题少于 3 条，脚本会跳过（正常）。目录条目只取 `h2.sec-title` 与 `h3.sub`，不取 `h4` 或 SVG `<text>`。详细规则见 [references/page-structure.md](references/page-structure.md)，禁止手写目录替代生成器。

## 图形与裁切

- 图像块法（`crop_figures_bbox.py`）与矢量题注法（`crop_figures_caption.py`）都**默认不含原题注**：页面已用 `fig-label`/`fig-cap` 重写图题，裁入原题注会重复。
- 需要保留原题注（如自检需要）时显式加 `--include-caption`。
- 同一篇可能光栅图与矢量图并存，必须逐页选法。
- 表格文字不可提取时裁切原图；裁切后逐张目视核对图号、完整性与正文污染。
- 原图宽高比 > 1.6 用全宽 `.figure-img`；单栏竖图加 `.figure-img.narrow` 限宽。
- 题注不得包含原文章节/图号位置说明；用「支撑的结论：」「图表展示：」「装置说明：」等引导词写清它证明了什么。

## 3.3 自绘 SVG

必须画**全部**原文章节环节：起始节点、步骤节点、判断菱形、分支卡片（如适用）、结束节点。原文存在迭代、回退或闭环时，必须把对应反馈回路画全；原文没有闭环则不画，不得为了凑图编造回路。不得把后续步骤降级成图下文字列表。用 Python 生成器（可参考 `scripts/build_flow_svg.py`）累加坐标，不要手写坐标；生成后跑：

```bash
python scripts/verify_svg.py <html> --steps <原文环节数>
```

SVG 内禁止 `<sub>/<sup>/<br>/<span>`；下标使用 `<tspan>`。回路需独立图层、画在节点之后。完整陷阱与模板见 [references/svg-rules.md](references/svg-rules.md)。

## 内容与数字

- 每个数字先能在抽取全文或已核对裁图中找到，再写入页面。正文数字与图内信息分开校验：图内数字（表格、热图、图内标注）不得在提取全文的纯文本里硬查；它们仍须在 `evidence.json` 的 `figure`/`table` 证据 `numbers` 中声明，并在页面注明来源 `Fig.N`，由 `check_evidence.py` 核对 HTML 与台账。
- Step 2 同步写 `evidence.json`：每条页面 claim 对应至少一条 `text` / `figure` / `table` / `metadata` evidence；`claim` 是页面最终纯文本，`quote` 是原文原句。**禁止**先写页面再反向补一个原文找不到的引用。规则与 schema 见 [references/evidence.md](references/evidence.md)。
- 所有 `.conclusion` 与 `.fig-explain` 必须带 `data-claim="C01"`（多个 id 用空格分隔）；页面数字的所有形态（整数、百分数、两位小数、负号、科学计数法）都要能追溯到全文或已核对图/表，不再只查三位小数。
- 原文自相矛盾时，用 Table + Data availability + 图题 + Discussion 多源交叉，在页面「口径说明」中并列两个口径，不替作者换算。
- 不写派生但原文不存在的数字（如 `2.196 − 0.629 = 1.567`）；改写成两个原始值并列。
- IF 取最新 JCR 年度，至少 3 个独立来源一致；分歧写区间并注明。
- 图内数值必须读裁切图（或联系表）核对，不能只信 `get_text`。
- 中国作者/机构名按原文；英文原词在必要处括注，便于回查。

## 校验（交付前）

按顺序执行：

1. **环境**：读取本次配置，确认 `required_ok`，校验命令继续使用同一配置。
2. **证据台账（新任务必跑）**：
   ```bash
   python scripts/check_evidence.py <html> <paper_text.txt> evidence.json
   ```
   逐条核对 claim→原文 quote、图/表 evidence、`data-claim` 标记与全页数字；失败按 [references/evidence.md](references/evidence.md) 处理，不得靠放宽校验器通过。
3. **静态 L2**（自动读取同目录 `evidence.json`，也可 `--evidence=<path>`）：
   ```bash
   python scripts/check_l2.py <html> <mineru_clean.md>
   ```
   MinerU 未配置/未启用或不可达时，`mineru_clean.md` 参数可传抽取全文文本；期望值由脚本自解析，不内置单篇数字。
4. **SVG**：`python scripts/verify_svg.py <html> --steps <N>`。
5. **渲染（有浏览器时）**：
   ```bash
   python scripts/verify_render.py <html>
   ```
   检查 1280/768/420 三视口横向溢出、破图、元素越界（排除 `.table-wrap`/`.svg-wrap`/`.toc ol` 的刻意横向滚动）、目录首屏可见、锚点存在，并实际点击每个条目确认不被遮挡。`CHROME_PATH` 未设置时脚本会尝试 Playwright 缓存或系统浏览器；仍不可用则按 [references/validation.md](references/validation.md) 降级为静态校验并在交付说明中注明。
6. **人工复核**：`check_l2` 的 REND 项与假 FAIL 表；任何 FAIL 先判「真问题 vs 口径问题」，口径问题改校验口径，真问题改 HTML。详见 [references/validation.md](references/validation.md)。
7. **交付前**：`grep` 关键数字、检查 HTML 结尾 `</html>`、图片文件都在 `figures/`、目录可点击、`evidence.json` 与页面 claim 同步。

最终说明里只报告真实结果；如果有降级（缺渲染环境、脚本不可用、MinerU 不可达），如实注明，不要伪装成全部通过。

## 交付与日志

1. 将最终 HTML、`figures/` 与 `evidence.json` 作为交付物展示/发送给用户（用当前客户端支持的文件展示方式；不要假设工具名）。
2. 可选日志：只有用户启用本次日志时，才向已展示的日志目录追加 `YYYY-MM-DD.md`（主题、PDF、产物路径、校验结果）。
3. **可选 references 回流**：只有本次发现**可复用的新坑、版式参数或规则**，且有原文、实测或校验证据，才运行 `python scripts/update_references.py add ...` 写入对应 reference（默认 `case-library`）；`--dry-run` 先预览。脚本会追加结构化条目、重建 `references/updates.md`、同步 `CHANGELOG.md`/`VERSION`/`SKILL.md` 版本（默认 patch），重复内容自动去重。不要将一次性任务日志写入 references；维护说明见 [references/maintenance.md](references/maintenance.md)。
4. 跨项目偏好由用户明确提供时，写入 `memory_dir/MEMORY.md`（若用户启用了记忆），否则只在本次交付中体现。
5. **临时产物清理（收尾）**：任务开始时在 `<TMP>` 下建立本次任务专属子目录，把全文、裁图、截图、生成脚本及 SVG 中间产物统一放在其中。交付并确认校验通过后，只清理该任务目录；校验失败、交付失败或用户要求排查时保留目录，并在最终说明中给出路径。不得删除最终 HTML、`figures/`、`evidence.json`、源 PDF、日志和备份，也不得清理整个系统临时目录。清理失败（如文件被占用）不阻塞交付，保留现场并说明即可。

## References（按需加载）

| 文件 | 内容 |
|---|---|
| [references/cropping.md](references/cropping.md) | PDF 文本/版式/图形识别、两个裁切脚本的全部参数与各刊版式实测 |
| [references/content.md](references/content.md) | 内容结构化、IF 多源核验、图 ↔ 结论映射、引用串处理 |
| [references/evidence.md](references/evidence.md) | 证据台账、`data-claim`、数值全形态追溯与失败处置 |
| [references/page-structure.md](references/page-structure.md) | 页面结构、CSS 反裁切规则、响应式、目录注入与锚点 |
| [references/svg-rules.md](references/svg-rules.md) | A/B 两类框架模板、SVG 生成器、回路画法与语法陷阱 |
| [references/validation.md](references/validation.md) | 假 FAIL 判据总表、L1–L3 校验口径、渲染级自查 |
| [references/case-library.md](references/case-library.md) | 跨刊裁切案例库与经验教训（按主题检索，不必通读） |
| [references/scripts.md](references/scripts.md) | 脚本清单、参数、退出码与静默降级行为 |
| [references/maintenance.md](references/maintenance.md) | 版本规则、references 更新机制、changelog、备份与回滚 |
| [references/updates.md](references/updates.md) | 自动维护的 references 更新索引（由 `updates.json` 生成） |
| [references/host-adapters.md](references/host-adapters.md) | Codex / Claude Code / Antigravity / DSH 等宿主适配与安装 |

## 迁移提示

- 机器路径、IDE 专属路径与工具名已移除；所有运行时路径由 `scripts/check_env.py` 解析。
- MinerU 无内置默认地址。首次确认前默认关闭，后续沿用已确认的范围设置。地址配置、启用、探活及服务端确认收件分别记录。
- 裁切默认排除原题注，与项目 2026-11-26 起的偏好一致。
- 校验脚本统一使用 Python；渲染级自查使用 `verify_render.py`。
- 新增证据台账：新任务生成 `evidence.json`，页面 `.conclusion` / `.fig-explain` 用 `data-claim` 关联；`check_l2.py` 23 项、数值全形态与 claim 校验；无台账时第 23 项失败，仅核对历史旧页面时才可显式加 `--allow-no-evidence`。
- 影响因子、目录、SVG 等细节规则保留在 references 中。
- 版本、更新与备份约定见 [references/maintenance.md](references/maintenance.md)；维护后运行 `python scripts/update_references.py check` 验证版本与生成索引一致。
