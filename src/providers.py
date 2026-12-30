"""Async HTTP providers for Greenhouse, Lever (US & EU), Ashby, and Workday public ATS endpoints."""

from __future__ import annotations

import asyncio
import json
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

try:
    import httpx
except ImportError:  # pragma: no cover - stdlib fallback for local verification without venv
    httpx = None  # type: ignore

from .detector import AtsTarget
from .enricher import (
    build_ai_markdown,
    classify_seniority,
    classify_work_mode,
    extract_salary,
    extract_skills,
    html_to_clean_text,
    normalize_department,
)

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; UnifiedATSJobBot/1.0; +https://apify.com)",
    "Accept": "application/json, text/plain, */*",
}


class HttpFetcher:
    """Lightweight async JSON HTTP client using httpx (with stdlib urllib fallback)."""

    def __init__(self, timeout: float = 20.0, max_retries: int = 2) -> None:
        self.timeout = timeout
        self.max_retries = max_retries
        self._client: Any = None

    async def __aenter__(self) -> "HttpFetcher":
        if httpx is not None:
            self._client = httpx.AsyncClient(
                timeout=self.timeout,
                headers=DEFAULT_HEADERS,
                follow_redirects=True,
                limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
            )
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def request_json(
        self,
        url: str,
        method: str = "GET",
        json_body: Optional[Dict[str, Any]] = None,
        allow_404: bool = False,
    ) -> Optional[Any]:
        last_err: Optional[Exception] = None
        for attempt in range(self.max_retries + 1):
            try:
                if self._client is not None:
                    resp = await self._client.request(method, url, json=json_body)
                    if allow_404 and resp.status_code in (400, 404):
                        return None
                    if resp.status_code in (429, 500, 502, 503, 504) and attempt < self.max_retries:
                        await asyncio.sleep(0.8 * (2**attempt))
                        continue
                    resp.raise_for_status()
                    return resp.json()
                return await asyncio.to_thread(self._urllib_json, url, method, json_body, allow_404)
            except Exception as err:
                last_err = err
                if attempt < self.max_retries:
                    await asyncio.sleep(0.8 * (2**attempt))
        if allow_404:
            return None
        raise RuntimeError(f"HTTP {method} {url} failed: {last_err}") from last_err

    def _urllib_json(
        self,
        url: str,
        method: str,
        json_body: Optional[Dict[str, Any]],
        allow_404: bool,
    ) -> Optional[Any]:
        headers = dict(DEFAULT_HEADERS)
        data = None
        if json_body is not None:
            data = json.dumps(json_body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            if allow_404 and err.code in (400, 404):
                return None
            raise


def _to_iso_date(val: Any) -> Optional[str]:
    if val is None or val == "":
        return None
    if isinstance(val, (int, float)):
        # Lever uses epoch milliseconds
        ts = val / 1000.0 if val > 1e11 else float(val)
        return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat().replace("+00:00", "Z")
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return None
        return s
    return None


def _finalize_job(
    *,
    ats: str,
    job_id: str,
    company: str,
    company_slug: str,
    title: str,
    department: Optional[str],
    team: Optional[str],
    location: Optional[str],
    all_locations: List[str],
    explicit_workplace: Optional[str],
    employment_type: Optional[str],
    published_at: Optional[str],
    updated_at: Optional[str],
    job_url: Optional[str],
    apply_url: Optional[str],
    description_text: str,
    description_html: Optional[str],
    include_html: bool,
    include_description: bool,
    include_ai_markdown: bool,
    salary_kwargs: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    salary_info = extract_salary(description_text, **(salary_kwargs or {}))
    work_mode = classify_work_mode(explicit_workplace, location, title, description_text)
    seniority = classify_seniority(title)
    dept_norm = normalize_department(department or team, title)
    skills = extract_skills(title, description_text)

    record: Dict[str, Any] = {
        "ats": ats,
        "jobId": str(job_id),
        "company": company or company_slug,
        "companySlug": company_slug,
        "title": title,
        "department": department or team or None,
        "departmentNormalized": dept_norm,
        "team": team or None,
        "seniority": seniority,
        "location": location or None,
        "allLocations": [loc for loc in dict.fromkeys(all_locations) if loc],
        "workMode": work_mode,
        "employmentType": employment_type or None,
        **salary_info,
        "skills": skills,
        "publishedAt": _to_iso_date(published_at),
        "updatedAt": _to_iso_date(updated_at),
        "jobUrl": job_url or apply_url,
        "applyUrl": apply_url or job_url,
        "scrapedAt": datetime.now(tz=timezone.utc).isoformat().replace("+00:00", "Z"),
    }

    if include_description:
        record["descriptionText"] = description_text
    if include_html and description_html:
        record["descriptionHtml"] = description_html
    if include_ai_markdown:
        # Temporarily ensure descriptionText available for markdown builder
        temp_for_md = dict(record)
        temp_for_md["descriptionText"] = description_text
        record["aiMarkdown"] = build_ai_markdown(temp_for_md)

    return record


async def resolve_auto_target(fetcher: HttpFetcher, target: AtsTarget) -> Optional[AtsTarget]:
    """Auto-detect which ATS hosts a bare company slug by probing Greenhouse, Ashby, and Lever in parallel."""
    if target.ats != "auto":
        return target
    slug = target.company_slug

    async def _check_greenhouse() -> Optional[AtsTarget]:
        data = await fetcher.request_json(
            f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs", allow_404=True
        )
        if isinstance(data, dict) and isinstance(data.get("jobs"), list):
            return AtsTarget(raw_input=target.raw_input, ats="greenhouse", company_slug=slug)
        return None

    async def _check_ashby() -> Optional[AtsTarget]:
        data = await fetcher.request_json(
            f"https://api.ashbyhq.com/posting-api/job-board/{slug}", allow_404=True
        )
        if isinstance(data, dict) and isinstance(data.get("jobs"), list):
            return AtsTarget(raw_input=target.raw_input, ats="ashby", company_slug=slug)
        return None

    async def _check_lever_us() -> Optional[AtsTarget]:
        data = await fetcher.request_json(
            f"https://api.lever.co/v0/postings/{slug}?mode=json&limit=1", allow_404=True
        )
        if isinstance(data, list) and len(data) > 0:
            return AtsTarget(raw_input=target.raw_input, ats="lever", company_slug=slug, api_region="us")
        return None

    async def _check_lever_eu() -> Optional[AtsTarget]:
        data = await fetcher.request_json(
            f"https://api.eu.lever.co/v0/postings/{slug}?mode=json&limit=1", allow_404=True
        )
        if isinstance(data, list) and len(data) > 0:
            return AtsTarget(raw_input=target.raw_input, ats="lever", company_slug=slug, api_region="eu")
        return None

    results = await asyncio.gather(
        _check_greenhouse(),
        _check_ashby(),
        _check_lever_us(),
        _check_lever_eu(),
        return_exceptions=True,
    )
    for res in results:
        if isinstance(res, AtsTarget):
            return res
    return None


async def fetch_greenhouse(
    fetcher: HttpFetcher,
    target: AtsTarget,
    *,
    include_description: bool,
    include_html: bool,
    include_ai_markdown: bool,
) -> List[Dict[str, Any]]:
    content_flag = "true" if (include_description or include_html or include_ai_markdown) else "true"
    url = f"https://boards-api.greenhouse.io/v1/boards/{target.company_slug}/jobs?content={content_flag}"
    data = await fetcher.request_json(url)
    raw_jobs = (data or {}).get("jobs", []) if isinstance(data, dict) else []

    jobs: List[Dict[str, Any]] = []
    for item in raw_jobs:
        depts = [d.get("name") for d in (item.get("departments") or []) if isinstance(d, dict) and d.get("name")]
        offices = [o.get("name") for o in (item.get("offices") or []) if isinstance(o, dict) and o.get("name")]
        loc_name = (item.get("location") or {}).get("name") if isinstance(item.get("location"), dict) else None
        all_locs = [loc_name] if loc_name else []
        all_locs.extend(offices)

        raw_html = item.get("content") or ""
        desc_text = html_to_clean_text(raw_html)
        company_name = item.get("company_name") or target.company_slug.title()

        jobs.append(
            _finalize_job(
                ats="greenhouse",
                job_id=str(item.get("id") or item.get("internal_job_id") or ""),
                company=company_name,
                company_slug=target.company_slug,
                title=(item.get("title") or "").strip(),
                department=depts[0] if depts else None,
                team=depts[1] if len(depts) > 1 else None,
                location=loc_name,
                all_locations=all_locs,
                explicit_workplace=None,
                employment_type=None,
                published_at=item.get("first_published") or item.get("updated_at"),
                updated_at=item.get("updated_at"),
                job_url=item.get("absolute_url"),
                apply_url=item.get("absolute_url"),
                description_text=desc_text,
                description_html=raw_html if include_html else None,
                include_html=include_html,
                include_description=include_description,
                include_ai_markdown=include_ai_markdown,
            )
        )
    return jobs


async def fetch_lever(
    fetcher: HttpFetcher,
    target: AtsTarget,
    *,
    include_description: bool,
    include_html: bool,
    include_ai_markdown: bool,
) -> List[Dict[str, Any]]:
    base = "https://api.eu.lever.co" if target.api_region == "eu" else "https://api.lever.co"
    url = f"{base}/v0/postings/{target.company_slug}?mode=json"
    raw_jobs = await fetcher.request_json(url)
    if not isinstance(raw_jobs, list):
        return []

    jobs: List[Dict[str, Any]] = []
    for item in raw_jobs:
        cats = item.get("categories") or {}
        loc = cats.get("location")
        all_locs = list(cats.get("allLocations") or [])
        if loc and loc not in all_locs:
            all_locs.insert(0, loc)

        # Build comprehensive clean text from Lever's structured sections
        sections: List[str] = []
        if item.get("descriptionPlain"):
            sections.append(item["descriptionPlain"].strip())
        for lst in item.get("lists") or []:
            if isinstance(lst, dict):
                heading = (lst.get("text") or "").strip()
                body = html_to_clean_text(lst.get("content") or "")
                if heading:
                    sections.append(f"{heading}\n{body}" if body else heading)
                elif body:
                    sections.append(body)
        if item.get("additionalPlain"):
            sections.append(item["additionalPlain"].strip())
        desc_text = "\n\n".join(s for s in sections if s).strip()

        raw_html = (item.get("description") or "") + "\n" + (item.get("additional") or "")
        sal = item.get("salaryRange") or {}
        salary_kwargs: Dict[str, Any] = {}
        if isinstance(sal, dict) and (sal.get("min") is not None or sal.get("max") is not None):
            salary_kwargs = {
                "structured_min": sal.get("min"),
                "structured_max": sal.get("max"),
                "structured_currency": sal.get("currency"),
                "structured_period": sal.get("interval"),
            }

        jobs.append(
            _finalize_job(
                ats="lever",
                job_id=str(item.get("id") or ""),
                company=target.company_slug.title(),
                company_slug=target.company_slug,
                title=(item.get("text") or "").strip(),
                department=cats.get("department") or cats.get("team"),
                team=cats.get("team"),
                location=loc,
                all_locations=all_locs,
                explicit_workplace=item.get("workplaceType"),
                employment_type=cats.get("commitment"),
                published_at=item.get("createdAt"),
                updated_at=item.get("createdAt"),
                job_url=item.get("hostedUrl"),
                apply_url=item.get("applyUrl") or item.get("hostedUrl"),
                description_text=desc_text,
                description_html=raw_html if include_html else None,
                include_html=include_html,
                include_description=include_description,
                include_ai_markdown=include_ai_markdown,
                salary_kwargs=salary_kwargs,
            )
        )
    return jobs


async def fetch_ashby(
    fetcher: HttpFetcher,
    target: AtsTarget,
    *,
    include_description: bool,
    include_html: bool,
    include_ai_markdown: bool,
) -> List[Dict[str, Any]]:
    url = f"https://api.ashbyhq.com/posting-api/job-board/{target.company_slug}?includeCompensation=true"
    data = await fetcher.request_json(url)
    raw_jobs = (data or {}).get("jobs", []) if isinstance(data, dict) else []

    jobs: List[Dict[str, Any]] = []
    for item in raw_jobs:
        if item.get("isListed") is False:
            continue

        loc = item.get("location")
        all_locs = [loc] if loc else []
        for sec in item.get("secondaryLocations") or []:
            if isinstance(sec, dict) and sec.get("location"):
                all_locs.append(sec["location"])

        explicit_wp = item.get("workplaceType")
        if not explicit_wp and item.get("isRemote") is True:
            explicit_wp = "Remote"

        desc_text = (item.get("descriptionPlain") or "").strip()
        if not desc_text and item.get("descriptionHtml"):
            desc_text = html_to_clean_text(item.get("descriptionHtml"))

        # Parse structured Ashby compensation when available
        salary_kwargs: Dict[str, Any] = {}
        comp = item.get("compensation") or {}
        if isinstance(comp, dict):
            comps = comp.get("summaryComponents") or []
            for entry in comps:
                if isinstance(entry, dict) and (entry.get("minValue") is not None or entry.get("maxValue") is not None):
                    if (entry.get("compensationType") or "").lower() in ("salary", ""):
                        salary_kwargs = {
                            "structured_min": entry.get("minValue"),
                            "structured_max": entry.get("maxValue"),
                            "structured_currency": entry.get("currencyCode"),
                            "structured_period": entry.get("interval"),
                            "structured_raw": comp.get("compensationTierSummary")
                            or comp.get("scrapeableCompensationSalarySummary"),
                        }
                        break

        jobs.append(
            _finalize_job(
                ats="ashby",
                job_id=str(item.get("id") or ""),
                company=target.company_slug.title(),
                company_slug=target.company_slug,
                title=(item.get("title") or "").strip(),
                department=item.get("department"),
                team=item.get("team"),
                location=loc,
                all_locations=all_locs,
                explicit_workplace=explicit_wp,
                employment_type=item.get("employmentType"),
                published_at=item.get("publishedAt"),
                updated_at=item.get("publishedAt"),
                job_url=item.get("jobUrl"),
                apply_url=item.get("applyUrl") or item.get("jobUrl"),
                description_text=desc_text,
                description_html=item.get("descriptionHtml") if include_html else None,
                include_html=include_html,
                include_description=include_description,
                include_ai_markdown=include_ai_markdown,
                salary_kwargs=salary_kwargs,
            )
        )
    return jobs


async def fetch_workday(
    fetcher: HttpFetcher,
    target: AtsTarget,
    *,
    search_text: str = "",
    max_items: int = 200,
    fetch_details: bool = True,
    include_description: bool,
    include_html: bool,
    include_ai_markdown: bool,
    concurrency: int = 8,
) -> List[Dict[str, Any]]:
    if not target.workday_host or not target.workday_site:
        return []

    list_url = f"https://{target.workday_host}/wday/cxs/{target.company_slug}/{target.workday_site}/jobs"
    page_size = 20
    offset = 0
    postings: List[Dict[str, Any]] = []
    cap = min(max_items if max_items > 0 else 2000, 2000)

    while len(postings) < cap:
        payload = {
            "appliedFacets": {},
            "limit": min(page_size, cap - len(postings)),
            "offset": offset,
            "searchText": search_text or "",
        }
        data = await fetcher.request_json(list_url, method="POST", json_body=payload)
        if not isinstance(data, dict):
            break
        batch = data.get("jobPostings") or []
        if not batch:
            break
        postings.extend(batch)
        total = int(data.get("total") or 0)
        offset += len(batch)
        if offset >= total or len(batch) < page_size:
            break

    sem = asyncio.Semaphore(concurrency)

    async def _enrich_posting(p: Dict[str, Any]) -> Dict[str, Any]:
        ext_path = p.get("externalPath") or ""
        fallback_url = f"https://{target.workday_host}/{target.workday_site}{ext_path}"
        bullets = p.get("bulletFields") or []
        req_id = str(bullets[0]) if bullets else ext_path

        info: Dict[str, Any] = {}
        if fetch_details and ext_path:
            detail_url = f"https://{target.workday_host}/wday/cxs/{target.company_slug}/{target.workday_site}{ext_path}"
            async with sem:
                detail = await fetcher.request_json(detail_url, allow_404=True)
                if isinstance(detail, dict):
                    info = detail.get("jobPostingInfo") or {}

        raw_html = info.get("jobDescription") or ""
        desc_text = html_to_clean_text(raw_html)
        loc = info.get("location") or p.get("locationsText")
        all_locs = [loc] if loc else []
        for extra in info.get("additionalLocations") or []:
            if isinstance(extra, str) and extra:
                all_locs.append(extra)

        return _finalize_job(
            ats="workday",
            job_id=str(info.get("jobReqId") or info.get("id") or req_id),
            company=target.company_slug.title(),
            company_slug=target.company_slug,
            title=(info.get("title") or p.get("title") or "").strip(),
            department=None,
            team=None,
            location=loc,
            all_locations=all_locs,
            explicit_workplace=info.get("remoteType"),
            employment_type=info.get("timeType"),
            published_at=info.get("startDate"),
            updated_at=info.get("startDate"),
            job_url=info.get("externalUrl") or fallback_url,
            apply_url=info.get("externalUrl") or fallback_url,
            description_text=desc_text,
            description_html=raw_html if include_html else None,
            include_html=include_html,
            include_description=include_description,
            include_ai_markdown=include_ai_markdown,
        )

    return list(await asyncio.gather(*(_enrich_posting(p) for p in postings)))


async def fetch_jobs_for_target(
    fetcher: HttpFetcher,
    target: AtsTarget,
    *,
    workday_search_text: str = "",
    max_workday_jobs: int = 200,
    fetch_workday_details: bool = True,
    include_description: bool = True,
    include_html: bool = False,
    include_ai_markdown: bool = True,
) -> Tuple[Optional[AtsTarget], List[Dict[str, Any]]]:
    """Resolve target (including auto-detection) and fetch normalized job list."""
    resolved = await resolve_auto_target(fetcher, target)
    if resolved is None:
        return None, []

    if resolved.ats == "greenhouse":
        jobs = await fetch_greenhouse(
            fetcher,
            resolved,
            include_description=include_description,
            include_html=include_html,
            include_ai_markdown=include_ai_markdown,
        )
    elif resolved.ats == "lever":
        jobs = await fetch_lever(
            fetcher,
            resolved,
            include_description=include_description,
            include_html=include_html,
            include_ai_markdown=include_ai_markdown,
        )
    elif resolved.ats == "ashby":
        jobs = await fetch_ashby(
            fetcher,
            resolved,
            include_description=include_description,
            include_html=include_html,
            include_ai_markdown=include_ai_markdown,
        )
    elif resolved.ats == "workday":
        jobs = await fetch_workday(
            fetcher,
            resolved,
            search_text=workday_search_text,
            max_items=max_workday_jobs,
            fetch_details=fetch_workday_details,
            include_description=include_description,
            include_html=include_html,
            include_ai_markdown=include_ai_markdown,
        )
    else:
        jobs = []

    return resolved, jobs
