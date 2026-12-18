# Changelog

本文件记录 Paper-Reader 的版本变更。版本号遵循 Semantic Versioning：patch 用于 references 更新、文档修正和小型修复；minor 用于向后兼容的新能力；major 用于需要迁移的工作流或接口变更。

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
