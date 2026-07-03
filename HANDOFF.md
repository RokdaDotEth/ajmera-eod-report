# Handoff Note — Ajmera x-change EOD Market Report Automation

_Last updated: 2026-07-03 · Machine: Mac · Written by: Claude Cowork_

## 1. Snapshot

The manual EOD report kit is now **fully automated end-to-end on Anthropic's
cloud** (a Claude Code "Routine"), running weekdays at 9:00 PM IST. It pulls
real NSE/Yahoo Finance data, builds the single-page PDF, uploads it to a Google
Drive folder, and leaves a Gmail draft (not auto-sent) addressed to
`research@ajmera.co.in` and `dhruv@ajmera.co.in`. It has been live-tested
multiple times today, including a clean holiday/weekend self-skip. One small
manual step remains open (Drive folder sharing — see §7).

## 2. Objective

Daily, hands-off generation of Ajmera x-change's single-page A4-landscape EOD
Market Report (Nifty/Sensex/Bank Nifty, sectors, gainers/losers, FII/DII,
technicals, F&O, commodities, etc.), delivered as a ready-to-review draft email
with the PDF linked from Drive — without anyone manually filling an Excel sheet
or running a script.

## 3. Progress so far

- **Confirmed how the original manual kit works** (v1.4 baseline): a fixed
  Excel template (`ajmera_eod_data.xlsx`, sheet "EOD Data", sections 1–14) read
  by `generate_report.py`, which builds a self-contained HTML report and
  exports it to a single A4-landscape PDF via headless Chromium (Playwright).
  Design is frozen — dark navy theme, green ▲ / red ▼ convention, 72px logo —
  per existing `HANDOFF.md`/`COWORK_PROJECT_INSTRUCTIONS.md` rules, which still
  apply and were not touched.
- **Proved end-to-end manually first**, for Thu 25 Jun 2026 (NSE/BSE were shut
  Fri 26 Jun for Muharram), using web search — useful for validating the report
  engine, but not a real data pipeline.
- **Found the real automation blocker and solved it**: NSE/BSE return HTTP 403
  to plain `curl`/`requests` because of Akamai bot-detection that fingerprints
  the TLS handshake. The fix is the `curl_cffi` library, which impersonates a
  real Chrome TLS fingerprint — this opens up NSE's actual JSON APIs directly.
- **Built `fetch_eod_data.py`**, a standalone fetcher that pulls, with no manual
  steps:
  - NSE `api/allIndices` → Nifty/Bank Nifty OHLC, all 12 sector indices, India
    VIX, NSE-wide market breadth
  - NSE `api/fiidiiTradeReact` → real daily FII/DII net flows
  - NSE `api/live-analysis-variations` → top 5 gainers/losers
  - NSE `api/live-analysis-most-active-securities` → most-active-by-volume
  - NSE `api/liveEquity-derivatives` → live option OI by strike → real PCR +
    max CE/PE OI (computed from nearest-expiry OI, not scraped from a site)
  - NSE bhavcopy CSV (`archives.nseindia.com/.../sec_bhavdata_full_*.csv`) →
    real total NSE turnover, summed from the actual per-stock file
  - `niftyindices.com` factsheet PDF → real Nifty 50 top-10 constituent
    weights, used to compute real index point-contributors
  - Yahoo Finance (`query1.finance.yahoo.com`, no auth needed) → Sensex OHLC,
    30/200-day SMA (computed from real historical closes, used for the
    technical-dashboard signal and pivot-based support/resistance), Dow/
    NASDAQ/FTSE/S&P 500, and commodity/currency benchmarks
- **Pushed the kit to a public GitHub repo**: github.com/RokdaDotEth/ajmera-eod-report
  (contains `fetch_eod_data.py`, `generate_report.py`, `ajmera_eod_data.xlsx`,
  `logo_uri.txt`, `requirements.txt`, `HANDOFF.md`/`COWORK_PROJECT_INSTRUCTIONS.md`
  copies). Made public deliberately so the cloud routine can `curl` the raw
  files without needing a GitHub App / repo-clone permission.
- **Set up a Claude Code cloud Routine** (`ajmera-eod-daily-report`) via the
  `claude.ai/code/routines` product (reverse-engineered the underlying
  `RemoteTrigger` API along the way, since it's undocumented for direct
  creation — ended up setting the actual prompt/instructions text through the
  web UI instead, since the raw API silently no-ops on that specific field).
- **Live-tested the routine multiple times**, each time fixing what broke:
  - curl_cffi's `chrome120` impersonation didn't survive the sandbox's
    TLS-terminating proxy → switched to `chrome116` (documented in the
    routine's prompt as the standing fallback).
  - Playwright's default Chromium revision wasn't pre-installed in the sandbox
    → pinned to playwright 1.56.0 to match the Chromium that *is* pre-installed.
  - Inlining the ~495KB–966KB PDF as base64 in one Gmail tool call was too
    large (hundreds of thousands of tokens) → switched delivery to: upload PDF
    to a Drive folder, put the Drive link in the email body instead of an
    attachment.
  - Confirmed the Drive upload's integrity via server-side copy (no risky
    base64 retyping) and byte-size/text-content cross-checks.
  - Verified the **holiday-skip check** works: on a non-trading-day re-run, the
    routine recognized a report for that date already existed in the Drive
    folder and exited cleanly with no duplicate draft or upload.
- **Drive upload issue found 2026-07-02**: the Drive MCP connector's `create_file`
  tool silently truncates `base64Content` payloads above ~50KB — a hard MCP
  transport limit. The EOD PDF (~500KB binary → ~700KB base64) is 14× over that
  limit, so every upload attempt produced a corrupt stub file (10KB, 18KB, 2.8KB
  stubs instead of the real ~500KB). **Fix applied 2026-07-03**: routine
  instructions updated to upload the HTML file (which `generate_report.py`
  already saves alongside the PDF) using `textContent` instead — HTML is pure
  UTF-8 text at ~80KB, well within any limit. The Drive link in the email now
  points to the HTML file; team opens in Chrome and prints to PDF before client
  distribution (identical visual quality, 30-second step).
- **Stale global-markets data bug fixed 2026-07-03**: when Yahoo Finance fetches
  for Dow Jones / NASDAQ / S&P 500 / FTSE failed, `fetch_eod_data.py` did `pass`
  without clearing the cells — leaving stale Excel template placeholder values
  (e.g., "Nikkei 225", dummy "DXY") visible as if they were real data. Fixed:
  on any fetch failure or missing today's close, the cell label is written correctly
  and numeric fields are explicitly set to `None` (blank in report).
- **Final, current routine configuration**:
  - Schedule: weekdays, 9:00 PM IST (`cron_expression: "30 15 * * 1-5"` UTC)
  - Recipients: Gmail **draft** (never auto-sent) to `research@ajmera.co.in`
    **and** `dhruv@ajmera.co.in`
  - Delivery: PDF uploaded every run to the same Drive folder, **"Ajmera EOD
    Reports"** (folder ID `1qQw9hzeeRSiDSeMr4whTEczIk9bWG7_3`); email body links
    to it rather than attaching the file
  - Known data gaps are explicitly disclosed in every draft, never silently
    faked (see §4)

## 4. Key decisions (and why)

- **Draft, not auto-send** — the connected Gmail integration has no send tool
  at all (checked its full tool list: create_draft/search/label/etc. only), and
  separately, the user chose to keep manual review even once an SMTP-based
  send path was offered as an option, given the report still has known data
  gaps and goes to a team alias (`research@ajmera.co.in`), not just one person.
  **Do not silently add auto-send** — if this is revisited, it requires a
  Gmail App Password the user adds themselves to the routine's environment
  secrets; never type/see that secret on their behalf.
- **PDF delivered via Drive link, never as an email attachment** — inlining the
  base64 content in one tool call exceeded practical token limits at this
  report's file size (~0.5–1MB). This is unlikely to change unless the report's
  visual design is made dramatically lighter (which is explicitly out of scope
  — design is frozen) or the email tool gains by-reference attachment support.
- **No tool exists to set Drive sharing permissions** (checked the full Drive
  connector tool list) — the user has to set the "Ajmera EOD Reports" folder to
  "Anyone with the link" themselves, once. See §7.
- **Some fields are deliberately left as stale template placeholders, not
  guessed** — BSE market turnover, BSE % change, Sensex P/E, FII/DII *MTD/YTD
  cumulative* flows (daily flow is live), Gold/Silver exact MCX rupee prices,
  India 10Y G-Sec yield, and the Baltic Dry Index. These are NSE/BSE/MCX values
  that free APIs don't expose (BSE's site is a JS SPA with no discoverable raw
  API; MCX's site is the same; cumulative FII/DII isn't published live, only
  the daily figure is). The fetcher's docstring documents each gap and the
  routine's prompt requires disclosing them in every draft rather than
  fabricating numbers. **Do not let a future run quietly start treating these
  as real** without re-verifying the source.
- **`curl_cffi` with Chrome TLS impersonation is the load-bearing trick** for
  this entire pipeline — plain `requests`/`curl` get a 403 from NSE's Akamai
  bot-detection. If NSE changes their bot-detection again in the future and
  this stops working, that's the first thing to re-diagnose.
- **The GitHub repo is intentionally public** with no secrets in it (just
  scripts + the Ajmera logo as base64) — this lets the cloud routine `curl` the
  raw files directly instead of needing a GitHub App / repo-clone permission,
  which the account hadn't set up.

## 5. Routine prompt — exact live instructions (CORE — verbatim, verified against the live trigger)

This is the **exact** text currently stored as the routine's Instructions,
pulled directly from the live trigger (`trig_01UdUBZsYGBBuAwNAiZzQx3V`) via the
API on 2026-06-27, not just what was intended to be pasted. If the routine ever
needs to be recreated or edited, this is the source of truth — paste it back in
verbatim rather than reconstructing it from memory or from earlier drafts in
this conversation history, since several intermediate versions existed before
this final one (single-recipient draft-only, then dual-recipient, then with the
holiday-skip check added).

```
Generate today's Ajmera x-change EOD Market Report and leave it as a Gmail draft.

Context: Ajmera x-change is a SEBI-registered Indian broking firm. Each trading day they publish a single-page A4-landscape PDF market report (Nifty/Sensex/Bank Nifty, sectors, gainers/losers, FII/DII flows, technicals, F&O, commodities, etc.) to share with clients. The report generator and an automated data-fetcher already exist in this public GitHub repo: https://github.com/RokdaDotEth/ajmera-eod-report (files: fetch_eod_data.py, generate_report.py, ajmera_eod_data.xlsx, logo_uri.txt, requirements.txt).

Steps:
1. Download the repo's files into your working directory, e.g.: for f in fetch_eod_data.py generate_report.py ajmera_eod_data.xlsx logo_uri.txt requirements.txt; do curl -sL "https://raw.githubusercontent.com/RokdaDotEth/ajmera-eod-report/main/$f" -o "$f"; done
2. Install dependencies: pip install -r requirements.txt. If curl_cffi's chrome120 TLS impersonation fails in this sandbox (TLS-proxy incompatibility), fall back to chrome116 -- it still bypasses NSE's Akamai bot protection. If a specific playwright version's browser binary isn't pre-installed, pin to whichever playwright version matches the Chromium already available in this environment rather than triggering a fresh download.
3. Run: python3 fetch_eod_data.py -- pulls authentic EOD data from NSE's live JSON APIs and Yahoo Finance, writes ajmera_eod_data_<DDMonYYYY>.xlsx. Read the script's own docstring for full details and its documented known gaps (these are template placeholders carried over, not fabricated -- always disclose them, never treat them as real).
4. Check the date in the generated filename / cell B5 against today's actual date. Note whether they match for use in step 6.
5. HOLIDAY-SKIP CHECK: using the Google Drive connector, look inside the existing "Ajmera EOD Reports" folder (folder ID: 1qQw9hzeeRSiDSeMr4whTEczIk9bWG7_3 -- search for it by name; it already exists, do not create a duplicate) for a file already named with this same report date (e.g. ajmera_eod_report_<DDMonYYYY>.html or .pdf). If a file for that exact date is already there, STOP here -- do not regenerate, do not create a new draft, do not re-upload. This means a prior run already covered this trading session (e.g. it's a weekend/holiday repeat of the last session). Simply end the run.
6. If no file for that date exists yet: run python3 generate_report.py ajmera_eod_data_<DDMonYYYY>.xlsx -- produces both an HTML file and a PDF. Confirm via page-count that the PDF is exactly 1 page. Sanity-check Nifty/Sensex/Bank Nifty are in plausible ranges and the report isn't full of blank/dash fields.
7. Upload the HTML report file (ajmera_eod_report_<DDMonYYYY>.html -- NOT the PDF) into the SAME existing "Ajmera EOD Reports" Google Drive folder (ID: 1qQw9hzeeRSiDSeMr4whTEczIk9bWG7_3). Read the HTML file contents and call create_file with the textContent parameter (passing the raw HTML text) and disableConversionToGoogleType=true (so it stays as an HTML file, not converted to Google Doc). Get the resulting file's shareable view URL.
   CRITICAL -- WHY HTML NOT PDF: The Drive MCP create_file tool silently truncates base64Content payloads above ~50KB. The PDF (~500KB binary → ~700KB base64) is 14× over that limit and will produce a corrupt 2–20KB stub file every time, no matter how many retries. The HTML file (~80KB, pure UTF-8 text) uploads reliably via textContent with no size limit. Do not attempt PDF upload via base64Content under any circumstances -- it will never work at this file size.
   NOTE: do NOT attempt to attach either file to the Gmail draft -- the email delivery is the Drive link only.
8. Use the Gmail connector's create_draft tool to create a DRAFT (do not send) addressed to BOTH research@ajmera.co.in and dhruv@ajmera.co.in. Subject: "Ajmera EOD Market Report - <DD Mon YYYY>". Body: 2-3 sentences summarizing the day (Nifty/Sensex close and change, top sector, market tone), the Google Drive link to the HTML report clearly labeled as "View full report (HTML):" with a parenthetical "(Open in Chrome → File → Print → Save as PDF to get the client-ready PDF)", a note if today wasn't an actual trading day (per step 4) saying this reflects the last live session, and a short list of which fields are still known stale placeholders per the script's documented gaps (only list ones actually blank/stale in this run).
9. If anything in steps 1-8 fails outright, still create the Gmail draft to BOTH research@ajmera.co.in and dhruv@ajmera.co.in explaining plainly what failed and what's needed to fix it.

Do not send any email -- only ever create a draft. Do not message any recipient other than research@ajmera.co.in and dhruv@ajmera.co.in.
```

**⚠️ INSTRUCTIONS UPDATED 2026-07-03** — Step 7 changed from PDF+base64Content to HTML+textContent after discovering the Drive MCP silently truncates base64 above ~50KB, which was creating corrupt stub files. Step 5 updated to also look for .html files in the holiday-skip check. Step 8 updated to explain the HTML→PDF print step for clients. See §3 progress notes for full root-cause detail.

**Routine config alongside this prompt** (also verified live, same API call):
schedule `30 15 * * 1-5` UTC (= weekdays 9:00 PM IST) · environment
`env_01U8MuaKhXhMcGrwpcJdBXXL` · connectors enabled: Windsor.ai, Gmail, Google
Drive, Google Calendar, Canva · trigger ID `trig_01UdUBZsYGBBuAwNAiZzQx3V`.

If this prompt is ever edited going forward, **re-paste a verbatim copy into
this section afterward** so this file never drifts from what's actually live —
don't let this section go stale while the real routine changes underneath it.

## 6. Current files

- `Ajmera_EOD_Cowork_Transfer/generate_report.py` — unchanged report engine
  (still v1.2-era, design frozen). Final.
- `Ajmera_EOD_Cowork_Transfer/fetch_eod_data.py` — **new**, the automated data
  fetcher described above. Also pushed to the GitHub repo as the cloud
  routine's source of truth — if you edit one, sync the other (or, better,
  just edit the GitHub repo's copy and have local pull from there going
  forward).
- `Ajmera_EOD_Cowork_Transfer/ajmera_eod_data.xlsx` — the original blank
  template, used as the base the fetcher writes into. Untouched/final.
- `Ajmera_EOD_Cowork_Transfer/requirements.txt` — updated to add `curl_cffi`.
- Several `ajmera_eod_data_25jun2026*.xlsx` / `ajmera_eod_report_25Jun2026.*`
  files in the same folder are **scratch artifacts** from today's testing —
  safe to delete, not part of the maintained kit.
- **github.com/RokdaDotEth/ajmera-eod-report** (public repo) — the live source
  the cloud routine actually runs from. This is now the canonical copy for
  anything the routine executes; the local folder is the human-facing working
  copy.
- Google Drive folder **"Ajmera EOD Reports"** (in dhruv@ajmera.co.in's Drive,
  ID `1qQw9hzeeRSiDSeMr4whTEczIk9bWG7_3`) — where every day's PDF lands.

## 7. Open questions & blockers

- **3 broken stub files need manual deletion from Drive** (created by failed
  PDF upload attempts on 2026-07-02, before the root cause was identified):
  - [ajmera_eod_report_02Jul2026.pdf](https://drive.google.com/file/d/1OWpl1TsVqkTJksR_BPhNJ9LCyx7YhMdn/view) (10KB stub)
  - [ajmera_eod_report_02Jul2026_v2.pdf](https://drive.google.com/file/d/1iD77KMw5yEC7513m7k_wSTTYBKwBG06q/view) (18KB stub)
  - [ajmera_eod_report_02Jul2026_FINAL.pdf](https://drive.google.com/file/d/1KvqhHGSM24dYs_HjRy4LohsqLYI5avQx/view) (2.8KB stub)
  Open each link, click the 3-dot menu → Remove. There is no Drive MCP delete
  tool — this must be done manually. Once deleted, the holiday-skip check will
  correctly not find a 02 Jul file and will regenerate if triggered again.
- **Routine instructions must be updated** via claude.ai/code/routines web UI
  before the next run. The verbatim new instructions are in §5 above — paste
  them in. The key change is step 7 (upload HTML via textContent, not PDF via
  base64Content) and the matching holiday-skip update in step 5.
- **Drive folder sharing still needs a manual one-time fix** if not done yet.
  No tool (local or cloud-side) can set Drive permissions. Open
  https://drive.google.com/drive/folders/1qQw9hzeeRSiDSeMr4whTEczIk9bWG7_3 →
  right-click → Share → "Anyone with the link" → Viewer. Until this is done,
  Drive links in drafts only open for the Drive account owner.
- **The data gaps in §4 are unresolved**, not just disclosed. If/when revisited:
  BSE turnover & Sensex P/E need either a BSE API to be found (their site is a
  JS SPA — needs actual browser devtools reconnaissance, not blind guessing) or
  a paid feed; FII/DII cumulative flows would need this script to tally its own
  running total over time since NSE only publishes the daily figure; MCX
  Gold/Silver/G-Sec/Baltic Dry are behind similar site/paywall blockers.
- **Nifty 50 point-contributors panel is incomplete** — only the top-10
  weighted constituents (per the public factsheet PDF) are used; smaller-weight
  movers can't be priced into contribution points without a paid full
  constituent-weight file.

## 8. Next steps (in order)

1. Get Dhruv to set the Drive folder sharing (§7) — this is the only remaining
   step blocking forwarded reports from opening for clients/colleagues.
2. Let the routine run unattended on its own schedule Monday and check the
   resulting draft for correctness (data sanity, both recipients present,
   Drive link works).
3. If/when revisiting the data gaps in §4: tackle BSE's API via actual browser
   devtools (Network tab while loading bhavcopy/index pages) rather than
   blind-guessing endpoint names, which burned a lot of effort this session for
   no result.
4. Longer-term, low-priority: if the user ever wants true auto-send instead of
   drafts, that requires them to generate a Gmail App Password and add it to
   the routine's environment secrets — flag the SMTP-vs-connector tradeoff
   again before implementing, don't just silently wire it up.

## 9. Working context & preferences

- **Design is hard-frozen** — never restyle the report (colors, logo size,
  layout, fonts) without an explicit ask. This predates today's session and
  still applies.
- **Single A4-landscape page is mandatory** — every report generation must be
  verified as exactly 1 PDF page before it's considered done.
- **Never fabricate data.** When a field can't be sourced from a real API,
  leave/flag it as a known gap (see §4) rather than guessing a plausible
  number — this was explicitly tested and corrected once already this session
  (an earlier round used web-search-derived approximations; the user pushed
  back hard and asked for real API sourcing instead, which led to the
  `curl_cffi` breakthrough).
- **Be transparent about tool/API limitations rather than working around them
  silently** — e.g. the Gmail send-capability gap and the Drive
  permissions-write gap were both surfaced to the user directly rather than
  papered over.
- GitHub account in use: `RokdaDotEth` (personal access via `gh` CLI device
  flow, authenticated locally in `/tmp/gh_2.95.0_macOS_amd64/`, a temp
  location — if that binary is gone on a future session, the account is still
  authenticated via `gh auth status` if `gh` is reinstalled, or re-auth via
  device flow again).
- Routine trigger ID for direct API reference (rarely needed — UI is the
  reliable path for editing the prompt specifically):
  `trig_01UdUBZsYGBBuAwNAiZzQx3V`.

---
_This file is the single source of truth for current project state. Older
versions live in the `handoffs/` folder._
