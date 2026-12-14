"""Build tally/form.json, the Tally API payload for the form
"Antrag auf Nutzung eines Veranstaltungsraums".

This file is the source of truth. Run it after every change:

    python3 tally/build_form.py

Block UUIDs are derived from fixed names (uuid5), so they stay the same
between builds. That keeps the field keys in the Tally webhook stable, and
the Power Automate flow can rely on them.
"""

import json
import uuid
from pathlib import Path

NAMESPACE = uuid.UUID("5d3c7a52-4f0e-4d61-9a43-6f1c2b8e9a10")
OUT = Path(__file__).with_name("form.json")

FORM_TITLE = "Antrag auf Nutzung eines Veranstaltungsraums"

VERANSTALTUNGSARTEN = [
    "Vortrag/Lesung",
    "Workshop/Seminar",
    "Versammlung/Sitzung",
    "Kulturveranstaltung",
    "Ausstellung",
    "Sonstiges",
]

blocks = []
questions = {}  # key -> {"group": groupUuid, "type": questionType, "title": label}


def uid(name):
    return str(uuid.uuid5(NAMESPACE, name))


def add(name, type_, group_type, payload, group=None):
    blocks.append(
        {
            "uuid": uid(name),
            "type": type_,
            "groupUuid": group or uid(name + ":group"),
            "groupType": group_type,
            "payload": payload,
        }
    )


def heading(key, text):
    add(f"heading:{key}", "HEADING_2", "HEADING_2", {"html": text})


def text(key, html, hidden=False):
    payload = {"html": html}
    if hidden:
        payload["isHidden"] = True
    add(f"text:{key}", "TEXT", "TEXT", payload)


def page_break(index, is_first=False, is_last=False, thank_you=False):
    add(
        f"page:{index}",
        "PAGE_BREAK",
        "PAGE_BREAK",
        {
            "index": index,
            "isFirst": is_first,
            "isLast": is_last,
            "isThankYouPage": thank_you,
            "isQualifiedForThankYouPage": False,
        },
    )


def question(key, label, type_, payload, hidden=False):
    """A question is a TITLE block followed by its input block."""
    title_payload = {"html": label}
    if hidden:
        title_payload["isHidden"] = True
        payload["isHidden"] = True
    add(f"q:{key}:title", "TITLE", "QUESTION", title_payload)
    payload = {"name": key, **payload}
    add(f"q:{key}:input", type_, type_, payload)
    questions[key] = {"group": uid(f"q:{key}:input:group"), "type": type_, "title": label}


def options(key, label, option_type, group_type, texts, required=True, extra=None):
    """Choice question: a TITLE block and one block per option, all options in one group."""
    add(f"q:{key}:title", "TITLE", "QUESTION", {"html": label})
    group = uid(f"q:{key}:options")
    for i, t in enumerate(texts):
        payload = {
            "name": key,
            "index": i,
            "isFirst": i == 0,
            "isLast": i == len(texts) - 1,
            "isRequired": required,
            "text": t,
            **(extra or {}),
        }
        add(f"q:{key}:option:{t}", option_type, group_type, payload, group=group)
    questions[key] = {"group": group, "type": option_type, "title": label, "mention_type": group_type}


def field(key, mention=False):
    """Field reference. Conditional logic needs the option type (MULTIPLE_CHOICE_OPTION);
    a summary mention needs the group type (MULTIPLE_CHOICE), else it shows option IDs."""
    q = questions[key]
    return {
        "uuid": q["group"],
        "type": "INPUT_FIELD",
        "questionType": q.get("mention_type", q["type"]) if mention else q["type"],
        "blockGroupUuid": q["group"],
        "title": q["title"],
    }


def summary_line(key, label, default="–"):
    """A TEXT block that shows the answer to an earlier question (Tally mention)."""
    mention_uuid = uid(f"mention:{key}")
    html = f'<b>{label}:</b> <span class="mention" data-uuid="{mention_uuid}">@{questions[key]["title"]}</span>'
    add(f"summary:{key}", "TEXT", "TEXT", {"html": html})
    # Tally keeps all mentions of the form in the FORM_TITLE block.
    blocks[0]["payload"].setdefault("mentions", []).append(
        {"uuid": mention_uuid, "field": field(key, mention=True), "defaultValue": default}
    )


# --- Page 1: Antragsteller:in -------------------------------------------------

add("form-title", "FORM_TITLE", "FORM_TITLE", {"title": FORM_TITLE, "html": FORM_TITLE})
text(
    "intro",
    "Mit diesem Formular beantragen Sie die Nutzung eines Veranstaltungsraums. "
    "Pflichtfelder sind markiert. Sie können jederzeit zur vorherigen Seite zurückgehen.",
)
heading("p1", "1. Antragsteller:in")
question("name", "Name", "INPUT_TEXT", {"isRequired": True, "placeholder": "Vor- und Nachname"})
question("email", "E-Mail", "INPUT_EMAIL", {"isRequired": True, "placeholder": "name@beispiel.de"})
question(
    "telefon",
    "Telefon",
    "INPUT_PHONE_NUMBER",
    {"isRequired": True, "internationalFormat": True, "defaultCountryCode": "DE"},
)
question("organisation", "Organisation (optional)", "INPUT_TEXT", {"isRequired": False})

# --- Page 2: Veranstaltung -----------------------------------------------------

page_break(1, is_first=True)
heading("p2", "2. Veranstaltung")
question("titel", "Titel der Veranstaltung", "INPUT_TEXT", {"isRequired": True})
question(
    "datum",
    "Datum",
    "INPUT_DATE",
    {"isRequired": True, "format": "dd.MM.yyyy", "disableDays": ["IN_THE_PAST"], "startWeekOn": "1"},
)
question("uhrzeit_von", "Uhrzeit von", "INPUT_TIME", {"isRequired": True})
question("uhrzeit_bis", "Uhrzeit bis", "INPUT_TIME", {"isRequired": True})
text("zeit-hinweis", "<b>Bitte prüfen:</b> Die Endzeit liegt vor der Startzeit.", hidden=True)
add(
    "logic:zeit",
    "CONDITIONAL_LOGIC",
    "CONDITIONAL_LOGIC",
    {
        "logicalOperator": "AND",
        "conditionals": [
            {
                "uuid": uid("logic:zeit:if"),
                "type": "SINGLE",
                "payload": {
                    "field": field("uhrzeit_bis"),
                    "comparison": "IS_BEFORE",
                    "value": field("uhrzeit_von"),
                },
            }
        ],
        "actions": [
            {"uuid": uid("logic:zeit:show"), "type": "SHOW_BLOCKS", "payload": {"showBlocks": [uid("text:zeit-hinweis")]}}
        ],
    },
)
question(
    "personenzahl",
    "Erwartete Personenzahl",
    "INPUT_NUMBER",
    {"isRequired": True, "hasMinNumber": True, "minNumber": 1, "hasMaxNumber": True, "maxNumber": 10000},
)
options("veranstaltungsart", "Veranstaltungsart", "DROPDOWN_OPTION", "DROPDOWN", VERANSTALTUNGSARTEN)

# --- Page 3: Zusatzangaben -----------------------------------------------------

page_break(2)
heading("p3", "3. Zusatzangaben")
options("kommerziell", "Kommerzielle Veranstaltung", "MULTIPLE_CHOICE_OPTION", "MULTIPLE_CHOICE", ["Ja", "Nein"])
question(
    "eintrittspreis",
    "Eintrittspreis",
    "INPUT_NUMBER",
    {
        "isRequired": True,
        "hasMinNumber": True,
        "minNumber": 0,
        "format": "EURO",
        "decimalSeparator": ",",
        "thousandsSeparator": ".",
    },
    hidden=True,
)
add(
    "logic:kommerziell",
    "CONDITIONAL_LOGIC",
    "CONDITIONAL_LOGIC",
    {
        "logicalOperator": "AND",
        "conditionals": [
            {
                "uuid": uid("logic:kommerziell:if"),
                "type": "SINGLE",
                "payload": {
                    "field": field("kommerziell"),
                    "comparison": "IS",
                    "value": uid("q:kommerziell:option:Ja"),
                },
            }
        ],
        "actions": [
            {
                "uuid": uid("logic:kommerziell:show"),
                "type": "SHOW_BLOCKS",
                "payload": {"showBlocks": [uid("q:eintrittspreis:title"), uid("q:eintrittspreis:input")]},
            }
        ],
    },
)
question(
    "programm",
    "Programm (optional)",
    "FILE_UPLOAD",
    {
        "isRequired": False,
        "hasMultipleFiles": False,
        "hasMaxFileSize": True,
        "maxFileSize": 10,
        "maxFileSizeUnit": "MB",
        "allowedFiles": {
            "application/*": [".pdf", ".doc", ".docx", ".odt"],
            "image/*": [".jpg", ".jpeg", ".png"],
        },
    },
)
text(
    "datenschutz",
    "<b>Datenschutzhinweis (Art. 13 DSGVO, Demo)</b><br>"
    "Verantwortlich: Musterbehörde, Raumvergabe (fiktiv). "
    "Zweck: Bearbeitung Ihres Antrags auf Raumnutzung. "
    "Rechtsgrundlage: Art. 6 Abs. 1 lit. e DSGVO. "
    "Speicherdauer: bis 6 Monate nach der Veranstaltung, danach Löschung. "
    "Sie haben das Recht auf Auskunft, Berichtigung, Löschung, Einschränkung und Beschwerde bei der Aufsichtsbehörde.",
)
options(
    "datenschutz",
    "Datenschutz",
    "CHECKBOX",
    "CHECKBOXES",
    ["Ich habe den Datenschutzhinweis zur Kenntnis genommen."],
)

# --- Page 4: Zusammenfassung ---------------------------------------------------

page_break(3, is_last=True)
heading("p4", "4. Zusammenfassung")
text("summary-intro", "Bitte prüfen Sie Ihre Angaben. Über „Zurück“ können Sie sie ändern.")
summary_line("name", "Name")
summary_line("email", "E-Mail")
summary_line("telefon", "Telefon")
summary_line("organisation", "Organisation")
summary_line("titel", "Titel")
summary_line("datum", "Datum")
summary_line("uhrzeit_von", "Uhrzeit von")
summary_line("uhrzeit_bis", "Uhrzeit bis")
summary_line("personenzahl", "Personenzahl")
summary_line("veranstaltungsart", "Veranstaltungsart")
summary_line("kommerziell", "Kommerziell")
summary_line("eintrittspreis", "Eintrittspreis")

# --- Thank-you page ------------------------------------------------------------

page_break(4, thank_you=True)
text(
    "danke",
    "<b>Vielen Dank, Ihr Antrag ist eingegangen.</b><br>"
    "Sie erhalten in Kürze eine Eingangsbestätigung mit Ihrer Vorgangsnummer per E-Mail.",
)

form = {
    "status": "PUBLISHED",
    "blocks": blocks,
    "settings": {
        "language": "de",
        "hasProgressBar": True,
        "hasPartialSubmissions": False,
        "saveForLater": False,
    },
}

uuids = [b["uuid"] for b in blocks]
assert len(uuids) == len(set(uuids)), "duplicate block uuid"
OUT.write_text(json.dumps(form, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(f"{OUT.name}: {len(blocks)} blocks, {len(questions)} questions")
