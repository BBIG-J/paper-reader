# 脚本说明

> 本文件是 paper-reader 的按需参考；主流程见 `SKILL.md`。

## Resources

- `scripts/mineru_parse.py`: **可选增强分支**（2026-10-31 引入）。把「正文抽取 / 表格读数 / 一图多子图归组」交给自托管 MinerU 服务，
  产出 7 个规整中间件，详见[裁切参考](cropping.md)及 [MinerU 核对流程](host-adapters.md#可选增强mineru)。
  - 档位默认 `standard`——`flash` 无表格无公式，`advanced` 会把表降级成管道表（实测）。
  - 仅支持 MinerU `/v1/tasks` 协议（创建任务 → 上传链接 → 轮询 → 下载 ZIP，取 `markdown.md` 与 `middle_json.json`）。
  - 内部先试 urllib（自定义 UA），被 403 时自动回退 `curl`。
  - **裁图仍归 fitz**：它只给建议框，不给像素；`suggest_clip_pt` 默认不含题注，落地裁切时按本 skill 默认规则排除题注。
- `scripts/check_env.py`: 环境预检与任务配置入口。[调用示例](host-adapters.md#单次配置)
- `scripts/extract_pdf_text_fitz.py` 和 `scripts/extract_pdf_text.py`：分别用 PyMuPDF 和 pdfplumber 抽取文本。选择时机、全文产物与调用见[正文抽取](cropping.md#正文抽取)。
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
- `scripts/build_flow_svg.py`：带论文示例的 SVG 生成器。按 [SVG 规则](svg-rules.md#生成器--自检流程)替换示例内容，图例随实际节点和连线生成。
- `scripts/verify_svg.py`：SVG 专项结构校验，与 L2 共用节点、坐标、箭头与列表判据。支持没有判断、分支和反馈回路的线性流程。用法 `verify_svg.py <html> [--steps N]`。退出码 0 表示通过，1 表示 SVG 校验失败，2 表示缺少 HTML 参数。原文对照及序列数量口径见 [SVG 规则](svg-rules.md#生成器--自检流程)。
- `scripts/verify_render.py`：三视口的浏览器布局、破图和锚点自查。Paper-Reader 任务的入口、条件与退出码见[渲染校验](validation.md#渲染校验)。
- `scripts/check_evidence.py`: **证据台账校验器**（2026-12-18 新增）。用法
  `check_evidence.py <html> <paper_text.txt> <evidence.json> [--json] [--no-page-numbers]`。
  校验页面标记、数字来源和派生统计量，详见[证据规则](evidence.md)。退出码 0 表示通过，1 表示有证据失败。
  字段与失败处置见 [evidence.md](evidence.md)。
- `scripts/inject_toc.py`: **页内目录注入器**（2026-11-03 新增，配合 Step 4「页面导航」）。
  从 `h2.sec-title` + `h3.sub` 生成目录（桌面左侧竖栏、窄屏顶部横条），补 `id`、注入 CSS/JS，三块用 `PR-TOC` 标记包裹。
  - 幂等：实测连跑 3 次 md5 不变；`--remove` 可整体撤除。
  - **id 复用**：h2 直接位于 `<section id="x">` 内时直接指该 section，不重复造 id。
  - 选项、模式和验收条件见[页面导航](page-structure.md#页面导航)。
  - 注入后的锚点与实际点击结果由[渲染校验](validation.md#渲染校验)检查。
  - **存量回填**：`for f in 可视摘要_*/*.html; do python scripts/inject_toc.py "$f"; done`；
    上量前先挑 3 篇加 `--dry-run` 看条目清单（老篇目可能没有 `sec-title` 类名，条目会退化）。
- `scripts/check_l2.py`: **L2 23 项口径表校验器**（2026-11-03 新增；2026-12-18 加入证据台账项）。用法
  `check_l2.py <html> <paper_text.txt>`。**期望值全部按生成逻辑现算**，不内置任何单篇数字：
  图形计数从 SVG 自解析、图例箭头数按图例区实扫、目录条目数按 `h2.sec-title + h3.sub` 数。
  自动读取 HTML 同目录 `evidence.json`（或 `--evidence=<path>`）。各项含义见[交付校验](validation.md)。历史台账兼容见[证据失败处理](evidence.md#命令与失败处理)。
  退出码 0 = 全部 PASS，1 = 有 FAIL。
  - 第 6 项对流程箭头数的检查见 [L2 校验表](validation.md#l2-逐项口径表期望值怎么算)。
  - **第 7 项白名单**：三选一（class 关键词 ∪ 祖先 `.two-col` ∪ 节标题含贡献/局限/结论…），
    见假 FAIL 第 31 条。
- `scripts/update_references.py`: **references 更新与版本维护**（2026-12-18 新增）。
  `add` 把一条已验证的可复用经验写入 `references/updates.json`，重建 `references/updates.md` 和目标文档的自动维护区，并同步升级 patch 版本、`VERSION`、`SKILL.md` 的 `metadata.version` 与 `CHANGELOG.md`。`--dry-run` 预览，`--from-json lesson.json` 批量字段入口；`rebuild` 只重建生成区，`check` 校验版本、changelog、索引和生成区一致。
  - 退出码：0 = 成功或重复条目不重复写入；1 = 校验/参数错误。
  - 只收录通用、可复用的经验；一次性日志留在任务 memory。细则见 [maintenance.md](maintenance.md)。
