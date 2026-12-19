# Contributing

Thanks for helping. This project is small on purpose: one Python script that fetches data, and one HTML template that does everything else. You can try changes in about a minute **without a GitHub token**.

## Run it with fake data

```bash
python wrapped.py --demo --out demo.tmp.html   # no token, no network
```

Open `demo.tmp.html` in a browser. Edit `template.html`, re-run the command, refresh. Useful deep links:

- `demo.tmp.html#card` opens the shareable card
- `demo.tmp.html#privacy` opens the Privacy panel

## Before you open a PR

```bash
pip install ruff && ruff check .       # lint
npm install                            # once, installs jsdom for the test
node tests/smoke.mjs demo.tmp.html     # renders the page and checks the privacy features
```

CI runs the same checks on Python 3.9 to 3.13. A PR needs the checks green and **one approving review** from a maintainer.

## Ground rules

- **Everything stays local.** No analytics, no third-party scripts, no fonts or images from other servers, no calls except `api.github.com` (and the user's own avatar on `github.com`). Changes that add other network traffic will not be merged.
- **Python standard library only** in `wrapped.py`. People should be able to read the whole script before giving it a token.
- **Never put real names in the repo.** Use the demo data (`demo-user`, `acme-corp/...`) in code, tests, issues and screenshots.
- **Privacy features need a test.** If you touch hide, blur, rename, exclude or "Save safe copy", extend `tests/smoke.mjs`.
- Keep it one file per concern: no build step, no framework. `template.html` is plain HTML, CSS and JavaScript.

## Where things are

| Path | What |
| --- | --- |
| `wrapped.py` | Fetches commits, PRs and repo details; builds `--demo` data; writes the page |
| `template.html` | The whole UI: stats, story slides, card, privacy panel, safe-copy export |
| `tests/smoke.mjs` | jsdom test for the page |
| `docs/` | README screenshots (regenerate with headless Chrome or Edge against the demo page) |

## Good places to start

Look for issues labeled [`good first issue`](https://github.com/ayzek-sempai/private-wrapped/labels/good%20first%20issue). Comment on one before you start so two people do not build the same thing.

## Reporting bugs

Use the issue form. Replace real repo and org names with placeholders. Report security problems through [private reporting](SECURITY.md), not a public issue.
