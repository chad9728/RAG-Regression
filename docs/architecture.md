# 架构与数据契约

本文对应 RAG-Regression **v0.1.0**。核心是“采集轨迹 → 确定性评测 → 版本对齐 → 故障定位 → CI 门禁”，而不是搭建 RAG 应用或堆积指标。

## 1. 处理流程

```mermaid
flowchart LR
    RAG["现有 RAG 系统"] -->|"Callback / HTTP 采集"| TR["RAGTrace 轨迹"]
    DS["EvalSample 数据集"] --> EV["Evaluator"]
    TR --> EV
    CFG["EvalConfig"] --> EV
    REVIEW["人工评审 / 可选 Judge"] -->|"仅附加审计信息"| EV
    EV --> BR["基线 run.json + report.html"]
    EV --> CR["候选 run.json + report.html"]
    BR --> CMP["compare：按 sample_id 对齐"]
    CR --> CMP
    CR --> GATE["CI gates"]
    CMP --> GATE
    CFG --> GATE
    CMP --> OUT["comparison.json + report.html"]
    GATE --> CODE["退出码 0 / 1；错误为 2"]
```

规则检查、指标、失败阶段和版本分组都由本地确定性代码完成。人工评审和 Judge 结果与规则结果并列保存，不参与覆盖。`compare` 读取两份已生成的运行报告，**不会重新运行 RAG，也不会重新计算用例检查**。

主要模块：

| 模块 | 职责 |
|---|---|
| [schema.py](../src/ragreg/schema.py) | dataclass 数据契约、未知字段拒绝、逐条校验 |
| [io.py](../src/ragreg/io.py) | JSONL/YAML/JSON 加载、ID 唯一性、SHA-256 |
| [evaluator.py](../src/ragreg/evaluator.py) | 用例执行、汇总、切片、失败阶段 |
| [checks.py](../src/ragreg/checks.py) 与 [metrics.py](../src/ragreg/metrics.py) | 答案、拒答、引用、格式、词汇覆盖及排序指标 |
| [compare.py](../src/ragreg/compare.py) 与 [gates.py](../src/ragreg/gates.py) | 版本差异和绝对/相对门禁 |
| [report.py](../src/ragreg/report.py) | 无外部 CSS/JavaScript 网络依赖的自包含 HTML |
| [adapters](../src/ragreg/adapters/__init__.py) | 进程内回调、HTTP 客户端和统一轨迹采集 |
| [server.py](../src/ragreg/server.py) | 仅供开发的固定数据集 HTTP 评测 API |

## 2. 输入文件与严格校验

[io.py](../src/ragreg/io.py) 按扩展名读取：

- `.jsonl`：忽略空行，每个非空行是一个 JSON 对象；JSONL 错误带行号。
- `.yaml` / `.yml`：根节点可以是记录列表，也可以是包含 `samples` 或 `traces` 的对象。
- `.json`：根节点必须是记录列表。

数据集 ID 和轨迹 `sample_id` 均必须唯一。schema 会拒绝未知字段、空字符串、重复字符串列表项及类型错误；`latency_ms`、`cost_usd` 若提供且非 `null`，必须是非负有限数，上下文 `score` 若提供则必须是有限数。不要把布尔值当作数字传入。`EvalSample`、`RAGTrace` 和 `EvidenceContext` 的 `metadata` 必须是仅含 JSON 兼容值的对象，并递归要求所有嵌套对象的键都是字符串；不会依赖 JSON 序列化把数字键静默转成字符串。

`validate --dataset ... --traces ...` 要求两个 ID 集合完全相同。`Evaluator.evaluate` 允许数据集里某条样本缺少轨迹，将其记为 `execution` 错误；但轨迹引用未知样本会直接报错。建议采集后先运行 `validate`，再运行正式评测。

### 2.1 EvalSample：问题与判定依据

| 字段 | 类型 / 默认值 | 含义 |
|---|---|---|
| `id` | 非空字符串，**必填** | 跨版本对齐键 |
| `question` | 非空字符串，**必填** | 发给 RAG 系统的问题 |
| `relevant_evidence` | 字符串列表，默认 `[]` | 二值相关标注；排序、引用需求的依据 |
| `expected_answer` | 字符串，默认 `""` | 非拒答样本必须非空；主参考答案 |
| `acceptable_answers` | 字符串列表，默认 `[]` | 其他可接受答案；与主答案一起取最高匹配分 |
| `should_refuse` | 布尔值，默认 `false` | 是否应拒答；为 `true` 时 `relevant_evidence` 必须为空 |
| `question_type` | 非空字符串，默认 `fact_lookup` | 切片维度，不限制取值集合 |
| `document_id` | 非空字符串，默认 `unknown` | 文档切片维度 |
| `difficulty` | 非空字符串，默认 `medium` | 难度切片维度 |
| `tags` | 字符串列表，默认 `[]` | 标签切片；一个样本可属于多个标签 |
| `required_terms` / `forbidden_terms` | 字符串列表，默认 `[]` | 答案必须包含 / 不得包含的词项 |
| `answer_regex` | 正则字符串或 `null` | 对完整答案执行 `re.search(..., DOTALL)` |
| `answer_format` | `text` / `json`，默认 `text` | `json` 要求答案可由 `json.loads` 解析，不校验 JSON Schema |
| `max_answer_chars` | 正整数或 `null` | Python 字符数上限 |
| `citation_required` | 布尔值或 `null` | 显式控制引用需求；拒答样本始终不需要引用 |
| `metadata` | 对象，默认 `{}` | 调用方附加信息，原样保留 |

未提供 `citation_required` 时，有 `relevant_evidence` 且不是拒答的样本需要引用。显式 `false` 可关闭默认引用需求；显式 `true` 对拒答样本也不会强制引用。对可回答样本显式设置 `citation_required=true` 时，必须至少声明一个 `relevant_evidence` ID，否则 schema 直接报错。

### 2.2 RAGTrace：一次系统输出

| 字段 | 类型 / 默认值 | 含义 |
|---|---|---|
| `sample_id` | 非空字符串，**必填** | 对应 `EvalSample.id` |
| `answer` | 字符串，默认 `""` | 最终答案文本 |
| `contexts` | 对象列表，默认 `[]` | 证据 ID、正文、可选分数和元数据 |
| `citations` | 字符串列表，默认 `[]` | 答案声明引用的证据 ID |
| `refused` | 布尔值或 `null`，默认 `null` | 显式拒答信号；`null` 时使用答案短语回退识别；`true` 的非空答案须含拒答短语，`false` 则不得含拒答短语 |
| `retrieval_ids` | 有序字符串列表或 `null` | 重排前检索结果 |
| `reranked_ids` | 有序字符串列表或 `null` | 重排后最终结果 |
| `latency_ms` | 非负有限数或 `null`，默认 `null` | **调用方记录**的延迟，不是评测器计时；`null` 不进入延迟 support |
| `cost_usd` | 非负有限数或 `null`，默认 `null` | **调用方记录**的成本，不是评测器计费；`null` 不进入成本 support |
| `metadata` | 对象，默认 `{}` | 模型、prompt、检索器、索引等版本信息的承载位置 |

每个 context 的字段为：

| 字段 | 类型 / 默认值 | 含义 |
|---|---|---|
| `evidence_id` | 非空字符串，**必填** | 与相关标注和引用对齐的稳定 ID；同一 trace 内不得重复 |
| `text` | 非空字符串，**必填** | 证据正文，供报告和词汇证据覆盖使用 |
| `score` | 有限数或 `null` | 系统自身分数；当前排序指标不读取该值 |
| `metadata` | 对象，默认 `{}` | 证据级附加信息 |

## 3. `retrieval_ids`、`reranked_ids` 与 `contexts` 的语义

这三者不能混用：

| 数据 | 有序语义 | 在 v0.1.0 中的用途 |
|---|---|---|
| `retrieval_ids` | 重排前的检索 ID，排名从高到低 | 仅在同时有 `reranked_ids` 时，用于判断重排是否把已达标的检索结果弄坏 |
| `reranked_ids` | 重排后的最终 ID，排名从高到低 | 一旦非 `null`，就是 Recall、MRR、nDCG 的唯一最终排序来源 |
| `contexts` | 应按实际交给生成阶段的最终上下文顺序记录 | 提供引用校验所需的 ID 集合与正文；没有 `reranked_ids` 时，其 ID 顺序回退为最终排序 |

实际使用的最终排序可写成：

```text
ranked_ids = reranked_ids                  if reranked_ids is not null
           = [context.evidence_id ...]     otherwise
```

因此：

- 只提供 `retrieval_ids`、不提供 `reranked_ids` 时，检索指标**不会**使用 `retrieval_ids`，而会使用 `contexts` 顺序。
- `retrieval_ids` 或 `reranked_ids` 中的 ID 不会因为出现在列表里就自动拥有正文；引用是否“已知”仍由 `contexts.evidence_id` 决定。
- `citations` 是答案声明使用的证据，不等同于最终排序；词元覆盖只读取被引用 ID 对应的 `contexts.text`。
- 采集适配器应忠实记录系统各阶段输出。schema 能检查结构和 ID 唯一性，但不能证明调用方记录的确是在线实际顺序。

### 重排定位示例

随附基线的 S011 在 `k=2` 时：

```text
相关证据       = [aurora-api#auth]
retrieval_ids = [aurora-api#auth, aurora-api#timeout, aurora-api#batch]
reranked_ids  = [aurora-api#timeout, aurora-api#batch, aurora-api#auth]
```

重排前 Recall@2 为 `1.0`，最终 Recall@2 为 `0.0`，所以检索检查失败且首要阶段为 `reranking`。如果只记录最终列表，同样的失败只能标为 `retrieval`，无法进一步区分。

## 4. 用例执行与失败阶段优先级

每个样本运行六个检查：`retrieval`、`answer_correctness`、`refusal`、`citation`、`format`、`lexical_grounding`。缺少轨迹时额外插入 `execution=error`，其他检查基于空轨迹继续生成，便于报告保留完整上下文；此时 `quality_score` 固定为 `0.0`，不对这些后续检查分数取平均。

对 `should_refuse=true` 且实际拒答的样本，格式检查跳过 `required_terms`、`answer_regex` 和 JSON 结构要求，但仍执行 `forbidden_terms` 与 `max_answer_chars`。只有未配置这两项安全约束时 format 才为 `not_applicable`；`support.format` 始终按实际检查状态计算。

`failure_checks` 收集所有状态为 `fail` 或 `error` 的检查；`warn` 和 `not_applicable` 不算失败。`passed` 仅在没有上述失败时为 `true`。首要 `failure_stage` 按以下规则顺序唯一确定：

```text
execution
  > refusal
  > retrieval / reranking
  > answer_correctness → generation
  > citation
  > lexical_grounding → generation（仅 enforce 后的失败）
  > format
```

这里不能简写成统一的 `generation > citation`：`answer_correctness` 失败先于引用检查定位到 `generation`；若答案正确性未失败而 `citation` 与被强制的 `lexical_grounding` 同时失败，则首要阶段是 `citation`，避免把错误引用造成的低词元覆盖误报为生成失败。只有没有前述失败时，单独的词汇覆盖失败才定位到 `generation`。

`reranking` 不是独立于检索检查的另一个失败规则。只有满足以下全部条件，检索失败才命名为 `reranking`：

1. `retrieval` 检查失败；
2. `retrieval_ids` 与 `reranked_ids` 都已记录；
3. 重排前 `Recall@k >= retrieval_recall_threshold`。

该判定顺序是稳定的诊断约定，不是因果证明。例如同时存在检索和答案错误时，报告以检索为首要阶段，但 `failure_checks` 仍保留答案失败。

## 5. 报告结构与切片

CLI `run` 在输出目录生成：

- `run.json`：`schema_version`、`run_name`、`created_at`、`package_version`、`source`、`config`、`judge_metadata`、`summary`、`slices`、`cases`；配置门禁时另有 `gates`。
- `report.html`：总体指标、失败阶段、分层结果、逐条检查、人工/Judge 结果及复现信息。

每个 case 保存原始 `sample`、`trace`、六个 `checks`、`failure_checks`、`failure_stage`、`quality_score`、`passed`、`manual_review` 和 `judge_results`。`summary.support` 给出各指标的有效分母；延迟与成本也分别带 support。具体公式见[评测文档](evaluation.md#2-指标公式与-support)。

报告按 `question_type`、`document_id`、`difficulty` 和 `tag` 切片。每个切片重新计算自己的 total、support、指标和失败阶段，不能把不同 support 的百分比直接当作同一分母比较。

`compare` 输出 `comparison.json` 与同名 HTML 报告，包含 `baseline_run`、`candidate_run`、`dataset_sha256`、`summary.metric_deltas`、六类 `changes` 和可选 `gates`。CLI 还会写入 `source`，记录 `baseline_path` / `baseline_sha256`、`candidate_path` / `candidate_sha256`、可选 `config_path` / `config_sha256`；直接调用 Python `compare_runs` 不会凭空获得这些 CLI 路径。

比较前会拒绝以下不兼容输入：

- 任一边缺少非空 `schema_version` / `package_version`，或两边的对应值不同；版本不同时，应使用同一个 Evaluator 版本重新评测两套 traces，而不是直接比较旧新报告；
- 两边 `config` 的 `k`、`answer_match`、`token_f1_threshold`、`retrieval_recall_threshold`、`lexical_grounding_threshold` 或 `enforce_faithfulness` 不同；`gates` 不参与兼容性判断；
- 双方都记录数据集 SHA-256，但哈希不同；
- `sample_id` 集合不完全一致；
- 同一 ID 的完整原始 `sample` 对象不同；每个可比较 case 都必须包含该对象。

因此，正式生成的报告不仅按 ID 对齐，还检查数据内容和确定性评测设置是否一致。

## 6. Python API 与采集适配器

顶层公开 API 可从 `ragreg` 导入：

```python
from ragreg import (
    EvalConfig, EvalSample, Evaluator, EvidenceContext, GateConfig,
    RAGTrace, SchemaError, load_config, load_dataset, load_traces,
)

config = load_config("configs/example.yaml")
samples = load_dataset("evals/sample_dataset.jsonl")
traces = load_traces("examples/traces/baseline.jsonl")
report = Evaluator(config).evaluate(
    samples,
    traces,
    run_name="baseline",
    source={"pipeline_version": "your-recorded-version"},
)
```

`evaluate` 返回报告字典，不写文件；CLI 负责持久化 JSON/HTML。`source` 在 Python API 中默认是 `{}`，需要复现信息时应显式提供。通过 `Evaluator(config, judges=[...])` 可附加实现 `ragreg.review.Judge` 协议的对象；其 `metadata` 与每条 `evaluate(sample, trace)` 结果分别保存在运行级和用例级字段中。构造 Evaluator 时会强制校验 Judge 元数据，缺少规定版本字段会在评测前报错。

### 6.1 进程内回调

`CallbackAdapter(callback)` 的 callback 接收一个 `EvalSample`，返回 `RAGTrace` 或可转换为 trace 的 mapping。`collect_traces(adapter, samples)` 按数据集顺序逐条调用并校验返回的 `sample_id`；`SchemaError` 和 `AdapterError` 原样抛出，其他异常转为带样本 ID 的 `AdapterError`，不会悄悄生成“成功”轨迹。

### 6.2 已有 RAG HTTP 端点

`HTTPRAGAdapter(endpoint, timeout=60.0, headers=None)` 对每个样本发送 JSON POST：

```json
{"id":"q1","question":"What is the timeout?","question_type":"fact_lookup","tags":[],"metadata":{}}
```

端点必须返回一个 trace JSON 对象；可省略 `sample_id`，由适配器补为请求 `id`。若返回了 `sample_id`，则必须与请求样本一致。命令行等价入口：

```bash
ragreg collect \
  --dataset evals/sample_dataset.jsonl \
  --endpoint http://127.0.0.1:8000/rag \
  --output /tmp/rag-traces.jsonl \
  --timeout 60 \
  --header 'Authorization=Bearer your-token'
```

`--header` 可重复。适配器禁用所有自动重定向，3xx 响应会作为 `AdapterError` 抛出，避免 Authorization、Cookie 等请求头被自动转发到另一个源。响应体上限为 10 MiB：Content-Length 不是整数或声明值超限会报错，实际读取也限制到上限加一字节以识别超限，因此无 Content-Length 或 chunked 响应同样受限。该适配器是标准库实现的薄客户端，不包含具体厂商 SDK、框架专用集成、自动重试或响应字段猜测。

## 7. 开发用 HTTP 评测服务

`serve` 与采集方向相反：它在启动时加载固定数据集，接收调用方提交的 traces 并返回运行报告：

```bash
ragreg serve \
  --dataset evals/sample_dataset.jsonl \
  --config configs/example.yaml \
  --host 127.0.0.1 \
  --port 8765
```

| 接口 | 行为 |
|---|---|
| `GET /health` | 返回 `status`、包 `version` 和已加载 `samples` 数 |
| `POST /v1/evaluate` | `Content-Type: application/json`；body 只允许 `run_name` 和 `traces`，其中 `traces` 必填 |

`POST /v1/evaluate` 返回单次运行 JSON 报告；请求体上限 10 MiB。服务只在配置 `gates.min_metrics` 时附加门禁结果，不接受 `max_metric_drops` 或 `max_new_failures`，因为单次 HTTP 请求没有基线报告。它也不生成 HTML 文件。

**该服务只供开发联调，默认绑定 `127.0.0.1`。没有生产认证、TLS、访问控制或生产部署保障，不应直接暴露到不可信网络。**

## 8. 复现与模型版本记录

CLI `run` 自动记录：

- `package_version`（当前为 `0.1.0`）、`schema_version` 和 UTC `created_at`；
- 完整生效配置，包括阈值和 gates；
- 数据集、轨迹、可选配置的路径及 SHA-256；
- 每条 trace 的原始 `metadata`；
- 每个 Judge 提供的 `judge_metadata`，以及逐条 `judge_results`。

CLI `compare` 另在 `comparison.source` 记录基线报告、候选报告和可选对比配置的路径与 SHA-256。这些报告文件哈希与报告内部的 `dataset_sha256` 是不同层次的复现信息。

这些记录用于识别输入，不会自动证明环境完全一致。RAG-Regression 不会从外部系统推断真实模型名称、提供方、模型快照、解码参数、embedding/reranker 版本、prompt 版本或索引快照。发布对比前，调用方应把这些信息放入 trace `metadata` 或运行 `source`，并同时保留代码版本、配置和原始报告。

Judge 的 `metadata` 必须是 JSON 可序列化对象，并含非空字符串 `model`、`prompt_version`、`judge_version`；否则构造 Evaluator 时抛出 `ValueError`。每条 Judge 返回值也会做 JSON 可序列化校验。评审异常或不可序列化结果会作为该条的 `error` 保存，不会伪装成通过，也不会改写确定性检查。

随附 [基线轨迹](../examples/traces/baseline.jsonl) 与 [候选轨迹](../examples/traces/candidate.jsonl) 中的 `model`、`retriever` 等字段只是手工编写的复现字段示例，不代表真实模型运行或外部集成。
