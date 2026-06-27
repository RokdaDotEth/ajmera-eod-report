"""
Ajmera x-change  ·  EOD Market Report Generator  v1.2
======================================================
Usage:
    python3 generate_report.py                    # reads ajmera_eod_data.xlsx in same folder
    python3 generate_report.py path/to/data.xlsx  # custom Excel file

Outputs (same folder as this script):
    ajmera_eod_report_DDMMMYYYY.html
    ajmera_eod_report_DDMMMYYYY.pdf

v1.2  — Original premium HTML design restored; Excel datetime auto-converted;
         Windows-safe filename sanitisation.
"""

import sys, os, re, json, pdfkit
from openpyxl import load_workbook

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# ── tiny formatters ───────────────────────────────────────────────────────────

def pct(v, parens=False):
    if v is None: return "—"
    sign = "+" if v >= 0 else ""
    s = f"{sign}{float(v)*100:.2f}%"
    return f"({s})" if parens else s

def num(v, dp=2):
    if v is None: return "—"
    return f"{float(v):,.{dp}f}"

def num0(v):
    if v is None: return "—"
    return f"{int(round(float(v))):,}"

def signed(v, dp=2):
    if v is None: return "—"
    sign = "+" if float(v) >= 0 else ""
    return f"{sign}{float(v):,.{dp}f}"

def arrow(v):
    if v is None: return ""
    return "▲" if float(v) >= 0 else "▼"

def pos_neg(v):
    if v is None: return "neutral"
    return "pos" if float(v) >= 0 else "neg"

def signed_pts(v, dp=2):
    """Format an absolute point change with sign, or empty string if None."""
    if v is None: return ""
    sign = "+" if float(v) >= 0 else ""
    return f"{sign}{float(v):,.{dp}f}"

def range_pct(close, support, resistance):
    try:
        c, s, r = float(close), float(support), float(resistance)
        span = r - s
        if span <= 0: return 50.0
        return max(2.0, min(98.0, (c - s) / span * 100))
    except:
        return 50.0

def pcr_pos(pcr):
    # maps PCR 0.5→1.5 to 0%→100%
    try:
        return max(2.0, min(98.0, (float(pcr) - 0.5) / 1.0 * 100))
    except:
        return 50.0

def pcr_signal(pcr):
    if pcr is None: return ("NEUTRAL", "var(--amber)")
    p = float(pcr)
    if p >= 1.15: return ("BULLISH ↑", "var(--green)")
    if p >= 0.95: return ("NEUTRAL ↑", "var(--green)")
    if p >= 0.80: return ("CAUTIOUS", "var(--amber)")
    return ("BEARISH ↓", "var(--red)")

# ── Excel loader ──────────────────────────────────────────────────────────────

def load_data(xlsx_path):
    wb = load_workbook(xlsx_path, data_only=True)
    ws = wb["EOD Data"]
    g  = lambda r, c: ws.cell(row=r, column=c).value

    d = {}

    # 1. Report info — auto-convert Excel datetime objects
    raw_date = g(5, 2)
    if hasattr(raw_date, "strftime"):
        d["date"] = raw_date.strftime("%d %b %Y")
    else:
        d["date"] = str(raw_date).strip() if raw_date else "—"
    d["title"] = g(5, 5) or "End of Day Market Report"

    # 2. Index data
    d["indices"] = {
        "nifty":     {"name":"Nifty 50",   "open":g(9,2),  "high":g(9,3),  "low":g(9,4),  "close":g(9,5),  "change":g(9,6),  "chg_pct":g(9,7)},
        "sensex":    {"name":"Sensex",     "open":g(10,2), "high":g(10,3), "low":g(10,4), "close":g(10,5), "change":g(10,6), "chg_pct":g(10,7)},
        "banknifty": {"name":"Bank Nifty", "open":g(11,2), "high":g(11,3), "low":g(11,4), "close":g(11,5), "change":g(11,6), "chg_pct":g(11,7)},
    }

    # 3. Breadth & VIX
    raw_adv = g(15, 5) or 0
    d["vix"]       = g(15, 2)
    d["vix_chg"]   = g(15, 3)
    d["vix_pct"]   = (g(15, 4) or 0) / 100
    d["advances"]  = int(round(raw_adv * 100)) if raw_adv and raw_adv < 100 else int(raw_adv or 0)
    d["declines"]  = int(g(15, 6) or 0)
    d["unchanged"] = int(g(15, 7) or 0)
    d["breadth"]   = g(15, 8)

    # 4. Turnover & PE
    d["bse_turnover"] = g(19, 2)
    d["bse_chg"]      = g(19, 3)
    d["nse_turnover"] = g(19, 4)
    d["nse_chg"]      = g(19, 5)
    d["nifty_pe"]     = g(19, 6)
    d["sensex_pe"]    = g(19, 7)

    # 5. Technical levels
    d["tech"] = {
        "nifty":     {"support":g(23,2),"resistance":g(23,3),"sma30":g(23,4),"sma200":g(23,5),"signal":g(23,6)},
        "banknifty": {"support":g(24,2),"resistance":g(24,3),"sma30":g(24,4),"sma200":g(24,5),"signal":g(24,6)},
    }

    # 6. Sectors (stored as fractions; point change in col 3 left / col 6 right)
    sectors = []
    for r in range(28, 34):
        n1, v1, p1 = g(r, 1), g(r, 2), g(r, 3)
        n2, v2, p2 = g(r, 4), g(r, 5), g(r, 6)
        if n1: sectors.append({"name": str(n1), "pct": round(float(v1 or 0)*100, 2), "pts": float(p1) if p1 is not None else None})
        if n2: sectors.append({"name": str(n2), "pct": round(float(v2 or 0)*100, 2), "pts": float(p2) if p2 is not None else None})
    d["sectors"] = sorted(sectors, key=lambda x: x["pct"], reverse=True)

    # 7. Gainers
    d["gainers"] = [{"name": str(g(r,2)), "pct": round(float(g(r,4) or 0)*100, 2)}
                    for r in range(37, 42) if g(r, 2)]

    # 8. Losers
    d["losers"]  = [{"name": str(g(r,2)), "pct": round(float(g(r,4) or 0)*100, 2)}
                    for r in range(45, 50) if g(r, 2)]

    # 9. Contributors
    d["pos_contribs"] = [{"name": str(g(r,1)), "pts": float(g(r,2) or 0)} for r in range(53,58) if g(r,1)]
    d["neg_contribs"] = [{"name": str(g(r,4)), "pts": float(g(r,5) or 0)} for r in range(53,58) if g(r,4)]

    # 10. FII / DII
    d["fiidii"] = {
        "fii": {"mtd": g(61,2), "ytd": g(61,3), "cum": g(61,4)},
        "dii": {"mtd": g(62,2), "ytd": g(62,3), "cum": g(62,4)},
    }

    # 11. Global Markets (price change points in col 4)
    d["globals"] = [{"name": str(g(r,1)), "price": float(g(r,2) or 0), "chg": round(float(g(r,3) or 0)*100, 2),
                     "pts": float(g(r,4)) if g(r,4) is not None else None}
                    for r in range(66, 71) if g(r,1)]

    # 12. F&O
    d["fo"] = {
        "nifty":     {"ce_oi": g(74,2), "pe_oi": g(74,3), "pcr": g(74,4)},
        "banknifty": {"ce_oi": g(75,2), "pe_oi": g(75,3), "pcr": g(75,4)},
    }

    # 13. Most active (multiplier col 4, traded qty in lakhs col 5)
    d["actives"] = [{"name": str(g(r,2)), "mult": float(g(r,4) or 0),
                     "qty": float(g(r,5)) if g(r,5) is not None else None}
                    for r in range(79,84) if g(r,2)]

    # 14. Commodities (point change in col 5)
    d["comms"] = [{"name": str(g(r,1)), "price": g(r,2), "unit": str(g(r,3) or ""), "chg": round(float(g(r,4) or 0)*100, 2),
                   "pts": float(g(r,5)) if g(r,5) is not None else None}
                  for r in range(87, 96) if g(r,1)]

    return d

# ── logo ──────────────────────────────────────────────────────────────────────

def get_logo_uri():
    for fname in ("logo_uri.txt", "logo_small_b64.txt"):
        p = os.path.join(SCRIPT_DIR, fname)
        if os.path.exists(p):
            with open(p) as f:
                raw = f.read().strip()
            if raw.startswith("data:"):
                return raw
            return f"data:image/jpeg;base64,{raw}"
    return ""

# ── HTML builder (original premium design) ───────────────────────────────────

def build_html(d, logo_uri=""):
    ni  = d["indices"]["nifty"]
    se  = d["indices"]["sensex"]
    bn  = d["indices"]["banknifty"]
    fii = d["fiidii"]["fii"]
    dii = d["fiidii"]["dii"]
    nt  = d["tech"]["nifty"]
    bnt = d["tech"]["banknifty"]
    fo_n  = d["fo"]["nifty"]
    fo_bn = d["fo"]["banknifty"]

    # KPI helpers
    adv   = d["advances"]
    dec   = d["declines"]
    total = adv + dec
    ratio = f"{adv/dec:.2f}:1" if dec else "—"
    brd   = float(d["breadth"] or 0)
    brd_pct = brd * 100 if brd < 1 else brd

    # Breadth sentiment
    adv_sentiment = "BULLISH" if adv > dec else ("BEARISH" if dec > adv else "NEUTRAL")
    adv_badge_cls = "pos" if adv > dec else ("neg" if dec > adv else "warm")

    # Turnover PE sentiment
    def pe_sentiment(pe):
        if pe is None: return ("—", "warm")
        p = float(pe)
        if p < 18:   return ("Undervalued", "pos")
        if p <= 22:  return ("Fairly Valued", "warm")
        return ("Overvalued", "neg")
    nifty_pe_label, nifty_pe_cls   = pe_sentiment(d["nifty_pe"])
    sensex_pe_label, sensex_pe_cls = pe_sentiment(d["sensex_pe"])

    # Technical signal class
    def signal_cls(signal_text):
        if signal_text and "below" in str(signal_text).lower(): return "below"
        return "above"

    # FII/DII flow bars (relative widths)
    fii_mtd = float(fii["mtd"] or 0)
    dii_mtd = float(dii["mtd"] or 0)
    flow_max = max(abs(fii_mtd), abs(dii_mtd), 1)
    fii_bar_w = abs(fii_mtd) / flow_max * 80
    dii_bar_w = abs(dii_mtd) / flow_max * 80
    fii_sent  = "NET SELLER" if fii_mtd < 0 else "NET BUYER"
    dii_sent  = "NET BUYER"  if dii_mtd > 0 else "NET SELLER"
    fii_cls   = "bear" if fii_mtd < 0 else "bull"
    dii_cls   = "bull" if dii_mtd > 0 else "bear"

    # FII track bar inside the card
    fii_card_bar_w = min(abs(fii_mtd) / max(abs(fii_mtd), abs(dii_mtd), 1) * 80, 90)
    dii_card_bar_w = min(abs(dii_mtd) / max(abs(fii_mtd), abs(dii_mtd), 1) * 80, 90)

    # Global flags
    flag_map = {"GIFT":"🇮🇳","NIKKEI":"🇯🇵","FTSE":"🇬🇧","DOW":"🇺🇸","NASDAQ":"🇺🇸",
                "DXY":"💵","DAX":"🇩🇪","HANG":"🇭🇰","S&P":"🇺🇸","CAC":"🇫🇷","KOSPI":"🇰🇷"}
    def get_flag(name):
        n = name.upper()
        for k, f in flag_map.items():
            if k in n: return f
        return "🌐"

    global_rows = ""
    for gm in d["globals"]:
        cls = pos_neg(gm["chg"])
        arr = arrow(gm["chg"])
        pts_txt = f"{signed_pts(gm.get('pts'))}  " if gm.get('pts') is not None else ""
        global_rows += f"""      <div class="g-row"><span class="g-flag">{get_flag(gm['name'])}</span><span class="g-name">{gm['name']}</span><span class="g-price">{num(gm['price'])}</span><span class="g-chg {cls}">{arr} {pts_txt}{'+' if gm['chg']>=0 else ''}{gm['chg']:.2f}%</span><div class="g-bullet {cls}"></div></div>\n"""

    # Commodity icons
    comm_icons = {"Gold":"🥇","Silver":"🥈","Copper":"🔩","WTI":"🛢","Crude":"🛢",
                  "Natural":"⚡","Gas":"⚡","USD":"💵","G-Sec":"🏛","Gsec":"🏛",
                  "Bitcoin":"₿","Baltic":"🚢"}
    def get_comm_icon(name):
        for k, ic in comm_icons.items():
            if k.lower() in name.lower(): return ic
        return "📊"

    def fmt_comm_price(name, price, unit):
        if price is None: return "—"
        p = float(price)
        if "%" in unit: return f"{p:.2f}%"
        if p > 10000: return f"₹{p:,.0f}"
        if p > 1000:  return f"₹{p:,.0f}"
        return f"{p:,.2f}"

    comm_items = ""
    for c in d["comms"]:
        cls = pos_neg(c["chg"])
        arr = arrow(c["chg"])
        pts_line = f"""<div class="comm-pts {cls}">{signed_pts(c.get('pts'))}</div>""" if c.get('pts') is not None else ""
        comm_items += f"""    <div class="comm-item"><div class="comm-icon">{get_comm_icon(c['name'])}</div><div class="comm-name">{c['name'][:10]}</div><div class="comm-val">{fmt_comm_price(c['name'], c['price'], c['unit'])}</div><div class="comm-chg {cls}">{arr} {'+' if c['chg']>=0 else ''}{c['chg']:.2f}%</div>{pts_line}</div>\n"""

    # PCR signals
    pcr_n_sig,  pcr_n_col  = pcr_signal(fo_n.get("pcr"))
    pcr_bn_sig, pcr_bn_col = pcr_signal(fo_bn.get("pcr"))

    # AI prompt (dynamic, based on actual data)
    top_gainer = d["gainers"][0]["name"]  if d["gainers"] else "—"
    top_gainer_pct = d["gainers"][0]["pct"] if d["gainers"] else 0
    top_sector = d["sectors"][0]["name"]  if d["sectors"] else "—"
    top_sector_pct = d["sectors"][0]["pct"] if d["sectors"] else 0

    ai_prompt = (
        f"You are a sharp Indian financial market analyst writing for an institutional EOD report. "
        f"Today ({d['date']}) EOD data: "
        f"Nifty {signed(ni['change'])} ({pct(ni['chg_pct'])}) at {num(ni['close'])}; "
        f"Sensex {signed(se['change'])} at {num(se['close'])}; "
        f"VIX {num(d['vix'])} ({signed(d['vix_chg'])}); "
        f"Top sector: {top_sector} {'+' if top_sector_pct>=0 else ''}{top_sector_pct:.2f}%; "
        f"Top gainer: {top_gainer} +{top_gainer_pct:.2f}%; "
        f"FII daily net {signed(fii['mtd'])} Cr; DII daily net {signed(dii['mtd'])} Cr; "
        f"Breadth {brd_pct:.1f}%. "
        f"Write EXACTLY ONE crisp insightful sentence (max 30 words) capturing today's dominant theme. "
        f"Be specific. No preamble, no quotes, no hashtags. Start directly."
    ).replace("'", "\\'").replace('"', '\\"')

    fallback_text = (
        f"{top_sector} led today's session with {'+' if top_sector_pct>=0 else ''}{top_sector_pct:.1f}% as "
        f"Nifty {arrow(ni['change'])} {signed(ni['change'])} pts; "
        f"breadth at {brd_pct:.1f}% with DII absorbing FII selling pressure."
    )

    logo_img = f'<img src="{logo_uri}" alt="Ajmera x-change" style="height:72px;width:auto;object-fit:contain;">' if logo_uri else ""

    # JSON-serialise JS data arrays (browser still re-renders these for the live view)
    sectors_js  = json.dumps(d["sectors"])
    gainers_js  = json.dumps(d["gainers"])
    losers_js   = json.dumps(d["losers"])
    pos_c_js    = json.dumps(d["pos_contribs"])
    neg_c_js    = json.dumps(d["neg_contribs"])
    actives_js  = json.dumps(d["actives"])

    # ── Server-side pre-render (so the PDF, which has no JS, shows identical content) ──
    sec_max = max((abs(s["pct"]) for s in d["sectors"]), default=0.01)
    sectors_html = ""
    for s in d["sectors"]:
        p = s["pct"] >= 0
        cls = "pos" if p else "neg"
        w = abs(s["pct"]) / sec_max * 100
        arr = "▲" if p else "▼"
        pts_txt = signed_pts(s.get("pts")) if s.get("pts") is not None else ""
        sectors_html += (
            f'<div class="sec-row">'
            f'<div class="sec-name">{s["name"]}</div>'
            f'<div class="sec-track"><div class="sec-bar {cls}" style="width:{w:.1f}%"></div></div>'
            f'<div class="sec-pts {cls}">{pts_txt}</div>'
            f'<div class="sec-pct {cls}">{arr} {"+" if p else ""}{s["pct"]:.2f}%</div>'
            f'</div>'
        )

    gainers_html = ""
    for i, gm in enumerate(d["gainers"], 1):
        gainers_html += (
            f'<div class="gl-row"><div class="gl-rank">{i}</div>'
            f'<div class="gl-name">{gm["name"]}</div>'
            f'<div class="gl-pct pos">+{gm["pct"]:.2f}%</div></div>'
        )
    losers_html = ""
    for i, lm in enumerate(d["losers"], 1):
        losers_html += (
            f'<div class="gl-row"><div class="gl-rank">{i}</div>'
            f'<div class="gl-name">{lm["name"]}</div>'
            f'<div class="gl-pct neg">{lm["pct"]:.2f}%</div></div>'
        )

    pos_max = max((abs(c["pts"]) for c in d["pos_contribs"]), default=0.01)
    neg_max = max((abs(c["pts"]) for c in d["neg_contribs"]), default=0.01)
    pos_contrib_html = ""
    for c in d["pos_contribs"]:
        w = abs(c["pts"]) / pos_max * 100
        pos_contrib_html += (
            f'<div class="c-row"><div class="c-name">{c["name"]}</div>'
            f'<div class="c-bar-wrap"><div class="c-bar pos" style="width:{w:.0f}%"></div></div>'
            f'<div class="c-pts pos">+{c["pts"]:.1f}</div></div>'
        )
    neg_contrib_html = ""
    for c in d["neg_contribs"]:
        w = abs(c["pts"]) / neg_max * 100
        neg_contrib_html += (
            f'<div class="c-row"><div class="c-name">{c["name"]}</div>'
            f'<div class="c-bar-wrap"><div class="c-bar neg" style="width:{w:.0f}%"></div></div>'
            f'<div class="c-pts neg">{c["pts"]:.1f}</div></div>'
        )

    active_html = ""
    for i, a in enumerate(d["actives"], 1):
        qty_txt = f'{a["qty"]:,.2f} L' if a.get("qty") is not None else ""
        active_html += (
            f'<div class="a-row"><div class="a-rank">{i}</div>'
            f'<div class="a-name">{a["name"]}</div>'
            f'<div class="a-qty">{qty_txt}</div>'
            f'<div class="a-mult">{a["mult"]:.2f}x</div></div>'
        )

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Ajmera x-change | {d['title']} · {d['date']}</title>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700;800&family=Space+Grotesk:wght@500;600;700&display=swap" rel="stylesheet">
<style>
:root {{
  --bg: #060D1A; --bg2: #091422; --card: #0E1B2D; --card2: #132336;
  --border: rgba(88,130,180,0.10); --border2: rgba(88,130,180,0.18);
  --purple: #9B7EF5; --purple-soft: #B59EFF; --purple-dim: rgba(155,126,245,0.13);
  --teal: #18D8EA; --teal-dim: rgba(24,216,234,0.11);
  --green: #34D399; --green-dim: rgba(52,211,153,0.12);
  --red: #F87171; --red-dim: rgba(248,113,113,0.12);
  --amber: #FBBF24; --amber-dim: rgba(251,191,36,0.12);
  --t1: #E8F0FF; --t2: #7A90B4; --t3: #3A4E6A;
  --ff: 'Inter', system-ui, sans-serif; --fd: 'Space Grotesk', system-ui, sans-serif;
  --r: 8px; --r2: 12px;
}}
*{{margin:0;padding:0;box-sizing:border-box;}}
body{{font-family:var(--ff);background:var(--bg);color:var(--t1);font-size:12.5px;-webkit-font-smoothing:antialiased;}}
.page{{max-width:1160px;margin:0 auto;padding:14px 16px 24px;}}
/* HEADER */
.hdr{{background:linear-gradient(135deg,#0B1928 0%,#0F2342 50%,#0B1E35 100%);border:1px solid var(--border2);border-radius:var(--r2);padding:16px 24px;margin-bottom:10px;display:flex;align-items:center;justify-content:space-between;position:relative;overflow:hidden;}}
.hdr::before{{content:'';position:absolute;top:0;left:0;right:0;height:2.5px;background:linear-gradient(90deg,var(--purple),var(--teal));}}
.hdr-logo{{display:flex;align-items:center;gap:12px;}}
.hdr-brand{{font-family:var(--fd);font-size:15px;font-weight:700;color:var(--t1);line-height:1.2;}}
.hdr-tagline{{font-size:10px;color:var(--t2);letter-spacing:0.04em;margin-top:1px;}}
.hdr-hashtag{{display:inline-flex;align-items:center;background:var(--purple-dim);border:1px solid rgba(155,126,245,0.22);color:var(--purple);padding:2px 8px;border-radius:20px;font-size:9.5px;font-weight:700;margin-top:5px;letter-spacing:0.06em;}}
.hdr-center{{text-align:center;flex:1;padding:0 20px;}}
.hdr-title{{font-family:var(--fd);font-size:17px;font-weight:700;letter-spacing:0.04em;color:var(--t1);text-transform:uppercase;}}
.hdr-date{{font-size:11px;color:var(--t2);margin-top:3px;letter-spacing:0.06em;}}
.hdr-services{{font-size:9.5px;color:var(--t3);margin-top:3px;}}
.hdr-contact{{text-align:right;font-size:11px;color:var(--t2);line-height:1.8;}}
.hdr-contact .ph{{color:var(--t1);font-weight:600;font-size:12px;}}
.hdr-contact a{{color:var(--teal);text-decoration:none;}}
/* KPI */
.kpi-grid{{display:grid;grid-template-columns:repeat(6,1fr);gap:8px;margin-bottom:9px;}}
.kpi{{background:var(--card);border:1px solid var(--border);border-radius:var(--r);padding:11px 13px;position:relative;overflow:hidden;}}
.kpi::before{{content:'';position:absolute;top:0;left:0;right:0;height:2px;}}
.kpi.pos::before{{background:var(--green);}} .kpi.neg::before{{background:var(--red);}} .kpi.neutral::before{{background:linear-gradient(90deg,var(--purple),var(--teal));}}
.kpi-lbl{{font-size:9px;font-weight:700;letter-spacing:0.10em;text-transform:uppercase;color:var(--t3);margin-bottom:4px;}}
.kpi-val{{font-family:var(--fd);font-size:18px;font-weight:700;color:var(--t1);font-variant-numeric:tabular-nums;line-height:1;margin-bottom:5px;white-space:nowrap;}}
.kpi-sub{{font-size:11px;font-weight:500;display:flex;align-items:center;gap:5px;}}
.kpi-sub.pos{{color:var(--green);}} .kpi-sub.neg{{color:var(--red);}} .kpi-sub.neutral{{color:var(--t2);}}
.kpi-badge{{font-size:9.5px;padding:1px 6px;border-radius:3px;font-weight:700;}}
.kpi-badge.pos{{background:var(--green-dim);color:var(--green);}} .kpi-badge.neg{{background:var(--red-dim);color:var(--red);}} .kpi-badge.warm{{background:var(--amber-dim);color:var(--amber);}}
/* PULSE */
.pulse{{background:linear-gradient(135deg,#0F2342,#162A50);border:1px solid rgba(155,126,245,0.22);border-radius:var(--r2);padding:13px 18px;margin-bottom:9px;display:flex;align-items:flex-start;gap:13px;position:relative;}}
.pulse::before{{content:'';position:absolute;left:0;top:0;bottom:0;width:3px;background:linear-gradient(180deg,var(--purple),var(--teal));border-radius:3px 0 0 3px;}}
.pulse-icon{{width:30px;height:30px;background:var(--purple-dim);border:1px solid rgba(155,126,245,0.3);border-radius:7px;display:flex;align-items:center;justify-content:center;font-size:13px;flex-shrink:0;margin-top:2px;}}
.pulse-body{{flex:1;}}
.pulse-title{{font-size:9.5px;font-weight:700;letter-spacing:0.12em;text-transform:uppercase;color:var(--purple);margin-bottom:5px;}}
.pulse-ai-tag{{display:inline-block;background:var(--teal-dim);border:1px solid rgba(24,216,234,0.2);color:var(--teal);padding:1px 7px;border-radius:20px;font-size:9px;font-weight:700;margin-left:8px;letter-spacing:0.06em;vertical-align:middle;}}
#pulse-text{{font-size:13px;font-weight:400;color:var(--t1);line-height:1.58;}}
.loading-dots{{display:flex;gap:4px;align-items:center;color:var(--t2);font-size:11.5px;}}
.dot{{width:5px;height:5px;background:var(--purple);border-radius:50%;animation:pulse-anim 1.4s ease-in-out infinite;}}
.dot:nth-child(2){{animation-delay:0.2s;}} .dot:nth-child(3){{animation-delay:0.4s;}}
@keyframes pulse-anim{{0%,80%,100%{{opacity:0.3;transform:scale(1);}}40%{{opacity:1;transform:scale(1.35);}}}}
/* TURNOVER */
.turn-strip{{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin-bottom:9px;}}
.turn-item{{background:var(--card);border:1px solid var(--border);border-radius:var(--r);padding:8px 12px;display:flex;align-items:center;justify-content:space-between;}}
.turn-lbl{{font-size:9.5px;color:var(--t3);font-weight:500;margin-bottom:2px;}}
.turn-val{{font-size:12.5px;font-weight:700;color:var(--t1);font-variant-numeric:tabular-nums;}}
.turn-chg{{font-size:10.5px;font-weight:700;}}
.turn-chg.pos{{color:var(--green);}} .turn-chg.neg{{color:var(--red);}} .turn-chg.warm{{color:var(--amber);}}
/* LAYOUT */
.row{{display:grid;gap:9px;margin-bottom:9px;}}
.r3-2{{grid-template-columns:3fr 2fr;}} .r1-1{{grid-template-columns:1fr 1fr;}} .r6-4{{grid-template-columns:6fr 4fr;}}
.panel{{background:var(--card);border:1px solid var(--border);border-radius:var(--r);padding:13px;}}
.p-title{{font-family:var(--fd);font-size:10.5px;font-weight:700;letter-spacing:0.09em;text-transform:uppercase;color:var(--t2);margin-bottom:11px;display:flex;align-items:center;gap:7px;}}
.p-dot{{width:6px;height:6px;border-radius:50%;flex-shrink:0;}}
/* SECTORS */
.sec-list{{display:flex;flex-direction:column;gap:5px;}}
.sec-row{{display:grid;grid-template-columns:108px 1fr 62px 50px;align-items:center;gap:7px;}}
.sec-name{{color:var(--t2);font-size:10.5px;text-align:right;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}}
.sec-track{{height:7px;background:rgba(88,130,180,0.07);border-radius:4px;position:relative;}}
.sec-bar{{position:absolute;top:0;bottom:0;border-radius:4px;min-width:3px;}}
.sec-bar.pos{{left:0;background:linear-gradient(90deg,rgba(52,211,153,0.35),var(--green));}}
.sec-bar.neg{{right:0;background:linear-gradient(90deg,var(--red),rgba(248,113,113,0.4));}}
.sec-pts{{text-align:right;font-size:9.5px;font-weight:600;font-variant-numeric:tabular-nums;}}
.sec-pts.pos{{color:var(--green);}} .sec-pts.neg{{color:var(--red);}}
.sec-pct{{text-align:right;font-size:11px;font-weight:600;font-variant-numeric:tabular-nums;}}
.sec-pct.pos{{color:var(--green);}} .sec-pct.neg{{color:var(--red);}}
/* GAINERS/LOSERS */
.gl-hdr{{font-size:9.5px;font-weight:700;letter-spacing:0.09em;text-transform:uppercase;padding:3px 8px;border-radius:4px;display:inline-block;margin-bottom:6px;}}
.gl-hdr.pos{{background:var(--green-dim);color:var(--green);}} .gl-hdr.neg{{background:var(--red-dim);color:var(--red);}}
.gl-row{{display:flex;align-items:center;padding:5px 0;border-bottom:1px solid var(--border);gap:7px;}}
.gl-row:last-child{{border-bottom:none;}}
.gl-rank{{font-size:9.5px;color:var(--t3);width:14px;flex-shrink:0;}}
.gl-name{{flex:1;font-size:11.5px;font-weight:500;color:var(--t1);}}
.gl-pct{{font-size:11.5px;font-weight:700;padding:2px 7px;border-radius:4px;}}
.gl-pct.pos{{background:var(--green-dim);color:var(--green);}} .gl-pct.neg{{background:var(--red-dim);color:var(--red);}}
/* CONTRIBUTORS */
.contrib-split{{display:grid;grid-template-columns:1fr 1fr;gap:12px;}}
.contrib-hdr{{font-size:9.5px;font-weight:700;letter-spacing:0.09em;text-transform:uppercase;padding:2px 8px;border-radius:4px;display:inline-block;margin-bottom:7px;}}
.contrib-hdr.pos{{background:var(--green-dim);color:var(--green);}} .contrib-hdr.neg{{background:var(--red-dim);color:var(--red);}}
.c-row{{display:flex;align-items:center;padding:4px 0;border-bottom:1px solid var(--border);gap:7px;}}
.c-row:last-child{{border-bottom:none;}}
.c-name{{flex:1;font-size:11px;color:var(--t1);}}
.c-bar-wrap{{width:54px;height:4px;background:rgba(88,130,180,0.1);border-radius:2px;overflow:hidden;}}
.c-bar{{height:100%;border-radius:2px;}}
.c-bar.pos{{background:var(--green);}} .c-bar.neg{{background:var(--red);}}
.c-pts{{font-size:11px;font-weight:700;width:40px;text-align:right;font-variant-numeric:tabular-nums;}}
.c-pts.pos{{color:var(--green);}} .c-pts.neg{{color:var(--red);}}
/* FII/DII */
.fiidii-grid{{display:grid;grid-template-columns:1fr 1fr;gap:10px;}}
.fii-card{{background:var(--card2);border:1px solid var(--border);border-radius:var(--r);padding:11px;}}
.fii-head{{display:flex;align-items:center;justify-content:space-between;margin-bottom:9px;}}
.fii-name{{font-family:var(--fd);font-size:13px;font-weight:700;color:var(--t1);}}
.fii-sent{{font-size:9.5px;font-weight:700;padding:2px 8px;border-radius:20px;letter-spacing:0.04em;}}
.fii-sent.bear{{background:var(--red-dim);color:var(--red);}} .fii-sent.bull{{background:var(--green-dim);color:var(--green);}}
.fii-row{{display:flex;align-items:center;justify-content:space-between;padding:3px 0;}}
.fii-lbl{{font-size:9.5px;color:var(--t3);letter-spacing:0.04em;}}
.fii-val{{font-size:11px;font-weight:700;font-variant-numeric:tabular-nums;}}
.fii-val.neg{{color:var(--red);}} .fii-val.pos{{color:var(--green);}}
.fii-track{{height:5px;background:rgba(88,130,180,0.08);border-radius:3px;overflow:hidden;margin:5px 0;position:relative;}}
.fii-bar{{height:100%;border-radius:3px;}}
.fii-bar.neg{{background:linear-gradient(90deg,var(--red),rgba(248,113,113,0.45));float:right;}}
.fii-bar.pos{{background:linear-gradient(90deg,rgba(52,211,153,0.45),var(--green));}}
/* TECHNICAL */
.tech-cards{{display:grid;grid-template-columns:1fr 1fr;gap:9px;}}
.t-card{{background:var(--card2);border:1px solid var(--border);border-radius:var(--r);padding:11px;}}
.t-head{{display:flex;align-items:center;justify-content:space-between;margin-bottom:8px;}}
.t-name{{font-family:var(--fd);font-size:12px;font-weight:700;color:var(--t1);}}
.t-lvls{{display:grid;grid-template-columns:1fr 1fr;gap:5px;margin-top:8px;}}
.t-lvl{{background:rgba(88,130,180,0.05);border:1px solid var(--border);border-radius:5px;padding:5px 8px;}}
.t-lvl-lbl{{font-size:9px;color:var(--t3);font-weight:700;letter-spacing:0.07em;text-transform:uppercase;margin-bottom:2px;}}
.t-lvl-val{{font-size:11.5px;font-weight:700;font-variant-numeric:tabular-nums;}}
.t-lvl.sup .t-lvl-val{{color:var(--green);}} .t-lvl.res .t-lvl-val{{color:var(--red);}}
.t-lvl.s30 .t-lvl-val{{color:var(--amber);}} .t-lvl.s200 .t-lvl-val{{color:var(--purple);}}
.t-range{{margin:8px 0 5px;}}
.t-range-lbl{{font-size:9px;color:var(--t3);display:flex;justify-content:space-between;margin-bottom:3px;}}
.t-range-track{{height:7px;background:rgba(88,130,180,0.08);border-radius:4px;position:relative;overflow:visible;}}
.t-range-fill{{position:absolute;top:0;bottom:0;left:0;background:linear-gradient(90deg,var(--green-dim),var(--teal-dim));border-radius:4px;}}
.t-range-dot{{position:absolute;top:50%;transform:translate(-50%,-50%);width:11px;height:11px;background:var(--teal);border:2px solid var(--bg);border-radius:50%;z-index:2;}}
.t-signal{{font-size:9.5px;padding:3px 8px;border-radius:4px;font-weight:700;margin-top:6px;display:inline-block;}}
.t-signal.below{{background:var(--red-dim);color:var(--red);}} .t-signal.above{{background:var(--green-dim);color:var(--green);}}
.ohlc-mini{{background:var(--card2);border-radius:6px;padding:7px 9px;}}
.ohlc-hdr{{font-size:9.5px;color:var(--t3);font-weight:700;letter-spacing:0.07em;margin-bottom:4px;}}
.ohlc-grid{{display:grid;grid-template-columns:1fr 1fr;gap:2px;font-size:10.5px;}}
.ohlc-grid span{{color:var(--t1);font-weight:500;}}
/* GLOBAL */
.g-row{{display:flex;align-items:center;padding:5px 7px;border-radius:5px;gap:8px;}}
.g-flag{{font-size:14px;flex-shrink:0;}} .g-name{{flex:1;font-size:11.5px;font-weight:500;color:var(--t1);}}
.g-price{{font-size:12px;font-weight:600;font-variant-numeric:tabular-nums;color:var(--t1);text-align:right;min-width:66px;}}
.g-chg{{font-size:10.5px;font-weight:700;min-width:118px;text-align:right;font-variant-numeric:tabular-nums;}}
.g-chg.pos{{color:var(--green);}} .g-chg.neg{{color:var(--red);}}
.g-bullet{{width:6px;height:6px;border-radius:50%;flex-shrink:0;}}
.g-bullet.pos{{background:var(--green);}} .g-bullet.neg{{background:var(--red);}}
/* F&O */
.fo-grid{{display:grid;grid-template-columns:1fr 1fr;gap:9px;}}
.fo-card{{background:var(--card2);border:1px solid var(--border);border-radius:var(--r);padding:10px;}}
.fo-card-name{{font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:0.09em;color:var(--t3);margin-bottom:9px;}}
.fo-strikes{{display:flex;gap:7px;margin-bottom:9px;}}
.fo-strike{{flex:1;text-align:center;padding:7px 5px;border-radius:6px;border:1px solid transparent;}}
.fo-strike.ce{{background:var(--red-dim);border-color:rgba(248,113,113,0.2);}}
.fo-strike.pe{{background:var(--green-dim);border-color:rgba(52,211,153,0.2);}}
.fo-strike-lbl{{font-size:9px;color:var(--t3);text-transform:uppercase;font-weight:700;margin-bottom:2px;}}
.fo-strike-val{{font-family:var(--fd);font-size:14px;font-weight:700;}}
.fo-strike.ce .fo-strike-val{{color:var(--red);}} .fo-strike.pe .fo-strike-val{{color:var(--green);}}
.pcr-row{{display:flex;align-items:center;gap:9px;}}
.pcr-lbl{{font-size:10px;color:var(--t3);flex-shrink:0;}}
.pcr-track{{flex:1;height:6px;background:linear-gradient(90deg,var(--red-dim),var(--green-dim));border-radius:3px;position:relative;}}
.pcr-dot{{position:absolute;top:50%;transform:translate(-50%,-50%);width:11px;height:11px;background:var(--amber);border:2px solid var(--bg);border-radius:50%;z-index:2;}}
.pcr-val{{font-size:13px;font-weight:700;color:var(--amber);font-variant-numeric:tabular-nums;flex-shrink:0;}}
.pcr-signal{{font-size:9.5px;font-weight:700;flex-shrink:0;}}
/* MOST ACTIVE */
.a-row{{display:flex;align-items:center;gap:7px;padding:5.5px 0;border-bottom:1px solid var(--border);}}
.a-row:last-child{{border-bottom:none;}}
.a-rank{{font-size:9.5px;color:var(--t3);width:13px;flex-shrink:0;}}
.a-name{{flex:1;font-size:11.5px;font-weight:500;color:var(--t1);}}
.a-qty{{font-size:10px;font-weight:600;color:var(--t2);font-variant-numeric:tabular-nums;white-space:nowrap;}}
.a-mult{{font-size:11px;font-weight:700;padding:2px 6px;border-radius:4px;background:var(--purple-dim);color:var(--purple-soft);}}
/* COMMODITY */
.comm-strip{{background:var(--card);border:1px solid var(--border);border-radius:var(--r);padding:10px 13px;margin-bottom:9px;}}
.comm-title{{font-size:9.5px;font-weight:700;color:var(--t3);letter-spacing:0.10em;text-transform:uppercase;margin-bottom:8px;}}
.comm-grid{{display:grid;grid-template-columns:repeat(9,1fr);gap:7px;}}
.comm-item{{text-align:center;padding:5px 4px;border-radius:6px;background:rgba(88,130,180,0.04);border:1px solid var(--border);}}
.comm-icon{{font-size:13px;line-height:1;margin-bottom:2px;}}
.comm-name{{font-size:8.5px;color:var(--t3);font-weight:700;letter-spacing:0.05em;text-transform:uppercase;margin-bottom:2px;}}
.comm-val{{font-size:11px;font-weight:700;color:var(--t1);font-variant-numeric:tabular-nums;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}}
.comm-chg{{font-size:9px;font-weight:700;margin-top:1px;line-height:1.25;}}
.comm-pts{{font-size:8px;font-weight:600;margin-top:0;line-height:1.2;}}
.comm-pts.pos{{color:var(--green);}} .comm-pts.neg{{color:var(--red);}}
.comm-chg.pos{{color:var(--green);}} .comm-chg.neg{{color:var(--red);}}
/* FOOTER */
.footer{{background:var(--card);border:1px solid var(--border);border-radius:var(--r);padding:12px 18px;display:flex;align-items:flex-start;gap:20px;position:relative;}}
.footer::before{{content:'';position:absolute;bottom:0;left:0;right:0;height:1.5px;background:linear-gradient(90deg,var(--purple),var(--teal));border-radius:0 0 var(--r) var(--r);}}
.f-brand{{flex-shrink:0;}}
.f-name{{font-family:var(--fd);font-size:13px;font-weight:700;color:var(--t1);margin-top:4px;}}
.f-tag{{font-size:9.5px;color:var(--t3);}}
.f-hashtag{{font-family:var(--fd);font-size:10px;font-weight:700;background:linear-gradient(90deg,var(--purple),var(--teal));-webkit-background-clip:text;-webkit-text-fill-color:transparent;margin-top:3px;}}
.f-disc{{flex:1;font-size:9.5px;color:var(--t3);line-height:1.62;}}
.f-disc strong{{color:var(--t2);}}
.f-contact{{text-align:right;font-size:10.5px;color:var(--t2);line-height:1.75;flex-shrink:0;}}
.f-contact .ph{{color:var(--t1);font-weight:600;}}
.f-contact a{{color:var(--teal);text-decoration:none;}}
.f-sebi{{font-size:9px;color:var(--t3);margin-top:4px;}}
.sec-divider{{font-family:var(--fd);font-size:9.5px;font-weight:700;letter-spacing:0.12em;text-transform:uppercase;color:var(--t3);margin-bottom:7px;display:flex;align-items:center;gap:9px;}}
.sec-divider::after{{content:'';flex:1;height:1px;background:var(--border);}}
@media print {{
  @page {{ size: A4 landscape; margin: 0; }}
  html, body {{ -webkit-print-color-adjust: exact !important; print-color-adjust: exact !important; }}
  .page {{ max-width: none; padding: 8px 10px; }}
}}
</style>
</head>
<body>
<div class="page">

<!-- ══════════ HEADER ══════════ -->
<header class="hdr">
  <div class="hdr-logo">
    {logo_img}
    <div>
      <div class="hdr-brand">Ajmera x-change</div>
      <div class="hdr-tagline">The Growth Catalyst ®</div>
      <div class="hdr-hashtag">#LetsGetGoing</div>
    </div>
  </div>
  <div class="hdr-center">
    <div class="hdr-title">{d['title']}</div>
    <div class="hdr-date">{d['date']} &nbsp;|&nbsp; NSE · BSE · MCX · COMEX</div>
    <div class="hdr-services">Equity · Commodity · Currency · Derivatives · Mutual Funds · Depository Participant · NBFC*</div>
  </div>
  <div class="hdr-contact">
    <div class="ph">📞 +91 22 4062 8884</div>
    <div><a href="mailto:research@ajmera.co.in">research@ajmera.co.in</a></div>
    <div><a href="#">www.ajmeraxchange.co.in</a></div>
  </div>
</header>

<!-- ══════════ KPI CARDS ══════════ -->
<div class="kpi-grid">
  <div class="kpi {pos_neg(ni['change'])}">
    <div class="kpi-lbl">Nifty 50</div>
    <div class="kpi-val">{num(ni['close'])}</div>
    <div class="kpi-sub {pos_neg(ni['change'])}"><span>{arrow(ni['change'])} {signed(ni['change'])}</span><span class="kpi-badge {pos_neg(ni['change'])}">{pct(ni['chg_pct'])}</span></div>
  </div>
  <div class="kpi {pos_neg(se['change'])}">
    <div class="kpi-lbl">Sensex</div>
    <div class="kpi-val">{num(se['close'])}</div>
    <div class="kpi-sub {pos_neg(se['change'])}"><span>{arrow(se['change'])} {signed(se['change'])}</span><span class="kpi-badge {pos_neg(se['change'])}">{pct(se['chg_pct'])}</span></div>
  </div>
  <div class="kpi {pos_neg(bn['change'])}">
    <div class="kpi-lbl">Bank Nifty</div>
    <div class="kpi-val">{num(bn['close'],0)}</div>
    <div class="kpi-sub {pos_neg(bn['change'])}"><span>{arrow(bn['change'])} {signed(bn['change'])}</span><span class="kpi-badge {pos_neg(bn['change'])}">{pct(bn['chg_pct'])}</span></div>
  </div>
  <div class="kpi {pos_neg(d['vix_chg'] or 0)}">
    <div class="kpi-lbl">India VIX</div>
    <div class="kpi-val">{num(d['vix'])}</div>
    <div class="kpi-sub {pos_neg(d['vix_chg'] or 0)}"><span>{arrow(d['vix_chg'] or 0)} {signed(d['vix_chg'])}</span><span class="kpi-badge {pos_neg(d['vix_chg'] or 0)}">{pct(d['vix_pct'])}</span></div>
  </div>
  <div class="kpi neutral">
    <div class="kpi-lbl">Adv / Dec (NSE)</div>
    <div class="kpi-val">{adv:,}/{dec:,}</div>
    <div class="kpi-sub pos"><span>Ratio {ratio}</span><span class="kpi-badge {adv_badge_cls}">{adv_sentiment}</span></div>
  </div>
  <div class="kpi neutral">
    <div class="kpi-lbl">Market Breadth</div>
    <div class="kpi-val">{brd_pct:.1f}%</div>
    <div class="kpi-sub neutral"><span>{adv+dec:,} stocks in motion</span></div>
  </div>
</div>

<!-- ══════════ MARKET PULSE ══════════ -->
<div class="pulse">
  <div class="pulse-icon">✦</div>
  <div class="pulse-body">
    <div class="pulse-title">Market Pulse · Session Summary <span class="pulse-ai-tag">AI POWERED</span></div>
    <div id="pulse-text">
      <div class="loading-dots">
        <div class="dot"></div><div class="dot"></div><div class="dot"></div>
        <span style="margin-left:6px">Analysing today's session data...</span>
      </div>
    </div>
  </div>
</div>

<!-- ══════════ TURNOVER STRIP ══════════ -->
<div class="turn-strip">
  <div class="turn-item">
    <div><div class="turn-lbl">BSE Mkt Turnover</div><div class="turn-val">₹{num(d['bse_turnover'],0)} Cr</div></div>
    <div class="turn-chg {pos_neg(d['bse_chg'])}">{arrow(d['bse_chg'])} {signed(d['bse_chg'],0)}</div>
  </div>
  <div class="turn-item">
    <div><div class="turn-lbl">NSE Mkt Turnover</div><div class="turn-val">₹{num(d['nse_turnover'],0)} Cr</div></div>
    <div class="turn-chg {pos_neg(d['nse_chg'])}">{arrow(d['nse_chg'])} {signed(d['nse_chg'],0)}</div>
  </div>
  <div class="turn-item">
    <div><div class="turn-lbl">Nifty 50 P/E</div><div class="turn-val">{num(d['nifty_pe'])}×</div></div>
    <div class="turn-chg {nifty_pe_cls}">{nifty_pe_label}</div>
  </div>
  <div class="turn-item">
    <div><div class="turn-lbl">Sensex P/E</div><div class="turn-val">{num(d['sensex_pe'])}×</div></div>
    <div class="turn-chg {sensex_pe_cls}">{sensex_pe_label}</div>
  </div>
</div>

<!-- ══════════ SECTORS + GAINERS/LOSERS ══════════ -->
<div class="row r3-2">
  <div class="panel">
    <div class="p-title"><span class="p-dot" style="background:var(--teal)"></span>Sector Performance</div>
    <div class="sec-list" id="sec-list">{sectors_html}</div>
  </div>
  <div class="panel">
    <div class="p-title"><span class="p-dot" style="background:var(--purple)"></span>Nifty 200 · Top Movers</div>
    <div style="margin-bottom:10px">
      <div class="gl-hdr pos">▲ Top Gainers</div>
      <div id="gainers">{gainers_html}</div>
    </div>
    <div>
      <div class="gl-hdr neg">▼ Top Losers</div>
      <div id="losers">{losers_html}</div>
    </div>
  </div>
</div>

<!-- ══════════ CONTRIBUTORS + FII/DII ══════════ -->
<div class="row r1-1">
  <div class="panel">
    <div class="p-title"><span class="p-dot" style="background:var(--amber)"></span>Nifty 50 · Point Contributors</div>
    <div class="contrib-split">
      <div>
        <div class="contrib-hdr pos">▲ Positive</div>
        <div id="pos-contrib">{pos_contrib_html}</div>
      </div>
      <div>
        <div class="contrib-hdr neg">▼ Negative</div>
        <div id="neg-contrib">{neg_contrib_html}</div>
      </div>
    </div>
  </div>
  <div class="panel">
    <div class="p-title"><span class="p-dot" style="background:var(--teal)"></span>Smart Money · FII / DII Activity</div>
    <div style="font-size:9px;color:var(--t3);letter-spacing:0.07em;margin-bottom:8px">AS OF {d['date'].upper()} · ALL VALUES IN ₹ CRORE</div>
    <div class="fiidii-grid">
      <div class="fii-card">
        <div class="fii-head">
          <div class="fii-name">🌍 FII</div>
          <div class="fii-sent {fii_cls}">{fii_sent}</div>
        </div>
        <div class="fii-row"><span class="fii-lbl">DAILY FLOW</span><span class="fii-val {pos_neg(fii['mtd'])}">{'+' if (fii['mtd'] or 0)>=0 else ''}₹{num(fii['mtd'],2)} Cr</span></div>
        <div class="fii-track"><div class="fii-bar {pos_neg(fii['mtd'])}" style="width:{fii_card_bar_w:.0f}%"></div></div>
        <div class="fii-row"><span class="fii-lbl">MTD FLOW</span><span class="fii-val {pos_neg(fii['ytd'])}">{'+' if (fii['ytd'] or 0)>=0 else ''}₹{num(fii['ytd'],2)} Cr</span></div>
        <div class="fii-row" style="margin-top:2px"><span class="fii-lbl">YTD FLOW</span><span class="fii-val {pos_neg(fii['cum'])}">{'+' if (fii['cum'] or 0)>=0 else ''}₹{num(fii['cum'],0)} Cr</span></div>
      </div>
      <div class="fii-card">
        <div class="fii-head">
          <div class="fii-name">🏦 DII</div>
          <div class="fii-sent {dii_cls}">{dii_sent}</div>
        </div>
        <div class="fii-row"><span class="fii-lbl">DAILY FLOW</span><span class="fii-val {pos_neg(dii['mtd'])}">{'+' if (dii['mtd'] or 0)>=0 else ''}₹{num(dii['mtd'],2)} Cr</span></div>
        <div class="fii-track"><div class="fii-bar {pos_neg(dii['mtd'])}" style="width:{dii_card_bar_w:.0f}%"></div></div>
        <div class="fii-row"><span class="fii-lbl">MTD FLOW</span><span class="fii-val {pos_neg(dii['ytd'])}">{'+' if (dii['ytd'] or 0)>=0 else ''}₹{num(dii['ytd'],2)} Cr</span></div>
        <div class="fii-row" style="margin-top:2px"><span class="fii-lbl">YTD FLOW</span><span class="fii-val {pos_neg(dii['cum'])}">{'+' if (dii['cum'] or 0)>=0 else ''}₹{num(dii['cum'],0)} Cr</span></div>
      </div>
    </div>
  </div>
</div>

<!-- ══════════ TECHNICAL + GLOBAL ══════════ -->
<div class="row r1-1">
  <div class="panel">
    <div class="p-title"><span class="p-dot" style="background:var(--red)"></span>Technical Dashboard</div>
    <div class="tech-cards">
      <div class="t-card">
        <div class="t-head">
          <div class="t-name">NIFTY 50</div>
          <span style="font-family:var(--fd);font-size:12px;font-weight:700;color:var(--{('green' if (ni['change'] or 0)>=0 else 'red')})">{num(ni['close'])}</span>
        </div>
        <div class="t-range">
          <div class="t-range-lbl"><span style="color:var(--green)">S: {num(nt['support'],0)}</span><span style="color:var(--red)">R: {num(nt['resistance'],0)}</span></div>
          <div class="t-range-track">
            <div class="t-range-fill" style="width:{range_pct(ni['close'], nt['support'], nt['resistance']):.1f}%"></div>
            <div class="t-range-dot" style="left:{range_pct(ni['close'], nt['support'], nt['resistance']):.1f}%"></div>
          </div>
        </div>
        <div class="t-lvls">
          <div class="t-lvl sup"><div class="t-lvl-lbl">Support</div><div class="t-lvl-val">{num(nt['support'],0)}</div></div>
          <div class="t-lvl res"><div class="t-lvl-lbl">Resistance</div><div class="t-lvl-val">{num(nt['resistance'],0)}</div></div>
          <div class="t-lvl s30"><div class="t-lvl-lbl">30 SMA</div><div class="t-lvl-val">{num(nt['sma30'],0)}</div></div>
          <div class="t-lvl s200"><div class="t-lvl-lbl">200 SMA</div><div class="t-lvl-val">{num(nt['sma200'],0)}</div></div>
        </div>
        <div class="t-signal {signal_cls(nt['signal'])}">⚠ {nt['signal'] or '—'}</div>
      </div>
      <div class="t-card">
        <div class="t-head">
          <div class="t-name">BANK NIFTY</div>
          <span style="font-family:var(--fd);font-size:12px;font-weight:700;color:var(--{('green' if (bn['change'] or 0)>=0 else 'red')})">{num(bn['close'],0)}</span>
        </div>
        <div class="t-range">
          <div class="t-range-lbl"><span style="color:var(--green)">S: {num(bnt['support'],0)}</span><span style="color:var(--red)">R: {num(bnt['resistance'],0)}</span></div>
          <div class="t-range-track">
            <div class="t-range-fill" style="width:{range_pct(bn['close'], bnt['support'], bnt['resistance']):.1f}%"></div>
            <div class="t-range-dot" style="left:{range_pct(bn['close'], bnt['support'], bnt['resistance']):.1f}%"></div>
          </div>
        </div>
        <div class="t-lvls">
          <div class="t-lvl sup"><div class="t-lvl-lbl">Support</div><div class="t-lvl-val">{num(bnt['support'],0)}</div></div>
          <div class="t-lvl res"><div class="t-lvl-lbl">Resistance</div><div class="t-lvl-val">{num(bnt['resistance'],0)}</div></div>
          <div class="t-lvl s30"><div class="t-lvl-lbl">30 SMA</div><div class="t-lvl-val">{num(bnt['sma30'],0)}</div></div>
          <div class="t-lvl s200"><div class="t-lvl-lbl">200 SMA</div><div class="t-lvl-val">{num(bnt['sma200'],0)}</div></div>
        </div>
        <div class="t-signal {signal_cls(bnt['signal'])}">⚠ {bnt['signal'] or '—'}</div>
      </div>
    </div>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:9px">
      <div class="ohlc-mini">
        <div class="ohlc-hdr">NIFTY OHLC</div>
        <div class="ohlc-grid">
          <div><span style="color:var(--t2)">O </span><span>{num(ni['open'],0)}</span></div>
          <div><span style="color:var(--green)">H </span><span>{num(ni['high'],0)}</span></div>
          <div><span style="color:var(--red)">L </span><span>{num(ni['low'],0)}</span></div>
          <div><span style="color:var(--teal)">C </span><span>{num(ni['close'],0)}</span></div>
        </div>
      </div>
      <div class="ohlc-mini">
        <div class="ohlc-hdr">SENSEX OHLC</div>
        <div class="ohlc-grid">
          <div><span style="color:var(--t2)">O </span><span>{num(se['open'],0)}</span></div>
          <div><span style="color:var(--green)">H </span><span>{num(se['high'],0)}</span></div>
          <div><span style="color:var(--red)">L </span><span>{num(se['low'],0)}</span></div>
          <div><span style="color:var(--teal)">C </span><span>{num(se['close'],0)}</span></div>
        </div>
      </div>
    </div>
  </div>

  <div class="panel">
    <div class="p-title"><span class="p-dot" style="background:var(--purple)"></span>Global Markets Snapshot</div>
    <div>
{global_rows}    </div>
    <div style="border-top:1px solid var(--border);margin:8px 0 6px"></div>
    <div style="font-size:9px;color:var(--t3);font-weight:700;letter-spacing:0.08em;margin-bottom:6px">FII / DII NET FLOW COMPARISON (DAILY ₹Cr)</div>
    <div style="background:var(--card2);border-radius:6px;padding:9px 10px;">
      <div style="display:flex;align-items:center;gap:8px;margin-bottom:6px">
        <span style="font-size:9.5px;color:var(--red);font-weight:700;width:32px">FII</span>
        <div style="flex:1;height:8px;background:rgba(88,130,180,0.08);border-radius:4px;overflow:hidden">
          <div style="height:100%;width:{fii_bar_w:.0f}%;background:linear-gradient(90deg,var(--red),rgba(248,113,113,0.5));float:right;border-radius:4px"></div>
        </div>
        <span style="font-size:10px;font-weight:700;color:var(--red);width:72px;text-align:right">{signed(fii['mtd'],0)} Cr</span>
      </div>
      <div style="display:flex;align-items:center;gap:8px">
        <span style="font-size:9.5px;color:var(--green);font-weight:700;width:32px">DII</span>
        <div style="flex:1;height:8px;background:rgba(88,130,180,0.08);border-radius:4px;overflow:hidden">
          <div style="height:100%;width:{dii_bar_w:.0f}%;background:linear-gradient(90deg,rgba(52,211,153,0.5),var(--green));border-radius:4px"></div>
        </div>
        <span style="font-size:10px;font-weight:700;color:var(--green);width:72px;text-align:right">+{num(dii['mtd'],0)} Cr</span>
      </div>
      <div style="margin-top:6px;font-size:9.5px;color:var(--teal);font-weight:500">💡 {'DII absorbing FII selling — domestic confidence intact' if fii_mtd < 0 and dii_mtd > 0 else 'Both FII & DII buying — strong institutional conviction' if fii_mtd > 0 and dii_mtd > 0 else 'Institutional caution — monitor closely'}</div>
    </div>
  </div>
</div>

<!-- ══════════ F&O + MOST ACTIVE ══════════ -->
<div class="row r6-4">
  <div class="panel">
    <div class="p-title"><span class="p-dot" style="background:var(--amber)"></span>F&amp;O Dashboard · Options Activity</div>
    <div class="fo-grid">
      <div class="fo-card">
        <div class="fo-card-name">NIFTY Options</div>
        <div class="fo-strikes">
          <div class="fo-strike ce"><div class="fo-strike-lbl">Max CE OI</div><div class="fo-strike-val">{num0(fo_n['ce_oi'])}</div></div>
          <div class="fo-strike pe"><div class="fo-strike-lbl">Max PE OI</div><div class="fo-strike-val">{num0(fo_n['pe_oi'])}</div></div>
        </div>
        <div class="pcr-row">
          <span class="pcr-lbl">PCR</span>
          <div class="pcr-track"><div class="pcr-dot" style="left:{pcr_pos(fo_n['pcr']):.1f}%"></div></div>
          <span class="pcr-val">{num(fo_n['pcr'])}</span>
          <span class="pcr-signal" style="color:{pcr_n_col}">{pcr_n_sig}</span>
        </div>
      </div>
      <div class="fo-card">
        <div class="fo-card-name">BANK NIFTY Options</div>
        <div class="fo-strikes">
          <div class="fo-strike ce"><div class="fo-strike-lbl">Max CE OI</div><div class="fo-strike-val">{num0(fo_bn['ce_oi'])}</div></div>
          <div class="fo-strike pe"><div class="fo-strike-lbl">Max PE OI</div><div class="fo-strike-val">{num0(fo_bn['pe_oi'])}</div></div>
        </div>
        <div class="pcr-row">
          <span class="pcr-lbl">PCR</span>
          <div class="pcr-track"><div class="pcr-dot" style="left:{pcr_pos(fo_bn['pcr']):.1f}%"></div></div>
          <span class="pcr-val">{num(fo_bn['pcr'])}</span>
          <span class="pcr-signal" style="color:{pcr_bn_col}">{pcr_bn_sig}</span>
        </div>
      </div>
    </div>
    <div style="margin-top:8px;background:var(--card2);border-radius:6px;padding:8px 10px;font-size:9.5px;color:var(--t2);line-height:1.6">
      <span style="color:var(--amber);font-weight:700">📊 Options Insights: </span>
      Nifty PCR of {num(fo_n['pcr'])} indicates {pcr_n_sig.lower().replace(' ↑','').replace(' ↓','')} sentiment with key OI at {num0(fo_n['pe_oi'])} on puts. Bank Nifty PCR of {num(fo_bn['pcr'])} reflects {pcr_bn_sig.lower().replace(' ↑','').replace(' ↓','')} bias — {num0(fo_bn['ce_oi'])} is a key level with concentrated OI on both sides.
    </div>
  </div>
  <div class="panel">
    <div class="p-title"><span class="p-dot" style="background:var(--teal)"></span>Most Active · Volume Surge</div>
    <div id="active-list">{active_html}</div>
    <div style="margin-top:8px;font-size:9px;color:var(--t3);border-top:1px solid var(--border);padding-top:6px">
      Qty in lakhs (L) = today's traded quantity · multiplier (x) = today's volume vs 30-day average
    </div>
  </div>
</div>

<!-- ══════════ COMMODITY STRIP ══════════ -->
<div class="comm-strip">
  <div class="comm-title">📊 Commodities &amp; Currency — Snapshot</div>
  <div class="comm-grid">
{comm_items}  </div>
</div>

<!-- ══════════ FOOTER ══════════ -->
<footer class="footer">
  <div class="f-brand">
    {logo_img}
    <div class="f-name">Ajmera x-change</div>
    <div class="f-tag">The Growth Catalyst ®</div>
    <div class="f-hashtag">#LetsGetGoing</div>
  </div>
  <div class="f-disc">
    <strong>Disclaimer:</strong> This report is prepared by Ajmera x-change Research Department solely for informational purposes. It does not constitute investment advice, a solicitation, or recommendation to buy or sell any security or instrument. Past performance is not indicative of future results. Investments in securities markets are subject to market risks; please read all scheme and related documents carefully before investing. Ajmera x-change is registered with SEBI. The AI-generated market summary is based on available EOD data and is for reference only.
  </div>
  <div class="f-contact">
    <div class="ph">+91 22 4062 8884</div>
    <div><a href="mailto:research@ajmera.co.in">research@ajmera.co.in</a></div>
    <div><a href="#">www.ajmeraxchange.co.in</a></div>
    <div class="f-sebi">Research Department · Ajmera x-change Pvt. Ltd.</div>
  </div>
</footer>
</div>

<script>
// ══════════ DYNAMIC DATA (injected by Python) ══════════
const sectors  = {sectors_js};
const gainers  = {gainers_js};
const losers   = {losers_js};
const posC     = {pos_c_js};
const negC     = {neg_c_js};
const active   = {actives_js};

const maxAbs = Math.max(...sectors.map(s => Math.abs(s.pct)), 0.01);

// ══════════ RENDER ══════════
function renderSectors() {{
  document.getElementById('sec-list').innerHTML = sectors.map(s => {{
    const w = (Math.abs(s.pct) / maxAbs * 100).toFixed(1);
    const p = s.pct >= 0;
    const arr = p ? '▲' : '▼';
    const ptsTxt = (s.pts !== null && s.pts !== undefined)
      ? `${{p ? '+' : ''}}${{s.pts.toLocaleString('en-IN', {{minimumFractionDigits: 2, maximumFractionDigits: 2}})}}`
      : '';
    return `<div class="sec-row">
      <div class="sec-name">${{s.name}}</div>
      <div class="sec-track"><div class="sec-bar ${{p ? 'pos' : 'neg'}}" style="width:${{w}}%"></div></div>
      <div class="sec-pts ${{p ? 'pos' : 'neg'}}">${{ptsTxt}}</div>
      <div class="sec-pct ${{p ? 'pos' : 'neg'}}">${{arr}} ${{p ? '+' : ''}}${{s.pct.toFixed(2)}}%</div>
    </div>`;
  }}).join('');
}}

function renderGL() {{
  document.getElementById('gainers').innerHTML = gainers.map((g, i) => `
    <div class="gl-row">
      <div class="gl-rank">${{i + 1}}</div>
      <div class="gl-name">${{g.name}}</div>
      <div class="gl-pct pos">+${{g.pct.toFixed(2)}}%</div>
    </div>`).join('');
  document.getElementById('losers').innerHTML = losers.map((g, i) => `
    <div class="gl-row">
      <div class="gl-rank">${{i + 1}}</div>
      <div class="gl-name">${{g.name}}</div>
      <div class="gl-pct neg">${{g.pct.toFixed(2)}}%</div>
    </div>`).join('');
}}

function renderContribs() {{
  const mp = Math.max(...posC.map(c => Math.abs(c.pts)), 0.01);
  const mn = Math.max(...negC.map(c => Math.abs(c.pts)), 0.01);
  document.getElementById('pos-contrib').innerHTML = posC.map(c => `
    <div class="c-row">
      <div class="c-name">${{c.name}}</div>
      <div class="c-bar-wrap"><div class="c-bar pos" style="width:${{(Math.abs(c.pts)/mp*100).toFixed(0)}}%"></div></div>
      <div class="c-pts pos">+${{c.pts.toFixed(1)}}</div>
    </div>`).join('');
  document.getElementById('neg-contrib').innerHTML = negC.map(c => `
    <div class="c-row">
      <div class="c-name">${{c.name}}</div>
      <div class="c-bar-wrap"><div class="c-bar neg" style="width:${{(Math.abs(c.pts)/mn*100).toFixed(0)}}%"></div></div>
      <div class="c-pts neg">${{c.pts.toFixed(1)}}</div>
    </div>`).join('');
}}

function renderActive() {{
  document.getElementById('active-list').innerHTML = active.map((a, i) => {{
    const qtyTxt = (a.qty !== null && a.qty !== undefined)
      ? `${{a.qty.toLocaleString('en-IN', {{minimumFractionDigits: 2, maximumFractionDigits: 2}})}} L`
      : '';
    return `
    <div class="a-row">
      <div class="a-rank">${{i + 1}}</div>
      <div class="a-name">${{a.name}}</div>
      <div class="a-qty">${{qtyTxt}}</div>
      <div class="a-mult">${{a.mult.toFixed(2)}}x</div>
    </div>`;
  }}).join('');
}}

// ══════════ AI MARKET PULSE ══════════
async function fetchPulse() {{
  const prompt = `{ai_prompt}`;
  try {{
    const resp = await fetch('https://api.anthropic.com/v1/messages', {{
      method: 'POST',
      headers: {{ 'Content-Type': 'application/json' }},
      body: JSON.stringify({{ model: 'claude-sonnet-4-20250514', max_tokens: 120,
        messages: [{{ role: 'user', content: prompt }}] }})
    }});
    const data = await resp.json();
    const text = data.content.map(b => b.text || '').join('').trim();
    document.getElementById('pulse-text').innerHTML =
      `<span style="font-size:13px;font-weight:400;color:var(--t1);line-height:1.58">${{text}}</span>`;
  }} catch(e) {{
    document.getElementById('pulse-text').innerHTML =
      `<span style="font-size:13px;color:var(--t1)">{fallback_text}</span>`;
  }}
}}

renderSectors();
renderGL();
renderContribs();
renderActive();
fetchPulse();
</script>
</body>
</html>"""
    return html

# ── main ──────────────────────────────────────────────────────────────────────

def main():
    xlsx_path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(SCRIPT_DIR, "ajmera_eod_data.xlsx")
    if not os.path.exists(xlsx_path):
        print(f"❌  Excel file not found: {xlsx_path}")
        sys.exit(1)

    print(f"📊  Reading data from: {xlsx_path}")
    d = load_data(xlsx_path)
    print(f"✅  Data loaded — Date: {d['date']}")

    logo_uri = get_logo_uri()
    html_str = build_html(d, logo_uri)

    # Windows-safe filename (strip all illegal characters including colons)
    safe_date = re.sub(r'[\\/:*?"<>|\s]', "", str(d["date"]))
    base_name = f"ajmera_eod_report_{safe_date}"
    html_out  = os.path.join(SCRIPT_DIR, base_name + ".html")
    pdf_out   = os.path.join(SCRIPT_DIR, base_name + ".pdf")

    with open(html_out, "w", encoding="utf-8") as f:
        f.write(html_str)
    print(f"✅  HTML saved: {html_out}")

    print("🖨️  Converting to PDF (single A4 landscape page)…")

    pdf_ok = _make_pdf_single_page(html_out, pdf_out)

    if pdf_ok:
        print(f"✅  PDF saved:  {pdf_out}")
    else:
        print("⚠️  Automatic PDF export needs a one-time setup. To enable it, run:")
        print("        pip install playwright")
        print("        playwright install chromium")
        print("    Until then, open the HTML in Chrome → Ctrl+P → Save as PDF")
        print("    (Layout: Landscape · Paper: A4 · Margins: None · Scale: Fit to page ·")
        print("     Background graphics: ON).")

    print(f"\n🎉  Done!\n    HTML →  {html_out}\n    PDF  →  {pdf_out if pdf_ok else '(use Chrome fallback above)'}\n")
    print("    Share the PDF via WhatsApp / email directly.")


def _make_pdf_single_page(html_out, pdf_out):
    """
    Produce a single A4-landscape-page PDF that looks identical to the browser.

    Strategy:
      1. Preferred — headless Chromium (via Playwright). Chrome measures the real
         rendered height and scales the whole report to fit exactly one A4 page,
         identical to the manual 'Fit to page' workflow. Colours/backgrounds kept.
      2. Fallback — wkhtmltopdf with a tall single page so nothing breaks across
         pages (still one continuous sheet, just taller than A4).
      3. If neither is available, return False and let the caller print guidance.
    """
    file_url = "file:///" + os.path.abspath(html_out).lstrip("/")

    # ── 1. Headless Chromium via Playwright ──────────────────────────────────
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            page.goto(file_url)
            page.wait_for_timeout(2000)  # let fonts + JS render settle

            dims = page.evaluate(
                "() => ({w: document.body.scrollWidth, h: document.body.scrollHeight})"
            )
            # A4 landscape usable area at 96 dpi ≈ 1123 × 794 px
            page_w, page_h = 1123, 794
            scale = min(page_w / dims["w"], page_h / dims["h"])
            scale = max(0.10, min(2.0, scale))

            page.pdf(
                path=pdf_out,
                width="297mm",
                height="210mm",
                landscape=True,
                print_background=True,
                scale=scale,
                margin={"top": "0", "bottom": "0", "left": "0", "right": "0"},
            )
            browser.close()

        if os.path.exists(pdf_out) and os.path.getsize(pdf_out) > 1000:
            return True
    except Exception as exc:
        print(f"   (Chromium PDF path unavailable: {exc})")

    # ── 2. wkhtmltopdf fallback (single tall page, no page breaks) ────────────
    try:
        import pdfkit
        options = {
            "page-width":                "297mm",
            "page-height":               "900mm",   # tall enough for whole report
            "margin-top":                "0mm",
            "margin-right":              "0mm",
            "margin-bottom":             "0mm",
            "margin-left":               "0mm",
            "encoding":                  "UTF-8",
            "enable-local-file-access":  None,
            "zoom":                      "0.70",
            "load-error-handling":       "ignore",
            "load-media-error-handling": "ignore",
            "disable-javascript":        None,
            "disable-smart-shrinking":   None,
        }
        pdfkit.from_file(html_out, pdf_out, options=options)
        if os.path.exists(pdf_out) and os.path.getsize(pdf_out) > 1000:
            print("   (Used wkhtmltopdf fallback — single tall sheet.)")
            return True
    except Exception as exc:
        print(f"   (wkhtmltopdf fallback unavailable: {exc})")

    return False


if __name__ == "__main__":
    main()
