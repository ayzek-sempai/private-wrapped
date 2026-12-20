# private-wrapped

Your **GitHub Wrapped**, including the **private and organization repos** that public wrapped tools can't see.

- Runs **entirely on your machine**. The only network calls go to `api.github.com` (plus your avatar from `github.com`). Nothing is uploaded anywhere.
**[Try the live demo](https://ayzek-sempai.github.io/private-wrapped/)** (fake data, nothing to install)

<p>
  <img src="docs/card.png" alt="Shareable card built from demo data" width="260">
  <img src="docs/privacy.png" alt="Privacy panel: choose per repo to show, blur, rename, hide or exclude" width="520">
</p>

- Produces **one self-contained HTML file**: a scrollable story plus a shareable 9:16 card.
- A built-in **Privacy panel** lets you pick, per repo, whether to show, blur, rename, hide the name of, or completely exclude it. You can also alias whole orgs (for example, `my-employer` becomes `company`).
- **Save safe copy** exports a file with those choices baked in, so you can share it without leaking names.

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

On Windows use `py wrapped.py --open` if `python` is not on your PATH.

Options:

| Flag | Meaning |
| --- | --- |
| `--year 2025` | Year to analyse (default: current year) |
| `--out file.html` | Output path (default `wrapped-<year>.html`) |
| `--json [file]` | Write raw collected data as JSON instead of HTML |
| `--api-url URL` | Base URL for GitHub Enterprise Server (e.g. `https://ghes.company.com/api/v3`) |
| `--token TOKEN` | Use a specific token instead of `GH_TOKEN` / `GITHUB_TOKEN` / `gh auth token` |
| `--open` | Open the result in your browser |
| `--demo` | Use fake sample data. No token or network needed |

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
| **Blur** | Name blurred on screen. In a saved safe copy it becomes `Hidden repo #n` |
| **Rename** | You type the label to show instead |
| **Hide name** | Replaced with `Hidden repo #n` (still counted in your stats) |
| **Exclude** | Removed from every number, chart and list |

Org rows let you set an **alias** and/or **blur** for all repos under that org. Quick actions cover the common cases (blur all private, hide all names, exclude orgs you don't own). Your choices are remembered per browser. Time zone, real-name and avatar toggles are in the same panel.

**Save safe copy** downloads `wrapped-<year>-safe.html`. Excluded repos are removed from the file's data, and blurred/hidden/renamed names are replaced, so it is safe to share. The original `wrapped-<year>.html` contains your real repo names, so **do not share that one**. It is git-ignored by default.

## What is counted

- **Commits** found by the GitHub search API for `author:<you>`, by author date, split into small date windows so the 1000-result search cap never truncates your year.
- **Pull requests** you opened (and how many were merged), plus the number of PRs you reviewed.
- **Languages** are each repo's primary language, weighted by your commits there. This is a rough signal, not line counts.

## Known limits

- GitHub's commit search only covers **default branches**, and only commits whose author email is **linked to your GitHub account**.
- Orgs with OAuth app restrictions or SAML SSO may hide their repos until you authorize your token or CLI for that org.
- GitHub's search API is rate limited (30 requests/minute), so a busy year can take a few minutes. The script waits and retries automatically.
- The shareable card avatar loads from `github.com`. Uncheck "Show my avatar" to avoid that request.

## Troubleshooting missing org repos

If repositories or commits from an organization are missing from your Wrapped report:

1. **SAML SSO Authorization**: If your organization enforces SAML Single Sign-On, authorize your token:
   - **GitHub CLI (`gh`)**: Run `gh auth refresh -h github.com -s repo,read:org` and follow the browser prompt.
   - **Personal Access Tokens (PAT)**: Go to **GitHub Settings > Personal Access Tokens**, locate your token, click **Configure SSO**, and authorize the organization.
2. **OAuth App Restrictions**: If your organization restricts third-party OAuth access, ask an org admin to approve access for your application.
3. **Commit Email Address**: Ensure the email address used in your git commits (`git config user.email`) is added to your [GitHub Email Settings](https://github.com/settings/emails).


## Contributing

Contributions are welcome. You can develop against the demo data without any token. See [CONTRIBUTING.md](CONTRIBUTING.md), pick a [good first issue](https://github.com/ayzek-sempai/private-wrapped/labels/good%20first%20issue), or ask in [Discussions](https://github.com/ayzek-sempai/private-wrapped/discussions). Changes to `main` go through pull requests with one maintainer approval. Security issues: see [SECURITY.md](SECURITY.md).

## Files

| File | Purpose |
| --- | --- |
| `wrapped.py` | Fetches your activity (or builds demo data) and embeds it into the template |
| `template.html` | The page: story, card, privacy controls, safe-copy export |
| `tests/smoke.mjs` | jsdom test that checks the page and the safe-copy export |

## License

MIT. This project is not affiliated with GitHub or with git-wrapped.com.
