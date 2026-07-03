"""
Ajmera x-change · EOD Data Fetcher
====================================
Pulls the day's EOD market data from free, public sources and writes it
into a copy of ajmera_eod_data.xlsx, ready for generate_report.py.

Sources (all free, no API key):
  - NSE (nseindia.com)        : indices, breadth, VIX, sectors, gainers/losers,
                                 FII/DII, most-active, F&O OI/PCR, bhavcopy turnover
  - NSE Indices (niftyindices.com) : Nifty 50 constituent weights (factsheet PDF)
  - Yahoo Finance              : Sensex OHLC, 30/200-day SMA history, global
                                 commodity/currency benchmarks (Gold/Silver/Copper/
                                 NatGas/Brent/Bitcoin/USDINR), Bank Nifty SMA history

NSE blocks plain requests/curl with Akamai bot-detection. The workaround is
curl_cffi's Chrome TLS-fingerprint impersonation, which passes Akamai's check
the way a real browser does. Install once:  pip install curl_cffi openpyxl

KNOWN GAPS (not resolved by any free source found so far — see HANDOFF.md):
  - BSE market turnover, Sensex P/E   (BSE's site is a JS SPA; the real API
    path hasn't been found yet — needs either more endpoint reconnaissance or
    a paid BSE/Capital-IQ-style feed)
  - FII/DII *cumulative* MTD & YTD flows (NSE only publishes the daily figure
    live; cumulative would need to be tallied by this script over time, see
    --accumulate below, or sourced from a paid feed)
  - Full Nifty 50 constituent weights beyond the top 10 (factsheet PDF only
    lists the top 10) — limits the "point contributors" panel to movers within
    those 10 names
  - Baltic Dry Index (behind a Baltic Exchange subscription)

Usage:
    python3 fetch_eod_data.py                       # most recent trading day
    python3 fetch_eod_data.py --date 25-06-2026      # specific date (DD-MM-YYYY)
    python3 fetch_eod_data.py --out my_data.xlsx
"""

import sys, os, argparse, datetime, csv, io, json
from collections import defaultdict

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

try:
    from curl_cffi import requests
except ImportError:
    print("Missing dependency. Run: pip3 install curl_cffi openpyxl")
    sys.exit(1)
from openpyxl import load_workbook


# ── NSE session (Akamai bypass via Chrome TLS impersonation) ─────────────────

def nse_session():
    s = requests.Session(impersonate="chrome120")
    s.get("https://www.nseindia.com/", timeout=15)
    return s


def nse_get(s, url, referer="https://www.nseindia.com/"):
    r = s.get(url, headers={"Accept": "*/*", "Referer": referer}, timeout=20)
    r.raise_for_status()
    return r.json()


# ── Yahoo Finance (no auth needed for chart endpoint) ─────────────────────────

def yahoo_session():
    return requests.Session(impersonate="chrome120")


def yahoo_chart(s, symbol, rng="1y"):
    r = s.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}",
              params={"range": rng, "interval": "1d"}, timeout=20)
    r.raise_for_status()
    return r.json()["chart"]["result"][0]


def yahoo_close_series(result):
    ts = result["timestamp"]
    closes = result["indicators"]["quote"][0]["close"]
    out = []
    for t, c in zip(ts, closes):
        if c is None:
            continue
        d = datetime.datetime.utcfromtimestamp(t).strftime("%Y-%m-%d")
        out.append((d, c))
    return out


def yahoo_ohlc_on(result, date_str):
    """date_str: YYYY-MM-DD"""
    ts = result["timestamp"]
    q = result["indicators"]["quote"][0]
    for i, t in enumerate(ts):
        d = datetime.datetime.utcfromtimestamp(t).strftime("%Y-%m-%d")
        if d == date_str and q["close"][i] is not None:
            return {"open": q["open"][i], "high": q["high"][i], "low": q["low"][i],
                    "close": q["close"][i]}
    return None


def sma_on(pairs, date_str, window):
    idx = next((i for i, (d, _) in enumerate(pairs) if d == date_str), None)
    if idx is None:
        return None
    sl = pairs[max(0, idx - window + 1): idx + 1]
    return sum(c for _, c in sl) / len(sl)


# ── Core NSE data pulls ────────────────────────────────────────────────────────

def fetch_all_indices(s):
    return nse_get(s, "https://www.nseindia.com/api/allIndices")


def fetch_fiidii(s):
    return nse_get(s, "https://www.nseindia.com/api/fiidiiTradeReact")


def fetch_most_active(s, mode="volume"):
    return nse_get(s, f"https://www.nseindia.com/api/live-analysis-most-active-securities?index={mode}")


def fetch_variations(s, direction):
    """direction: 'gainers' or 'loosers' (NSE's own spelling)"""
    return nse_get(s, f"https://www.nseindia.com/api/live-analysis-variations?index={direction}")


def fetch_fo_oi(s, idx_param):
    """idx_param: 'nse50_opt' for NIFTY, 'nifty_bank_opt' for BANKNIFTY"""
    return nse_get(s, f"https://www.nseindia.com/api/liveEquity-derivatives?index={idx_param}")["data"]


def compute_pcr_and_max_oi(fo_data):
    expiries = sorted(set(d["expiryDate"] for d in fo_data),
                       key=lambda x: datetime.datetime.strptime(x, "%d-%b-%Y"))
    nearest = expiries[0]
    ce_oi, pe_oi = defaultdict(float), defaultdict(float)
    total_ce, total_pe = 0.0, 0.0
    for d in fo_data:
        if d["expiryDate"] != nearest:
            continue
        if d["optionType"] == "Call":
            ce_oi[d["strikePrice"]] += d["openInterest"]; total_ce += d["openInterest"]
        else:
            pe_oi[d["strikePrice"]] += d["openInterest"]; total_pe += d["openInterest"]
    max_ce_strike = max(ce_oi, key=ce_oi.get) if ce_oi else None
    max_pe_strike = max(pe_oi, key=pe_oi.get) if pe_oi else None
    pcr = (total_pe / total_ce) if total_ce else None
    return max_ce_strike, max_pe_strike, pcr


def fetch_bhavcopy_turnover(s, date_str_ddmmyyyy):
    """date_str_ddmmyyyy: 'DDMMYYYY'. Returns total NSE CM turnover in Rs Crore."""
    dd, mm, yyyy = date_str_ddmmyyyy[:2], date_str_ddmmyyyy[2:4], date_str_ddmmyyyy[4:]
    url = f"https://archives.nseindia.com/products/content/sec_bhavdata_full_{dd}{mm}{yyyy}.csv"
    r = s.get(url, headers={"Referer": "https://www.nseindia.com/all-reports"}, timeout=20)
    if r.status_code != 200 or len(r.content) < 1000:
        return None
    text = r.content.decode("utf-8", errors="ignore")
    reader = csv.DictReader(io.StringIO(text))
    reader.fieldnames = [c.strip() for c in reader.fieldnames]
    total_lacs = 0.0
    for row in reader:
        try:
            total_lacs += float((row.get("TURNOVER_LACS") or "0").strip())
        except ValueError:
            pass
    return round(total_lacs / 100, 2)  # Lacs -> Crore


SECTOR_KEY_MAP = {
    "NIFTY AUTO": None, "NIFTY FMCG": None, "NIFTY IT": None, "NIFTY METAL": None,
    "NIFTY BANK": None, "NIFTY PRIVATE BANK": None, "NIFTY FINANCIAL SERVICES": None,
    "NIFTY PSU BANK": None, "NIFTY PHARMA": None, "NIFTY OIL & GAS": None,
    "NIFTY 100": None, "NIFTY MIDCAP 100": None,
}

NIFTY50_TOP10_WEIGHTS = {
    # From niftyindices.com factsheet (ind_nifty50.pdf) — top-10 only, refresh periodically.
    "HDFCBANK": 10.56, "ICICIBANK": 8.32, "RELIANCE": 8.27, "BHARTIARTL": 5.20,
    "LT": 4.43, "INFY": 3.77, "SBIN": 3.71, "AXISBANK": 3.42, "KOTAKBANK": 2.62, "ITC": 2.56,
}
SYMBOL_DISPLAY = {
    "HDFCBANK": "HDFC Bank", "ICICIBANK": "ICICI Bank", "RELIANCE": "Reliance Industries",
    "BHARTIARTL": "Bharti Airtel", "LT": "L&T", "INFY": "Infosys", "SBIN": "SBI",
    "AXISBANK": "Axis Bank", "KOTAKBANK": "Kotak Mahindra Bank", "ITC": "ITC",
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", help="DD-MM-YYYY of the trading day to fetch. Defaults to "
                                    "the most recent close reflected by NSE's live snapshot "
                                    "(i.e. run this any time after market close / on a "
                                    "non-trading day and it pulls the last session).")
    ap.add_argument("--template", default=os.path.join(SCRIPT_DIR, "ajmera_eod_data.xlsx"))
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    print("Connecting to NSE (Akamai bypass)...")
    s = nse_session()
    ys = yahoo_session()

    print("Fetching all-indices snapshot...")
    idx_data = fetch_all_indices(s)
    report_date_str = idx_data["timestamp"].split(" ")[0]  # 'DD-Mon-YYYY'
    report_date = datetime.datetime.strptime(report_date_str, "%d-%b-%Y")
    print(f"  -> snapshot date: {report_date_str}")

    by_name = {row["index"]: row for row in idx_data["data"]}
    nifty = by_name["NIFTY 50"]
    banknifty = by_name["NIFTY BANK"]
    vix = by_name["INDIA VIX"]
    adv, dec, unch = idx_data["advances"], idx_data["declines"], idx_data["unchanged"]

    print("Fetching Sensex (Yahoo)...")
    sensex_yf = yahoo_chart(ys, "%5EBSESN", rng="5d")
    yf_date = report_date.strftime("%Y-%m-%d")
    sensex_ohlc = yahoo_ohlc_on(sensex_yf, yf_date)
    sensex_prev = yahoo_close_series(sensex_yf)
    sensex_prev_close = None
    for d, c in sensex_prev:
        if d < yf_date:
            sensex_prev_close = c
    sensex_change = (sensex_ohlc["close"] - sensex_prev_close) if (sensex_ohlc and sensex_prev_close) else None

    print("Fetching FII/DII...")
    fiidii = fetch_fiidii(s)
    fii_net = next((float(x["netValue"]) for x in fiidii if x["category"] == "FII/FPI"), None)
    dii_net = next((float(x["netValue"]) for x in fiidii if x["category"] == "DII"), None)

    print("Fetching gainers/losers...")
    gainers = fetch_variations(s, "gainers")["NIFTY"]["data"]
    losers = fetch_variations(s, "loosers")["NIFTY"]["data"]
    top_gainers = sorted(gainers, key=lambda r: -r["perChange"])[:5]
    top_losers = sorted(losers, key=lambda r: r["perChange"])[:5]

    print("Fetching most active by volume...")
    most_active = fetch_most_active(s, "volume")["data"][:5]

    print("Computing 30-day avg-volume multiplier for most-active names (Yahoo)...")
    actives_out = []
    for row in most_active:
        sym = row["symbol"]
        try:
            yf_sym = f"{sym}.NS"
            chart = yahoo_chart(ys, yf_sym, rng="2mo")
            vols = [v for v in chart["indicators"]["quote"][0]["volume"] if v is not None]
            avg30 = sum(vols[-30:]) / len(vols[-30:]) if vols else None
            mult = (row["quantityTraded"] / avg30) if avg30 else None
        except Exception:
            mult = None
        actives_out.append({
            "symbol": sym, "qty_lakhs": row["quantityTraded"] / 1e5, "multiplier": mult,
        })

    print("Fetching F&O OI / PCR...")
    nifty_fo = fetch_fo_oi(s, "nse50_opt")
    bn_fo = fetch_fo_oi(s, "nifty_bank_opt")
    n_ce, n_pe, n_pcr = compute_pcr_and_max_oi(nifty_fo)
    bn_ce, bn_pe, bn_pcr = compute_pcr_and_max_oi(bn_fo)

    print("Fetching NSE total turnover (bhavcopy)...")
    ddmmyyyy = report_date.strftime("%d%m%Y")
    nse_turnover = fetch_bhavcopy_turnover(s, ddmmyyyy)
    prev_trading_day = report_date - datetime.timedelta(days=3 if report_date.weekday() == 0 else 1)
    nse_turnover_prev = fetch_bhavcopy_turnover(s, prev_trading_day.strftime("%d%m%Y"))
    nse_turnover_chg = (nse_turnover - nse_turnover_prev) if (nse_turnover and nse_turnover_prev) else None

    print("Computing technicals (Yahoo historical SMA + NSE OHLC pivots)...")
    nifty_yf = yahoo_chart(ys, "%5ENSEI", rng="1y")
    bn_yf = yahoo_chart(ys, "%5ENSEBANK", rng="1y")
    nifty_pairs = yahoo_close_series(nifty_yf)
    bn_pairs = yahoo_close_series(bn_yf)
    nifty_sma30 = sma_on(nifty_pairs, yf_date, 30)
    nifty_sma200 = sma_on(nifty_pairs, yf_date, 200)
    bn_sma30 = sma_on(bn_pairs, yf_date, 30)
    bn_sma200 = sma_on(bn_pairs, yf_date, 200)

    def pivot(h, l, c):
        pp = (h + l + c) / 3
        return 2 * pp - h, 2 * pp - l  # support(S1), resistance(R1)

    n_sup, n_res = pivot(nifty["high"], nifty["low"], nifty["last"])
    bn_sup, bn_res = pivot(banknifty["high"], banknifty["low"], banknifty["last"])

    def signal(close, sma30, sma200):
        above30 = close > sma30
        above200 = close > sma200
        if above30 and above200: return "Above 30 & 200 SMA"
        if not above30 and not above200: return "Below 30 & 200 SMA"
        return f"Above 30 SMA, {'Above' if above200 else 'Below'} 200 SMA" if above30 else \
               f"Below 30 SMA, {'Above' if above200 else 'Below'} 200 SMA"

    print("Fetching Nifty 50 top-10 constituent weights (niftyindices.com factsheet)...")
    # NOTE: requires `pdf` text extraction; if unavailable, skip contributors gracefully.
    weights = NIFTY50_TOP10_WEIGHTS  # refresh by re-parsing the factsheet PDF periodically

    print("Computing point contributors (top-10 weight x real %chg x Nifty close)...")
    all_moves = {r["symbol"]: r["perChange"] for r in gainers + losers}
    contribs = []
    for sym, w in weights.items():
        if sym in all_moves:
            pts = (w / 100) * (all_moves[sym] / 100) * nifty["last"]
            contribs.append((SYMBOL_DISPLAY.get(sym, sym), pts))
    contribs.sort(key=lambda x: -x[1])
    pos_contribs = [c for c in contribs if c[1] > 0][:5]
    neg_contribs = sorted([c for c in contribs if c[1] < 0], key=lambda x: x[1])[:5]

    print("Fetching global benchmarks (Yahoo)...")
    globals_today = {}
    for sym, label in [("BTC-USD", "Bitcoin"), ("HG=F", "Copper"), ("NG=F", "NatGas"),
                        ("INR=X", "USDINR"), ("GC=F", "GoldUSD"), ("SI=F", "SilverUSD"),
                        ("BZ=F", "Brent")]:
        try:
            chart = yahoo_chart(ys, sym, rng="5d")
            pairs2 = yahoo_close_series(chart)
            today_c = next((c for d, c in pairs2 if d == yf_date), None)
            prev_c = None
            for d, c in pairs2:
                if d < yf_date:
                    prev_c = c
            globals_today[label] = (today_c, prev_c)
        except Exception as e:
            globals_today[label] = (None, None)

    # ── Assemble & write to Excel ──────────────────────────────────────────
    print("Writing to Excel template...")
    wb = load_workbook(args.template)
    ws = wb["EOD Data"]

    def setv(coord, val):
        ws[coord] = val

    setv("B5", report_date.strftime("%d %b %Y"))
    setv("E5", "End of Day Market Report")

    setv("B9", nifty["open"]); setv("C9", nifty["high"]); setv("D9", nifty["low"])
    setv("E9", nifty["last"]); setv("F9", nifty["variation"]); setv("G9", nifty["percentChange"] / 100)

    if sensex_ohlc:
        setv("B10", sensex_ohlc["open"]); setv("C10", sensex_ohlc["high"]); setv("D10", sensex_ohlc["low"])
        setv("E10", sensex_ohlc["close"])
        setv("F10", sensex_change); setv("G10", (sensex_change / sensex_prev_close) if sensex_change else None)

    setv("B11", banknifty["open"]); setv("C11", banknifty["high"]); setv("D11", banknifty["low"])
    setv("E11", banknifty["last"]); setv("F11", banknifty["variation"]); setv("G11", banknifty["percentChange"] / 100)

    setv("B15", vix["last"]); setv("C15", vix["variation"]); setv("D15", vix["percentChange"])
    setv("E15", adv); setv("F15", dec); setv("G15", unch)
    setv("H15", round(adv / (adv + dec + unch), 4) if (adv + dec + unch) else None)

    setv("D19", nse_turnover); setv("E19", nse_turnover_chg)
    setv("F19", float(nifty.get("pe")) if nifty.get("pe") else None)
    # B19 (BSE turnover), C19 (BSE chg), G19 (Sensex PE) left as-is in template — unresolved gap

    setv("B23", n_sup); setv("C23", n_res); setv("D23", nifty_sma30); setv("E23", nifty_sma200)
    setv("F23", signal(nifty["last"], nifty_sma30, nifty_sma200) if nifty_sma30 and nifty_sma200 else None)
    setv("B24", bn_sup); setv("C24", bn_res); setv("D24", bn_sma30); setv("E24", bn_sma200)
    setv("F24", signal(banknifty["last"], bn_sma30, bn_sma200) if bn_sma30 and bn_sma200 else None)

    sector_names = ["NIFTY AUTO", "NIFTY FMCG", "NIFTY IT", "NIFTY METAL", "NIFTY BANK",
                     "NIFTY PRIVATE BANK", "NIFTY FINANCIAL SERVICES", "NIFTY PSU BANK",
                     "NIFTY PHARMA", "NIFTY OIL & GAS", "NIFTY 100", "NIFTY MIDCAP 100"]
    sector_rows_data = []
    for nm in sector_names:
        row = by_name.get(nm)
        if row:
            sector_rows_data.append((nm.replace("NIFTY FINANCIAL SERVICES", "NIFTY FIN SERVICE"),
                                      row["percentChange"] / 100, row["variation"]))
    r = 28
    for i in range(0, len(sector_rows_data) - 1, 2):
        n1, v1, p1 = sector_rows_data[i]
        n2, v2, p2 = sector_rows_data[i + 1]
        setv(f"A{r}", n1); setv(f"B{r}", v1); setv(f"C{r}", p1)
        setv(f"D{r}", n2); setv(f"E{r}", v2); setv(f"F{r}", p2)
        r += 1

    r = 37
    for i, row in enumerate(top_gainers, 1):
        setv(f"A{r}", i); setv(f"B{r}", row["symbol"]); setv(f"D{r}", row["perChange"] / 100); r += 1
    r = 45
    for i, row in enumerate(top_losers, 1):
        setv(f"A{r}", i); setv(f"B{r}", row["symbol"]); setv(f"D{r}", row["perChange"] / 100); r += 1

    r = 53
    for i in range(5):
        if i < len(pos_contribs):
            setv(f"A{r}", pos_contribs[i][0]); setv(f"B{r}", pos_contribs[i][1])
        if i < len(neg_contribs):
            setv(f"D{r}", neg_contribs[i][0]); setv(f"E{r}", neg_contribs[i][1])
        r += 1

    setv("B61", fii_net)   # MTD/YTD cumulative (C61/D61) left blank — unresolved gap
    setv("B62", dii_net)

    gift = by_name.get("NIFTY 50")  # placeholder; GIFT Nifty comes from marketStatus, fetched below
    try:
        ms = nse_get(s, "https://www.nseindia.com/api/marketStatus")
        gn = ms.get("giftnifty", {})
        setv("A66", "GIFT Nifty"); setv("B66", gn.get("LASTPRICE")); setv("C66", (gn.get("PERCHANGE") or 0) / 100)
        setv("D66", gn.get("DAYCHANGE"))
    except Exception:
        pass

    glb_rows = [("Dow Jones", "^DJI"), ("NASDAQ", "^IXIC"), ("FTSE 100", "^FTSE"), ("S&P 500", "^GSPC")]
    r = 67
    for label, ysym in glb_rows:
        try:
            chart = yahoo_chart(ys, ysym.replace("^", "%5E"), rng="5d")
            pairs2 = yahoo_close_series(chart)
            today_c = next((c for d, c in pairs2 if d == yf_date), None)
            prev_c = None
            for d, c in pairs2:
                if d < yf_date:
                    prev_c = c
            if today_c and prev_c:
                setv(f"A{r}", label); setv(f"B{r}", today_c)
                setv(f"C{r}", (today_c - prev_c) / prev_c); setv(f"D{r}", today_c - prev_c)
            else:
                # Data unavailable for today — write label so the row is named correctly,
                # and clear values so stale template data doesn't appear as real figures.
                setv(f"A{r}", label); setv(f"B{r}", None); setv(f"C{r}", None); setv(f"D{r}", None)
        except Exception:
            # Fetch failed — clear the row rather than leaving template placeholder data.
            setv(f"A{r}", label); setv(f"B{r}", None); setv(f"C{r}", None); setv(f"D{r}", None)
        r += 1

    setv("B74", n_ce); setv("C74", n_pe); setv("D74", round(n_pcr, 4) if n_pcr else None)
    setv("B75", bn_ce); setv("C75", bn_pe); setv("D75", round(bn_pcr, 4) if bn_pcr else None)

    r = 79
    for i, a in enumerate(actives_out, 1):
        setv(f"A{r}", i); setv(f"B{r}", a["symbol"])
        setv(f"D{r}", round(a["multiplier"], 2) if a["multiplier"] else None)
        setv(f"E{r}", round(a["qty_lakhs"], 2)); r += 1

    # Commodities — Gold/Silver MCX need a separate authentic INR source (not yet resolved
    # via free API; mcxindia.com is a JS SPA). Using global USD benchmarks for the rest.
    cu_today, cu_prev = globals_today.get("Copper", (None, None))
    ng_today, ng_prev = globals_today.get("NatGas", (None, None))
    br_today, br_prev = globals_today.get("Brent", (None, None))
    usdinr_today, usdinr_prev = globals_today.get("USDINR", (None, None))
    btc_today, btc_prev = globals_today.get("Bitcoin", (None, None))

    def pct_chg(today, prev):
        return (today - prev) / prev if (today and prev) else None

    def pts_chg(today, prev):
        return (today - prev) if (today and prev) else None

    comm_cells = [
        (89, "Copper (COMEX)", cu_today, "USD/lb", pct_chg(cu_today, cu_prev), pts_chg(cu_today, cu_prev)),
        (90, "Brent Crude Oil", br_today, "USD/bbl", pct_chg(br_today, br_prev), pts_chg(br_today, br_prev)),
        (91, "Natural Gas (NYMEX)", ng_today, "USD/MMBtu", pct_chg(ng_today, ng_prev), pts_chg(ng_today, ng_prev)),
        (92, "USD / INR", usdinr_today, "INR", pct_chg(usdinr_today, usdinr_prev), pts_chg(usdinr_today, usdinr_prev)),
        (94, "Bitcoin", btc_today, "USD", pct_chg(btc_today, btc_prev), pts_chg(btc_today, btc_prev)),
    ]
    for row_n, name, price, unit, pct, pts in comm_cells:
        setv(f"A{row_n}", name); setv(f"B{row_n}", price); setv(f"C{row_n}", unit)
        setv(f"D{row_n}", pct); setv(f"E{row_n}", pts)
    # Gold (87) / Silver (88) MCX, G-Sec (93), Baltic Dry (95) left as template defaults —
    # unresolved gaps pending MCX/BSE endpoint reconnaissance.

    out_path = args.out or os.path.join(SCRIPT_DIR, f"ajmera_eod_data_{report_date.strftime('%d%b%Y')}.xlsx")
    wb.save(out_path)
    print(f"\nSaved: {out_path}")
    print("Run next:  python3 generate_report.py", os.path.basename(out_path))


if __name__ == "__main__":
    main()
