"""Shared helpers for the Ajmera X-Change IPO pipeline.

Pure functions only: no network, no Drive calls. A Claude session gathers the
facts (web, mail, Drive) into data/<slug>.json, and these scripts check them
and render the collateral.
"""
import datetime as dt
import json
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APPLY_URL = "https://www.ajmeraxchange.co.in/eipo/online-ipo"
APPLY_URL_SHORT = "ajmeraxchange.co.in/eipo/online-ipo"
ENTITY_LINE = "Ajmera Associates Ltd · SEBI Reg. No. INZ000177531 · Member: BSE, NSE"
RETAIL_LIMIT = 200000  # retail application cap in rupees

# Fields the post, story and note cannot go out without.
CRITICAL = ["company", "open", "close", "listing", "price_low", "price_high",
            "lot", "face_value", "exchanges"]

DATE_ORDER = ["open", "close", "allotment", "refund", "credit", "listing"]


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def inr(n, dec=0):
    """Indian digit grouping: 1189189 -> 11,89,189."""
    if n is None:
        return ""
    neg = n < 0
    n = abs(n)
    s = f"{n:.{dec}f}"
    whole, _, frac = s.partition(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        head = re.sub(r"(\d)(?=(\d\d)+$)", r"\1,", head)
        whole = head + "," + tail
    out = whole + ("." + frac if frac else "")
    return ("-" if neg else "") + out


def rs(n, dec=0):
    return "₹" + inr(n, dec)


def cr(n, dec=2):
    """Crore figure with Indian grouping, trailing zeros trimmed."""
    s = inr(n, dec)
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "₹" + s + " cr"


def parse_date(v):
    if v in (None, ""):
        return None
    if isinstance(v, dt.date):
        return v
    return dt.date.fromisoformat(str(v)[:10])


def d_short(v):          # 18 Dec
    d = parse_date(v)
    return f"{d.day} {d:%b}" if d else ""


def d_dow(v):            # Fri 18 Dec
    d = parse_date(v)
    return f"{d:%a} {d.day} {d:%b}" if d else ""


def d_long(v):           # Fri, 18 Dec 2026
    d = parse_date(v)
    return f"{d:%a}, {d.day} {d:%b} {d.year}" if d else ""


def d_full_dow(v):       # Friday
    d = parse_date(v)
    return f"{d:%A}" if d else ""


def norm(v, typ):
    """Normalise a source value for comparison."""
    if v is None:
        return None
    if typ == "date":
        try:
            return parse_date(v).isoformat()
        except Exception:
            return str(v).strip().lower()
    if typ in ("num", "money", "int", "pct", "crore"):
        if isinstance(v, (int, float)):
            return round(float(v), 4)
        s = re.sub(r"[₹,%\s]|rs\.?|cr(ore)?s?", "", str(v).lower())
        try:
            return round(float(s), 4)
        except ValueError:
            return str(v).strip().lower()
    return re.sub(r"\s+", " ", str(v)).strip().lower()


def fmt_value(f):
    v, t = f.get("value"), f.get("type", "text")
    if v in (None, ""):
        return ""
    if t == "date":
        return d_long(v)
    if t == "money":
        return rs(v, 2 if float(v) % 1 else 0)
    if t == "crore":
        return cr(v)
    if t == "int":
        return inr(int(v))
    if t == "pct":
        return f"{v}%"
    return str(v)


def field_map(data):
    return {f["key"]: f for f in data["fields"]}


def val(data, key, default=None):
    f = field_map(data).get(key)
    if not f or f.get("value") in (None, ""):
        return default
    return f["value"]


def lot_table(price, lot):
    """Retail / S-HNI / B-HNI application sizes at the given price."""
    per_lot = price * lot
    retail_max = max(1, math.floor(RETAIL_LIMIT / per_lot))
    shni_min = retail_max + 1
    shni_max = max(shni_min, math.floor(1000000 / per_lot))
    bhni_min = shni_max + 1
    rows = [("Retail (Min)", 1), ("Retail (Max)", retail_max),
            ("S-HNI (Min)", shni_min), ("S-HNI (Max)", shni_max),
            ("B-HNI (Min)", bhni_min)]
    return [(name, n, n * lot, n * lot * price) for name, n in rows]
