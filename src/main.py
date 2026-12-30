"""Apify Actor entry point for Unified Multi-ATS Job Intelligence Scraper."""

from __future__ import annotations

import asyncio
import json
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    from apify import Actor
except ImportError:  # pragma: no cover - enables standalone local CLI execution
    Actor = None  # type: ignore

from .detector import parse_target
from .providers import HttpFetcher, fetch_jobs_for_target

PPE_EVENT_NAME = "job-extracted"


def _parse_iso_datetime(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    text = value.strip()
    if not text:
        return None
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def matches_filters(job: Dict[str, Any], cfg: Dict[str, Any]) -> bool:
    """Apply user-specified filters BEFORE pushing/charging so users never pay for unwanted rows."""
    title_lower = (job.get("title") or "").lower()
    desc_lower = (job.get("descriptionText") or job.get("aiMarkdown") or "").lower()
    skills_lower = " ".join(job.get("skills") or []).lower()
    searchable = f"{title_lower}\n{skills_lower}\n{desc_lower}"

    keywords = [k.strip().lower() for k in (cfg.get("keywords") or []) if isinstance(k, str) and k.strip()]
    if keywords and not any(k in searchable for k in keywords):
        return False

    exclude_keywords = [
        k.strip().lower() for k in (cfg.get("excludeKeywords") or []) if isinstance(k, str) and k.strip()
    ]
    if exclude_keywords and any(k in title_lower for k in exclude_keywords):
        return False

    locations = [l.strip().lower() for l in (cfg.get("locations") or []) if isinstance(l, str) and l.strip()]
    if locations:
        loc_blob = " ".join([job.get("location") or "", *(job.get("allLocations") or [])]).lower()
        if not any(loc in loc_blob for loc in locations):
            return False

    work_modes = [w.strip().lower() for w in (cfg.get("workModes") or []) if isinstance(w, str) and w.strip()]
    if work_modes and job.get("workMode") not in work_modes:
        return False

    departments = [d.strip().lower() for d in (cfg.get("departments") or []) if isinstance(d, str) and d.strip()]
    if departments and job.get("departmentNormalized") not in departments:
        return False

    seniority_levels = [
        s.strip().lower() for s in (cfg.get("seniorityLevels") or []) if isinstance(s, str) and s.strip()
    ]
    if seniority_levels and job.get("seniority") not in seniority_levels:
        return False

    if cfg.get("onlyWithSalary") and not job.get("hasSalary"):
        return False

    min_salary = cfg.get("minSalary")
    if isinstance(min_salary, (int, float)) and min_salary > 0:
        sal_max = job.get("salaryMax") or job.get("salaryMin")
        if not job.get("hasSalary") or sal_max is None or float(sal_max) < float(min_salary):
            return False

    days_limit = cfg.get("publishedWithinDays")
    if isinstance(days_limit, int) and days_limit > 0:
        pub_dt = _parse_iso_datetime(job.get("publishedAt"))
        if pub_dt is not None:
            cutoff = datetime.now(tz=timezone.utc) - timedelta(days=days_limit)
            if pub_dt < cutoff:
                return False

    return True


def build_hiring_summary(
    jobs: List[Dict[str, Any]],
    per_target_stats: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Build a B2B hiring-signal summary stored in Key-Value Store (`SUMMARY`)."""
    total = len(jobs)
    ats_counts = Counter(j.get("ats") for j in jobs)
    dept_counts = Counter(j.get("departmentNormalized") for j in jobs)
    work_mode_counts = Counter(j.get("workMode") for j in jobs)
    seniority_counts = Counter(j.get("seniority") for j in jobs)
    skill_counts = Counter(skill for j in jobs for skill in (j.get("skills") or []))
    with_salary = sum(1 for j in jobs if j.get("hasSalary"))

    return {
        "totalJobsExtracted": total,
        "salaryTransparencyRate": round((with_salary / total) * 100, 1) if total else 0.0,
        "remoteShareRate": round((work_mode_counts.get("remote", 0) / total) * 100, 1) if total else 0.0,
        "byAts": dict(ats_counts),
        "byDepartment": dict(dept_counts.most_common()),
        "byWorkMode": dict(work_mode_counts),
        "bySeniority": dict(seniority_counts),
        "topSkills": [{"skill": s, "count": c} for s, c in skill_counts.most_common(20)],
        "targets": per_target_stats,
        "generatedAt": datetime.now(tz=timezone.utc).isoformat().replace("+00:00", "Z"),
    }


async def run_pipeline(
    actor_input: Dict[str, Any],
    *,
    push_fn: Any = None,
    log_fn: Any = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Core scraping + filtering + enrichment pipeline (works identically on Apify Cloud and locally)."""
    log = log_fn or (lambda msg: print(msg, flush=True))

    raw_targets = actor_input.get("targets") or []
    if isinstance(raw_targets, str):
        raw_targets = [raw_targets]
    if not raw_targets:
        raw_targets = [
            "https://boards.greenhouse.io/anthropic",
            "https://jobs.lever.co/palantir",
            "https://jobs.ashbyhq.com/linear",
        ]

    max_jobs_per_company = int(actor_input.get("maxJobsPerCompany") or 100)
    max_total_jobs = int(actor_input.get("maxTotalJobs") or 500)
    include_description = bool(actor_input.get("includeDescription", True))
    include_html = bool(actor_input.get("includeHtml", False))
    include_ai_markdown = bool(actor_input.get("includeAiMarkdown", True))
    fetch_workday_details = bool(actor_input.get("fetchWorkdayDetails", True))
    workday_search = " ".join(actor_input.get("keywords") or [])[:80] if actor_input.get("keywords") else ""

    all_pushed: List[Dict[str, Any]] = []
    seen_keys: set[str] = set()
    per_target_stats: List[Dict[str, Any]] = []
    budget_reached = False

    async with HttpFetcher(timeout=25.0, max_retries=2) as fetcher:
        for raw in raw_targets:
            if budget_reached or (max_total_jobs > 0 and len(all_pushed) >= max_total_jobs):
                break

            target = parse_target(str(raw))
            if target is None:
                log(f"[SKIP] Could not parse target: {raw}")
                per_target_stats.append({"input": raw, "status": "invalid_input", "extracted": 0})
                continue

            log(f"[FETCH] Resolving & scraping: {raw} (detected={target.ats}, slug={target.company_slug})")
            try:
                resolved, jobs = await fetch_jobs_for_target(
                    fetcher,
                    target,
                    workday_search_text=workday_search,
                    max_workday_jobs=max_jobs_per_company if max_jobs_per_company > 0 else 200,
                    fetch_workday_details=fetch_workday_details,
                    include_description=include_description,
                    include_html=include_html,
                    include_ai_markdown=include_ai_markdown,
                )
            except Exception as err:
                log(f"[ERROR] Failed scraping {raw}: {err}")
                per_target_stats.append({"input": raw, "status": "error", "error": str(err), "extracted": 0})
                continue

            if resolved is None:
                log(f"[NOT_FOUND] No public Greenhouse/Lever/Ashby board matched slug: {raw}")
                per_target_stats.append({"input": raw, "status": "not_found", "extracted": 0})
                continue

            # Filter, deduplicate, and enforce per-company + global caps
            filtered_for_company: List[Dict[str, Any]] = []
            for job in jobs:
                dedup_key = f"{job['ats']}:{job['companySlug']}:{job['jobId']}"
                if dedup_key in seen_keys:
                    continue
                if not matches_filters(job, actor_input):
                    continue
                seen_keys.add(dedup_key)
                filtered_for_company.append(job)
                if max_jobs_per_company > 0 and len(filtered_for_company) >= max_jobs_per_company:
                    break

            pushed_count = 0
            for job in filtered_for_company:
                if max_total_jobs > 0 and len(all_pushed) >= max_total_jobs:
                    break
                if push_fn is not None:
                    limit_hit = await push_fn(job)
                    if limit_hit:
                        budget_reached = True
                        log("[BUDGET] User max charge limit reached; stopping cleanly.")
                        break
                all_pushed.append(job)
                pushed_count += 1

            log(
                f"[OK] {resolved.ats}:{resolved.company_slug} -> fetched={len(jobs)}, matched_and_pushed={pushed_count}"
            )
            per_target_stats.append(
                {
                    "input": raw,
                    "ats": resolved.ats,
                    "companySlug": resolved.company_slug,
                    "status": "ok",
                    "totalFoundOnBoard": len(jobs),
                    "extracted": pushed_count,
                }
            )

    summary = build_hiring_summary(all_pushed, per_target_stats)
    return all_pushed, summary


async def main() -> None:
    """Apify Actor async main."""
    if Actor is None:
        raise RuntimeError("apify package is not installed. Run with --local-input for local CLI mode.")

    async with Actor:
        actor_input = await Actor.get_input() or {}
        Actor.log.info(f"Starting Unified Multi-ATS Job Intelligence Scraper with input keys: {list(actor_input.keys())}")

        async def _push_and_charge(job: Dict[str, Any]) -> bool:
            # Push item and charge Pay-Per-Event (`job-extracted`); gracefully stop if user budget cap hit
            charge_result = await Actor.push_data(job, charged_event_name=PPE_EVENT_NAME)
            if charge_result is not None and getattr(charge_result, "event_charge_limit_reached", False):
                return True
            return False

        _, summary = await run_pipeline(
            actor_input,
            push_fn=_push_and_charge,
            log_fn=Actor.log.info,
        )
        await Actor.set_value("SUMMARY", summary)
        Actor.log.info(
            f"Run complete: extracted {summary['totalJobsExtracted']} jobs "
            f"(salary coverage={summary['salaryTransparencyRate']}%, remote={summary['remoteShareRate']}%)."
        )


def _run_local_cli() -> None:
    """Standalone local runner for quick verification without Apify Cloud."""
    args = sys.argv[1:]
    cfg: Dict[str, Any] = {}
    out_path: Optional[Path] = None
    if "--local-input" in args:
        idx = args.index("--local-input")
        cfg = json.loads(Path(args[idx + 1]).read_text(encoding="utf-8"))
    if "--out" in args:
        idx = args.index("--out")
        out_path = Path(args[idx + 1])

    jobs, summary = asyncio.run(run_pipeline(cfg))
    print("\n=== HIRING INTELLIGENCE SUMMARY ===")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    if out_path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps({"summary": summary, "jobs": jobs}, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Saved {len(jobs)} jobs to {out_path}")


if __name__ == "__main__":
    if "--local-input" in sys.argv or Actor is None:
        _run_local_cli()
    else:
        asyncio.run(main())
