# Paper-Reader

> 把学术论文 PDF 提炼成单文件 HTML 可视摘要的 Agent Skill。

Paper-Reader 将一篇论文 PDF 转换为浅蓝学术风、中文界面的单页图解摘要：页面使用**裁切后的原论文图表**支撑关键结论与核心指标，自绘 SVG 呈现方法框架，所有 CSS/JS 内联，可直接用任意浏览器打开。

当前版本：**v1.1.0**

## 功能特性

- **原文图表支撑结论**：按页识别光栅图与矢量图，分别用图像块法或矢量题注法裁切，默认不把原题注裁入图片；图、表与结论逐条对应。
- **固定的学术摘要结构**：
  1. 论文信息总览
  2. 核心工作概述
  3. 流程化拆解——3.1 研究背景、3.2 实验方法、3.3 创新方法框架、3.4 关键结果、3.5 贡献与局限性
- **中英双语标题与关键指标卡**：每个数字须能回溯到抽取全文或已核对的裁图；期刊最新 JCR 影响因子要求多源一致。
- **自绘方法框架 SVG**：实验/机理类论文使用 A 模板，数据/ML 类论文使用 B 模板，覆盖起始节点、步骤、判断、分支、结束节点与反馈回路，并用 `verify_svg.py` 校验。
- **自动注入页内目录**：运行 `inject_toc.py` 生成并注入目录，桌面端为左侧竖栏，窄屏为顶部横条，可点击跳转。
- **严格的质量校验**：环境自检、静态校验、SVG 校验与可选渲染级自查；渲染自查覆盖 1280 / 768 / 420 三个视口，检查横向溢出、破图、元素越界、目录可见性与锚点。
- **跨宿主、跨平台**：不依赖固定用户名或盘符，适用于 Codex、Claude Code、Antigravity、DeepSeek Harness (DSH) 等支持脚本执行的 Agent 宿主。
- **可维护的知识库**：`references/` 内含裁切、内容分析、页面结构、SVG、校验、宿主适配、案例库等细则，按需加载；v1.1.0 起提供可复用的经验回流机制。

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

2. 在 Agent 对话中调用技能，例如：

   > 用 paper-reader 技能把这篇论文 PDF 提炼成可视摘要：`path/to/paper.pdf`

3. Agent 会按 `SKILL.md` 的工作流输出到当前工作区下的 `可视摘要_<短主题>_<第一作者><年份>/` 目录，交付**一个 HTML 文件 + 一个 `figures/` 目录**，并按顺序执行静态校验、SVG 校验与渲染自查（浏览器可用时）。

### 可选环境变量

| 变量 | 用途 |
|---|---|
| `PAPER_READER_PYTHON` | 指定运行全部脚本的 Python 解释器 |
| `CHROME_PATH` | 指定本地 Chromium/Chrome 可执行文件，用于渲染级自查 |
| `PAPER_READER_MEMORY_DIR` | 指定可选任务日志目录（默认 `<工作区>/.paper-reader/memory`） |
| `PAPER_READER_MINERU_URL` | 指定可选 MinerU 预解析服务地址；未配置时自动跳过增强分支，主流程不受影响 |

## 仓库结构

```text
paper-reader/
├── SKILL.md                 # 技能入口：元数据、工作流与不可违反的规则（Agent 首先读取）
├── VERSION                  # 当前版本号
├── CHANGELOG.md             # 版本变更记录
├── requirements.txt         # 必需依赖：PyMuPDF、pdfplumber、Pillow
├── requirements-render.txt  # 可选渲染自查依赖：playwright
├── references/              # 按需加载的细则、模板、案例库与维护说明
└── scripts/                 # 环境自检、PDF 抽取、裁图、SVG、目录注入与校验脚本
```

常用脚本：

| 脚本 | 作用 |
|---|---|
| `scripts/check_env.py` | 解析运行环境并检查依赖，支持 `--json` |
| `scripts/verify_svg.py` | 校验 HTML 中的自绘 SVG |
| `scripts/inject_toc.py` | 生成并注入页内目录，支持 `--dry-run` |
| `scripts/check_l2.py` | 静态校验页面结构与数字 |
| `scripts/verify_render.py` | 三视口渲染级自查（需要浏览器） |
| `scripts/update_references.py` | 维护 references 经验条目与版本记录 |

## 版本记录

- **v1.1.0（2026-12-18）**：新增 references 更新机制与版本/变更记录；补充维护文档与校验入口。
- **v1.0.0（2026-12-15）**：首个版本化基线。

完整记录见 [CHANGELOG.md](CHANGELOG.md)。

## 许可

本仓库目前未附带 LICENSE 文件。如需许可授权或商业使用，请通过 GitHub 联系作者。
