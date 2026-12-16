#!/usr/bin/env python3
"""Render the post, story, facts-only note and WhatsApp text for one IPO.

Usage: python3 scripts/render_ipo.py data/<slug>.json --version N [--date YYYY-MM-DD]

Runs check_ipo first and refuses to render when the IPO is blocked.
Output: out/<slug>/v<N>/
  <Name> IPO Post 1080x1080 vN.png
  <Name> IPO Story 1080x1920 vN.png
  <Name> IPO Note vN.pdf
  <Name> IPO WhatsApp vN.txt
  qa.json  (QR decode, banned words, links, page count)
Never overwrites an existing version folder.
"""
import argparse
import datetime as dt
import html
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ipo_lib import (APPLY_URL, APPLY_URL_SHORT, ENTITY_LINE, ROOT, cr,  # noqa: E402
                     d_dow, d_full_dow, d_long, d_short, field_map, inr, load,
                     lot_table, parse_date, rs)

TPL = ROOT / "templates"
LOGO = (ROOT / "assets" / "ajmera-xchange-logo-reversed@4x-transparent.png").as_uri()
RISK_LINE = ("Investments in securities market are subject to market risks. "
             "Read all the related documents carefully before investing.")

# Words a facts-only note must not use in its own content (case-insensitive).
BANNED = [r"\bapply for\b", r"\bsubscribe\b", r"\bavoid\b", r"\brecommend\w*",
          r"\btarget\b", r"\blisting gains?\b", r"\brating\b", r"\bbuy\b", r"\bsell\b",
          r"\baccumulate\b", r"\bupside\b", r"\bmultibagger\b", r"\bnot registered as analysts\b",
          r"\bwe (?:expect|estimate|believe|like)\b", r"\battractive\b", r"\bcheap\b",
          r"\bexpensive\b", r"\bfair value\b"]

E = html.escape


def qr_svg(dark="#0b1626"):
    import segno
    q = segno.make(APPLY_URL, error="m")
    svg = q.svg_inline(dark=dark, light=None, border=0, scale=10)
    return svg


def name_lines(name):
    words = name.split()
    if len(words) == 1:
        return [name]
    best = None
    for i in range(1, len(words)):
        a, b = " ".join(words[:i]), " ".join(words[i:])
        score = max(len(a), len(b))
        if best is None or score < best[0]:
            best = (score, [a, b])
    return best[1]


def name_size(lines, base, max_chars):
    longest = max(len(x) for x in lines)
    return base if longest <= max_chars else int(base * max_chars / longest)


def issue_kind(fm):
    fresh = (fm.get("fresh_cr") or {}).get("value") or 0
    ofs = (fm.get("ofs_cr") or {}).get("value") or 0
    if fresh and ofs:
        return "Fresh issue + offer for sale"
    if ofs:
        return "Offer for sale only"
    return "Fresh issue only"


def ctx(data, as_of):
    fm = field_map(data)
    g = lambda k: (fm.get(k) or {}).get("value")  # noqa: E731
    lo, hi, lot = g("price_low"), g("price_high"), g("lot")
    lt = lot_table(hi, lot)
    fv = g("face_value")
    return {
        "fm": fm, "g": g, "lo": lo, "hi": hi, "lot": lot, "lt": lt,
        "name": data["display_name"], "full": data["company"],
        "seg": data.get("segment", "Mainboard"), "ex": g("exchanges"),
        "band": f"₹{inr(lo)}–{inr(hi)}", "min_inv": rs(hi * lot),
        "fv": rs(fv, 2 if fv % 1 else 0), "kind": issue_kind(fm),
        "retail_max": lt[1][1], "retail_amt": rs(lt[1][3]),
        "as_of": as_of, "qr": qr_svg(),
    }


def make_bg(w, h, scale=1):
    """Night background as a PNG (gradients drawn in PDF can show seams)."""
    import numpy as np
    from PIL import Image
    path = ROOT / "out" / ".cache" / f"bg_{w}x{h}@{scale}.png"
    if path.exists():
        return path.as_uri()
    path.parent.mkdir(parents=True, exist_ok=True)
    W, H = w * scale, h * scale
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    t = (y / H * 0.9 + x / W * 0.1)
    top, mid, bot = np.array([11, 24, 40.]), np.array([8, 22, 36.]), np.array([10, 34, 51.])
    t3 = t[..., None]
    base = np.where(t3 < .55, top + (mid - top) * (t3 / .55), mid + (bot - mid) * ((t3 - .55) / .45))
    cx, cy, R = .84 * W, .20 * H, .44 * max(W, H)
    d = np.sqrt((x - cx) ** 2 + (y - cy) ** 2) / R
    a = np.clip(1 - d, 0, 1) ** 1.6 * .34
    glow = np.array([110, 100, 170.])
    img = base * (1 - a[..., None]) + glow * a[..., None]
    img += np.random.default_rng(7).uniform(-.6, .6, img.shape)
    Image.fromarray(np.clip(img, 0, 255).astype("uint8")).save(path, optimize=True)
    return path.as_uri()


def head(css_extra, page_w, page_h):
    base = (TPL / "base.css").read_text(encoding="utf-8")
    return (f"<!doctype html><html><head><meta charset='utf-8'><style>{base}"
            f"@page {{ size: {page_w} {page_h}; margin: 0; }}{css_extra}</style></head><body>")


# ---------------------------------------------------------------- post
def post_html(c):
    lines = name_lines(c["name"])
    ns = name_size(lines, 100, 13)
    g = c["g"]
    open_close = f"{parse_date(g('open')).day}–{d_short(g('close'))}"
    css = """
    .canvas { width: 1080px; height: 1080px; background: url('""" + make_bg(1080, 1080) + """') no-repeat; background-size: 100% 100%; }
    .logo { position: absolute; left: 66px; top: 50px; width: 296px; }
    .qrbox { position: absolute; right: 80px; top: 64px; width: 360px; }
    .qrtile { width: 196px; height: 196px; padding: 16px; margin-left: auto; }
    .cta { font-size: 16px; margin-top: 18px; text-align: right; }
    .url { font-size: 14px; margin-top: 8px; text-align: right; white-space: nowrap; }
    .main { position: absolute; left: 80px; top: 336px; width: 920px; }
    .eyebrow { font-size: 22px; letter-spacing: .34em; }
    .co { font-weight: 700; line-height: .96; letter-spacing: -.02em; margin-top: 16px; }
    .pb { font-size: 21px; letter-spacing: .3em; margin-top: 26px; color: #93a0b5; text-transform: uppercase; }
    .price { margin-top: 0; }
    .price b { font-family: 'Inter Display'; font-weight: 700; font-size: 84px; color: #D2CDE7; letter-spacing: -.02em; }
    .price span { font-size: 32px; color: #A79ECD; margin-left: 10px; }
    .cols { display: flex; margin-top: 10px; }
    .col { width: 316px; border-left: 2.5px solid #7E71B1; padding: 0 0 14px 24px; }
    .col .label { font-size: 18px; letter-spacing: .22em; color: #93a0b5; }
    .col .v { font-family: 'Inter Display'; font-size: 38px; font-weight: 700; margin-top: 10px; }
    .col .s { font-size: 18px; color: #A79ECD; margin-top: 8px; }
    .meta { font-size: 19px; color: #c9cede; letter-spacing: .03em; margin-top: 18px; }
    .foot { position: absolute; left: 80px; right: 80px; bottom: 44px; border-top: 1px solid rgba(210,205,231,.14); padding-top: 18px; }
    .disc-label { font-size: 14px; }
    .foot p { font-size: 15px; color: #c9cede; margin-top: 8px; line-height: 1.45; }
    .foot p.small { color: #93a0b5; margin-top: 4px; }
    """
    return head(css, "1080px", "1080px") + f"""
    <div class="canvas">
      <div class="ring" style="width:880px;height:880px;right:-360px;top:-180px"></div>
      <div class="ring" style="width:560px;height:560px;right:-200px;top:-20px"></div>
      <img class="logo" src="{LOGO}">
      <div class="qrbox"><div class="qrtile">{c['qr']}</div>
        <div class="cta">Scan to apply</div><div class="url">{APPLY_URL_SHORT}</div></div>
      <div class="main">
        <div class="eyebrow">{E(c['seg'])} IPO · Opens {E(d_short(g('open')))}</div>
        <div class="co display" style="font-size:{ns}px">{'<br>'.join(E(x) for x in lines)}</div>
        <div class="pb">Price band</div>
        <div class="price"><b>{c['band']}</b><span>per share</span></div>
        <div class="cols">
          <div class="col"><div class="label">Open – close</div><div class="v">{E(open_close)}</div>
            <div class="s">{parse_date(g('open')).year}</div></div>
          <div class="col"><div class="label">Min. invest</div><div class="v">{c['min_inv']}</div>
            <div class="s">1 lot · {c['lot']} shares</div></div>
          <div class="col"><div class="label">Listing</div><div class="v">{E(d_short(g('listing')))}</div>
            <div class="s">{E(c['ex'])}</div></div>
        </div>
        <div class="meta">Face value {c['fv']} · Book-built issue · {E(c['kind'])}</div>
      </div>
      <div class="foot"><div class="disc-label">Disclaimer</div>
        <p>{RISK_LINE}</p>
        <p class="small">{ENTITY_LINE} · Full disclaimer in the IPO note.</p></div>
    </div></body></html>"""


# ---------------------------------------------------------------- story
def story_html(c):
    lines = name_lines(c["name"])
    ns = name_size(lines, 140, 11)
    g = c["g"]
    rc = g("refund") or g("credit")
    tl = [("Opens", d_dow(g("open"))), ("Closes", d_dow(g("close"))),
          ("Allotment", d_dow(g("allotment")))]
    if rc:
        tl.append(("Refund / credit", d_dow(rc)))
    tl.append(("Listing", f"{d_dow(g('listing'))} · {c['ex']}"))
    rows = "".join(
        f"<div class='tr'><div class='dot{' on' if i == 0 else ''}'></div>"
        f"<div class='tl label'>{E(a)}</div><div class='tv'>{E(b)}</div></div>"
        for i, (a, b) in enumerate(tl))
    css = """
    .canvas { width: 1080px; height: 1920px; background: url('""" + make_bg(1080, 1920) + """') no-repeat; background-size: 100% 100%; }
    .logo { position: absolute; left: 76px; top: 128px; width: 320px; }
    .qrbox { position: absolute; right: 86px; top: 140px; width: 420px; }
    .qrtile { width: 220px; height: 220px; padding: 18px; margin-left: auto; }
    .cta { font-size: 18px; margin-top: 22px; text-align: right; }
    .url { font-size: 17px; margin-top: 8px; text-align: right; white-space: nowrap; }
    .main { position: absolute; left: 86px; top: 492px; width: 910px; }
    .eyebrow { font-size: 30px; letter-spacing: .34em; }
    .co { font-weight: 700; line-height: 1.0; letter-spacing: -.025em; margin-top: 34px; }
    .pb { font-size: 26px; letter-spacing: .3em; margin-top: 52px; color: #93a0b5; text-transform: uppercase; }
    .price { font-family: 'Inter Display'; font-weight: 700; font-size: 124px; color: #D2CDE7; letter-spacing: -.02em; margin-top: 10px; }
    .mi { font-size: 31px; color: #A79ECD; margin-top: 18px; }
    .rt { font-size: 25px; color: #c9cede; margin-top: 14px; }
    .meta { font-size: 23px; color: #c9cede; letter-spacing: .06em; margin-top: 12px; }
    .tlw { position: relative; margin-top: 52px; }
    .tlw:before { content: ''; position: absolute; left: 8px; top: 18px; bottom: 26px; width: 2px; background: #7E71B1; }
    .tr { display: flex; align-items: center; height: 64px; position: relative; }
    .dot { width: 18px; height: 18px; border-radius: 9px; border: 2.5px solid #8279B0; background: #081828; position: relative; }
    .dot.on { background: #1BA6C9; border-color: #1BA6C9; }
    .tl { width: 350px; padding-left: 30px; font-size: 22px; letter-spacing: .26em; color: #c9cede; white-space: nowrap; }
    .tv { font-family: 'Inter Display'; font-size: 36px; font-weight: 700; }
    .foot { position: absolute; left: 86px; right: 86px; bottom: 96px; border-top: 1px solid rgba(210,205,231,.14); padding-top: 24px; }
    .disc-label { font-size: 18px; }
    .foot p { font-size: 20px; color: #c9cede; margin-top: 10px; line-height: 1.45; }
    .foot p.small { color: #93a0b5; margin-top: 4px; }
    """
    return head(css, "1080px", "1920px") + f"""
    <div class="canvas">
      <div class="ring" style="width:1000px;height:1000px;right:-470px;top:-230px"></div>
      <div class="ring" style="width:560px;height:560px;right:-190px;top:40px"></div>
      <img class="logo" src="{LOGO}">
      <div class="qrbox"><div class="qrtile">{c['qr']}</div>
        <div class="cta">Scan to apply</div><div class="url">{APPLY_URL_SHORT}</div></div>
      <div class="main">
        <div class="eyebrow">{E(c['seg'])} IPO · Opens {E(d_short(g('open')))}</div>
        <div class="co display" style="font-size:{ns}px">{'<br>'.join(E(x) for x in lines)}</div>
        <div class="pb">Price band</div>
        <div class="price">{c['band']}</div>
        <div class="mi">Min. investment {c['min_inv']} · 1 lot of {c['lot']} shares</div>
        <div class="rt">Retail: 1 to {c['retail_max']} lots · up to {c['retail_amt']}</div>
        <div class="meta">Face value {c['fv']} · Book-built · {E(c['kind'])}</div>
        <div class="tlw">{rows}</div>
      </div>
      <div class="foot"><div class="disc-label">Disclaimer</div>
        <p>{RISK_LINE}</p>
        <p class="small">{ENTITY_LINE} · Full disclaimer in the IPO note.</p></div>
    </div></body></html>"""


# ---------------------------------------------------------------- note
def num(v, pct=False, plain=False):
    if v is None:
        return "–"
    if pct:
        return f"{v:.1f}%"
    return inr(v, 2)


def note_html(data, c):
    g = c["g"]
    fm = c["fm"]
    as_of = parse_date(c["as_of"])
    val_ = data.get("valuation", {})
    hi = c["hi"]
    pe = f"{hi / val_['eps']:.1f}x" if val_.get("eps") else "–"
    pb = f"{hi / val_['nav']:.1f}x" if val_.get("nav") else "–"

    def tile(lab, v, s):
        return f"<div class='tile'><div class='label'>{E(lab)}</div><div class='v'>{E(v)}</div><div class='s'>{E(s)}</div></div>"

    tiles = "".join([
        tile("Opens", d_short(g("open")), d_full_dow(g("open"))),
        tile("Closes", d_short(g("close")), d_full_dow(g("close"))),
        tile("Allotment", d_short(g("allotment")), d_full_dow(g("allotment"))),
        tile("Listing", d_short(g("listing")), g("exchanges")),
        tile("Lot size", f"{c['lot']} shares", f"Retail max {c['retail_max']} lots"),
        tile("Min. investment", c["min_inv"], f"1 lot at ₹{inr(hi)}"),
        tile("Face value", c["fv"], "per share"),
        tile("Issue size", cr(g("issue_cr")), "at upper band"),
    ])
    glance = [
        ("Issue", f"{cr(g('issue_cr'))}: fresh issue {cr(g('fresh_cr'))} and offer for sale {cr(g('ofs_cr'))}"),
        ("Market cap at upper band", cr(g("mcap_cr"))),
        (f"Price to earnings ({val_.get('eps_label', 'EPS')})", pe),
        ("Promoter holding", f"{g('promoter_pre')}% before the issue, {g('promoter_post')}% after"
         if g("promoter_pre") else f"{g('promoter_post')}% after the issue"),
    ]
    glance_html = "".join(f"<div class='gl'><span>{E(a)}</span><b>{E(b)}</b></div>" for a, b in glance)

    biz = data["business"]
    paras = "".join(f"<p>{E(p)}</p>" for p in biz["paragraphs"])
    facts = "".join(f"<li>{E(x)}</li>" for x in biz["facts"])

    fin = data["financials"]
    fh = "".join(f"<th>{E(p)}</th>" for p in fin["periods"])
    fr = ""
    for r in fin["rows"]:
        cells = "".join(f"<td>{num(v, r.get('pct'), r.get('plain'))}</td>" for v in r["values"])
        fr += f"<tr><td class='l'>{E(r['label'])}</td>{cells}</tr>"

    obj = data["objects"]
    orows = "".join(
        f"<tr><td class='l'>{E(o['item'])}</td><td>{inr(o['amount'], 2) if o.get('amount') else 'Balance'}</td></tr>"
        for o in obj["rows"])

    vrows = [("Upper end of price band", f"₹{inr(hi)}"),
             (val_.get("eps_label", "EPS"), f"₹{val_['eps']:.2f}" if val_.get("eps") else "–"),
             ("Price to earnings at upper band", pe),
             ("Net asset value per share (FY26)", f"₹{val_['nav']:.2f}" if val_.get("nav") else "–"),
             ("Price to book at upper band", pb),
             ("Market cap at upper band", cr(g("mcap_cr")))]
    vhtml = "".join(f"<tr><td class='l'>{E(a)}</td><td>{E(b)}</td></tr>" for a, b in vrows)

    strengths = "".join(f"<li>{E(x)}</li>" for x in data["strengths"])
    risks = "".join(f"<li>{E(x)}</li>" for x in data["risks"])
    lots = "".join(f"<tr><td class='l'>{E(n)}</td><td>{k}</td><td>{inr(s)}</td><td><b>{rs(a)}</b></td></tr>"
                   for n, k, s, a in c["lt"])
    rc = g("refund") or g("credit")
    det = [("Face value", f"{c['fv']} per share"),
           ("Issue type", f"Book-built, {c['kind'].lower()}"),
           ("Fresh issue", f"{inr(g('fresh_shares'))} shares · {cr(g('fresh_cr'))}" if g("fresh_shares") else cr(g("fresh_cr"))),
           ("Offer for sale", f"{inr(g('ofs_shares'))} shares · {cr(g('ofs_cr'))}" if g("ofs_shares") else cr(g("ofs_cr"))),
           ("Reservation", g("reservation")),
           ("Promoters", g("promoters")),
           ("Selling shareholders", g("sellers")),
           ("Lead managers", g("brlm")),
           ("Registrar", g("registrar")),
           ("Refund / credit", d_long(rc) if rc else None)]
    dhtml = "".join(f"<tr><td class='k'>{E(a)}</td><td>{E(str(b))}</td></tr>" for a, b in det if b)

    basis = data.get("basis_line", "")
    foot = lambda n: f"<div class='pf'><span>Ajmera X-Change · IPO Note · {E(c['name'])}</span><span>{n} / 3</span></div>"  # noqa: E731

    css = """
    body { font-size: 12.5px; }
    .page { width: 794px; height: 1123px; position: relative; overflow: hidden; page-break-after: always; padding: 56px 56px 0; }
    .page.inner { background: #081828; }
    .page.canvas { background: url('""" + make_bg(794, 1123, 2) + """') no-repeat; background-size: 100% 100%; }
    .logo { width: 172px; margin-left: -8px; }
    .qrbox { position: absolute; right: 56px; top: 52px; width: 120px; }
    .qrtile { width: 120px; height: 120px; padding: 10px; border-radius: 12px; }
    .cta { font-size: 9.5px; margin-top: 10px; text-align: center; }
    .url { font-size: 8.5px; margin-top: 3px; text-align: right; white-space: nowrap; }
    .eyebrow { font-size: 10.5px; letter-spacing: .3em; }
    .cv-eyebrow { margin-top: 30px; }
    .co { font-size: 46px; font-weight: 700; line-height: 1.02; letter-spacing: -.02em; margin-top: 14px; width: 560px; }
    .tag { font-size: 15px; color: #c9cede; line-height: 1.5; margin-top: 16px; width: 560px; }
    .pb { font-size: 10.5px; letter-spacing: .26em; margin-top: 30px; }
    .price { margin-top: 4px; }
    .price b { font-family: 'Inter Display'; font-size: 52px; font-weight: 700; color: #D2CDE7; letter-spacing: -.02em; }
    .price span { font-size: 15px; color: #A79ECD; margin-left: 8px; }
    .tiles { display: flex; flex-wrap: wrap; margin-top: 20px; border-top: 1px solid rgba(210,205,231,.14); padding-top: 18px; }
    .tile { width: 25%; border-left: 2px solid #7E71B1; padding: 2px 10px 18px 14px; }
    .tile .label { font-size: 9px; letter-spacing: .22em; }
    .tile .v { font-family: 'Inter Display'; font-size: 22px; font-weight: 700; margin-top: 8px; }
    .tile .s { font-size: 10.5px; color: #A79ECD; margin-top: 4px; }
    .glance { margin-top: 18px; border-left: 3px solid #1BA6C9; padding: 4px 0 4px 18px; }
    .glance .eyebrow { margin-bottom: 10px; }
    .gl { display: flex; justify-content: space-between; padding: 7px 0; border-bottom: 1px solid rgba(210,205,231,.10); font-size: 12.5px; }
    .gl span { color: #93a0b5; } .gl b { font-weight: 600; text-align: right; max-width: 60%; }
    .cvnote { position: absolute; left: 56px; right: 56px; bottom: 44px; border-top: 1px solid rgba(210,205,231,.14); padding-top: 12px; font-size: 10px; color: #93a0b5; line-height: 1.55; }
    h2 { font-family: 'Inter Display'; font-size: 20px; font-weight: 700; margin: 6px 0 10px; }
    .sec { margin-bottom: 16px; }
    .sec .eyebrow { font-size: 9.5px; }
    p { color: #c9cede; line-height: 1.55; margin-bottom: 7px; }
    ul { list-style: none; }
    li { color: #c9cede; line-height: 1.45; padding: 2px 0 2px 18px; position: relative; }
    li:before { content: '–'; color: #7E71B1; position: absolute; left: 0; }
    table { width: 100%; border-collapse: collapse; margin-top: 4px; }
    th { font-size: 9px; letter-spacing: .2em; color: #93a0b5; font-weight: 500; text-align: right; padding: 7px 8px; border-bottom: 1px solid rgba(210,205,231,.22); text-transform: uppercase; }
    th.l { text-align: left; }
    td { padding: 6px 8px; text-align: right; border-bottom: 1px solid rgba(210,205,231,.10); color: #eef0f7; }
    td.l { text-align: left; color: #c9cede; }
    td.k { text-align: left; color: #93a0b5; width: 34%; vertical-align: top; }
    .fn { font-size: 10px; color: #93a0b5; margin-top: 6px; line-height: 1.5; }
    .two { display: flex; justify-content: space-between; }
    .two > div { width: 48%; }
    .det td { text-align: left; font-size: 11.5px; vertical-align: top; }
    .disc { border-left: 3px solid #E5A93A; padding-left: 14px; font-weight: 600; font-size: 13px; line-height: 1.5; margin: 8px 0 10px; }
    .dsm { font-size: 10px; color: #93a0b5; line-height: 1.6; margin-bottom: 6px; }
    .pf { position: absolute; left: 56px; right: 56px; bottom: 28px; display: flex; justify-content: space-between; font-size: 9.5px; color: #93a0b5; }
    """
    p1 = f"""
    <div class="page canvas">
      <div class="ring" style="width:620px;height:620px;right:-230px;top:-170px"></div>
      <img class="logo" src="{LOGO}">
      <div class="qrbox"><div class="qrtile">{c['qr']}</div><div class="cta">Scan to apply</div><div class="url">{APPLY_URL_SHORT}</div></div>
      <div class="eyebrow cv-eyebrow">IPO note · Facts from the offer document · {as_of.day} {as_of:%B %Y}</div>
      <div class="co display">{E(c['full'])}</div>
      <div class="tag">{E(data['tagline'])}</div>
      <div class="label pb">Price band</div>
      <div class="price"><b>{c['band']}</b><span>per share</span></div>
      <div class="tiles">{tiles}</div>
      <div class="glance"><div class="eyebrow">At a glance</div>{glance_html}</div>
      <div class="cvnote">{E(basis)} This note sets out facts only. It gives no view on whether to invest. Read the risks and the disclaimer on page 3 before investing.</div>
    </div>"""
    p2 = f"""
    <div class="page inner">
      <div class="sec"><div class="eyebrow">Business</div><h2>{E(biz['headline'])}</h2>{paras}<ul>{facts}</ul></div>
      <div class="sec"><div class="eyebrow">Financials</div><h2>Key numbers ({E(fin['basis'])})</h2>
        <table><tr><th class="l">Metric</th>{fh}</tr>{fr}</table>
        <div class="fn">{E(fin.get('footnote', ''))}</div></div>
      <div class="two">
        <div class="sec"><div class="eyebrow">Valuation</div><h2>At the upper band</h2>
          <table>{vhtml}</table><div class="fn">{E(val_.get('peers_note', ''))}</div></div>
        <div class="sec"><div class="eyebrow">Use of money</div><h2>Objects of the fresh issue</h2>
          <table><tr><th class="l">Purpose</th><th>₹ cr</th></tr>{orows}</table>
          <div class="fn">{E(obj.get('note', ''))}</div></div>
      </div>
      {foot(2)}
    </div>"""
    p3 = f"""
    <div class="page inner">
      <div class="two">
        <div class="sec"><div class="eyebrow">Strengths</div><h2>As the company states them</h2><ul>{strengths}</ul></div>
        <div class="sec"><div class="eyebrow">Risks</div><h2>Key risks in the offer document</h2><ul>{risks}</ul></div>
      </div>
      <div class="two">
        <div class="sec"><div class="eyebrow">Application</div><h2>Lot sizes at ₹{inr(hi)}</h2>
          <table><tr><th class="l">Category</th><th>Lots</th><th>Shares</th><th>Amount</th></tr>{lots}</table></div>
        <div class="sec"><div class="eyebrow">Issue</div><h2>Issue details</h2><table class="det">{dhtml}</table></div>
      </div>
      <div class="sec"><div class="eyebrow" style="color:#E5A93A">Disclaimer</div>
        <div class="disc">{RISK_LINE}</div>
        <div class="dsm">{ENTITY_LINE}.</div>
        <div class="dsm">This note summarises information from the company's offer document and public issue information as on {as_of.day} {as_of:%B %Y}. It is for information only. It is not investment advice, does not rate the issue, and is not a research report under the SEBI (Research Analysts) Regulations, 2014. Figures taken from a draft offer document can change in the red herring prospectus, which is the document to rely on. Dates after the issue closes are tentative and are set by the exchanges. Please read the red herring prospectus, especially its risk factors, and decide with your own advisers whether an investment suits you.</div>
        <div class="dsm">Apply online: {APPLY_URL_SHORT}</div>
      </div>
      {foot(3)}
    </div>"""
    return head(css, "A4", "") .replace("size: A4 ;", "size: A4;") + p1 + p2 + p3 + "</body></html>"


def whatsapp(c):
    """Same shape as the approved Carlsberg WhatsApp v3 message."""
    g = c["g"]
    return "\n".join([
        f"*{c['name']} IPO* opens {d_dow(g('open'))}",
        "",
        f"*{c['band']}* per share · min. *{c['min_inv']}* ({c['lot']} shares)",
        f"Open *{d_short(g('open'))}* · Close *{d_short(g('close'))}* · Listing *{d_short(g('listing'))}* on {c['ex']}",
        f"Face value {c['fv']} · Book-built · {c['kind']}",
        "",
        "IPO note attached. Apply online:",
        APPLY_URL,
        "or through your relationship manager.",
        "",
        f"_Disclaimer: {RISK_LINE}_",
        f"_{ENTITY_LINE} · Full disclaimer in the IPO note._",
    ]) + "\n"


def to_pdf(html_str, out_pdf):
    from weasyprint import HTML
    HTML(string=html_str, base_url=str(TPL) + "/").write_pdf(str(out_pdf))


def pdf_to_png(pdf, png):
    import pymupdf
    doc = pymupdf.open(str(pdf))
    doc[0].get_pixmap(dpi=96).save(str(png))
    n = len(doc)
    doc.close()
    return n


def qr_decodes(png):
    import cv2
    img = cv2.imread(str(png))
    det = cv2.QRCodeDetector()
    txt, pts, _ = det.detectAndDecode(img)
    if not txt:
        # retry on an enlarged crop of the top-right quarter
        h, w = img.shape[:2]
        crop = cv2.resize(img[: h // 2, w // 2:], None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        txt, _, _ = det.detectAndDecode(crop)
    return txt


def own_text(data):
    parts = [data.get("tagline", ""), data.get("basis_line", "")]
    parts += data["business"]["paragraphs"] + data["business"]["facts"]
    parts += data["strengths"] + data["risks"]
    parts += [data["valuation"].get("peers_note", ""), data["financials"].get("footnote", "")]
    parts += [o["item"] for o in data["objects"]["rows"]]
    return "\n".join(parts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("data")
    ap.add_argument("--version", type=int, required=True)
    ap.add_argument("--date", default=dt.date.today().isoformat())
    a = ap.parse_args()
    data = load(a.data)
    chk = subprocess.run([sys.executable, str(Path(__file__).parent / "check_ipo.py"), a.data],
                         capture_output=True, text=True)
    print(chk.stdout.strip())
    if chk.returncode != 0:
        print("Not rendering: the IPO is blocked (see blockers above).")
        sys.exit(2)
    c = ctx(data, a.date)
    v = a.version
    out = ROOT / "out" / data["slug"] / f"v{v}"
    if out.exists():
        print(f"{out} already exists; pick the next version number.")
        sys.exit(1)
    out.mkdir(parents=True)
    nm = c["name"]
    files = {"post": out / f"{nm} IPO Post 1080x1080 v{v}.png",
             "story": out / f"{nm} IPO Story 1080x1920 v{v}.png",
             "note": out / f"{nm} IPO Note v{v}.pdf",
             "whatsapp": out / f"{nm} IPO WhatsApp Message v{v}.txt"}
    tmp = out / ".build"
    tmp.mkdir()
    for kind, fn in (("post", post_html), ("story", story_html)):
        pdf = tmp / f"{kind}.pdf"
        to_pdf(fn(c), pdf)
        pdf_to_png(pdf, files[kind])
    to_pdf(note_html(data, c), files["note"])
    files["whatsapp"].write_text(whatsapp(c), encoding="utf-8")

    # QA
    import pymupdf
    doc = pymupdf.open(str(files["note"]))
    pages = len(doc)
    note_txt = "\n".join(p.get_text() for p in doc)
    overflow = []
    for i, pg in enumerate(doc):
        limit = pg.rect.height - 28  # keep text off the bottom edge
        blocks = [b for b in pg.get_text("blocks") if b[4].strip()]
        foot_top = min((b[1] for b in blocks if "IPO Note ·" in b[4]), default=pg.rect.height)
        for b in blocks:
            if "IPO Note ·" in b[4] or b[4].strip() in (f"{i + 1} / 3",):
                continue
            if b[3] > min(limit, foot_top - 4):
                overflow.append(f"page {i + 1}: {b[4].strip()[:40]}")
    doc.close()
    for p in tmp.iterdir():
        p.unlink()
    tmp.rmdir()
    hits = sorted({m.group(0) for pat in BANNED for m in re.finditer(pat, own_text(data), re.I)})
    links = set(re.findall(r"(?:https?://|www\.)\S+|\b[\w-]+\.(?:com|in|co\.in|org|net)\S*", note_txt + files["whatsapp"].read_text()))
    stray = sorted(x for x in links if "ajmeraxchange.co.in" not in x)
    qa = {"post_qr": qr_decodes(files["post"]), "story_qr": qr_decodes(files["story"]),
          "note_pages": pages, "banned_words": hits, "stray_links": stray,
          "placeholders": "[●]" in note_txt or "None" in note_txt, "overflow": overflow}
    qa["pass"] = (qa["post_qr"] == APPLY_URL and qa["story_qr"] == APPLY_URL and pages == 3
                  and not hits and not stray and not qa["placeholders"] and not overflow)
    (out / "qa.json").write_text(json.dumps(qa, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(qa, ensure_ascii=False))
    for f in files.values():
        print(f)
    sys.exit(0 if qa["pass"] else 3)


if __name__ == "__main__":
    main()
