# 静态校验与交付检查

> 本文件是 paper-reader 的按需参考；主流程见 `SKILL.md`。

### Step 5: Write and verify HTML

1. 按[交付与日志](#交付与日志)从最终配置确定交付目录，在其中编排 HTML、`figures/` 和 `evidence.json`。
   - **长页面主动分段写入**（≥6 万字符就该做，不要等截断才发现）：主文件 Write 到 3.3 结束，其余
     （3.4–04 + 页脚 + `<script>`）写 `_tail.html`，再用 Python `open(...).read()` 拼接：
     `cut = end[:end.rfind('</div>')].rstrip(); h2 = cut + '\n\n' + t`，拼接前 `assert end.endswith('</html>')`。
   - **写完立即注入页内目录**：通过任务入口运行 `--run inject_toc.py <html路径>`。使用三大区目录时加 `--h2-only`，见[页面导航](page-structure.md#页面导航)。
2. Verify file structure: ensure `<section>`, `<img>`, `<div>`, `<table>`, `<tr>`, `<td>`, `<body>`, `<html>`, `<head>`, `<style>` tags are balanced.
3. 按 [evidence.md](evidence.md) 人工核对核心数字、图表读数和计算口径，再核对页面是否正确呈现。全文搜索只用于查找正文原句。校验中文术语时使用页面实际写法，如「四分位」，或页面已经注明的英文原词。
4. 核对 `table-wrap`、至少一个 `@media` 断点、图号 chip 与图表解读，以及 3.4 是否先图/表、后结论。
5. 检查任务配置的 `required_ok`，再用预检选定的解释器和同一配置依次运行：
   ```text
   <选定的 Python> <check_env.py> --use-config <配置文件> [--session-id <会话 ID>] --run check_evidence.py <html> <paper_text.txt> <evidence.json>
   <选定的 Python> <check_env.py> --use-config <配置文件> [--session-id <会话 ID>] --run check_l2.py <html> <paper_text.txt>
   <选定的 Python> <check_env.py> --use-config <配置文件> [--session-id <会话 ID>] --run verify_svg.py <html> --steps <原文环节数>
   ```
   独立按原文逐项核对方法环节，再传入 SVG 的 `--steps`。需核实页面中的解释列表没有代替任何原文方法步骤，按 [SVG 规则](svg-rules.md#生成器--自检流程)完成对照。L2 与 SVG 专项共用结构、列表和坐标判据，任一必需校验失败时暂停交付。
   `evidence.json` 与 HTML 同目录，L2 默认自动读取。证据检查失败时暂停交付，按[证据失败处理](evidence.md#命令与失败处理)复核并重跑。交付前核对图片文件和 HTML 闭合。
6. 按下面的条件执行渲染校验，并在交付时汇报各项实际结果。

### 渲染校验

用 `--use-config <配置文件> --json` 查看最终配置。已启用且就绪时，任务入口使用选定的 Python 和浏览器，检查 1280、768、420 三个视口：
  ```text
  <选定的 Python> <check_env.py> --use-config <配置文件> [--session-id <会话 ID>] --run verify_render.py <html> --json
  ```

| 实际结果 | 判据 | 交付处理 |
|---|---|---|
| 配置关闭 | `render_disabled=true`；若仍请求运行，任务入口返回 3，浏览器不会启动 | 完成其余必需校验，报告「本次配置关闭渲染」 |
| 环境不可用 | 已启用但预检未就绪，或 Playwright、选定浏览器启动失败或连接中断。运行时报告环境错误并返回 2 | 完成其余必需校验，报告实际缺项或启动错误，以及未完成的渲染检查 |
| 页面校验失败 | 浏览器能够执行检查，但页面加载失败，或发现布局、破图、目录等页面问题，返回 1 | 暂停交付，修正页面后使用同一配置复测 |
| 通过 | 三视口均通过，返回 0 | 报告实际验证结果 |

命令参数或任务核对错误也可能返回 2，按错误提示处理。确需更改渲染配置时，按[预检与配置来源](host-adapters.md#预检与配置来源)处理。

脚本检查页级和元素级横向溢出、破图、目录首屏可见性及锚点遮挡。常用排查项：

   - 页级判定：`document.documentElement.scrollWidth === clientWidth`；元素级再遍历 `body *` 找越界。
   - **溢出过滤必须向上遍历祖先链**：`.table-wrap{overflow-x:auto}` + `table{min-width:520px}` 是
     **有意的**横向滚动设计，只看元素自身 class 会把表内上百个元素误报为越界。用
     `for (let p = el; p && p !== document.body; p = p.parentElement)` 判 `table-wrap` / `svg-wrap` / `toc ol`。
   - 破图：`Array.from(document.images).filter(im => !im.complete || im.naturalWidth === 0)`（`HTMLCollection` 无 `.forEach`）。
   - 响应式校验顺带量 SVG：宽高比应恒定（实测 900×1616 / 692×1243 / 356×639，比值恒 1.796）。
   - **`overflow-wrap:anywhere` 会把长 token 断出孤立单字符**：DOI `10.1038/s41467-023-38458-w`
     在 151px 的 meta 单元格里断成 `…38458-` + `w`。给该类值单加 `.v.long{font-size:12px; letter-spacing:-.15px}`
     即可单行容纳（实测 1280px 下 `lines=1`）。判定法：用 `document.createRange()` 取 `getClientRects().length`。
   - **裁剪截图必须同时给 `fullPage: true`**：`clip` 的 y 超出视口时，只写
     `page.screenshot({ clip })` 会抛 `Clipped area is either empty or outside the resulting image`。
     正确写法 `page.screenshot({ fullPage: true, clip: {...} })`；SVG 那类大块元素则直接用
     `(await page.$('.svg-figure')).screenshot({ path })` 元素级截图，最稳。
   - **长值单元格断出孤立单字符的通用修法：`grid-column: span 2`**，比一味缩字号更稳。
     实测 DOI `10.1016/j.apenergy.2024.124077` 在 178px 单元格里断成 `…12407` + `7`；
     加 `.meta-cell.wide{grid-column:span 2;}` 后单行容纳。**务必在 ≤360px 断点回落
     `grid-column:auto`**，否则极窄屏下 grid 塌成单列时 span 2 会造出隐式列而横向溢出。
     同类问题（中文标签词组被拆成半截，如「特征/迁移」）用同一招解决。
**目录与锚点**：`verify_render.py` 会逐条验证 `.toc a` 的 `href` 目标存在，并实际点击每个条目，等 `scrollY` 连续 3 次不变后按形态判定：
   - 桌面侧栏（`nav.right <= 正文 left`）：目标横向不压正文，标题用 `scroll-margin-top:22px`；
   - 窄屏横条：目标顶部 `>= 吸顶条底部`，标题用 `scroll-margin-top:58px`。
   L2 检查源 HTML，渲染检查实际 DOM。两者按[页面导航](page-structure.md#页面导航)约定的模式核对同一组标题、链接顺序与唯一锚点。

### 交付与日志

1. 读取与开工摘要相同的最终任务配置（`--use-config <配置文件> --json`）。在 `placeholders.OUTPUT_DIR` 下建立 `可视摘要_<短主题>_<第一作者><年份>/`，存放一个 HTML、`figures/` 和 `evidence.json`。HTML 中用相对路径引用图片。工作区仅在预检选它为交付根目录时使用。目标位置写入失败时报告该路径和错误。
2. 所有适用校验完成后，用宿主支持的方式展示交付物；也可提供实际绝对路径和打开说明。报告校验结果与渲染跳过原因。
3. 仅当最终配置的 `write_log=true` 时，在 `placeholders.MEMORY_DIR` 下追加 `YYYY-MM-DD.md`，记录论文、交付位置及校验结果。配置了目录但开关为关闭时，跳过日志写入。跨项目偏好仅在用户明确授权写入时存入同一目录的 `MEMORY.md`。
4. 本次抽取文本 `paper_text.txt`、中间裁图和截图放在任务专属临时目录。交付成功且适用校验通过后，只清理该任务专属目录。校验或交付失败、用户要求排查、目录内还有交付物或日志、或清理遇到错误时，保留并报告路径。源 PDF 和备份也须保留。可复用经验按[维护说明](maintenance.md)回流。

## 假 FAIL 判据总表（跨步骤通用）

按报错对应的检查项查表。只有能复现误报并核对具体判据时，才修正该项检查。涉及原句、数据、台账或派生值的问题按[证据失败处理](evidence.md#命令与失败处理)，截图和渲染结果只用于判断页面呈现。

| # | 现象 | 根因 | 判据（确认是假 FAIL 的最短路径） | 处置 |
|---|---|---|---|---|
| 1 | 合法解释列表被当成流程步骤 | 旧版使用固定字符窗口 | 查看列表所在容器和小节 | 运行 L2 与 SVG 专项的共享检查，见第 7 项 |
| 2 | SVG 坐标越界 | 旧版两条入口对坐标格式的支持不同 | 对照根 `viewBox` 与报错元素 | 见 L2 第 8、10 项 |
| 3 | `viewBox` 读到箭头图标尺寸 | 旧版把 `<marker>` 的内部画布当成方法图画布 | 检查 `.svg-figure` 本身的 `viewBox` | 见 L2 第 8 项 |
| 4 | 标签未闭合 | SVG 标签未进 void 集合 | 报错标签名是 `path/circle/rect/line/...` | 补 void 集合，不改页面 |
| 5 | 图内读数未在正文命中 | 数值只在原图内 | 对照裁图核对图号与读数 | 按 [图表证据规则](evidence.md#数字覆盖口径)登记 |
| 6 | 长 token 溢出 | `re.findall(r'\S+')` 把整句中文当一个 token | 命中的「token」是中文长句 | 换拉丁字符集正则，阈值 60 |
| 7 | 术语未命中（中文化） | 页面已中文化，英文原词不存在 | `html.count('quartile') == 0` 但页面有「四分位」 | HTML 补注英文原词：`四分位（quartile）` |
| 8 | 术语未命中（断行） | PDF 连字符换行把词切开 | 在全文里搜 `mov-` 能搜到 `mov-\ning` | 先 `re.sub(r'-\s*\n\s*','',full)` 再比 |
| 9 | 文本匹配报转义差异 | HTML 源码写 `&gt;`，可见文本是 `>` | 对比解码后的可见文本 | 按可见文本核对，数字仍走[证据台账](evidence.md) |
| 10 | 「先图后结论」未命中 | 固定 2600 字符窗口太窄 | 查看同一个 `<figure>` 中的图和结论顺序 | 见 L2 第 15 项 |
| 11 | 裁切报 TRUNCATED（装饰线） | `get_drawings()` 把页面装饰线算进内容 bbox | 该 drawing 满足 `h<1.2 且 w>300`（或反向） | `is_rule()` 剔除 |
| 12 | 裁切报 TRUNCATED（白底板） | 与版心等宽的白色矩形被计入 bbox | 该 rect `fill=(1,1,1)` 且面积 > 4000 pt² | `is_bg()` 剔除 |
| 13 | 正文污染 > 0 | 题注本身满足「≥3 行 + 行宽 >180pt」 | 命中块落在**图像块下方题注区** | 该区命中忽略；只有上方/邻栏才是真污染 |
| 14 | 裁切报 TRUNCATED（默认框窄） | 默认 `[46,548]` 对部分版式偏窄 | 内容右边界落在 548–565 之间 | 开 `--auto-x`，或显式 `--x0 36 --x1 564` |
| 15 | 元素级溢出 | 装饰伪元素（`::after` 负偏移）或 `table-wrap` 被误标 | 文档级 `scrollWidth === clientWidth` 已成立 | 向上查祖先链 + 读 `getComputedStyle().overflowX` |
| 16 | 单元格断出孤立单字符 | `overflow-wrap:anywhere` 在固定宽格子里硬断 | `Range.getClientRects().length > 1` | `.v.long{}` 缩字号，或 `grid-column:span 2`（≤360px 断点须回落 `auto`） |
| 17 | 「内容重复」 | Chromium 单元素截图上限约 16384px，超长元素拼接错乱 | 用 `scrollTo` + 视口截图复查同一段，内容只出现一次 | 判为截图伪影，**不要删内容** |
| 18 | 校验脚本报「节点数与原文环节数不符」 | 脚本内置了**另一篇论文**的期望值或节点表 | 打印出来的节点标题与本文毫不相干（出现别篇的 N/P 比、ARC 测试、别的电池型号） | 期望值必须自解析；用 `--steps N` 显式传本篇环节数。**发现脚本里有他篇内容，先修脚本再判页面** |
| 19 | 「先图后结论」每张图都 FAIL | 旧判据只识别一种结论写法 | 对照[结论容器规则](evidence.md#页面标记)检查标记 | 见 L2 第 15 项 |
| 20 | 图号 chip 报「重复编号」 | 把表格的 `fig-label t` 与图的 `fig-label` 混在一起计数 | 重复项恰好是 Table 1–4 对应的 1–4 | 按 class 含 `t` 分组，图的期望值不含表格 |
| 21 | 标题 / 脚注日期逐词比对失败（双栏 PDF） | 双栏重排时插入的 `[R]`/`[W]` 栏目标记正好落在标题与脚注中间，把整句切断 | 打印原文命中的相邻片段，能看到 `…Lithium-Ion Batteries [W] Under Arbitrary…`，或日期被拆成「14 / December / 2022」一行一个词 | 比对前先 `T = re.sub(r'\[[RW]\]\s*', '', full)` 再 `re.sub(r'\s+', ' ', T)`；标题 3 行、日期 8 行都能一次命中 |
| 22 | 矢量表格读数未在正文命中 | PDF 表格由矢量轮廓或图像构成 | 对照表格裁图逐格核对 | 按 [图表证据规则](evidence.md#数字覆盖口径)登记 |
| 23 | 计算结果未在原文命中 | 作者只报告输入数据 | 核对输入、样本、公式和单位 | 见 [计算证据](evidence.md#计算证据) |
| 24 | 数字改写后无法核对 | 直接把论文报告的 `1.731` 写成 `1.73` | 比对页面与原始证据 | 恢复作者报告精度。计算值按 [计算证据](evidence.md#计算证据)记录舍入 |
| 25 | 全页截图看起来「整页重复了一遍」 | Chromium 全页截图在超过约 **16384 px**（GPU 最大纹理边长）时拼接失败，超出部分被顶部内容回填，看起来像页面被复制 | `grep -c 'class="masthead"'` 结果是 **1**，但 fullPage 截图里出现两次报头 | **不要用 fullPage 截图判断结构重复**：先查 DOM 计数，再用 `element.scrollTop`/`scrollIntoView` + 视口截图核实底部；需要长图时按 14000 px 分段截再拼 |
| 26 | 三视口报出几十到几百个「元素越界」 | 越界元素全在 `.table-wrap` / `.svg-wrap` 里——这两个容器是**刻意做的横向滚动器**（`overflow-x:auto`），子元素超出视口是设计行为 | ① 报错元素祖先链含 `.table-wrap` 或 `.svg-wrap`；② 文档级 `document.documentElement.scrollWidth === window.innerWidth` 已成立 | 越界判定先 `el.closest('.table-wrap,.svg-wrap')` 过滤，再看真实越界数；**表格/流程图需横向滚动本身不算缺陷** |
| 27 | 裁出来的「Fig. N」里全是英文正文 | 旧裁图脚本的页码参数是 **0-based**，按 1-based 传参会整体错位一页（第 29 篇 Fig.1 被裁成 page 3 的正文 + Table 1/2） | 裁完先读取裁切图：看到的若是正文/表格而非图，立刻怀疑页码偏移 | 页码统一 1-based 且**每张裁完必须目视**；定位用 `get_text('blocks')` 找 `Fig. N.` 题注 bbox，取题注上方整块为图区，别凭记忆填坐标 |
| 28 | 「目录条目链接失效」 | 旧脚本只认标题本身的锚点 | 目标是对应大区标题所在的 `<section id>` | 接受[页面导航](page-structure.md#页面导航)约定的 section 锚点，并核对顺序与唯一性 |
| 29 | 三视口「元素越界」多出几条，且都在目录里 | `.toc ol` 是**刻意做的横向滚动器**（`overflow-x:auto`），条目 `flex:0 0 auto` 必然超出容器 | 报错元素祖先链含 `.toc ol` | 越界过滤清单从 `.table-wrap,.svg-wrap` 扩到 `.table-wrap,.svg-wrap,.toc ol`（第 26 条的延伸） |
| 30 | 目录条目是空白/只有编号 | `<h2 class="sec-title">` 的内容全在 `<span class="num">` 与 `<small>` 里，剥标签后为空 | 该 `<li>` 的 `title` 为空、`a.textContent` 只剩 `1` | 条目文本为空时回退：取 `title`，再空则用「第 N 节」；**注入后必须打印条目清单人工过一眼** |
| 31 | 解释卡列表与流程列表混在一起 | 旧版只读首个列表或按附近类名放行 | 查看共享检查报告的列表序号与所在小节 | 每个违规列表单独修复，见 L2 第 7 项 |
| 32 | 吸顶测试 `stickyTop=65`（768）/`212`（420），1280 却是 0 | 测试写死滚 800px，而目录的真实文档位置更靠下（旧版注入在 masthead 之后时必现；masthead 在窄屏被撑到 818–968px） | 打印 `nav.getBoundingClientRect().top + scrollY` 与当前 `scrollY` 比大小 | 滚到 `navDocY + 900` 再测，**不要写死像素值**；并顺手确认目录不在 masthead 之后（硬边界 5） |
| 33 | 点目录条目后 `top` 仍是一万多，像没生效 | 上一步 `scrollTo(0,0)` 的 smooth 动画还没停，紧接着 `a.click()` 被这次滚动吞掉 | 打印点击前后的 `scrollY`；若点击后 `scrollY` 基本没变即为被吞 | **每次 `scrollTo` 后都要等 `scrollY` 连续 3 次不变再点**（第 26 条的因果链上游） |
| 34 | 标签平衡报「多余 `</body>`」+ 未闭合 `<script>` / `<targets>` | JS 里的 `i<targets.length` 被朴素标签正则当成 `<targets>` 开标签；浏览器把 `<script>` 内容当原始文本，本来就不该参与标签配平 | 报错标签名是 JS 变量名（不是 HTML 标签） | 配平前先 `re.sub(r'(<script\b[^>]*>).*?(</script>)', r'\1\2', h, flags=re.S)`，`<style>` 同理；或把 JS 里的 `<` 写成 `&lt;` 之外的形式 |
| 35 | 证据台账报一堆 `77` / `4C` 之类生成数字未命中 | 图例或 SVG 的自动统计（节点数/步骤数/回路数）不在论文里 | 该数字只出现在生成器输出的图例摘要或步骤编号 | 给生成器生成的非论文统计文本加 `data-evidence-ignore="true"`；论文数据不能用这个属性豁免 |

## 交付前校验：三层口径

校验分三层跑，**顺序不能乱**：先过 L1 通则（不通过就别往下跑，否则全是口径噪音），再查 L2 口径表（决定期望值怎么算），最后按需翻 L3 案例库（判断某个 FAIL 是真问题还是口径问题）。

### L1 校验通则（5 条，每轮必跑）

1. **按失败的检查项核对。** 用该项原始输入和明确要求复现问题。渲染异常依据页面实测，证据异常依据原始来源和台账。
2. **期望值按生成逻辑现算，禁止凭记忆或照抄设计稿。** 期望值算错的代价远大于实测值算错：初版照抄设计稿写「20 个图形节点」而实际 STAGES 只有 19 个，白跑一轮。
3. **口径要贴「实际呈现形态」，不贴原文形态。** 正文中文化后英文原词根本不会出现。写表前先 `h.count(k)` 自测，只把命中 ≥1 的串放进表。
4. **正文、图表、外部元数据和派生量按[证据规则](evidence.md)分别核对。**
5. **窗口按块边界切，不用固定字符窗口。** `<figure>…</figure>`、`class` 含 `contrib`/`limit` 的容器这类块级边界是唯一可靠判据；任何「N 字符内找某串」的写法都会因内容长度变化而假 FAIL。

### L2 逐项口径表（期望值怎么算）

| # | 检查项 | 期望值算法 | 高频假 FAIL | 处置 |
|---|---|---|---|---|
| 1 | `rect rx=9`（步骤节点） | = `step` 节点数 | — | 从 STAGES 现数 |
| 2 | `circle r=14`（编号圆） | = `step` 节点数 | — | 同上 |
| 3 | `polygon`（判断菱形） | = 实际判断节点 + 实际图例图标。线性流程可两项都为 0 | 将图例数固定为 1 | 按图例区实扫 |
| 4 | `rect rx=8`（分支卡） | = 分支卡数 **×2**（外框 + 标题条）；无卡时 = 0 | 漏乘 2 | 恒乘 2 |
| 5 | `rect rx=23`（起止胶囊） | = 2（start + end） | — | 固定 2 |
| 6 | `marker-end`（箭头） | 扣除实际图例箭头后，流程箭头至少达到主干所需。生成器的主干箭头数 = 序列节点数 − 1 − `levels` 组数 + 分支卡总数 | 将图例数固定为 2，或把每张卡都算成序列节点 | 每个 `levels` 组计 1 个序列节点。回路和手工分支的起止与条件仍须逐条核对原文 |
| 7 | 方法步骤列表 | 与 SVG 专项共用 [方法列表判据](svg-rules.md#解释列表与流程步骤)。逐项检查方法小节及图后列表 | 首个合法列表掩盖后续列表，或相邻卡片的类名误作当前列表祖先 | 保留有对应说明的解释列表。用列表代替原文步骤或无法确认用途时暂停交付 |
| 8 | 方法 SVG 及根 `viewBox` | 恰好一个 `.svg-figure`，从该元素读取四个数值且宽、高为正 | 把 `<marker>` 的内部画布计入 | 根画布可用小数和非零原点 |
| 9 | HTML 标签平衡 | void 集合须含 `path/circle/rect/line/polygon/polyline/use/stop/image` | SVG 标签未入 void 集合 → 误报未闭合 | 补全 void 集合 |
| 10 | SVG 坐标越界 | 共用根画布、基本图形及路径顶点的坐标检查。`H` 对 x、`V` 对 y、`M`/`L` 成对核对，支持逗号和相对命令 | 把 marker 定义内的局部坐标当成页面坐标 | 用报错图形定位越界点 |
| 11 | 图例横向重叠 | 各图例项 `(x0, x0+text_w)` 排序后两两求交，必须为空 | 末尾统计文字压到「主流程方向」 | 摘要起点须 > 前一项右边界 |
| 12 | 关键数字命中（全形态） | 有台账时，按 [数字与图表证据规则](evidence.md#数字覆盖口径)逐 token 核对 | HTML 转义、版式编号或日期可能误报 | 核对转义和证据，按证据实际呈现值修正 |
| 13 | 术语回溯原文 | 先 `full_n = re.sub(r'-\s*\n\s*', '', full)` 再 `re.sub(r'\s+',' ',full_n)` | PDF 连字符断行（`mov-\ning`） | 归一化后匹配 |
| 14 | 中文长 token 溢出 | 只统计拉丁串 `[A-Za-z0-9][A-Za-z0-9./:_\-@+%,()\[\]]*`，阈值 60 | `re.findall(r'\S+')` 把整句中文当一个 token | 换拉丁字符集正则 |
| 15 | 「先图/表、后结论」 | 在同一 `<figure>` 中核对 `.figure-img` 在[结论容器](evidence.md#页面标记)之前 | 固定长度窗口或只识别一种结论类名 | 以块边界和实际元素顺序为准，结论标记由第 23 项检查 |
| 16 | `@media` 断点数 | ≥ 1（skill 要求），按**本页真实断点**设 | 照抄别篇写 `>= 3` | 数本页实际断点 |
| 17 | 破图检测 | `Array.from(document.images).filter(im => !im.complete \|\| im.naturalWidth === 0)` | `HTMLCollection` 没有 `.forEach`；**`loading="lazy"` 会让未滚动到的图 `naturalWidth === 0` → 整页 20/21 张假破图** | 先 `Array.from`；**不要给 `figure-img` 加 `loading="lazy"`**（本地图 5 MB 级无必要），或检测前 `scrollTo(0, scrollHeight)` 等 500ms |
| 18 | 三视口溢出 | 文档级 `scrollWidth === clientWidth`；元素级向上查祖先链再判 | 装饰伪元素假溢出；`.table-wrap` / `.svg-wrap` 被误报 | 祖先链过滤 + 读 `getComputedStyle().overflowX` |
| 19 | 图号 chip 齐全 | 每张裁切**图**恰 1 个 `class="fig-label"`；表格用 `class="fig-label t"`。**期望值 = 图数，不含表** | 把表格 label 一并计数 → 编号「重复」（实测 17 图 + 4 表 = 21 个，Table 1–4 与 Fig.1–4 撞号） | 按 class 是否含 `t` 分组计数，图的期望值只数非 `t` 项 |
| 20 | 回路标签 vs 节点框 相交 | 回路标签压盖数为 0。只含主干箭头且未发现回路标签时通过 | **绿色回路标签 `GREEN['l'] = #1d6b3a` 与绿色节点副标题同色**（副标题用 `c['l']`），按 fill 筛会把节点副标题一起捞进来——实测 12 个里 4 个是假的，且它们本就在框内 `hit=1` 理所当然 | **按文本内容精确匹配回路标签清单**（`WANT = [...]`），不要只靠 fill 颜色 |
| 21 | 目录模式、条目与锚点 | 按[目录模式](page-structure.md#页面导航)比较选定标题、链接顺序及唯一目标。L2 检查源 HTML，渲染检查实际 DOM | 三大区目录漏写模式标记会按完整目录检查 | 通过任务入口重新注入所需模式 |
| 22 | 锚点遮挡 | **分两种形态**：① 侧栏模式判 `nav.right ≤ 目标.left`（横向不压正文），跳转后 `目标.top` 实测 22（`scroll-margin-top:22px`）；② 横条模式判 `目标.top ≥ 吸顶条 height`（实测 58 ≥ 44） | ① 拿横条判据套侧栏：`top=22 < navH=258` 会误判「被遮挡」 ② **平滑滚动未结束就测**，`scroll-behavior:smooth` 下页面长 1.8 万 px，1.5 s 才稳定 | 先判形态（`nav.right <= 正文.left + 1` 即侧栏），再选判据；轮询 `scrollY` 连续 3 次不变（间隔 200 ms，上限 6 s）后才测 |
| 23 | claim → 证据台账 | 校验页面 claim、台账及包含的计算证据 | 引文断行、文字不同步或只核对了图表转录 | 用 `check_evidence.py` 定位错误，按 [证据台账规则](evidence.md)修正 |
