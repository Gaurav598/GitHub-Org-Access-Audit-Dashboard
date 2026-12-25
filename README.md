# GitHub Organization Access Audit

A read-only Python collector and responsive static dashboard for a **human** organization access review. It inventories repositories, visible access grants, open Dependabot alerts, and recent code contributions, then produces cautious, explainable review prompts. It never changes permissions.

![CI](https://github.com/Gaurav598/GitHub-Org-Access-Audit-Dashboard/actions/workflows/ci.yml/badge.svg)

## What it does

- Discovers organization repositories through GitHub REST API version **`2026-03-10`** with `Link` `rel="next"` pagination (including cursor-based pagination for Dependabot alerts), timeouts, bounded retries (honoring numeric and HTTP-date `Retry-After` headers up to 4 seconds), and safe error reporting for `401`/`403`/`404`/`410`/rate-limit failures.
- Inventories repository visibility, archived/fork status, last push, direct collaborators (including account `type`), teams, members, and outside collaborators when the token permits.
- Reads accessible open Dependabot alerts (including ecosystem, `version_requirement`, and manifest path metadata in `audit.json`), recent default-branch commits, and authored PRs sorted newest-first (`sort=created&direction=desc`).
- Flags elevated access for **manual review** only after excluding organization owners, bots (by `type == "Bot"` or login heuristics), new repositories, and archived repositories. Missing access evidence suppresses recommendations.
- Generates a self-contained HTML dashboard with a strict Content-Security-Policy (`default-src 'none'`, `img-src data:` for the inline SVG favicon), visual breakdown bars (repository states, advisory severities, access grants), severity-colored advisory pills, sortable columns, live search + quick filter chips with row counts, formula-safe CSV export, light/dark theme toggle, print/PDF support, provenance (including API version), and execution notes.
- Runs a synthetic demo without credentials. No real organization information is bundled.

## Architecture

```text
GitHub REST API 2026-03-10 (GET only) → api.py → collector.py → review.py → dashboard.py
                                                                   ↓
                                                       local out/dashboard.html
```

The collector keeps partial-access warnings in the report. Private live results stay in local `out/`, which is Git-ignored. The browser view is static, enforces `default-src 'none'` via CSP, and makes no GitHub API calls.

## Prerequisites

Python 3.11+ (CI tests Python 3.11 through 3.15). No runtime dependencies or frontend build step are required.

## Quick start: synthetic demo

```bash
python3 -m pip install -e .
python3 -m org_audit mock --out out
python3 -m org_audit serve --out out
```

You can also invoke the installed console script `org-access-audit` instead of `python3 -m org_audit`. Open `http://127.0.0.1:8765/dashboard.html`, or open `out/dashboard.html` directly. The bundled `src/org_audit/data/mock.json` organization `northstar-demo` and its people are fictional.

## Authorized live mode

Create a read-only fine-grained GitHub token approved for the organization. Configure it in your shell environment; do not place it on the command line or in Git:

```bash
export GITHUB_ORG="your-org"
export GITHUB_TOKEN="your-read-only-token"
python3 -m org_audit live --out out --window-days 90 --max-pages 5
python3 -m org_audit serve --out out
```

The tool never attempts to access a private organization without an org name and token. `--max-pages` is capped at 20; `--window-days` must be 1–365. A capped listing is reported as incomplete.

### GitHub permissions and API notes

The exact fine-grained token permissions depend on organization policy and endpoint visibility. Start with **read-only** organization members and repository metadata. For full inventory, grant read-only access to repository administration/collaborator and team metadata, contents/commits, pull requests, and Dependabot alerts. Organization approval may be required. A classic token may require broader `read:org` and `repo` scopes for private resources; assess that tradeoff before using one. The collector reports inaccessible optional endpoints and suppresses access recommendations when collaborator, outside-collaborator, or owner data is missing.

- Requests explicitly target `X-GitHub-Api-Version: 2026-03-10`.
- Dependabot alert endpoints use cursor-based pagination; `api.py` follows `Link` `rel="next"` URLs without passing `page=`.
- Withdrawn Dependabot alerts return `410 Gone`, and GitHub may automatically pause Dependabot alerts on repositories with no activity for over one year.
- All network requests in `api.py` use `GET`. No workflow runs live audits automatically, and CI uses synthetic data only. The local server binds to `127.0.0.1` and sends `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, and `Cache-Control: no-store`.

## Dashboard sections

- **Executive overview:** counts, visual distribution bars (repository states, advisory severities, grant types), mock/live provenance, contribution window, and REST API version.
- **Repositories:** sortable, filterable visibility, state, fork status, last push, and CSV export.
- **Security advisories:** sortable, filterable open Dependabot alerts with severity badges, package ecosystem, affected version requirements, creation dates, and CSV export.
- **Members and contributions:** visible member count and partial commit/PR evidence (`—` shown for uncollected reviews).
- **Access inventory and review:** sortable, filterable direct and team grants with quick filter chips (`All`, `Outside`, `Elevated`, `Teams`), plus conservative manual review prompts with uncertainty, next steps, and CSV export.
- **Execution notes:** permission gaps, pagination limits, and interpretation caveats.

`pushed_at` is only a proxy for activity. Commit counts reflect the default branch only (and unlinked commit emails lack a login). The tool does not measure PR reviews, issues, work outside GitHub, or business responsibilities. A low or absent contribution count is **never** proof that someone should lose access. Team grants are inventoried, but the recommendation engine currently reviews direct grants only. Generated reports may contain sensitive private organization data; keep them local and do not upload them as CI artifacts.

## Tests and checks

```bash
python3 -m pip install -e .
python3 -m unittest discover -s tests -v
python3 -m compileall -q src
python3 -m org_audit mock --out out
```

Without installing the package first, prefix test and CLI commands with `PYTHONPATH=src`. Tests mock API transport and cover `2026-03-10` headers, case-insensitive `Link` pagination, `Retry-After` bounded backoff, auth/`410` failures, owner/bot safeguards, incomplete data, escaping, CSP, mock execution, missing-token behavior, and GET-only requests. CI runs these checks across Python 3.11–3.15 on push and pull requests using `actions/checkout@v7` and `actions/setup-python@v7`, and `.github/dependabot.yml` keeps GitHub Actions and pip metadata up to date. No live token is used in CI.

## Troubleshooting

- **Missing `GITHUB_TOKEN`:** set a token in your shell before `live`. Mock mode needs none.
- **403/404/410 on optional endpoints:** check the token's read permissions and organization approval; `410` indicates a withdrawn advisory/alert. The dashboard records gaps rather than interpreting unknown as zero.
- **Rate limit:** retries automatically back off up to 4 seconds for `429` or `Retry-After`; for longer windows, wait for reset or reduce `--max-pages`.
- **Empty recommendations:** this can be normal, or it may mean ownership/collaborator visibility was incomplete. Read Execution notes.
- **Do not see a page:** run `mock` or `live` before `serve`, and open the loopback URL printed by the server.

API behavior follows [GitHub REST API versions](https://docs.github.com/en/rest/about-the-rest-api/api-versions), [REST pagination](https://docs.github.com/en/rest/using-the-rest-api/using-pagination-in-the-rest-api), [organization members](https://docs.github.com/en/rest/orgs/members), [repository collaborators](https://docs.github.com/en/rest/collaborators/collaborators), and [Dependabot alerts](https://docs.github.com/en/rest/dependabot/alerts).
