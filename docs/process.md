# Process: from the request to the decision

What happens after someone submits the form "Antrag auf Nutzung eines Veranstaltungsraums":
who decides, which emails go out, and what happens when something fails.
Data model: [datamodel.md](datamodel.md). Releasing changes: [change-process.md](change-process.md).

```mermaid
flowchart TD
    A["Tally form submitted"] --> B["Flow 'Antrag Eingang (Tally)'<br/>checks X-Tally-Secret, saves the Antrag<br/>(status Eingegangen)"]
    B --> C["Answer to Tally: 200 + Vorgangsnummer"]
    C --> E{"Personenzahl<br/>> Personengrenze (100)?"}
    E -- "no (≤ 100)" --> F["Owner: Team Sachbearbeitung<br/>Status: In Prüfung"]
    E -- "yes (> 100)" --> G["Owner: Team Leitung<br/>Status: In Prüfung"]
    F --> D["Confirmation email to the applicant<br/>(Eingangsbestätigung, with Vorgangsnummer)"]
    G --> D
    D --> E2{"Leitung?"}
    E2 -- "no" --> H["Info email to Sachbearbeitung<br/>with link to the back office (no buttons)"]
    E2 -- "yes" --> T["One-time token, valid 7 days"] --> I["Email 'Freigabe erforderlich' to Leitung<br/>with a button"]
    H --> J["Back office app: set Status<br/>Freigegeben / Abgelehnt (+ comment), save"]
    I --> K["Decision page (GET): summary + comment field"]
    K --> L["Button Freigeben / Ablehnen (POST)<br/>token used → link invalid"]
    J --> M["Flow 'Ergebnis senden'<br/>(trigger: Status changed to Freigegeben/Abgelehnt)"]
    L --> M
    M --> N["Result email to the applicant<br/>(freigegeben / abgelehnt + comment)"]
```

## Who decides

| Personenzahl | Responsible | Email they get | Where they decide | Recorded |
|---|---|---|---|---|
| **≤ 100** | Sachbearbeitung (Team Sachbearbeitung) | "Neuer Antrag RAUM-…": info with a link to the back office app, **no buttons** | In the app "Raumvergabe Backoffice": open the Antrag → **Status** Freigegeben or Abgelehnt, optional comment → Save | Entscheidungsquelle **Backoffice**, Entschieden von = the signed-in user, Entschieden am |
| **> 100** | Leitung (Team Leitung) | "Freigabe erforderlich: Antrag RAUM-…" with a **button** | On the decision page behind the button: comment → **Freigeben** / **Ablehnen** | Entscheidungsquelle **E-Mail-Link**, Entschieden von (E-Mail) = Leitung approver address, Entschieden am, Token benutzt |

- The limit is the environment variable `raum_Personengrenze` (100). The rule is **more than**
  the limit, so exactly 100 people goes to the Sachbearbeitung.
- Each Antrag is **owned** by the responsible team, so the security roles decide who sees it in
  the app.
- This meets "decision by button **or** status field" from the brief: button for the Leitung,
  status field for the Sachbearbeitung.

**Why two ways:** the Sachbearbeitung handles requests every day and works in the app (lists,
filters, audit history). The Leitung only decides the rare large events; one click in the email
is enough and needs no app or licence. No Approvals connector: approvers there must be users in
the tenant who answer in Outlook or Teams; the link works for any email address, including an
external one, and the decision stays in our own data model.

## The email decision link

- The button opens the flow **"Entscheidung per Link"** (GET) with `token=<guid>`. Opening the
  link **only shows** the request (summary, comment field, two buttons); it changes nothing.
  Mail scanners that open links therefore cannot decide by accident.
- The buttons post to the flow **"Entscheidung speichern"** (POST), which stores the decision and
  marks the token as used.
- The link is valid only if: exactly one Antrag has this token, the token is not used, not
  expired (7 days) and the Antrag is still **In Prüfung**. In every other case the page says
  "Link ungültig", the same page for every reason (no hints for guessing).
- A decision made in the back office first also makes the link invalid (status no longer
  In Prüfung).

## Emails

All emails go through the child flow **"Mail senden"**, which logs each one as a
Benachrichtigung (type, status, attempts).

| Email | To | When | Type |
|---|---|---|---|
| Eingangsbestätigung | Applicant | Right after the request is saved | 880390000 |
| Info "Neuer Antrag" | Sachbearbeitung (`raum_ApproverSachbearbeitung`) | ≤ 100 people | Admin-Info 880390002 |
| "Freigabe erforderlich" | Leitung (`raum_ApproverLeitung`) | > 100 people | Entscheidungsanfrage 880390003 |
| Ergebnis | Applicant | After either decision | 880390001 |
| "Mailversand fehlgeschlagen" | Admin (`raum_AdminEmail`) | An email could not be sent | — |
| "Raumvergabe: offene Punkte" | Admin | Daily 07:00, if anything is open | — |

## When something fails

| Where | What happens | Visible as |
|---|---|---|
| Wrong or missing `X-Tally-Secret` | HTTP 401, nothing stored | Flow run "Cancelled" |
| Saving fails (e.g. invalid number) | HTTP 500 → **Tally retries** the webhook; error logged | Fehlerprotokoll `SPEICHERN` |
| Same submission again (retry) | Found by Tally submission ID, HTTP 200 `duplicate`, nothing new | — |
| End time before start time | Request still stored and routed; error logged for a clerk to check | Fehlerprotokoll `VALIDIERUNG` |
| Routing or anything after the answer to Tally | Logged, admin email; the Antrag stays and is found by the escalation | Fehlerprotokoll `VERARBEITUNG` |
| An email cannot be sent | 2 retries; Benachrichtigung **Fehler**, Antrag Benachrichtigungsstatus **Fehler**, admin email; the process continues | Fehlerprotokoll `MAIL` |
| A request waits too long | Daily escalation to the admin: open errors, requests **In Prüfung for more than 3 days**, failed emails | Admin email |

So no request can get lost silently: it is either stored (and every later error is logged and
escalated), or Tally retries until it is.

For tests and demos, a title containing `#mailfehler` forces the mail error path in Dev
(`tally/test_receiver.py`, test 8). In production this switch would be removed or tied to an
environment variable.

## Tested by

`python3 tally/test_receiver.py` (Dev): 3 and 4 routing, 9 approval by email link up to the
result email, 10 rejection in the back office up to the result email, 1/2/5/6/7/8 security,
duplicates and error handling.
