# Security policy

## What this tool does with your token

`wrapped.py` reads a GitHub token (from `--token`, `GH_TOKEN`, `GITHUB_TOKEN` or `gh auth token`) and sends it **only** to `https://api.github.com`. It never writes the token to disk, never prints it, and never embeds it in the generated page. It uses only the Python standard library, so there are no dependencies to audit. The whole script is a few hundred lines, so please read it before running it.

The generated page contains your commit timestamps and repo names. It makes one external request: your avatar from `github.com` (turn it off in the Privacy panel). Do not share the original `wrapped-<year>.html`. Use **Save safe copy** instead.

Use the least access that works: a fine-grained token with read-only access is enough.

## Reporting a vulnerability

Please report privately through GitHub: **Security → Report a vulnerability** on this repository, or <https://github.com/ayzek-sempai/private-wrapped/security/advisories/new>. Do not open a public issue.

Examples that count: a way for the generated page to leak a name the user chose to hide, the token being sent anywhere except `api.github.com`, or script injection through repo names or other API data.

You can expect an acknowledgement within a few days. This is a volunteer project, so fixes are best effort, but privacy leaks get priority.

## Supported versions

Only the latest release and `main`.
