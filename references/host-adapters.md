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
| `PAPER_READER_MEMORY_DIR` | 用户启用日志时的目录 | `<工作区>/.paper-reader/memory` |
| `CHROME_PATH` | 渲染自查使用的浏览器 | 自动探测（含 Playwright 缓存、系统 Chrome/Edge） |
| `PAPER_READER_MINERU_URL` | 预配置 MinerU 服务地址 | 未设置；设置地址不会启用 |

## 单次配置

预检输出的 `config` 包含生效值、来源及回退原因，`python_version` 是所选解释器的版本。`placeholders` 保持兼容。仅查看配置可省略 `--save-config`。自写临时脚本和安装依赖时直接用 `placeholders.PY`。

在 PowerShell 中，`$check` 指 `scripts/check_env.py` 的实际路径，`$config` 位于任务临时目录。`$userPython`、`$taskTmp` 和 `$outDir` 由本次任务提供。读取配置后先汇报实际值，再运行后续脚本。

```powershell
python $check --json --save-config $config --python $userPython --temp-dir $taskTmp --output-dir $outDir
$preview = Get-Content -LiteralPath $config -Raw -Encoding UTF8 | ConvertFrom-Json
$taskPython = $preview.placeholders.PY
& $taskPython $check --use-config $config --run extract_pdf_text_fitz.py $pdf $paperText
```

没有用户覆盖时省略对应参数。`--python` 指定值无效时核心流程不通过；`--chrome` 指定值无效时渲染未就绪。自动模式下环境变量失效时允许回退，配置会注明。`--no-render` 可关闭渲染。日志只有用户启用后才传 `--write-log`。各脚本的输入与输出路径仍显式传参。

调整本次设置时重新保存到同一配置文件，可继续查看该任务的 MinerU 状态。独立任务使用新的配置文件。上传确认按服务地址与 PDF 内容 SHA-256 保存；更换服务会切换所查看的记录，旧的仅按路径保存的确认显示为无法核验。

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

- 用户明确选择地址和使用 MinerU 后，在预检传 `--mineru`。可用 `--mineru-url` 单次覆盖基础地址，优先于环境变量。基础地址不带凭据、查询参数或片段；非 loopback 服务使用 HTTPS 或可信隔离网络。
- 展示配置后，通过任务入口执行 `--run mineru_parse.py --probe --json`。此步不提交文件。探活失败便走本地提取与裁切，并说明回退。
- 探活通过后执行 `--run mineru_parse.py <PDF> --out <临时目录>`。任务入口仅向与已确认服务同源的上传地址发送 PDF。用 `--use-config <配置文件> --json` 查看实际状态。`probe` 区分未执行、通过与失败。`upload` 区分未尝试、待确认、已获服务确认及服务端复用。
- 裁图像素仍由本地 PyMuPDF 渲染；MinerU 仅提供文本/表格/图组建议。
- 服务地址不写进页面文案。直接调用 `check_env.py --parser` 或 `mineru_parse.py --probe` 仍可显式探活。调试时直接调用 `mineru_parse.py <PDF>` 表示调用方明确请求上传。

## 更新与版本

- 版本以根目录 `VERSION` 为准，`SKILL.md` frontmatter 的 `metadata.version` 和 `CHANGELOG.md` 必须同步；维护后运行 `python scripts/update_references.py check`。
- 维护 references 使用 `scripts/update_references.py add`，不要直接改自动维护区；维护机制、备份与回滚见 [maintenance.md](maintenance.md)。
- 修改共享技能前，先完整备份到当前项目的 `_skill_backups/Paper-Reader/<YYYY-MM-DD>_<label>/` 并记录 `SHA256SUMS.txt`；不要只留单个文件副本。
