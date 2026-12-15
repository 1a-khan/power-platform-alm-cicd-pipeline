# Power Platform ALM: CI/CD pipeline for a Tally + Power Automate solution

Room booking request process: Tally form → Power Automate → Dataverse → approval → result email, with error log.
Form, data model and flows live in Git and move from Dev to Staging through GitHub Actions, with versioning, roll-forward rollback and a secret scan on every push.

## What this project shows

| Before | Here |
|---|---|
| **Tally forms had no version control.** Changes were made directly in the editor: no history, no review, no way back | **Form as code.** The form is built from `tally/build_form.py`, reviewed as a diff and deployed by script. Dev and Staging get the same `form.json`. Changes made in the editor are found with `export.py` and `compare.py` |
| **Power Platform solutions were moved by hand** in the GUI: export, download, import | **Migration through GitHub.** The solution is exported from Dev into a pull request, reviewed, merged, and then imported into Staging as a managed solution |

**Scope:** the pipeline covers Dev → Staging. There is no production environment, because of license limits in this test project. Production would be a further deploy stage with its own settings, secrets and approval; that stage is not built here.

**Status:** the Dev and Staging environments were shut down on 15 December 2026, and the pipeline is switched off. The repo shows the finished state; running it again needs new environments and the setup described under [Pipeline](#pipeline-dev--staging). Screenshots of the running project: [docs/screenshots.md](docs/screenshots.md).

## Process

```mermaid
flowchart LR
    U([Applicant]) -->|fills in| T[Tally form]
    T -->|webhook + secret| F1[Flow: Antrag Eingang]
    F1 -->|validate, deduplicate| D[(Dataverse<br/>raum_antrag)]
    D -->|≤ 100 people| S[Sachbearbeitung<br/>back office app]
    D -->|> 100 people| L[Leitung<br/>decision by email link]
    S --> R[Flow: Ergebnis senden]
    L --> R
    R -->|result email| U
    F1 -.->|on error| E[(Fehlerprotokoll)]
```

How a request is decided (≤ 100 people: Sachbearbeitung in the back office; > 100: Leitung by email link) and what happens on errors: [docs/process.md](docs/process.md).

## Structure

| Path | Content |
|---|---|
| `tally/` | Tally form as JSON plus deploy/export scripts |
| `solution/` | Power Platform solution, exported from Dev by the pipeline |
| `dataverse/schema/` | The Web API requests that created the data model (record, not a deploy source) |
| `.github/workflows/` | Pipeline Dev → Staging |
| `deploy/` | Staging settings (placeholders) and teams |
| `tools/` | Pipeline helpers: Dataverse Web API, sanitizer, confidential-data check |
| `docs/` | [Process and decision logic](docs/process.md), [data model](docs/datamodel.md), [making a change: Dev → Staging](docs/change-process.md) |

## Setup

1. Copy `.env.example` to `.env` and add the Tally API key.

## Tally form

The form lives in Git, not only in Tally:

| File | Purpose |
|---|---|
| `tally/build_form.py` | Source of truth: pages, fields, validation, conditional logic, summary page |
| `tally/form.json` | Generated API payload (`python3 tally/build_form.py`) |
| `tally/deploy.py` | Creates the form on the first run, afterwards replaces it. `--target dev` (default) or `--target staging`. Saves the live form to `tally/export/backups/` before each update |
| `tally/test_receiver.py` | Tests the flows in Dev end to end: webhooks to the receiver flow, and (tests 9–10) the decision by email link and in the back office up to the result mail (`python3 tally/test_receiver.py --list`) |
| `tally/export.py` | Saves the live form to `tally/export/form.live.json`, to catch changes made in the Tally editor |
| `tally/compare.py` | Lists question differences between the live form and the code, after a change in the Tally editor |

Block IDs are stable between builds, so the field keys in the webhook payload don't change.

Step by step for form, data model and flow changes: [docs/change-process.md](docs/change-process.md).

## Pipeline: Dev → Staging

Data model: [docs/datamodel.md](docs/datamodel.md) (Mermaid diagram). How to make and roll out a change: [docs/change-process.md](docs/change-process.md).

```mermaid
flowchart TB
    subgraph DEV["raum-dev (Dev, unmanaged)"]
        MK[Change tables, columns, flows<br/>in the solution Raumvergabe]
    end
    subgraph GH["GitHub"]
        EX["export-solution.yml (manual)<br/>export via Dataverse Web API · pac unpack<br/>sanitize · version 1.0.0.run"]
        PR[Pull request<br/>readable XML/JSON diff]
        CK{"check-public.yml<br/>check_public.py + gitleaks"}
        MG[Merge to main]
        DP["deploy-staging.yml<br/>version 1.0.run.attempt · pack managed<br/>settings from GitHub secrets"]
    end
    subgraph STG["raum-staging (managed)"]
        BK[Backup, optional]
        IM[Import via Dataverse Web API]
        TM[Create missing owner teams]
        TF[Deploy Tally staging form<br/>same form.json]
    end
    MK --> EX --> PR --> CK
    CK -->|pass| MG --> DP --> BK --> IM --> TM --> TF
    CK -->|finding| X[Blocked]
```

| File | Purpose |
|---|---|
| `.github/workflows/export-solution.yml` | Exports from Dev, unpacks into `solution/`, sets version `1.0.0.<run>` in the files, opens a pull request |
| `.github/workflows/deploy-staging.yml` | Sets version `1.0.<run>.<attempt>`, packs the managed solution, backs up raum-staging (if enabled), imports the solution through the Dataverse Web API (`tools/dataverse.py`) with the settings file, creates missing teams, then deploys the Tally Staging form |
| `tools/dataverse.py` | Solution export and import through the Dataverse Web API, signed in as the app (client credentials) |
| `deploy/teams.json` | Owner teams with their security roles. Teams are data, not solution components, so the deploy creates them after the import if they are missing |
| `deploy/staging.settings.json` | Environment variable values and connection references for Staging. Secrets and email addresses are placeholders, filled in at runtime from GitHub |

The deploy workflow is off until the repository variable `PIPELINE_ENABLED` is `true`.

**Why the Web API and not the Microsoft actions or pac:** the powerplatform-actions and
`pac auth create` look up the environment through the Power Platform admin API. A service
principal may only call it when it is registered as a management app, which needs a tenant
admin role. The Web API only needs the app as application user in each environment, so
export and import go through `tools/dataverse.py`. Packing and unpacking run offline with pac.

### Rollback

- **Form:** `git revert` the commit; the pipeline deploys the previous `form.json` again.
- **Solution:** a managed solution cannot be imported at a lower version than the one
  installed. A rollback is therefore a `git revert` deployed as a *new, higher* version
  (roll forward). The deploy workflow sets a new version on every run for this reason.
- **Data:** `stage-and-upgrade` deletes removed columns including their data. With the
  repository variable `PP_BACKUP_ENABLED=true`, the deploy workflow backs up raum-staging
  before every import ("Before Raumvergabe 1.0.x.y"). This needs the app registered as a
  Power Platform management app (`pac admin application register`, tenant admin right).
  Without it, back up raum-staging by hand in the admin center before merging.
  Restore in the Power Platform admin center if data was lost.
- **Schema changes:** add-only first. Remove a field in two releases: stop using it,
  then delete the column later.

Needed once before it runs:

- Entra ID app registration with client secret, added as application user in raum-dev and raum-staging
- GitHub variables: `PP_APP_ID`, `PP_TENANT_ID`, `PP_DEV_URL`, `PP_STAGING_URL`, `TALLY_FORM_ID_STAGING`, `PIPELINE_ENABLED`, `STAGING_ADMIN_EMAIL`, `STAGING_APPROVER_LEITUNG`, `STAGING_APPROVER_SACHBEARBEITUNG`, `STAGING_BACKOFFICE_URL`, `STAGING_CONN_OUTLOOK`, `STAGING_CONN_DATAVERSE` (connection IDs in raum-staging)
- GitHub secrets: `PP_CLIENT_SECRET`, `TALLY_API_KEY`, `TALLY_WEBHOOK_SECRET_STAGING`, `STAGING_ENTSCHEIDUNG_URL` and `STAGING_ENTSCHEIDUNG_POST_URL` (trigger URLs of the flows "Entscheidung per Link" and "Entscheidung speichern" in raum-staging, known after the first import)
- GitHub environment `staging`
- Connections (Outlook, Dataverse) in raum-staging, their IDs as GitHub variables (connection references `raum_RaumvergabeOutlook`, `new_sharedcommondataserviceforapps_c2204`)
- After the first import: flows switched on, Staging form webhook set to the Staging flow URL

## Public repo: no confidential data

This repo is public. Secrets, real email addresses, tenant and environment IDs stay out of it:

| Safeguard | What it does |
|---|---|
| `.env`, `.gitignore` | Keys, webhook URLs, secrets and local notes never get committed |
| `deploy/staging.settings.json` | Contains placeholders; the pipeline fills them in from GitHub variables and secrets |
| `tools/sanitize_solution.py` | Runs after every solution export. Power Automate caches environment variable values inside the flow definition; this blanks the Tally secret and email addresses before they reach Git |
| `tools/check_public.py` | Fails on email addresses, environment URLs, signed trigger URLs and API keys. Runs in the export workflow and on every push |
| gitleaks (`check-public.yml`) | Scans the whole Git history for generic secrets (cloud keys, tokens, private keys) on every push and pull request |
| `.pre-commit-config.yaml` | Runs gitleaks and `check_public.py` locally before each commit (`pip install pre-commit && pre-commit install`) |
| GitHub push protection | Blocks a push that contains a known secret format before it reaches the repo |

