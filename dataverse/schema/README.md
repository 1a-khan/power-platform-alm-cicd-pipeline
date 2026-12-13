# Dataverse data model: creation requests

The 54 Dataverse Web API requests that created the data model in the Dev
environment (init-demo) on 13.12.2026, in the order they were sent. Each file
holds the method, the path (relative to `/api/data/v9.2/`) and the request body.
Every request was sent with the header `MSCRM.SolutionUniqueName: Raumvergabe`,
so each component belongs to the solution.

| Files | Content |
|---|---|
| 01–06 | Global choices (Antragsstatus, Benachrichtigungsstatus, Benachrichtigungstyp, Zuständigkeit, Veranstaltungsart, Entscheidungsquelle) |
| 07–35 | Table Antrag: columns, lookup to User, alternate key on Tally Submission ID |
| 36–41 | Table Benachrichtigung, parental relationship to Antrag |
| 42–49 | Table Fehlerprotokoll, relationship to Antrag (delete: remove link) |
| 50–54 | Environment variables (no secret values; real email addresses replaced by example.org addresses) |

This is a record of how the model was built. The source for deployments is
the solution in `solution/Raumvergabe/` (exported by the pipeline). Changes
after 13.12.2026 show up there, not here.

Planned change after these requests:

- Fehlerprotokoll: raise the Flow-Run-Link max length from 100 to 1000 (run URLs are about 150 characters).
