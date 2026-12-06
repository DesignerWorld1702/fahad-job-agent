import json, re, time, urllib.parse, urllib.request, urllib.error
import xml.etree.ElementTree as ET
from pathlib import Path
from datetime import datetime, timezone, timedelta

ROOT=Path(__file__).resolve().parents[1]
PREF=json.loads((ROOT/"config/job_preferences.json").read_text())
from job_matcher import score_job

RECENT_DAYS=20

def google_news_rss(query):
    params = {"q": query, "hl": "en-PK", "gl": "PK", "ceid": "PK:en"}
    headers = {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36",
        "Accept": "application/rss+xml, application/xml, text/xml, */*"
    }
    for attempt in range(3):
        url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=15) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 500, 502, 503, 504) and attempt < 2:
                # Brief bounded retry; do not spend minutes retrying an unavailable provider.
                time.sleep(2 + attempt * 3)
                if exc.code == 429 and attempt == 0:
                    params = {"q": query, "hl": "en-US", "gl": "US", "ceid": "US:en"}
                continue
            raise
    raise RuntimeError("Google News RSS request failed after bounded retries")

def parse_rss(data):
    root=ET.fromstring(data)
    rows=[]
    for item in root.findall(".//item"):
        rows.append({
            "title":item.findtext("title","").strip(),
            "url":item.findtext("link","").strip(),
            "published":item.findtext("pubDate","").strip(),
            "description":re.sub("<[^>]+>"," ",item.findtext("description","")).strip(),
            "source":(item.find("source").text if item.find("source") is not None else "Google News")
        })
    return rows

def build_queries():
    qs=[]
    # Forbes Global 2000 target discovery from the synced company list.
    targets_path = ROOT / "data" / "forbes_targets.json"
    state_path = ROOT / "data" / "forbes_state.json"
    if targets_path.exists():
        try:
            targets = json.loads(targets_path.read_text()).get("companies", [])
            state = json.loads(state_path.read_text()) if state_path.exists() else {}
            active = state.get("active_company")
            ordered = [x for x in targets if x.get("company") == active] + [x for x in targets if x.get("company") != active]
            # The 10-day rotation means search only the active company, not
            # twenty companies on every run.
            for company in ordered[:1]:
                name = company.get("company", "").strip()
                if not name: continue
                qs.extend([
                    f'"{name}" "graphic designer" jobs',
                    f'"{name}" "visual designer" jobs',
                    f'"{name}" "marketing designer" jobs',
                    f'"{name}" "business coordinator" jobs',
                    f'"{name}" "sales coordinator" jobs',
                    f'"{name}" careers apply'
                ])
        except Exception as e:
            print("Forbes target load failed:", e)
    
    roles=PREF["graphic_roles"]+PREF["business_roles"]
    for role in roles[:16]:
        qs.append(f'"{role}" Pakistan')
        qs.append(f'site:pk.indeed.com "{role}" Pakistan')
        qs.append(f'site:rozee.pk "{role}" Pakistan')
        qs.append(f'site:glassdoor.com/Job "{role}" Pakistan')
    # Dedicated Rozee + Indeed discovery across roles not covered by the
    # initial broad search loop. The first 16 roles already receive both site queries.
    board_roles = roles[16:]
    for role in board_roles:
        qs.extend([
            f'site:pk.indeed.com/viewjob "{role}" Pakistan',
            f'site:rozee.pk/job "{role}"'
        ])
    # City-level searches focus on the largest hiring markets without exploding
    # the RSS query count and triggering avoidable rate limits.
    pakistan_cities = ["Lahore", "Karachi", "Islamabad"]
    city_roles = PREF["graphic_roles"][:3] + PREF["business_roles"][:3]
    for city in pakistan_cities:
        for role in city_roles:
            qs.extend([
                f'site:pk.indeed.com "{role}" "{city}"',
                f'site:rozee.pk "{role}" "{city}"'
            ])

    # International relocation + remote search. These queries are deliberately
    # broad across the configured countries so the 250-query cap does not spend
    # the whole run on Pakistan-only searches.
    international_roles = [
        "Graphic Designer", "Visual Designer", "Creative Designer",
        "Social Media Designer", "Marketing Designer", "Brand Designer",
        "Packaging Designer", "Digital Designer", "Content Designer",
        "Business Coordinator", "Sales Coordinator", "Marketing Coordinator",
        "Administrative Assistant", "Office Assistant", "Business Support Executive",
        "Data Entry Operator", "Computer Operator", "Customer Support Executive"
    ]
    for country in PREF.get("countries", []):
        if country == "Pakistan":
            continue
        for role in international_roles:
            qs.extend([
                f'"{role}" "{country}" ("visa sponsorship" OR "visa sponsor" OR relocation OR "overseas applicants")',
                f'"{role}" "{country}" ("international applicants" OR "foreign applicants" OR "work permit")',
            ])

    # Remote-first / worldwide roles. "Remote" is not assumed to mean worldwide;
    # the listing must still be verified for applicant-location eligibility.
    qs += [
        '"graphic designer" remote "worldwide" hiring',
        '"graphic designer" remote "work from anywhere" hiring',
        '"visual designer" remote "worldwide" hiring',
        '"creative designer" remote "worldwide" hiring',
        '"social media designer" remote "worldwide" hiring',
        '"marketing designer" remote "worldwide" hiring',
        '"brand designer" remote "worldwide" hiring',
        '"digital designer" remote "worldwide" hiring',
        '"content designer" remote "worldwide" hiring',
        '"graphic designer" remote "international applicants"',
        '"graphic designer" remote "overseas applicants"',
        '"graphic designer" remote "visa sponsorship"',
        '"visual designer" remote "visa sponsorship"',
        '"creative designer" remote "visa sponsorship"',
        '"business coordinator" remote "worldwide" hiring',
        '"sales coordinator" remote "worldwide" hiring',
        '"administrative assistant" remote "worldwide" hiring',
        '"customer support" remote "worldwide" hiring',
        '"data entry" remote "worldwide" hiring',
        'site:jobs.lever.co "graphic designer" remote',
        'site:boards.greenhouse.io "graphic designer" remote',
        'site:myworkdayjobs.com "graphic designer" remote',
        'site:jobs.ashbyhq.com "graphic designer" remote',
        'site:smartrecruiters.com "graphic designer" remote',
        'site:jobs.lever.co "visual designer" remote',
        'site:boards.greenhouse.io "visual designer" remote',
        'site:myworkdayjobs.com "visual designer" remote',
        'site:jobs.lever.co "marketing designer" remote',
        'site:boards.greenhouse.io "marketing designer" remote',
        'site:jobs.lever.co "business coordinator" remote',
        'site:boards.greenhouse.io "business coordinator" remote',
        'site:myworkdayjobs.com "administrative assistant" remote'
    ]
    # Publicly indexed social-media hiring posts. These searches target posts/pages
    # where small employers often publish direct CV email, phone or WhatsApp details.
    social_roles = roles[:8]
    for role in social_roles:
        qs.extend([
            f'site:facebook.com "{role}" Pakistan (hiring OR vacancy OR "send CV" OR WhatsApp)',
            f'site:linkedin.com/posts "{role}" Pakistan (hiring OR vacancy OR "send CV" OR apply)',
            f'site:instagram.com "{role}" Pakistan (hiring OR vacancy OR "send CV" OR WhatsApp)'
        ])
    qs += [
        'site:facebook.com "jobs in Lahore" "send CV" OR WhatsApp',
        'site:facebook.com "hiring in Lahore" "graphic designer" OR "office assistant"',
        'site:facebook.com "vacancy" Pakistan "email your CV"',
        'site:facebook.com "WhatsApp your CV" Pakistan job',
        'site:linkedin.com/posts Pakistan hiring "graphic designer" email OR WhatsApp',
        'site:linkedin.com/posts Pakistan hiring "sales coordinator" OR "business coordinator"',
        'site:instagram.com Pakistan "we are hiring" "graphic designer"',
        'site:instagram.com Pakistan "send your CV" jobs OR vacancy'
    ]
    # FlexJobs discovery and dedicated remote-work searches.
    # FlexJobs may require membership/login; only publicly accessible listings are indexed here.
    qs += [
        'site:flexjobs.com "graphic designer" remote',
        'site:flexjobs.com "visual designer" remote',
        'site:flexjobs.com "social media designer" remote',
        'site:flexjobs.com "marketing designer" remote',
        'site:flexjobs.com "packaging designer" remote',
        'site:flexjobs.com "business coordinator" remote',
        'site:flexjobs.com "sales coordinator" remote',
        'site:flexjobs.com "administrative assistant" remote',
        'site:flexjobs.com "data entry" remote',
        '"remote graphic designer" "work from anywhere" hiring',
        '"remote visual designer" "work from anywhere" hiring',
        '"remote social media designer" hiring',
        '"remote marketing designer" hiring',
        '"remote packaging designer" hiring',
        '"remote business coordinator" hiring',
        '"remote sales coordinator" hiring',
        '"remote administrative assistant" hiring',
        '"remote computer operator" Pakistan hiring',
        '"remote data entry" Pakistan hiring',
        '"work from home" graphic designer Pakistan hiring',
        '"work from home" social media designer Pakistan hiring',
        '"remote graphic designer" Pakistan',
        '"remote business support" Pakistan',
        '"remote graphic designer" UAE OR Saudi Arabia OR Qatar',
        '"remote graphic designer" UK OR Germany OR Netherlands OR Ireland',
        '"remote graphic designer" Canada OR Australia OR New Zealand',
        '"remote jobs" "visa sponsorship" graphic designer',
        '"remote jobs" "overseas applicants" graphic designer',
        '"remote jobs" "international applicants" graphic designer',
        # Pakistan job boards and social/direct-employer sources
        'site:mustakbil.com "graphic designer" Pakistan',
        'site:brightspyre.com "graphic designer" Pakistan',
        'site:careerjoin.com "graphic designer" Pakistan',
        'site:glassdoor.com/Job "graphic designer" Pakistan',
        'site:glassdoor.com/Job "sales coordinator" Pakistan',
        'site:glassdoor.com/Job "computer operator" Pakistan',
        '"graphic designer" Pakistan WhatsApp vacancy',
        '"graphic designer" Pakistan email vacancy',
        '"graphic designer" Pakistan Facebook hiring',
        '"graphic designer" Pakistan Instagram hiring',
        '"graphic designer" Pakistan LinkedIn hiring',
        '"graphic designer" Lahore "60,000"',
        '"graphic designer" Lahore "60000"',
        '"graphic designer" Pakistan "60,000"',
        '"graphic designer" Pakistan "70,000"',
        '"graphic designer" Pakistan "80,000"',
        '"graphic designer" Pakistan "100,000"',
        '"computer operator" Pakistan WhatsApp job',
        '"data entry" Pakistan WhatsApp job',
        '"business coordinator" Pakistan email job',
        '"sales coordinator" Pakistan "60,000"',

        # Google-indexed company career sites: national Pakistani employers
        'site:careers.systemsltd.com graphic designer Pakistan',
        'site:systemsltd.com careers graphic designer Pakistan',
        'site:netsoltech.com careers graphic designer Pakistan',
        'site:arbisoft.com careers graphic designer Pakistan',
        'site:careers.jazz.com.pk graphic designer',
        'site:jazz.com.pk careers graphic designer',
        'site:ptcl.com.pk careers graphic designer',
        'site:engro.com careers graphic designer Pakistan',
        'site:packages.com.pk careers graphic designer Pakistan',
        'site:careers.hbl.com graphic designer Pakistan',
        'site:ubldigital.com careers graphic designer Pakistan',
        'site:meezanbank.com careers marketing coordinator Pakistan',
        'site:daraz.pk careers graphic designer Pakistan',
        'site:foodpanda.pk careers graphic designer Pakistan',

        # Google-indexed company career sites: multinational employers
        'site:careers.unilever.com graphic designer Pakistan',
        'site:jobs.nestle.com graphic designer Pakistan',
        'site:pepsicojobs.com graphic designer Pakistan',
        'site:careers.coca-colacompany.com graphic designer Pakistan',
        'site:careers.pandg.com graphic designer Pakistan',
        'site:jobs.dhl.com graphic designer Pakistan',
        'site:careers.emiratesgroupcareers.com graphic designer UAE',
        'site:careers.ibm.com graphic designer Pakistan',
        'site:careers.microsoft.com graphic designer Pakistan',
        'site:careers.adobe.com graphic designer',
        'site:careers.unilever.com marketing coordinator Pakistan',
        'site:jobs.nestle.com marketing coordinator Pakistan',

        # International employers and ATS career platforms indexed by Google
        'site:jobs.lever.co "graphic designer" Pakistan',
        'site:boards.greenhouse.io "graphic designer" Pakistan',
        'site:myworkdayjobs.com "graphic designer" Pakistan',
        'site:smartrecruiters.com "graphic designer" Pakistan',
        'site:jobs.ashbyhq.com "graphic designer" Pakistan',
        'site:icims.com "graphic designer" Pakistan',
        'site:jobs.lever.co "graphic designer" UAE',
        'site:boards.greenhouse.io "graphic designer" UAE',
        'site:myworkdayjobs.com "graphic designer" UAE',
        'site:jobs.lever.co "graphic designer" Saudi Arabia',
        'site:boards.greenhouse.io "graphic designer" Saudi Arabia',
        'site:myworkdayjobs.com "graphic designer" Saudi Arabia',
        'site:jobs.lever.co "graphic designer" UK',
        'site:boards.greenhouse.io "graphic designer" UK',
        'site:myworkdayjobs.com "graphic designer" UK',

        # Google web-search discovery for employer career pages and direct applications
        '"graphic designer" Pakistan "careers" "apply"',
        '"graphic designer" Pakistan "career" "apply now"',
        '"graphic designer" Pakistan "jobs" "apply now" -indeed -rozee',
        '"business coordinator" Pakistan "careers" "apply"',
        '"sales coordinator" Pakistan "careers" "apply"',
        '"computer operator" Pakistan "careers" "apply"',
        '"graphic designer" UAE "visa sponsorship" "apply"',
        '"graphic designer" Saudi Arabia "visa sponsorship" "apply"',
        '"graphic designer" UK "visa sponsorship" "apply"',
        '"graphic designer" Germany "relocation" "apply"',
        '"graphic designer" Netherlands "relocation" "apply"',
        '"graphic designer" Australia "relocation" "apply"',
        '"graphic designer" Canada "relocation" "apply"'
    ]
    # Deduplicate here, but let rotate_query_batch() enforce the per-run cap.
    # Keeping the full query pool is essential so the persisted cursor can rotate
    # across the complete country/role search space instead of only the first 250.
    return list(dict.fromkeys(qs))

def rotate_query_batch(all_queries, limit=250):
    """Persist a round-robin cursor so bounded runs cover the entire global query set."""
    state_path = ROOT / "data" / "job_search_state.json"
    state = {}
    try:
        state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    except Exception:
        state = {}
    unique = list(dict.fromkeys(all_queries))
    if not unique:
        return [], state
    start = int(state.get("query_cursor", 0)) % len(unique)
    count = min(limit, len(unique))
    batch = [unique[(start + offset) % len(unique)] for offset in range(count)]
    state["query_cursor"] = (start + count) % len(unique)
    state["query_count_total"] = len(unique)
    state["last_batch_count"] = len(batch)
    state_path.parent.mkdir(exist_ok=True)
    state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
    print(f"Global query rotation: {len(batch)} of {len(unique)} queries this run; next cursor {state['query_cursor']}.")
    return batch, state

def recent_enough(published):
    if not published:
        return True
    try:
        from email.utils import parsedate_to_datetime
        dt=parsedate_to_datetime(published)
        if dt.tzinfo is None:
            dt=dt.replace(tzinfo=timezone.utc)
        return dt >= datetime.now(timezone.utc)-timedelta(days=RECENT_DAYS)
    except Exception:
        return True

def looks_like_job(row):
    headline=row["title"].lower().strip()
    title=headline+" "+row["description"].lower()

    # Reject career content, search/result pages, listicles, and clearly closed vacancies.
    bad_phrases=[
        "how a ", "how to ", "salary guide", "career advice", "course",
        "training", "tips for", "interview questions", "resume tips",
        "job search", "jobs in ", "jobs near ", "job openings in ",
        "find jobs", "search jobs", "browse jobs", "what does a graphic designer do",
        "how to become", "career path", "graphic design tutorial",
        "learn graphic design", "degree in graphic design", "sample resume",
        "portfolio tips", "job description example",
        "expired", "position filled", "no longer accepting",
        "applications closed", "job expired", "vacancy closed"
    ]
    if any(x in title for x in bad_phrases):
        return False

    # Salary itself is NOT a reason to reject a listing. A salary page is rejected
    # only when it is clearly a salary-only article/page.
    if any(x in title for x in ["monthly salaries", "yearly salaries", "salary comparison", "salary report"]):
        return False

    # Reject pages that are clearly aggregators/listicles/search-result pages.
    if re.search(r'\b\d+(?:\+|\s+)?\s+(?:urgent\s+)?(?:graphic|creative|design|digital|sales|data|computer|office|admin|business|administrative)?\s*jobs?\b', headline):
        return False
    if any(x in headline for x in [
        "jobs, employment", "jobs employment", "job search results",
        "search results for", "results for", "all jobs", "job listings",
        "job opportunities", "jobs available", "jobs hiring"
    ]):
        return False
    if re.search(r'\b\d+\+?\s+.*\bjobs?\b.*\b(?:indeed|glassdoor|rozee|mustakbil)\b', headline):
        return False

    # Avoid roles explicitly restricted by gender when the restriction excludes Fahad.
    # This is intentionally conservative: only reject clear female-only wording.
    if re.search(r'\b(?:female|women|woman|ladies|lady)\b', title) and not re.search(r'\b(?:male|men|man)\b', title):
        return False

    # Require the actual vacancy role in the headline, not merely in an article
    # snippet or the search query. Hiring signals may be in the source description.
    role_terms=[r.lower() for r in PREF["graphic_roles"]+PREF["business_roles"]]
    role_hit=any(r in headline for r in role_terms) or any(x in headline for x in [
        "data entry","computer operator","office assistant","administrative assistant"
    ])
    hiring_signal=any(x in title for x in [
        "hiring","vacancy","vacancies","job","career","apply","recruiting",
        "opening","position","required","needed","walk in","walk-in",
        "send cv","submit resume","applications"
    ])
    return role_hit and hiring_signal

def salary_boost(row):
    text=(row["title"]+" "+row["description"]).lower().replace(",","")
    amounts=[]
    # PKR amounts such as 60,000, 60000, 60k, 80k.
    for m in re.finditer(r'(?:(?:rs.?|pkr)\s*)?(\d{2,3})(?:000|\s*k)\b', text):
        try:
            n=int(m.group(1))
            if n < 1000:
                n*=1000
            amounts.append(n)
        except ValueError:
            pass
    if re.search(r'(?:rs\.?|pkr)\s*60(?:000|\s*k)\b', text):
        amounts.append(60000)
    return 5 if any(n >= PREF.get("salary_priority",{}).get("preferred_minimum",60000) for n in amounts) else 0

def canonical_url(url):
    if not url:
        return ""
    try:
        p=urllib.parse.urlsplit(url)
        return urllib.parse.urlunsplit((p.scheme,p.netloc,p.path.rstrip("/"),"", ""))
    except Exception:
        return url.split("#",1)[0].split("?",1)[0]

def dedupe_key(row):
    # Google News often gives the same listing different RSS wrapper URLs.
    # Prefer a normalized title/source key so duplicate discoveries collapse.
    headline=re.sub(r"\s+"," ",re.sub(r"[^a-z0-9 ]+"," ",row.get("title","").lower())).strip()
    source=re.sub(r"\s+"," ",(row.get("source") or "").lower()).strip()
    if headline:
        return headline+"|"+source
    return canonical_url(row.get("url",""))

def main():
    seen=set()
    jobs=[]
    successful_queries=0
    consecutive_service_errors=0
    all_queries=build_queries()
    queries, query_state = rotate_query_batch(all_queries, limit=250)
    print(f"Starting {len(queries)} rotating global search queries.")
    for q in queries:
        try:
            rss_data=google_news_rss(q)
            successful_queries += 1
            consecutive_service_errors = 0
            for row in parse_rss(rss_data):
                key=dedupe_key(row)
                if key in seen or not recent_enough(row["published"]) or not looks_like_job(row):
                    continue
                seen.add(key)
                score,cv=score_job(row["title"],row["description"])
                score=min(100,score+salary_boost(row))
                if score >= PREF["min_match_score"]:
                    row.update({"match_score":score,"cv":cv,"query":q})
                    jobs.append(row)
            time.sleep(0.15)
        except urllib.error.HTTPError as e:
            print("Search failed:",q,e)
            if e.code in (429, 500, 502, 503, 504):
                consecutive_service_errors += 1
                if consecutive_service_errors >= 4:
                    print("Search provider circuit breaker opened after four consecutive service/rate-limit failures; stopping RSS queries to avoid wasting the workflow runtime.")
                    break
        except Exception as e:
            print("Search failed:",q,e)
    if successful_queries == 0 and (ROOT/"data"/"jobs.json").exists():
        print("No search query succeeded; preserving the previous job dataset instead of overwriting it with an empty result.")
        return
    print(f"Search queries completed successfully: {successful_queries}/{len(queries)}")
    jobs.sort(key=lambda x:(x["match_score"],x["published"]),reverse=True)
    out=ROOT/"data"
    out.mkdir(exist_ok=True)
    payload={
        "generated_at":datetime.now(timezone.utc).isoformat(),
        "recent_window_days":RECENT_DAYS,
        "salary_preference_pkr":PREF.get("salary_priority",{}).get("preferred_minimum",60000),
        "company_size_policy":PREF.get("company_size_policy"),
        "jobs":jobs[:100]
    }
    (out/"jobs.json").write_text(json.dumps(payload,indent=2,ensure_ascii=False))
    print(f"Collected {len(jobs)} recent matched listings from the last {RECENT_DAYS} days.")

if __name__=="__main__":
    main()
