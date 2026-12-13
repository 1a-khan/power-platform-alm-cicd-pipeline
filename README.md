# Raumvergabe – Testprojekt

Room booking request process: Tally form → Power Automate → Dataverse → approval → result email, with error log.

## Structure

| Path | Content |
|---|---|
| `tally/` | Tally form as JSON plus deploy/export scripts |
| `solution/` | Power Platform solution, unpacked with `pac solution clone` / `sync` |
| `.github/workflows/` | Deployment Dev → Staging → Production |

## Setup

1. Copy `.env.example` to `.env` and add the Tally API key.

## Tally form

The form lives in Git, not only in Tally:

| File | Purpose |
|---|---|
| `tally/build_form.py` | Source of truth: pages, fields, validation, conditional logic, summary page |
| `tally/form.json` | Generated API payload (`python3 tally/build_form.py`) |
| `tally/deploy.py` | Creates the form on the first run, afterwards replaces it (`python3 tally/deploy.py`) |
| `tally/export.py` | Saves the live form to `tally/export/form.live.json`, to catch changes made in the Tally editor |

Block IDs are stable between builds, so the field keys in the webhook payload don't change.

