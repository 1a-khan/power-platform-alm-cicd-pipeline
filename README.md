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
2. Never commit secrets: `.env` is ignored by Git.
