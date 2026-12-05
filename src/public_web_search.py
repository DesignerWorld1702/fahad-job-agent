import html
import json
import re
import time
import urllib.parse
import urllib.request
import urllib.error
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PREF = json.loads((ROOT / "config" / "job_preferences.json").read_text(encoding="utf-8"))
RECENT_DAYS = 20

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
RESULT_LINK_RE = re.compile(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', re.I | re.S)
RESULT_SNIP_RE = re.compile(r'<a[^>]+class="result__snippet"[^>]*>(.*?)</a>', re.I | re.S)
BING_RE = re.compile(r'<li\b[^>]*class=["\'][^"\']*\bb_algo\b[^"\']*["\'][^>]*>.*?<h2\b[^>]*>\s*<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>.*?</h2>(.*?)(?=<li\b|</ol>|$)', re.I | re.S)

def clean(value):
    value = re.sub(r"<[^>]+>", " ", value or "")
    return re.sub(r"\s+", " ", html.unescape(value)).strip()

def fetch(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/159 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml"
    })
    with urllib.request.urlopen(req, timeout=15) as response:
        return response.read().decode("utf-8", errors="replace")

def ddg(query):
    url = "https://html.duckduckgo.com/html/?" + urllib.parse.urlencode({"q": query})
    data = fetch(url)
    links = RESULT_LINK_RE.findall(data)
    snippets = [clean(x) for x in RESULT_SNIP_RE.findall(data)]
    rows = []
    for i, (href, title) in enumerate(links[:10]):
        title = clean(title)
        href = html.unescape(href)
        if href.startswith("//"):
            href = "https:" + href
        snippet = snippets[i] if i < len(snippets) else ""
        rows.append((title, href, snippet, "DuckDuckGo"))
    return rows

def bing(query):
    url = "https://www.bing.com/search?" + urllib.parse.urlencode({"q": query, "count": 10, "setlang": "en-US"})
    data = fetch(url)
    rows = []
    if any(x in data.lower() for x in ["captcha", "unusual traffic", "verify you are human"]):
        raise RuntimeError("Bing returned a bot-check page")
    for href, title, section in BING_RE.findall(data)[:10]:
        match = re.search(r"<p\\b[^>]*>(.*?)</p>", section, re.I | re.S)
        snippet = clean(match.group(1)) if match else clean(section)
        href = html.unescape(href)
        if href.startswith("//"):
            href = "https:" + href
        rows.append((clean(title), href, snippet, "Bing"))
    return rows

def source_queries():
    roles = [
        "graphic designer", "visual designer", "creative designer",
        "social media designer", "marketing designer", "brand designer",
        "packaging designer", "digital designer", "content designer",
        "business coordinator", "sales coordinator", "administrative assistant",
        "office assistant", "computer operator", "data entry operator",
        "customer support executive"
    ]
    q = []
    # These are deliberately kept in every run so the requested boards are not
    # dependent on the rotating 2256-query RSS pool.
    for role in roles[:10]:
        q += [
            f'site:pk.indeed.com/viewjob "{role}" Pakistan after:2026-11-10',
            f'site:rozee.pk/job "{role}" Pakistan after:2026-11-10',
            f'site:glassdoor.com/Job "{role}" Pakistan after:2026-11-10',
        ]
    q += [
        'site:pk.indeed.com/viewjob "Graphic Designer" Lahore after:2026-11-10',
        'site:pk.indeed.com/viewjob "Graphic Designer" Karachi after:2026-11-10',
        'site:pk.indeed.com/viewjob "Graphic Designer" Islamabad after:2026-11-10',
        'site:rozee.pk/job "Graphic Designer" Lahore after:2026-11-10',
        'site:rozee.pk/job "Graphic Designer" Karachi after:2026-11-10',
        'site:rozee.pk/job "Graphic Designer" Islamabad after:2026-11-10',
        'site:glassdoor.com/Job "Graphic Designer" Lahore after:2026-11-10',
        'site:glassdoor.com/Job "Graphic Designer" Karachi after:2026-11-10',
        'site:glassdoor.com/Job "Graphic Designer" Islamabad after:2026-11-10',
        'site:pk.indeed.com "remote graphic designer" Pakistan after:2026-11-10',
        'site:rozee.pk "remote graphic designer" Pakistan after:2026-11-10',
        'site:glassdoor.com/Job "remote graphic designer" Pakistan after:2026-11-10',
        'site:pk.indeed.com "work from home" designer Pakistan after:2026-11-10',
        'site:rozee.pk "work from home" designer Pakistan after:2026-11-10',
        'site:glassdoor.com/Job "work from home" designer Pakistan after:2026-11-10',
        'site:pk.indeed.com "Graphic Designer" "visa sponsorship" after:2026-11-10',
        'site:rozee.pk "Graphic Designer" "visa sponsorship" after:2026-11-10',
        'site:glassdoor.com/Job "Graphic Designer" "visa sponsorship" after:2026-11-10',
        # Public social hiring posts/ads. These do not require a paid browser service.
        'site:facebook.com/posts "Graphic Designer" Pakistan hiring "send CV" after:2026-11-10',
        'site:facebook.com/posts "Graphic Designer" Lahore hiring after:2026-11-10',
        'site:facebook.com/posts "designer required" Pakistan "WhatsApp" after:2026-11-10',
        'site:instagram.com/p/ "Graphic Designer" Pakistan hiring after:2026-11-10',
        'site:instagram.com/reel/ "Graphic Designer" Pakistan hiring after:2026-11-10',
        'site:linkedin.com/posts "Graphic Designer" Pakistan hiring after:2026-11-10',
        'site:linkedin.com/posts "designer required" Pakistan "send CV" after:2026-11-10',
        'site:linkedin.com/posts "remote graphic designer" hiring after:2026-11-10',
        'site:facebook.com "jobs in Lahore" "send CV" designer after:2026-11-10',
        'site:facebook.com "we are hiring" "graphic designer" Pakistan after:2026-11-10',
        'site:instagram.com "we are hiring" "graphic designer" Pakistan after:2026-11-10',
        'site:linkedin.com/posts Pakistan "email your CV" designer after:2026-11-10',
        # Meta/Facebook/Instagram job advertisements. Search the public Meta Ad Library
    # and publicly indexed sponsored hiring creatives/landing pages. A search hit is
    # NOT assumed to be a paid ad unless the landing page or result confirms it.
    meta_roles = [
        "graphic designer", "visual designer", "creative designer",
        "social media designer", "marketing designer", "brand designer",
        "packaging designer", "digital designer", "content designer",
        "business coordinator", "sales coordinator", "administrative assistant",
        "office assistant", "computer operator", "data entry operator"
    ]
    for role in meta_roles:
        q += [
            f'site:facebook.com/ads/library "{role}" (hiring OR vacancy OR "job opening")',
            f'site:facebook.com "{role}" ("Sponsored" OR "sponsored post" OR "paid ad") (job OR hiring OR vacancy)',
            f'site:instagram.com "{role}" ("Sponsored" OR "paid partnership" OR "we are hiring")',
        ]
    q += [
        'site:facebook.com/ads/library "jobs in Lahore" hiring',
        'site:facebook.com/ads/library "graphic designer" Pakistan',
        'site:facebook.com/ads/library "social media designer" Pakistan',
        'site:facebook.com/ads/library "office assistant" Pakistan',
        'site:facebook.com/ads/library "data entry" Pakistan job',
        'site:facebook.com "Apply Now" "graphic designer" Pakistan hiring',
        'site:facebook.com "Send CV" "Sponsored" Pakistan jobs',
        'site:instagram.com "Apply Now" "graphic designer" Pakistan hiring',
        'site:instagram.com "Send CV" "Sponsored" job Pakistan',
        '"Facebook job ad" "graphic designer" Pakistan',
        '"Instagram job ad" "graphic designer" Pakistan',
        '"Meta Ads Library" jobs Pakistan hiring',
    ]
    # Remote worldwide.
        '"graphic designer" remote worldwide hiring after:2026-11-10',
        '"visual designer" remote worldwide hiring after:2026-11-10',
        '"creative designer" remote worldwide hiring after:2026-11-10',
        '"social media designer" remote worldwide hiring after:2026-11-10',
        '"marketing designer" remote worldwide hiring after:2026-11-10',
        '"graphic designer" "work from anywhere" hiring after:2026-11-10',
        '"graphic designer" "international applicants" remote after:2026-11-10',
        '"graphic designer" "overseas applicants" remote after:2026-11-10',
        '"graphic designer" "visa sponsorship" hiring after:2026-11-10',
        '"business coordinator" remote worldwide hiring after:2026-11-10',
        '"sales coordinator" remote worldwide hiring after:2026-11-10',
        '"administrative assistant" remote worldwide hiring after:2026-11-10',
        '"data entry" remote worldwide hiring after:2026-11-10',
        # Other Pakistan boards requested/known in the agent.
        'site:mustakbil.com "Graphic Designer" Pakistan after:2026-11-10',
        'site:brightspyre.com "Graphic Designer" Pakistan after:2026-11-10',
        'site:careerjoin.com "Graphic Designer" Pakistan after:2026-11-10'
    ]
    return list(dict.fromkeys(q))

def looks_relevant(title, snippet, url):
    text = (title + " " + snippet).lower()
    roles = [x.lower() for x in PREF["graphic_roles"] + PREF["business_roles"]]
    role_hit = any(x in text for x in roles) or any(x in text for x in ["data entry", "computer operator", "office assistant"])
    signal = any(x in text for x in ["hiring", "vacancy", "apply", "job", "career", "required", "opening", "position"])
    bad = ["salary guide", "career advice", "course", "training", "interview questions", "resume tips", "job search results"]
    return role_hit and signal and not any(x in text for x in bad)

def dedupe_key(title, url):
    host = urllib.parse.urlsplit(url).netloc.lower()
    clean_title = re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()
    return clean_title + "|" + host

def main():
    jobs_path = ROOT / "data" / "jobs.json"
    payload = json.loads(jobs_path.read_text(encoding="utf-8")) if jobs_path.exists() else {"jobs": []}
    jobs = payload.get("jobs", [])
    seen = {dedupe_key(str(x.get("title", "")), str(x.get("url", ""))) for x in jobs}
    from job_matcher import score_job

    queries = source_queries()
    # Two search engines are attempted, but each query is only sent to one engine
    # per run to keep runtime polite. Alternate engines across runs.
    state_path = ROOT / "data" / "public_web_search_state.json"
    try:
        state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    except Exception:
        state = {}
    engine = "bing" if state.get("engine") == "ddg" else "ddg"
    state["engine"] = engine
    state["last_run_utc"] = datetime.now(timezone.utc).isoformat()
    state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")

    added = 0
    attempted = 0
    failures = 0
    for query in queries:
        attempted += 1
        try:
            rows = ddg(query) if engine == "ddg" else bing(query)
            for title, url, snippet, provider in rows:
                if not url.startswith("http") or not looks_relevant(title, snippet, url):
                    continue
                key = dedupe_key(title, url)
                if key in seen:
                    continue
                score, cv = score_job(title, snippet)
                if score < 55 or not cv:
                    continue
                emails = sorted(set(EMAIL_RE.findall(title + " " + snippet)))
                is_meta_query = any(x in query.lower() for x in ("facebook.com/ads/library", "sponsored", "paid ad", "paid partnership", "meta ads library", "facebook job ad", "instagram job ad"))
                host = urllib.parse.urlsplit(url).netloc.lower()
                meta_destination = any(x in host for x in ("facebook.com", "instagram.com"))
                row = {
                    "title": title,
                    "url": url,
                    "published": "",
                    "description": snippet,
                    "source": ("Meta/Facebook/Instagram ad discovery via " + provider) if is_meta_query else f"{provider} indexed web search",
                    "match_score": score,
                    "cv": cv,
                    "query": query,
                    "indexed_search": True,
                    "date_unverified": True,
                    "meta_ad_candidate": bool(is_meta_query and meta_destination),
                    "meta_paid_status": "unverified",
                    "discovered_contact_emails": emails,
                    "email_application_invited": bool(re.search(r"(send|email|submit).{0,30}(cv|resume|application)", title + " " + snippet, re.I))
                }
                jobs.append(row)
                seen.add(key)
                added += 1
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as exc:
            failures += 1
            print(f"Public web search failed ({engine}): {query} -> {exc}")
        except Exception as exc:
            failures += 1
            print(f"Public web search parse failed ({engine}): {query} -> {type(exc).__name__}: {exc}")
        time.sleep(0.35)
        if failures >= 8:
            print("Public web search circuit breaker: too many provider failures.")
            break

    jobs.sort(key=lambda x: (x.get("match_score", 0), x.get("published", "")), reverse=True)
    payload["jobs"] = jobs[:200]
    payload["public_web_search"] = {
        "provider": engine,
        "queries_attempted": attempted,
        "added_this_run": added,
        "failures": failures,
        "source_specific_boards": ["Indeed", "Rozee.pk", "Glassdoor"],
        "social_sources": ["Facebook", "Instagram", "LinkedIn"],
        "meta_ad_discovery": True,
        "meta_ad_paid_status_requires_page_verification": True,
        "remote_search": True
    }
    jobs_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Public web search: engine={engine}, attempted={attempted}, added={added}, failures={failures}.")

if __name__ == "__main__":
    main()
