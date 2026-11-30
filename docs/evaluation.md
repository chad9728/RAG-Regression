# 评测、故障定位与 CI 门禁

本文说明 RAG-Regression v0.1.0 的实际计算规则。阅读百分比时应同时阅读 `summary.support`：**support 是进入该指标平均值的有效样本数，不是数据集总条数的同义词。**

## 1. 配置与默认值

配置由 `load_config` 读取 YAML，也可通过 `EvalConfig.from_dict` 构造。未知字段和未知门禁指标会报错。

| 配置 | 默认值 | 约束与作用 |
|---|---:|---|
| `k` | `5` | 正整数；所有排序指标的截断位置 |
| `answer_match` | `contains` | `exact`、`contains` 或 `token_f1` |
| `token_f1_threshold` | `0.65` | `[0,1]`；仅 `token_f1` 模式用作通过阈值 |
| `retrieval_recall_threshold` | `1.0` | `[0,1]`；单条检索检查的 Recall@k 通过阈值 |
| `lexical_grounding_threshold` | `0.5` | `[0,1]`；词汇证据覆盖的警告/失败阈值 |
| `enforce_faithfulness` | `false` | 低于词汇覆盖阈值时，`false` 为 `warn`，`true` 为 `fail`；名称不代表语义评审 |
| `gates.min_metrics` | `{}` | 指标名到非负下限的映射 |
| `gates.max_metric_drops` | `{}` | 指标名到非负最大下降量的映射，仅 `compare` |
| `gates.max_new_failures` | `null` | 非负整数或 `null`，仅 `compare` |

门禁可使用的指标名为：

```text
pass_rate
recall_at_k
mrr
ndcg_at_k
answer_accuracy
citation_accuracy
refusal_accuracy
format_pass_rate
lexical_grounding
```

`quality_score` 是逐条诊断辅助值，不是可配置的门禁指标。延迟和成本也不是当前门禁指标。

仓库的 [常规示例配置](../configs/example.yaml) 使用 `k=2`、`answer_match=contains`、其余阈值保持默认且不启用门禁；[CI 示例配置](../configs/ci.yaml) 另外设置严格门禁，故意让随附候选失败。

## 2. 指标公式与 support

记一条样本的相关证据集合为 `R`，最终有序 ID 列表为 `L`，截断列表为 `L[:k]`。`L` 的选择规则是：有 `reranked_ids` 就使用它，否则使用 `contexts` 中 `evidence_id` 的顺序；不要直接拿 `retrieval_ids` 计算最终指标。

汇总指标采用**样本级宏平均**：先逐条计算，再在有效 support 上取平均，不是把所有证据合并后计算一次。

### 2.1 `recall_at_k`

对 `R != ∅`：

```text
Recall@k = |R ∩ L[:k]| / |R|
```

单条 `retrieval` 检查要求 `Recall@k >= retrieval_recall_threshold`。汇总值是各条 Recall@k 的均值。

- `support.retrieval`：`R` 非空的样本数。
- `R` 为空的检索检查为 `not_applicable`，不进入排序指标分母。

### 2.2 `mrr`

报告中的 `mrr` 实际是截断到 k 的首个相关证据倒数排名的样本均值，即 MRR@k：

```text
RR@k = 1 / r    若前 k 个结果中首个相关证据位于第 r 名
     = 0        若前 k 个结果没有相关证据

mrr = mean(RR@k)
```

分母同样是 `support.retrieval`。报告字段保持名为 `mrr`，单条检查明细中名为 `mrr_at_k`。

### 2.3 `ndcg_at_k`

v0.1.0 使用二值相关性，不读取 context 的 `score`：

```text
DCG@k  = Σ[r=1..k, L[r-1] ∈ R] 1 / log2(r + 1)
IDCG@k = Σ[r=1..min(|R|, k)] 1 / log2(r + 1)
nDCG@k = DCG@k / IDCG@k
```

汇总值为逐条 nDCG@k 的均值，分母为 `support.retrieval`。`R` 为空时检查不适用；底层排序函数若被直接以空 `R` 调用则返回 `0.0`，但正常报告汇总会排除这些样本。

### 2.4 `answer_accuracy`

这是 `answer_correctness` 检查的**通过率**，不是开放式语义评分：

```text
answer_accuracy = 通过 answer_correctness 的可回答样本数 / support.answer
```

- `support.answer`：`should_refuse=false` 的样本数。
- 可回答样本若实际拒答，该检查直接失败并记 `0.0`。
- 参考答案由 `expected_answer` 与全部 `acceptable_answers` 组成，逐条打分后取最大值。

三种匹配模式：

| 模式 | 单条分数与通过条件 |
|---|---|
| `exact` | 答案与任一参考答案经 NFKC、大小写折叠、空白归一化后完全相等；通过分数为 `1.0` |
| `contains` | 归一化后的任一非空参考答案是归一化预测的子串；通过分数为 `1.0` |
| `token_f1` | 对预测和参考的词元 multiset 计算 `2PR/(P+R)`，取参考答案中的最高分；`>= token_f1_threshold` 才通过 |

`token_f1` 保留重复词元计数，此模式不移除停用词。它能缓解措辞差异，但仍不是语义等价判断。

### 2.5 `refusal_accuracy`

```text
missing_marker = effective_refused
                 AND answer 非空
                 AND NOT answer_suggests_refusal
explicit_signal_conflict = (refused IS false) AND answer_suggests_refusal
refusal_pass = (effective_refused == should_refuse)
               AND NOT missing_marker
               AND NOT explicit_signal_conflict
refusal_accuracy = (1 / N) Σ refusal_pass
```

它覆盖全部 `N` 条样本，因此分母看 `summary.total`；`support` 中没有单独的 `refusal` 字段。

若 trace 的 `refused` 是布尔值，它决定 `effective_refused`；只有它为 `null` 时才对答案做大小写不敏感的短语包含回退。内置短语包括英文 `i don't know`、`cannot answer`、`not enough information`、`no relevant information`、`does not provide` 等，以及中文 `无法回答`、`无法确定`、`不知道`、`信息不足`、`没有相关信息`、`未提供相关信息`、`文档未说明` 等。

显式信号与文本必须双向一致：

- `refused=true` 时，非空答案仍须包含可识别拒答短语，否则 `answer_consistent_with_refusal=false`；空答案不触发这个缺失短语条件。
- `refused=false` 时，答案不得包含可识别拒答短语，否则 `explicit_signal_conflict=true`，即使样本本来不应拒答也会失败。
- 两种冲突之外，仍须满足 `effective_refused == should_refuse` 才能通过。

### 2.6 `citation_accuracy`

这是 `citation` 检查的通过率：

```text
citation_accuracy = 通过 citation 的样本数 / support.citation
```

`support.citation` 是 `needs_citation=true` 的样本数。默认包括有相关证据的可回答样本；`citation_required` 可显式覆盖默认值，但拒答样本始终不需要引用。可回答样本若显式设置 `citation_required=true`，至少一个 `relevant_evidence` ID 是 schema 强制要求，否则在加载时抛出 `SchemaError`，不会进入评测。

令 `C` 为引用 ID 集合，`K` 为 `contexts` 中的 ID 集合，`R` 为相关证据集合：

```text
unknown   = C - K
irrelevant = C - R
missing   = R - C

precision = |C ∩ R| / |C|       （C 为空时为 0）
coverage  = |C ∩ R| / |R|       （R 为空时为 0）
citation_f1 = 2 × precision × coverage / (precision + coverage)
```

通过条件为：`C` 非空，且 `unknown`、`irrelevant`、`missing` 全为空。也就是说，需要引用时，必须引用全部相关证据、不能引用无关证据，并且所有引用都必须有对应 context。

单条 `score` 是上面的 F1，用于 `quality_score`；**汇总 `citation_accuracy` 是通过率，不是 F1 均值**。该检查验证 ID 的完整性和精确性，不验证正文是否真正支持答案中的每个论断。

### 2.7 `format_pass_rate`

```text
format_pass_rate = 通过 format 的样本数 / support.format
```

`support.format` 以实际 `format.status != not_applicable` 为准，不能简单地理解为“排除所有拒答样本”。

对 `should_refuse=true` 且 `effective_refused=true` 的拒答形态：

- `required_terms`、`answer_regex` 和 JSON 可解析性不适用；
- `forbidden_terms` 与 `max_answer_chars` 仍作为可见文本的安全约束执行；
- 只有未设置 `forbidden_terms` 且 `max_answer_chars=null` 时，整个 format 检查才是 `not_applicable`；配置了任一安全约束就进入 support 并产生通过/失败分数。

对其他样本，格式检查累计全部违规项：缺少 `required_terms` 或出现 `forbidden_terms`（大小写折叠后的子串匹配）、不符合 DOTALL 模式的 `answer_regex`、超过 `max_answer_chars`，以及 `answer_format=json` 时无法被 `json.loads` 解析。JSON 检查只验证可解析性，不验证业务 JSON Schema。

### 2.8 `lexical_grounding`

这是**透明的词汇代理指标，不是语义忠实度**。先移除内置英文停用词，再将答案和“被引用 contexts 的拼接正文”分词。令 `A` 为答案中不同有效词元的集合，`E` 为被引用正文的不同词元集合：

```text
unsupported = A - E
lexical_grounding_case = 1 - |unsupported| / |A|
```

汇总 `lexical_grounding` 是有效样本分数的均值，`support.lexical_grounding` 是有该分数的样本数。以下情况为 `not_applicable` 且无分数：实际拒答、没有被引用的 context 正文、答案没有有效词元。

若分数低于阈值：

- `enforce_faithfulness=false`：状态为 `warn`，不使样本失败，但分数仍进入 `quality_score`；
- `enforce_faithfulness=true`：状态为 `fail`，样本失败；只有在 `answer_correctness`、`citation` 等前序规则未先定位失败时，首要阶段才是 `generation`。

同义改写、数字/实体错误、否定、跨句推理等都不能由词元覆盖可靠判定。需要真实语义忠实度时，必须另接人工流程或调用方自己的 Judge；v0.1.0 没有内置此类评审器。

### 2.9 `pass_rate` 与逐条 `quality_score`

```text
pass_rate = summary.passed / summary.total
quality_score_i = 0.0                                  若缺少 trace
                = mean(非 not_applicable 且有 score 的检查分数)  否则
```

- 任一检查为 `fail` 或 `error`，该条 `passed=false`；`warn` 不阻断通过。
- 有 trace 时，`quality_score` 是检查分数的算术平均，包括警告项的分数；没有可用分数时为 `0.0`。
- **缺少 trace 时固定为 `0.0`**，即使基于空轨迹继续生成的其他检查里有非零分数，也不参与平均。
- 它不是语义质量总分，也不会被人工/Judge 结果重算。版本对比只用它划分 `improved` 与 `worsened`。

### 2.10 延迟、成本与空 support

`summary.latency_ms` 提供 `p50`、`p95`、`mean` 和 `support`；百分位使用排序后的线性插值。`summary.cost_usd` 提供 `total` 和 `support`。两者分别统计：只有 trace 存在且对应字段非 `null` 才进入该字段的 support，因此延迟与成本的 support 可以不同。

数值来自 trace 的 `latency_ms` 和 `cost_usd`，评测器不测量也不计价。字段省略或为 `null` 表示未记录，不会作为零进入统计；显式数值 `0` 才会作为一次零值记录计入。没有任何延迟记录时 `p50`、`p95`、`mean` 为 `0.0` 且 support 为 0；没有任何成本记录时 **`cost_usd.total=null`** 且 support 为 0。

其他空有效集合的汇总均值实现为 `0.0`。因此 **support 为 0 时的质量/排序指标 0 表示“没有可计算样本”，不能解释为被测系统得零分或满分**；成本空集合则用 `null` 与真实零成本区分。报告切片同样遵守这些规则。

## 3. 版本差异与故障定位

`compare` 要求两份运行报告具有相同 `sample_id` 集合，每个 case 都必须含原始 `sample`，且同一 ID 的完整样本对象一致。若双方都记录 `source.dataset_sha256`，哈希不同会拒绝比较。

每份报告都必须含非空 `schema_version` 和 `package_version`，且两边对应版本相同。若不同，会以 `SchemaError` 拒绝，并提示用同一个 Evaluator 版本重新评测两份 traces；不能直接把不同规则/包版本产生的差异当作 RAG 版本变化。

两边的 `k`、`answer_match`、`token_f1_threshold`、`retrieval_recall_threshold`、`lexical_grounding_threshold`、`enforce_faithfulness` 必须相同，否则以 schema/输入错误拒绝比较；`gates` 可以不同，不参与兼容性判断。`compare` 不会重新评测 trace。

| 分组 | 判定 |
|---|---|
| `new_failures` | 基线 `passed=true`，候选 `passed=false` |
| `fixed` | 基线 `passed=false`，候选 `passed=true` |
| `persistent_failures` | 两边均失败 |
| `stable_passes` | 两边均通过 |
| `improved` | `candidate.quality_score - baseline.quality_score > 1e-12` |
| `worsened` | 上述差值 `< -1e-12` |

前四组按通过状态互斥；`improved` / `worsened` 是另一维度，可能与通过状态组重合。`metric_deltas` 则只是候选汇总指标减基线汇总指标。

每条失败仍包含全部 `failure_checks`，首要阶段写入 `failure_stage`，实际判定顺序为：

```text
execution
  > refusal
  > retrieval/reranking
  > answer_correctness → generation
  > citation
  > lexical_grounding → generation（仅 enforce 后的失败）
  > format
```

只有检索失败、两个阶段 ID 均存在、且重排前 Recall@k 已达到阈值时，才把 `retrieval` 细分为 `reranking`。答案正确性失败先于引用定位到生成；若正确性未失败而引用与强制词汇覆盖同时失败，则定位为 `citation`，只有独立的词汇覆盖失败才在后序定位为 `generation`。该顺序是报告定位约定，不是自动根因因果推断。

## 4. CI gate

### 4.1 判定公式

```text
min_metrics.m:
    candidate[m] >= minimum

max_metric_drops.m:
    baseline[m] - candidate[m] <= maximum_drop

max_new_failures:
    count(baseline passed AND candidate failed) <= maximum
```

实现用 `1e-12` 容忍绝对指标和下降量的浮点边界误差；下降量为负表示指标改善，通常自然通过非负上限。所有已配置检查均通过，`gates.passed` 才为 `true`。

- `run` 只允许 `min_metrics`；传入相对门禁会以退出码 `2` 报错。
- `compare` 支持三类门禁。未给 `--config` 时，读取候选 `run.json` 中保存的 `config`，不会自动寻找外部配置。
- 未配置任何门禁时不写入 `gates`，命令即使存在失败用例也返回 `0`；配置门禁后，通过为 `0`、失败为 `1`，报告均已生成。
- 参数、schema、配置、文件或适配器错误返回 `2`，不要把它当作普通质量退化继续发布。

### 4.2 随附严格门禁

[configs/ci.yaml](../configs/ci.yaml) 设置：

```yaml
k: 2
answer_match: contains
token_f1_threshold: 0.65
retrieval_recall_threshold: 1.0
lexical_grounding_threshold: 0.5
enforce_faithfulness: false
gates:
  min_metrics:
    pass_rate: 0.75
    recall_at_k: 0.85
  max_metric_drops:
    recall_at_k: 0.0
    answer_accuracy: 0.0
  max_new_failures: 0
```

### 4.3 已生成示例结果

数据是 [手工构造的 12 条虚构 Aurora 测试夹具](../evals/README.md)，不是实际模型结果。下表来自 [基线 run.json](../examples/reports/baseline/run.json) 与 [候选 run.json](../examples/reports/candidate/run.json)：

| 指标 | 基线 | 候选 | 有效 support（基线 → 候选） |
|---|---:|---:|---:|
| 通过数 | **7/12** | **8/12** | total 12 → 12 |
| `pass_rate` | 0.583333 | 0.666667 | total 12 → 12 |
| `recall_at_k`（k=2） | 0.818182 | 0.909091 | 11 → 11 |
| `mrr`（MRR@2） | 0.818182 | 0.909091 | 11 → 11 |
| `answer_accuracy` | 0.636364 | 0.818182 | 11 → 11 |
| `citation_accuracy` | 0.909091 | 0.818182 | 11 → 11 |
| `format_pass_rate` | 1.000000 | 0.909091 | 12 → 11 |
| `refusal_accuracy` | 0.916667 | 1.000000 | total 12 → 12 |

[对比 comparison.json](../examples/reports/comparison/comparison.json) 记录：新增失败 3、修复 4、持续失败 1、持续通过 4；质量分改善 4、退化 3。新增失败是 S007（检索）、S008（引用）、S009（格式）；修复是 S002（检索）、S005（拒答）、S006（生成）、S011（重排）；S010 持续为生成失败。

严格门禁结果：

| 检查 | 实际 | 要求 | 结果 |
|---|---:|---:|---|
| `min_metrics.pass_rate` | 0.666667 | >= 0.75 | FAIL |
| `min_metrics.recall_at_k` | 0.909091 | >= 0.85 | PASS |
| `max_metric_drops.recall_at_k` | -0.090909 | <= 0.0 | PASS |
| `max_metric_drops.answer_accuracy` | -0.181818 | <= 0.0 | PASS |
| `max_new_failures` | 3 | <= 0 | FAIL |

因此示例 `compare` 退出 `1`。总体通过数增加与新增失败并存，不能把这组夹具解读为性能提升证据。

## 5. 人工评审与 LLM Judge 不覆盖规则

### 5.1 人工评审

```bash
ragreg manual-template \
  --dataset evals/sample_dataset.jsonl \
  --traces examples/traces/candidate.jsonl \
  --output /tmp/candidate-reviews.jsonl

ragreg run \
  --dataset evals/sample_dataset.jsonl \
  --traces examples/traces/candidate.jsonl \
  --config configs/example.yaml \
  --manual-reviews /tmp/candidate-reviews.jsonl \
  --output-dir /tmp/candidate-reviewed
```

评审 JSONL 的核心字段为：

```json
{"sample_id":"S001","reviewer":"reviewer-name","correctness":"uncertain","faithfulness":"uncertain","citation_accuracy":"uncertain","notes":""}
```

三项 verdict 均允许 `pass`、`fail`、`uncertain`、`not_applicable`；`reviewer` 必须非空。模板附带的 `question`、`expected_answer`、`answer`、`retrieved_ids`、`citations` 是展示字段，可保留。

评审保存到 case 的 `manual_review`，供审计查看。**即使人工给出与规则相反的 verdict，也不会改变规则状态、`passed`、`quality_score`、版本分组或 CI gate。**

### 5.2 自定义 Judge

Python 调用方可向 `Evaluator(config, judges=[...])` 传入实现 `ragreg.review.Judge` 协议的对象：

- `metadata` 必须是 JSON 可序列化对象，并含非空字符串 `model`、`prompt_version`、`judge_version`；缺失、空值、非字符串或包含非 JSON 值时，构造 Evaluator 会抛出 `ValueError`，不会开始评测；
- `evaluate(sample, trace)` 返回可转换为字典且 JSON 可序列化的结果；不可序列化结果按该条评审错误记录；
- 运行级 `judge_metadata` 和逐条 `judge_results` 保留元数据、结果或异常信息。

Judge 异常被隔离并记录，不会变成规则通过，也不会改变确定性结果或门禁。仓库不内置 LLM 提供商客户端，也没有内置真实语义忠实度评审；接入、校准、成本与版本管理由调用方负责。
