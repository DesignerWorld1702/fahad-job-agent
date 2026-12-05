import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlparse

from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError

ROOT = Path(__file__).resolve().parents[1]
JOBS_PATH = ROOT / "data" / "jobs.json"
STATE_PATH = ROOT / "data" / "meta_ad_library_state.json"
ROLE_QUERIES = [
    "graphic designer hiring", "visual designer hiring", "creative designer hiring",
    "social media designer hiring", "marketing designer hiring", "brand designer hiring",
    "packaging designer hiring", "digital designer hiring", "content designer hiring",
    "business coordinator hiring", "sales coordinator hiring", "administrative assistant hiring",
    "office assistant hiring", "computer operator hiring", "data entry operator hiring",
    "graphic designer send CV", "designer required vacancy", "jobs in Lahore designer"
]
COUNTRIES = ["PK", "ALL"]
JOB_SIGNAL = re.compile(r"\b(hiring|we are hiring|vacancy|vacancies|job opening|job opportunity|apply now|send (?:your )?(?:cv|resume)|submit (?:your )?(?:cv|resume)|careers?|recruit(?:ment|ing)?|position available|required)\b", re.I)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?<!\w)(?:\+\d{1,3}[\s().-]?)?(?:\d[\s().-]?){8,14}(?!\w)")
ROLE_MAP = {
    "graphic designer": "Graphic Designer", "visual designer": "Visual Designer",
    "creative designer": "Creative Designer", "social media designer": "Social Media Designer",
    "marketing designer": "Marketing Designer", "brand designer": "Brand Designer",
    "packaging designer": "Packaging Designer", "digital designer": "Digital Designer",
    "content designer": "Content Designer", "business coordinator": "Business Coordinator",
    "sales coordinator": "Sales Coordinator", "administrative assistant": "Administrative Assistant",
    "office assistant": "Office Assistant", "computer operator": "Computer Operator",
    "data entry operator": "Data Entry Operator", "designer required vacancy": "Designer",
    "jobs in lahore designer": "Designer"
}

def norm(value):
    return re.sub(r"\s+", " ", (value or "")).strip()

def ad_cards(page):
    cards = []
    selectors = ["div[role='article']", "div[data-testid*='ad-library']"]
    for selector in selectors:
        loc = page.locator(selector)
        try:
            count = min(loc.count(), 40)
        except Exception:
            count = 0
        if count:
            for i in range(count):
                card = loc.nth(i)
                try:
                    text = norm(card.inner_text(timeout=1200))
                    if len(text) < 35:
                        continue
                    links = []
                    anchors = card.locator("a[href]")
                    for j in range(min(anchors.count(), 30)):
                        a = anchors.nth(j)
                        href = a.get_attribute("href") or ""
                        label = norm(a.inner_text(timeout=250))
                        if href.startswith("http") or href.startswith("/"):
                            links.append((label, href))
                    cards.append((text, links))
                except Exception:
                    continue
            if cards:
                break
    return cards

def main():
    payload = json.loads(JOBS_PATH.read_text(encoding="utf-8")) if JOBS_PATH.exists() else {"jobs": []}
    jobs = payload.get("jobs", [])
    seen = {hashlib.sha1((str(x.get("title", "")) + "|" + str(x.get("url", ""))).encode()).hexdigest() for x in jobs}
    state = json.loads(STATE_PATH.read_text(encoding="utf-8")) if STATE_PATH.exists() else {"next_query": 0}
    start = int(state.get("next_query", 0)) % len(ROLE_QUERIES)
    # Cover every role each scheduled run; use both Pakistan and broad/global library views.
    queries = [(ROLE_QUERIES[(start + i) % len(ROLE_QUERIES)], country) for i in range(len(ROLE_QUERIES)) for country in COUNTRIES]
    added = 0
    cards_seen = 0
    failures = 0
    login_or_blocked = 0
    from job_matcher import score_job
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1100},
                                user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36")
        for query, country in queries:
            url = "https://www.facebook.com/ads/library/?" + "&".join([
                "active_status=ACTIVE", "ad_type=ALL", "country=" + country,
                "q=" + quote(query), "search_type=keyword_unordered"
            ])
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=35000)
                page.wait_for_timeout(3500)
                body = norm(page.locator("body").inner_text(timeout=6000))
                if any(x in body.lower() for x in ("log in to facebook", "you must log in", "temporarily blocked", "something went wrong", "confirm your account")):
                    login_or_blocked += 1
                    print(f"Meta Ad Library access restricted for {country}: {query}")
                    continue
                cards = ad_cards(page)
                cards_seen += len(cards)
                for card_text, links in cards:
                    if not JOB_SIGNAL.search(card_text):
                        continue
                    role = next((label for key, label in ROLE_MAP.items() if key in query.lower()), "Designer")
                    score, cv = score_job(role, card_text)
                    if not cv or score < 55:
                        continue
                    external = []
                    for label, href in links:
                        absolute = href if href.startswith("http") else "https://www.facebook.com" + href
                        host = urlparse(absolute).netloc.lower()
                        if host and not any(x in host for x in ("facebook.com", "instagram.com", "fb.com", "meta.com")):
                            external.append((label, absolute))
                    cta = bool(re.search(r"\b(apply now|apply here|send (?:your )?(?:cv|resume)|email (?:your )?(?:cv|resume)|submit application|apply today)\b", card_text, re.I))
                    destination = next((href for label, href in external if re.search(r"apply|career|job|vacanc|work|form", label, re.I)), "")
                    if not destination and external:
                        destination = external[0][1]
                    listing_url = destination or url
                    title = role + " — Meta job advertisement"
                    key = hashlib.sha1((title + "|" + listing_url + "|" + card_text[:500]).encode()).hexdigest()
                    if key in seen:
                        continue
                    emails = sorted(set(EMAIL_RE.findall(card_text)))
                    phones = sorted(set(re.sub(r"\D", "", x) for x in PHONE_RE.findall(card_text)))
                    phones = [x for x in phones if 10 <= len(x) <= 15][:8]
                    invitation = bool(re.search(r"(send|email|submit|share).{0,50}(cv|resume|application)|apply.{0,30}(now|here|today)|whatsapp.{0,40}(cv|resume|apply)", card_text, re.I))
                    row = {
                        "title": title, "url": listing_url, "published": "",
                        "description": card_text[:6000],
                        "source": "Meta Ad Library (active Facebook/Instagram ad)",
                        "match_score": score, "cv": cv, "query": query + " | country=" + country,
                        "meta_paid_status": "active_ad_library_result",
                        "meta_ad_library_url": page.url,
                        "meta_advertiser_links": [href for _, href in links[:10]],
                        "meta_ad_review_only": not bool(destination and cta),
                        "discovered_contact_emails": emails, "discovered_contact_phones": phones,
                        "email_application_invited": invitation
                    }
                    jobs.append(row)
                    seen.add(key)
                    added += 1
                time.sleep(1.0)
            except (PlaywrightTimeoutError, Exception) as exc:
                failures += 1
                print(f"Meta Ad Library search failed ({country}, {query}): {type(exc).__name__}: {exc}")
        browser.close()
    payload["jobs"] = sorted(jobs, key=lambda x: (x.get("match_score", 0), x.get("published", "")), reverse=True)[:250]
    payload["meta_ad_library_search"] = {
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "queries_attempted": len(queries), "ad_cards_seen": cards_seen,
        "matching_ads_added": added, "failures": failures,
        "login_or_access_blocks": login_or_blocked,
        "source": "Public Meta Ad Library; active ads only; no account login or private feed scraping"
    }
    JOBS_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    state["next_query"] = (start + len(ROLE_QUERIES)) % len(ROLE_QUERIES)
    state["last_run_utc"] = datetime.now(timezone.utc).isoformat()
    STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")
    print(f"Meta Ad Library: queries={len(queries)}, cards_seen={cards_seen}, added={added}, failures={failures}, blocked={login_or_blocked}.")

if __name__ == "__main__":
    main()
