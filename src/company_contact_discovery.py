import json
import re
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse, urldefrag
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

ROOT = Path(__file__).resolve().parents[1]
QUEUE_PATH = ROOT / "data" / "application_queue.json"
MAX_JOBS = 100
MAX_PAGES_PER_JOB = 5
TIMEOUT = 12
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}")
CONTACT_HINTS = ("career", "recruit", "talent", "hiring", "hr", "jobs", "contact", "work-with-us", "join-us", "vacanc")
INVITE_RE = re.compile(
    r"(?:send|email|submit|share)\\s+(?:your\\s+)?(?:cv|resume|application)|"
    r"(?:apply|application)\\s+(?:by|via|through|to)\\s+email|"
    r"email\\s+(?:your\\s+)?(?:cv|resume|application)|"
    r"send\\s+(?:your\\s+)?application\\s+to\\s+[a-z0-9._%+-]+@",
    re.I
)
GENERIC_EMAILS = ("noreply", "no-reply", "donotreply", "example.com")

class PageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.text = []
        self._in_script = False
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("script", "style", "noscript"):
            self._in_script = True
        if tag == "a" and attrs.get("href"):
            self.links.append((attrs["href"], attrs.get("aria-label", "")))
    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self._in_script = False
    def handle_data(self, data):
        if not self._in_script:
            self.text.append(data)

def fetch_page(url):
    req = Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; FahadJobAgent/1.0; public-career-contact-discovery)"})
    with urlopen(req, timeout=TIMEOUT) as response:
        ctype = response.headers.get("Content-Type", "")
        if "text/html" not in ctype and "application/xhtml" not in ctype:
            return None
        raw = response.read(1_500_000)
    parser = PageParser()
    parser.feed(raw.decode("utf-8", errors="replace"))
    return parser

def same_site(a, b):
    pa, pb = urlparse(a), urlparse(b)
    return pa.scheme in ("http", "https") and pa.netloc.lower().removeprefix("www.") == pb.netloc.lower().removeprefix("www.")

def discover(item):
    start = item.get("application_url") or item.get("url") or ""
    if not start.startswith(("http://", "https://")):
        return [], False, []
    visited, targets, found, invited, sources = set(), [start], [], False, []
    base_host = urlparse(start).netloc
    while targets and len(visited) < MAX_PAGES_PER_JOB:
        url = urldefrag(targets.pop(0))[0]
        if url in visited or not same_site(start, url):
            continue
        visited.add(url)
        try:
            page = fetch_page(url)
            if page is None:
                continue
            text = " ".join(page.text)
            page_emails = [e.lower() for e in EMAIL_RE.findall(text)]
            relevant = [e for e in page_emails if not any(x in e for x in GENERIC_EMAILS)
                        and any(h in e for h in ("career", "recruit", "talent", "hiring", "hr", "jobs", "apply"))]
            if INVITE_RE.search(text):
                invited = True
                relevant.extend(e for e in page_emails if not any(x in e for x in GENERIC_EMAILS))
            if relevant:
                found.extend(relevant)
                sources.append(url)
            for href, label in page.links:
                target = urljoin(url, href)
                hint = (href + " " + label).lower()
                if any(h in hint for h in CONTACT_HINTS) and same_site(start, target):
                    if target not in visited and target not in targets:
                        targets.append(target)
        except (HTTPError, URLError, TimeoutError, ValueError) as exc:
            print(f"Contact discovery skipped {url}: {type(exc).__name__}")
        except Exception as exc:
            print(f"Contact discovery skipped {url}: {type(exc).__name__}")
        time.sleep(0.25)
    return list(dict.fromkeys(found))[:8], invited, sources

def main():
    if not QUEUE_PATH.exists():
        print("Application queue missing; contact discovery skipped.")
        return
    payload = json.loads(QUEUE_PATH.read_text(encoding="utf-8"))
    queue = payload.get("queue", [])
    inspected = 0
    added = 0
    for item in sorted(queue, key=lambda x: x.get("score") or 0, reverse=True):
        if inspected >= MAX_JOBS or (item.get("score") or 0) < 55:
            continue
        inspected += 1
        emails, invited, sources = discover(item)
        if emails:
            existing = item.get("page_emails") or []
            item["page_emails"] = list(dict.fromkeys(existing + emails))[:8]
            added += len(set(emails) - set(existing))
        if invited:
            item["email_application_invited"] = True
            item["email_contact_sources"] = sources
        item["company_contact_pages_checked"] = len(sources)
    QUEUE_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Public company contact discovery: inspected {inspected} listings; added {added} recruitment/application email contacts. Email sending still requires an explicit invitation.")

if __name__ == "__main__":
    main()
