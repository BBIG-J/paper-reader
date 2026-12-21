# 宿主适配与安装

本 skill 不绑定任何特定客户端。它由三部分组成：

1. `SKILL.md`：主流程、硬性规则、按需加载指引。
2. `references/`：裁切、页面、SVG、校验、案例库等细节。
3. `scripts/`：Python 脚本（跨平台、无固定机器路径）。

只要宿主能**读文件 + 运行 Python 脚本**，就可以使用。

## 安装位置

- **DSH**：把整个目录放到 `~/.dsh/skills/Paper-Reader/`（或当前 profile 的 skills 目录）。以文件/目录方式引用（junction/symlink）亦可；skill 清单会读取 `SKILL.md` 的 `name` 与 `description`。
- **Claude Code**：放到其 skills 发现目录（如 `~/.claude/skills/paper-reader/`），或作为项目内 skill。
- **Codex / Antigravity / 其他**：放到宿主支持 skill/指令发现的目录；若宿主没有自动发现能力，把 `SKILL.md` 作为项目说明引用，或让 agent 在任务开始时读取本目录 `SKILL.md`。
- 迁移时复制整个 `Paper-Reader/` 目录即可，脚本内部通过自身位置定位 references 与 requirements，无需改路径。

> 不要为了适配某个宿主把用户名、盘符、IDE 路径、虚拟环境路径写进 `SKILL.md` 或脚本。机器相关值由 `scripts/check_env.py` 和下列环境变量解析。

## 环境变量

| 变量 | 作用 | 缺省 |
|---|---|---|
| `PAPER_READER_PYTHON` | 指定运行脚本的 Python | 当前解释器或 PATH 中带 PyMuPDF 的 Python |
| `PAPER_READER_MEMORY_DIR` | 任务日志目录 | `<工作区>/.paper-reader/memory` |
| `CHROME_PATH` | 渲染自查使用的浏览器 | 自动探测（含 Playwright 缓存、系统 Chrome/Edge） |
| `PAPER_READER_MINERU_URL` | MinerU 服务地址 | 未设置 = 增强分支禁用（不探测） |

## 依赖安装

以下命令在 skill 根目录执行；若在其他目录执行，请把 `requirements*.txt` 换成实际绝对路径。

```bash
python -m pip install -r requirements.txt
# 可选：渲染级自查
python -m pip install -r requirements-render.txt
python -m playwright install chromium
```

若宿主自带隔离 Python，用其解释器执行即可；`check_env.py --json` 会给出检测到的依赖状态与修复命令。

## 工具名映射

旧版文档里的工具名只是示例，请换成宿主实际工具：

| 文档概念 | 在宿主的做法 |
|---|---|
| 读取文件 | read / cat / 文件查看工具 |
| 写入文件 | write / edit / apply_patch / 文件写入工具 |
| 查看图片 | 图像读取工具或 open-image |
| 执行脚本 | terminal / bash / shell |
| 展示交付物 | 宿主支持的文件卡片、预览或附件发送 |
| 目录注入、校验等 | 直接运行 `scripts/` 下 Python 脚本 |

## 交付物

- HTML 与 `figures/` 必须放在同一个输出目录内；图片引用使用相对路径。
- 用宿主支持的方式把最终 HTML 展示给用户；如果宿主只能返回文本，给出绝对路径与打开说明。

 ## 可选增强（MinerU）

- MinerU **没有内置默认地址**：需显式设置 `PAPER_READER_MINERU_URL`（或用 `--url` 临时指定）；未设置时增强分支禁用，不发起网络探测。迁移到其他机器时配置该变量即可。
- 只有在用户明确要求使用 MinerU 且地址已配置时，才运行 `python scripts/check_env.py --parser` 探测；服务不可达时**自动跳过，不得报错**。
- 启用该分支会把论文 PDF 上传到配置的地址；默认不启用，仅对用户指定的可信地址使用，非 loopback 地址应有 HTTPS 或可信网络隔离。
- 裁图像素仍由本地 PyMuPDF 渲染；MinerU 仅提供文本/表格/图组建议。
- 服务地址不写进页面文案；需要临时覆盖时用 `mineru_parse.py --url`。

## 更新与版本

- 版本以根目录 `VERSION` 为准，`SKILL.md` frontmatter 的 `metadata.version` 和 `CHANGELOG.md` 必须同步；维护后运行 `python scripts/update_references.py check`。
- 维护 references 使用 `scripts/update_references.py add`，不要直接改自动维护区；维护机制、备份与回滚见 [maintenance.md](maintenance.md)。
- 修改共享技能前，先完整备份到当前项目的 `_skill_backups/Paper-Reader/<YYYY-MM-DD>_<label>/` 并记录 `SHA256SUMS.txt`；不要只留单个文件副本。
