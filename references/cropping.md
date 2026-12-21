# 图形提取与裁切

> 本文件是 paper-reader 的按需参考；主流程见 `SKILL.md`。

### Step 1: Extract PDF content and figures

#### Step 1 · 可选增强：MinerU 预解析（按需启用，2026-10-31 引入）

服务地址**没有内置默认值**；须设置 `PAPER_READER_MINERU_URL`（或显式 `--url`）才启用。迁移到其他机器时只需配置该变量；未配置时增强分支禁用，不探测、不发起网络请求。

**只在用户明确要求使用 MinerU 且已配置地址后**，再跑 `python scripts/check_env.py --parser`；不得把它当作默认开工探测。可达才继续，不可达**直接跳到下面的常规链路**（两者结果必须一致，不要因为服务掉了就认为流程失败）。启用该分支会把论文 PDF 上传到该地址，只对用户指定的可信地址使用。

```bash
python scripts/mineru_parse.py <pdf路径> --out <输出目录>
# 只探活：--probe [--json]；换档位：--tier standard（默认）
```

产物 7 个文件，下游按用途各取所需：

| 产物 | 内容 | 用途 |
|---|---|---|
| `mineru_clean.md` | 正文（已剥误标粗体、页眉页脚、base64 图换占位） | 直接当 Step 2 的精读输入 |
| `mineru_tables.json` | 表号 / 题注 / pt 框 / HTML（含 `rowspan`·`colspan`）/ 表注 | **取代按坐标网格读数** |
| `mineru_figures.json` | 按主题注归组的子图集合 + 并集框 + `suggest_clip_pt` | 图号↔子图归属，供裁切定框 |
| `mineru_blocks.json` | 全块列表，bbox 已换成 pt，带 `is_body` / `is_noise` / `is_ref` | 需要引用某段原文时查 |
| `mineru.middle.json` / `mineru.md` / `mineru_manifest.txt` | 原始返回 / 带图 markdown / 人可读清单 | 排障与人工核对 |

**它省掉的三个手工环节（已实测，第 29 篇 14 页双栏）**：

- **栏缝重排**：block 自带 `index` 阅读顺序，左栏读完才跳右栏，**不必再手调 `GUT0/GUT1`**。
- **跨栏宽表读数**：14 张表全部还原成 HTML，`rowspan="2"`/`colspan="3"` 正确，
  Table 8 这种「表头两行合并 + 双侧表注」的宽表也直接可用——**不再需要按 y 分桶的 `gridall.py`**。
- **页眉/页码污染判定**：`type` 直接给 `header` / `page_number` / `page_footnote`，按类型丢弃即可，
  不必再用「连续 ≥3 行且行宽 >180pt」的阈值去猜。

**它替代不了的部分（务必记住，否则会裁出糊图）**：

- **图片像素**：内嵌图仅 350–620 px 宽（约 150 dpi），`fitz` 裁的是 1815–2222 px。**裁图永远走 `fitz`**。
- **图框是子图级**：Fig.1 会被拆成 9 个 `chart` 块。`suggest_clip_pt` 已做「子图并集 ∪ 题注框 + 外扩 4pt + 夹回所在栏」。
  实测第 29 篇 8 组图逐张目视完整（含 9 子图的 Fig.1、单栏竖图 Fig.2/4）、
  第 28 篇抽检 Fig.3（18 子图）与 Fig.7（跨页续图）亦完整；
  **若版式怪异导致建议框仍偏，退回常规裁切法，不要硬调参数**。
- **正文 bold 误标率 67.9%**：`styles:["bold"]` 不可信，`mineru_clean.md` 已剥长段粗体（≤40 字符的短强调保留）。
- **跨行断字不合并**：`fastcharging` / `lithiumion`，写进页面文案前自行补连字符。
- **首页 `ARTICLE INFO` 块整段丢失**（第 29 篇回归实测）：**收稿 / 修回 / 录用 / 在线日期、通讯作者邮箱、
  期刊卷期行**都在首页的 `header` 块里，而 `header` 按类型整体丢弃——`mineru_clean.md` 里**一个字都没有**
  （`mineru.middle.json` 的 `header` 块只剩 `Journal of Power Sources 679 (2026) 240209` 这条 hyperlink）。
  **这三类元信息必须回 `fitz` 读首页兜底**，否则页面「收稿 / 修回 / 录用」栏只能空着或凭记忆填：

  ```bash
  python -c "import fitz,re,sys; d=fitz.open(sys.argv[1]); t=d[0].get_text(); \
  print('\n'.join(l for l in t.split('\n') if re.search(r'Received|Available online|E-mail address|doi\.org', l)))" <pdf>
  ```

  同一次回归里还发现期刊 logo 被 OCR 成 `POUWERS` 之类噪声块——落在 `header` 里被丢掉，不影响下游；
  但**若哪天把 `header` 改成保留，必须同时过滤这类 logo 伪文本**。

**五个必知的口径与坑**：
1. **档位只能 `standard`**（实测）：`flash` 输出 0 个 `<table>`、0 个公式；`advanced` 反而把 59 张表降级成管道表，
   `rowspan` 必毁。`standard` = 8 个 `<table>` + 9 个公式。
2. **`bbox` 是归一化 [0,1]**，脚本已乘 `extensions.docvortex_layout.pages[].width_pt/height_pt` 换成 pt（与 fitz 同口径）；
   `page_idx` 0-based、`page_range` 参数 1-based。
3. **同文件二次提交会返回 `409 upload_already_terminal`**：服务端按 sha256 去重，
   `mineru_parse.py` 已识别 `status=completed` 并复用 file_id，日志显示「上传复用」属正常。
4. **`index` 不连续**（子块也占号），排序有效但别拿它当数组下标；
   公式编号可能被单独切成 `text` 块（如 `"（2)"`），与公式本体分离，需要时按 y 就近配对。
5. **编号不保证齐全，误判也需要防**：实测第 28 篇（*Energy*，16 页）7 张表里 **6 张没有编号**
   （一份 Nomenclature 续表、一份题注被拆掉编号的宽表），且把两个子图 `(a)`/`(b)` 误判成了表格；
   第 29 篇则 14 张表全部正常。中间件不会静默吞掉这些情况——`mineru_tables.json` / `mineru_figures.json`
   的 `warn` 字段与 manifest 的 `!` 行会逐条标出（`无编号·需人工核对` / `疑似子图被误判为表` / `跨页续表`）。
   **带 `!` 的条目必须回原文人工定号，不得直接把 `(无号)` 当 Table N 写进页面。**
   图号同理：第 28 篇 Fig.1–10、第 29 篇 Fig.1–8 均已逐条核对一致，但换刊仍要自己比对一遍。

**与常规链路的关系**：本分支**只是加速器**。启用它时，下面的版式探查三问可以跳过、
正文直接读 `mineru_clean.md`、表格直接读 `mineru_tables.json`；但**图号必须自己按原文核对一遍**
（服务端偶有漏 `Fig.N` 主题注的情形），且**数字仍要能在 `fitz` 抽出的纯文本里回溯**，
否则就是服务端幻觉，不得进页面。

**版式速查表（先查这张表，再动手）**

判三个问题就够了，**不要按刊名套用**（同刊不同年份可能换排版）：
① **单栏还是双栏** —— `get_drawings()` 里有没有 x≈306 的竖线（`is_rule()` 可识别）；
② **正文图是光栅块还是矢量** —— `type==1` 块宽 400–520pt → 光栅；只有页眉 logo → 矢量；
③ **同页 `type==1` 块是否 >3 且碎** —— 是 → 直接显式定框，别浪费时间试自动法。

| 版式 / 特征（怎么认出来） | 脚本 | 关键参数 | 已验证 |
|---|---|---|---|
| 单栏 A4，题注 `Fig. N \|`（Nature Energy 等） | `caption` | 默认（`--top 46`，`--auto-x` 开） | 5/5，自动扩到 x1≈565.8 |
| 单栏 A4，题注 `Fig. N \|`（Nature 系一般单栏） | `caption` | 默认 | 4/4 |
| 双栏，题注 `Fig. N \|`（Nat. Commun. s41467，页 595.3×790.9，版心 x 40–561） | `caption` | `--x0 36 --x1 564` | 7/7；Fig.2 须抬高上界避开 Table 1、Fig.6 须上提纳入面板标签 `(a)` |
| 双栏但部分图**仅占左栏**（Nat. Mach. Intell. s42256） | `caption` | 整版图 `[46,548]`；仅左栏图手工 `x0=36, x1=303` | 见案例库同名条 |
| 双栏，题注 `Figure N.`（Wiley / Advanced Science） | `caption` | `--top 68` | 10/10 |
| 单栏，题注 `Figure N.`（Wiley / Advanced Science） | `caption` | 默认 `--top 46` | 10/10 |
| 单栏 A4，题注 `Fig. N.`（Elsevier，J. Energy Chem. 近期卷） | `caption` | 默认；图到 x1≈552 时 `--x0 40 --x1 556` | 5/5 |
| 双栏 A4，栏分隔 x≈306（J. Energy Chem. 68 (2022)） | `caption` | `--x0 40 --x1 556` | 5/5 |
| 单栏 A4，正文图为**真实光栅块**（宽 400–520pt） | `bbox` | `--dpi 220` | eTransportation 8/8；Energy Storage Materials 6/6 |
| 双栏 A4，光栅块跨栏居中（宽 384–420pt，Energy Storage Materials 2023, 57 卷） | `bbox` | 默认 | 9/9 |
| 双栏 A4，图文**碎块化**（同页 >3 块 / 含负宽高退化块） | 显式定框 | 见案例库「双栏页中部的矢量图」条 | J. Energy Chem. 2024 88 卷、Appl. Energy 2022 13/13 |
| 双栏 A4，图**几乎全矢量**（光栅块仅图标级） | 显式定框（矢量**按列分组**求并集） | 同上 | J. Energy Storage 2025 128 卷 18/18 |
| 双栏 A4，光栅图**仅占左栏**（图像块 `x1 < 300`，与居中跨栏图同页并存） | `bbox` + **手工收紧 `--x1 292`** | 其余默认 | J. Energy Chem. 98 (2024) 2/2（Fig.4 / Fig.12 均被自动外扩污染，收紧后干净） |
| 表格为**矢量轮廓**（`get_text` 读不到数字） | 显式定框 | 表格单独用 **320 dpi**；`y0 = 题注末行 y1 + 0.5` | 见案例库「表格裁切」条 |
| `Scheme 1` 等非 `Figure` 编号 | `bbox` | 默认 | 裁切完整，仅清单显示 `no-cap`，非失败 |

> `caption` = `crop_figures_caption.py`，`bbox` = `crop_figures_bbox.py`。表里「已验证」是实测篇数，**没验证过的组合不要写进这里**。
>
> **同一篇里可能多模式并存**：实测某篇 14 页中，p3 是 23 个碎裂块（并集 432×484pt）、p4–p6 各 1 个 380–400pt 大块、p7 起是表格 —— 同一篇要**逐页选法**，不要全篇套一种脚本参数。
>
> **`完整=True` ≠ 无正文污染（`bbox` 法特有）**：`crop_figures_bbox.py` 只校验「图像块 ⊆ 裁切框」，
> 不检查裁切框里有没有别的东西。双栏页上「仅占左栏」的光栅图会被 `wide` 判据当成跨栏图，
> 裁切框一路外扩到 x1≈561，把**右栏整段正文**框进来（实测 J. Energy Chem. 98 (2024) 的 Fig.4 带进 Methods 正文、
> Fig.12 带进「5. Conclusions」），清单仍报 `完整=True`。
> **判据（10 秒）**：`rect.x1 < 300` 而 `clip.x1 > 400` → 必污染，显式重裁到 `x1 = 292`。

1. Check whether the PDF is small enough to be read directly with the host's file viewer. If it is >256KB, use the bundled Python script `scripts/extract_pdf_text.py` with the Python environment reported by `scripts/check_env.py`:
   - Python：用 `check_env.py --json` 解析出的解释器（`PAPER_READER_PYTHON` → 当前解释器 → PATH）
   - 包：`pdfplumber` 用于取文本；`PyMuPDF`（import 名 `fitz`）用于取文本与裁图（必需）
2. Save the extracted text to a temporary file (e.g. `<临时目录>/pdf_text.txt`) and read it.
3. If `pdfplumber` output is scrambled due to double-column layout, fall back to PyMuPDF (`fitz`) extraction:
   - Install: `python -m pip install PyMuPDF -q`
   - Extract text and tables page by page.
4. Extract figures with the bundled script `scripts/extract_figures.py` (默认不含原题注；只有显式加 `--include-caption` 才包含):
   ```bash
   python scripts/extract_figures.py <pdf_path> --output <out_dir> --max-pages 15
   ```
   This produces:
   - `figures/page_N_figure_M.png` — cropped original figures (plus `page_N_full.png` full-page renders for context)
   - `extraction_summary.json` — figure inventory with `page`, `label` (Fig.N / 图N), `section` (detected section heading), and `caption` (captured caption text)

   **裁切图完整性检查（务必执行）**：裁切后抽查每张 `*_figure_*.png` 的尺寸，若出现「单图被拆成多个小碎片」或「整图残缺」，
   说明触发了以下三类已知问题（脚本已内置修复，但不同 PDF 排版仍可能出现）：
   - caption 标签（"Fig."）与正文的 top 有微差导致行分组错位 → 行分组已改用 `round(top*2)/2` 聚类；
   - 文字密度过滤在 caption 锚定之前执行、把含坐标轴文字的矢量图误删 → 已改为「caption 锚定优先，有 caption 的 region 不做过严过滤」；
   - merge 阈值太小拆散多子图 → 已放宽至 50。
   若裁切图仍残缺，优先用整页渲染 `page_N_full.png` 作为替代，或适当调整上述阈值。

   **「更大范围但完整」裁切法（用户要求：尽量保留更大范围，但必须确保不显示不完整）**：
   自动裁切图不完整时，改用 fitz 手工精确裁切——用 `page.search_for("Fig. N")` 定位 caption 起点 y，用 `page.get_text("dict")` 按 y 列出 caption 完整行数，
   取「caption 首行 y − 4pt」作下边界（**默认不含原题注**）、「上方相邻内容（上一图 caption / 表格）终止 y + 3pt」作上边界，x 放宽到 55–545（保留轴标签），DPI 提到 220；仅在用户明确要求保留原题注时，才把下边界改为「caption 最后一行 y + 3pt」。
   **注意 fitz 的 y 坐标是 top-origin（与 PNG 一致，非 PDF 标准的 bottom-origin）**，`search_for` 返回的 y 可直接用于 `get_pixmap(clip=fitz.Rect(x0,y0,x1,y1))`。

   **首选方案：图像块 bbox + 同栏题注定位（比 search_for 更可靠，优先使用）**
   直接用现成脚本，不用每次重写：
   ```bash
   python \
       scripts/crop_figures_bbox.py <pdf路径> <输出目录> --dpi 220
   ```
   输出 `page_N_figure_M.png` + `figures_manifest.txt`（文件名 / 图号 / 是否完整 / 像素 / 裁切框 / 题注首行）。
   `extract_figures.py` 依赖文字密度启发式，遇到「多图同页」「半栏图混入邻栏正文」会裁错。改用图像块几何定位：
   ```python
   imgs = [b['bbox'] for b in page.get_text('dict')['blocks'] if b['type'] == 1]   # 真实图像块
   ```
   - 裁切框 = 图像块 bbox 四向外扩 8pt；默认下界停在**题注首行上方 4pt**（**不含原题注**——页面已有自己的图题）。需要连同题注一起裁时加 `--include-caption`，下界才延伸到题注末行。图号仍从题注行识别并写入清单。
   - **题注必须做同栏过滤**：只取落在 `[cx0-6, cx1+6]` 横向范围内的行，否则邻栏正文会被误判为 caption 续行而把裁切框拉长
   - 题注连续行判定：行距 ≤ 14pt 视为同一段，断则停止
   - **跨栏 / 半栏判定（易错点）**：`wide = (x1-x0) > 250 or (x0 < 300 and x1 > 315)`。
     只用「宽度 >300pt」判跨栏会漏掉**居中跨栏的窄图**（如 Graphical Abstract 宽 258pt、横跨 x=202~461，
     中心 331 已越过栏分隔线 306）——它会被误判成半栏图而把右边界砍到 306，导致**截断**。
     半栏图右边界收紧到栏分隔线（左栏 ≤306、右栏 ≥308），跨栏图按自身 bbox 外扩
   - 跳过页眉页脚装饰图：宽 <120pt 且高 <40pt
   - **图号自动识别**：在裁切框内、图像块下方取最靠下且匹配 `(Fig|FIGURE|Figure)\s*\.?\s*\d` 的行 → 得 `Fig.N`，
     可直接用于 `<span class="fig-label">`，避免手工核对图号出错（Applied Energy 版式实测 9/9 全部识别正确）
   - **显式命名映射**：建议用 `NAMING = {(页码, 图像块索引): 'fig01_xxx'}`，输出文件名自带语义，
     写 HTML 时不必回查 `page_N_figure_M` 与图号的对应关系
   裁完后必须核对 `图像块 bbox ⊆ 裁切框`，否则就是截断了。

   **矢量图论文：图像块法失效，改用 caption 锚定法（`crop_figures_caption.py`）**
   先探查：`[b['bbox'] for b in page.get_text('dict')['blocks'] if b['type']==1]`。
   若每页只有页眉 logo（约 88×21pt）等小光栅块、而正文图一个都没有——说明图是**矢量图形**（Wiley / Advanced Science 系常见），
   `crop_figures_bbox.py` 的"图像块 bbox"会失效。此时：
   ```bash
   python \
       scripts/crop_figures_caption.py <pdf路径> <输出目录> --dpi 220
   ```
   该脚本用 caption 块锚定：找 text 以 `Figure N.` 或 `Fig. N |` 开头、且行 x0 < 90 的题注块
   （真 caption 在左栏起始），默认下边界 = caption 首行 y − 4pt（不含题注；`--include-caption` 时才到 caption 末行 + 3pt），
   上边界 = `max(--top, 内容最小 y - 8)`，x 取 [46,548] 全宽，输出同 `figures_manifest.txt`。
   - **A4 单栏（Nature 系）**：caption 格式是 `Fig. N | Title`（带竖线），图在页面上部（y≈48.8 起），
     caption 紧随其下。必须加 `--top 46`（默认已是 46），否则上边界被抬到 68 会**切掉图顶约 20pt**。
     **注意 Nature 系并非都是单栏**：Nature Machine Intelligence 等为**双栏**（页宽 595pt、栏分隔线 x≈306），
     且同页可能存在「整版跨栏图」与「仅左栏图」混合——见下方「Nature 双栏版式」条目，务必分别处理。
     **Nature A4 单栏的整版图会超出 [46,548]**：Nature Energy 实测内容右边界到 **x=562**，
     默认框会切掉右侧面板并报 TRUNCATED。脚本已内置 **x 范围自动外扩**（默认开启），
     检测到 `内容 bbox` 超出 `[--x0, --x1]` 时自动放宽到 `内容 ±3pt`（并夹到页宽内），
     因此 Nature Energy 现在**用默认参数即可 5/5 完整**（实测自动扩到 x1=565.8）。
     需要固定框时加 `--no-auto-x`。
   - **双栏（Wiley / Advanced Science 系）**：caption 格式是 `Figure N.`，图常在正文中部/页底，用 `--top 68`。
   - **单栏（Elsevier 系，如 J. Energy Chem.）**：caption 格式是 `Fig. N.`（句点、无竖线），
     脚本同样通吃（实测 **5/5** 图号正确），默认 `--top 46` 即可。
   关键坑：
   - **正文引用误匹配**：`Figure 1a1` / `Fig. 2a1,b1` 也会匹配 "Figure"，脚本已统一用
     `^(?:Figure|Fig\.?)\s*(\d+)\s*[.|]\s` + x0<90 双重过滤 —— 数字后必须紧跟 `.` 或 `|`，
     所以 "Fig. 2a1,b1" 这类正文引用会被正确排除。
   - **caption 多行/多块**：用「连续行间距 ≤ 15pt」向下扫描确定末行。
     注意 A4 单栏正文左边界约 39.7，扫描时的 x 下限必须 < 39.7（已放宽到 20），否则 caption 续行全被过滤。
   - **图上边界**用 `get_drawings()` 的 rect 并集核对（排除页眉 y<50），确保 `内容 bbox ⊆ 裁切框`。
   - **必须过滤页面装饰分隔线**（最常见的假 FAIL）：`get_drawings()` 会把每页的装饰横线算进来
     （Nature 系每页 3 条 521.6×0.3pt，分别在页眉 y≈37.7、栏分隔 y≈454、页脚 y≈754）。
     这些线会把"内容 bbox"撑到整版心 `x[39.7, 561.3]`，导致**每张图都误报 TRUNCATED**。
     脚本已内置 `is_rule()`：`(h < 1.2 且 w > 300) 或 (w < 1.2 且 h > 300)` 判为装饰线并剔除。
     若自写裁切逻辑，务必带上这个过滤，否则会误以为所有图都截断了。
   - **必须过滤纯白背景底板矩形**（第二种假 FAIL）：Elsevier 单栏 PDF 常用一个与版心等宽的
     白色矩形（如 520×289.5pt、fill=(1,1,1)）做表格/图的底板，会被计入"内容 bbox"并把范围撑到
     `x[37.6, 557.6]`。脚本已内置 `is_bg()`：纯白填充且面积 > 4000 pt² 判为底板并剔除。
   - **默认 x 范围 [46, 548] 对部分 Elsevier 单栏偏窄**：J. Energy Chem. 的整版图可到 `x1≈552`
     （实测 Fig.3 = 551.5、Fig.5 = 552.3），默认框会把右侧切掉约 4pt 并报 TRUNCATED。
     遇到「完整=False 且图像块 x 边界在 548~556 之间」时改用 `--x0 40 --x1 556`（实测 4/5 转 True）。
   - **图上方同栏有表格时会连表格一起裁进来**：上边界取自 `max(--top, 内容最小 y − 8)`，
     若表格紧邻图上方（如 JEC 的 Table 2 在 Fig.1 之上），内容最小 y 会落在表格上，且表格内的
     短横线（w 90~230 < 300，`is_rule()` 抓不到）仍会撑破判定。此时用 `--top <表格下方 y>` 手动抬高，
     或改用手式裁切（按图像块 bbox + caption 末行定框）。
     **精确规则：`clip.y0 = 上方表格底框 y + 7pt`**。实测 Nature Communications 14:2760 (2023, s41467) 的
     p4：Table 1 底框 y=144.6、其下 Fig.2 起点在其后 → 用 `fitz.Rect(36.0, 152.0, 564.3, 698.9)` 重裁，
     方把混入表格顶部的旧结果换成纯净图（1615×1672，5 个图像块 `contained=True`）。
     注意矢量的 Table（无 `type==1` 块、只有 `get_drawings()` 横线）`is_rule()` 同样抓不到，必须显式抬高。
   - **面板标签 `(a)(b)(c)` 巡检（新增强制步骤，Nature 系高发）**：部分子图的面板标签
     **y 坐标高于图块 bbox**，而裁切上边界取 `max(--top, 内容最小 y − 8)` 会**把标签切掉**，
     且脚本仍报 `完整=True`（它只比对图像块）。**判据**：遍历文本块，正则 `^\(?[a-h]\)?$` 且 `len ≤ 4`，
     检查 `bbox[1] >= clip.y0`；不满足即需把 `clip.y0` 上提。
     实测 **Nat. Commun. 14:2760 p9 Fig.6 的 `(a)` y=49.5 而默认 clip y0=75.8 → 标签被切**（Fig.1/Fig.2 正常，
     其余图无独立标签）；修法 `clip = fitz.Rect(36.0, 46.0, 564.0, 558.2)` → 1614×1566。
     建议写一个 `_panel.py` 一次性巡检全篇（把每张图的 SPEC 与 clip 一并列出），而不是逐张肉眼比对。
   - **Nature Communications（s41467 系）整版双栏图的 x 范围**：页面 595.3×790.9pt、栏分隔线 x≈306、
     版心 **x 40–561**。此时 caption 块左边界可到 **x=39.7**，而脚本默认框 `[46,548]` **两侧都偏窄**：
     左侧会把 caption 的 `Fig. N |` 前缀切掉（实测 `Fig. 7 |` 渲染成 `g.`），右侧切图缘。
     脚本的 `--auto-x`（第 156 行 `x0 = min(x0, cb[0] - 3)`）只在**成功匹配到 caption 块**时才外扩；
     实测本篇仍有被切的情形。→ **显式传 `--x0 36 --x1 564` 最稳**，别依赖自动外扩。
   - **图与题注分处相邻栏**（Cell Press 双栏：首栏放图、次栏顶部放题注，如 Joule Fig.5）：
     同栏重叠判定会漏配题注 → 清单输出 `no-cap`，但**图本身并未截断**
     （裁切框 = 图像块 bbox + 8pt padding，图像块完整包含）。核查两步：① 该区域 `get_drawings()` 无矢量覆盖；
     ② 图像块 bbox ⊆ 裁切框。两条都满足即可判定「图完整、仅无题注」，不要重裁，也不要为了带题注把邻栏正文一起框进来。
   - **Nature 双栏版式**（区别于 Nature Energy 的 A4 单栏，实测 Nature Machine Intelligence / s42256 系）：
     页宽 595pt、**栏分隔线 x≈306**。此时部分图**只占左栏**（实测 Fig.4 clip=(36,44,303,494)、Fig.5 clip=(36,41,303,640)），
     而 `crop_figures_caption.py` 的**默认全宽框 [46,548] 会把右栏 Methods 正文一起框进来**，
     且脚本仍报 `完整=True` —— 因为它只校验「内容 bbox ⊆ 裁切框」，**不检测正文污染**。
     → **必须手工定框 `x0=36, x1=303` 仅取左栏**（默认下边界 = 题注首行 y − 4pt；`--include-caption` 时才到题注末行），再用下述「正文污染检测」复验；
     跨整版的图（如 Fig.1/2/3）用 x[46,548] 正常，**同一篇论文里两种图要分别处理**。
     判据：先看 `wide = (x1-x0) > 250`，再检查图块 x 是否被限制在单栏内。
   - **正文污染检测（比「完整=True」更可靠）**：定义矩形 overlap 函数，把「连续 ≥3 行且行宽 >180pt 的文字块」判为正文块，
     逐一与裁切框求交；**不要用「块 x>310」这类单边条件**（实测会误报）。污染块数应为 0。
     **注意区分「题注」与「正文」**：默认裁切不含题注；若用户明确要求 `--include-caption`，图题注会满足「≥3 行 + 行宽 >180pt」，
     此时落在**图像块下方题注区**的命中应当忽略；只有落在图像块**上方或邻栏**的正文块才是真污染（实测 Elsevier 单栏 p3/p5 报出的 2 处命中全部是题注本身）。
   - **多块拼合图与碎块图：图像块法必失败**（Applied Energy 高发）。判据很简单——
     看该图区域 `type==1` 块的数量：**> 3 块就放弃自动法**，改按并集手工定框。
     实测两例：① Fig. 1 由 **2 个大光栅块 + 4 个细碎块**拼成，脚本按「最大单块」处理，
     只裁到左半（838×405 且 `完整=False`）；② Fig. 4 由 **76 个碎块**构成，全部被
     `MIN_W=120 / MIN_H=40` 当装饰滤除 → **整张图完全没被裁切**（清单里直接缺失）。
     修法：先求全部 `type==1` 块的并集（实测 Fig.1 并集 (117.3,50.7,391.3,183.2)、
     Fig.4 并集 (41.6,350.2,284.3,440.4)），再各留 4–8pt 余量显式定框，最后用双重校验复验。
     **脚本已内置「拼合图 / 碎块图预警」**（输出末尾「== 拼合图 / 碎块图预警 ==」段）：
     把同页 `type==1` 块按「外扩 12pt 后相交」聚簇，**簇内 ≥2 块且并集已达图尺寸 → 报「疑似拼合图」**；
     被 `MIN_W/MIN_H` 滤除的小块 **≥4 个且并集已达图尺寸 → 报「疑似整图漏裁」**。
     实测本篇一次跑出 p2（6 块聚成 1 簇 332×106pt）+ p4（76 小块并集 243×90pt）两条，
     可直接照单手工定框，不必再自己数块。
   - **两位数图号会被静默误判为 `Fig.1`**：内置正则 `Fig(?:ure)?\.?\s*(\d+)` 在 caption 首行被
     分块截断时只取到首位数字，实测 `Fig. 10` / `Fig. 11` / `Fig. 13` 在清单里**全部标成 `Fig.1`**，
     且 `完整=True` 不报错。→ **脚本输出的 `label` 必须人工复核**，或直接用显式 SPEC 硬编码图号，
     否则页面上的图号 chip 会整片错位。
     **已修 `scripts/crop_figures_bbox.py`**：取值正则 `(\d)` 改为 `(\d+)`，
     实测修正后清单正确输出 `Fig.10 / Fig.11 / Fig.12 / Fig.13`（未修前全为 `Fig.1`）。
   - **脚本选项只支持 `--dpi=100` 写法（已修）**：旧代码 `opts = {a.split()[0]: (a.split()[1] ...)}`
     在传 `--dpi 100`（空格分隔）时 `a.split()` 长度为 1 → 取到空串 → **静默回落到默认 220**，
     表现为"明明传了小 dpi 却仍渲染大图"。已改为支持 `--dpi 100` 与 `--dpi=100` 两种写法
     （`VALUE_OPTS = ('--dpi','--pad','--x0','--x1','--top','--bottom')` 白名单，避免把路径当成选项值）。
   - **Elsevier 双栏（Applied Energy 系）版式参数**：页 595.3×793.7pt，**栏分隔 x≈306**，
     版心 **x 37.6–561.3**，单栏宽约 255pt。左栏图 `x0≈34–37, x1≈292`；跨栏图 `x0≈33, x1≈561`；
     整版图居中时 `x0≈90–130, x1≈465–505`。**图与表同页时要分别定框**（p4 左栏 = Table I + Fig. 4，
     右栏 = Table II；p9 左栏 = Table IV、右栏 = Table V）。
   - **矢量表格的数字不可文本提取**（Applied Energy 的 Table III/IV/V 全是这种）：表体数字是
     **矢量轮廓**（`fill=(0,0,0)` 的极小 rect 拼接），`get_text` 取不到任何数字，
     强行提取会得到空表。→ **必须裁切原图呈现**，需要读数时把裁切图**拼版放大**后再看。
     **关键纪律：图内信息（表格数字、热图刻度、坐标轴数值）不得进「原文可回溯」校验组**——
     全文纯文本里根本不存在这些串，否则必然假 FAIL（实测 `1.61`/`1.39`/`0.918` 全部命中此坑）。
   - **矢量表格的定位三件套**：① **题注块 `bbox`**（注意可能是 `Table N` **单独一段**，
     表格标题在第二段，两者 bbox 需合并取 y 区间）；② 表格**横线**（`h < 1.6 且 w > 60` 的 drawing）；
     ③ **单元格填充矩形**（表格头部的灰底 rect）。三者结合即可精确圈定表体上下边界，pollution 必为 0。
     实测 Table I 表体 y 76.2–311.3、Table II y 76.2–342.8；Table III/IV/V 同理。
5. If the PDF path is not the current working directory, record the absolute path. If the user mentions a research direction that does not match the PDF content, note the mismatch and proceed using the actual PDF content.
