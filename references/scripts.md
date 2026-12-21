# 脚本说明

> 本文件是 paper-reader 的按需参考；主流程见 `SKILL.md`。

## Resources

- `scripts/mineru_parse.py`: **可选增强分支**（2026-10-31 引入）。把「正文抽取 / 表格读数 / 一图多子图归组」交给自托管 MinerU 服务，
  产出 7 个规整中间件（见 Step 1 · 可选增强）。地址必须来自 `PAPER_READER_MINERU_URL` 或 `--url`；未配置时增强分支禁用、不发起网络请求；不可达时跳过该分支，不影响主流程。启用后 PDF 会上传到该地址，仅在用户要求且地址可信时使用。
  - 档位默认 `standard`——`flash` 无表格无公式，`advanced` 会把表降级成管道表（实测）。
  - 仅支持 MinerU `/v1/tasks` 协议（创建任务 → 上传链接 → 轮询 → 下载 ZIP，取 `markdown.md` 与 `middle_json.json`）。
  - 内部先试 urllib（自定义 UA），被 403 时自动回退 `curl`。
  - **裁图仍归 fitz**：它只给建议框，不给像素；`suggest_clip_pt` 默认不含题注，落地裁切时按本 skill 默认规则排除题注。
- `scripts/check_env.py`: 环境自检。`--parser` 额外探活 MinerU（仅在 `PAPER_READER_MINERU_URL` 已配置时；未配置/不加参数则**完全不发网络请求**），
  `--json` 输出的 `status.parser_available` 可直接分支；同时检测 Python 依赖与可用浏览器，只提供检测结果和安装建议，不修改环境。
  回归测试：`tests/test_mineru_config.py`（覆盖未配置不联网、`--url` 优先于环境变量、未配置/不可达分支；不依赖真实服务）。
- `scripts/extract_pdf_text.py`: helper to extract text and tables from large PDFs using `pdfplumber`.
- `scripts/extract_pdf_text_fitz.py`: fallback helper using PyMuPDF for double-column or scrambled PDFs.
- `scripts/extract_figures.py`: helper to crop figures from PDFs (pdfplumber + PyMuPDF), producing `figures/` and `extraction_summary.json` with page / label / section / caption. 默认**排除原题注**；需要题注时加 `--include-caption`。依赖文字密度启发式，复杂版式容易裁错——**优先用 `crop_figures_bbox.py`**。
- `scripts/crop_figures_bbox.py`: **首选裁切脚本**。按 PDF 真实图像块 bbox + 同栏题注定位，自动识别图号，逐张核对"图像块 ⊆ 裁切框"，输出 `figures_manifest.txt` 清单。
  默认**排除原题注**；需要连同题注一起裁时加 `--include-caption`。
- `scripts/crop_figures_caption.py`: **矢量图论文专用裁切脚本**。当正文图为矢量（`type==1` 图像块法失效，
  如 Wiley/Advanced Science / Nature 系）时使用；按 caption 锚定 + 内容边界定位，输出同 `figures_manifest.txt`。默认排除题注，`--include-caption` 才包含。
  - **三重假 FAIL 过滤**：`is_rule()` 装饰线、`is_bg()` 纯白底板、`is_outlier()` 被 clip-path 裁剪的越界路径（rect 宽可达 1521pt、远超页宽，会把内容 bbox 撑破）。
  - **caption 格式通吃**：`Figure N.`（Wiley 双栏）、`Fig. N |`（Nature 单栏）、`Fig. N.`（Elsevier 单栏）。
  - **版式参数**：双栏 `--top 68`，单栏用默认 `--top 46`。
  - **x 范围自动外扩**（`--auto-x` 默认开启；`--no-auto-x` 关闭）：默认框 `[46,548]` 是按 Elsevier 双栏版心定的，Nature A4 单栏整版图常到 x≈562、Elsevier 单栏到 x≈552、eTransportation 单栏到 x≈560，脚本会自动放宽到内容边界 ±3pt，根除这一整类假 TRUNCATED（不必再手工试 `--x0 40 --x1 556`）。
  - **已实测覆盖**：Nature Energy 5/5、eTransportation 8/8、Advanced Science 单栏 10/10 与双栏 10/10、Nature 单栏 4/4、J. Energy Chem. 单栏 5/5（图号全对）与双栏 5/5（`--x0 40 --x1 556`）、Nature Communications 双栏 7/7（`--x0 36 --x1 564`，另需单独重裁 Fig.2 抬高上界避开 Table 1、重裁 Fig.6 上提纳入面板标签 `(a)`、矢量 Table 1 手工定框）。
- `scripts/build_flow_svg.py`: 自绘方法流程图 SVG 生成器。改 `STAGES`（+ 末尾回路段 + 图例计数）即可复用；内置重叠 / 文字溢出 / 越界 / 回路标签压盖 四项自检。起止胶囊宽度按标题与副标题自适应（不再固定 260），判断菱形的「是」标在下行出边旁。
- `scripts/verify_svg.py`: SVG 流程图专项校验。用法 `verify_svg.py <html> [--steps N]`。
  **期望值全部自解析**（编号圆数 == 步骤矩形数、起止胶囊 == 2、菱形 ≥ 1、等级卡色头 == 卡主体），
  **不内置任何单篇论文的节点表**；给 `--steps N` 才硬判「序列长度 == 原文环节数」，
  否则只打印自解析出的节点清单供人工对照原文。若清单里出现与本文无关的节点，说明 SVG 混入了别篇内容。
- `scripts/verify_render.py`: 可选渲染级自查（Python Playwright）。用法 `verify_render.py <html> [--json] [--chrome PATH] [--viewports 1280x900,768x900,420x900]`。检查三视口溢出/破图、目录首屏可见、锚点存在与实际点击后的遮挡；缺少 Playwright 或浏览器时返回 exit 2，交回静态校验。
- `scripts/check_evidence.py`: **证据台账校验器**（2026-12-18 新增）。用法
  `check_evidence.py <html> <paper_text.txt> <evidence.json> [--json] [--no-page-numbers]`。
  校验 claim 纯文本是否落在 `data-claim` 元素内、evidence quote 是否在归一化原文、图/表 evidence 是否有编号与观察、`.conclusion`/`.fig-explain` 是否都有 `data-claim`，并扫描全页所有数字形态是否命中全文或显式 `numbers`。退出码 0 = 通过，1 = 有失败；不会修改文件。
  字段与失败处置见 [evidence.md](evidence.md)。
- `scripts/inject_toc.py`: **页内目录注入器**（2026-11-03 新增，配合 Step 4「页面导航」）。
  从 `h2.sec-title` + `h3.sub` 生成目录（桌面左侧竖栏、窄屏顶部横条），补 `id`、注入 CSS/JS，三块用 `PR-TOC` 标记包裹。
  - 幂等：实测连跑 3 次 md5 不变；`--remove` 可整体撤除。
  - **id 复用**：h2 直接位于 `<section id="x">` 内时直接指该 section，不重复造 id。
  - `--dry-run` 只列条目不写盘；`--h2-only` 在标题 >10 时降级为三大区；标题 <3 条自动跳过（exit=3）。
  - 注入后运行 `python scripts/verify_render.py <html>`：逐条验证锚点存在并实际点击，桌面按侧栏、窄屏按横条分别判遮挡。
  - **存量回填**：`for f in 可视摘要_*/*.html; do python scripts/inject_toc.py "$f"; done`；
    上量前先挑 3 篇加 `--dry-run` 看条目清单（老篇目可能没有 `sec-title` 类名，条目会退化）。
- `scripts/check_l2.py`: **L2 23 项口径表校验器**（2026-11-03 新增；2026-12-18 加入证据台账项）。用法
  `check_l2.py <html> <mineru_clean.md 或抽取全文文本>`。**期望值全部按生成逻辑现算**，不内置任何单篇数字：
  图形计数从 SVG 自解析、图例箭头数按图例区实扫、目录条目数按 `h2.sec-title + h3.sub` 数。
  自动读取 HTML 同目录 `evidence.json`（或 `--evidence=<path>`）；有台账时第 12 项检查所有数字形态，第 23 项检查 claim→台账；无台账时第 23 项 **FAIL**。仅核对历史旧页面时才可显式加 `--allow-no-evidence`，让第 23 项降级为 WARN、第 12 项回退旧三位小数口径。第 17/18/22 项打印 `REND`，交三视口渲染层承担；第 21 项由静态层核对目录条目数，渲染层再核锚点存在/唯一。
  退出码 0 = 全部 PASS，1 = 有 FAIL。
  - **第 6 项注意**：图例箭头条数随图例项数变化（第 29 篇是 3 条：迭代回路 / 参数更新 / 主流程），
    脚本按图例区实扫并校验精确等式 `marker = 主干 + 回路 + 图例箭头`；L2 表里的「+2」只是图例示意。
    `marker − 2 ≥ 主干` 这种「下限」口径只属于 `verify_svg.py`，不属于 `check_l2.py`。
  - **第 7 项白名单**：三选一（class 关键词 ∪ 祖先 `.two-col` ∪ 节标题含贡献/局限/结论…），
    见假 FAIL 第 31 条。
- `scripts/update_references.py`: **references 更新与版本维护**（2026-12-18 新增）。
  `add` 把一条已验证的可复用经验写入 `references/updates.json`，重建 `references/updates.md` 和目标文档的自动维护区，并同步升级 patch 版本、`VERSION`、`SKILL.md` 的 `metadata.version` 与 `CHANGELOG.md`。`--dry-run` 预览，`--from-json lesson.json` 批量字段入口；`rebuild` 只重建生成区，`check` 校验版本、changelog、索引和生成区一致。
  - 退出码：0 = 成功或重复条目不重复写入；1 = 校验/参数错误。
  - 只收录通用、可复用的经验；一次性日志留在任务 memory。细则见 [maintenance.md](maintenance.md)。
