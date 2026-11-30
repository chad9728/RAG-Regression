"""Self-contained HTML reports with no JavaScript/CSS network dependencies."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any


STYLE = """
:root{--bg:#f5f7fb;--card:#fff;--ink:#172033;--muted:#657087;--line:#e3e8f0;--good:#137a52;--bad:#c33b4a;--warn:#a36500;--brand:#4056c5}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
main{max-width:1440px;margin:auto;padding:32px}h1{margin:0 0 6px;font-size:30px}h2{margin-top:32px}h3{margin:0}a{color:var(--brand)}.muted{color:var(--muted)}.banner{padding:12px 16px;border-radius:10px;margin:18px 0;background:#e9eefc}.banner.good{background:#e2f4eb;color:var(--good)}.banner.bad{background:#fde9ec;color:var(--bad)}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:12px}.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px;box-shadow:0 2px 8px #1c294005}.metric{font-size:25px;font-weight:700;margin-top:4px}.good{color:var(--good)}.bad{color:var(--bad)}.warn{color:var(--warn)}
.panel{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px;margin:14px 0;overflow:auto}table{border-collapse:collapse;width:100%;white-space:nowrap}th,td{text-align:left;padding:10px;border-bottom:1px solid var(--line);vertical-align:top}th{color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.03em}tr:last-child td{border-bottom:0}.pill{display:inline-block;border-radius:999px;padding:2px 9px;font-size:12px;font-weight:650;background:#edf0f6}.pill.good{background:#ddf3e8}.pill.bad{background:#fce4e8}.pill.warn{background:#fff0d3}.controls{display:flex;gap:10px;flex-wrap:wrap;margin:12px 0}input,select{font:inherit;padding:9px 11px;border:1px solid var(--line);border-radius:8px;background:#fff}input{min-width:280px;flex:1}details{white-space:normal}summary{cursor:pointer}.detail{min-width:420px;max-width:760px}.detail pre{white-space:pre-wrap;word-break:break-word;background:#f6f8fc;border-radius:8px;padding:10px;max-height:360px;overflow:auto}.bar-row{display:grid;grid-template-columns:110px 1fr 40px;align-items:center;gap:10px;margin:8px 0}.bar{height:10px;background:#edf0f6;border-radius:8px;overflow:hidden}.bar>span{display:block;height:100%;background:var(--brand)}code,pre{font-family:ui-monospace,SFMono-Regular,Menlo,monospace}footer{margin:32px 0;color:var(--muted)}@media(max-width:700px){main{padding:18px}.detail{min-width:75vw}th,td{padding:8px}}
"""

SCRIPT = """
const query = document.getElementById('query');
const status = document.getElementById('status');
function filterRows(){
  document.querySelectorAll('tbody tr[data-search]').forEach(row=>{
    const textMatch=!query||row.dataset.search.toLowerCase().includes(query.value.toLowerCase());
    const statusMatch=!status||status.value==='all'||row.dataset.status===status.value;
    row.hidden=!(textMatch&&statusMatch);
  });
}
if(query) query.addEventListener('input',filterRows);
if(status) status.addEventListener('change',filterRows);
"""


def esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def pretty(value: Any) -> str:
    return esc(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True))


def pct(value: float) -> str:
    return f"{value:.1%}"


def _page(title: str, body: str) -> str:
    return (
        "<!doctype html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
        f"<title>{esc(title)}</title><style>{STYLE}</style></head><body><main>{body}</main>"
        f"<script>{SCRIPT}</script></body></html>"
    )


def _card(label: str, value: Any, css: str = "") -> str:
    return f'<div class="card"><div class="muted">{esc(label)}</div><div class="metric {css}">{esc(value)}</div></div>'


def _pill(text: str, kind: str = "") -> str:
    return f'<span class="pill {kind}">{esc(text)}</span>'


def render_run_report(run: dict[str, Any]) -> str:
    summary = run["summary"]
    metrics = summary["metrics"]
    gates = run.get("gates")
    gate_html = ""
    if gates:
        gate_html = f'<div class="banner {"good" if gates["passed"] else "bad"}">CI 门禁：<b>{"通过" if gates["passed"] else "失败"}</b></div>'
        gate_html += '<div class="panel"><table><thead><tr><th>检查</th><th>实际</th><th>要求</th><th>结果</th></tr></thead><tbody>'
        for check in gates["checks"]:
            gate_html += (
                f'<tr><td><code>{esc(check["name"])}</code></td><td>{esc(check["actual"])}</td>'
                f'<td>{esc(check["expected"])}</td><td>{_pill("PASS" if check["passed"] else "FAIL", "good" if check["passed"] else "bad")}</td></tr>'
            )
        gate_html += "</tbody></table></div>"
    cards = "".join([
        _card("通过率", pct(metrics["pass_rate"]), "good" if metrics["pass_rate"] >= 0.8 else "warn"),
        _card(f'Recall@{run["config"]["k"]}', pct(metrics["recall_at_k"])),
        _card("MRR@K", pct(metrics["mrr"])),
        _card("nDCG@K", pct(metrics["ndcg_at_k"])),
        _card("答案正确率", pct(metrics["answer_accuracy"])),
        _card("引用通过率", pct(metrics["citation_accuracy"])),
        _card("P95 延迟", f'{summary["latency_ms"]["p95"]} ms'),
        _card("总成本", f'${summary["cost_usd"]["total"]:.6f}' if summary["cost_usd"]["total"] is not None else "未记录"),
    ])
    body = (
        f'<h1>RAG 回归报告 · {esc(run["run_name"])}</h1>'
        f'<div class="muted">{esc(run["created_at"])} · 共 {summary["total"]} 条 · '
        f'失败 {summary["failed"]} 条 · schema {esc(run["schema_version"])}</div>'
        f'{gate_html}<div class="cards">{cards}</div>'
    )
    body += '<h2>主要失败阶段</h2><div class="panel">'
    max_count = max(summary["failure_stages"].values(), default=1) or 1
    for stage, count in summary["failure_stages"].items():
        width = 100 * count / max_count
        body += f'<div class="bar-row"><span>{esc(stage)}</span><div class="bar"><span style="width:{width}%"></span></div><b>{count}</b></div>'
    body += "</div>"

    body += '<h2>分层指标</h2>'
    for slice_name, groups in run["slices"].items():
        body += f'<details class="panel" open><summary><b>{esc(slice_name)}</b></summary><table><thead><tr><th>分组</th><th>数量</th><th>通过率</th><th>Recall</th><th>MRR</th><th>答案</th><th>引用</th></tr></thead><tbody>'
        for value, group in groups.items():
            group_metrics = group["metrics"]
            body += (
                f'<tr><td>{esc(value)}</td><td>{group["total"]}</td><td>{pct(group_metrics["pass_rate"])}</td>'
                f'<td>{pct(group_metrics["recall_at_k"])}</td><td>{pct(group_metrics["mrr"])}</td>'
                f'<td>{pct(group_metrics["answer_accuracy"])}</td><td>{pct(group_metrics["citation_accuracy"])}</td></tr>'
            )
        body += "</tbody></table></details>"

    body += (
        '<h2>逐条结果</h2><div class="controls"><input id="query" placeholder="搜索问题、ID、文档或失败阶段" aria-label="搜索">'
        '<select id="status" aria-label="状态"><option value="all">全部状态</option><option value="pass">通过</option><option value="fail">失败</option></select></div>'
        '<div class="panel"><table><thead><tr><th>状态</th><th>样本与详情</th><th>类型</th><th>文档</th><th>难度</th><th>失败阶段</th><th>质量分</th></tr></thead><tbody>'
    )
    for case in run["cases"]:
        status = "pass" if case["passed"] else "fail"
        stage = case["failure_stage"] or "none"
        search = esc(" ".join([case["sample_id"], case["question"], case["document_id"], stage, " ".join(case["tags"])]).lower())
        detail = esc(json.dumps({
            "expected_answer": case["sample"]["expected_answer"],
            "relevant_evidence": case["sample"]["relevant_evidence"],
            "trace": case["trace"],
            "failure_checks": case["failure_checks"],
        }, ensure_ascii=False, indent=2))
        case_details = pretty({"checks": case["checks"], "manual_review": case["manual_review"], "judge_results": case["judge_results"]})
        body += (
            f'<tr data-search="{search}" data-status="{status}"><td>{_pill("PASS" if case["passed"] else "FAIL", "good" if case["passed"] else "bad")}</td>'
            f'<td><details class="detail"><summary><b>{esc(case["sample_id"])}</b> · {esc(case["question"])}</summary>'
            f'<pre>{detail}</pre><pre>{case_details}</pre></details></td>'
            f'<td>{esc(case["question_type"])}</td><td>{esc(case["document_id"])}</td><td>{esc(case["difficulty"])}</td>'
            f'<td>{_pill(stage, "bad" if stage != "none" else "good")}</td><td>{case["quality_score"]:.3f}</td></tr>'
        )
    body += "</tbody></table></div>"
    body += f'<h2>复现信息</h2><div class="panel"><pre>{pretty({"source": run["source"], "config": run["config"], "judge_metadata": run["judge_metadata"]})}</pre></div>'
    body += '<footer>由 RAG-Regression 生成。词汇证据覆盖不是语义忠实度证明；LLM 与人工评审单独展示，不覆盖确定性检查。</footer>'
    return _page(f'RAG Regression · {run["run_name"]}', body)


def render_comparison_report(comparison: dict[str, Any]) -> str:
    summary = comparison["summary"]
    cards = "".join([
        _card("新增失败", summary["new_failures_count"], "bad" if summary["new_failures_count"] else "good"),
        _card("已修复", summary["fixed_count"], "good"),
        _card("持续失败", summary["persistent_failures_count"], "warn"),
        _card("质量改善", summary["improved_count"], "good"),
        _card("质量退化", summary["worsened_count"], "bad" if summary["worsened_count"] else "good"),
    ])
    gates = comparison.get("gates")
    gate_html = ""
    if gates:
        gate_html = f'<div class="banner {"good" if gates["passed"] else "bad"}">CI 门禁：<b>{"通过" if gates["passed"] else "失败"}</b></div>'
        gate_html += '<div class="panel"><table><thead><tr><th>检查</th><th>实际</th><th>要求</th><th>结果</th></tr></thead><tbody>'
        for check in gates["checks"]:
            gate_html += f'<tr><td><code>{esc(check["name"])}</code></td><td>{esc(check["actual"])}</td><td>{esc(check["expected"])}</td><td>{_pill("PASS" if check["passed"] else "FAIL", "good" if check["passed"] else "bad")}</td></tr>'
        gate_html += "</tbody></table></div>"
    body = (
        f'<h1>RAG 版本对比</h1><div class="muted"><b>{esc(comparison["baseline_run"])}</b> → '
        f'<b>{esc(comparison["candidate_run"])}</b> · {summary["total"]} 条对齐样本</div>{gate_html}<div class="cards">{cards}</div>'
    )
    body += '<h2>总体指标变化</h2><div class="panel"><table><thead><tr><th>指标</th><th>基线</th><th>候选</th><th>变化</th></tr></thead><tbody>'
    for metric, values in summary["metric_deltas"].items():
        delta = values["delta"]
        body += (
            f'<tr><td><code>{esc(metric)}</code></td><td>{values["baseline"]:.4f}</td><td>{values["candidate"]:.4f}</td>'
            f'<td class="{"good" if delta > 0 else "bad" if delta < 0 else "muted"}">{delta:+.4f}</td></tr>'
        )
    body += '</tbody></table></div><p class="muted">总体均值可能掩盖局部退化，请优先检查“新增失败”和“质量退化”，再查看各切片报告。</p>'
    titles = {
        "new_failures": "新增失败（基线通过 → 候选失败）",
        "fixed": "已修复（基线失败 → 候选通过）",
        "persistent_failures": "持续失败",
        "worsened": "质量分下降",
        "improved": "质量分上升",
        "stable_passes": "持续通过",
    }
    for name, title in titles.items():
        changes = comparison["changes"][name]
        body += f'<details class="panel" {"open" if name in {"new_failures", "fixed"} else ""}><summary><b>{esc(title)}</b> · {len(changes)}</summary>'
        if not changes:
            body += '<p class="muted">无样本</p></details>'
            continue
        body += '<table><thead><tr><th>ID</th><th>问题</th><th>类型</th><th>基线</th><th>候选</th><th>质量分变化</th></tr></thead><tbody>'
        for change in changes:
            before = "PASS" if change["baseline_passed"] else change["baseline_failure_stage"]
            after = "PASS" if change["candidate_passed"] else change["candidate_failure_stage"]
            delta = change["quality_delta"]
            body += (
                f'<tr><td>{esc(change["sample_id"])}</td><td>{esc(change["question"])}</td><td>{esc(change["question_type"])}</td>'
                f'<td>{esc(before)}</td><td>{esc(after)}</td><td class="{"good" if delta > 0 else "bad" if delta < 0 else ""}">{delta:+.3f}</td></tr>'
            )
        body += "</tbody></table></details>"
    if comparison.get("source"):
        body += f'<details class="panel"><summary><b>复现信息</b></summary><pre>{pretty(comparison["source"])}</pre></details>'
    body += '<footer>由 RAG-Regression 生成 · 样本按 sample_id 和内容对齐，并校验数据集哈希与评测配置。</footer>'
    return _page("RAG Regression · Comparison", body)


def write_html(path: str | Path, content: str) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
