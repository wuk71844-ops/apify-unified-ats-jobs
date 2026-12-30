"""ATS target parsing and auto-detection for Greenhouse, Lever, Ashby, and Workday."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional
from urllib.parse import parse_qs, urlparse

LOCALE_RE = re.compile(r"^[a-z]{2}(?:-[A-Za-z]{2,4})?$")
WORKDAY_HOST_RE = re.compile(r"^(?P<tenant>[a-zA-Z0-9_-]+)\.(?P<wd>wd\d+)\.myworkdayjobs\.com$", re.IGNORECASE)


@dataclass(frozen=True)
class AtsTarget:
    """Normalized ATS target specification."""

    raw_input: str
    ats: str  # "greenhouse" | "lever" | "ashby" | "workday" | "auto"
    company_slug: str
    api_region: str = "us"  # "us" | "eu" (used for Lever EU)
    workday_host: Optional[str] = None
    workday_site: Optional[str] = None

    @property
    def cache_key(self) -> str:
        return f"{self.ats}:{self.api_region}:{self.company_slug}:{self.workday_site or ''}"


def _clean_slug(value: str) -> str:
    return value.strip().strip("/").lower()


def parse_target(raw: str) -> Optional[AtsTarget]:
    """Parse a career URL, prefixed spec (`greenhouse:stripe`), or bare company slug (`stripe`)."""
    text = (raw or "").strip()
    if not text:
        return None

    # 1. Explicit prefix syntax: greenhouse:stripe, lever:palantir, lever-eu:mistral, ashby:linear
    prefix_match = re.match(r"^(greenhouse|gh|lever|lever-eu|ashby)\s*:\s*([a-zA-Z0-9._-]+)$", text, re.IGNORECASE)
    if prefix_match:
        kind = prefix_match.group(1).lower()
        slug = _clean_slug(prefix_match.group(2))
        if kind in ("greenhouse", "gh"):
            return AtsTarget(raw_input=text, ats="greenhouse", company_slug=slug)
        if kind == "lever":
            return AtsTarget(raw_input=text, ats="lever", company_slug=slug, api_region="us")
        if kind == "lever-eu":
            return AtsTarget(raw_input=text, ats="lever", company_slug=slug, api_region="eu")
        if kind == "ashby":
            return AtsTarget(raw_input=text, ats="ashby", company_slug=slug)

    # 2. Bare company slug (e.g., "stripe", "openai", "palantir")
    if "://" not in text and "/" not in text and "." not in text:
        slug = _clean_slug(text)
        if slug:
            return AtsTarget(raw_input=text, ats="auto", company_slug=slug)
        return None

    # 3. URL parsing
    url_str = text if "://" in text else f"https://{text}"
    parsed = urlparse(url_str)
    host = (parsed.netloc or "").lower().split(":")[0]
    segments = [seg for seg in parsed.path.split("/") if seg]
    qs = parse_qs(parsed.query)

    # Greenhouse URLs
    if host in ("boards.greenhouse.io", "job-boards.greenhouse.io", "job-boards.eu.greenhouse.io", "boards-api.greenhouse.io"):
        # Embed format: ?for=<slug>
        if "for" in qs and qs["for"]:
            return AtsTarget(raw_input=text, ats="greenhouse", company_slug=_clean_slug(qs["for"][0]))
        # API format: /v1/boards/<slug>/jobs
        if len(segments) >= 3 and segments[0] == "v1" and segments[1] == "boards":
            return AtsTarget(raw_input=text, ats="greenhouse", company_slug=_clean_slug(segments[2]))
        if segments:
            return AtsTarget(raw_input=text, ats="greenhouse", company_slug=_clean_slug(segments[0]))
        return None

    # Lever URLs (US and EU)
    if host in ("jobs.lever.co", "api.lever.co", "jobs.eu.lever.co", "api.eu.lever.co"):
        region = "eu" if ".eu." in host else "us"
        if len(segments) >= 3 and segments[0] == "v0" and segments[1] == "postings":
            return AtsTarget(raw_input=text, ats="lever", company_slug=_clean_slug(segments[2]), api_region=region)
        if segments:
            return AtsTarget(raw_input=text, ats="lever", company_slug=_clean_slug(segments[0]), api_region=region)
        return None

    # Ashby URLs
    if host in ("jobs.ashbyhq.com", "api.ashbyhq.com"):
        if len(segments) >= 3 and segments[0] == "posting-api" and segments[1] == "job-board":
            return AtsTarget(raw_input=text, ats="ashby", company_slug=_clean_slug(segments[2]))
        if segments:
            return AtsTarget(raw_input=text, ats="ashby", company_slug=_clean_slug(segments[0]))
        return None

    # Workday URLs
    wd_match = WORKDAY_HOST_RE.match(host)
    if wd_match:
        tenant = wd_match.group("tenant")
        # CXS API URL: /wday/cxs/<tenant>/<site>/jobs
        if len(segments) >= 4 and segments[0] == "wday" and segments[1] == "cxs":
            return AtsTarget(
                raw_input=text,
                ats="workday",
                company_slug=segments[2],
                workday_host=host,
                workday_site=segments[3],
            )
        # Standard career page URL: /[en-US/]<SiteName>[/job/...]
        filtered = list(segments)
        if filtered and LOCALE_RE.match(filtered[0]):
            filtered = filtered[1:]
        site_id = filtered[0] if filtered else f"{tenant}_External"
        return AtsTarget(
            raw_input=text,
            ats="workday",
            company_slug=tenant,
            workday_host=host,
            workday_site=site_id,
        )

    # Fallback: if someone passed a company domain like "stripe.com", try slug "stripe" in auto mode
    if host:
        root_label = host.replace("www.", "").split(".")[0]
        if root_label:
            return AtsTarget(raw_input=text, ats="auto", company_slug=_clean_slug(root_label))

    return None
