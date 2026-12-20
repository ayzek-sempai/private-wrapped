#!/usr/bin/env python3
"""private-wrapped: build a "GitHub Wrapped" page that includes your private and
organization repositories.

Everything runs on your machine. The only network traffic is to api.github.com
(and your avatar on github.com). Nothing is uploaded anywhere.

Usage:
    python wrapped.py                 # current year, logged-in user
    python wrapped.py --year 2025
    python wrapped.py --open          # open the result in your browser

Auth (first one found wins):
    1. --token TOKEN
    2. GH_TOKEN / GITHUB_TOKEN environment variable
    3. the GitHub CLI:  gh auth login   (then `gh auth token` is used)

The token needs access to your private repos: classic scope `repo` (+ `read:org`),
or a fine-grained token with read access to Contents, Metadata and Pull requests.
"""
import argparse
import datetime as dt
import json
import os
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


def log(msg):
    print(msg, file=sys.stderr, flush=True)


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
        "  Or set GH_TOKEN to a personal access token with access to your private repos."
    )


def _github_host(api_url: str) -> str:
    url = api_url.rstrip("/")
    if url == "https://api.github.com":
        return "https://github.com"
    if url.endswith("/api/v3"):
        return url[:-7]
    parsed = urllib.parse.urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}"


class Client:
    def __init__(self, token, api_url=API):
        self.token = token
        self.api_url = api_url.rstrip("/")
        self.last_search = 0.0

    def graphql(self, query, variables=None):
        url = self.api_url.rsplit("/api/v3", 1)[0] + "/graphql" if "/api/v3" in self.api_url else "https://api.github.com/graphql"
        req = urllib.request.Request(
            url,
            data=json.dumps({"query": query, "variables": variables or {}}).encode("utf-8"),
            headers={
                "Authorization": "Bearer " + self.token,
                "Content-Type": "application/json",
                "User-Agent": "private-wrapped",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                res = json.loads(r.read().decode("utf-8"))
                return res.get("data")
        except Exception:
            return None

    def get(self, path, params=None, search=False, tries=6):
        url = self.api_url + path + ("?" + urllib.parse.urlencode(params) if params else "")

        for attempt in range(tries):
            if search:
                wait = SEARCH_PAUSE - (time.time() - self.last_search)
                if wait > 0:
                    time.sleep(wait)
                self.last_search = time.time()
            req = urllib.request.Request(url, headers={
                "Authorization": "Bearer " + self.token,
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "private-wrapped",
            })
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    return json.loads(r.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                body = e.read().decode("utf-8", "replace")
                if e.code in (403, 429) and ("rate limit" in body.lower() or e.headers.get("Retry-After")):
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
                raise RuntimeError(f"GitHub API {e.code} for {path}: {body[:300]}") from None
            except urllib.error.URLError:
                time.sleep(3 * (attempt + 1))
        raise RuntimeError("GitHub API kept failing for " + path)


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


def collect(client, login, year):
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
        commits.append((repo, it["commit"]["author"]["date"], bool(it["repository"]["private"])))
    log(f"  total: {len(commits)} commits")

    log("Fetching pull requests ...")
    prs, seen = [], set()
    for it in search_windowed(client, "issues", f"author:{login} type:pr", start, end, "PRs"):
        repo = it["repository_url"].rsplit("/repos/", 1)[-1]
        key = (repo, it["number"])
        if key in seen:
            continue
        seen.add(key)
        merged = bool((it.get("pull_request") or {}).get("merged_at"))
        prs.append((repo, it["created_at"], merged))
    log(f"  total: {len(prs)} PRs")

    log("Counting reviews ...")
    q = f"reviewed-by:{login} type:pr -author:{login} created:{start.isoformat()}..{end.isoformat()}"
    rv = client.get("/search/issues", {"q": q, "per_page": 1}, search=True)
    reviewed = rv["total_count"] if rv else 0

    log("Checking commit totals across all branches via GraphQL ...")
    query = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $from, to: $to) {
          totalCommitContributions
        }
      }
    }
    """
    from_iso = f"{start.isoformat()}T00:00:00Z"
    to_iso = f"{end.isoformat()}T23:59:59Z"
    gql_res = client.graphql(query, {"login": login, "from": from_iso, "to": to_iso})
    total_all_branches = None
    if gql_res and gql_res.get("user"):
        coll = gql_res["user"].get("contributionsCollection") or {}
        total_all_branches = coll.get("totalCommitContributions")
        if total_all_branches is not None:
            log(f"  total commits across all branches (GraphQL): {total_all_branches}")

    log("Reading repo details ...")
    names = sorted({c[0] for c in commits} | {p[0] for p in prs})
    repos = {}
    for n in names:
        info = client.get(f"/repos/{n}") or {}
        langs_data = client.get(f"/repos/{n}/languages") or {}
        repos[n] = {
            "name": n,
            "private": bool(info.get("private", True)),
            "language": info.get("language"),
            "languages": langs_data if isinstance(langs_data, dict) else {},
            "stars": info.get("stargazers_count", 0),
            "owner_is_user": n.split("/")[0].lower() == login.lower(),
        }
    return commits, prs, reviewed, repos, total_all_branches


def demo_data(year):
    """Deterministic fake activity so the page can be tried (and developed) without a token."""
    import random

    rnd = random.Random(year)
    # name, private, language, relative weight
    repos = [
        ("acme-corp/payments-api", True, "Go", 30, {"Go": 45000, "SQL": 5000}),
        ("acme-corp/web-app", True, "TypeScript", 26, {"TypeScript": 38000, "HTML": 4000, "CSS": 3000}),
        ("acme-corp/infra", True, "HCL", 14, {"HCL": 18000, "Shell": 2000}),
        ("acme-corp/mobile", True, "Kotlin", 6, {"Kotlin": 12000}),
        ("demo-user/side-project", True, "Python", 12, {"Python": 15000}),
        ("demo-user/open-source-lib", False, "Python", 8, {"Python": 10000}),
        ("demo-user/dotfiles", False, "Shell", 4, {"Shell": 3000}),
    ]
    repos.sort(key=lambda r: r[0])
    weights = [r[3] for r in repos]
    today = dt.date.today()
    end = min(dt.date(year, 12, 31), today) if year == today.year else dt.date(year, 12, 31)
    month_boost = [0.5, 0.6, 0.9, 0.8, 0.7, 0.9, 0.4, 0.5, 1.0, 1.2, 1.6, 1.0]
    hour_w = [5, 5, 3, 2, 1, 1, 1, 1, 2, 4, 6, 7, 5, 6, 8, 8, 8, 7, 5, 6, 7, 7, 6, 6]
    commits, prs = [], []
    day = dt.date(year, 1, 1)
    streak_left = 0
    while day <= end:
        if streak_left == 0 and rnd.random() < 0.03:
            streak_left = rnd.randint(4, 12)
        p = 0.85 if streak_left else (0.22 if day.weekday() < 5 else 0.12) * month_boost[day.month - 1]
        streak_left = max(0, streak_left - 1)
        if rnd.random() < p:
            n = 1 + int(rnd.expovariate(0.28) * month_boost[day.month - 1])
            focus = rnd.choices(range(len(repos)), weights=weights)[0]
            for _ in range(min(n, 40)):
                ri = focus if rnd.random() < 0.7 else rnd.choices(range(len(repos)), weights=weights)[0]
                h = rnd.choices(range(24), weights=hour_w)[0]
                ts = dt.datetime(day.year, day.month, day.day, h, rnd.randrange(60), rnd.randrange(60))
                commits.append([ri, ts.strftime("%Y-%m-%dT%H:%M:%SZ")])
                if rnd.random() < 0.3:
                    prs.append([ri, ts.strftime("%Y-%m-%dT%H:%M:%SZ"), 1 if rnd.random() < 0.94 else 0])
        day += dt.timedelta(days=1)
    return {
        "login": "demo-user", "name": "Demo User", "year": year, "demo": True,
        "generated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "repos": [{"name": n, "private": pv, "language": lang, "languages": langs, "stars": 0, "owner_is_user": n.startswith("demo-user/")}
                  for n, pv, lang, _, langs in repos],
        "commits": commits, "prs": prs, "reviewed": 14,
    }


def write_page(data, out_path, open_after):
    template = (HERE / "template.html").read_text(encoding="utf-8")
    payload = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    out = Path(out_path)
    out.write_text(template.replace("/*__DATA__*/null", payload), encoding="utf-8")
    log(f"\nDone: {out.resolve()}")
    if open_after:
        webbrowser.open(out.resolve().as_uri())


def main():
    ap = argparse.ArgumentParser(description="Build a GitHub Wrapped page that includes private and org repos.")
    ap.add_argument("--year", type=int, default=dt.date.today().year)
    ap.add_argument("--user", help="GitHub login (default: the user the token belongs to)")
    ap.add_argument("--token", help="GitHub token (default: GH_TOKEN, GITHUB_TOKEN or `gh auth token`)")
    ap.add_argument("--api-url", default=API, help="GitHub API base URL (default: https://api.github.com)")
    ap.add_argument("--out", help="output file (default: wrapped-<year>.html)")
    ap.add_argument("--json", nargs="?", const="default", metavar="FILE", help="write raw collected data as JSON instead of HTML")
    ap.add_argument("--open", action="store_true", help="open the page when done")
    ap.add_argument("--demo", action="store_true", help="use fake sample data, no token or network needed")
    args = ap.parse_args()

    if args.json:
        if args.json != "default":
            json_file = args.json
        elif args.out:
            json_file = args.out
        else:
            json_file = f"wrapped-{args.year}-demo.json" if args.demo else f"wrapped-{args.year}.json"

    if args.demo:
        data = demo_data(args.year)
        data["api_url"] = args.api_url
        data["github_host"] = _github_host(args.api_url)
        if args.json:
            out = Path(json_file)
            out.write_text(json.dumps(data, indent=2), encoding="utf-8")
            log(f"\nDone: {out.resolve()}")
            if args.open:
                webbrowser.open(out.resolve().as_uri())
            return
        write_page(data, args.out or f"wrapped-{args.year}-demo.html", args.open)
        return

    client = Client(find_token(args.token), api_url=args.api_url)
    me = client.get("/user")
    if not me:
        sys.exit("Could not read your GitHub profile with that token.")
    login = args.user or me["login"]
    if login.lower() != me["login"].lower():
        log(f"note: fetching public + shared data for {login}; only the token owner's private repos are visible.")

    commits, prs, reviewed, repos, total_all_branches = collect(client, login, args.year)
    if not commits:
        log("No commits found. Common reasons:\n"
            "  1. Wrong year or zero commits in this period.\n"
            "  2. Commits were made with an email not linked to your GitHub account (check GitHub Settings > Emails).\n"
            "  3. Your org uses SAML SSO or OAuth restrictions. Authorize your token or CLI for the org:\n"
            "     - GitHub CLI: gh auth refresh -h github.com -s repo,read:org\n"
            "     - PAT Token: GitHub Settings > Personal Access Tokens > Configure SSO / Authorize.")

    names = sorted(repos)
    idx = {n: i for i, n in enumerate(names)}
    data = {
        "login": login,
        "name": me.get("name") if login.lower() == me["login"].lower() else login,
        "year": args.year,
        "generated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "api_url": args.api_url,
        "github_host": _github_host(args.api_url),
        "total_all_branches": total_all_branches,
        "repos": [repos[n] for n in names],
        "commits": [[idx[r], d] for r, d, _ in commits],
        "prs": [[idx[r], d, 1 if m else 0] for r, d, m in prs],
        "reviewed": reviewed,
    }
    if args.json:
        out = Path(json_file)
        out.write_text(json.dumps(data, indent=2), encoding="utf-8")
        log(f"\nDone: {out.resolve()}")
        if args.open:
            webbrowser.open(out.resolve().as_uri())
        return
    write_page(data, args.out or f"wrapped-{args.year}.html", args.open)
    log("Open it, then use the Privacy panel to blur, rename or hide any repo before sharing.")



if __name__ == "__main__":
    main()
