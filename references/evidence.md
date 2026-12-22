# 证据台账与数值追溯

> 本文件是 paper-reader 的按需参考；主流程见 `SKILL.md`。

## 为什么需要台账

页面本身不展示原文章节/图号位置，读者无法从版面上判断每个结论从哪里来。
`evidence.json` 是放在交付目录里的**内部审计文件**：逐条记录页面 claim 的来源，
并让 `check_evidence.py` 自动检查引文是否存在、数字是否有对应证据、计算能否复核。证据是否支持结论的表述和口径还须人工审读。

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

   正文证据使用按[正文抽取](cropping.md#正文抽取)从原 PDF 取得的 `paper_text.txt`。MinerU 产物可以辅助定位；图表证据回原 PDF 或裁图核对。

2. 台账中的 `claim` 写**页面实际呈现的 claim 句式**；`evidence[].quote` 写**原文原句**
   （不是改写）。先有原文/裁图证据，再写页面和台账，不能反过来用台账给页面补理由。
3. Step 5 写完 HTML 后，给承载 claim 的元素加 `data-claim`（见下），再按[交付校验流程](validation.md)执行 L2。

## 页面标记

每个 claim 由 `data-claim` 指向台账 id，多个 id 用空格或逗号分隔：

```html
<div class="conclusion" data-claim="C01">在 85 mAh 的 LFP–LTO 电池上，... 误差 &lt;2.7%。</div>

<figure>
  <img class="figure-img" src="figures/fig2.png" alt="...">
  <p>图表展示：...</p>
  <div class="fig-explain" data-claim="C04">支撑的结论：...</div>
</figure>
```

硬性要求：

- 结论容器包括 `.conclusion`、`.fig-explain` 及兼容已有页面的 `.concl`、`.key-finding`。四种容器在证据校验和 L2 图文顺序校验中共用同一组类名，都必须有自己的 `data-claim`。标记写在承载结论的文本元素上。
- claim 正文（HTML 去标签、NFKC 归一化、去掉空白后）必须能在该 `data-claim` 元素里找到；
  `<sub>`/`<sup>` 的内容参与匹配，因此台账可写渲染后的 `LiFePO4` / `Å3`。不能只写在
  `<title>`、`alt`、注释或页脚里。
- 页面出现的每个 `data-claim` id 都必须有台账条目；台账中的每个 claim 也都要在页面出现。
- 普通段落或 KPI 卡中的关键结论、数据断言也要标记 `data-claim` 并写台账。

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
- `text`：`quote` 写出支持该 claim 的原句或连续原文片段，并用 `location` 定位。校验器先在抽取全文中归一化核对原句，再用该原句中的数字核对 claim。全文其他位置出现相同数字不能给该 claim 作证。旧台账可保留 `text.numbers`，其中的每个数字都必须出现在同一条 `quote` 内。
- `figure` / `table`：`location` 必须写明 Fig./图 或 Table/表编号，`observation` 为必填；
  只在图/表里出现、正文纯文本没有的数字，必须列进 `numbers`。不要用 text 组掩盖图内信息。
- `metadata`：用于 IF、JCR 年度、排名等原本来自期刊官网/数据库的数值；`source` 必填。
  它只解决“页面数字来自哪里”，不取消 IF 的 ≥3 源交叉核验规则。
- `numbers` 可写字符串或数字，校验器会从中提取数值 token；不要写没有数字的条目。
- `calculation`：用于据已核对正文、图或表数据计算的结果。格式及运算见下节。

## 计算证据

可以用已核对的数据计算合计、均值、差值、比值、占比及相对变化。在含结果的同一条可见 claim 中写明「据原文数据计算」，并把该标注写进台账的 `claim` 文本。台账在同一条 claim 下写明输入、出处、公式、结果单位、样本或条件以及分母或基线的含义。单位或统计范围无法统一时，保留原值及其口径。

例：页面写「据原文数据计算，两组测试的平均误差为 2.15 mAh」。该 claim 的第 1 条证据引用含 `1.8` 的原句，第 2 条证据记录 Table 2 中已逐格核对的 `2.5`。添加以下证据：

```json
{
  "type": "calculation",
  "operation": "mean",
  "inputs": [{"value": "1.8", "evidence": 1}, {"value": "2.5", "evidence": 2}],
  "result": "2.15",
  "unit": "mAh",
  "basis": "同一测试条件下两组的误差，一组一票，分母为组数"
}
```

- `evidence` 是本 claim 的证据序号，从 1 起算。正文输入须在对应 `quote` 内，图表输入须在对应 `numbers` 内。输入和结果都用数字字符串，百分数保留 `%`，计算按其显示值取量级。
- `sum` 求和，`mean` 以输入个数为分母求均值。`difference` 为首项减次项，`ratio` 为首项除以次项，`percentage` 为首项除以次项再乘 100，`percent_change` 为（首项减基线）除以基线再乘 100。后四种运算须提供两个输入，除法的次项须非零。比值用无百分号的数值，如 `4 ÷ 2 = 2`。占比、相对变化及百分数合计或均值使用百分比单位（如 `%`），结果以 `%` 结尾。两个百分数的差用「百分点」作单位，数值不加 `%`。同一次计算的输入须采用统一量级，避免把百分数与小数直接混算。
- 结果要在同一条页面 claim 中出现。需要舍入时填 `places`（0–12），按四舍五入处理，正负数的中点均远离零。省略时要求精确相等。输入的物理单位、样本可比性及公式选择由人工核对。

## 数字覆盖口径

`check_evidence.py` 默认扫描页面正文的可见数字：

- 覆盖整数、百分比、一位/两位/多位小数、负数（含 Unicode 负号）、科学计数法、千分位。
- 每条 claim 中的数字只由该条台账的有效原句、图表记录、外部元数据或通过复算的 `calculation.result` 支持。已标记元素中的附加数字也要由关联台账支持。全页数字扫描用通过核对的台账值检查零散数字，抽取全文用于核对引文。图表中的轴、热图与表内数字从原 PDF 或裁图逐项读取，版面用对应图标或表标关联。
- 数字扫描忽略的版式元素：`head/style/script/nav/footer`、h1–h6 标题、目录、上下标；
  清洗时另外忽略日期、DOI/URL、`Fig. N`、`Table N`、`Eq. N`、`§ N`、参考文献角标、
  以及 `LiFePO4` 这类标识符里的数字。注意：上下标仅在数字扫描时跳过；claim 文字匹配时
  会保留它们并做 NFKC 归一化。
- `data-evidence-ignore="true"` 仅用于节点数、步骤数这类非论文数据的生成文案。带 `data-claim` 的正文及结论容器仍须核对证据。
- 如果页面数字只存在于 SVG 流程图节点里，也要在台账中能找到依据（文字证据或图/表
  evidence）；图例统计除外。

保留作者报告值的原始精度。没有精确值时，使用作者明确报告的区间、提升值或定性描述。原文口径冲突时交叉核对表格、数据可用性、图题与正文讨论，并在页面并列口径及其条件。

## 命令与失败处理

标准交付由[交付校验流程](validation.md)中的 L2 执行全量证据校验。需要单独复核或查看详细错误时，使用同一任务配置运行：

```text
<选定的 Python> <check_env.py> --use-config <配置文件> [--session-id <会话 ID>] --run check_evidence.py <html> <paper_text.txt> <evidence.json> --json
```

**证据失败阻止交付。** 引文、结论标记、数字来源、计算或可见标注失败时，修正证据、数据或页面后重跑 L2。页面外观、截图或三视口渲染通过都无法替代证据校验。独立命令的 `--no-page-numbers` 只用于排查。L2 的 `--allow-no-evidence` 仅用于检查从未建立台账的历史页面，已有台账报错和新任务缺少台账都必须修复。

失败时按顺序处理：

1. **quote 找不到**：先用 `re.sub(r'-\s*\n\s*', '', full)` 归一化后再找；仍找不到就换一个
   稳定的原句片段。不要改校验器来放行。
2. **claim 不在 data-claim 元素里**：页面改回 claim 容器，或修正台账里的 `claim` 为页面
   纯文本；不要只改其中一边。
3. **数字没有依据**：核对实际来源，补对应的正文引用、图表读数或可复算的计算证据。无法核对时删掉该数字，或并列已核对的原始值。
4. **claim 找不到证据**：能核对到作者原句时，可据实限定为作者的主张。无法核对时删除该 claim。
5. **结论容器缺少 data-claim**：按[页面标记](#页面标记)补齐链接和台账。
