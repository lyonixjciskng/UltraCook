"""Create a self-contained offline report at a new path. Run after installing the package."""
import json
from html import escape
from pathlib import Path
import sys

from maf11.context import experiment
from maf11.storage import canonical


def size(packets):
    return sum(len(canonical(packet)) for packet in packets)


def render():
    runs = experiment()
    reference = runs[0]["result"]
    if any(row.get("result") != reference for row in runs[:3]) or "error" not in runs[-1]:
        raise ValueError("unexpected context comparison")
    titles = ["Full context", "By stage", "After calibration", "Counts only"]
    notes = [
        "Both stages get both skills and both complete catalogs.",
        "The second stage keeps the finding and drops the verification skill and catalogs.",
        "Local trials favor IDs and versions. Full rule descriptions stay outside the input.",
        "Two counts can match even when an ID differs. The check stops before handover."
    ]
    baseline = size(runs[0]["packets"])
    controls = []
    views = []
    for i, row in enumerate(runs):
        packets = row["packets"]
        total = size(packets)
        amount = f"{total:,}"
        controls.append(f'<label for="m{i}">{titles[i]}<b>{amount} B</b></label>')
        cards = []
        for j, packet in enumerate(packets):
            skills = " + ".join(k.removeprefix("aiops-") for k in packet["skills"])
            if "catalogs" in packet:
                detail = {"full": "Full catalogs", "fields": "IDs and versions",
                          "counts": "Two totals"}[row["choice"]]
            else:
                detail = "Finding and source digest"
            cards.append(f"""<div class="card">
            <small>0{j+1} / {packet['step'].upper()} </small><h3>{escape(skills)}</h3>
            <p>{detail}</p><b>{len(canonical(packet)):,} B</b>
            <details><summary>Inspect input</summary>
            <pre>{escape(json.dumps(packet, indent=2, ensure_ascii=False))}</pre></details></div>""")
        if "error" in row:
            cards.append('<div class="card stop"><small>02 / BLOCKED</small><h3>Missing evidence</h3>'
                         '<p>Rule IDs and versions required.</p><b>No handover</b></div>')
            outcome = "STOP &nbsp; / &nbsp; insufficient data"
        else:
            outcome = "Same four IDs &nbsp; / &nbsp; " + " &middot; ".join(reference["added"])
        stat = f"{100 * (1-total/baseline):.1f}% fewer bytes" if i in (1, 2) else ("Baseline" if not i else "Incomplete")
        views.append(f"""<section class="view v{i}">
        <div class="metric"><strong>{amount} <span>bytes</span></strong><b>{stat}</b></div>
        <div class="track"><div style="width:{total/baseline*100:.3f}%"></div></div>
        <p>{notes[i]}</p><div class="cards">{''.join(cards)}</div>
        <div class="result">{outcome}</div></section>""")
    radios = "".join(f'<input aria-label="{t}" type="radio" name="mode" id="m{i}" '
                     f'{"checked" if i == 2 else ""}>' for i, t in enumerate(titles))
    return PAGE.replace("RADIOS", radios).replace("LABELS", "".join(controls)).replace("PANELS", "".join(views))


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Ultra Cook — Which context belongs in the next step?</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#0d2021;color:#f3f6ed;font:18px/1.45 Arial,sans-serif}
main{width:min(1110px,93%);margin:38px auto}small,.result,b,summary{font:600 15px/1.5 Consolas,monospace}
small,summary,.metric b{color:#8ff2c5}h1{font-size:clamp(38px,5.2vw,70px);letter-spacing:-.05em;line-height:1.04;margin:17px 0}
p{color:#d1dfd9;margin:6px 0 15px}nav,.cards{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}
nav{margin:28px 0}label,.card{border-radius:14px;background:#193435;border:1px solid #335355;padding:17px 21px;min-width:0}
label{cursor:pointer;font-weight:bold}label:hover{border-color:#90f4c7}label b{display:block;font-weight:400;margin-top:3px}
input{position:absolute;opacity:0;width:1px;height:1px}input:focus-visible~nav{outline:2px solid #f5bb7d;outline-offset:5px}
#m0:checked~nav [for=m0],#m1:checked~nav [for=m1],#m2:checked~nav [for=m2],#m3:checked~nav [for=m3]{background:#97f9cb;color:#102225}
.view{display:none}#m0:checked~.v0,#m1:checked~.v1,#m2:checked~.v2,#m3:checked~.v3{display:block}
.metric{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:6px}
strong{font-size:48px;line-height:1.13;letter-spacing:-2px}strong span{font-size:22px;letter-spacing:0;font-weight:400}
.track{height:8px;background:#355055;border-radius:8px;margin:12px 0 16px}.track div{background:#96facb;height:100%;border-radius:8px}
.cards{grid-template-columns:1fr 1fr;margin:22px 0 10px;align-items:start}.card{padding:21px 24px}
h3{font-size:28px;line-height:1.1;margin:7px 0 10px;letter-spacing:-.04em}details{margin-top:12px}
summary{cursor:pointer}pre{padding:12px;font-size:13px;white-space:pre-wrap;overflow-wrap:anywhere;max-height:360px;overflow:auto;background:#0c1c1e}
.result{padding:14px 0;color:#97f9cb}.v3 .result,.stop small,.v3 .metric b{color:#ffcb98}
footer{padding-top:18px;border-top:1px solid #385051;color:#b5cbc7;font-size:15px}
@media(max-width:760px){main{margin:22px auto}nav{grid-template-columns:1fr 1fr}label{padding:14px;font-size:15px}.cards{grid-template-columns:1fr}strong{font-size:39px}}
</style></head><body><main>
<small>ULTRA COOK &nbsp; / &nbsp; MAF 11 &nbsp; / &nbsp; OFFLINE EXPERIMENT</small>
<h1>What should the next step see?</h1>
<p>Find the rule IDs added in version 1.1.0 in both catalogs. Choose a strategy to see the actual inputs.</p>
RADIOS<nav>LABELS</nav>PANELS
<footer>Measured across canonical UTF-8 JSON inputs. Expand a card to inspect the same data with indentation.
The counts-only case stops early. Python checks the records locally. No token, cost or model-quality claims.</footer>
</main></body></html>"""


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python examples/context_report.py report.html")
    document = render().encode("utf-8")
    with Path(sys.argv[1]).open("xb") as file:
        file.write(document)
