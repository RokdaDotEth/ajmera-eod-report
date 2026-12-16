#!/usr/bin/env python3
"""Check one IPO's facts and build its master-sheet rows.

Usage: python3 scripts/check_ipo.py data/<slug>.json

Writes out/<slug>/checks.json (machine-readable) and out/<slug>/sheet.json
(rows for the master sheet, values only). Exit code 0 = collateral may be
rendered; 2 = blocked (a critical field is missing or has an unresolved
mismatch); 1 = bad input.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ipo_lib import (CRITICAL, DATE_ORDER, ROOT, cr, d_long, field_map, fmt_value,  # noqa: E402
                     inr, load, lot_table, norm, parse_date, rs)

PLACEHOLDERS = ["[●]", "●", "tba", "tbd", "to be announced", "n/a"]


def src_label(data, sid):
    s = data["sources"].get(sid, {})
    return s.get("short") or s.get("name") or sid


def fmt_src(f, v):
    g = dict(f)
    g["value"] = v
    try:
        return fmt_value(g)
    except Exception:
        return str(v)


def same(a, b, typ, tol_pct):
    na, nb = norm(a, typ), norm(b, typ)
    if isinstance(na, float) and isinstance(nb, float):
        if na == nb:
            return True
        base = max(abs(na), abs(nb), 1e-9)
        return abs(na - nb) / base * 100 <= tol_pct
    return na == nb


def check_field(data, f):
    typ = f.get("type", "text")
    tol = f.get("tolerance_pct", 0.0)
    v = f.get("value")
    src = f.get("src", {})
    if v in (None, "") or any(str(v).strip().lower() == p for p in PLACEHOLDERS):
        return "MISSING", "No confirmed value yet"
    if any(p in str(v).lower() for p in PLACEHOLDERS[:2]):
        return "MISSING", "Value still has a placeholder"
    agree = [k for k, sv in src.items() if same(sv, v, typ, tol)]
    differ = [k for k, sv in src.items() if not same(sv, v, typ, tol)]
    if differ:
        detail = "; ".join(f"{src_label(data, k)} says {fmt_src(f, src[k])}" for k in differ)
        if f.get("resolved"):
            return "RESOLVED", f"{detail}. {f['resolved']}"
        return "MISMATCH", detail
    if len(agree) >= 2:
        return "OK", f"{len(agree)} sources agree"
    if len(agree) == 1:
        return "SINGLE", f"Only {src_label(data, agree[0])} gives this"
    return "UNSOURCED", "No source recorded for this value"


def approx(a, b, pct):
    return abs(a - b) <= abs(b) * pct / 100


def derived_checks(data):
    """Arithmetic and consistency checks. Each item: (label, status, detail)."""
    fm = field_map(data)
    v = lambda k: fm.get(k, {}).get("value")  # noqa: E731
    out = []
    hi, lo, lot = v("price_high"), v("price_low"), v("lot")
    if hi and lot:
        out.append(("Minimum investment (1 lot at upper band)", "INFO", rs(hi * lot)))
        if lo and lo > hi:
            out.append(("Price band order", "MISMATCH", f"Low {lo} is above high {hi}"))
    for sh, amt, label in (("fresh_shares", "fresh_cr", "Fresh issue"),
                           ("ofs_shares", "ofs_cr", "Offer for sale")):
        if hi and v(sh) and v(amt) is not None:
            calc = v(sh) * hi / 1e7
            ok = approx(calc, v(amt), 0.5)
            out.append((f"{label}: shares x upper band", "OK" if ok else "MISMATCH",
                        f"{inr(v(sh))} x ₹{hi} = {cr(calc)} vs stated {cr(v(amt))}"))
    if v("fresh_cr") is not None and v("ofs_cr") is not None and v("issue_cr"):
        tot = v("fresh_cr") + v("ofs_cr")
        ok = approx(tot, v("issue_cr"), 0.5)
        out.append(("Fresh + OFS = issue size", "OK" if ok else "MISMATCH",
                    f"{cr(tot)} vs stated {cr(v('issue_cr'))}"))
    if v("fresh_shares") and v("ofs_shares") and v("total_shares"):
        ok = v("fresh_shares") + v("ofs_shares") == v("total_shares")
        out.append(("Fresh + OFS shares = total shares", "OK" if ok else "MISMATCH",
                    f"{inr(v('fresh_shares') + v('ofs_shares'))} vs {inr(v('total_shares'))}"))
    if hi and v("mcap_cr"):
        post = v("mcap_cr") * 1e7 / hi
        out.append(("Post-issue shares implied by market cap", "INFO",
                    f"about {post / 1e7:.2f} crore shares"))
    val_ = data.get("valuation", {})
    if hi and val_.get("eps"):
        out.append((f"P/E at upper band on {val_.get('eps_label', 'EPS')}", "INFO",
                    f"₹{hi} / ₹{val_['eps']} = {hi / val_['eps']:.1f}x"))
    if hi and val_.get("nav"):
        out.append(("Price to book at upper band", "INFO",
                    f"₹{hi} / ₹{val_['nav']} = {hi / val_['nav']:.1f}x"))
    # Dates in order
    ds = [(k, parse_date(v(k))) for k in DATE_ORDER if v(k)]
    bad = [f"{a} after {b}" for (a, da), (b, db) in zip(ds, ds[1:]) if da > db]
    strict = [("open", "close"), ("close", "allotment"), ("allotment", "listing")]
    dd = dict(ds)
    bad += [f"{a} not before {b}" for a, b in strict if a in dd and b in dd and dd[a] >= dd[b]]
    out.append(("Dates in order (open to listing)", "MISMATCH" if bad else "OK",
                "; ".join(bad) or " < ".join(k for k, _ in ds)))
    for k, d in ds:
        if d and d.weekday() >= 5:
            out.append((f"{k.title()} date falls on a weekend", "MISMATCH", d.isoformat()))
    # Financial margins recomputed from the table
    fin = data.get("financials", {})
    rows = {r["label"]: r["values"] for r in fin.get("rows", [])}
    rev, pat = rows.get("Revenue from operations"), rows.get("Profit after tax")
    for lab, num in (("PAT margin", pat), ("EBITDA margin", rows.get("EBITDA"))):
        if rev and num and lab in rows:
            bad_m = []
            for p, r_, n, stated in zip(fin["periods"], rev, num, rows[lab]):
                if None in (r_, n, stated):
                    continue
                calc = n / r_ * 100
                if abs(calc - stated) > 0.15:
                    bad_m.append(f"{p}: computed {calc:.1f}% vs table {stated}%")
            out.append((f"{lab} recomputed from table", "MISMATCH" if bad_m else "OK",
                        "; ".join(bad_m) or "matches the revenue and profit rows"))
    eps_f = fm.get("eps_latest", {}).get("value")
    if eps_f and val_.get("eps") and abs(eps_f - val_["eps"]) > 0.01:
        out.append(("EPS used for P/E", "MISMATCH", f"{val_['eps']} vs field {eps_f}"))
    # Objects add up to no more than the fresh issue
    objs = [o["amount"] for o in data.get("objects", {}).get("rows", []) if o.get("amount")]
    if objs and v("fresh_cr"):
        s = sum(objs)
        out.append(("Named objects within fresh issue", "OK" if s <= v("fresh_cr") else "MISMATCH",
                    f"{cr(s)} of {cr(v('fresh_cr'))}"))
    return out


def main(path):
    data = load(path)
    slug = data["slug"]
    fm = field_map(data)
    results = []
    for f in data["fields"]:
        st, detail = check_field(data, f)
        results.append({"key": f["key"], "status": st, "detail": detail})
    by_key = {r["key"]: r for r in results}
    derived = derived_checks(data)

    blockers = []
    for k in CRITICAL:
        r = by_key.get(k)
        if not r or r["status"] in ("MISSING", "MISMATCH", "UNSOURCED"):
            blockers.append(f"{fm.get(k, {}).get('label', k)}: {r['status'] if r else 'MISSING'}")
    blockers += [f"{lab}: {det}" for lab, st, det in derived if st == "MISMATCH"]
    if data.get("stage") != "priced":
        blockers.append("Price band and dates not announced yet (stage is not 'priced')")
    ready = not blockers

    counts = {}
    for r in results:
        counts[r["status"]] = counts.get(r["status"], 0) + 1

    # Master sheet rows (values only; formatting is done in Drive)
    head = ["Section", "Field", "Value used", "Offer document", "Exchange / CRM",
            "Market sources", "Check", "Note"]
    kinds = {sid: s.get("kind", "market") for sid, s in data["sources"].items()}
    rows = [head]
    for f in data["fields"]:
        src = f.get("src", {})
        col = {"offer document": [], "exchange": [], "market": []}
        for sid, sv in src.items():
            kind = kinds.get(sid, "market")
            bucket = "offer document" if kind == "offer document" else (
                "exchange" if kind in ("exchange", "crm") else "market")
            col[bucket].append(f"{src_label(data, sid)}: {fmt_src(f, sv)}")
        r = by_key[f["key"]]
        note = ". ".join(x.rstrip(".") for x in [r["detail"], f.get("note", "")] if x)
        rows.append([f["section"], f["label"], fmt_value(f), "\n".join(col["offer document"]),
                     "\n".join(col["exchange"]), "\n".join(col["market"]), r["status"], note])
    hi, lot = fm.get("price_high", {}).get("value"), fm.get("lot", {}).get("value")
    for name, n, sh, amt in (lot_table(hi, lot) if hi and lot else []):
        rows.append(["Lot table", f"{name}: lots / shares", f"{n} / {inr(sh)}", "", "", "",
                     "CALC", f"{rs(amt)} at ₹{hi}"])
    for lab, st, det in derived:
        rows.append(["Checks", lab, det, "", "", "", st, ""])
    rows.append(["Sources", "Where each value came from", "", "", "", "", "", ""])
    for sid, s in data["sources"].items():
        rows.append(["Sources", s.get("short", sid), s["name"], "", "", "", s.get("kind", ""),
                     f"Source date {s.get('date', '')}"])
    for n in data.get("not_reached", []):
        rows.append(["Sources", "Not reached", n, "", "", "", "GAP", ""])

    status = "Ready for review" if ready else "Blocked: " + "; ".join(blockers)
    top = [[f"{data['company']}: IPO master sheet", "", "", "", "", "", "", ""],
           ["Status", status, "", "", "", "", "", ""],
           ["Last checked", d_long(data.get("as_of")) if data.get("as_of") else "", "", "", "", "", "", ""],
           ["Compliance OK", False, "", "", "", "", "", "Tick when compliance has checked the collateral"],
           ["Research OK", False, "", "", "", "", "", "Tick when research has checked the facts"],
           ["Feedback", "", "", "", "", "", "", "Write changes needed here; a new version is made in this folder"],
           ["Collateral", "", "", "", "", "", "", ""],
           ["", "", "", "", "", "", "", ""]]
    # Keep text as text in Sheets (leading apostrophe); booleans stay booleans.
    rows = [[("'" + c) if isinstance(c, str) and c else c for c in r] for r in top + rows]

    out_dir = ROOT / "out" / slug
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = {"slug": slug, "company": data["company"], "ready": ready, "blockers": blockers,
               "counts": counts, "fields": results,
               "derived": [{"check": a, "status": b, "detail": c} for a, b, c in derived]}
    (out_dir / "checks.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    (out_dir / "sheet.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{data['company']}: {'READY' if ready else 'BLOCKED'}  {counts}")
    for b in blockers:
        print("  blocker:", b)
    for r in results:
        if r["status"] not in ("OK",):
            print(f"  {r['status']:9} {fm[r['key']]['label']}: {r['detail'][:140]}")
    for lab, st, det in derived:
        print(f"  {st:9} {lab}: {det}")
    return 0 if ready else 2


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(1)
    sys.exit(main(sys.argv[1]))
