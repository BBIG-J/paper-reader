# 版本、更新与维护

> 本文件是 paper-reader 的按需参考；主流程见 `SKILL.md`。

## 版本号与 CHANGELOG

- 当前版本以根目录 `VERSION` 为准；`SKILL.md` frontmatter 的 `metadata.version` 必须与之一致。
- `CHANGELOG.md` 必须存在与当前版本对应的最新版本块。
- 版本级别：
  - **patch**：追加 references 经验/案例、修正文档、修复校验口径；
  - **minor**：新增向后兼容的脚本、模板或能力；
  - **major**：改变对外工作流、目录契约或需要迁移的接口。
- `scripts/update_references.py add` 默认按 patch 升级；确有更大变化时显式传 `--bump minor` 或 `--bump major`。

## References 更新机制

**单一来源**：`references/updates.json`（`schema: 1`，`entries` 数组）。每条记录保存日期、目标文档、标题、现象、原因、处置、证据、标签和加入时的版本。`references/updates.md` 和每个目标文档末尾自动维护区都由它生成，不要手改这些生成内容。

### 何时追加

只追加**经原文、实测或校验证据支持，且对后续任务可复用**的结论：

- 新踩出的裁切/校验/页面/SVG 坑及可复现处置；
- 经实测的新版式参数、工具行为或兼容性结论；
- 修正旧规则但保留历史证据的说明。

一次性任务日志、未经验证的猜测、单篇论文特有且在 skill 中没有复用价值的细节，留在任务 memory，不进入 references。

### 追加命令

在 skill 根目录执行（宿主用自身 Python 解释器替换 `python`）：

```bash
python scripts/update_references.py add \
  --target cropping \
  --title "某版式下的裁切参数" \
  --symptom "..." \
  --cause "..." \
  --fix "..." \
  --evidence "实测任务/日期/文件" \
  --tags "裁切,版式"
```

也可用 JSON 文件一次传入（字段名：`target`、`title`、`symptom`、`cause`、`fix`、`evidence`、`tags`、`date`）：

```bash
python scripts/update_references.py add --from-json lesson.json
```

- 先用 `--dry-run` 预览版本号和条目标识；确认后再写入。
- `target` 取 `references/` 下已有 `.md` 文件（可省略 `.md`），默认 `case-library`；不能指向 `updates.md`。
- 内容相同的条目按标题 + 现象 + 原因 + 处置计算 hash，重复运行时不会二次追加，也不会升级版本。
- 每次成功追加会：写入 `updates.json`；重建 `updates.md` 索引；把条目插入目标文档文末「补充更新（自动维护）」区；升级 patch 版本；同步 `VERSION`、`SKILL.md` 的 `metadata.version` 和 `CHANGELOG.md`。
- 完成后运行：

```bash
python scripts/update_references.py check
```

### 生成内容排错

- `check` 会核对版本三处一致、当前版本在 CHANGELOG 中存在、索引和自动维护区与 `updates.json` 一致，以及自动维护标记成对。
- 只改了 `updates.json` 而生成区落后时，运行 `python scripts/update_references.py rebuild`；该命令不升级版本，不写 CHANGELOG。需要发布新版本时再按正常 `add` 或手工版本流程处理。
- 不要删除或手动改写目标文档里的自动维护标记；脚本用它们原位替换生成区。

## 备份与回滚

- 修改共享 skill 前，**先把整个目录完整备份**到当前项目的 `_skill_backups/Paper-Reader/<YYYY-MM-DD>_<label>/`（跳过 `__pycache__`/`.pyc`），并记录 `SHA256SUMS.txt`；备份文件名带日期和变更标签，不覆盖旧备份。
- 本项目的统一备份目录为 `_skill_backups/Paper-Reader/`；当前台账见该目录的 `README.md` 与 `SHA256SUMS.txt`。早期放在用户目录的备份也复制到这里。
- 需要回滚时，用目标备份整体替换 skill 目录；保留旧备份，不要就地删改。回滚后运行 `scripts/check_env.py --json` 与 `scripts/update_references.py check` 确认环境与版本一致。
- 备份是完整快照，至少包含 `SKILL.md`、`references/`、`scripts/`、`requirements*.txt`、`VERSION`、`CHANGELOG.md`。

## 硬约束在格式变化时如何继续生效

页面模板允许演进，但硬约束必须“可执行”，不能只留在说明文字里：

1. 新增/修改一条硬约束时，先判断能否写成脚本判定：
   - 结构、计数、顺序、数值覆盖 → 落到 `check_l2.py` 或 `check_evidence.py`；
   - 目录/锚点/溢出/破图 → 落到 `verify_render.py`；
   - SVG 节点与回路 → 落到 `verify_svg.py`。
   只有确实无法机械判定的规则，才保留为人工检查，并在 `validation.md` 说明原因。
2. 如果页面格式变更导致旧校验项失效，不要直接删掉检查：先改期望值算法，再把旧项标为
   兼容口径或移除，并同步更新 `SKILL.md`、`content.md`、`validation.md`、`scripts.md`
   和 `CHANGELOG.md`。用 `grep` 查一遍旧条数/旧阈值是否还残留。
3. 证据契约变化（claim 容器、数字形态、字段）必须同时更新 `references/evidence.md`、
   `data-claim` 标记、`check_evidence.py` 和 `check_l2.py` 的 12/23 项。
4. 版本按影响选择：改变输出目录契约或必须迁移的接口 → `major`；
   新增向后兼容的校验/脚本/证据要求（旧页面可用兼容开关） → `minor`；只修文档或期望值 → `patch`。变更后运行
   `update_references.py check`、`check_env.py --json` 并按[交付校验流程](validation.md)执行适用的校验。修改证据校验器时也可[独立复核证据](evidence.md#命令与失败处理)。
5. 交付前须通过证据、静态 L2 和 SVG 校验。渲染按[交付校验流程](validation.md#渲染校验)执行，报告实际结果。
