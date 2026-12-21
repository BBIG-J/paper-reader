# Changelog

本文件记录 Paper-Reader 的版本变更。版本号遵循 Semantic Versioning：patch 用于 references 更新、文档修正和小型修复；minor 用于向后兼容的新能力；major 用于需要迁移的工作流或接口变更。

## [6.0.0] - 2026-12-21

### Changed

- 配置核对统一使用技能自带的本地浏览器表单。表单显示预检生效值和来源，修改后刷新预览，所有阶段共享首次展示起的 30 分钟时限。
- MinerU 首次核对时确认开关、服务接口及适用范围。后续论文沿用已确认的会话或工作区设置，启用时按所确认的接口上传，无需逐篇确认。探活失败或创建任务、上传阶段识别到接口不可用时，通过本地浏览器表单选择重试、更换接口或本次仅本地解析。
- 已有接口地址可以作为候选。旧版单篇授权的任务须重新预检，缺少范围确认时通过表单确认适用范围。逐篇探活和服务端收件记录仍按任务、接口与实际 PDF 内容保存。

### Added

- 预检支持 `--session-id`、`--pdf`、`--no-mineru` 和 MinerU 核对状态。通过 `--review-form` 等待完整提交，技能将范围选择记录在工作区外的宿主状态目录。
- 提供 `--state-dir` 和 `--summary`。表单预览与每篇论文开工前的用户可见摘要共用同一组生效值、来源和状态字段。
- 增加回归用例，覆盖会话内不同 PDF 沿用配置、工作区已确认接口的继承与变更、接口不可用时停止上传并标记重新核对。

### Fixed

- 表单入口校验当前任务、最新预览和截止时间，屏蔽直接写入范围授权的命令。取消、过期或中断后的任务需要重新预检。
- 保存 MinerU 设置时校验工作区和会话的确认记录版本，防止较早的表单覆盖较新的选择。
- MinerU 在探活前核对任务绑定的 PDF 路径和内容，防止误传其他论文或已替换的文件。沿用范围设置的后续论文无需逐篇确认。
- 宿主状态目录无效或不可读取时，预检仍返回可用配置。用户可通过浏览器表单改用有效目录，或选择本次仅本地解析。新增回归覆盖目录故障、恢复已有确认和摘要与实际运行配置的一致性。

## [5.0.0] - 2026-12-21

### Changed

- 新工作区首次执行前等待用户核对，可使用当前配置、修改本次配置或保存工作区默认。后续正常调用展示摘要，关键配置意外变化时重新核对。
- MinerU 默认关闭。任务入口在用户确认本次服务地址和 PDF 后才允许探活与上传，上传前复核实际文件内容。已有任务配置需重跑预检。

### Fixed

- 工作区默认 Python 在启动前需有宿主侧确认，绑定工作区、路径和文件摘要。工作区配置不能代替确认，解释器变化后需重新核对。
- 单次覆盖不写入常规配置基线。首次取消覆盖时补做基线核对，后续异常变化继续触发复核。

## [4.1.0] - 2026-12-21

### Added

- 任务开工展示配置来源、生效值与回退原因。支持单次覆盖和保存配置，后续脚本使用同一解释器及相关配置。
- MinerU 默认关闭。任务配置分别记录地址、启用、探活和上传状态；已获服务端确认的上传与服务端复用分别报告。

### Fixed

- MinerU 上传确认按服务地址和实际上传字节的 SHA-256 记录。同路径替换 PDF 时重新判定，重试或改名后仍可查到相同内容的确认。
- 重存同一任务配置保留任务 ID 和对应服务的记录。切换服务时分别显示各自状态，旧的仅按路径确认记录标为无法核验。

## [4.0.0] - 2026-12-19

### Changed

- MinerU 增强不再内置默认服务地址：未设置 `PAPER_READER_MINERU_URL` 时分支禁用，不探测、不发起网络请求；`--url` 仍可显式指定。
- 将 MinerU 从默认开工预检中移出：仅在用户明确要求使用且已配置地址时，才运行 `check_env.py --parser` 探测；文档补充 PDF 上传与信任边界提示。

### Added

- `tests/test_mineru_config.py`：MinerU 地址解析、未配置不联网、配置后不可达与 `check_env` 探活分支的回归测试。

## [3.1.0] - 2026-12-19

### Added

- 恢复 `PAPER_READER_MINERU_URL` 环境变量配置，优先级为 `--url` > 环境变量 > 默认本机地址；迁移时只需配置该变量。

## [3.0.0] - 2026-12-19

### Changed

- MinerU 默认服务地址固定为本机 `http://127.0.0.1:8000`；`--url` 可临时覆盖；不再通过环境变量配置。
- 统一 MinerU 配置与协议说明，仅保留 `/v1/tasks` 协议。

## [2.0.0] - 2026-12-19

### Changed

- `mineru_parse.py` 仅支持 MinerU `/v1/tasks` 协议。
- 探活遇到未提供 `/v1/tasks` 的服务会返回不支持。

## [1.3.0] - 2026-12-19

### Added

- `mineru_parse.py` 支持 MinerU `/v1/tasks` 协议（创建任务、上传链接、轮询、下载 ZIP，结果取 `markdown.md` 与 `middle_json.json`）。
- 探活读取服务的 `task_output_formats` 并返回 `api` 协议标记；`check_env.py --parser` 可正确显示输出格式。

## [1.2.4] - 2026-12-19

### Fixed

- 统一题注裁切契约：`extract_figures.py` 与 `mineru_parse.py` 的建议框默认排除原题注；同步修正 `cropping.md` 三处旧说明、`scripts.md` 与 MinerU 旧提示，需要保留题注时显式使用 `--include-caption` 或按 `caption_bbox_pt` 下延。
- 明确抽取全文（`paper_text.txt`）只放任务专属临时目录，不进入交付目录；同步修改 `SKILL.md` 输出约定与 `evidence.md` 第 16 行措辞，校验命令仍保留全文路径参数。
- `SKILL.md` 的 P0 第 4 条补入“目录未首屏可见”；`verify_render.py` 现有首屏检查不变。
- `check_evidence.py` 改为每个 claim 只使用自身声明数字，不再复用其他 claim 的声明；`data-evidence-ignore` 不再隐藏 `.conclusion` / `.fig-explain` claim 容器。
- `check_l2.py` 第 21 项只统计注入 TOC 内的链接，不再误收全页其他 `#` 锚点。

## [1.2.3] - 2026-12-19

### Fixed

- 统一 `check_l2.py` 的渲染项口径：第 17/18/22 项标记 `REND`，第 21 项由静态层核对目录条目数；同步修正 docstring、页脚与 `scripts.md`，并删除 `scripts.md` 中把 `marker − 2 ≥ 主干` 误归给 `check_l2.py` 的旧说明。
- 删除 `references/validation.md` L2 表第 20–21 行之间的空行，恢复 21–23 行同表渲染。
- 统一图内数字口径：`SKILL.md`、`validation.md` 与 `check_l2.py` 均改为要求写入 `evidence.json` 的 `figure`/`table` 证据 `numbers`，不再表述为“只查 HTML”。

## [1.2.2] - 2026-12-19

### Fixed

- 同步 1.2.0/1.2.1 之后的文档契约：移除 `page-structure.md` 中旧「引用框/复制按钮」指令；优先级统一引用 `SKILL.md`；将任务临时目录清理规则同步到工作流、开工清单与 `validation.md` Step 6；输出目录改为 `可视摘要_<短主题>_<第一作者><年份>/`；澄清反馈回路只在原文存在时绘制，并同步 P0 措辞。

## [1.2.1] - 2026-12-19

### Changed

- `SKILL.md` 交付步骤新增临时产物清理规则：任务开始时建立专属 `<TMP>` 子目录，校验通过后仅清理该目录；校验或交付失败时保留现场，清理失败不阻塞交付，且不得删除最终 HTML、`figures/`、`evidence.json`、源 PDF、日志和备份。

## [1.2.0] - 2026-12-18

### Added

- 证据台账 `evidence.json` 与 `scripts/check_evidence.py`：逐条核对页面 claim → 原文 quote / 图 / 表 / metadata，检查 `data-claim` 与全页数字形态。
- `check_l2.py` 新增第 23 项，并自动读取同目录 `evidence.json`；第 12 项在存在台账时改扫整数、百分比、两位小数、负数、科学计数法等全部数值形态。
- `references/evidence.md`：schema、`data-claim` 标记、数值清洗、失败处置。

### Changed

- `SKILL.md`、`content.md`、`page-structure.md`、`validation.md`、`scripts.md` 纳入证据台账与 claim 标记要求；P0 增加 claim 无证据 / `data-claim` 断裂。
- 3.3-A/B 的反馈回路不再要求固定条数（原“至少 3 条 / 推荐 4 条”改为按原文实际逻辑）。
- `build_flow_svg.py` 的图例统计文本增加 `data-evidence-ignore`，避免生成器节点数与论文数字混淆。
- `check_l2.py` 默认要求证据台账：缺 `evidence.json` 时第 23 项 FAIL；历史页面需显式加 `--allow-no-evidence` 才降级为 WARN。claim 匹配支持 `<sub>`/`<sup>`（NFKC + 去空白）。

## [1.1.0] - 2026-12-18

### Added

- references 更新机制：`references/updates.json` 作为结构化来源，`scripts/update_references.py add` 追加经验、去重，自动重建 `references/updates.md` 和各 references 文档的维护区，并同步升级 patch 版本。
- 版本与变更记录：`VERSION`、`SKILL.md` frontmatter 的 `metadata.version`、根目录 `CHANGELOG.md`；`scripts/update_references.py check` 校验三者与生成索引一致。
- 维护文档 `references/maintenance.md`：写明版本规则、更新流程、备份与回滚约定。

### Changed

- `SKILL.md` 的交付步骤加入“可复用经验回流 references”，并增加 references 更新与维护索引入口。
- `references/scripts.md`、`references/validation.md`、`references/host-adapters.md`、`references/case-library.md` 补充更新机制说明。

## [1.0.0] - 2026-12-15

### Changed

- 首个版本化基线：在此前未编号的通用化重构版本上建立版本文档（该重构版本本身提交于 2026-12-15）。
