# private-wrapped

Your **GitHub Wrapped**, including the **private and organization repos** that public wrapped tools can't see.

**[Try the live demo](https://ayzek-sempai.github.io/private-wrapped/)** (fake data, nothing to install)

<p>
  <img src="docs/card.png" alt="Shareable card built from demo data" width="260">
  <img src="docs/privacy.png" alt="Privacy panel: choose per repo to show, blur, rename, hide or exclude" width="520">
</p>

- Runs **entirely on your machine**. The only network calls go to `api.github.com` (plus your avatar from `github.com`, which redirects to `avatars.githubusercontent.com`). Nothing is uploaded anywhere.
- Produces **one self-contained HTML file** in a bold, Wrapped-style design: a story of up to 26 full-screen slides, plus a 1080×1920 share card.
- The story covers your year in numbers, a full-year heatmap, streaks, your busiest day, commits by hour and weekday, languages and stack variety, top repos, new repos, pull requests, open-source PRs, AI co-authors, commit-message habits, lines of code, a coding personality, the roles you earned, an all-time chart and goals for next year.
- Fonts are bundled inside the file (Bricolage Grotesque and JetBrains Mono, both under the SIL Open Font License), so the page loads no web fonts.
- A built-in **Privacy panel** lets you pick, per repo, whether to show, blur, rename, hide the name of, or completely exclude it. You can also alias whole orgs (for example, `my-employer` becomes `company`).
- **Save safe copy** exports a file with those choices baked in, so you can share it without leaking names.

## Use it in your browser (no install)

Open **https://ayzek-sempai.github.io/private-wrapped/**, paste a GitHub token and your Wrapped is built right in the tab. Same page as the Python tool, same Privacy panel.

**Your token never leaves your browser.**
- It is held in memory only: not saved to disk, localStorage, cookies or the URL. Reload or close the tab and it is gone.
- It is only sent to `api.github.com` over HTTPS. There is no server and no analytics, and the page's Content-Security-Policy blocks every other destination (check the Network tab if you like).
- Use a token that expires in a few days (classic, scopes `repo` and `read:org`) and revoke it afterwards at <https://github.com/settings/tokens>.
- A token pasted into any web page is only as safe as that page's code. The code is `web/index.html` and `web/collect.js`, and the deployed copy is built from this repo by `.github/workflows/pages.yml`. If you would rather not paste a token, use the Python tool below: it runs on your machine and makes the same page.

The demo with made-up data is at `/demo.html`.

## Quick start

You need Python 3.9+ (standard library only, no `pip install`) and a GitHub login. To just look around first, run `python wrapped.py --demo --open`: fake data, no token, no network.

```bash
git clone https://github.com/ayzek-sempai/private-wrapped.git
cd private-wrapped

# 1) log in once with the GitHub CLI (https://cli.github.com), asking for private + org access
gh auth login -s repo,read:org

# 2) build the page
python wrapped.py --open
```

Want to see it first? `python wrapped.py --demo --open` builds the page from made-up data. It needs no token and makes no network calls.

On Windows use `py wrapped.py --open` if `python` is not on your PATH.

Options:

| Flag | Meaning |
| --- | --- |
| `--year 2025` | Year to analyse (default: current year) |
| `--out file.html` | Output path (default `wrapped-<year>.html`) |
| `--token TOKEN` | Use a specific token instead of `GH_TOKEN` / `GITHUB_TOKEN` / `gh auth token` |
| `--open` | Open the result in your browser |
| `--no-lines` | Skip reading added/deleted lines (faster; hides the lines-of-code slide) |
| `--demo` | Build from made-up data (no token, no network) |

### No GitHub CLI?

Create a token and export it:

- **Classic token:** scopes `repo` and `read:org`.
- **Fine-grained token:** resource owner = you (and each org you want included), repository access = all repositories, read-only permissions for *Contents*, *Metadata* and *Pull requests*.

```bash
export GH_TOKEN=ghp_...        # PowerShell: $env:GH_TOKEN = "ghp_..."
python wrapped.py
```

## Controlling what is shown

Open the generated page and click **Privacy & names**:

| Choice | Effect |
| --- | --- |
| **Show** | Repo name displayed normally |
| **Blur** | Name blurred on screen (screen readers hear "blurred"). It is still in the page's data, so in a saved safe copy it becomes `Hidden repo #n` |
| **Rename** | You type the label to show instead |
| **Hide name** | Replaced with `Hidden repo #n` (still counted in your stats) |
| **Exclude** | Removed from every number, chart and list |

Org rows let you set an **alias** and/or **blur** for all repos under that org. Quick actions cover the common cases (blur all private, hide all repo and org names, exclude orgs you don't own). Your choices are remembered per browser. Time zone, real-name and avatar toggles are in the same panel.

Two more switches sit in the Display group:

- **Use GitHub's contribution calendar.** On by default. GitHub's calendar counts every repo, so **Exclude** does not change it, or the totals, streaks and all-time chart built on it. Turn it off and the page rebuilds the calendar from the commits and PRs it holds, which does respect Exclude.
- **Show commit scopes.** The `scope` in `feat(scope): ...` can give a project away, so scopes are only ever read from repos set to **Show**. Turn this off to drop them everywhere.

Human co-authors are never named in the story, only counted. AI assistants (Claude, Copilot and similar) are named. A co-author only counts as AI on strong evidence: a `[bot]` account, an assistant's email domain, or a full product name such as "Claude Opus 5.5" or "GitHub Copilot". So a person called Claude or Devin is never named.

**Save safe copy** downloads `wrapped-<year>-safe.html`. Excluded repos are removed from the file's data, and blurred/hidden/renamed names are replaced, so it is safe to share. The copy also drops human co-author names, keeps scopes and PR titles only for repos set to Show, and keeps GitHub's calendar only while that switch is on. Language sizes are saved as shares, not byte counts. Org names stay visible unless you alias or blur them, and the save dialog lists the ones that will show. The original `wrapped-<year>.html` contains your real repo names, so **do not share that one**. It is git-ignored by default.

## What is counted

- **Commits** found by the GitHub search API for `author:<you>`, by author date, split into small date windows so the 1000-result search cap never truncates your year.
- **Pull requests** you opened, how many were merged and how fast (merged minus opened), plus the number of PRs you reviewed. PRs to public repos owned by someone else show up on the open-source slide.
- **Contributions, streaks, months and weekdays** come from GitHub's contribution calendar (GraphQL), which includes private work. See the switch above.
- **Languages** weight each of your commits by its repo's language mix (GitHub Linguist bytes). Forks are left out unless they are all you have. It's a signal, not line counts.
- **Commit messages** are read once and reduced to a few facts: the conventional-commit type and scope, whether the headline was a single character, and the names on `Co-authored-by` lines. The messages themselves are not stored in the page, and neither are any email addresses.
- **Lines of code** are each commit's additions and deletions (GraphQL, 80 commits per request). Merge commits and commits over 10,000 changed lines are left out of the totals. Those are usually first commits or vendored code.
- **Roles and personality** are simple thresholds on the numbers above. For example, *Polyglot* needs 8+ languages and *Merge Machine* needs 40+ merged PRs. Builder vs fixer compares `feat` and `fix` commits.
- **New repos** counts repos your account created this year. It stores only dates, never names.

## Known limits

- GitHub's commit search only covers **default branches**, and only commits whose author email is **linked to your GitHub account**.
- Orgs with OAuth app restrictions or SAML SSO may hide their repos until you authorize your token or CLI for that org.
- GitHub's search API is rate limited (30 requests/minute), so a busy year can take a few minutes. The script waits and retries automatically.
- The shareable card avatar loads from `github.com`. Uncheck "Show my avatar" to avoid that request. Demo pages never load it.
- Reading lines of code adds roughly one GraphQL request per 80 commits. Use `--no-lines` if that is too slow.
- Times use your browser's time zone. You can change it in the Privacy panel.

## Contributing

Contributions are welcome. You can develop against the demo data without any token. See [CONTRIBUTING.md](CONTRIBUTING.md), pick a [good first issue](https://github.com/ayzek-sempai/private-wrapped/labels/good%20first%20issue), or ask in [Discussions](https://github.com/ayzek-sempai/private-wrapped/discussions). Changes to `main` go through pull requests with one maintainer approval. Security issues: see [SECURITY.md](SECURITY.md).

## Files

| File | Purpose |
| --- | --- |
| `wrapped.py` | Fetches your activity (or builds demo data) and embeds it into the template |
| `web/` | The browser edition: `index.html` (token form) and `collect.js` (JavaScript port of the data collection) |
| `template.html` | The page: story, card, privacy controls, safe-copy export |
| `tests/smoke.mjs` | jsdom test that checks the page and the safe-copy export |
| `tests/web*.mjs`, `tests/parity.json` | Tests for the browser edition; `parity.json` keeps the JS and Python helpers giving the same answers |
| `tests/test_wrapped.py` | Unit tests for the data helpers: `python -m unittest discover -s tests` |
| `fonts/` | The two bundled fonts and their OFL licenses |

## License

MIT. This project is not affiliated with GitHub or with git-wrapped.com.
