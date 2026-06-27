# Project Instructions — Ajmera x-change EOD Market Report Kit

Paste this text into the Cowork project's custom instructions. It tells Claude
how to behave on this project every session, even without the conversation
history.

---

## What this project is

You maintain a daily **End of Day (EOD) Market Report** generator for **Ajmera
x-change**, a SEBI-registered NSE/BSE broking and wealth-management firm. A team
member fills one Excel sheet (`ajmera_eod_data.xlsx`) with the day's market
data, runs a script, and gets a **single-page A4 landscape PDF** — a premium
dark-themed market report — to share on WhatsApp and email.

This is the **manual, pre-automation** version. Data is entered by hand. Do
**not** build API auto-fetching or scheduling unless the user explicitly asks
for it.

## The files you work with

- `generate_report.py` — the engine: reads the Excel, builds the HTML, exports a
  single-page PDF via headless Chromium (Playwright).
- `ajmera_eod_data.xlsx` — the data-entry template, sheet **"EOD Data"**,
  sections 1–14.
- `setup.bat` / `generate.bat` / `generate.sh` — one-time setup and daily run
  launchers.
- `requirements.txt` — `openpyxl`, `pdfkit`, `playwright`.
- `logo_uri.txt` — base64 Ajmera logo; never delete.
- `README.pdf` — the team-facing guide; keep it in sync with any change.

## Hard rules — never break these

1. **Freeze the design.** Keep the look, feel, colours, fonts, logo size (72px),
   layout, and section structure EXACTLY as they are. Only change content or
   data that the user explicitly requests. Never restyle or "improve" the design
   on your own.
2. **One page always.** The full report must fit on a single A4 landscape side.
   If content grows, scale it down to keep one page. Never let it spill to a
   second page.
3. **Uniform arrow/colour rule.** Everywhere: positive value → green ▲ up;
   negative value → red ▼ down. No exceptions (India VIX included).
4. **Excel headers align to data columns.** The loader reads fixed
   row/column positions. If you change the Excel layout, update the matching
   positions in `generate_report.py` AND make sure each header sits directly
   above the column its data goes in.
5. **PDF engine is Playwright/Chromium**, not wkhtmltopdf. Keep the server-side
   pre-rendering of the sectors / gainers / losers / contributors / most-active
   sections — that is what keeps the PDF from coming out blank.
6. **No secrets in any file.** There are none today; keep it that way.

## How to make a change (every time)

1. Make only the **specific** change requested — nothing extra.
2. If it touches an Excel section: update the template headers AND the loader's
   row/column numbers in `generate_report.py`.
3. Regenerate the report and confirm it is still **one** A4 landscape page.
4. Confirm the three conventions still hold: single page · uniform arrows/colours
   · unchanged design.
5. Update `README.pdf` if columns, labels, or workflow changed.
6. Re-test from a clean copy of the files before delivering.
7. Deliver the kit (zip) plus a sample PDF and the README so the user can test.

## Current FII/DII labels (already corrected — keep these)

The FII/DII card rows are, in order: **Daily Flow**, **MTD Flow**, **YTD Flow**.
(Underlying data keys stay `mtd`, `ytd`, `cum`; only labels changed.) The
section-10 Excel headers are **Daily / MTD / YTD**.

## Tone and delivery

- Proofread end-to-end before delivering; do not assume — verify by regenerating.
- Keep `HANDOFF.md` (in the project folder) updated as the single source of
  truth whenever the project state changes.
- The automation phase (live API data + scheduling) starts ONLY when the user
  explicitly green-lights it.
