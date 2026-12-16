# Set up the IPO pipeline as Claude Code cloud scheduled tasks

These run on Anthropic's cloud, so no office PC needs to stay on. Each run clones this
repo, runs `setup.sh` (cached), follows `CLAUDE.md`, and writes to Drive.

## 1. The repo

The pipeline lives in `RokdaDotEth/ajmera-eod-report`, in its own folder
`ipo-pipeline/`, on the branch `claude/ipo-pipeline`. Nothing else in that repo is
changed, and the branch is never merged into `main`. Each run switches to that branch
itself (the prompts say how) and pushes its state (`data/`, `state/`) back to it.
If you ever add a rule on GitHub that protects `claude/` branches, runs can't save state.

## 2. Make a cloud environment just for this

At claude.ai/code, add an environment named `ipo-pipeline`:

* **Setup script**: paste the contents of `ipo-pipeline/setup.sh`. Keep this a separate
  environment from the one your War Chest task uses, so neither changes the other.
* **Network access**: Limited, with **Allow package managers** ticked, plus these
  allowed domains so data gathering can reach the sources:
  `nseindia.com`, `www.nseindia.com`, `bseindia.com`, `www.bseindia.com`,
  `sebi.gov.in`, `www.sebi.gov.in`, `chittorgarh.com`, `www.chittorgarh.com`,
  `ipoji.com`, `www.ipoji.com`, `trendlyne.com`, `www.5paisa.com`, `www.kotakneo.com`.
  Google's APIs (`*.googleapis.com`, `accounts.google.com`) are already on the
  default allowlist. NSE in particular often refuses automated requests; the playbook
  then falls back to other sources and notes it.
* **Environment variables** (for `scripts/drive_upload.py`, which uploads the PNG and
  PDF files): either
  * `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `GOOGLE_OAUTH_REFRESH_TOKEN`
    made with an OAuth client in a Google Cloud project you control, scope
    `https://www.googleapis.com/auth/drive`, signed in as the Drive owner; files are
    then owned by that account, with no sharing needed; or
  * `GOOGLE_SERVICE_ACCOUNT_JSON`; then the IPO folder must be shared with the service
    account's address (Editor), which is a sharing decision for you to make.

  Anyone who uses this environment can read its variables, so keep it a personal
  environment that only you use. Claude Code's network secrets can't hold these,
  because Google's access tokens expire every hour and must be refreshed by the script.

Test once: start a cloud session in this environment on the repo, switch to the
`claude/ipo-pipeline` branch and run `python3 ipo-pipeline/scripts/drive_upload.py check`. It should print the Drive account's address.

## 3. Connectors

Connect at claude.ai/customize/connectors (they belong to your claude.ai account):
**Google Drive**, **Google Sheets** and **Gmail** (Gmail is only read, for the CRM
lot-table and research mails). In each scheduled task, remove every other connector.

## 4. Create the two scheduled tasks

At claude.ai/code/routines (or `/schedule` in Claude Code), create both with the repo,
the `ipo-pipeline` environment and the three connectors. Paste the prompt file's
text into the task's prompt box (a run reads the repo only after it starts).

| Task | Prompt | Cron (UTC, five fields) | Same with a time zone prefix |
| --- | --- | --- | --- |
| IPO pipeline: monthly | `ipo-pipeline/prompts/monthly-routine.md` | `37 3 1 * *` (1st of the month, 9:07 AM IST) | `CRON_TZ=Asia/Kolkata 7 9 1 * *` |
| IPO pipeline: market day | `ipo-pipeline/prompts/market-day-routine.md` | `7 13 * * 1-5` (weekdays, 6:37 PM IST) | `CRON_TZ=Asia/Kolkata 37 18 * * 1-5` |

Times are a few minutes past the hour because runs set exactly on the hour can start
late. The weekday evening run catches price bands announced that day, so collateral is
usually ready one to three working days before the issue opens. Use **Run now** once
on each task to test.

## 5. Things to know

* **Usage**: scheduled runs use your Claude plan's usage, the same as Claude Code
  sessions you run yourself. They don't use Claude Duet's free credit. If the plan's
  usage limit is reached, runs are refused until it resets, unless usage credits are
  turned on (claude.ai/settings/usage).
* **Research preview**: Claude Code's cloud scheduled tasks are a research preview,
  so behaviour and limits can change. On Team or Enterprise plans an admin must have
  the scheduled tasks setting on.
* **Runs act as you**: Drive files and commits from a run show as your account.
* **A run can stop to ask**: runs start in auto mode, but a blocked step can leave a
  permission prompt waiting in the run's session. Check the task's run history.
* **GitHub connection**: if it lapses, runs are skipped, and after 72 hours the task
  turns itself off until you reconnect.
* **Nothing leaves Drive**: the tasks never mail, share or post. Sending collateral to
  compliance, research and marketing stays a step you approve.
