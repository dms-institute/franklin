"""One self-contained HTML report: everything the module knows, in one file.

A researcher's deliverable is a document, not a JSON blob and a terminal
scrollback. This assembles the whole picture — pack, evidence, growth,
essentiality, conditions, geometry, sensitivity — into a single file that opens
anywhere and can be attached to anything.

The design rule throughout: **every claim carries its evidence.** A growth rate
appears next to the tier of the weakest parameter it rests on, and a prediction
built on fitted inputs is marked as unable to validate against the data it was
fitted to. A report that shows only numbers is how provenance gets lost between
the model and the reader.
"""

from __future__ import annotations

import html
from typing import Any

STYLE = """
:root{--bg:#0c0e11;--panel:#171b21;--line:#2c313a;--text:#e6e8ec;--dim:#9aa3b2;
--mute:#6b7382;--ok:#4ade80;--bad:#f87171;--warn:#fbbf24;--accent:#60a5fa;
--ev0:#4ade80;--ev1:#86efac;--ev2:#fbbf24;--ev3:#fb923c;--ev4:#f87171;
--ev5:#ef4444;--ev6:#b91c1c}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);
font:14px/1.55 "IBM Plex Sans","Segoe UI",sans-serif;padding:32px}
.wrap{max-width:1080px;margin:0 auto}
h1{font-size:22px;margin:0 0 4px}
h2{font-size:12px;text-transform:uppercase;letter-spacing:.09em;color:var(--mute);
margin:30px 0 10px;font-weight:600;border-bottom:1px solid var(--line);padding-bottom:6px}
.sub{color:var(--dim);font-size:13px;margin-bottom:6px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:5px;padding:12px}
.card .k{color:var(--mute);font-size:11px;text-transform:uppercase;letter-spacing:.06em}
.card .v{font-size:21px;font-family:"IBM Plex Mono",monospace;margin-top:3px}
.card .n{color:var(--dim);font-size:11.5px;margin-top:5px}
table{width:100%;border-collapse:collapse;font-size:13px}
th{text-align:left;color:var(--mute);font-weight:600;font-size:11px;
text-transform:uppercase;letter-spacing:.06em;padding:6px 8px;
border-bottom:1px solid var(--line)}
td{padding:5px 8px;border-bottom:1px solid rgba(44,49,58,.5);
font-family:"IBM Plex Mono",monospace;font-size:12.5px}
td.t{font-family:inherit}
.pill{display:inline-block;padding:1px 7px;border-radius:9px;font-size:10.5px;
font-family:"IBM Plex Mono",monospace;color:#0c0e11}
.ok{color:var(--ok)}.bad{color:var(--bad)}.warn{color:var(--warn)}
.note{background:rgba(96,165,250,.08);border-left:3px solid var(--accent);
padding:9px 12px;margin:9px 0;font-size:13px;color:#cdd7e6}
.alarm{background:rgba(248,113,113,.09);border-left:3px solid var(--bad);
padding:9px 12px;margin:9px 0;font-size:13px;color:#fecaca}
footer{color:var(--mute);font-size:11.5px;margin-top:34px;
border-top:1px solid var(--line);padding-top:12px}
"""

EV_COLOUR = {
    "MEASURED_IN_ORGANISM": "--ev0", "MEASURED_IN_VITRO": "--ev1",
    "MEASURED_IN_RELATED": "--ev2", "INFERRED_FROM_HOMOLOGY": "--ev3",
    "FITTED": "--ev4", "ESTIMATED": "--ev5", "ASSUMED": "--ev6",
}


def _e(value: Any) -> str:
    return html.escape(str(value))


def _pill(tier: str) -> str:
    colour = EV_COLOUR.get(tier, "--ev6")
    return (f'<span class="pill" style="background:var({colour})">'
            f'{_e(tier.lower().replace("_", " "))}</span>')


def _card(key: str, value: Any, note: str = "", klass: str = "") -> str:
    return (f'<div class="card"><div class="k">{_e(key)}</div>'
            f'<div class="v {klass}">{_e(value)}</div>'
            + (f'<div class="n">{_e(note)}</div>' if note else "")
            + "</div>")


def render_html(report: dict[str, Any], *, title: str = "Franklin Bio") -> str:
    """Assemble a report from the module's own result dictionaries."""

    parts: list[str] = [
        f"<!doctype html><html><head><meta charset='utf-8'><title>{_e(title)}</title>",
        f"<style>{STYLE}</style></head><body><div class='wrap'>",
        f"<h1>{_e(title)}</h1>",
    ]

    pack = report.get("pack", {})
    if pack:
        parts.append(f"<div class='sub'>{_e(pack.get('organism',''))} · "
                     f"{_e(pack.get('model_id',''))}</div>")

    coupled = report.get("coupled", {})
    geometry = report.get("geometry", {})
    parts.append("<h2>headline</h2><div class='grid'>")
    if coupled:
        parts.append(_card("coupled growth",
                           f"{coupled.get('growth_rate_per_h', 0):.3f} /h",
                           f"unburdened {coupled.get('unburdened_growth_per_h', 0):.3f};"
                           f" burden {coupled.get('burden_cost_fraction', 0) * 100:.1f}%"))
    if geometry:
        ok = geometry.get("growth_plausible", True)
        parts.append(_card("cell length", f"{geometry.get('length_um', 0):.2f} um",
                           geometry.get("growth_note", "")[:70],
                           klass="" if ok else "bad"))
        parts.append(_card("membrane occupancy",
                           f"{geometry.get('membrane_occupancy', 0) * 100:.0f}%",
                           geometry.get("membrane_note", "")[:70]))
    ess = report.get("essentiality", {})
    if ess:
        parts.append(_card("essentiality accuracy", f"{ess.get('accuracy', 0):.2f}",
                           f"confusion {ess.get('confusion', {})}"))
    campaign = report.get("conditions", {})
    if campaign:
        parts.append(_card("condition accuracy",
                           f"{campaign.get('qualitative_accuracy', 0):.2f}",
                           f"median rate error "
                           f"{campaign.get('median_rate_relative_error')}"))
    parts.append("</div>")

    audit = (coupled or {}).get("audit") or report.get("audit")
    if audit:
        klass = "note" if audit.get("independent", True) else "alarm"
        parts.append(f"<div class='{klass}'>{_e(audit.get('qualification',''))}</div>")

    if pack.get("evidence_summary"):
        parts.append("<h2>evidence</h2><table><tr><th>tier</th><th>parameters</th></tr>")
        for tier, count in pack["evidence_summary"].items():
            parts.append(f"<tr><td class='t'>{_pill(tier)}</td><td>{count}</td></tr>")
        parts.append("</table>")

    if campaign.get("results"):
        parts.append("<h2>conditions</h2><table>"
                     "<tr><th>condition</th><th>predicted /h</th><th>grows</th>"
                     "<th>known</th><th>rate error</th></tr>")
        for row in campaign["results"]:
            correct = row.get("qualitative_correct")
            mark = "ok" if correct else ("bad" if correct is False else "")
            parts.append(
                f"<tr><td class='t'>{_e(row['condition'])}</td>"
                f"<td>{row['predicted_rate_per_h']}</td>"
                f"<td class='{mark}'>{row['predicted_growth']}</td>"
                f"<td>{row['known_growth']}</td>"
                f"<td>{row.get('rate_relative_error')}</td></tr>")
        parts.append("</table>")
        for note in campaign.get("diagnosis", []):
            parts.append(f"<div class='note'>{_e(note)}</div>")

    if ess.get("diagnosis"):
        parts.append("<h2>gene essentiality</h2>")
        for note in ess["diagnosis"]:
            parts.append(f"<div class='note'>{_e(note)}</div>")

    sensitivity = report.get("sensitivity", {})
    if sensitivity.get("dominant"):
        parts.append("<h2>sensitivity</h2>"
                     f"<div class='sub'>{_e(sensitivity.get('verdict',''))}</div>"
                     "<table><tr><th>parameter</th><th>evidence</th>"
                     "<th>influence</th><th>exposure</th></tr>")
        for row in sensitivity["dominant"][:8]:
            parts.append(
                f"<tr><td>{_e(row['parameter'])}</td>"
                f"<td class='t'>{_pill(row['evidence'])}</td>"
                f"<td>{row['influence']}</td><td>{row['exposure']}</td></tr>")
        parts.append("</table>")
        plan = sensitivity.get("measurement_plan") or []
        if plan:
            parts.append("<div class='alarm'>worth measuring: "
                         + _e(", ".join(plan)) + "</div>")

    template = report.get("capabilities", [])
    if template:
        parts.append("<h2>submodels</h2><table>"
                     "<tr><th>submodel</th><th>formalism</th><th>status</th></tr>")
        for row in template:
            wired = row["status"] == "wired"
            parts.append(
                f"<tr><td class='t'>{_e(row['submodel'])}</td>"
                f"<td>{_e(row['formalism'])}</td>"
                f"<td class='{'ok' if wired else 'warn'}'>{_e(row['status'])}</td></tr>")
        parts.append("</table>")

    parts.append(
        "<footer>Franklin Bio. Nothing in this report claims physical "
        "validation: every figure is a model output, and the evidence tier "
        "beside each says what it rests on.</footer></div></body></html>"
    )
    return "".join(parts)
