# 宿主适配与安装

本 skill 不绑定任何特定客户端。它由三部分组成：

1. `SKILL.md`：主流程、硬性规则、按需加载指引。
2. `references/`：裁切、页面、SVG、校验、案例库等细节。
3. `scripts/`：Python 脚本（跨平台、无固定机器路径）。

宿主需要能读文件、运行 Python 脚本，并打开技能提供的本地浏览器表单。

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
| `PAPER_READER_STATE_DIR` | 宿主设置的、工作区之外的用户状态目录，用于保存解释器和 MinerU 范围确认 | 用户主目录下的 `.paper-reader` |
| `PAPER_READER_MEMORY_DIR` | 用户启用日志时的目录 | `<工作区>/.paper-reader/memory` |
| `CHROME_PATH` | 渲染自查使用的浏览器 | 自动探测（含 Playwright 缓存、系统 Chrome/Edge） |
| `PAPER_READER_MINERU_URL` | 预配置 MinerU 服务地址 | 未设置；设置地址不会启用 |

## 单次配置

预检输出的 `config` 包含生效值、来源及回退原因，`python_version` 是所选解释器的版本。`placeholders` 保持兼容。仅查看配置可省略 `--save-config`。自写临时脚本和安装依赖时直接用 `placeholders.PY`。

`state_directory.status=unavailable` 表示无法读取确认记录。此时仍展示预检结果和故障原因，等待用户选择本次仅本地解析，或在表单指定工作区外的绝对路径并刷新预览。修正到已有确认的目录时可选择沿用。表单指定的目录应用于当前任务。如需后续任务继续使用该目录，由宿主传同一 `--state-dir` 或配置 `PAPER_READER_STATE_DIR`。仍依赖工作区默认 Python 时须按其确认规则处理。

### 本地浏览器核对表单

- 每个工作区首次调用、`review.status=required`、`mineru.review_required=true` 或 `mineru.reconfigure_required=true` 时，通过技能入口的 `--review-form` 打开本地浏览器表单。技能在本机回环地址提供表单，按任务接收提交，并展示预检得到的生效值、来源、就绪状态及回退说明。
- 工作区核对提供「使用当前配置」「修改本次配置」「保存为工作区默认」及可编辑的覆盖字段。提交前允许重新预检，使用同一任务配置文件刷新表单。变化的选择须先重新预览生效值和来源，再接收最终提交。
- 表单须在截止前收齐适用的工作区选择、Python 路径确认，以及 MinerU 启用状态、适用范围和启用时的接口确认。从首次展示表单起计时 30 分钟，在表单显示截止时间。各阶段和每次预览刷新共享同一个截止时间。技能在最终提交时校验最新预览、任务状态和截止时间。工作区或会话的 MinerU 决定发生并行更新时，较早的表单须重新发起。
- 到期仍未收齐确认，或等待期间发生表单关闭、用户取消、宿主或表单服务中断／重启，须将本次任务标记为已终止，作废未完成的表单并拒绝迟到的提交。无法提供合适表单时也终止任务，禁止以聊天确认、空表单提交或默认选项跳过核对。告知用户终止原因。用户重新发起时以新任务重新预检、展示表单并计时。
- 首次 MinerU 核对时，表单确认是否启用、启用时使用的接口，以及应用于工作区还是当前会话。明确展示该范围内交给 Paper-Reader 解析的 PDF 会发往所确认的接口。后续沿用已确认的范围设置，工作区核对只展示已确认的 MinerU 配置，无需重复确认。换论文无需逐篇确认上传。
- 已确认的接口不可用并标记 `mineru.reconfigure_required` 时，同一表单提供重试原接口、更换接口、本次仅本地解析。更换接口须刷新预检并确认地址和范围。本次仅本地解析保留已有范围设置。若还需工作区核对，在同一表单完成。

### 开工摘要

每篇论文都在最终配置生效后、执行任何解析脚本前运行 `--use-config <配置文件> --summary`，并将整个输出展示在用户可见的对话或界面。表单预览与开工摘要使用同一组字段。无需核对时直接展示摘要。表单改变配置或故障后切换处理方式时，使用新的最终配置生成输出，在继续前展示变化项。始终以生成摘要的同一配置文件执行脚本。

### 命令入口

在 PowerShell 中，`$check` 指 `scripts/check_env.py` 的实际路径，`$config` 位于任务临时目录。`$workspace` 为工作区根目录，`$taskTmp` 为任务临时目录，`$pdf` 为用户交给本次任务解析的文件。`$sessionId` 使用宿主的稳定会话标识，没有该标识时省略 `--session-id`。

```powershell
python $check --json --workspace $workspace --pdf $pdf --save-config $config --temp-dir $taskTmp --session-id $sessionId
# 有待核对项时运行表单。命令等待完整提交，成功退出后才继续。
# python $check --use-config $config --review-form
# 由宿主打开链接时，在上一行增加 --form-no-open。
$preview = Get-Content -LiteralPath $config -Raw -Encoding UTF8 | ConvertFrom-Json
$taskPython = $preview.placeholders.PY
# 在用户可见的对话或界面展示以下输出，然后启动解析。
& $taskPython $check --use-config $config --summary
# MinerU 已启用时，在脚本探活前校验实际 PDF 是否与任务绑定一致。
# & $taskPython $check --use-config $config --run mineru_parse.py $pdf
& $taskPython $check --use-config $config --run extract_pdf_text_fitz.py $pdf $paperText
```

覆盖优先级为本次参数、工作区默认、环境变量、自动发现。`--python` 指定值无效时核心流程不通过；`--chrome` 指定值无效时渲染未就绪。`--no-render` 可关闭本次渲染，`--render` 可恢复渲染检测。日志用 `--write-log` 或 `--no-log` 覆盖。各脚本路径仍显式传参：`--output-dir` 设置交付根目录，命名后的摘要目录建立在该根目录下，避免更换论文触发无关的工作区复核。

工作区默认 Python 的确认保存在宿主状态目录，绑定工作区、解释器路径和文件摘要。工作区预检在确认前只读取候选路径，暂不启动它。此时预检以退出码 1 返回 JSON，且 `placeholders.PY` 为空。用户也可在表单指定可信的本次解释器。使用表单保存工作区默认时会记录当前解释器的确认。解释器路径或文件改变后需要重新确认。

独立任务使用新的配置文件。工作区的 `.paper-reader/workspace.json` 记录核对基线与通用默认值。MinerU 范围确认存于宿主状态目录的 `mineru-policies`，与工作区和适用的会话绑定。有效会话设置优先于工作区设置。重新确认工作区设置后，旧会话覆盖失效。旧工作区地址仍可作为候选。旧版单篇授权的任务须重新预检绑定 PDF，并在缺少范围确认时完成表单核对。各篇 PDF 的探活与服务端收件记录仍按任务、接口和内容摘要保存。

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

- 首次确认或用户主动修改设置时，在本地浏览器表单确认开关、启用时的服务接口及适用范围。服务地址须使用不带凭据、查询参数或片段的 HTTP(S) 基础地址。候选地址仅用于预览，确认后才启用。
- 已确认启用时，执行 `--run mineru_parse.py <PDF> --out <临时目录>`。脚本探活通过后使用确认的接口，上传链接须与该接口同源。若接口不可用，任务入口返回状态码 2，读取已保存配置中的 `mineru.reconfigure_required` 和错误，再按故障表单处理。
- 用 `--use-config <配置文件> --json` 查看实际状态。`probe` 区分未执行、通过与失败。`upload` 区分未尝试、等待服务端确认、已获服务端确认及服务端复用。
- 裁图像素仍由本地 PyMuPDF 渲染；MinerU 仅提供文本/表格/图组建议。
- 服务地址不写进页面文案。直接调用 `check_env.py --parser` 或 `mineru_parse.py --probe` 仍可显式探活。调试时直接调用 `mineru_parse.py <PDF>` 表示调用方明确请求上传。

## 更新与版本

- 版本以根目录 `VERSION` 为准，`SKILL.md` frontmatter 的 `metadata.version` 和 `CHANGELOG.md` 必须同步；维护后运行 `python scripts/update_references.py check`。
- 维护 references 使用 `scripts/update_references.py add`，不要直接改自动维护区；维护机制、备份与回滚见 [maintenance.md](maintenance.md)。
- 修改共享技能前，先完整备份到当前项目的 `_skill_backups/Paper-Reader/<YYYY-MM-DD>_<label>/` 并记录 `SHA256SUMS.txt`；不要只留单个文件副本。
