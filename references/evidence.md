# 证据台账与数值追溯

> 本文件是 paper-reader 的按需参考；主流程见 `SKILL.md`。

## 为什么需要台账

页面本身不展示原文章节/图号位置，读者无法从版面上判断每个结论从哪里来。
`evidence.json` 是放在交付目录里的**内部审计文件**：逐条记录页面 claim 的来源，
并让 `check_evidence.py` 能自动检查“claim 是否真有原文依据、数字是否能追溯”。

它不是给读者浏览的，也不是新的页面章节；**不要**把台账内容铺进 HTML，也不要
把无法验证的猜测写进台账来“通过校验”。

## 放置与生成时机

1. Step 2 做内容分析时同步建立台账。台账放在输出目录；抽取全文文本（`paper_text.txt`）放在本次任务专属 `<TMP>` 子目录，**不进入交付目录**：

   ```
   可视摘要_<主题>_<作者年份>/
     evidence.json
     可视摘要_...html
     figures/
   ```

   `check_evidence.py` 的第二个参数传入全文文本的实际路径（任务临时目录中的 `paper_text.txt`），不是交付目录。

2. 台账中的 `claim` 写**页面实际呈现的 claim 句式**；`evidence[].quote` 写**原文原句**
   （不是改写）。先有原文/裁图证据，再写页面和台账，不能反过来用台账给页面补理由。
3. Step 5 写完 HTML 后，给承载 claim 的元素加 `data-claim`（见下），再跑
   `check_evidence.py`；`check_l2.py` 会自动读取同目录的 `evidence.json`。
   新任务没有台账时，`check_l2.py` 第 23 项直接 FAIL；只有核对历史旧页面才显式加
   `--allow-no-evidence`。

## 页面标记

每个 claim 由 `data-claim` 指向台账 id，多个 id 用空格或逗号分隔：

```html
<div class="conclusion" data-claim="C01">在 85 mAh 的 LFP–LTO 电池上，... 误差 &lt;2.7%。</div>

<figure>
  <img class="figure-img" src="figures/fig2.png" alt="...">
  <div class="fig-explain" data-claim="C04">支撑的结论：...</div>
</figure>
```

硬性要求：

- 所有 `.conclusion` 与 `.fig-explain` 必须带 `data-claim`；它们是本 skill 的 claim 容器。
- claim 正文（HTML 去标签、NFKC 归一化、去掉空白后）必须能在该 `data-claim` 元素里找到；
  `<sub>`/`<sup>` 的内容参与匹配，因此台账可写渲染后的 `LiFePO4` / `Å3`。不能只写在
  `<title>`、`alt`、注释或页脚里。
- 页面出现的每个 `data-claim` id 都必须有台账条目；台账中的每个 claim 也都要在页面出现。
- 如果一段关键结论只写在普通 `<p>` 里而不在 `.conclusion` / `.fig-explain` 中，
  要么把它移入 claim 容器，要么补 `data-claim` 并写台账。

## Schema

```json
{
  "schema": 1,
  "paper": {
    "title": "paper title",
    "doi": "10.xxxx/xxxxx"
  },
  "claims": [
    {
      "id": "C01",
      "section": "3.4",
      "claim": "页面上的原句（去掉 HTML 标签后的纯文本）",
      "evidence": [
        {
          "type": "text",
          "location": "Results, p.5",
          "quote": "原文中的一段原句，空格/换行归一化后必须能在全文文本里找到"
        },
        {
          "type": "figure",
          "location": "Fig. 4a",
          "observation": "裁切图里读到的面板内容与数字",
          "numbers": ["41.528", "45.681"]
        },
        {
          "type": "table",
          "location": "Table 2",
          "observation": "逐格核对后的表内结果",
          "numbers": ["96.3%"]
        },
        {
          "type": "metadata",
          "location": "影响因子",
          "source": "https://...",
          "quote": "IF 11.8（2025 JCR）",
          "numbers": ["11.8"]
        }
      ]
    }
  ]
}
```

字段规则：

- `schema` 固定为 `1`；`claims` 非空；`id` 唯一且只能出现一次。
- 每个 claim 至少有一条 evidence；定性结论也要有 `text` 证据，不能留空。
- `text`：`quote` 必须能在抽取全文中归一化匹配（连字符断行、空白、`[R]/[W]` 标记已处理）。
- `figure` / `table`：`location` 必须写明 Fig./图 或 Table/表编号，`observation` 为必填；
  只在图/表里出现、正文纯文本没有的数字，必须列进 `numbers`。不要用 text 组掩盖图内信息。
- `metadata`：用于 IF、JCR 年度、排名等原本来自期刊官网/数据库的数值；`source` 必填。
  它只解决“页面数字来自哪里”，不取消 IF 的 ≥3 源交叉核验规则。
- `numbers` 可写字符串或数字，校验器会从中提取数值 token；不要写没有数字的条目。
- 如果原文有精确值但页面想做四舍五入，保持原文精度；否则台账里无法用原值对应。

## 数字覆盖口径

`check_evidence.py` 默认检查页面**所有可见文本**中的数字，而不是只查三位小数：

- 覆盖整数、百分比、一位/两位/多位小数、负数（含 Unicode 负号）、科学计数法、千分位。
- 数字必须命中「抽取全文的数字 token」或台账显式声明的 `numbers` / metadata `quote`。
- 数字扫描忽略的版式元素：`head/style/script/nav/footer`、h1–h6 标题、目录、上下标；
  清洗时另外忽略日期、DOI/URL、`Fig. N`、`Table N`、`Eq. N`、`§ N`、参考文献角标、
  以及 `LiFePO4` 这类标识符里的数字。注意：上下标仅在数字扫描时跳过；claim 文字匹配时
  会保留它们并做 NFKC 归一化。
- 自动生成的图例统计文字可加 `data-evidence-ignore="true"`（仅用于节点数/步骤数这类
  **非论文数据**的生成文案，不能用来豁免论文数字；也不得加在 `.conclusion` /
  `.fig-explain` 或其祖先容器上——这些容器的 claim 检查不会被它豁免）。
- 如果页面数字只存在于 SVG 流程图节点里，也要在台账中能找到依据（文字证据或图/表
  evidence）；图例统计除外。

数字扫描只保证“可追溯/已声明”，不证明论文数字正确。图/表数字仍须在 Step 2 逐格核对
裁切图；`numbers` 是审计线索，不是免检令牌。

## 命令与失败处理

```bash
python scripts/check_evidence.py <html> <paper_text.txt> <evidence.json>
python scripts/check_evidence.py <html> <paper_text.txt> <evidence.json> --json
# 只查 claim/台账、不扫全页数字：
python scripts/check_evidence.py <html> <paper_text.txt> <evidence.json> --no-page-numbers
```

`check_l2.py` 会默认读取 HTML 同目录的 `evidence.json`，也可显式传
`--evidence=<path>`；第 12 项（全形态数字）或第 23 项（claim 台账）任一失败即退出 1。

失败时按顺序处理：

1. **quote 找不到**：先用 `re.sub(r'-\s*\n\s*', '', full)` 归一化后再找；仍找不到就换一个
   稳定的原句片段。不要改校验器来放行。
2. **claim 不在 data-claim 元素里**：页面改回 claim 容器，或修正台账里的 `claim` 为页面
   纯文本；不要只改其中一边。
3. **数字没有依据**：优先删掉派生量或改成原文原值并列；图/表确实有该数字时补对应
   `figure`/`table` evidence 的 `numbers`，但必须已看图核对。
4. **claim 找不到证据**：把页面结论降级为“作者声称/尚待验证”，或删掉该 claim；不能补
   一个原文没有的引用。
5. **`.conclusion` / `.fig-explain` 没有 data-claim**：补齐标记与台账，不把 claim 藏在
   普通段落里规避检查。
