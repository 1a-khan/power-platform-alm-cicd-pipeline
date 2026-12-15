# Screenshots

The running project on 14–15 December 2026.

The environments were called `init-demo` and `init-staging` at that time. The repo now uses the
neutral names `raum-dev` and `raum-staging`, so the names were edited in the screenshots to
match. The flow owner and the old publisher name are covered, and some pictures are cropped.

## Pipeline

**Deploy runs to Staging**

![Deploy to Staging: list of runs](project-screenshots/01a-github-staging-runs.jpg)

**One deploy run:** version, pack, settings, import, teams, Tally form. The automatic backup is
skipped because it needs a tenant admin right (see [README](../README.md#rollback)).

![Steps of deploy run 11](project-screenshots/01b-github-staging-run-11-job.jpg)

**Export from Dev**

![Export run 6](project-screenshots/01c-github-dev-export-run-6.jpg)

**The export as a pull request:** the solution change as a readable diff

![Pull request 2, files changed](project-screenshots/01d-github-pr-2-files-changed.jpg)

## Power Platform

**Dev: unmanaged solution**

![Unmanaged solution in Dev](project-screenshots/03a-dev-unmanaged-solution.jpg)

**Staging: managed solution,** version 1.0.11.1 from deploy run 11

![Managed solution in Staging](project-screenshots/02-staging-managed-solution.jpg)

**The six flows**

![Cloud flows in Dev](project-screenshots/03b-dev-six-cloud-flows.jpg)

**Flow "Antrag Eingang (Tally)":** check the secret, save, answer Tally, then process. Saving and
processing each have their own error branch.

![Flow Antrag Eingang in the designer](project-screenshots/03c-dev-flow-antrag-eingang.jpg)

**Back office app** with test requests

![Back office app](project-screenshots/03d-dev-backoffice-requests.jpg)

## Tally form

![Form editor, page 1](project-screenshots/04a-tally-dev-editor-page-1.jpg)

![Form editor, summary page](project-screenshots/04b-tally-dev-editor-summary.jpg)
