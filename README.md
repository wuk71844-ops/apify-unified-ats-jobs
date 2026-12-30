# Unified ATS Job Scraper — Greenhouse, Lever, Ashby & Workday (AI-Ready)

Extract, normalize, and enrich live job openings from **Greenhouse**, **Lever (US & EU)**, **Ashby**, and **Workday** through **one clean API**.

Built for **recruiting agencies, B2B sales / VC hiring-signal pipelines, job aggregators, and AI Agents (MCP / n8n / Make / LangChain)**.

---

## Why Use This Scraper Instead of 4 Separate Tools?

| Capability | Standard Single-ATS Scrapers | Unified ATS Job Scraper |
| :--- | :--- | :--- |
| **Multi-ATS Coverage** | 1 platform per Actor, 4 incompatible schemas | **4 major ATS platforms** (`Greenhouse`, `Lever US/EU`, `Ashby`, `Workday`) in **1 unified schema** |
| **Auto-Detection** | Must look up exact ATS URL manually | Pass URLs **or bare company slugs** (`stripe`, `openai`, `palantir`) — auto-probed in < 1s |
| **Compensation & Signals** | Raw HTML blobs; salaries buried in paragraphs | Structured `salaryMin` / `salaryMax` / `salaryCurrency` / `salaryPeriod`, `workMode` (`remote`/`hybrid`/`onsite`), `seniority`, `departmentNormalized`, & `skills[]` |
| **AI-Agent / RAG Ready** | Bloated HTML wastes LLM tokens | Includes compact **`aiMarkdown`** summary per job + Key-Value Store **`SUMMARY`** hiring intelligence report |
| **Fair Billing** | Often charges for noisy / filtered records | **Pre-charge filtering**: you only pay for jobs that match your filters and enter your dataset |
| **Speed & Cost** | Heavy headless browsers + expensive proxies | **Pure async HTTP JSON** — lightning-fast, ultra-low memory, zero proxy markup |

---

## Supported Inputs (Mix & Match Freely)

Pass any combination into `targets`:

* **Greenhouse**: `https://boards.greenhouse.io/stripe`, `https://job-boards.greenhouse.io/anthropic`, or `greenhouse:stripe`
* **Lever (US & EU)**: `https://jobs.lever.co/palantir`, `https://jobs.eu.lever.co/mistral`, or `lever:palantir` / `lever-eu:mistral`
* **Ashby**: `https://jobs.ashbyhq.com/linear`, `https://jobs.ashbyhq.com/openai`, or `ashby:linear`
* **Workday**: `https://nvidia.wd5.myworkdayjobs.com/en-US/NVIDIAExternalCareerSite`
* **Auto-Detect Bare Slug**: `"stripe"`, `"linear"`, `"palantir"` (probes Greenhouse, Ashby, and Lever US/EU automatically)

---

## Sample Output Item (JSON)

```json
{
  "ats": "ashby",
  "jobId": "c8f2b1a0-...",
  "company": "OpenAI",
  "companySlug": "openai",
  "title": "Senior Software Engineer, Applied AI",
  "department": "Engineering",
  "departmentNormalized": "ai_ml",
  "team": "Applied AI",
  "seniority": "senior",
  "location": "San Francisco, CA",
  "allLocations": ["San Francisco, CA", "New York, NY"],
  "workMode": "hybrid",
  "employmentType": "FullTime",
  "hasSalary": true,
  "salaryMin": 245000,
  "salaryMax": 385000,
  "salaryCurrency": "USD",
  "salaryPeriod": "year",
  "salaryRaw": "$245K – $385K",
  "skills": ["Python", "TypeScript", "PyTorch", "LLM / GenAI", "Kubernetes"],
  "publishedAt": "2026-12-28T16:20:00Z",
  "updatedAt": "2026-12-28T16:20:00Z",
  "jobUrl": "https://jobs.ashbyhq.com/openai/...",
  "applyUrl": "https://jobs.ashbyhq.com/openai/.../application",
  "descriptionText": "About the role...",
  "aiMarkdown": "## Senior Software Engineer, Applied AI — OpenAI\n- **ATS**: `ashby` | **Department**: `ai_ml` | **Seniority**: `senior`..."
}
```

### Bonus: Automatic Hiring Intelligence `SUMMARY`
Every run also saves a **`SUMMARY`** JSON object in the run's Key-Value Store containing:
* `totalJobsExtracted`, `salaryTransparencyRate`, `remoteShareRate`
* Breakdowns by `ats`, `department`, `workMode`, `seniority`
* `topSkills` across all target companies
* Per-company fetch & match counts

---

## Ideal Use Cases

1. **B2B Sales & VC Buying Signals**: Track when target accounts suddenly open 10+ Sales, Security, or AI Engineering roles (triggering outreach in Clay, HubSpot, or n8n).
2. **AI Job Matching & Talent Agents (MCP / RAG)**: Feed clean `aiMarkdown` and normalized `skills` + `salaryMin/Max` directly into Claude, ChatGPT, or custom agents without wasting tokens on dirty HTML.
3. **Recruiting & Job Board Aggregation**: Pull fresh remote, salary-disclosed roles across hundreds of tech companies on a daily Apify Schedule.
4. **Compensation & Tech-Stack Benchmarking**: Compare disclosed salary bands and required technologies (`Python`, `Rust`, `Kubernetes`, `PyTorch`, `Salesforce`, etc.) across competitors.

---

## Pricing & Budget Control

* **Pay-Per-Event (`job-extracted`)**: You pay only per **matched job** saved to your dataset — filtered-out jobs, duplicates, and failed targets are **never billed**.
* Respects Apify's built-in **Max charge per run** budget cap and `maxJobsPerCompany` / `maxTotalJobs` limits, stopping cleanly the moment your limit is reached.
