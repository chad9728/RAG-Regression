import json
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1]


def test_release_files_exist():
    required = [
        "README.md", "README.zh-CN.md", "LICENSE", "pyproject.toml",
        "CONTRIBUTING.md", "CODE_OF_CONDUCT.md", "CHANGELOG.md", "ROADMAP.md",
        "docs/architecture.md", "docs/evaluation.md", "docs/limitations.md",
        "docs/assets/rag-regression-banner.png",
        "evals/sample_dataset.jsonl", "evals/DATA_LICENSE",
        ".github/workflows/ci.yml",
    ]
    assert not [name for name in required if not (ROOT / name).is_file()]


def test_markdown_local_links_resolve():
    documents = [ROOT / "README.md", ROOT / "README.zh-CN.md", *ROOT.glob("docs/*.md"), *ROOT.glob("evals/*.md")]
    broken = []
    for document in documents:
        text = document.read_text(encoding="utf-8")
        assert text.count("```") % 2 == 0, f"unclosed code fence: {document}"
        markdown_targets = re.findall(r"\[[^]]*\]\(([^)]+)\)", text)
        html_targets = re.findall(r"(?:href|src)=\"([^\"]+)\"", text)
        for target in [*markdown_targets, *html_targets]:
            if target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            relative = target.split("#", 1)[0]
            if relative and not (document.parent / relative).resolve().exists():
                broken.append(f"{document.relative_to(ROOT)} -> {target}")
    assert not broken, "\n".join(broken)


def test_checked_in_reports_match_public_claims_and_are_standalone():
    baseline = json.loads((ROOT / "examples/reports/baseline/run.json").read_text())
    candidate = json.loads((ROOT / "examples/reports/candidate/run.json").read_text())
    comparison = json.loads((ROOT / "examples/reports/comparison/comparison.json").read_text())
    assert baseline["summary"]["passed"] == 7
    assert candidate["summary"]["passed"] == 8
    assert comparison["summary"]["new_failures_count"] == 3
    assert comparison["summary"]["fixed_count"] == 4
    assert comparison["summary"]["persistent_failures_count"] == 1
    assert comparison["gates"]["passed"] is False
    for path in ROOT.glob("examples/reports/*/report.html"):
        report = path.read_text(encoding="utf-8")
        assert "<meta name=\"viewport\"" in report
        assert "https://" not in report
        assert "RAG-Regression" in report
