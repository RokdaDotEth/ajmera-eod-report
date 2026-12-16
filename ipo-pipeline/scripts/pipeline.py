#!/usr/bin/env python3
"""IPO pipeline register (local mirror of the Drive "IPO Pipeline" sheet).

  python3 scripts/pipeline.py scaffold "Company Limited" --display "Company" \
        [--segment Mainboard] [--open YYYY-MM-DD]   # new data/<slug>.json, stage "announced"
  python3 scripts/pipeline.py status                # every IPO in the register
  python3 scripts/pipeline.py due [--days 4]        # IPOs opening within N days with no collateral yet
  python3 scripts/pipeline.py set <slug> key=value [key=value ...]
        keys: stage, folder_id, sheet_id, version, compliance_ok, research_ok, notes, ...
  python3 scripts/pipeline.py sheet                 # rows for the Drive "IPO Pipeline" sheet -> out/pipeline_sheet.json

The register lives in state/registry.json. Drive ids are recorded here after
the session creates the folder and files, so later runs reuse them.
"""
import datetime as dt
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ipo_lib import ROOT, cr, d_short, field_map, inr, load  # noqa: E402

REG = ROOT / "state" / "registry.json"

STANDARD_FIELDS = [
    ("Issue", "company", "Company", "text"), ("Issue", "segment", "Segment", "text"),
    ("Issue", "exchanges", "Listing at", "text"),
    ("Dates", "open", "Issue opens", "date"), ("Dates", "close", "Issue closes", "date"),
    ("Dates", "allotment", "Allotment", "date"), ("Dates", "refund", "Refund", "date"),
    ("Dates", "credit", "Credit of shares", "date"), ("Dates", "listing", "Listing (tentative)", "date"),
    ("Price", "face_value", "Face value", "money"), ("Price", "price_low", "Price band (low)", "money"),
    ("Price", "price_high", "Price band (high)", "money"), ("Price", "lot", "Lot size (shares)", "int"),
    ("Size", "issue_cr", "Issue size", "crore"), ("Size", "fresh_cr", "Fresh issue", "crore"),
    ("Size", "ofs_cr", "Offer for sale", "crore"), ("Size", "fresh_shares", "Fresh issue (shares)", "int"),
    ("Size", "ofs_shares", "Offer for sale (shares)", "int"), ("Size", "total_shares", "Total shares offered", "int"),
    ("Size", "mcap_cr", "Market cap at upper band", "crore"), ("Size", "reservation", "Reservation", "text"),
    ("People", "promoters", "Promoters", "text"), ("People", "sellers", "Selling shareholders", "text"),
    ("People", "promoter_pre", "Promoter holding pre-issue", "pct"),
    ("People", "promoter_post", "Promoter holding post-issue", "pct"),
    ("People", "brlm", "Lead managers", "text"), ("People", "registrar", "Registrar", "text"),
    ("Financials", "eps_latest", "EPS latest FY (basic)", "money"),
    ("Financials", "nav_latest", "NAV per share latest FY", "money"),
    ("Financials", "ronw_latest", "RoNW latest FY", "pct"),
    ("Financials", "rev_latest", "Revenue from operations latest FY", "crore"),
    ("Financials", "pat_latest", "PAT latest FY", "crore"),
]


def slugify(s):
    s = re.sub(r"\b(limited|ltd\.?|private|pvt\.?)\b", "", s, flags=re.I)
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def reg_load():
    return json.loads(REG.read_text(encoding="utf-8")) if REG.exists() else {"ipos": {}}


def reg_save(r):
    REG.parent.mkdir(parents=True, exist_ok=True)
    REG.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")


def scaffold(args):
    company = args[0]
    opt = dict(zip(args[1::2], args[2::2]))
    display = opt.get("--display") or re.sub(r"\s+(Limited|Ltd\.?)$", "", company)
    slug = slugify(display)
    path = ROOT / "data" / f"{slug}.json"
    if path.exists():
        print(f"{path} exists; not overwriting.")
        return 1
    fields = [{"section": s, "key": k, "label": lab, "type": t, "value": None, "src": {}}
              for s, k, lab, t in STANDARD_FIELDS]
    for f in fields:
        if f["key"] == "company":
            f["value"] = company
        if f["key"] == "segment":
            f["value"] = opt.get("--segment", "Mainboard")
        if f["key"] == "open" and opt.get("--open"):
            f["value"] = opt["--open"]
    data = {"schema": 1, "slug": slug, "company": company, "display_name": display,
            "segment": opt.get("--segment", "Mainboard"), "stage": "announced",
            "as_of": dt.date.today().isoformat(), "tagline": "", "basis_line": "",
            "sources": {}, "not_reached": [], "fields": fields,
            "financials": {"basis": "Restated consolidated, ₹ crore", "source": "", "periods": [], "rows": [], "footnote": ""},
            "valuation": {"price": None, "eps": None, "nav": None, "eps_label": "", "peers_note": ""},
            "business": {"headline": "What the company does", "paragraphs": [], "facts": []},
            "objects": {"note": "", "rows": []}, "strengths": [], "risks": []}
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    r = reg_load()
    r["ipos"].setdefault(slug, {"company": company, "display": display, "stage": "announced",
                                "added": dt.date.today().isoformat(), "version": 0})
    reg_save(r)
    print(slug)
    return 0


def summary(slug, meta):
    p = ROOT / "data" / f"{slug}.json"
    d = load(p) if p.exists() else None
    fm = field_map(d) if d else {}
    g = lambda k: (fm.get(k) or {}).get("value")  # noqa: E731
    chk = ROOT / "out" / slug / "checks.json"
    ready = json.loads(chk.read_text())["ready"] if chk.exists() else None
    return {"slug": slug, "company": meta["company"], "segment": d.get("segment") if d else "",
            "stage": (d or {}).get("stage", meta.get("stage")), "open": g("open"), "close": g("close"),
            "listing": g("listing"),
            "band": f"₹{inr(g('price_low'))}–{inr(g('price_high'))}" if g("price_high") else "",
            "lot": g("lot"), "issue": cr(g("issue_cr")) if g("issue_cr") else "", "ready": ready, **meta}


def status(_):
    r = reg_load()
    rows = [summary(s, m) for s, m in r["ipos"].items()]
    rows.sort(key=lambda x: x["open"] or "9999")
    for x in rows:
        print(f"{x['slug']:28} {x['stage']:10} opens {x['open'] or '?':10} v{x.get('version', 0)} "
              f"ready={x['ready']} folder={x.get('folder_id', '-')}")
    return 0


def due(args):
    days = int(args[1]) if len(args) > 1 and args[0] == "--days" else 4
    today = dt.date.today()
    r = reg_load()
    for s, m in r["ipos"].items():
        x = summary(s, m)
        if not x["open"]:
            continue
        o = dt.date.fromisoformat(x["open"])
        if today <= o <= today + dt.timedelta(days=days) and not m.get("version"):
            print(s)
    return 0


def setkv(args):
    slug, kv = args[0], args[1:]
    r = reg_load()
    m = r["ipos"].setdefault(slug, {"company": slug})
    for item in kv:
        k, _, v = item.partition("=")
        m[k] = int(v) if v.isdigit() else v
    reg_save(r)
    print(json.dumps(m, ensure_ascii=False))
    return 0


def sheet(_):
    head = ["Company", "Segment", "Status", "Opens", "Closes", "Listing", "Price band", "Lot",
            "Issue size", "Folder", "Master sheet", "Latest collateral", "Compliance OK",
            "Research OK", "Last checked", "Notes"]
    r = reg_load()
    rows = [head]
    items = sorted((summary(s, m) for s, m in r["ipos"].items()), key=lambda x: x["open"] or "9999")
    for x in items:
        folder = f"https://drive.google.com/drive/folders/{x['folder_id']}" if x.get("folder_id") else ""
        sh = f"https://docs.google.com/spreadsheets/d/{x['sheet_id']}" if x.get("sheet_id") else ""
        rows.append([x["company"], x["segment"], x["stage"], d_short(x["open"]) if x["open"] else "",
                     d_short(x["close"]) if x["close"] else "", d_short(x["listing"]) if x["listing"] else "",
                     x["band"], x["lot"] or "", x["issue"], folder, sh,
                     f"v{x['version']}" if x.get("version") else "", x.get("compliance_ok", False),
                     x.get("research_ok", False), x.get("last_checked", ""), x.get("notes", "")])
    # Sheets connectors read text like the UI does, so prefix strings with an apostrophe.
    rows = [[v if isinstance(v, bool) else ("'" + str(v) if str(v) != "" else "") for v in row] for row in rows]
    out = ROOT / "out" / "pipeline_sheet.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    cmds = {"scaffold": scaffold, "status": status, "due": due, "set": setkv, "sheet": sheet}
    if len(sys.argv) < 2 or sys.argv[1] not in cmds:
        print(__doc__)
        sys.exit(1)
    sys.exit(cmds[sys.argv[1]](sys.argv[2:]))
