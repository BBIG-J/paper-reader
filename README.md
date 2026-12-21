# Paper-Reader

> 把学术论文 PDF 提炼成单文件 HTML 可视摘要的 Agent Skill。

Paper-Reader 将一篇论文 PDF 转换为浅蓝学术风、中文界面的单页图解摘要：页面使用**裁切后的原论文图表**支撑关键结论与核心指标，自绘 SVG 呈现方法框架，所有 CSS/JS 内联，可直接用任意浏览器打开。输出包含一个 HTML、一个 `figures/` 目录，以及一份用于内部审计的 `evidence.json` 证据台账。抽取全文与中间产物只写入任务专属临时目录，不进入交付目录。

当前版本：**v6.0.0**

## 功能特性

- **原文图表支撑结论**：按页识别光栅图与矢量图，分别用图像块法或矢量题注法裁切，默认不把原题注裁入图片；图、表与结论逐条对应。
- **证据台账与数值全形态追溯**：`evidence.json` 逐条记录页面 claim 对应的原文原句、裁切图/表观察或 metadata 来源。页面 claim 容器（`.conclusion` 与 `.fig-explain`）通过 `data-claim` 关联台账，`check_evidence.py` 核对 claim → 原文 quote / 图 / 表 / metadata、`data-claim` 完整性与全页数字；数字追溯覆盖整数、百分比、两位小数、负数、科学计数法等形态。
- **固定的学术摘要结构**：
  1. 论文信息总览
  2. 核心工作概述
  3. 流程化拆解——3.1 研究背景、3.2 实验方法、3.3 创新方法框架、3.4 关键结果、3.5 贡献与局限性
- **中英双语标题与关键指标卡**：每个数字须能回溯到抽取全文、已核对的裁图或台账中声明的证据；期刊最新 JCR 影响因子要求多源一致。
- **自绘方法框架 SVG**：实验/机理类论文使用 A 模板，数据/ML 类论文使用 B 模板，覆盖起始节点、步骤、判断、分支、结束节点与反馈回路；反馈回路按原文实际逻辑绘制，不设固定条数。生成后用 `verify_svg.py` 校验。
- **自动注入页内目录**：运行 `inject_toc.py` 生成并注入目录，桌面端为左侧竖栏，窄屏为顶部横条，可点击跳转。
- **严格的质量校验**：环境自检、证据台账校验、静态校验、SVG 校验与可选渲染级自查；`check_l2.py` 共 23 项，并自动读取同目录的 `evidence.json`；渲染自查覆盖 1280 / 768 / 420 三个视口，检查横向溢出、破图、元素越界、目录可见性与锚点。
- **任务隔离与收尾清理**：任务开始时在 `<TMP>` 下建立专属子目录，集中存放抽取全文、裁图、截图与生成脚本；交付成功后只清理该任务目录，校验或交付失败时保留现场。不删除最终 HTML、`figures/`、`evidence.json`、源 PDF、日志与备份。
- **跨宿主、跨平台**：不依赖固定用户名或盘符，适用于 Codex、Claude Code、Antigravity、DeepSeek Harness (DSH) 等支持脚本执行的 Agent 宿主。
- **可维护的知识库**：`references/` 内含裁切、内容分析、证据台账、页面结构、SVG、校验、宿主适配、案例库等细则，按需加载；提供可复用的经验回流机制。

## 安装

```bash
git clone https://github.com/BBIG-J/paper-reader.git
```

将仓库（或 `paper-reader/` 目录）放入你所使用 Agent 的 skills 目录，使 `SKILL.md` 位于该技能目录根部即可。

安装必需依赖：

```bash
python -m pip install -r paper-reader/requirements.txt
```

可选：安装渲染级自查所需依赖与 Chromium 浏览器。

```bash
python -m pip install -r paper-reader/requirements-render.txt
python -m playwright install chromium
```

> 环境自检会优先使用环境变量 `PAPER_READER_PYTHON` 指定的解释器；未设置时使用当前解释器。缺少渲染环境时可按 `references/validation.md` 降级为静态校验。

## 快速开始

1. 先做环境自检，确认解释器与必需依赖可用：

   ```bash
   python scripts/check_env.py --json
   ```

2. 在 Agent 对话中调用技能。首次调用时用技能自带的本地浏览器表单核对生效值和来源。MinerU 初始关闭，启用时确认服务接口及适用的工作区或会话范围。后续论文沿用已确认设置，上传无需逐篇确认。接口不可用时会打开表单供你选择如何继续。例如：

   > 用 paper-reader 技能把这篇论文 PDF 提炼成可视摘要：`path/to/paper.pdf`

3. Agent 会按 `SKILL.md` 的工作流输出到当前工作区下的 `可视摘要_<短主题>_<第一作者><年份>/` 目录，交付**一个 HTML 文件、一个 `figures/` 目录和一份 `evidence.json` 证据台账**，并按顺序执行证据台账校验、静态校验、SVG 校验与渲染自查（浏览器可用时）。抽取全文与中间产物只放在任务专属临时目录，校验通过并交付后清理该目录；校验或交付失败时保留现场。`evidence.json` 是内部审计文件，不会铺进摘要页面。

### 校验脚本一览

```bash
# 新任务必跑：证据台账校验
python scripts/check_evidence.py <html> <paper_text.txt> evidence.json

# 静态校验（自动读取同目录 evidence.json，共 23 项）
python scripts/check_l2.py <html> <mineru_clean.md>

# SVG 校验
python scripts/verify_svg.py <html> --steps <N>

# 渲染级自查（有浏览器时）
python scripts/verify_render.py <html>
```

新任务缺少 `evidence.json` 时，`check_l2.py` 第 23 项判为 FAIL；只有核对历史旧页面时才显式加 `--allow-no-evidence`（降级为 WARN）。

### 可选环境变量

| 变量 | 用途 |
|---|---|
| `PAPER_READER_PYTHON` | 指定运行全部脚本的 Python 解释器 |
| `CHROME_PATH` | 指定本地 Chromium/Chrome 可执行文件，用于渲染级自查 |
| `PAPER_READER_MEMORY_DIR` | 指定可选任务日志目录（默认 `<工作区>/.paper-reader/memory`） |
| `PAPER_READER_MINERU_URL` | 提供可选 MinerU 服务地址；配置地址不会启用，需由用户明确选用 |

## 仓库结构

```text
paper-reader/
├── SKILL.md                 # 技能入口：元数据、工作流与不可违反的规则（Agent 首先读取）
├── VERSION                  # 当前版本号：6.0.0
├── CHANGELOG.md             # 版本变更记录
├── requirements.txt         # 必需依赖：PyMuPDF、pdfplumber、Pillow
├── requirements-render.txt  # 可选渲染自查依赖：playwright
├── references/              # 按需加载的细则、模板、案例库与维护说明
│   ├── evidence.md          # 证据台账 schema、data-claim 标记、数值清洗与失败处置
│   └── ...
└── scripts/                 # 环境自检、PDF 抽取、裁图、SVG、目录注入与校验脚本
    ├── check_evidence.py    # 证据台账校验
    └── ...
```

常用脚本：

| 脚本 | 作用 |
|---|---|
| `scripts/check_env.py` | 解析运行环境并检查依赖，支持 `--json` |
| `scripts/check_evidence.py` | 证据台账校验：claim → 原文 quote / 图 / 表 / metadata、`data-claim` 与全页数字形态；支持 `--json`、`--no-page-numbers` |
| `scripts/verify_svg.py` | 校验 HTML 中的自绘 SVG |
| `scripts/inject_toc.py` | 生成并注入页内目录，支持 `--dry-run` |
| `scripts/check_l2.py` | 静态校验页面结构、数字与证据台账（23 项） |
| `scripts/verify_render.py` | 三视口渲染级自查（需要浏览器） |
| `scripts/update_references.py` | 维护 references 经验条目与版本记录，支持 `check` 校验版本一致性 |

## 版本记录

- **v6.0.0（2026-12-21）**：内置本地浏览器核对表单，按工作区或会话复用 MinerU 授权，每篇论文开始解析前展示最终配置。
- **v5.0.0（2026-12-21）**：增加工作区首次核对和异常变更复核；MinerU 单次授权绑定服务接口和 PDF 内容。
- **v4.1.0（2026-12-21）**：展示并保存本次配置，后续脚本沿用选定解释器。MinerU 默认关闭，上传确认按服务地址与 PDF 内容摘要保存。

- **v1.2.4（2026-12-19）**：
  - 统一题注裁切契约：`extract_figures.py` 与 `mineru_parse.py` 的建议框默认排除原题注；需要保留题注时显式使用 `--include-caption` 或按 `caption_bbox_pt` 下延，并同步修正 `cropping.md`、`scripts.md` 与 MinerU 旧提示。
  - 明确 `paper_text.txt` 只放任务专属临时目录，不进入交付目录；`SKILL.md` 的 P0 第 4 条补入“目录未首屏可见”。
  - `check_evidence.py` 改为每个 claim 只使用自身声明的数字，`data-evidence-ignore` 不再隐藏 `.conclusion` / `.fig-explain` claim 容器；`check_l2.py` 第 21 项只统计注入 TOC 内的链接。
- **v1.2.3（2026-12-19）**：统一 `check_l2.py` 渲染项口径——第 17/18/22 项标记为 `REND`，第 21 项由静态层核对目录条目数；修复 `validation.md` 的表格排版；统一图内数字须写入 `evidence.json` 的 `figure`/`table` 证据 `numbers`。
- **v1.2.2（2026-12-19）**：同步文档契约，移除 `page-structure.md` 中旧的引用框/复制按钮指令；统一优先级、输出目录命名、反馈回路与任务临时目录清理规则。
- **v1.2.1（2026-12-19）**：`SKILL.md` 交付步骤新增临时产物清理规则：任务开始时建立专属 `<TMP>` 子目录，校验通过后只清理该目录；校验或交付失败时保留现场，清理失败不阻塞交付，且不删除交付物、源 PDF、日志与备份。
- **v1.2.0（2026-12-18）**：
  - 新增证据台账 `evidence.json` 与 `scripts/check_evidence.py`，逐条核对页面 claim 与原文 quote / 图 / 表 / metadata；新增 `references/evidence.md` 说明 schema、`data-claim` 标记、数值清洗与失败处置。
  - `check_l2.py` 新增第 23 项并自动读取同目录 `evidence.json`；存在台账时第 12 项改扫整数、百分比、两位小数、负数、科学计数法等全部数值形态；默认要求证据台账，历史页面需显式使用 `--allow-no-evidence`。
  - 3.3-A/B 反馈回路不再要求固定条数，按原文实际逻辑绘制；`build_flow_svg.py` 的图例统计文本增加 `data-evidence-ignore`。
  - `SKILL.md` 与 `content.md`、`page-structure.md`、`validation.md`、`scripts.md` 等纳入证据台账与 `data-claim` 要求。
- **v1.1.0（2026-12-18）**：新增 references 更新机制与版本/变更记录；补充维护文档与校验入口。
- **v1.0.0（2026-12-15）**：首个版本化基线。

完整记录见 [CHANGELOG.md](CHANGELOG.md)。

## 许可

本仓库目前未附带 LICENSE 文件。如需许可授权或商业使用，请通过 GitHub 联系作者。
