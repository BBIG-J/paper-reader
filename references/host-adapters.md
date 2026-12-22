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
| `PAPER_READER_MEMORY_DIR` | 用户启用日志时的目录 | `<工作区>/.paper-reader/memory` |
| `CHROME_PATH` | 渲染自查使用的浏览器 | 自动探测（含 Playwright 缓存、系统 Chrome/Edge） |
| `PAPER_READER_MINERU_URL` | 预配置 MinerU 服务地址 | 未设置；设置地址不会启用 |

## 单次配置

### 预检与配置来源

每篇论文先建立专属临时目录。预检传入工作区根目录、用户交给本次任务的 PDF，以及临时目录中的新配置文件。预检绑定 PDF 实际路径和内容摘要，不读取正文、不探活、不上传。

项目持久配置及配置核对基线统一保存在工作区的 `.paper-reader/workspace.json`。其中的解释器路径和 MinerU 选项用于填充预览。用户在本地表单完成确认后，技能在系统临时目录保存当前会话的确认记录。新会话或记录已被清理时，按项目配置重新核对。旧的用户级状态目录和任务配置中的授权不再沿用。已有项目默认值仍可读取。

有稳定会话 ID 时，每次预检和使用任务配置都传同一 `--session-id`。Codex 使用 `CODEX_THREAD_ID`，省略参数时由入口读取该变量。其他宿主使用自己提供的稳定会话 ID。无法取得时省略参数，表单说明原因，确认只对本次任务有效。Agent 禁止生成会话 ID 替代宿主提供的值。

预检输出的 `config` 包含生效值、来源及回退原因，`python_version` 是所选解释器的版本。`placeholders` 保持兼容。仅查看配置可省略 `--save-config`。自写临时脚本和安装依赖时直接用 `placeholders.PY`。

`session_storage.status=unavailable` 表示无法读取或写入会话确认。表单展示原因，由用户选择本次仅本地解析，并使用已经确认或可直接使用的解释器。

| 项 | 本次覆盖 | 未覆盖时 |
|---|---|---|
| Python | `--python` | 工作区默认 → `PAPER_READER_PYTHON` → 当前解释器 → PATH |
| 浏览器 | `--chrome`、`--no-render` 或 `--render` | 工作区默认 → `CHROME_PATH` → Playwright 缓存 → PATH；预检只判定组件是否找到 |
| 交付根目录与临时目录 | `--output-dir`、`--temp-dir` | 交付根目录取工作区默认或当前工作区；临时目录为本次专属目录 |
| 日志 | `--write-log`、`--no-log`、`--memory-dir` | 可保存工作区默认，初始关闭。无目录偏好时取 `PAPER_READER_MEMORY_DIR` 或工作区默认位置 |
| MinerU | `--mineru` 或 `--no-mineru`，`--mineru-url` 指定接口 | 优先沿用有效会话设置，其次读取工作区默认，环境变量可提供候选地址。新会话确认前保持关闭 |

### 本地浏览器核对表单

- 工作区首次调用、`review.status=required` 或 [MinerU 需要核对](#可选增强mineru)时，通过技能入口的 `--review-form` 打开本地浏览器表单。技能在本机回环地址提供表单，按任务接收提交，并展示预检得到的生效值、来源、就绪状态及回退说明。等待完整确认期间暂停读正文、裁图、探活和上传。
- 首次核对、重新核对、主动编辑工作区默认配置及 MinerU 接口不可用后的核对，均由用户本人操作表单。Agent 可启动预检、打开表单并解释字段。表单自动载入的预检值仅供用户核对。禁止 Agent 操作表单字段、替用户选择或点击确认，也禁止通过浏览器自动化、脚本或接口代提交、伪造确认结果。即使用户已在对话中给出所有选项，也必须等待用户亲自在本次表单中完成确认。
- 工作区核对提供「使用当前配置」「修改本次配置」「保存为工作区默认」及可编辑的覆盖字段。提交前允许重新预检，使用同一任务配置文件刷新表单。变化的选择须先重新预览生效值和来源，再接收最终提交。
- 表单须在截止前收齐适用的工作区选择、Python 路径确认，以及 MinerU 启用状态、适用范围和启用时的接口确认。从首次展示表单起计时 30 分钟，在表单显示截止时间。各阶段和每次预览刷新共享同一个截止时间。技能在最终提交时校验最新预览、任务状态和截止时间。工作区或会话的 MinerU 决定发生并行更新时，较早的表单须重新发起。预选项和部分确认不能代替完整提交。
- 用户在对话中取消、点击「取消本次任务」，或在最终确认前直接关闭表单，均视为取消本次任务。Agent 一旦获知取消，须立即结束当前 Paper-Reader 会话。将本次任务标记为已终止，作废表单，拒绝迟到的提交。只告知用户本次任务已取消并结束本轮回复。禁止继续读正文、裁图、探活、上传或保存配置。禁止沿用旧配置、改为仅本地解析、自动打开新表单或新建任务来继续。即使脚本提示使用新的任务配置文件，也必须等用户主动发起新任务，再重新预检。
- 到期仍未收齐确认、表单连接中断、宿主或表单服务中断／重启，或无法提供合适表单时，同样终止本次任务，作废表单并拒绝迟到的提交。告知终止原因后结束本轮回复。禁止以聊天确认、空表单提交或默认选项跳过核对。用户主动重新发起时，按新任务重新预检。需要核对时重新展示表单并计时。

### 开工摘要

每篇论文都在最终配置生效后、执行任何解析脚本前运行 `--use-config <配置文件> --summary`，并将整个输出展示在用户可见的对话或界面。表单预览与开工摘要共用同一组字段，包括 PDF、Python 版本和路径、浏览器及渲染状态、交付和临时目录、日志，以及 MinerU 开关、接口、确认范围和探活状态。各配置显示来源及适用的回退原因。无需核对时直接展示摘要。表单改变配置或故障后切换处理方式时，使用新的最终配置生成输出，在继续前展示变化项。后续脚本使用生成摘要的同一配置文件及其中选定的解释器。

### 主动编辑工作区默认配置

用户提出修改工作区默认配置时，使用工作区根目录和一个新的任务配置文件预检。单独编辑时省略 `--pdf` 及本次解析覆盖，沿用宿主提供的会话标识。即使预检为 `summary`，也运行 `python $check --use-config $config @sessionArgs --edit-workspace-defaults`。可加 `--form-no-open` 由宿主打开输出的本地链接。表单载入当前生效值和来源，支持同时修改多项。用户确认最新预览后，只保存填写或选择的项目，其他配置继续沿用原有来源。此入口沿用本地表单的 30 分钟时限和终止规则。

变更 MinerU 开关或接口时，表单须明确告知用户，工作区设置会使已有会话的 MinerU 设置失效，包括此前单独关闭的会话。当前会话可以沿用本次确认。其他会话读取新的工作区设置后须重新确认。用户须在刷新预览前单独勾选确认这项影响，再提交最终确认。各项写入一起提交，写入失败时恢复已替换的记录。

### 命令入口

在 PowerShell 中，`$check` 指 `scripts/check_env.py` 的实际路径，`$config` 位于任务临时目录。`$workspace` 为工作区根目录，`$taskTmp` 为任务临时目录，`$pdf` 为用户交给本次任务解析的文件。`$sessionId` 取宿主提供的稳定会话 ID。Codex 中使用 `$sessionId = $env:CODEX_THREAD_ID`。

```powershell
$sessionArgs = @()
if ($sessionId) { $sessionArgs = @('--session-id', $sessionId) }
python $check --json --workspace $workspace --pdf $pdf --save-config $config --temp-dir $taskTmp @sessionArgs
# 有待核对项时运行表单。命令等待完整提交，成功退出后才继续。
# python $check --use-config $config @sessionArgs --review-form
# 由宿主打开链接时，在上一行增加 --form-no-open。
$preview = Get-Content -LiteralPath $config -Raw -Encoding UTF8 | ConvertFrom-Json
$taskPython = $preview.placeholders.PY
# 在用户可见的对话或界面展示以下输出，然后启动解析。
& $taskPython $check --use-config $config @sessionArgs --summary
# MinerU 已启用时，脚本在探活前校验实际 PDF 是否与任务绑定一致。
# & $taskPython $check --use-config $config @sessionArgs --run mineru_parse.py $pdf --out $taskTmp
```

用同一个 `$taskPython` 和 `$config` 执行[正文抽取](cropping.md#正文抽取)中的命令。

覆盖优先级为本次参数、工作区默认、环境变量、自动发现。`--python` 指定值无效时核心流程不通过；`--chrome` 指定值无效时渲染未就绪。`--no-render` 关闭本次渲染。`--render` 或表单中的「自动选择」按环境变量和自动发现选择浏览器，保存为工作区默认时会清除原先指定的浏览器路径。按[渲染校验](validation.md#渲染校验)判断实际结果，按[交付与日志](validation.md#交付与日志)使用最终路径和日志开关。

工作区默认 Python 在确认前只显示候选路径。此时预检以退出码 1 返回 JSON，且 `placeholders.PY` 为空。用户同意启动该解释器后，表单刷新版本和依赖预览。完整提交后，确认绑定当前会话、工作区、解释器路径及文件摘要。解释器路径或文件改变时须重新确认。

独立任务使用新的配置文件。Python、渲染能力、交付根目录或日志意外变化会触发复核。某项配置首次使用单次覆盖时，第一次取消覆盖须核对该项常规生效值并建立基线。各篇 PDF 的 MinerU 探活与服务端收件记录仍按任务、接口和内容摘要保存。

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

- 交付位置、展示和日志使用[统一交付流程](validation.md#交付与日志)。

## 可选增强（MinerU）

1. 新会话确认前，MinerU 保持关闭，项目设置用于预览。`mineru.review_required=true` 或用户主动修改时，在[本地浏览器表单](#本地浏览器核对表单)确认开关、启用时的接口和适用范围。接口须为不带凭据、查询参数或片段的 HTTP(S) 基础地址。保存为工作区默认只更新项目设置，当次授权仍限于当前会话。没有稳定会话 ID 时，表单说明原因，确认仅对本次任务有效。工作区 MinerU 设置变化会使已有会话确认失效。同一会话沿用有效确认，上传无需逐篇确认。
2. 已确认启用时，用本次任务配置运行 `--run mineru_parse.py <PDF> --out <临时目录>`。入口绑定本次 PDF，脚本探活后才接触上传接口，上传链接须同源。任务内的探活与上传均通过任务入口执行。
3. 探活失败，或创建任务、上传阶段识别到接口不可用时，入口返回状态码 2。用 `--use-config <配置文件> --json` 读取错误与 `mineru.reconfigure_required`。该字段为 `true` 时，停止解析和上传，打开同一任务的 `--review-form` 等用户选「重试原接口」「更换接口」或「本次仅本地解析」。更换接口须刷新预览并确认地址和范围。切回本任务曾探活失败的接口时，预览会显示上次失败；确认后可重新探活一次。失败记录在提交前变化时，须刷新预览后再次确认。本次仅本地解析保留已有范围设置。重试后再次识别到不可用时须重新核对。各次核对遵循[表单的截止与终止规则](#本地浏览器核对表单)。不得自行重试、改用其他接口或回退本地解析。其他执行错误先按实际错误处理，不能直接当作接口不可用。
4. 完成恢复核对后，按[开工摘要](#开工摘要)展示生效配置，再执行所选路径。用任务 JSON 如实区分已配置、已启用、探活结果及上传状态（未尝试、等待收件确认、已获确认、服务端复用）。

MinerU 仅提供辅助解析，裁图和证据核对见 [cropping.md](cropping.md) 与 [evidence.md](evidence.md)。服务地址不写进页面正文。

## 更新与版本

- 版本以根目录 `VERSION` 为准，`SKILL.md` frontmatter 的 `metadata.version` 和 `CHANGELOG.md` 必须同步；维护后运行 `python scripts/update_references.py check`。
- 维护 references 使用 `scripts/update_references.py add`，不要直接改自动维护区；维护机制、备份与回滚见 [maintenance.md](maintenance.md)。
- 修改共享技能前，先完整备份到当前项目的 `_skill_backups/Paper-Reader/<YYYY-MM-DD>_<label>/` 并记录 `SHA256SUMS.txt`；不要只留单个文件副本。
