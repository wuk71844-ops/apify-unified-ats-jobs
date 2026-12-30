"""Job description cleaning, salary extraction, work-mode/seniority/tech-stack enrichment, and AI Markdown builder."""

from __future__ import annotations

import html
import re
from typing import Any, Dict, List, Optional, Tuple

try:
    from bs4 import BeautifulSoup
except ImportError:  # pragma: no cover - allows stdlib-only local verification
    BeautifulSoup = None  # type: ignore


CURRENCY_SYMBOLS = {
    "$": "USD",
    "US$": "USD",
    "USD": "USD",
    "€": "EUR",
    "EUR": "EUR",
    "£": "GBP",
    "GBP": "GBP",
    "CA$": "CAD",
    "CAD": "CAD",
    "A$": "AUD",
    "AUD": "AUD",
    "CHF": "CHF",
    "SGD": "SGD",
    "S$": "SGD",
    "INR": "INR",
    "₹": "INR",
    "JPY": "JPY",
    "¥": "JPY",
}

# Matches ranges like "$180,000 - $240,000", "$150k–$210k", "USD 120,000 - 165,000/yr", "£70,000 to £90,000"
SALARY_RANGE_RE = re.compile(
    r"(?P<cur>US\$|CA\$|A\$|S\$|USD|EUR|GBP|CAD|AUD|CHF|SGD|INR|JPY|[\$€£₹¥])\s*"
    r"(?P<min>\d{2,3}(?:,\d{3})+|\d{2,3}(?:\.\d+)?\s*[kK]|\d{2,3}(?:\.\d+)?)\s*"
    r"(?:-|–|—|to)\s*"
    r"(?:US\$|CA\$|A\$|S\$|USD|EUR|GBP|CAD|AUD|CHF|SGD|INR|JPY|[\$€£₹¥])?\s*"
    r"(?P<max>\d{2,3}(?:,\d{3})+|\d{2,3}(?:\.\d+)?\s*[kK]|\d{2,3}(?:\.\d+)?)"
    r"(?:\s*(?:/|per\s+)?(?P<period>year|yr|annually|annual|annum|month|mo|monthly|hour|hr|hourly))?",
    re.IGNORECASE,
)

# Curated high-signal tech & business stack keywords with safe matching
SKILL_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    (label, re.compile(pattern, re.IGNORECASE))
    for label, pattern in [
        ("Python", r"\bpython\b"),
        ("TypeScript", r"\btypescript\b"),
        ("JavaScript", r"\bjavascript\b"),
        ("React", r"\breact(?:\.js)?\b"),
        ("Next.js", r"\bnext\.js\b"),
        ("Node.js", r"\bnode\.?js\b"),
        ("Go", r"\bgolang\b|\bgo\s+(?:programming|developer|engineer|services|backend)\b"),
        ("Rust", r"\brust\b"),
        ("Java", r"\bjava\b"),
        ("Kotlin", r"\bkotlin\b"),
        ("Swift", r"\bswift\b"),
        ("C++", r"(?<!\w)c\+\+(?!\w)"),
        ("C#", r"(?<!\w)c#(?!\w)"),
        ("SQL", r"\bsql\b"),
        ("PostgreSQL", r"\bpostgres(?:ql)?\b"),
        ("MySQL", r"\bmysql\b"),
        ("MongoDB", r"\bmongodb\b"),
        ("Redis", r"\bredis\b"),
        ("GraphQL", r"\bgraphql\b"),
        ("Kafka", r"\bkafka\b"),
        ("Spark", r"\b(?:apache\s+)?spark\b|\bpyspark\b"),
        ("Snowflake", r"\bsnowflake\b"),
        ("Databricks", r"\bdatabricks\b"),
        ("dbt", r"\bdbt\b"),
        ("Airflow", r"\bairflow\b"),
        ("AWS", r"\baws\b|\bamazon web services\b"),
        ("GCP", r"\bgcp\b|\bgoogle cloud\b"),
        ("Azure", r"\bazure\b"),
        ("Kubernetes", r"\bkubernetes\b|\bk8s\b"),
        ("Docker", r"\bdocker\b"),
        ("Terraform", r"\bterraform\b"),
        ("PyTorch", r"\bpytorch\b"),
        ("TensorFlow", r"\btensorflow\b"),
        ("LLM / GenAI", r"\bllms?\b|\blarge language models?\b|\bgenerative ai\b|\bgenai\b"),
        ("RAG", r"\brag\b|\bretrieval[- ]augmented\b"),
        ("CUDA", r"\bcuda\b"),
        ("Machine Learning", r"\bmachine learning\b"),
        ("Deep Learning", r"\bdeep learning\b"),
        ("Computer Vision", r"\bcomputer vision\b"),
        ("NLP", r"\bnlp\b|\bnatural language processing\b"),
        ("MLOps", r"\bmlops\b"),
        ("iOS", r"\bios\b"),
        ("Android", r"\bandroid\b"),
        ("Figma", r"\bfigma\b"),
        ("Salesforce", r"\bsalesforce\b"),
        ("HubSpot", r"\bhubspot\b"),
        ("Tableau", r"\btableau\b"),
        ("Power BI", r"\bpower\s*bi\b"),
        ("Shopify", r"\bshopify\b"),
        ("Stripe", r"\bstripe\b"),
        ("Unity", r"\bunity\b"),
        ("Unreal Engine", r"\bunreal(?:\s+engine)?\b"),
        ("Security / AppSec", r"\bappsec\b|\bdevsecops\b|\bcybersecurity\b|\binfosec\b"),
        ("SOC 2 / Compliance", r"\bsoc\s*2\b|\biso\s*27001\b|\bgdpr\b|\bhipaa\b"),
    ]
]


def html_to_clean_text(raw_html: Optional[str]) -> str:
    """Convert raw HTML (including double-escaped ATS HTML) into crisp readable text with bullets."""
    if not raw_html:
        return ""
    # Greenhouse often double-encodes HTML entities (&lt;p&gt;...)
    unescaped = html.unescape(raw_html)
    if "&lt;" in unescaped and "&gt;" in unescaped:
        unescaped = html.unescape(unescaped)

    if BeautifulSoup is not None:
        soup = BeautifulSoup(unescaped, "lxml" if _has_lxml() else "html.parser")
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        for li in soup.find_all("li"):
            li.insert_before("\n- ")
        for block in soup.find_all(["p", "div", "h1", "h2", "h3", "h4", "br", "tr"]):
            block.insert_before("\n")
        text = soup.get_text(separator=" ", strip=False)
    else:
        text = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", unescaped, flags=re.IGNORECASE | re.DOTALL)
        text = re.sub(r"<li[^>]*>", "\n- ", text, flags=re.IGNORECASE)
        text = re.sub(r"</?(p|div|h[1-6]|br|tr|ul|ol)[^>]*>", "\n", text, flags=re.IGNORECASE)
        text = re.sub(r"<[^>]+>", " ", text)
        text = html.unescape(text)

    # Normalize whitespace while preserving line structure
    lines = [re.sub(r"[ \t\r\f\v]+", " ", line).strip() for line in text.splitlines()]
    cleaned_lines: List[str] = []
    blank_streak = 0
    for line in lines:
        if not line:
            blank_streak += 1
            if blank_streak <= 1 and cleaned_lines:
                cleaned_lines.append("")
        else:
            blank_streak = 0
            cleaned_lines.append(line)
    return "\n".join(cleaned_lines).strip()


def _has_lxml() -> bool:
    try:
        import lxml  # noqa: F401
        return True
    except ImportError:
        return False


def _parse_number(token: str) -> Optional[float]:
    t = token.strip().replace(",", "")
    mult = 1.0
    if t.lower().endswith("k"):
        mult = 1000.0
        t = t[:-1].strip()
    try:
        return round(float(t) * mult, 2)
    except ValueError:
        return None


def _normalize_period(raw_period: Optional[str], low: float, high: float) -> str:
    if raw_period:
        p = raw_period.lower()
        if p in ("year", "yr", "annually", "annual", "annum"):
            return "year"
        if p in ("month", "mo", "monthly"):
            return "month"
        if p in ("hour", "hr", "hourly"):
            return "hour"
    # Infer cleanly from numeric magnitude
    if high <= 300:
        return "hour"
    if high <= 20000:
        return "month"
    return "year"


def extract_salary(
    description_text: str,
    structured_min: Optional[float] = None,
    structured_max: Optional[float] = None,
    structured_currency: Optional[str] = None,
    structured_period: Optional[str] = None,
    structured_raw: Optional[str] = None,
) -> Dict[str, Any]:
    """Extract normalized salary fields, prioritizing structured ATS compensation over regex parsing."""
    if structured_min is not None or structured_max is not None:
        lo = float(structured_min) if structured_min is not None else float(structured_max)  # type: ignore[arg-type]
        hi = float(structured_max) if structured_max is not None else float(structured_min)  # type: ignore[arg-type]
        if lo > hi:
            lo, hi = hi, lo
        cur = (structured_currency or "USD").upper()
        period = _normalize_period(structured_period, lo, hi)
        return {
            "hasSalary": True,
            "salaryMin": lo,
            "salaryMax": hi,
            "salaryCurrency": cur,
            "salaryPeriod": period,
            "salaryRaw": structured_raw or f"{cur} {lo:,.0f} - {hi:,.0f} / {period}",
        }

    # Scan description text for realistic salary ranges
    best: Optional[Dict[str, Any]] = None
    for match in SALARY_RANGE_RE.finditer(description_text or ""):
        raw_cur = match.group("cur").upper()
        cur = CURRENCY_SYMBOLS.get(raw_cur, CURRENCY_SYMBOLS.get(match.group("cur"), "USD"))
        lo = _parse_number(match.group("min"))
        hi = _parse_number(match.group("max"))
        if lo is None or hi is None or hi < lo or lo <= 0:
            continue
        # Reject implausible ranges (e.g. "$10 - $20" stipend or "$1M - $50M" funding round)
        raw_period = match.group("period")
        period = _normalize_period(raw_period, lo, hi)
        if period == "year" and (lo < 20000 or hi > 1500000):
            continue
        if period == "hour" and (lo < 10 or hi > 400):
            continue
        if period == "month" and (lo < 1000 or hi > 50000):
            continue
        # Ignore funding / revenue sentences right around match
        ctx_start = max(0, match.start() - 45)
        ctx_end = min(len(description_text), match.end() + 45)
        ctx = description_text[ctx_start:ctx_end].lower()
        if any(bad in ctx for bad in ("raised", "funding", "valuation", "revenue", "arr", "series ", "billion", "million")):
            continue
        candidate = {
            "hasSalary": True,
            "salaryMin": lo,
            "salaryMax": hi,
            "salaryCurrency": cur,
            "salaryPeriod": period,
            "salaryRaw": match.group(0).strip(),
        }
        # Prefer annual base salary over hourly/monthly if multiple appear
        if best is None or (best["salaryPeriod"] != "year" and candidate["salaryPeriod"] == "year"):
            best = candidate
            if candidate["salaryPeriod"] == "year":
                break

    if best:
        return best

    return {
        "hasSalary": False,
        "salaryMin": None,
        "salaryMax": None,
        "salaryCurrency": None,
        "salaryPeriod": None,
        "salaryRaw": None,
    }


def classify_work_mode(
    explicit_workplace: Optional[str],
    location: Optional[str],
    title: Optional[str],
    description: Optional[str],
) -> str:
    """Classify job work mode into remote / hybrid / onsite / unspecified."""
    explicit = (explicit_workplace or "").strip().lower()
    if "hybrid" in explicit:
        return "hybrid"
    if "remote" in explicit:
        return "remote"
    if any(k in explicit for k in ("onsite", "on-site", "in-office", "in office", "office")):
        return "onsite"

    loc_title = f"{location or ''} {title or ''}".lower()
    if "hybrid" in loc_title:
        return "hybrid"
    if re.search(r"\bremote\b|\banywhere\b|\bdistributed\b|\bwfh\b", loc_title):
        return "remote"
    if re.search(r"\bon[- ]?site\b|\bin[- ]?office\b", loc_title):
        return "onsite"

    desc = (description or "").lower()
    if re.search(r"\bhybrid\b|\b\d\s+days?\s+(?:a|per)\s+week\s+in\s+(?:the\s+)?office\b", desc):
        return "hybrid"
    if re.search(r"\bfully\s+remote\b|\b100%\s+remote\b|\bremote[- ]first\b|\bwork\s+from\s+anywhere\b", desc):
        return "remote"
    if re.search(r"\bin[- ]person\b|\bon[- ]site\b|\bin[- ]office\b", desc):
        return "onsite"

    return "unspecified"


def classify_seniority(title: Optional[str]) -> str:
    """Classify seniority level cleanly from job title."""
    t = (title or "").lower()
    if re.search(r"\b(ceo|cto|cfo|coo|cmo|cpo|ciso|chief\s+\w+\s+officer)\b", t):
        return "executive"
    if re.search(r"\b(vp|vice president|svp|evp|head of|director)\b", t):
        return "director_vp"
    if re.search(r"\b(staff|principal|distinguished|fellow|architect)\b", t):
        return "staff_principal"
    if re.search(r"\b(manager|lead|team lead|tech lead|engineering manager)\b", t):
        return "lead_manager"
    if re.search(r"\b(senior|sr\.?|iii|l5|l6)\b", t):
        return "senior"
    if re.search(r"\b(intern|internship|co-op|student)\b", t):
        return "intern"
    if re.search(r"\b(junior|jr\.?|entry[- ]level|new grad|graduate|associate|i\b)\b", t):
        return "entry"
    return "mid"


def normalize_department(department: Optional[str], title: Optional[str]) -> str:
    """Normalize department into standard B2B hiring signal categories."""
    title_l = (title or "").lower()
    dept_l = (department or "").lower()
    text = f"{dept_l} {title_l}"

    # Match clear non-engineering GTM / G&A titles first so roles like "Account Executive, AI Native" map to sales
    if re.search(r"\b(account executive|sdr|bdr|sales|business development|partnerships|solutions engineer|revenue)\b", title_l):
        return "sales"
    if re.search(r"\b(counsel|attorney|legal|privacy|regulatory|compliance)\b", title_l):
        return "legal"
    if re.search(r"\b(recruiter|recruiting|talent|people partner|hr|human resources)\b", title_l):
        return "hr_people"
    if re.search(r"\b(accountant|accounting|controller|fp&a|tax|audit|finance|treasury)\b", title_l):
        return "finance"
    if re.search(r"\b(marketing|growth|seo|content|communications|pr|brand|social media)\b", title_l):
        return "marketing"
    if re.search(r"\b(customer success|technical support|support engineer|implementation)\b", title_l):
        return "customer_success"
    if re.search(r"\b(designer|design|ux|ui|creative|illustrator|3d|motion)\b", title_l):
        return "design"
    if re.search(r"\b(product manager|product management|technical program|tpm)\b", title_l):
        return "product"

    # Technical & AI/ML roles
    if re.search(
        r"\b(machine learning|deep learning|research scientist|research engineer|applied ai|ai engineer|ml engineer|llm|nlp|computer vision|ai research)\b",
        text,
    ):
        return "ai_ml"
    if re.search(r"\b(data scientist|data engineer|analytics|bi engineer|data analyst)\b", text):
        return "data"
    if re.search(r"\b(security|infosec|appsec|cyber|trust & safety)\b", text):
        return "security"
    if re.search(r"\b(engineer|developer|software|backend|frontend|fullstack|devops|sre|infrastructure|platform|mobile|ios|android|qa|architect)\b", text):
        return "engineering"

    # Fallback department matching when title was generic
    if re.search(r"\b(sales|revenue|go-to-market|gtm|commercial)\b", dept_l):
        return "sales"
    if re.search(r"\b(marketing|growth|comms)\b", dept_l):
        return "marketing"
    if re.search(r"\b(product)\b", dept_l):
        return "product"
    if re.search(r"\b(design)\b", dept_l):
        return "design"
    if re.search(r"\b(customer|support)\b", dept_l):
        return "customer_success"
    if re.search(r"\b(finance)\b", dept_l):
        return "finance"
    if re.search(r"\b(legal)\b", dept_l):
        return "legal"
    if re.search(r"\b(people|talent|hr)\b", dept_l):
        return "hr_people"
    if re.search(r"\b(operations|supply chain|logistics|procurement|workplace)\b", text):
        return "operations"
    return "other"


def extract_skills(title: Optional[str], description: Optional[str], max_skills: int = 20) -> List[str]:
    """Extract clean deduplicated technology and domain skills."""
    haystack = f"{title or ''}\n{description or ''}"
    found: List[str] = []
    for label, pattern in SKILL_PATTERNS:
        if pattern.search(haystack):
            found.append(label)
            if len(found) >= max_skills:
                break
    return found


def build_ai_markdown(job: Dict[str, Any], max_desc_chars: int = 1200) -> str:
    """Build a compact, token-efficient Markdown summary optimized for AI Agents, RAG, and MCP tools."""
    lines = [
        f"## {job.get('title', 'Untitled Role')} — {job.get('company', '')}",
        f"- **ATS**: `{job.get('ats')}` | **Department**: `{job.get('departmentNormalized')}` | **Seniority**: `{job.get('seniority')}`",
        f"- **Location**: {job.get('location') or 'Unspecified'} | **Work Mode**: `{job.get('workMode')}` | **Employment**: {job.get('employmentType') or 'Unspecified'}",
    ]
    if job.get("hasSalary"):
        lines.append(
            f"- **Compensation**: {job.get('salaryCurrency')} {job.get('salaryMin'):,.0f}–{job.get('salaryMax'):,.0f} / {job.get('salaryPeriod')} ({job.get('salaryRaw')})"
        )
    if job.get("skills"):
        lines.append(f"- **Skills**: {', '.join(job['skills'])}")
    if job.get("publishedAt"):
        lines.append(f"- **Published**: {job['publishedAt']}")
    if job.get("applyUrl"):
        lines.append(f"- **Apply URL**: {job['applyUrl']}")

    desc = (job.get("descriptionText") or "").strip()
    if desc:
        snippet = desc[:max_desc_chars] + ("..." if len(desc) > max_desc_chars else "")
        lines.append(f"\n### Summary\n{snippet}")
    return "\n".join(lines)
