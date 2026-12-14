# Making a change: Dev → Staging

How a change to the form, the data model or a flow gets from Dev (init-demo) to Staging
(init-staging), and how to undo it. Data model overview: [datamodel.md](datamodel.md); process and
decision logic: [process.md](process.md).

```mermaid
flowchart LR
    subgraph Dev["Dev (init-demo)"]
        A["Change tables / flows<br/>in the solution"]
        B["Change the form in<br/>tally/build_form.py"]
        C["Test: test_receiver.py<br/>+ one form submission"]
    end
    subgraph Git["GitHub"]
        D["Export workflow<br/>→ pull request"]
        E["Review + merge"]
    end
    subgraph Staging["Staging (init-staging)"]
        F["Deploy workflow:<br/>import → teams → Tally form"]
        G["One manual test"]
    end
    A --> C
    B --> C
    C --> D --> E --> F --> G
```

## Rules

1. **Dev is where changes are made; Staging is never edited by hand.** Everything reaches
   Staging through a merged pull request.
2. **The field `name` is the contract** between Tally, the flow and Dataverse. Never rename it;
   a new name is a new field. Change only the visible title.
3. **Add first, remove later.** New columns and fields are optional. Removing a field takes two
   releases: first stop using it, later delete the column.
4. **Data model and flow go out together with the form**, in one pull request, so the flow
   always knows a field before the form sends it.
5. **Back up Staging before every merge** (see step 7 below).

## The steps

| # | Step | Where / command |
|---|---|---|
| 1 | Change tables, columns, choices, flows | Maker portal, init-demo, **opened from the solution "Raumvergabe"** (otherwise the change is not exported) |
| 2 | Change the form | `tally/build_form.py`, then `python3 tally/build_form.py` and `python3 tally/deploy.py --target dev` |
| 3 | Test in Dev | `python3 tally/test_receiver.py`, plus one submission through the Dev form |
| 4 | Export the solution | `gh workflow run export-solution.yml -f message="what changed"` (or Actions → "Export solution from Dev" → Run workflow). Creates a pull request `Solution export: …` |
| 5 | Add the form change to the same pull request | `git fetch && git checkout export/run-<n>`, commit `tally/build_form.py` and `tally/form.json`, push |
| 6 | Review | Pull request diff: does it contain only what you meant to change? The check "Check for confidential data" must be green |
| 7 | Back up Staging | Power Platform admin center → Environments → init-staging → Backup + Restore → Create backup (the automatic backup needs a tenant admin right, see README) |
| 8 | Merge | Merge the pull request by hand. `deploy-staging` then runs on its own: version number → managed package → import (stage and upgrade) → teams → Tally Staging form |
| 9 | Check Staging | Run finished green; "Tägliche Eskalation" still **Off**; one form submission through the Staging form (each flow run in Staging costs money) |

The export never merges anything by itself. Nothing reaches Staging until you merge.

## Changing the form

The form is code: [`tally/build_form.py`](../tally/build_form.py) is the source, the rest is
generated or downloaded.

| File | What it is | Made by |
|---|---|---|
| `tally/build_form.py` | The form: pages, questions, validation, logic, summary page | You (edit it) |
| `tally/form.json` | The API payload built from it | `python3 tally/build_form.py` |
| `tally/export/form.live.json` | A snapshot of the live **Dev** form as Tally has it | `python3 tally/export.py` |

`deploy.py --target dev` sends `form.json` to Tally and **replaces** the Dev form with it (a
copy of the previous live form goes to `tally/export/backups/`). After that, the live form and
the code are the same; `export.py` again would produce a snapshot of exactly that.

### Option A: change the code directly (preferred)

Add or remove a `question(...)` / `options(...)` call in `build_form.py` (plus a
`summary_line(...)` for page 4), then build, deploy to Dev, test.

### Option B: try it in the Tally editor first

Good for trying out wording or layout. The editor version is a draft; the code decides.

```bash
python3 tally/export.py     # download the live Dev form
python3 tally/compare.py    # what is different from the code, question by question
```

`compare.py` prints for example:

```
+ ADDED in Tally   'Anzahl Tische' (INPUT_NUMBER, page 2, ...)
- MISSING in Tally 'organisation' (INPUT_TEXT, page 1)
~ CHANGED 'telefon' title: code 'Telefon' -> live 'Telefonnummer'
```

Make the same change in `build_form.py`, then `build_form.py` + `deploy.py --target dev`, and
`compare.py` again (it should say "No differences").

Why deploy again even though the change is already live: the editor gives new questions and
options **random IDs**, `build_form.py` gives **fixed IDs**. Only the deployed code version has
the IDs Staging will get. If the flow maps option IDs (Veranstaltungsart, Kommerziell), adjust
it **after** this deploy. Also give every new question a short field `name` in `build_form.py`;
without it Tally sends the visible title as the field key.

### New question checklist

1. Dataverse: new **optional** column in the solution (init-demo).
2. Flow "Antrag Eingang (Tally)": read it with the field name (`/r/f[label="<name>"]/value`) and
   map it to the column. A missing field gives an empty value, so the flow works before and
   after the form change.
3. Form: `question(...)` in `build_form.py` + `summary_line(...)` on page 4.
4. `tally/test_receiver.py`: add the field to the test payload if a test should cover it.
5. Steps 2–9 above.

## Changing the data model

**Where:** in the maker portal (make.powerapps.com → init-demo → Solutions → Raumvergabe), or
through the Dataverse Web API with the header `MSCRM.SolutionUniqueName: Raumvergabe` (how the
model was first built, see [`dataverse/schema/`](../dataverse/schema/)).

**Not with pac:** the Power Platform CLI moves solutions (export, import, pack, unpack); it has
no commands to create or change tables and columns. Editing the unpacked XML in `solution/` by
hand and importing it is possible but error-prone; don't.

**What the export contains:** the complete definition of every table, column, choice and
relationship in the solution. The import brings Staging to exactly that state.

| Change in Dev | In Staging after the import | Existing records |
|---|---|---|
| New column | Added | Empty in the new column |
| Display name, description, max length | Updated | Unchanged (the logical name stays) |
| New choice value | Added | Unchanged |
| **Column deleted** | **Deleted** (stage and upgrade) | **Data in that column is lost** → backup, two releases |
| Choice value deleted | Deleted | Rows keep the number but it has no label → convert the data first |
| Column type changed | Not possible (also not in Dev) → new column + data migration | — |

The import never creates, changes or deletes **records**. Data moves neither from Dev to Staging
nor back. Converting existing data (e.g. splitting one field into two) needs a one-off migration
(script or flow) between two releases. **Configuration data** that the flows need, like the
teams, is created by the deploy from [`deploy/teams.json`](../deploy/teams.json).

## Rollback

| Layer | How |
|---|---|
| Form | `git revert` the commit and merge; the deploy puts the previous form on Staging. Dev: `deploy.py --target dev` from the previous commit, or a file from `tally/export/backups/` |
| Solution | Managed solutions cannot be downgraded. `git revert` and merge: the deploy installs the old content as a **new, higher** version (roll forward) |
| Data | Restore the Staging backup from step 7 in the admin center |

Order: form first, then solution. Submissions in between are not lost: Tally retries a failed
webhook, and the duplicate check on the submission ID makes retries safe.

## Tools

| Tool | What it does | Who runs it |
|---|---|---|
| `tally/build_form.py` | Builds `tally/form.json` from the code | You |
| `tally/deploy.py` | Replaces the Dev (`--target dev`) or Staging form with `form.json`; `--webhook` creates the webhook once | You (Dev), the deploy workflow (Staging) |
| `tally/export.py` | Downloads the live Dev form to `tally/export/form.live.json` | You |
| `tally/compare.py` | Lists question differences between the live form and the code | You |
| `tally/test_receiver.py` | Sends test webhooks to the **Dev** receiver flow: secret check, routing, duplicates, errors, mail error (1–8), and the full decision path to the result mail: approval by email link (9), rejection in the back office (10). 9–10 need the app sign-in and the decision URLs in `.env` | You |
| `tools/dataverse.py` | Talks to Dataverse as the app through the Web API: `export` (from Dev), `import` (into Staging, with the Staging values and connections), `ensure-teams` | The workflows |
| `tools/sanitize_solution.py` | Blanks values Power Automate caches in the flow files (Tally secret, email addresses, signed URLs) | The export workflow |
| `tools/check_public.py` | Fails if a file contains real email addresses, environment URLs, `sig=` URLs, API keys or terms from the local `.public-denylist` | The workflows, and you before a commit |
| `deploy/staging.settings.json` | Staging values for environment variables and connection references; placeholders filled from GitHub secrets and variables at deploy time | The deploy workflow |
| `deploy/teams.json` | Teams and their security roles | The deploy workflow |

## First deployment to a new environment

Trigger URLs only exist after the flows are imported, so the first rollout takes two passes:

1. Application user for the app in the new environment; Outlook and Dataverse connections,
   shared with the app; GitHub variables and secrets (URLs as placeholders); a Tally form for
   that environment (`deploy.py --target <env>` once, locally).
2. First deploy → flows exist.
3. Copy the trigger URLs of "Antrag Eingang (Tally)" (→ `.env`, then
   `deploy.py --target <env> --webhook`), "Entscheidung per Link" and "Entscheidung speichern"
   (→ GitHub secrets) and the back-office app URL (→ GitHub variable).
4. Deploy again → the environment variables get the real URLs.
5. Turn "Tägliche Eskalation" off where runs cost money.
