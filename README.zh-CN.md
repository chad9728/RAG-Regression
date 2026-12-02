<div align="center">
  <img src="docs/assets/rag-regression-banner.png" alt="RAG-Regression：采集轨迹、比较版本、决定发布" width="100%">
  <br>
  <h3>让 RAG 的每一次改动，都不再以牺牲旧用例为代价。</h3>
  <p><strong>版本差异 → 故障定位 → CI 门禁</strong></p>
  <p>
    <a href="https://github.com/chad9728/RAG-Regression/actions/workflows/ci.yml"><img src="https://github.com/chad9728/RAG-Regression/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI 状态"></a>
    <a href="pyproject.toml"><img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python 3.10+"></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-10b981" alt="MIT 许可证"></a>
    <a href="CHANGELOG.md"><img src="https://img.shields.io/badge/Version-0.1.0-8b5cf6" alt="版本 0.1.0"></a>
  </p>
  <p>
    <a href="#快速开始">快速开始</a> ·
    <a href="examples/reports/comparison/report.html">HTML 对比报告</a> ·
    <a href="docs/evaluation.md">评测指南</a>
  </p>
  <p><a href="README.md"><strong>English</strong></a> · <strong>简体中文</strong></p>
</div>

RAG-Regression 用同一份数据集对齐两个 RAG 版本的逐条轨迹，回答三个问题：**哪些样本退化、失败发生在哪个阶段、这次变更是不是应该被 CI 拦截**。它输出可审计的 JSON/HTML 报告和明确的进程退出码。

## 发布门禁，而不是又一张指标榜单

| 🔎 对比版本 | 🧭 定位故障 | 🚦 阻断退化 |
|---|---|---|
| 按 `sample_id` 对齐基线与候选轨迹 | 区分检索、重排、生成、引用、拒答与格式失败 | 将绝对阈值、指标下降和新增失败转为 CI 退出码 |
| **📊 分层分析** | **🧾 审计证据** | **🔌 灵活接入** |
| 按问题类型、文档、难度和标签拆分结果 | 保留输入、检查、版本变化、来源信息和独立 HTML 报告 | 提供 CLI、Python API、回调与通用 HTTP 适配器 |

它是版本差异、故障定位和 CI 门禁工具，**不是指标合集，也不是 RAG 聊天或编排框架**。确定性规则是判定主体；人工评审和用户提供的 LLM Judge 只作为附加审计信息，不覆盖规则结果。

## 问题定位

一次检索器、重排器、提示词或生成模型变更，可能让总体均值上升，同时破坏原本通过的关键样本。RAG-Regression 将基线与候选版本按 `sample_id` 对齐，并区分：

- **新增失败**：基线通过，候选失败；
- **已修复**：基线失败，候选通过；
- **持续失败 / 持续通过**：两个版本的通过状态相同；
- **质量分上升 / 下降**：基于逐条 `quality_score`，与通过状态分组分开记录。

每个失败样本还会定位到 `execution`、`refusal`、`retrieval`、`reranking`、`generation`、`citation` 或 `format`。完整 `failure_checks` 会保留全部失败规则，不只保留首要阶段。

比较还会核对逐条 `sample` 内容，以及 `k`、答案匹配模式、各项阈值和 `enforce_faithfulness` 是否一致；`schema_version` 与 `package_version` 也必须相同，不同时应使用同一 Evaluator 版本重新评测两套 traces。不兼容的运行报告会被拒绝，`gates` 不参与这项兼容性判断。

## 已生成示例的真实结果

以下数字来自仓库内的 [基线报告](examples/reports/baseline/run.json)、[候选报告](examples/reports/candidate/run.json) 和 [对比报告](examples/reports/comparison/comparison.json)。**12 条 Aurora 数据、证据和两套轨迹均为手工构造的虚构测试夹具；`mock-extractive-v1/v2` 只是轨迹标签，没有调用真实模型。这些结果不代表任何真实系统或模型的性能。**

| 结果 | 数量 | 样本与首要失败阶段 |
|---|---:|---|
| 基线通过 | **7/12** | 5 条失败 |
| 候选通过 | **8/12** | 4 条失败 |
| 新增失败 | **3** | S007 `retrieval`；S008 `citation`；S009 `format` |
| 已修复 | **4** | S002 `retrieval`；S005 `refusal`；S006 `generation`；S011 `reranking` |
| 持续失败 | **1** | S010 `generation` |

候选通过数虽然从 7 增至 8，但仍引入 3 个新增失败。随附的严格门禁因候选 `pass_rate=0.666667 < 0.75` 且 `new_failures=3 > 0` 而失败，`compare` 的预期退出码为 **1**。这正体现了“总体改善不能掩盖局部退化”。

可直接打开自包含 HTML 报告：

- [基线 HTML](examples/reports/baseline/report.html)
- [候选 HTML](examples/reports/candidate/report.html)
- [版本对比 HTML](examples/reports/comparison/report.html) · [对比 JSON](examples/reports/comparison/comparison.json)

## 从轨迹到发布决策

```mermaid
flowchart TD
    A["基线版本 traces"] --> C["按 sample_id 对齐"]
    B["候选版本 traces"] --> C
    C --> D["执行确定性检查"]
    D --> E["定位首要失败阶段"]
    D --> F["计算指标与分层差异"]
    E --> G["生成可审计 JSON + HTML"]
    F --> G
    G --> H{"已配置的发布门禁"}
    H -->|"全部通过"| I["CI 退出 0"]
    H -->|"发现退化"| J["CI 退出 1"]
```

对比过程不会重新运行 traces。输入损坏、评测器版本不兼容或适配器失败会退出 **2**，不会被误报成质量退化。

## 安装

要求 **Python >= 3.10**。在仓库根目录执行：

```bash
python -m pip install -e '.[dev]'
```

`dev` 额外依赖包含 pytest 和 coverage；运行评测本身只额外依赖 PyYAML。安装后使用 `ragreg` 命令，也可使用 `python -m ragreg`。

## 快速开始

以下命令使用现有 [示例数据集](evals/sample_dataset.jsonl)、[基线轨迹](examples/traces/baseline.jsonl)、[候选轨迹](examples/traces/candidate.jsonl) 和 [示例配置](configs/example.yaml)：

```bash
ragreg validate \
  --dataset evals/sample_dataset.jsonl \
  --traces examples/traces/baseline.jsonl

ragreg run \
  --dataset evals/sample_dataset.jsonl \
  --traces examples/traces/baseline.jsonl \
  --config configs/example.yaml \
  --name baseline \
  --output-dir examples/reports/baseline

ragreg run \
  --dataset evals/sample_dataset.jsonl \
  --traces examples/traces/candidate.jsonl \
  --config configs/example.yaml \
  --name candidate \
  --output-dir examples/reports/candidate

# 此示例故意触发门禁，预期退出码为 1。
ragreg compare \
  --baseline examples/reports/baseline/run.json \
  --candidate examples/reports/candidate/run.json \
  --config configs/ci.yaml \
  --output-dir examples/reports/comparison
```

也可运行 `bash examples/run_example.sh`；脚本会验证上述预期退出码 `1`，只有实际门禁结果为 `1` 时才正常结束。每次 `run` 写入 `run.json` 与 `report.html`；每次 `compare` 写入 `comparison.json` 与 `report.html`。

### CI 门禁最小配置

```yaml
k: 2
gates:
  min_metrics:
    pass_rate: 0.75
  max_metric_drops:
    recall_at_k: 0.0
  max_new_failures: 0
```

`min_metrics` 是候选版本的绝对下限；`max_metric_drops` 限制 `baseline - candidate`；`max_new_failures` 限制基线通过而候选失败的样本数。后两者只能用于 `compare`。所有已配置检查同时通过，门禁才通过。

**未配置门禁时，即使有用例失败，`run` 或 `compare` 完成报告后仍返回 0。** 要阻断 CI，必须显式配置门禁并使用其退出码。

## 最小输入格式

输入支持 JSONL、YAML 和 JSON；下面采用最直观的 **JSONL，每行一个对象**。数据集和轨迹通过 `id == sample_id` 对齐。

`dataset.jsonl`：

```jsonl
{"id":"q1","question":"What is the timeout?","relevant_evidence":["doc#timeout"],"expected_answer":"30 seconds"}
```

`traces.jsonl`：

```jsonl
{"sample_id":"q1","answer":"The timeout is 30 seconds.","contexts":[{"evidence_id":"doc#timeout","text":"The timeout is 30 seconds."}],"citations":["doc#timeout"]}
```

- `relevant_evidence` 是相关证据 ID 集合；可回答样本必须提供非空 `expected_answer`。可回答样本若设置 `citation_required=true`，还必须至少声明一个相关证据 ID。
- `contexts` 记录证据 ID 与文本，用于引用和词汇证据覆盖检查；没有 `reranked_ids` 时，其顺序也作为最终排序。
- `retrieval_ids` 是重排前的有序 ID，`reranked_ids` 是重排后的有序 ID；只有同时记录二者，才能把检索达标但最终排序不达标的样本诊断为 `reranking`。
- `citations` 引用 `contexts` 中的证据 ID；`refused` 可显式记录是否拒答。`refused=true` 时，非空 `answer` 仍须包含可识别的拒答短语；`refused=false` 时答案不得包含这些短语，否则都会因信号冲突而使 `refusal` 检查失败。
- `latency_ms`、`cost_usd` 省略或为 `null` 时表示未记录，不进入各自的 support；显式数值 `0` 才会作为零计入。`metadata` 可选，必须只含 JSON 兼容值，且所有嵌套对象的键都必须是字符串。

字段默认值、严格校验和完整配置见[架构文档](docs/architecture.md)与[评测文档](docs/evaluation.md)。

## CLI 与退出码

| 命令 | 用途 |
|---|---|
| `ragreg validate` | 校验数据集及可选轨迹；同时提供二者时要求 ID 集合一致 |
| `ragreg run` | 执行确定性检查，生成单次 JSON/HTML 报告 |
| `ragreg compare` | 对齐两个 `run.json`，生成版本差异、门禁和 JSON/HTML 报告 |
| `ragreg manual-template` | 生成可填写的人工评审 JSONL 模板 |
| `ragreg collect` | 从用户已有的 HTTP RAG 端点逐条采集轨迹 |
| `ragreg serve` | 启动固定数据集的开发用 HTTP 评测 API |

| 退出码 | 含义 |
|---:|---|
| **0** | 命令成功；若配置了门禁，则全部门禁通过。未配置门禁不代表所有用例通过 |
| **1** | 报告已生成，但至少一个已配置的 CI 门禁失败 |
| **2** | 参数、输入、schema、配置、文件或适配器错误；报告流程未正常完成 |

## Python API 与 HTTP 适配

公开入口提供 `Evaluator`、`EvalConfig`、`GateConfig`、`EvalSample`、`EvidenceContext`、`RAGTrace`、`load_config`、`load_dataset` 和 `load_traces`：

```python
from ragreg import Evaluator, load_config, load_dataset, load_traces

samples = load_dataset("evals/sample_dataset.jsonl")
traces = load_traces("examples/traces/baseline.jsonl")
report = Evaluator(load_config("configs/example.yaml")).evaluate(
    samples, traces, run_name="baseline"
)
print(report["summary"]["passed"])  # 7
```

进程内回调使用 `CallbackAdapter`；已有 HTTP 服务使用 `HTTPRAGAdapter` 与 `collect_traces`：

```python
from ragreg.adapters import HTTPRAGAdapter, collect_traces

adapter = HTTPRAGAdapter("http://127.0.0.1:8000/rag", timeout=60)
traces = collect_traces(adapter, samples)
```

该 HTTP 客户端向**你提供的端点**发送 `id`、`question`、`question_type`、`tags`、`metadata`，期望响应为一个 trace JSON 对象；响应可省略 `sample_id`，适配器会按请求样本补齐。也可用 `ragreg collect --dataset ... --endpoint ... --output ...` 完成采集，并用可重复的 `--header 'Name=Value'` 传请求头。为避免 Authorization/Cookie 被转发到其他源，适配器禁用自动重定向，3xx 会作为适配器错误处理。响应体上限为 10 MiB，同时检查声明的 Content-Length 与实际读取字节（包括 chunked 响应）。

`ragreg serve` 是另一方向的接口：它把固定数据集暴露为 `GET /health` 与 `POST /v1/evaluate`，供本地开发联调。**内置 HTTP 服务仅供开发，不具备生产认证、TLS 或部署保障；它不是 RAG 聊天服务。**

## 评审、复现与边界

- 可用 `manual-template` 和 `run --manual-reviews` 附加人工评审；Python API 可传入实现 `Judge` 协议的自定义评审器。Judge 必须提供非空且 JSON 可序列化的 `model`、`prompt_version`、`judge_version` 元数据。评审结果均写入报告，**不会改变 `passed`、确定性 `quality_score` 或 CI 门禁**。
- CLI 单次报告记录包版本、UTC 时间、配置、输入路径与 SHA-256，以及 Judge 元数据；CLI 对比报告另记录基线/候选运行报告和可选配置的路径与 SHA-256。模型、prompt、检索器和索引版本需由调用方在轨迹 `metadata` 或 `source` 中记录；工具不会自动发现这些版本。
- `lexical_grounding` 只是答案词元在引用上下文中的覆盖率，**不是内置的真实语义忠实度评审**。默认低于阈值只警告；`enforce_faithfulness: true` 可将其变为规则失败，但仍不构成语义证明。

## 文档导航

- [架构与数据契约](docs/architecture.md)：流程图、完整输入字段、排序语义、失败阶段优先级、适配器、HTTP API 与复现记录。
- [字段速查（English）](docs/schema.md)：dataset、trace 与人工评审 JSONL 的紧凑字段参考。
- [RAG 接入指南（English）](docs/integration.md)：Python callback、已有 HTTP 端点与开发用评测服务。
- [评测与 CI 门禁](docs/evaluation.md)：指标公式、support、答案/引用/拒答/格式规则、版本差异、门禁和评审边界。
- [限制与适用边界](docs/limitations.md)：确定性代理指标的误报/漏报、比较前提、开发用 HTTP、示例数据解释。
- [示例数据说明](evals/README.md)与[示例数据许可](evals/DATA_LICENSE)：手工构造数据的范围与 CC0 1.0 许可。

详细限制请务必阅读：[docs/limitations.md](docs/limitations.md)。
