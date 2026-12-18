# Changelog

本文件记录 Paper-Reader 的版本变更。版本号遵循 Semantic Versioning：patch 用于 references 更新、文档修正和小型修复；minor 用于向后兼容的新能力；major 用于需要迁移的工作流或接口变更。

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
