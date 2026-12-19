# 静态校验与交付检查

> 本文件是 paper-reader 的按需参考；主流程见 `SKILL.md`。

### Step 5: Write and verify HTML

1. Write the HTML, `figures/` and `evidence.json` into the output folder `可视摘要_<短主题>_<第一作者><年份>/` under the current workspace; use a descriptive filename inside it, e.g. `可视摘要_<short_topic>_<FirstAuthorYear>.html`.
   - **长页面主动分段写入**（≥6 万字符就该做，不要等截断才发现）：主文件 Write 到 3.3 结束，其余
     （3.4–04 + 页脚 + `<script>`）写 `_tail.html`，再用 Python `open(...).read()` 拼接：
     `cut = end[:end.rfind('</div>')].rstrip(); h2 = cut + '\n\n' + t`，拼接前 `assert end.endswith('</html>')`。
   - **写完立即注入页内目录**：`python scripts/inject_toc.py <html路径>`（幂等，可反复跑；`--dry-run` 先看条目）。
     目录不是可选装饰——实测 44 篇的字符数中位 5.7 万，没有导航等于把读者扔进长文。
2. Verify file structure: ensure `<section>`, `<img>`, `<div>`, `<table>`, `<tr>`, `<td>`, `<body>`, `<html>`, `<head>`, `<style>` tags are balanced.
3. Run a quick grep sanity check for key numbers from the paper to ensure they appear in the HTML.
   - **校验关键词分两组**：①「原文可回溯」组（在抽取的全文里 grep）；②「HTML 实际呈现形态」组。
     **中文化改写会让第 ② 组假 FAIL**：原文 `quartile` 在 HTML 里写作「四分位」→ `'quartile' in html` 必然 FAIL。
     **推荐修法是在 HTML 里补注英文原词**（`四分位（quartile）`），既保住学术术语原貌又让两组同时通过。
   - **期望值要按实际页面写**：`@media` 断点数按本页真实断点设（skill 只要求"至少一个"；
     实测 768 + 480 两个断点，写 `>= 2` 而非 `>= 3`）。
   - **PDF 连字符断行**：回溯前先 `re.sub(r'-\s*\n\s*', '', full)` 再匹配，否则跨行词组假 FAIL。
4. Verify the HTML contains `table-wrap`, at least one `@media` breakpoint, and that every cropped figure has a label chip (Fig.N) + a detailed explanation of the conclusion it substantiates（**不要求 location 标注**），且 3.4 关键结果遵循「先图/表、后结论」。每个 `.conclusion` / `.fig-explain` 还必须带 `data-claim`。
5. **证据台账（新任务必跑）**：
   ```bash
   python scripts/check_evidence.py <html> <paper_text.txt> evidence.json
   ```
   逐条核对 claim 纯文本是否在 `data-claim` 元素内、evidence quote 是否在原文、图/表 evidence 是否有编号与观察、`.conclusion`/`.fig-explain` 是否全部有 `data-claim`，并扫描全页所有数字形态（整数/百分比/多位小数/负数/科学计数法）。失败按 [evidence.md](evidence.md) 处理；不能通过改校验表放行。`evidence.json` 必须与 HTML 同目录，`check_l2.py` 会自动读取。
6. **渲染级自查（Playwright 三视口 1280 / 768 / 420）**，比静态 grep 更能抓住真实破版。直接运行脚本：
   ```bash
   python scripts/verify_render.py <html路径>
   python scripts/verify_render.py <html路径> --json
   ```
   脚本检查页级与元素级横向溢出（向上遍历祖先链，排除 `.table-wrap` / `.svg-wrap` / `.toc ol` 等刻意滚动容器）、破图、目录首屏可见、锚点存在，并实际点击每个条目确认不被目录遮挡。无浏览器时按环境自检结果降级为纯静态校验。
   - 页级判定：`document.documentElement.scrollWidth === clientWidth`；元素级再遍历 `body *` 找越界。
   - **溢出过滤必须向上遍历祖先链**：`.table-wrap{overflow-x:auto}` + `table{min-width:520px}` 是
     **有意的**横向滚动设计，只看元素自身 class 会把表内上百个元素误报为越界。用
     `for (let p = el; p && p !== document.body; p = p.parentElement)` 判 `table-wrap` / `svg-wrap` / `toc ol`。
   - 破图：`Array.from(document.images).filter(im => !im.complete || im.naturalWidth === 0)`（`HTMLCollection` 无 `.forEach`）。
   - 响应式校验顺带量 SVG：宽高比应恒定（实测 900×1616 / 692×1243 / 356×639，比值恒 1.796）。
   - **`overflow-wrap:anywhere` 会把长 token 断出孤立单字符**：DOI `10.1038/s41467-023-38458-w`
     在 151px 的 meta 单元格里断成 `…38458-` + `w`。给该类值单加 `.v.long{font-size:12px; letter-spacing:-.15px}`
     即可单行容纳（实测 1280px 下 `lines=1`）。判定法：用 `document.createRange()` 取 `getClientRects().length`。
   - **复用已装浏览器**：设置 `CHROME_PATH`，或直接运行 `verify_render.py` 让它自动探测（Playwright 缓存、系统 Chrome/Edge、`check_env.py` 结果三选一）。脚本使用的是 Python Playwright，无需 Node 或 `playwright-core`。
   - 若 `CHROME_PATH` 解析为空且 Python Playwright 不可用，Step 5 降级为纯静态校验（标签配对 / 关键数字命中 / 图号 chip 齐全性），在交付说明中注明，不阻塞交付。
   - **裁剪截图必须同时给 `fullPage: true`**：`clip` 的 y 超出视口时，只写
     `page.screenshot({ clip })` 会抛 `Clipped area is either empty or outside the resulting image`。
     正确写法 `page.screenshot({ fullPage: true, clip: {...} })`；SVG 那类大块元素则直接用
     `(await page.$('.svg-figure')).screenshot({ path })` 元素级截图，最稳。
   - **长值单元格断出孤立单字符的通用修法：`grid-column: span 2`**，比一味缩字号更稳。
     实测 DOI `10.1016/j.apenergy.2024.124077` 在 178px 单元格里断成 `…12407` + `7`；
     加 `.meta-cell.wide{grid-column:span 2;}` 后单行容纳。**务必在 ≤360px 断点回落
     `grid-column:auto`**，否则极窄屏下 grid 塌成单列时 span 2 会造出隐式列而横向溢出。
     同类问题（中文标签词组被拆成半截，如「特征/迁移」）用同一招解决。
7. **目录与锚点（2026-11-03 新增）**：`verify_render.py` 会逐条验证 `.toc a` 的 `href` 目标存在，并实际点击每个条目，等 `scrollY` 连续 3 次不变后按形态判定：
   - 桌面侧栏（`nav.right <= 正文 left`）：目标横向不压正文，标题用 `scroll-margin-top:22px`；
   - 窄屏横条：目标顶部 `>= 吸顶条底部`，标题用 `scroll-margin-top:58px`。
   条目数不要求等于 `h2` 总数（`h2` 复用父 `<section id>` 时属正常）。详见假 FAIL 第 25、26、28 条。

### Step 6: Deliver and log

1. 用当前客户端支持的方式展示最终 HTML；如果只能返回文本，给出路径与打开说明。
2. 可选日志：向 `memory_dir/YYYY-MM-DD.md` 追加简短记录（由 `PAPER_READER_MEMORY_DIR` 或默认 `<工作区>/.paper-reader/memory` 解析）。
3. **可选 references 回流**：若本次发现可复用且已有证据的新坑/版式参数，运行 `python scripts/update_references.py add ...` 写入对应 reference；默认去重并 patch 升级版本。一次性任务日志不要写入；维护说明见 [maintenance.md](maintenance.md)。
4. 用户提供跨项目偏好（字体、配色、版式）时写入 `memory_dir/MEMORY.md`；未启用记忆则只在本次交付中体现。
5. **清理任务临时目录**：交付并确认校验全部通过后，只清理本次任务专属的 `<TMP>` 子目录；校验失败、交付失败或用户要求排查时保留该目录，并在交付说明中给出路径。不得删除最终 HTML、`figures/`、`evidence.json`、源 PDF、日志和备份，也不得清理整个系统临时目录。规则以 [SKILL.md](../SKILL.md)「交付与日志」第 5 条为准。

## 假 FAIL 判据总表（跨步骤通用）

**看到 FAIL 先查这张表，再决定改什么。** 本 skill 的校验脚本共踩出 35 类假 FAIL，全部集中在这里——比逐条翻案例库快得多。判据列写的是「怎么在 30 秒内确认它确实是假的」，不是「大概是假的」。

| # | 现象 | 根因 | 判据（确认是假 FAIL 的最短路径） | 处置 |
|---|---|---|---|---|
| 1 | SVG 之后「发现步骤列表」 | 固定字符窗口（1200–1500）内恰好含 3.3 解释卡的 `<ol>` | 打印首个 `<ol>` 的 offset 与前 200 字符，父容器 class 含 `contrib` / `limit` | 放行，不改 HTML |
| 2 | path 坐标越界 | 未按 SVG 命令语义取值 | 报错坐标如 `M290 1680`：1680 是 **y**，应与 VH 比 | `H`→比 VW，`V`→比 VH，`M`/`L`→成对交替 |
| 3 | `viewBox` 数量 ≠ 1 | `<defs>` 里的 marker 也带 `viewBox="0 0 10 10"` | `svg.count('viewBox')` = 2 但 `<svg` 只有 1 个 | 改用 `re.findall(r'<svg[^>]*viewBox', svg)` |
| 4 | 标签未闭合 | SVG 标签未进 void 集合 | 报错标签名是 `path/circle/rect/line/...` | 补 void 集合，不改页面 |
| 5 | 关键数字未命中（图内数字） | 数字只标在图里，全文纯文本不存在 | `full.count(num) == 0` 但裁切图里肉眼可见 | 写入 `evidence.json` 的 `figure`/`table` 证据 `numbers`，页面注明 `Fig.N`；不要进 `text` 组 |
| 6 | 长 token 溢出 | `re.findall(r'\S+')` 把整句中文当一个 token | 命中的「token」是中文长句 | 换拉丁字符集正则，阈值 60 |
| 7 | 术语未命中（中文化） | 页面已中文化，英文原词不存在 | `html.count('quartile') == 0` 但页面有「四分位」 | HTML 补注英文原词：`四分位（quartile）` |
| 8 | 术语未命中（断行） | PDF 连字符换行把词切开 | 在全文里搜 `mov-` 能搜到 `mov-\ning` | 先 `re.sub(r'-\s*\n\s*','',full)` 再比 |
| 9 | 数字未命中（转义） | HTML 写 `&gt; 10%`，校验串写 `>10%` | grep 一下转义形态是否存在 | 按转义后形态再比一次 |
| 10 | 「先图后结论」未命中 | 固定 2600 字符窗口太窄 | 该 `<figure>` 块内实际同时含 `figure-img` 与 `conclusion` | 改按 `<figure>…</figure>` 块边界判 |
| 11 | 裁切报 TRUNCATED（装饰线） | `get_drawings()` 把页面装饰线算进内容 bbox | 该 drawing 满足 `h<1.2 且 w>300`（或反向） | `is_rule()` 剔除 |
| 12 | 裁切报 TRUNCATED（白底板） | 与版心等宽的白色矩形被计入 bbox | 该 rect `fill=(1,1,1)` 且面积 > 4000 pt² | `is_bg()` 剔除 |
| 13 | 正文污染 > 0 | 题注本身满足「≥3 行 + 行宽 >180pt」 | 命中块落在**图像块下方题注区** | 该区命中忽略；只有上方/邻栏才是真污染 |
| 14 | 裁切报 TRUNCATED（默认框窄） | 默认 `[46,548]` 对部分版式偏窄 | 内容右边界落在 548–565 之间 | 开 `--auto-x`，或显式 `--x0 36 --x1 564` |
| 15 | 元素级溢出 | 装饰伪元素（`::after` 负偏移）或 `table-wrap` 被误标 | 文档级 `scrollWidth === clientWidth` 已成立 | 向上查祖先链 + 读 `getComputedStyle().overflowX` |
| 16 | 单元格断出孤立单字符 | `overflow-wrap:anywhere` 在固定宽格子里硬断 | `Range.getClientRects().length > 1` | `.v.long{}` 缩字号，或 `grid-column:span 2`（≤360px 断点须回落 `auto`） |
| 17 | 「内容重复」 | Chromium 单元素截图上限约 16384px，超长元素拼接错乱 | 用 `scrollTo` + 视口截图复查同一段，内容只出现一次 | 判为截图伪影，**不要删内容** |
| 18 | 校验脚本报「节点数与原文环节数不符」 | 脚本内置了**另一篇论文**的期望值或节点表 | 打印出来的节点标题与本文毫不相干（出现别篇的 N/P 比、ARC 测试、别的电池型号） | 期望值必须自解析；用 `--steps N` 显式传本篇环节数。**发现脚本里有他篇内容，先修脚本再判页面** |
| 19 | 「先图后结论」每张图都 FAIL | 判据只认 `class="conclusion"`，而页面统一用 `fig-explain` 表达结论 | 每个 `<figure>` 块里 `figure-img` 后紧跟 `fig-explain` 段 | 结论容器走白名单：`fig-explain` / `conclusion` / `concl` / `key-finding` |
| 20 | 图号 chip 报「重复编号」 | 把表格的 `fig-label t` 与图的 `fig-label` 混在一起计数 | 重复项恰好是 Table 1–4 对应的 1–4 | 按 class 含 `t` 分组，图的期望值不含表格 |
| 21 | 标题 / 脚注日期逐词比对失败（双栏 PDF） | 双栏重排时插入的 `[R]`/`[W]` 栏目标记正好落在标题与脚注中间，把整句切断 | 打印原文命中的相邻片段，能看到 `…Lithium-Ion Batteries [W] Under Arbitrary…`，或日期被拆成「14 / December / 2022」一行一个词 | 比对前先 `T = re.sub(r'\[[RW]\]\s*', '', full)` 再 `re.sub(r'\s+', ' ', T)`；标题 3 行、日期 8 行都能一次命中 |
| 22 | 正文数字大批未命中（表内数值） | IEEE 版式的表格是矢量轮廓/图像，`get_text` 读不到任何格内数字 | `full.count('1.532') == 0` 而裁切图里该数字清晰可见 | 数字溯源分两组：**正文组**查全文（先剔除 `[R]/[W]`）；**表内组**查「已与裁切图逐格核对的转录表」。两组都不能省 |
| 23 | 自己算出来的差值不在原文 | 页面写了 `2.196 − 0.629 = 1.567` 这类派生量 | 该值在全文和表内都搜不到，但两端原始值都在 | 不改校验，**改页面**：直接写两端原始值（「2.196% 对 0.629%」），派生量用文字表述（「三倍有余」） |
| 24 | 精度断言四舍五入后失去可溯源性 | 把 `1.731` 写成 `1.73`、`0.751` 写成 `0.75`、`1.853` 写成 `1.85` | 原文与表内只存在三位小数形态，两位形态 `count == 0`；全形态数字校验会把它标成“无依据”，这不是假 FAIL | 结果断言保留原文精度；确实要呈现派生量时只并列原始值，不要给数字换精度；章节号、图表编号、日期等清洗规则见 evidence.md |
| 25 | 全页截图看起来「整页重复了一遍」 | Chromium 全页截图在超过约 **16384 px**（GPU 最大纹理边长）时拼接失败，超出部分被顶部内容回填，看起来像页面被复制 | `grep -c 'class="masthead"'` 结果是 **1**，但 fullPage 截图里出现两次报头 | **不要用 fullPage 截图判断结构重复**：先查 DOM 计数，再用 `element.scrollTop`/`scrollIntoView` + 视口截图核实底部；需要长图时按 14000 px 分段截再拼 |
| 26 | 三视口报出几十到几百个「元素越界」 | 越界元素全在 `.table-wrap` / `.svg-wrap` 里——这两个容器是**刻意做的横向滚动器**（`overflow-x:auto`），子元素超出视口是设计行为 | ① 报错元素祖先链含 `.table-wrap` 或 `.svg-wrap`；② 文档级 `document.documentElement.scrollWidth === window.innerWidth` 已成立 | 越界判定先 `el.closest('.table-wrap,.svg-wrap')` 过滤，再看真实越界数；**表格/流程图需横向滚动本身不算缺陷** |
| 27 | 裁出来的「Fig. N」里全是英文正文 | 旧裁图脚本的页码参数是 **0-based**，按 1-based 传参会整体错位一页（第 29 篇 Fig.1 被裁成 page 3 的正文 + Table 1/2） | 裁完先读取裁切图：看到的若是正文/表格而非图，立刻怀疑页码偏移 | 页码统一 1-based 且**每张裁完必须目视**；定位用 `get_text('blocks')` 找 `Fig. N.` 题注 bbox，取题注上方整块为图区，别凭记忆填坐标 |
| 28 | 「目录条目链接失效」 | 条目指向父 `<section id="overview">` 而非 `<h2 id>`；校验脚本按「必须是 h2/h3」去找，找不到就报失效 | 打印 `document.getElementById(x).tagName`，结果是 `SECTION` | 按 **id 存在性**判，不按标签类型判（复用 section id 是刻意设计，见 Step 4 页面导航） |
| 29 | 三视口「元素越界」多出几条，且都在目录里 | `.toc ol` 是**刻意做的横向滚动器**（`overflow-x:auto`），条目 `flex:0 0 auto` 必然超出容器 | 报错元素祖先链含 `.toc ol` | 越界过滤清单从 `.table-wrap,.svg-wrap` 扩到 `.table-wrap,.svg-wrap,.toc ol`（第 26 条的延伸） |
| 30 | 目录条目是空白/只有编号 | `<h2 class="sec-title">` 的内容全在 `<span class="num">` 与 `<small>` 里，剥标签后为空 | 该 `<li>` 的 `title` 为空、`a.textContent` 只剩 `1` | 条目文本为空时回退：取 `title`，再空则用「第 N 节」；**注入后必须打印条目清单人工过一眼** |
| 31 | 「流程图被降级成列表」 | 3.5 的贡献/局限解释卡用 `<ol>` 写「可带走的五条结论」，容器类名是 `card-box`（不是 `contrib`/`limit`） | 该 `<ol>` 祖先链上有 `.two-col`，标题是「贡献与局限」「可带走的五条结论」 | 见 L2 第 7 项三选一白名单；**别只看 class 名，先看祖先链有没有 `.two-col`** |
| 32 | 吸顶测试 `stickyTop=65`（768）/`212`（420），1280 却是 0 | 测试写死滚 800px，而目录的真实文档位置更靠下（旧版注入在 masthead 之后时必现；masthead 在窄屏被撑到 818–968px） | 打印 `nav.getBoundingClientRect().top + scrollY` 与当前 `scrollY` 比大小 | 滚到 `navDocY + 900` 再测，**不要写死像素值**；并顺手确认目录不在 masthead 之后（硬边界 5） |
| 33 | 点目录条目后 `top` 仍是一万多，像没生效 | 上一步 `scrollTo(0,0)` 的 smooth 动画还没停，紧接着 `a.click()` 被这次滚动吞掉 | 打印点击前后的 `scrollY`；若点击后 `scrollY` 基本没变即为被吞 | **每次 `scrollTo` 后都要等 `scrollY` 连续 3 次不变再点**（第 26 条的因果链上游） |
| 34 | 标签平衡报「多余 `</body>`」+ 未闭合 `<script>` / `<targets>` | JS 里的 `i<targets.length` 被朴素标签正则当成 `<targets>` 开标签；浏览器把 `<script>` 内容当原始文本，本来就不该参与标签配平 | 报错标签名是 JS 变量名（不是 HTML 标签） | 配平前先 `re.sub(r'(<script\b[^>]*>).*?(</script>)', r'\1\2', h, flags=re.S)`，`<style>` 同理；或把 JS 里的 `<` 写成 `&lt;` 之外的形式 |
| 35 | 证据台账报一堆 `77` / `4C` 之类生成数字未命中 | 图例或 SVG 的自动统计（节点数/步骤数/回路数）不在论文里 | 该数字只出现在生成器输出的图例摘要或步骤编号 | 给生成器生成的非论文统计文本加 `data-evidence-ignore="true"`；论文数据不能用这个属性豁免 |

**唯一的真 FAIL 特征**：改口径后仍然失败，且能在渲染结果（截图 / 三视口 JS）里直接观察到。凡「只在校验脚本里失败、渲染上看不出问题」的，先假定是口径问题。

## 交付前校验：三层口径

校验分三层跑，**顺序不能乱**：先过 L1 通则（不通过就别往下跑，否则全是口径噪音），再查 L2 口径表（决定期望值怎么算），最后按需翻 L3 案例库（判断某个 FAIL 是真问题还是口径问题）。

### L1 校验通则（5 条，每轮必跑）

1. **先分流：真问题还是口径问题。** 实测 6 项 FAIL 里 4 项是口径问题（图内数字 ×3 + 中文长句 ×1）、2 项是真问题。**口径问题修校验表/正则，真问题修 HTML**——混着改会把页面越改越偏。
2. **期望值按生成逻辑现算，禁止凭记忆或照抄设计稿。** 期望值算错的代价远大于实测值算错：初版照抄设计稿写「20 个图形节点」而实际 STAGES 只有 19 个，白跑一轮。
3. **口径要贴「实际呈现形态」，不贴原文形态。** 正文中文化后英文原词根本不会出现。写表前先 `h.count(k)` 自测，只把命中 ≥1 的串放进表。
4. **三类信息必须分开校验**：① 正文字符串（查**重排后**的全文）② 图内信息（写入 `evidence.json` 的 `figure`/`table` 证据 `numbers`，页面注明 `Fig.N`，不在正文 `text` 组硬查）③ 渲染结果（三视口 JS）。混成一组必然假 FAIL。
5. **窗口按块边界切，不用固定字符窗口。** `<figure>…</figure>`、`class` 含 `contrib`/`limit` 的容器这类块级边界是唯一可靠判据；任何「N 字符内找某串」的写法都会因内容长度变化而假 FAIL。

### L2 逐项口径表（期望值怎么算）

| # | 检查项 | 期望值算法 | 高频假 FAIL | 处置 |
|---|---|---|---|---|
| 1 | `rect rx=9`（步骤节点） | = `step` 节点数 | — | 从 STAGES 现数 |
| 2 | `circle r=14`（编号圆） | = `step` 节点数 | — | 同上 |
| 3 | `polygon`（判断菱形） | = 菱形数 **+1**（图例里还有一个菱形图标） | 漏算图例 → 少 1 | 恒加 1 |
| 4 | `rect rx=8`（分支卡） | = 分支卡数 **×2**（外框 + 标题条）；无卡时 = 0 | 漏乘 2 | 恒乘 2 |
| 5 | `rect rx=23`（起止胶囊） | = 2（start + end） | — | 固定 2 |
| 6 | `marker-end`（箭头） | = 主干 + 回路数 + 2（图例）；**主干 = (序列节点数 − 1) − 接卡菱形数 + 分支卡总数**，其中**接卡菱形数 = levels 组数**（不是「有 levels 就记 1」）；只有 1 个菱形接卡时退化为 `(节点数−1)+(卡数−1)`；通式与实例见 L3「期望值必须按生成逻辑重算」的代码模板 | ① `levels` 按卡片数计入节点数 → 多算 → 假 FAIL ② **一篇有两组 levels 却按「一组」算** → 序列口径少 1 → `--steps` 假 FAIL ③ **两个菱形、只有一个接 levels** 时，公式把另一个菱形的手工分支卡完全漏掉 → 期望值偏小（本 skill 的 `verify_svg.py` 已按「下限」判，`marker−2 ≥ 主干` 即通过，故不会误报） | `levels` 整组只算 **1 个节点**，但**每组各算 1 个**；组数按 `height="100"` 的 rect 的 **y 去重**统计。混合结构（一个是 levels、一个是手绘虚线卡）时手动记账：**主干 = 链边数 + 各菱形入卡边数 + 各菱形合流边数** |
| 7 | SVG 之后是否出现步骤列表 | 不应存在 `<ol>/<li>` 形式的「步骤列表」 | **解释卡类名不止 `contrib`/`limit`**——实测 29 篇里有 `panel` / `panel why` / `why` / `why-grid` / `card-box` / `col-card` / `contrib-box` / `card contrib` 共 8 种，只认 `contrib`/`limit` 会把 3.5 的「可带走的五条结论」判成步骤列表（假 FAIL） | 三选一放行：① 祖先链 class 含 `contrib`/`limit`/`why`/`panel`/`card`/`col-card` 任一 ② 祖先链上有 `.two-col`（解释卡恒两栏对照）③ 所在节标题含「贡献/局限/结论/为什么/取舍/启示/对比/可带走/要打折」。三条都不中才判 FAIL，并打印首个 `<ol>` 的 offset 供人工复核 |
| 8 | `viewBox` 数量 | `len(re.findall(r'<svg[^>]*viewBox', svg)) == 1` | `<defs>` 里的 marker 也带 `viewBox="0 0 10 10"` → `svg.count('viewBox')` 假 FAIL | 用限定 `<svg` 的正则 |
| 9 | HTML 标签平衡 | void 集合须含 `path/circle/rect/line/polygon/polyline/use/stop/image` | SVG 标签未入 void 集合 → 误报未闭合 | 补全 void 集合 |
| 10 | path 坐标越界 | `H`→只取 x 比 VW；`V`→只取 y 比 VH；`M`/`L`→成对交替比对 | 所有数字统一按 x 比 VW，把 `M290 1680` 的 y=1680 误判越界 | 按命令语义解析 |
| 11 | 图例横向重叠 | 各图例项 `(x0, x0+text_w)` 排序后两两求交，必须为空 | 末尾统计文字压到「主流程方向」 | 摘要起点须 > 前一项右边界 |
| 12 | 关键数字命中（全形态） | 有 `evidence.json` 时由 `check_evidence.py` 逐 token 核对；数字形态含整数、百分比、1/2/3+ 位小数、负数、科学计数法、千分位。无台账时第 23 项失败（历史页面加 `--allow-no-evidence` 时回退旧三位小数口径并注明） | ① 校验串写 `>10%` 而 HTML 写 `&gt; 10%` ② 旧脚本的 `\d\.\d{3}` 漏掉整数/百分比/两位小数 ③ 日期、图表编号、DOI 被当数据 | 先还原转义、清洗日期/编号/DOI；数字必须命中全文或 evidence 显式 `numbers`；不要靠缩精度通过；不要用 `--allow-no-evidence` 规避新任务台账 |
| 13 | 术语回溯原文 | 先 `full_n = re.sub(r'-\s*\n\s*', '', full)` 再 `re.sub(r'\s+',' ',full_n)` | PDF 连字符断行（`mov-\ning`） | 归一化后匹配 |
| 14 | 中文长 token 溢出 | 只统计拉丁串 `[A-Za-z0-9][A-Za-z0-9./:_\-@+%,()\[\]]*`，阈值 60 | `re.findall(r'\S+')` 把整句中文当一个 token | 换拉丁字符集正则 |
| 15 | 「先图/表、后结论」 | 按 `<figure>…</figure>` 块边界，块内须 **`figure-img` 在前**、结论容器在后；结论容器 = `fig-explain` / `class="conclusion"` / `class="concl"` / `key-finding` **任一** | ① 固定 2600 字符窗口 ② 只认 `class="conclusion"` —— 实测某篇 21 张图全部用 `fig-explain` 表达结论，按旧判据会报 **21 个假 FAIL** | 块边界 + 容器类名白名单 |
| 16 | `@media` 断点数 | ≥ 1（skill 要求），按**本页真实断点**设 | 照抄别篇写 `>= 3` | 数本页实际断点 |
| 17 | 破图检测 | `Array.from(document.images).filter(im => !im.complete \|\| im.naturalWidth === 0)` | `HTMLCollection` 没有 `.forEach`；**`loading="lazy"` 会让未滚动到的图 `naturalWidth === 0` → 整页 20/21 张假破图** | 先 `Array.from`；**不要给 `figure-img` 加 `loading="lazy"`**（本地图 5 MB 级无必要），或检测前 `scrollTo(0, scrollHeight)` 等 500ms |
| 18 | 三视口溢出 | 文档级 `scrollWidth === clientWidth`；元素级向上查祖先链再判 | 装饰伪元素假溢出；`.table-wrap` / `.svg-wrap` 被误报 | 祖先链过滤 + 读 `getComputedStyle().overflowX` |
| 19 | 图号 chip 齐全 | 每张裁切**图**恰 1 个 `class="fig-label"`；表格用 `class="fig-label t"`。**期望值 = 图数，不含表** | 把表格 label 一并计数 → 编号「重复」（实测 17 图 + 4 表 = 21 个，Table 1–4 与 Fig.1–4 撞号） | 按 class 是否含 `t` 分组计数，图的期望值只数非 `t` 项 |
| 20 | 回路标签 vs 节点框 相交 | 只对**回路标签**做检测，命中数必须为 0 | **绿色回路标签 `GREEN['l'] = #1d6b3a` 与绿色节点副标题同色**（副标题用 `c['l']`），按 fill 筛会把节点副标题一起捞进来——实测 12 个里 4 个是假的，且它们本就在框内 `hit=1` 理所当然 | **按文本内容精确匹配回路标签清单**（`WANT = [...]`），不要只靠 fill 颜色 |
| 21 | 目录条目 ↔ 锚点 | 条目数 == `h2.sec-title` 数 + `h3.sub` 数（h2 复用父 section id 时不减）；每个 `href="#x"` 都要有 `getElementById(x)`；`id` 全局唯一 | ① h2 复用 `<section id="overview">` → 条目指向 section，数量仍对齐 ② 老篇目没有 `sec-title` 类名 → 用 `h2` 兜底再数 | 用 `querySelectorAll('.toc a')` 与 `[id]` 实查，不数 HTML 源码 |
| 22 | 锚点遮挡 | **分两种形态**：① 侧栏模式判 `nav.right ≤ 目标.left`（横向不压正文），跳转后 `目标.top` 实测 22（`scroll-margin-top:22px`）；② 横条模式判 `目标.top ≥ 吸顶条 height`（实测 58 ≥ 44） | ① 拿横条判据套侧栏：`top=22 < navH=258` 会误判「被遮挡」 ② **平滑滚动未结束就测**，`scroll-behavior:smooth` 下页面长 1.8 万 px，1.5 s 才稳定 | 先判形态（`nav.right <= 正文.left + 1` 即侧栏），再选判据；轮询 `scrollY` 连续 3 次不变（间隔 200 ms，上限 6 s）后才测 |
| 23 | claim → 证据台账 | 每个 `.conclusion` / `.fig-explain` 带 `data-claim`；页面 id 与 `evidence.json` claim 双向一致；claim 纯文本出现在对应元素；`text.quote` 在归一化原文；图/表 evidence 有编号与 observation；全页数字全形态可追溯；**无台账 = FAIL**（历史页面显式 `--allow-no-evidence` 才降级 WARN） | ① quote 跨行/连字符导致找不到 → 先归一化；② claim 写的是一句改写而页面是另一句 → 两处同步；③ 图表数字只在裁图里 → 补 figure/table `numbers`，不要塞进 text 组；④ 生成图例统计（节点数/步骤数）被当论文数字 → 给生成文本 `data-evidence-ignore="true"`；⑤ claim 含 `<sub>`/`<sup>` → 校验按 NFKC + 去空白比对，台账 claim 可写渲染后的 `LiFePO4` / `Å3` | 用 `check_evidence.py` 看首个错误；先修原文证据，再修页面/台账；不能删掉 evidence 来“通过” |
