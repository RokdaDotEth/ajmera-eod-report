# HANDOFF — Ajmera x-change EOD Market Report Kit

> **How to use this note in Cowork:** Put this file (and the kit files listed
> below) in the synced project folder. On the new machine, tell Cowork:
> *"Learn from the saved handoff note."* Cowork will read this file, internalize
> the full project state, and continue from the "Next steps" section without you
> having to re-explain anything.

---

## 1. What this project is

A daily **End of Day (EOD) Market Report** generator for **Ajmera x-change**
(a SEBI-registered NSE/BSE broking & wealth-management firm). A team member
fills one Excel sheet with the day's market data, runs one script, and gets a
**single-page A4 landscape PDF** — a premium dark-themed market report — ready
to share on WhatsApp and email.

The report contains: index KPIs (Nifty/Sensex/Bank Nifty/VIX), an AI market
pulse, market breadth, turnover & P/E, 12-sector performance, top
gainers/losers, Nifty-50 point contributors, FII/DII flows, technical dashboard
(support/resistance/SMA), global markets, F&O (PCR/OI), most-active stocks, and
a commodities/currency strip — plus a branded header and footer with the
Ajmera logo.

**Current phase:** This is the **manual, pre-automation kit**. The team enters
data by hand. Automatic data fetching from market APIs is a *future* phase, to
be started only after the report's content and formatting are signed off by the
user. Do **not** start building API automation unless the user explicitly asks.

---

## 2. Current baseline — v1.4 (built on the v1.3 design)

The user asked to continue from **v1.3** but to **keep the v1.4 FII/DII label
fix**. So the effective baseline is what is labelled here as **v1.4**:
the v1.3 report design, plus corrected FII/DII labels. The files in this folder
already reflect this baseline.

### Files in the kit (all in the project folder)
| File | Purpose |
|------|---------|
| `generate_report.py` | Reads the Excel → builds the HTML report → exports the single-page PDF. The core engine. |
| `ajmera_eod_data.xlsx` | Daily data-entry template the team fills in. Has labelled sections 1–14. |
| `setup.bat` | Run ONCE per Windows PC. Installs Python packages + the headless browser used for PDF export. |
| `generate.bat` | Windows: double-click to generate today's report. |
| `generate.sh` | Mac/Linux equivalent. |
| `requirements.txt` | Python deps: `openpyxl`, `pdfkit`, `playwright`. |
| `logo_uri.txt` | Base64-embedded Ajmera logo. Do **not** delete — the report reads it from here. |
| `README.pdf` | The team-facing setup & usage guide. |

> There may also be `SAMPLE_report_single_page.pdf` / `SAMPLE_report.html` as
> reference previews — these are sample outputs, not part of the kit itself.

---

## 3. How it works (mechanics)

- `generate_report.py` reads `ajmera_eod_data.xlsx` (sheet **"EOD Data"**) cell
  by cell using **fixed row/column positions** (not by searching for labels).
  If you ever insert/delete rows in the Excel, you must update the matching row
  numbers in the loader, or data will read from the wrong cells.
- The report is built as a self-contained **HTML** string (all CSS inline, logo
  embedded as base64). Several sections (sectors, gainers/losers, contributors,
  most-active) are **pre-rendered server-side in Python** AND re-rendered by JS
  in the browser. The server-side pre-render is what makes the PDF reliable.
- **PDF export** uses headless **Chromium via Playwright**: it measures the
  rendered content height and scales the whole report to fit exactly **one A4
  landscape page** (equivalent to Chrome's "Fit to page"). Fallbacks: if
  Playwright/Chromium is missing it tries `wkhtmltopdf` (single tall page); if
  that is missing too it prints instructions to print from Chrome manually.
- The **AI Market Pulse** line calls the Anthropic API from the HTML at view
  time; in the static PDF it shows a pre-computed fallback sentence. This is
  expected behaviour, not a bug.

---

## 4. Decisions made (and why) — do not silently reverse these

- **Design is frozen.** The user explicitly wants the look, feel, colours
  (dark navy theme; green ▲ for positive, red ▼ for negative), logo size
  (72px in header), layout, and all section structure kept EXACTLY as in v1.3.
  Only make content/data changes the user explicitly requests. Never restyle.
- **Single page is mandatory.** The whole report must fit on one A4 landscape
  side. If content grows, scale down to keep one page; never let it spill.
- **Uniform arrow/colour rule.** Everywhere in the report: positive value →
  green ▲ up; negative value → red ▼ down. (A past bug had India VIX inverted —
  it is fixed; keep it consistent.)
- **Excel headers sit directly above their data columns.** A past quirk had some
  headers one column to the left of the data; fixed in Gainers, Losers, Most
  Active. Keep headers aligned to the columns the loader actually reads.
- **PDF engine is Playwright/Chromium**, not wkhtmltopdf. wkhtmltopdf does not
  run JavaScript and produced blank JS sections; that is why sections are
  pre-rendered server-side and why Chromium is the primary engine.
- **Date entry:** the team types the date as plain text (e.g. `15 Jun 2026`),
  not via Excel's date picker, to avoid filename issues. The loader also
  auto-converts datetime values defensively.

### Content changes already incorporated (v1.3 → v1.4 baseline)
1. **Point change ("Pt Chg") added** for sector indices, global indices, and
   commodities/currencies (incl. Bitcoin, Baltic Dry, G-Sec) — shown next to the
   % change. New manual columns were added to those Excel sections.
2. **Traded quantity in lakhs** added to Most Active, shown alongside the volume
   multiplier (x). New Excel column.
3. **Uniform arrow/colour rule** applied everywhere; the India VIX inversion bug
   fixed.
4. **FII / DII labels corrected** (this is the v1.4 fix, kept per user request):
   - Row formerly "MTD Flow" → now **Daily Flow**
   - Row formerly "YTD Flow" → now **MTD Flow**
   - Row formerly "Cumulative" → now **YTD Flow**
   - The data keys in code are unchanged (`mtd`, `ytd`, `cum`); only the display
     labels changed. The Excel section-10 headers were renamed to
     **Daily / MTD / YTD** so the team enters each value in the right column.
   - The Global-Markets comparison bar label was changed from "MTD ₹Cr" to
     "DAILY ₹Cr" to match, and the AI prompt wording updated to "daily net".

---

## 5. Open items / what is NOT done

- **Automation is not built yet.** Auto-fetching data from market APIs and
  scheduling daily runs is a planned *future* phase. There were earlier
  experimental v2.0 automation attempts (NSE/yfinance fetchers, Windows Task
  Scheduler), but the user chose to keep the manual kit as the stable baseline
  and pause automation until report integrity is fully signed off.
- The user is currently **testing the kit** and will report back any further
  formatting/content discrepancies.

---

## 6. Next steps (resume here)

1. **Wait for the user's test feedback** on the current baseline kit. They will
   point out any remaining discrepancies in the report's content or formatting.
2. Make only the **specific** changes requested. After each change:
   - Keep the design/layout/colours/logo identical to v1.3.
   - Regenerate and confirm the PDF is still **one** A4 landscape page.
   - If an Excel section changes, update both the template headers AND the
     matching row/column numbers in `generate_report.py`'s loader.
   - Update `README.pdf` to reflect any new columns or label changes.
   - Re-test from a clean copy of the files before delivering.
3. **Only when the user explicitly green-lights it**, begin the automation phase
   (API data fetch + scheduled daily generation). Not before.

---

## 7. Working conventions for this project

- Always proofread end-to-end before delivering: verify syntax, regenerate the
  report, confirm single-page, and confirm the three core conventions
  (single page · uniform arrows/colours · frozen design).
- Deliver the kit as a zip plus a sample PDF and the README so the user can test
  immediately.
- Never put secrets in any file. (There are none in this project today.)
- Keep this `HANDOFF.md` updated as the single source of truth whenever the
  project state changes.
