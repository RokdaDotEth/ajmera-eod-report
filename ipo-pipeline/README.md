# Ajmera X-Change IPO pipeline

Facts-only IPO collateral, built automatically:

* a monthly list of upcoming IPOs, each with its own Drive folder and master sheet
  (figures cross-checked across sources, mismatches flagged, source of each figure noted);
* on the market day the price band is out: an Instagram post (1080x1080), a story
  (1080x1920), a three-page IPO note (PDF) and a WhatsApp message, in Ajmera X-Change
  night-mode branding, each version kept in the IPO's folder;
* tick boxes for Compliance OK and Research OK, and a Feedback cell, in each master sheet.

The collateral never rates an issue or tells anyone to apply or avoid. Nothing is sent,
shared or posted automatically.

* How a run works: `CLAUDE.md`
* Setting it up as Claude Code cloud scheduled tasks: `docs/SETUP.md`
* Routine prompts: `prompts/`

Quick local test (needs Python 3.11+ and `requirements.txt`):

```
python3 scripts/check_ipo.py data/anjali-labtech.json
python3 scripts/render_ipo.py data/anjali-labtech.json --version 99
```

Fonts: Inter and Inter Display (SIL Open Font License). Logo: Ajmera X-Change, for
internal use.
