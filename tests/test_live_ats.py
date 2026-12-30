"""Unit + live end-to-end verification for Unified Multi-ATS Job Intelligence Scraper."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.detector import parse_target  # noqa: E402
from src.enricher import (  # noqa: E402
    classify_seniority,
    classify_work_mode,
    extract_salary,
    extract_skills,
    html_to_clean_text,
    normalize_department,
)
from src.main import matches_filters, run_pipeline  # noqa: E402


def test_actor_json_schemas() -> None:
    for rel in (".actor/actor.json", ".actor/input_schema.json", ".actor/dataset_schema.json"):
        data = json.loads((ROOT / rel).read_text(encoding="utf-8"))
        assert isinstance(data, dict), f"{rel} must be a JSON object"
    print("[PASS] Apify .actor JSON schemas valid")


def test_detector() -> None:
    cases = [
        ("https://boards.greenhouse.io/stripe", "greenhouse", "stripe", "us", None),
        ("https://job-boards.greenhouse.io/anthropic/jobs/123", "greenhouse", "anthropic", "us", None),
        ("https://boards.greenhouse.io/embed/job_board?for=figma", "greenhouse", "figma", "us", None),
        ("greenhouse:cloudflare", "greenhouse", "cloudflare", "us", None),
        ("https://jobs.lever.co/palantir", "lever", "palantir", "us", None),
        ("https://jobs.eu.lever.co/mistral", "lever", "mistral", "eu", None),
        ("lever-eu:mistral", "lever", "mistral", "eu", None),
        ("https://jobs.ashbyhq.com/linear", "ashby", "linear", "us", None),
        ("ashby:openai", "ashby", "openai", "us", None),
        (
            "https://nvidia.wd5.myworkdayjobs.com/en-US/NVIDIAExternalCareerSite",
            "workday",
            "nvidia",
            "us",
            "NVIDIAExternalCareerSite",
        ),
        ("linear", "auto", "linear", "us", None),
    ]
    for raw, exp_ats, exp_slug, exp_region, exp_site in cases:
        t = parse_target(raw)
        assert t is not None, f"Failed to parse {raw}"
        assert t.ats == exp_ats, f"{raw}: got ats={t.ats}, expected {exp_ats}"
        assert t.company_slug == exp_slug, f"{raw}: got slug={t.company_slug}, expected {exp_slug}"
        assert t.api_region == exp_region, f"{raw}: got region={t.api_region}, expected {exp_region}"
        assert t.workday_site == exp_site, f"{raw}: got site={t.workday_site}, expected {exp_site}"
    print("[PASS] Detector unit tests (11 cases)")


def test_enricher() -> None:
    clean = html_to_clean_text("&lt;p&gt;We are hiring!&lt;/p&gt;&lt;ul&gt;&lt;li&gt;Python &amp; Rust&lt;/li&gt;&lt;/ul&gt;")
    assert "We are hiring!" in clean and "- Python & Rust" in clean, f"Unexpected clean text: {clean!r}"

    sal = extract_salary("Annual base compensation range is $180,000 - $240,000 per year plus equity.")
    assert sal["hasSalary"] and sal["salaryMin"] == 180000 and sal["salaryMax"] == 240000 and sal["salaryCurrency"] == "USD"

    sal_k = extract_salary("Salary band: £75k - £95k annually.")
    assert sal_k["hasSalary"] and sal_k["salaryMin"] == 75000 and sal_k["salaryMax"] == 95000 and sal_k["salaryCurrency"] == "GBP"

    false_pos = extract_salary("We recently raised $50,000,000 - $80,000,000 Series B funding.")
    assert not false_pos["hasSalary"], f"Funding false positive leaked: {false_pos}"

    assert classify_work_mode("Hybrid", "SF", "Engineer", "") == "hybrid"
    assert classify_work_mode(None, "Remote - US", "Engineer", "") == "remote"
    assert classify_seniority("Staff Machine Learning Engineer") == "staff_principal"
    assert classify_seniority("VP of Sales") == "director_vp"
    assert normalize_department("Applied Research", "LLM Research Scientist") == "ai_ml"
    assert normalize_department("Sales", "Account Executive, AI Native") == "sales"
    assert normalize_department("Legal", "AI Policy Counsel") == "legal"
    skills = extract_skills("Senior Backend Engineer", "We use Python, Kubernetes, PostgreSQL, AWS and PyTorch.")
    assert {"Python", "Kubernetes", "PostgreSQL", "AWS", "PyTorch"}.issubset(set(skills))
    print("[PASS] Enricher unit tests")


def test_filters() -> None:
    sample_job = {
        "title": "Senior Python AI Engineer",
        "descriptionText": "Build LLM RAG pipelines with Kubernetes.",
        "skills": ["Python", "LLM / GenAI", "RAG", "Kubernetes"],
        "location": "Remote, US",
        "allLocations": ["Remote, US"],
        "workMode": "remote",
        "departmentNormalized": "ai_ml",
        "seniority": "senior",
        "hasSalary": True,
        "salaryMin": 200000,
        "salaryMax": 260000,
    }
    assert matches_filters(sample_job, {"keywords": ["python"], "workModes": ["remote"], "onlyWithSalary": True, "minSalary": 220000})
    assert not matches_filters(sample_job, {"excludeKeywords": ["senior"]})
    assert not matches_filters(sample_job, {"minSalary": 300000})
    print("[PASS] Pre-charge filter unit tests")


async def test_live_all_four_ats() -> None:
    pushed_records = []

    async def mock_push(job):
        pushed_records.append(job)
        return False

    cfg = {
        "targets": [
            "https://boards.greenhouse.io/anthropic",
            "https://jobs.lever.co/palantir",
            "https://jobs.ashbyhq.com/openai",
            "https://nvidia.wd5.myworkdayjobs.com/en-US/NVIDIAExternalCareerSite",
            "linear",  # tests bare-slug auto-detection -> Ashby
        ],
        "maxJobsPerCompany": 5,
        "maxTotalJobs": 30,
        "fetchWorkdayDetails": True,
        "includeDescription": True,
        "includeAiMarkdown": True,
    }
    jobs, summary = await run_pipeline(cfg, push_fn=mock_push)
    print("\n=== LIVE E2E SUMMARY ===")
    print(json.dumps(summary, indent=2, ensure_ascii=False))

    assert len(jobs) == len(pushed_records) >= 20, f"Expected >=20 jobs across 5 targets, got {len(jobs)}"
    by_ats = summary["byAts"]
    for ats in ("greenhouse", "lever", "ashby", "workday"):
        assert by_ats.get(ats, 0) > 0, f"Missing live jobs from {ats}: {by_ats}"

    # Verify bare slug 'linear' auto-detected to ashby
    linear_stat = [t for t in summary["targets"] if t["input"] == "linear"][0]
    assert linear_stat["status"] == "ok" and linear_stat["ats"] == "ashby", f"Auto-detect failed: {linear_stat}"

    # Verify AI markdown & salary extraction worked on real live jobs
    assert any(j["hasSalary"] for j in jobs), "Expected at least one live job with extracted salary"
    assert all(bool(j.get("aiMarkdown")) for j in jobs), "Every job should include aiMarkdown"
    assert all(bool(j.get("applyUrl")) for j in jobs), "Every job should include applyUrl"

    # Also test budget cap stop behavior
    cap_count = 0

    async def cap_push(job):
        nonlocal cap_count
        cap_count += 1
        return cap_count >= 3

    capped_jobs, _ = await run_pipeline(
        {"targets": ["https://jobs.ashbyhq.com/linear"], "maxJobsPerCompany": 10},
        push_fn=cap_push,
    )
    assert cap_count == 3 and len(capped_jobs) == 2, f"Budget cap stop mismatch: cap_count={cap_count}, len={len(capped_jobs)}"

    # Print one enriched sample item (truncated description) for inspection
    sample_with_sal = next((j for j in jobs if j["hasSalary"]), jobs[0])
    preview = dict(sample_with_sal)
    preview["descriptionText"] = (preview.get("descriptionText") or "")[:180] + "..."
    preview["aiMarkdown"] = (preview.get("aiMarkdown") or "")[:220] + "..."
    print("\n=== LIVE ENRICHED SAMPLE JOB ===")
    print(json.dumps(preview, indent=2, ensure_ascii=False))
    print("\n[PASS] ALL LIVE 4-ATS + AUTO-DETECT + BUDGET-CAP TESTS PASSED!")


if __name__ == "__main__":
    test_actor_json_schemas()
    test_detector()
    test_enricher()
    test_filters()
    asyncio.run(test_live_all_four_ats())
