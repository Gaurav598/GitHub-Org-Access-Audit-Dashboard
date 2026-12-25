"""Self-contained, escaped, responsive static dashboard."""
from __future__ import annotations

from html import escape
from urllib.parse import urlparse

KNOWN_SEVERITIES = {"critical", "high", "moderate", "medium", "low"}
ELEVATED_ROLES = {"admin", "maintain", "write", "push"}
FAVICON = (
    "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E"
    "%3Crect width='32' height='32' rx='8' fill='%230c1f2e'/%3E"
    "%3Cpath d='M16 6l8 3.5v6.2c0 5-3.4 9.5-8 10.8-4.6-1.3-8-5.8-8-10.8V9.5L16 6z' fill='%232dd4bf'/%3E"
    "%3C/svg%3E"
)
CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
    "img-src data:; base-uri 'none'; form-action 'none'"
)


def e(value):
    return escape(str(value if value is not None else "—"), quote=True)


def pill(value):
    label = str(value if value is not None else "unknown")
    css = label.lower() if label.lower() in KNOWN_SEVERITIES else ""
    cls = f"pill {css}" if css else "pill"
    return f'<span class="{cls}">{e(label)}</span>'


def link(value, label):
    parsed = urlparse(value or "")
    if parsed.scheme == "https" and parsed.hostname == "github.com":
        return f'<a href="{e(value)}" rel="noopener noreferrer">{e(label)}</a>'
    return e(label)


def _breakdown_card(title, segments):
    total = sum(count for _, count, _ in segments)
    bar_parts = []
    legend_parts = []
    for label, count, css in segments:
        pct = (count / total * 100) if total else 0
        if count:
            bar_parts.append(
                f'<span class="seg {css}" style="width:{pct:.1f}%" '
                f'title="{e(label)}: {count}"></span>'
            )
        legend_parts.append(
            f'<li><span class="swatch {css}" aria-hidden="true"></span>'
            f'{e(label)} <strong>{count}</strong></li>'
        )
    bar_html = "".join(bar_parts) or '<span class="seg empty-seg" style="width:100%"></span>'
    legend_html = "".join(legend_parts)
    return (
        f'<article class="breakdown"><h3>{e(title)}</h3>'
        f'<div class="bar" role="img" aria-label="{e(title)} distribution">{bar_html}</div>'
        f'<ul class="legend">{legend_html}</ul></article>'
    )


def table(headers, rows, empty, *, table_id=None, row_attrs=None):
    if not rows:
        return f'<p class="empty">{e(empty)}</p>'
    head = "".join(
        f"<th scope='col'><button type='button' class='sort-btn' data-col='{idx}'>"
        f"{e(x)}<span class='sort-ind' aria-hidden='true'></span></button></th>"
        for idx, x in enumerate(headers)
    )
    body_rows = []
    for idx, row in enumerate(rows):
        attrs = row_attrs[idx] if row_attrs else ""
        cells = "".join(f"<td>{cell}</td>" for cell in row)
        body_rows.append(f"<tr{attrs}>{cells}</tr>")
    tid = f' id="{e(table_id)}"' if table_id else ""
    return (
        f'<div class="table-wrap"><table{tid}><thead><tr>{head}</tr></thead>'
        f'<tbody>{"".join(body_rows)}</tbody></table></div>'
    )


def _section_toolbar(input_id, table_wrap_id, placeholder, label, total, csv_name, extra=""):
    return (
        f'<div class="filter">'
        f'<label for="{e(input_id)}">{e(label)}</label>'
        f'<input id="{e(input_id)}" data-filter-target="{e(table_wrap_id)}" '
        f'type="search" placeholder="{e(placeholder)}">'
        f'{extra}'
        f'<span class="count" data-count-for="{e(table_wrap_id)}">{total} of {total} shown</span>'
        f'<button type="button" class="btn-tool" data-export-table="{e(table_wrap_id)}" '
        f'data-export-name="{e(csv_name)}">Export CSV</button>'
        f'</div>'
    )


def render(data):
    mode = data.get("mode", "unknown")
    api_version = data.get("api_version")
    repos = data.get("repositories") or []
    alerts = data.get("advisories") or []
    members = data.get("members") or []
    grants = data.get("grants") or []
    recs = data.get("recommendations") or []
    contributors = data.get("contributions") or []
    warnings = data.get("warnings") or []
    notes = data.get("notes") or []

    cards = [
        ("Repositories", len(repos)),
        ("Open advisories", len(alerts)),
        ("Members visible", len(members)),
        ("Review prompts", len(recs)),
    ]
    cards_html = "".join(
        f'<article class="metric"><span>{e(label)}</span><strong>{value}</strong></article>'
        for label, value in cards
    )

    repo_active = sum(1 for r in repos if not r.get("archived"))
    repo_archived = sum(1 for r in repos if r.get("archived"))
    repo_forks = sum(1 for r in repos if r.get("fork"))

    sev_counts = {"critical": 0, "high": 0, "moderate": 0, "low": 0}
    for alert in alerts:
        sev = str(alert.get("severity") or "").lower()
        if sev == "medium":
            sev = "moderate"
        if sev in sev_counts:
            sev_counts[sev] += 1

    direct_grants = sum(1 for g in grants if g.get("source") == "collaborator" and not g.get("outside"))
    outside_grants = sum(1 for g in grants if g.get("outside"))
    team_grants = sum(1 for g in grants if g.get("source") == "team")

    breakdowns_html = "".join([
        _breakdown_card("Repository states", [
            ("Active", repo_active, "teal"),
            ("Archived", repo_archived, "slate"),
            ("Forks", repo_forks, "amber"),
        ]),
        _breakdown_card("Advisory severities", [
            ("Critical", sev_counts["critical"], "rose"),
            ("High", sev_counts["high"], "coral"),
            ("Moderate", sev_counts["moderate"], "amber"),
            ("Low", sev_counts["low"], "green"),
        ]),
        _breakdown_card("Access grants", [
            ("Direct", direct_grants, "teal"),
            ("Outside", outside_grants, "coral"),
            ("Teams", team_grants, "sky"),
        ]),
    ])

    repo_rows = [
        [
            link(r.get("url"), r.get("name", "?")),
            e(r.get("visibility")),
            e("Archived" if r.get("archived") else "Active"),
            e("Yes" if r.get("fork") else "No"),
            e(r.get("pushed_at") or "Unknown"),
        ]
        for r in repos
    ]
    alert_rows = [
        [
            e(a.get("repo")),
            pill(a.get("severity")),
            e(f"{a.get('package')} ({a.get('ecosystem')})" if a.get("ecosystem") else a.get("package")),
            e(a.get("version_requirement") or "—"),
            link(a.get("url"), a.get("summary") or "Advisory"),
            e((a.get("created_at") or "—")[:10] if a.get("created_at") else "—"),
        ]
        for a in alerts
    ]
    member_rows = [
        [
            e(x.get("login")),
            e(x.get("commits", 0)),
            e(x.get("prs", 0)),
            e(x.get("reviews") if x.get("reviews") else "—"),
        ]
        for x in contributors
    ]
    grant_rows = []
    grant_attrs = []
    for g in grants:
        perm = str(g.get("permission") or "").lower()
        tags = []
        if g.get("outside"):
            tags.append("outside")
        if perm in ELEVATED_ROLES:
            tags.append("elevated")
        if g.get("source") == "team":
            tags.append("team")
        grant_attrs.append(f' data-tags="{" ".join(tags)}"')
        grant_rows.append([
            e(g.get("repo")),
            e(g.get("login")),
            e(g.get("permission")),
            e(g.get("source")),
            e("Yes" if g.get("outside") else "No"),
        ])
    rec_rows = [
        [
            pill(x.get("severity")),
            e(x.get("repo")),
            e(x.get("login")),
            e(x.get("reason")),
            e(x.get("evidence")),
            e(x.get("uncertainty")),
            e(x.get("action")),
        ]
        for x in recs
    ]
    warning_html = "".join(f"<li>{e(x)}</li>" for x in warnings) or "<li>No collection warnings.</li>"
    notes_html = "".join(f"<li>{e(x)}</li>" for x in notes) or "<li>No additional notes.</li>"
    api_meta = f" · GitHub REST API {e(api_version)}" if api_version else ""

    access_chips = (
        '<div class="chips" role="group" aria-label="Quick grant filters">'
        '<button type="button" class="chip active" data-chip="all" data-chip-target="access-table">All</button>'
        '<button type="button" class="chip" data-chip="outside" data-chip-target="access-table">Outside</button>'
        '<button type="button" class="chip" data-chip="elevated" data-chip-target="access-table">Elevated</button>'
        '<button type="button" class="chip" data-chip="team" data-chip-target="access-table">Teams</button>'
        '</div>'
    )

    style = """
:root{color-scheme:dark;--bg:#070d18;--surface:#101b29;--surface-alt:#152436;--border:#233649;--text:#e5eefb;--muted:#9cb2c8;--accent:#2dd4bf;--accent-soft:#123b43;--link:#5eead4;--link-hover:#a7f3d0}
:root[data-theme="light"]{color-scheme:light;--bg:#f3f7fb;--surface:#ffffff;--surface-alt:#eef4f9;--border:#d2dfe9;--text:#122235;--muted:#4e657a;--accent:#0d9488;--accent-soft:#e6f7f4;--link:#0b6088;--link-hover:#074669}
*{box-sizing:border-box}
body{margin:0;font-family:Inter,ui-sans-serif,system-ui,-apple-system,sans-serif;background:var(--bg);color:var(--text);line-height:1.55}
a{color:var(--link)}a:hover,a:focus{color:var(--link-hover)}
header{padding:2.8rem 1rem 2rem;background:radial-gradient(circle at 84% 12%,#124050,#0f1a2b 48%,#070d18 85%);color:#e5eefb;border-bottom:1px solid #233649}
:root[data-theme="light"] header{background:radial-gradient(circle at 84% 12%,#117a80,#0b4658 55%,#092235 90%);color:#f0fdfa}
.wrap{max-width:1260px;margin:auto;padding:0 1.15rem}
.header-top{display:flex;justify-content:space-between;align-items:center;gap:1rem;flex-wrap:wrap}
.header-actions{display:flex;gap:.5rem;flex-wrap:wrap}
.eyebrow{color:#5eead4;letter-spacing:.17em;text-transform:uppercase;font-size:.76rem;font-weight:700}
h1{font-size:clamp(2rem,4.8vw,3.75rem);line-height:1.08;margin:.55rem 0;letter-spacing:-.025em}
h2{font-size:1.42rem;margin:0 0 1rem;letter-spacing:-.01em}
h3{font-size:.92rem;margin:0 0 .55rem;color:var(--muted);text-transform:uppercase;letter-spacing:.07em}
p{max-width:76ch}
.sub{color:var(--muted)}
header .sub{color:#b7cbd9}
.mode{display:inline-block;padding:.26rem .72rem;border:1px solid #2dd4bf;border-radius:99px;color:#5eead4;font-size:.76rem;text-transform:uppercase;font-weight:700;letter-spacing:.06em;background:rgba(45,212,191,.12)}
.btn-header,.btn-tool,.chip{appearance:none;font:inherit;cursor:pointer;border-radius:99px;transition:background .15s ease,border-color .15s ease}
.btn-header{padding:.4rem .8rem;font-size:.8rem;font-weight:600;border:1px solid rgba(255,255,255,.28);background:rgba(255,255,255,.08);color:#f0fdfa}
.btn-header:hover{background:rgba(255,255,255,.16)}
nav{position:sticky;top:0;background:color-mix(in srgb,var(--bg) 88%,transparent);backdrop-filter:blur(14px);border-bottom:1px solid var(--border);z-index:5;overflow-x:auto}
nav .wrap{display:flex;gap:1.4rem;white-space:nowrap;padding-top:.75rem;padding-bottom:.75rem}
nav a{text-decoration:none;color:var(--muted);font-size:.88rem;font-weight:500}nav a:hover{color:var(--accent)}
main{padding-top:1.9rem;padding-bottom:4rem}
.grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:1rem}
.breakdown-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:1rem;margin-top:1rem}
.metric,.breakdown,.panel{background:var(--surface);border:1px solid var(--border);border-radius:15px}
.metric{padding:1.15rem 1.25rem}
.metric span{display:block;color:var(--muted);font-size:.86rem}
.metric strong{display:block;font-size:2.15rem;margin-top:.15rem}
.breakdown{padding:1rem 1.15rem}
.bar{display:flex;height:10px;border-radius:99px;overflow:hidden;background:var(--surface-alt);gap:2px}
.seg{display:block;height:100%}
.seg.teal,.swatch.teal{background:#2dd4bf}
.seg.slate,.swatch.slate{background:#64748b}
.seg.amber,.swatch.amber{background:#f59e0b}
.seg.rose,.swatch.rose{background:#e11d48}
.seg.coral,.swatch.coral{background:#fb7185}
.seg.green,.swatch.green{background:#22c55e}
.seg.sky,.swatch.sky{background:#38bdf8}
.seg.empty-seg{background:var(--border)}
.legend{list-style:none;padding:0;margin:.7rem 0 0;display:flex;flex-wrap:wrap;gap:.45rem .95rem;font-size:.82rem;color:var(--muted)}
.legend li{display:inline-flex;align-items:center;gap:.35rem}
.swatch{width:.58rem;height:.58rem;border-radius:99px;display:inline-block}
section{scroll-margin-top:4.8rem;margin-top:2.2rem}
.panel{padding:1.3rem}
.table-wrap{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:.89rem}
th,td{text-align:left;padding:.75rem .7rem;border-bottom:1px solid var(--border);vertical-align:top}
th{color:var(--muted);font-size:.75rem;text-transform:uppercase;letter-spacing:.08em;white-space:nowrap}
.sort-btn{appearance:none;background:none;border:0;color:inherit;font:inherit;text-transform:inherit;letter-spacing:inherit;padding:0;cursor:pointer;display:inline-flex;align-items:center;gap:.3rem}
.sort-btn:hover{color:var(--accent)}
.sort-ind{font-size:.7rem;opacity:.75}
tbody tr:hover{background:var(--surface-alt)}
.pill{display:inline-block;border:1px solid var(--border);border-radius:99px;padding:.1rem .55rem;text-transform:capitalize;font-size:.8rem;font-weight:600}
.pill.critical{color:#fda4af;border-color:#e11d48;background:rgba(225,29,72,.16)}
.pill.high{color:#fda4af;border-color:#b33d55}
.pill.moderate,.pill.medium{color:#fcd34d;border-color:#a17b29}
.pill.low{color:#86efac;border-color:#337b4b}
:root[data-theme="light"] .pill.critical{color:#9f1239;background:#ffe4e6}
:root[data-theme="light"] .pill.high{color:#be123c}
:root[data-theme="light"] .pill.moderate,:root[data-theme="light"] .pill.medium{color:#92400e}
:root[data-theme="light"] .pill.low{color:#166534}
.empty{color:var(--muted);padding:1rem;border:1px dashed var(--border);border-radius:10px}
.filter{display:flex;align-items:center;gap:.6rem;flex-wrap:wrap;margin-bottom:1rem}
.filter label{font-size:.82rem;color:var(--muted);font-weight:600}
.filter input{background:var(--bg);color:var(--text);border:1px solid var(--border);border-radius:9px;padding:.5rem .72rem;min-width:min(100%,260px);font:inherit;font-size:.88rem}
.chips{display:flex;gap:.35rem;flex-wrap:wrap}
.chip,.btn-tool{padding:.38rem .72rem;font-size:.78rem;font-weight:600;border:1px solid var(--border);background:var(--surface-alt);color:var(--text)}
.chip.active{border-color:var(--accent);background:var(--accent-soft);color:var(--accent)}
.btn-tool:hover,.chip:hover{border-color:var(--accent)}
.count{font-size:.8rem;color:var(--muted);margin-left:auto}
li{margin:.32rem 0}
footer{border-top:1px solid var(--border);padding:2rem 0;color:var(--muted);font-size:.88rem}
@media(max-width:860px){.breakdown-grid{grid-template-columns:1fr}.grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:520px){.count{margin-left:0}.metric strong{font-size:1.75rem}}
@media(prefers-reduced-motion:reduce){*{scroll-behavior:auto!important;transition:none!important}}
@media print{nav,.filter,.header-actions{display:none!important}:root,body{background:#fff!important;color:#000!important}header{background:#fff!important;color:#000!important;border-bottom:2px solid #ccc}header .sub,.eyebrow,.mode{color:#222!important;border-color:#999!important}.metric,.breakdown,.panel{background:#fff!important;border-color:#ccc}}
"""

    js = r"""(()=>{
const root=document.documentElement;
try{const saved=localStorage.getItem('audit-theme');if(saved==='light'||saved==='dark')root.dataset.theme=saved;}catch{}
const themeBtn=document.getElementById('theme-toggle');
if(themeBtn){themeBtn.addEventListener('click',()=>{const next=root.dataset.theme==='light'?'dark':'light';root.dataset.theme=next;try{localStorage.setItem('audit-theme',next);}catch{}});}
const printBtn=document.getElementById('print-btn');
if(printBtn){printBtn.addEventListener('click',()=>window.print());}

const activeChip=new Map();
const applyFilter=(targetId)=>{
  const wrap=document.getElementById(targetId);
  if(!wrap)return;
  const input=document.querySelector(`[data-filter-target="${targetId}"]`);
  const q=(input?input.value:'').toLocaleLowerCase();
  const chip=activeChip.get(targetId)||'all';
  const rows=Array.from(wrap.querySelectorAll('tbody tr'));
  let shown=0;
  for(const row of rows){
    const tags=(row.dataset.tags||'').split(/\s+/);
    const chipOk=chip==='all'||tags.includes(chip);
    const textOk=row.textContent.toLocaleLowerCase().includes(q);
    row.hidden=!(chipOk&&textOk);
    if(!row.hidden)shown++;
  }
  const badge=document.querySelector(`[data-count-for="${targetId}"]`);
  if(badge)badge.textContent=`${shown} of ${rows.length} shown`;
};

for(const input of document.querySelectorAll('[data-filter-target]')){
  input.addEventListener('input',()=>applyFilter(input.dataset.filterTarget));
}
for(const chip of document.querySelectorAll('[data-chip]')){
  chip.addEventListener('click',()=>{
    const target=chip.dataset.chipTarget;
    activeChip.set(target,chip.dataset.chip);
    for(const sib of document.querySelectorAll(`[data-chip-target="${target}"]`))sib.classList.toggle('active',sib===chip);
    applyFilter(target);
  });
}

for(const btn of document.querySelectorAll('.sort-btn')){
  btn.addEventListener('click',()=>{
    const th=btn.closest('th');
    const tbl=btn.closest('table');
    const tbody=tbl&&tbl.querySelector('tbody');
    if(!th||!tbody)return;
    const col=Number(btn.dataset.col);
    const asc=th.getAttribute('aria-sort')!=='ascending';
    tbl.querySelectorAll('th').forEach(h=>{h.removeAttribute('aria-sort');const s=h.querySelector('.sort-ind');if(s)s.textContent='';});
    th.setAttribute('aria-sort',asc?'ascending':'descending');
    const ind=btn.querySelector('.sort-ind');if(ind)ind.textContent=asc?'▲':'▼';
    const rows=Array.from(tbody.querySelectorAll('tr'));
    rows.sort((a,b)=>{
      const av=(a.children[col]?.textContent||'').trim();
      const bv=(b.children[col]?.textContent||'').trim();
      const an=Number(av),bn=Number(bv);
      if(av!==''&&bv!==''&&Number.isFinite(an)&&Number.isFinite(bn))return asc?an-bn:bn-an;
      return asc?av.localeCompare(bv):bv.localeCompare(av);
    });
    rows.forEach(r=>tbody.appendChild(r));
  });
}

const csvSafe=(value)=>{
  const s=String(value??'').replace(/\r?\n/g,' ');
  const neutralized=/^[=+\-@\t\r]/.test(s)?"'"+s:s;
  return `"${neutralized.replace(/"/g,'""')}"`;
};
for(const btn of document.querySelectorAll('[data-export-table]')){
  btn.addEventListener('click',()=>{
    const wrap=document.getElementById(btn.dataset.exportTable);
    const tbl=wrap&&wrap.querySelector('table');
    if(!tbl)return;
    const lines=[];
    lines.push(Array.from(tbl.querySelectorAll('thead th')).map(th=>csvSafe(th.textContent.replace(/[▲▼]/g,'').trim())).join(','));
    for(const tr of tbl.querySelectorAll('tbody tr')){
      if(tr.hidden)continue;
      lines.push(Array.from(tr.children).map(td=>csvSafe(td.textContent.trim())).join(','));
    }
    const blob=new Blob([lines.join('\n')+'\n'],{type:'text/csv;charset=utf-8'});
    const url=URL.createObjectURL(blob);
    const a=document.createElement('a');
    a.href=url;a.download=btn.dataset.exportName||'export.csv';
    document.body.appendChild(a);a.click();a.remove();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  });
}
})();"""

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <meta http-equiv="Content-Security-Policy" content="{CSP}">
  <meta name="color-scheme" content="dark light">
  <meta name="description" content="Read-only GitHub organization access and security audit">
  <link rel="icon" type="image/svg+xml" href="{FAVICON}">
  <title>{e(data.get("organization"))} · Access Audit</title>
  <style>{style}</style>
</head>
<body>
<header><div class="wrap"><div class="header-top"><span class="eyebrow">GitHub organization intelligence</span><div class="header-actions"><button type="button" class="btn-header" id="theme-toggle">Toggle theme</button><button type="button" class="btn-header" id="print-btn">Print / PDF</button></div></div><h1>Access &amp; security audit</h1><p class="sub">Evidence for a careful human review of <strong>{e(data.get("organization"))}</strong>. This report never changes GitHub access.</p><span class="mode">{e(mode)} data</span><p class="sub">Generated {e(data.get("generated_at"))} · {e(data.get("window_days"))}-day contribution window{api_meta}</p></div></header>
<nav aria-label="Dashboard sections"><div class="wrap"><a href="#overview">Overview</a><a href="#repositories">Repositories</a><a href="#advisories">Advisories</a><a href="#members">Members</a><a href="#access">Access</a><a href="#review">Review prompts</a><a href="#notes">Execution notes</a></div></nav>
<main class="wrap">
<section id="overview"><h2>Executive overview</h2><div class="grid">{cards_html}</div><div class="breakdown-grid">{breakdowns_html}</div><p class="sub">Counts reflect data visible to the supplied token. Read execution notes before interpreting zeroes.</p></section>
<section id="repositories" class="panel"><h2>Repositories</h2>{_section_toolbar("repo-filter","repo-table","Name, visibility, state…","Filter",len(repos),"repositories.csv")}<div id="repo-table">{table(["Repository","Visibility","State","Fork","Last push"],repo_rows,"No repositories were returned.")}</div></section>
<section id="advisories" class="panel"><h2>Security advisories</h2>{_section_toolbar("advisory-filter","advisory-table","Repository, severity, package…","Filter",len(alerts),"advisories.csv")}<div id="advisory-table">{table(["Repository","Severity","Package","Affected","Advisory","Created"],alert_rows,"No accessible open advisories were returned. Check execution notes for permission gaps.")}</div></section>
<section id="members" class="panel"><h2>Members &amp; contribution evidence</h2><p class="sub">Visible organization members: {len(members)}. Commit and authored PR counts are partial signals; reviews are not collected (shown as — when unavailable).</p>{table(["Login","Commits","PRs","Reviews"],member_rows,"No contribution evidence was returned.")}</section>
<section id="access" class="panel"><h2>Access inventory</h2>{_section_toolbar("access-filter","access-table","Repository, login, role…","Filter",len(grants),"access-grants.csv",access_chips)}<div id="access-table">{table(["Repository","Login or team","Permission","Source","Outside"],grant_rows,"No grants were visible to this token.",row_attrs=grant_attrs)}</div></section>
<section id="review" class="panel"><h2>Access review recommendations</h2><p class="sub">Prompts for investigation only. Low activity alone is never a removal decision. Owners, bots, archived repositories, and new repositories are excluded from these prompts.</p>{_section_toolbar("review-filter","review-table","Risk, repository, login…","Filter",len(recs),"review-prompts.csv")}<div id="review-table">{table(["Risk","Repository","Login","Reason","Evidence","Uncertainty","Manual action"],rec_rows,"No review prompts met the current conservative rules.")}</div></section>
<section id="notes" class="panel"><h2>Execution notes</h2><h3>Collection warnings</h3><ul>{warning_html}</ul><h3>Interpretation</h3><ul>{notes_html}</ul></section>
</main>
<footer><div class="wrap">Read-only by design · Review with context before changing access elsewhere.</div></footer>
<script>{js}</script>
</body>
</html>"""
