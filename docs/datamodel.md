# Data model (Dataverse)

Process and decision logic: [process.md](process.md).

Three custom tables in the solution `Raumvergabe` (publisher prefix `raum`, choice values
start at `880390000`). The source of truth is the exported solution in
[`solution/Raumvergabe/`](../solution/Raumvergabe/); this page is an overview of it.

```mermaid
erDiagram
    RAUM_ANTRAG ||--o{ RAUM_BENACHRICHTIGUNG : "raum_antrag (parental: delete cascades)"
    RAUM_ANTRAG |o--o{ RAUM_FEHLERPROTOKOLL : "raum_antrag (optional: delete removes link)"
    TEAM ||--o{ RAUM_ANTRAG : "ownerid (Team Leitung / Team Sachbearbeitung)"
    SYSTEMUSER |o--o{ RAUM_ANTRAG : "raum_entschiedenvon (back office decision)"

    RAUM_ANTRAG {
        guid raum_antragid PK
        string raum_vorgangsnummer "autonumber RAUM-yyyy-nnnn"
        string raum_tallysubmissionid UK "alternate key, duplicate check"
        string raum_antragstellername "required"
        string raum_email "required"
        string raum_telefon "required"
        string raum_organisation
        string raum_titel "required"
        datetime raum_beginn "required"
        datetime raum_ende "required"
        int raum_personenzahl "required"
        choice raum_veranstaltungsart "required"
        bool raum_kommerziell
        decimal raum_eintrittspreis
        file raum_programm "max 10 MB"
        datetime raum_datenschutzbestaetigtam "required"
        string raum_datenschutzversion
        choice raum_status "Antragsstatus, required"
        choice raum_zustaendigkeit
        choice raum_benachrichtigungsstatus
        choice raum_entscheidungsquelle
        string raum_entscheidungstoken "one-time link token"
        datetime raum_tokengueltigbis
        bool raum_tokenbenutzt
        datetime raum_entschiedenam
        guid raum_entschiedenvon FK "systemuser"
        string raum_entschiedenvonemail "approver via email link"
        text raum_kommentar
        datetime raum_loeschdatum "Ende + 6 months"
        guid ownerid FK "team"
    }

    RAUM_BENACHRICHTIGUNG {
        guid raum_benachrichtigungid PK
        guid raum_antrag FK "required"
        choice raum_typ "Benachrichtigungstyp, required"
        choice raum_status "Benachrichtigungsstatus, required"
        int raum_versuche
        datetime raum_gesendetam
        string raum_nachrichtenid "autonumber MAIL-nnnnnn"
    }

    RAUM_FEHLERPROTOKOLL {
        guid raum_fehlerprotokollid PK
        string raum_fehlerid "autonumber ERR-nnnnnn"
        datetime raum_zeitpunkt "required"
        guid raum_antrag FK "optional"
        string raum_flow "required"
        string raum_flowrunlink "link to the failed run"
        string raum_fehlercode "SPEICHERN, VERARBEITUNG, VALIDIERUNG, MAIL"
        text raum_fehlertext
        bool raum_erledigt
    }

    TEAM {
        guid teamid PK
        string name
    }

    SYSTEMUSER {
        guid systemuserid PK
        string fullname
    }
```

## Tables

| Table | Purpose | Ownership |
|---|---|---|
| `raum_antrag` (Antrag) | One room booking request, created by the receiver flow from the Tally webhook | User or team. The flow assigns it to **Team Leitung** (more people than `raum_Personengrenze`) or **Team Sachbearbeitung** |
| `raum_benachrichtigung` (Benachrichtigung) | One row per email the child flow "Mail senden" tries to send: type, status, attempts | User or team; deleted with its Antrag |
| `raum_fehlerprotokoll` (Fehlerprotokoll) | One row per error a flow caught, with a link to the failed run. Read by the daily escalation | Organization (everyone with the role can see all errors) |

## Choices (global)

| Choice | Values |
|---|---|
| Antragsstatus (`raum_antragsstatus`) | Eingegangen 880390000, In Prüfung 880390001, Freigegeben 880390002, Abgelehnt 880390003 |
| Benachrichtigungsstatus (`raum_benachrichtigungsstatus`) | Ausstehend 880390000, Gesendet 880390001, Fehler 880390002 |
| Benachrichtigungstyp (`raum_benachrichtigungstyp`) | Eingangsbestätigung 880390000, Ergebnis 880390001, Admin-Info 880390002, Entscheidungsanfrage 880390003 |
| Zuständigkeit (`raum_zustaendigkeit`) | Sachbearbeitung 880390000, Leitung 880390001 |
| Entscheidungsquelle (`raum_entscheidungsquelle`) | Backoffice 880390000, E-Mail-Link 880390001 |
| Veranstaltungsart (`raum_veranstaltungsart`) | Vortrag/Lesung 880390000, Workshop/Seminar 880390001, Versammlung/Sitzung 880390002, Kulturveranstaltung 880390003, Ausstellung 880390004, Sonstiges 880390005 |

`raum_status` on Antrag uses Antragsstatus; `raum_benachrichtigungsstatus` on Antrag and
`raum_status` on Benachrichtigung both use Benachrichtigungsstatus.

## Design notes

- **Duplicate protection:** `raum_tallysubmissionid` is an alternate key. Tally retries a
  webhook after an error; the flow finds the existing row and answers `duplicate`.
- **Deleting an Antrag** deletes its Benachrichtigungen (parental relationship) but keeps its
  Fehlerprotokoll entries (only the link is removed), so the error history survives.
- **Data protection:** `raum_loeschdatum` (end of the event + 6 months) marks when a request
  may be deleted. `raum_datenschutzbestaetigtam` and `raum_datenschutzversion` record the
  consent.
- **Decision by email link:** the approver is not a Dataverse user, so `raum_entschiedenvon`
  (lookup) stays empty; `raum_entschiedenvonemail` and `raum_entscheidungsquelle` record who
  decided. The token is single use (`raum_tokenbenutzt`) and expires (`raum_tokengueltigbis`).
- **Teams are data, not solution components.** The deploy creates them in each environment
  from [`deploy/teams.json`](../deploy/teams.json).
- **Environment variables** (not tables, but part of the model): `raum_Personengrenze`,
  `raum_AdminEmail`, `raum_ApproverLeitung`, `raum_ApproverSachbearbeitung`,
  `raum_TallySecret`, `raum_EntscheidungUrl`, `raum_EntscheidungPostUrl`, `raum_BackofficeUrl`.
