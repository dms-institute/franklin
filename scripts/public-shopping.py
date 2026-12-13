"""Build a standalone catalog from the approved public projection only."""
import sys
from pathlib import Path

from physical_agent.hardware.public_price_catalog import load_snapshot, price_panel


def render(snapshot: Path) -> str:
    if not 1 <= len(load_snapshot(snapshot)) <= 100:
        raise ValueError("Standalone search requires 1–100 approved offers")
    panel = price_panel(snapshot).replace("action='/shopping'", "action=''")
    return """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Parts catalog · PhysIDE</title>
<style>
body{background:#10171d;color:#e5eef4;font:16px/1.55 system-ui;margin:5vh auto;padding:0 5%;max-width:1160px}
a,small{color:#77dfca}h1{font-size:clamp(2rem,6vw,4rem);letter-spacing:-.04em;margin:.5em 0}
section{overflow:auto}table{border-collapse:collapse;width:100%;font-size:.94rem}
th,td{padding:1rem;text-align:left;border-bottom:1px solid #34434c}
input,button{font:inherit;padding:.55rem;border:0;border-radius:.3rem;margin:.3rem}
button{background:#77dfca;cursor:pointer}tr:hover{background:#1c2932}
</style><body><nav><a href="/">PhysIDE</a> / Procurement</nav>
<h1>Parts catalog</h1><p>Check compatibility, stock, shipping and taxes with each retailer.
Refresh the page for the latest published snapshot.</p><section>""" + panel + r"""
</section><script>
const form=document.querySelector('form'), input=form.elements.q;
const rows=[...document.querySelectorAll('tbody tr')];
const summary=document.querySelector('table').previousElementSibling;
function markStale(){
  const now=Date.now();
  for(const row of rows){
    const cell=row.cells[4];
    const stamp=cell.textContent.slice(0,16);
    const age=now-Date.parse(stamp.replace(' ','T')+'Z');
    const stale=!Number.isFinite(age)||age<0||age>86400000;
    cell.textContent=stamp+(stale?' (stale)':'');
    cell.style.color=stale?'#ffca80':'';
  }
}
markStale();
setInterval(markStale,60000);
function search(){
  const terms=input.value.toLowerCase().trim().split(/\s+/);
  let count=0;
  for(const row of rows){
    const text=[row.cells[0],row.cells[1]].map(c=>c.innerText || c.textContent).join(' ').toLowerCase();
    row.hidden=!terms.every(t=>text.includes(t));
    if(!row.hidden) count++;
  }
  summary.textContent=count+' of '+rows.length+' offers · Compare within the same currency and country.';
}
input.value=(new URLSearchParams(location.search).get('q')||'').slice(0,200);
form.onsubmit=e=>{e.preventDefault();search()};
input.oninput=search;search();
</script></body></html>"""


if __name__ == "__main__":
    print(render(Path(sys.argv[1])))
