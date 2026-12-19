#!/usr/bin/env python3
"""private-wrapped: build a "GitHub Wrapped" page that includes your private and
organization repositories.

Everything runs on your machine. The only network traffic is to api.github.com
(and your avatar on github.com). Nothing is uploaded anywhere.

Usage:
    python wrapped.py                 # current year, logged-in user
    python wrapped.py --year 2025
    python wrapped.py --open          # open the result in your browser
    python wrapped.py --demo --open   # made-up data, no token needed

Auth (first one found wins):
    1. --token TOKEN
    2. GH_TOKEN / GITHUB_TOKEN environment variable
    3. the GitHub CLI:  gh auth login   (then `gh auth token` is used)

The token needs access to your private repos: classic scope `repo` (+ `read:org`),
or a fine-grained token with read access to Contents, Metadata and Pull requests.
"""
import argparse
import base64
import datetime as dt
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

API = "https://api.github.com"
HERE = Path(__file__).resolve().parent
SEARCH_PAUSE = 2.3  # search API allows 30 requests/minute
LINES_BATCH = 80    # commits per GraphQL request when reading added/deleted lines


def log(msg):
    print(msg, file=sys.stderr, flush=True)


# ---------------------------------------------------------------------------
# Pure helpers (unit tested in tests/test_wrapped.py)
# ---------------------------------------------------------------------------
KNOWN_TYPES = {"feat", "fix", "docs", "chore", "test", "style", "refactor", "build", "ci", "perf", "revert"}
CONV = re.compile(r"^([A-Za-z]+)(?:\(([^)\n]{1,40})\))?!?:\s")
COAUTHOR = re.compile(r"^[ \t]*co-authored-by:[ \t]*(.*?)[ \t]*(?:<([^>\n]*)>)?[ \t]*$", re.I | re.M)
# A co-author counts as AI only on strong evidence: a [bot] account, an assistant's email domain, or a
# full product name. Bare first names ("Claude", "Jules", "Devin") are people unless the email says otherwise,
# because AI co-authors are named on the page and human ones never are.
AI_PRODUCT = re.compile(
    r"(claude( (code|opus|sonnet|haiku|fable|instant)\b.*| \d.*)"
    r"|(github )?copilot( (agent|chat|swe agent))?|copilot-swe-agent"
    r"|cursor( agent| ai)?|devin( ai)?|chatgpt|openai codex|codex( cli)?|gemini( code assist| cli)"
    r"|aider( \(.*\))?|windsurf|cascade|codeium|tabnine)", re.I)
AI_DOMAINS = ("anthropic.com", "openai.com", "cursor.com", "cursor.sh", "cognition.ai", "cognition-labs.com",
              "devin.ai", "codeium.com", "windsurf.com", "tabnine.com", "aider.chat")
OID = re.compile(r"[0-9a-f]{40}")


def parse_message(msg):
    """Reduce a commit message to the few facts the page uses. Never returns emails."""
    text = (msg or "").strip()
    head = text.split("\n", 1)[0].strip() if text else ""
    ctype = scope = None
    m = CONV.match(head)
    if m and m.group(1).lower() in KNOWN_TYPES:
        ctype = m.group(1).lower()
        scope = (m.group(2) or "").strip() or None
    people, seen = [], set()
    for raw, email in COAUTHOR.findall(text.replace("\r", "")):
        name = raw.strip()[:60]
        if not name or "@" in name:
            continue
        entry = {"name": name, "ai": is_ai(name, email)}   # decided here, while the email is still known
        if (name, entry["ai"]) not in seen:
            seen.add((name, entry["ai"]))
            people.append(entry)
    return {"type": ctype, "scope": scope, "one_char": head if len(head) == 1 else "", "coauthors": people}


def is_ai(name, email=""):
    """True when a co-author is an AI coding assistant. When unsure, False: humans are only counted."""
    name, email = (name or "").strip(), (email or "").strip().lower()
    if "[bot]" in name.lower() or "[bot]" in email:
        return True
    domain = email.rsplit("@", 1)[-1] if "@" in email else ""
    if any(domain == d or domain.endswith("." + d) for d in AI_DOMAINS):
        return True
    if domain == "users.noreply.github.com" and "copilot" in email.split("@", 1)[0]:
        return True
    return bool(AI_PRODUCT.fullmatch(name))


def lines_query(items):
    """GraphQL query that reads additions/deletions for (repo full name, oid) pairs.
    Returns (query, {"rN.cM": (repo, oid)}). Bad oids or repo names are skipped."""
    groups = {}
    for repo, oid in items:
        if not OID.fullmatch(oid or "") or (repo or "").count("/") != 1:
            continue
        owner, name = repo.split("/")
        if not owner or not name:
            continue
        groups.setdefault(repo, []).append(oid)
    parts, index = [], {}
    for ri, (repo, oids) in enumerate(groups.items()):
        owner, name = repo.split("/")
        inner = []
        for ci, oid in enumerate(oids):
            inner.append(f'c{ci}: object(oid: "{oid}") {{ ... on Commit {{ additions deletions }} }}')
            index[f"r{ri}.c{ci}"] = (repo, oid)
        parts.append(f"r{ri}: repository(owner: {json.dumps(owner)}, name: {json.dumps(name)}) {{ {' '.join(inner)} }}")
    return "query { " + " ".join(parts) + " }", index


def build_payload(login, name, year, commits, prs, reviewed, repos, calendar=None, years=None, new_repos=None):
    """commits: dicts {repo, date, message, parents, add, del}; prs: dicts {repo, created, merged_at, state, title};
    repos: {full_name: {...}}. Returns the compact JSON object the template reads."""
    names = sorted(repos)
    idx = {n: i for i, n in enumerate(names)}
    types, scopes, coauthors = [], [], []
    tix, six, cix = {}, {}, {}

    def intern(value, table, lookup):
        if value is None:
            return -1
        if value not in lookup:
            lookup[value] = len(table)
            table.append(value)
        return lookup[value]

    out_commits = []
    for c in commits:
        info = parse_message(c.get("message"))
        co = []
        for person in info["coauthors"]:
            key = (person["name"], person["ai"])
            if key not in cix:
                cix[key] = len(coauthors)
                coauthors.append(dict(person))
            if cix[key] not in co:
                co.append(cix[key])
        add = c.get("add")
        dele = c.get("del")
        out_commits.append([
            idx[c["repo"]], c["date"],
            -1 if add is None else int(add), -1 if dele is None else int(dele),
            1 if (c.get("parents") or 0) > 1 else 0,
            intern(info["type"], types, tix), intern(info["scope"], scopes, six),
            info["one_char"], co,
        ])
    out_prs = []
    for p in prs:
        r = repos.get(p["repo"], {})
        external = not r.get("owner_is_user") and not r.get("private", True)
        state = "merged" if p.get("merged_at") else (p.get("state") or "closed")
        out_prs.append([idx[p["repo"]], p["created"], 1 if p.get("merged_at") else 0, p.get("merged_at"), state,
                        (p.get("title") or "")[:140] if external else None])
    return {
        "login": login,
        "name": name,
        "year": year,
        "generated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "repos": [repos[n] for n in names],
        "commits": out_commits,
        "types": types,
        "scopes": scopes,
        "coauthors": coauthors,
        "prs": out_prs,
        "reviewed": reviewed,
        "calendar": calendar,
        "years": years,
        "newRepos": new_repos,
    }


def fonts_css(folder=HERE / "fonts"):
    """@font-face rules with the bundled fonts inlined, so the page needs no font server."""
    faces = [("Bricolage Grotesque", "BricolageGrotesque-latin.woff2", "200 800"),
             ("JetBrains Mono", "JetBrainsMono-latin.woff2", "100 800")]
    css = []
    for family, file, weight in faces:
        p = Path(folder) / file
        if p.exists():
            b64 = base64.b64encode(p.read_bytes()).decode("ascii")
            css.append(f"@font-face{{font-family:'{family}';font-weight:{weight};font-display:swap;"
                       f"src:url(data:font/woff2;base64,{b64}) format('woff2')}}")
    return "".join(css)


def embed(template, data, fonts_css=""):
    """Put the fonts, then the data, into the template. Fonts go first so nothing in the
    data can land in the CSS slot; every "<" in the JSON is escaped so it cannot end the script."""
    payload = json.dumps(data, separators=(",", ":"), ensure_ascii=False).replace("<", "\\u003c")
    return template.replace("/*__FONTS__*/", fonts_css, 1).replace("/*__DATA__*/null", payload, 1)


# ---------------------------------------------------------------------------
# Demo data: a made-up year, so anyone can preview the page without a token
# ---------------------------------------------------------------------------
def demo_data(year):
    rnd = random.Random(year)
    login = "octo-demo"
    repo_specs = [
        ("octo-demo/atlas-dashboard", True, "TypeScript", {"TypeScript": 900000, "CSS": 60000, "HTML": 12000}),
        ("acme-corp/billing-api", True, "Python", {"Python": 700000, "Shell": 9000, "Dockerfile": 1500}),
        ("acme-corp/mobile-app", True, "Dart", {"Dart": 500000, "Kotlin": 20000, "Swift": 18000}),
        ("octo-demo/portfolio", False, "JavaScript", {"JavaScript": 120000, "CSS": 40000, "HTML": 30000}),
        ("octo-demo/ray-tracer", False, "Rust", {"Rust": 80000}),
        ("octo-demo/dotfiles", False, "Shell", {"Shell": 9000, "Lua": 4000}),
        ("octo-demo/ml-notebooks", True, "Python", {"Python": 150000, "Jupyter Notebook": 400000}),
        ("octo-demo/cli-tools", False, "Go", {"Go": 60000}),
        ("opensource/awesome-lib", False, "TypeScript", {"TypeScript": 2000000}),
    ]
    repos = {}
    for full, private, lang, langs in repo_specs:
        repos[full] = {"name": full, "private": private, "language": lang, "stars": rnd.randint(0, 40),
                       "owner_is_user": full.startswith(login + "/"), "fork": False, "langs": langs}
    weights = [30, 22, 12, 8, 5, 3, 8, 6, 1]
    month_w = [2, 3, 4, 6, 9, 14, 7, 1, 1, 10, 12, 8]
    hour_w = [2, 1, 0, 0, 0, 0, 1, 3, 9, 16, 20, 22, 14, 12, 15, 18, 17, 14, 7, 4, 6, 6, 5, 3]
    kinds = ["feat", "fix", "docs", "chore", "test", "refactor", None, None]
    scopes = ["api", "auth", "dashboard", "billing", "ui", "deploy", "sync"]
    ai_names = ["Claude Sonnet 5.5", "Claude Opus 5.5", "GitHub Copilot"]
    words = ["add", "update", "handle", "refine", "wire", "clean up", "speed up", "rename"]
    nouns = ["invoice export", "login flow", "chart tooltips", "retry logic", "settings page", "cache layer"]
    today = dt.date.today()
    last = min(dt.date(year, 12, 31), today) if year >= today.year else dt.date(year, 12, 31)

    def day_in_year(month, day):
        """Demo dates never land after today, so the calendar and the commits agree."""
        d = dt.date(year, month, day)
        return d if d <= last else dt.date(year, 1, 1) + dt.timedelta(days=rnd.randint(0, (last - dt.date(year, 1, 1)).days))

    commits = []
    for _ in range(940):
        d0 = day_in_year(rnd.choices(range(1, 13), month_w)[0], rnd.randint(1, 28))
        month, day = d0.month, d0.day
        hour = rnd.choices(range(24), hour_w)[0]
        repo = rnd.choices([r[0] for r in repo_specs], weights)[0]
        kind = rnd.choice(kinds)
        if rnd.random() < 0.03:
            msg = rnd.choice(["a", "a", "wip", "x"])
        elif kind:
            sc = rnd.choice(scopes + [None])
            msg = f"{kind}{f'({sc})' if sc else ''}: {rnd.choice(words)} {rnd.choice(nouns)}"
        else:
            msg = f"{rnd.choice(words).capitalize()} {rnd.choice(nouns)}"
        if rnd.random() < 0.45:
            msg += f"\n\nCo-Authored-By: {rnd.choice(ai_names)} <noreply@example.com>"
        elif rnd.random() < 0.05:
            msg += "\n\nCo-authored-by: Alex Rivera <alex@example.com>"
        add = int(rnd.lognormvariate(4.3, 1.3))
        commits.append({"repo": repo, "date": f"{year}-{month:02d}-{day:02d}T{hour:02d}:{rnd.randint(0, 59):02d}:00+05:00",
                        "message": msg, "parents": 2 if rnd.random() < 0.06 else 1,
                        "add": add, "del": int(add * rnd.uniform(0.05, 0.6))})
    commits.append({"repo": "octo-demo/atlas-dashboard", "date": f"{year}-03-02T10:00:00+05:00", "message": "initial",
                    "parents": 1, "add": 640000, "del": 0})
    prs = []
    for _ in range(118):
        d0 = day_in_year(rnd.choices(range(1, 13), month_w)[0], rnd.randint(1, 28))
        created = dt.datetime(year, d0.month, d0.day, rnd.randint(8, 19), rnd.randint(0, 59), tzinfo=dt.timezone.utc)
        merged = created + dt.timedelta(minutes=rnd.choice([2, 3, 5, 12, 40, 300, 2000])) if rnd.random() < 0.93 else None
        prs.append({"repo": rnd.choices([r[0] for r in repo_specs[:4]], [5, 4, 2, 1])[0],
                    "created": created.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "merged_at": merged.strftime("%Y-%m-%dT%H:%M:%SZ") if merged else None,
                    "state": "closed" if merged else rnd.choice(["open", "closed"]), "title": "internal change"})
    for title, merged in (("Fix race in the retry queue", True), ("Add Uzbek locale", True), ("Faster tree diff", False)):
        prs.append({"repo": "opensource/awesome-lib", "created": f"{year}-06-1{len(prs) % 9}T09:00:00Z",
                    "merged_at": f"{year}-06-20T09:00:00Z" if merged else None, "state": "closed" if merged else "open", "title": title})
    # contribution calendar = commits + PRs per day (days already in the past only)
    end = last
    per_day = {}
    for c in commits:
        per_day[c["date"][:10]] = per_day.get(c["date"][:10], 0) + 1
    for p in prs:
        per_day[p["created"][:10]] = per_day.get(p["created"][:10], 0) + 1
    cal, d = [], dt.date(year, 1, 1)
    while d <= end:
        cal.append([d.isoformat(), per_day.get(d.isoformat(), 0)])
        d += dt.timedelta(days=1)
    total = sum(n for _, n in cal)
    years = {str(year - 3): 41, str(year - 2): 188, str(year - 1): 402, str(year): total}
    new_repos = [[f"{day_in_year(rnd.choices(range(1, 13), month_w)[0], rnd.randint(1, 28)).isoformat()}T10:00:00Z",
                  1 if rnd.random() < 0.15 else 0, 1 if rnd.random() < 0.5 else 0] for _ in range(23)]
    data = build_payload(login, "Demo Developer", year, commits, prs, 37, repos, cal, years, new_repos)
    data["demo"] = True
    return data


# ---------------------------------------------------------------------------
# GitHub access
# ---------------------------------------------------------------------------
def find_token(cli_token):
    if cli_token:
        return cli_token
    for var in ("GH_TOKEN", "GITHUB_TOKEN"):
        if os.environ.get(var):
            return os.environ[var]
    gh = shutil.which("gh")
    if not gh:
        for p in (r"C:\Program Files\GitHub CLI\gh.exe", "/usr/local/bin/gh", "/opt/homebrew/bin/gh"):
            if os.path.exists(p):
                gh = p
                break
    if gh:
        try:
            out = subprocess.run([gh, "auth", "token"], capture_output=True, text=True, timeout=20)
            if out.returncode == 0 and out.stdout.strip():
                return out.stdout.strip()
        except Exception:
            pass
    sys.exit(
        "No GitHub token found.\n"
        "  Easiest: install the GitHub CLI (https://cli.github.com) and run:  gh auth login -s repo,read:org\n"
        "  Or set GH_TOKEN to a personal access token with access to your private repos.\n"
        "  Or preview the page with made-up data:  python wrapped.py --demo --open"
    )


class SameHostRedirect(urllib.request.HTTPRedirectHandler):
    """Follow redirects, but never send the token to a different host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and urllib.parse.urlsplit(newurl).hostname != urllib.parse.urlsplit(req.full_url).hostname:
            new.remove_header("Authorization")
        return new


OPENER = urllib.request.build_opener(SameHostRedirect)


class Client:
    def __init__(self, token):
        self.token = token
        self.last_search = 0.0

    def _headers(self):
        return {
            "Authorization": "Bearer " + self.token,
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "private-wrapped",
        }

    def get(self, path, params=None, search=False, tries=6, body=None):
        url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
        for attempt in range(tries):
            if search:
                wait = SEARCH_PAUSE - (time.time() - self.last_search)
                if wait > 0:
                    time.sleep(wait)
                self.last_search = time.time()
            data = json.dumps(body).encode("utf-8") if body is not None else None
            req = urllib.request.Request(url, data=data, headers=self._headers(), method="POST" if data else "GET")
            try:
                with OPENER.open(req, timeout=60) as r:
                    return json.loads(r.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                text = e.read().decode("utf-8", "replace")
                if e.code in (403, 429) and ("rate limit" in text.lower() or e.headers.get("Retry-After")):
                    delay = int(e.headers.get("Retry-After") or 0) or 65
                    log(f"  rate limited, waiting {delay}s ...")
                    time.sleep(delay)
                    continue
                if e.code in (502, 503, 504):
                    time.sleep(3 * (attempt + 1))
                    continue
                if e.code == 401:
                    sys.exit("GitHub rejected the token (401). Run `gh auth login` again or check GH_TOKEN.")
                if e.code == 404:
                    return None
                raise RuntimeError(f"GitHub API {e.code} for {path}: {text[:300]}") from None
            except urllib.error.URLError:
                time.sleep(3 * (attempt + 1))
        raise RuntimeError("GitHub API kept failing for " + path)

    def graphql(self, query, variables=None):
        """Returns the `data` object, or None when GitHub answers with errors only."""
        res = self.get("/graphql", body={"query": query, "variables": variables or {}})
        if not res:
            return None
        if res.get("errors") and not res.get("data"):
            log("  GraphQL: " + "; ".join(str(e.get("message")) for e in res["errors"])[:200])
            return None
        return res.get("data")


def search_windowed(client, kind, base_q, start, end, label):
    """Fetch every result of a search, splitting the date range so no window
    exceeds the 1000-result cap of the search API. Yields raw items."""
    path = "/search/commits" if kind == "commits" else "/search/issues"
    qual = "author-date" if kind == "commits" else "created"

    def window(a, b):
        q = f"{base_q} {qual}:{a.isoformat()}..{b.isoformat()}"
        first = client.get(path, {"q": q, "per_page": 1}, search=True)
        total = first["total_count"] if first else 0
        if total == 0:
            return
        if total > 1000 and a < b:
            mid = a + (b - a) // 2
            yield from window(a, mid)
            yield from window(mid + dt.timedelta(days=1), b)
            return
        if total > 1000:
            log(f"  warning: {a} has {total} {label}; only the first 1000 are fetched")
        pages = min((total + 99) // 100, 10)
        for page in range(1, pages + 1):
            data = client.get(path, {"q": q, "per_page": 100, "page": page}, search=True)
            yield from (data or {}).get("items", [])
        log(f"  {a} .. {b}: {total} {label}")

    yield from window(start, end)


def fetch_lines(client, commits):
    """Fill c['add'] / c['del'] for each commit, LINES_BATCH at a time. Leaves None where unknown."""
    todo = [(c["repo"], c["oid"]) for c in commits]
    got = {}
    for k in range(0, len(todo), LINES_BATCH):
        q, index = lines_query(todo[k:k + LINES_BATCH])
        if not index:
            continue
        data = client.graphql(q) or {}
        for alias, key in index.items():
            r, c = alias.split(".")
            obj = (data.get(r) or {}).get(c) or {}
            if "additions" in obj:
                got[key] = (obj["additions"], obj["deletions"])
        log(f"  lines: {min(k + LINES_BATCH, len(todo))}/{len(todo)}")
    for c in commits:
        c["add"], c["del"] = got.get((c["repo"], c["oid"]), (None, None))


def fetch_calendar(client, login, year):
    """GitHub's contribution calendar for `year` and the yearly totals. (None, None) if unavailable."""
    q = """query($login:String!,$from:DateTime!,$to:DateTime!){user(login:$login){
      contributionsCollection(from:$from,to:$to){contributionYears
        contributionCalendar{weeks{contributionDays{date contributionCount}}}}}}"""
    data = client.graphql(q, {"login": login, "from": f"{year}-01-01T00:00:00Z", "to": f"{year}-12-31T23:59:59Z"})
    cc = ((data or {}).get("user") or {}).get("contributionsCollection")
    if not cc:
        return None, None
    today = dt.date.today().isoformat()
    cal = [[d["date"], d["contributionCount"]] for w in cc["contributionCalendar"]["weeks"] for d in w["contributionDays"]
           if d["date"].startswith(str(year)) and d["date"] <= today]
    yrs = sorted(int(y) for y in cc.get("contributionYears") or [])
    if not yrs:
        return cal, None
    parts = " ".join(f'y{y}: contributionsCollection(from:"{y}-01-01T00:00:00Z",to:"{y}-12-31T23:59:59Z"){{contributionCalendar{{totalContributions}}}}'
                     for y in yrs)
    data = client.graphql(f"query($login:String!){{user(login:$login){{{parts}}}}}", {"login": login})
    user = (data or {}).get("user") or {}
    years = {str(y): user[f"y{y}"]["contributionCalendar"]["totalContributions"] for y in yrs if user.get(f"y{y}")}
    return cal, years or None


def fetch_new_repos(client, login, me, year):
    """[[created_at, fork, private], ...] for repos `login` owns that were created in `year` (no names)."""
    out = []
    path = "/user/repos" if login.lower() == me.lower() else f"/users/{login}/repos"
    params = {"per_page": 100, "affiliation": "owner"} if path == "/user/repos" else {"per_page": 100, "type": "owner"}
    for page in range(1, 30):
        items = client.get(path, dict(params, page=page)) or []
        for r in items:
            if (r.get("created_at") or "").startswith(str(year)):
                out.append([r["created_at"], 1 if r.get("fork") else 0, 1 if r.get("private") else 0])
        if len(items) < 100:
            break
    return out


def collect(client, login, me, year, with_lines=True):
    today = dt.date.today()
    start = dt.date(year, 1, 1)
    end = min(dt.date(year, 12, 31), today)
    if start > today:
        sys.exit(f"{year} has not started yet.")

    log(f"Fetching commits by {login} for {year} ...")
    commits, seen = [], set()
    for it in search_windowed(client, "commits", f"author:{login}", start, end, "commits"):
        repo = it["repository"]["full_name"]
        key = (repo, it["sha"])
        if key in seen:
            continue
        seen.add(key)
        commits.append({"repo": repo, "oid": it["sha"], "date": it["commit"]["author"]["date"],
                        "message": it["commit"].get("message") or "", "parents": len(it.get("parents") or [])})
    log(f"  total: {len(commits)} commits")

    log("Fetching pull requests ...")
    prs, seen = [], set()
    for it in search_windowed(client, "issues", f"author:{login} type:pr", start, end, "PRs"):
        repo = it["repository_url"].rsplit("/repos/", 1)[-1]
        key = (repo, it["number"])
        if key in seen:
            continue
        seen.add(key)
        prs.append({"repo": repo, "created": it["created_at"], "merged_at": (it.get("pull_request") or {}).get("merged_at"),
                    "state": it.get("state"), "title": it.get("title")})
    log(f"  total: {len(prs)} PRs")

    log("Counting reviews ...")
    q = f"reviewed-by:{login} type:pr -author:{login} created:{start.isoformat()}..{end.isoformat()}"
    rv = client.get("/search/issues", {"q": q, "per_page": 1}, search=True)
    reviewed = rv["total_count"] if rv else 0

    log("Reading repo details and languages ...")
    repos = {}
    for n in sorted({c["repo"] for c in commits} | {p["repo"] for p in prs}):
        info = client.get(f"/repos/{n}") or {}
        langs = client.get(f"/repos/{n}/languages") or {}
        top = dict(sorted(langs.items(), key=lambda kv: -kv[1])[:12])
        repos[n] = {
            "name": n,
            "private": bool(info.get("private", True)),
            "language": info.get("language"),
            "stars": info.get("stargazers_count", 0),
            "owner_is_user": n.split("/")[0].lower() == login.lower(),
            "fork": bool(info.get("fork")),
            "langs": top,
        }

    if with_lines and commits:
        log("Reading added/deleted lines ...")
        fetch_lines(client, commits)

    log("Reading the contribution calendar ...")
    calendar, years = fetch_calendar(client, login, year)

    log("Counting new repos ...")
    try:
        new_repos = fetch_new_repos(client, login, me, year)
    except RuntimeError as e:
        log(f"  skipped: {e}")
        new_repos = None
    return commits, prs, reviewed, repos, calendar, years, new_repos


def main():
    ap = argparse.ArgumentParser(description="Build a GitHub Wrapped page that includes private and org repos.")
    ap.add_argument("--year", type=int, default=dt.date.today().year)
    ap.add_argument("--user", help="GitHub login (default: the user the token belongs to)")
    ap.add_argument("--token", help="GitHub token (default: GH_TOKEN, GITHUB_TOKEN or `gh auth token`)")
    ap.add_argument("--out", help="output file (default: wrapped-<year>.html)")
    ap.add_argument("--open", action="store_true", help="open the page when done")
    ap.add_argument("--no-lines", action="store_true", help="skip reading added/deleted lines (faster)")
    ap.add_argument("--demo", action="store_true", help="build the page from made-up data (no token, no network)")
    args = ap.parse_args()

    if args.demo:
        data = demo_data(args.year)
        out = Path(args.out or f"wrapped-{args.year}-demo.html")
    else:
        client = Client(find_token(args.token))
        me = client.get("/user")
        if not me:
            sys.exit("Could not read your GitHub profile with that token.")
        login = args.user or me["login"]
        if login.lower() != me["login"].lower():
            log(f"note: fetching public + shared data for {login}; only the token owner's private repos are visible.")
        commits, prs, reviewed, repos, calendar, years, new_repos = collect(client, login, me["login"], args.year, not args.no_lines)
        if not commits:
            log("No commits found. Common reasons: wrong year, commits made with an email that is not linked to "
                "your GitHub account, or an org that blocks this token (check Settings > Applications / SSO).")
        name = me.get("name") if login.lower() == me["login"].lower() else login
        data = build_payload(login, name, args.year, commits, prs, reviewed, repos, calendar, years, new_repos)
        out = Path(args.out or f"wrapped-{args.year}.html")

    template = (HERE / "template.html").read_text(encoding="utf-8")
    out.write_text(embed(template, data, fonts_css()), encoding="utf-8")
    log(f"\nDone: {out.resolve()}")
    if args.open:
        webbrowser.open(out.resolve().as_uri())
    if not args.demo:
        log("Open it, then use the Privacy panel to blur, rename or hide any repo before sharing.")


if __name__ == "__main__":
    main()
