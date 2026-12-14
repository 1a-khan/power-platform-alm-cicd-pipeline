"""Send test webhooks to the receiver flow "Antrag Eingang (Tally)" in Dev (init-demo).

    python3 tally/test_receiver.py              # all tests
    python3 tally/test_receiver.py --only 1,5   # some tests
    python3 tally/test_receiver.py --list       # show the tests

Dev only, by design: reads TALLY_WEBHOOK_URL_DEV and TALLY_WEBHOOK_SECRET_DEV
from .env. There is no Staging option (Staging runs cost money and are tested
once through the pipeline). The URL and the secret are never printed.

Tests 3-7 need a real webhook body from the Dev form, with mock data only:
open a run of the flow in init-demo, copy the trigger body, and save it as

    tally/fixtures/submission.local.json   (ignored by Git)

Every test sends a copy with a new submission ID, so it creates a new Antrag.
Mails go to the address in the fixture; set TALLY_TEST_EMAIL in .env to
override it with your own address.

Tests 9 and 10 follow a request through the decision to the result mail, and
tests 3 and 4 also check the routing. They read Dataverse in init-demo as the
pipeline app and call the decision flows like the mail button does. They need
in .env (never printed):

    PP_DEV_URL, PP_TENANT_ID, PP_APP_ID, PP_CLIENT_SECRET   (app sign-in, Dev)
    RAUM_ENTSCHEIDUNG_URL_DEV       trigger URL of "Entscheidung per Link"
    RAUM_ENTSCHEIDUNG_POST_URL_DEV  trigger URL of "Entscheidung speichern"

Without them, 9 and 10 are skipped and 3/4 only check the HTTP answer.
"""

import argparse
import copy
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from tally_api import load_env

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import dataverse  # noqa: E402  (Web API helpers shared with the pipeline)

FIXTURE = Path(__file__).parent / "fixtures" / "submission.local.json"

# Tally sends each field's name from build_form.py as "label"
LABEL_PERSONEN = "personenzahl"
LABEL_VON = "uhrzeit_von"
LABEL_BIS = "uhrzeit_bis"
LABEL_EMAIL = "email"
LABEL_TITEL = "titel"


def post(url, payload, secret=None):
    headers = {"Content-Type": "application/json", "User-Agent": "receiver-flow-test/1.0"}
    if secret is not None:
        headers["X-Tally-Secret"] = secret
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    started = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            status, raw = resp.status, resp.read()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read()
    seconds = time.monotonic() - started
    try:
        body = json.loads(raw) if raw else None
    except ValueError:
        body = raw.decode("utf-8", "replace")[:200]
    return status, body, seconds


def field(payload, label):
    for f in payload["data"]["fields"]:
        if f.get("label") == label:
            return f
    sys.exit(f"Field with label '{label}' not found in the fixture. Did a field name in build_form.py change?")


def fresh(fixture, env, n):
    """Copy of the fixture with new IDs, so the flow treats it as a new submission."""
    p = copy.deepcopy(fixture)
    tag = f"TEST-{int(time.time())}-{n}"
    p["eventId"] = tag
    p["data"]["submissionId"] = tag
    p["data"]["responseId"] = tag
    if env.get("TALLY_TEST_EMAIL"):
        field(p, LABEL_EMAIL)["value"] = env["TALLY_TEST_EMAIL"]
    return p


def stored(status, body):
    """200 with a case number means the Antrag was really stored (Phase C response)."""
    return status == 200 and isinstance(body, dict) and body.get("status") == "ok" and bool(body.get("vorgangsnummer"))


def with_people(p, count):
    field(p, LABEL_PERSONEN)["value"] = count
    return p


# Choice values (see docs/datamodel.md)
IN_PRUEFUNG, FREIGEGEBEN, ABGELEHNT = 880390001, 880390002, 880390003
SACHBEARBEITUNG, LEITUNG = 880390000, 880390001
QUELLE_BACKOFFICE, QUELLE_LINK = 880390000, 880390001
TYP_ERGEBNIS, MAIL_GESENDET = 880390001, 880390001
DV_KEYS = ("PP_DEV_URL", "PP_TENANT_ID", "PP_APP_ID", "PP_CLIENT_SECRET")
LINK_KEYS = ("RAUM_ENTSCHEIDUNG_URL_DEV", "RAUM_ENTSCHEIDUNG_POST_URL_DEV")


class Dev:
    """Read and update Dataverse in init-demo as the pipeline app."""

    def __init__(self, env):
        for k in DV_KEYS[1:]:
            os.environ[k] = env[k]
        self.url = env["PP_DEV_URL"]
        self.token, self.token_time = None, 0

    def _token(self):
        if time.time() - self.token_time > 1800:
            self.token, self.token_time = dataverse.get_token(self.url), time.time()
        return self.token

    def get(self, path):
        return dataverse.get(self.url, self._token(), path)

    def patch(self, path, body):
        return dataverse.call(self.url, self._token(), path, body, method="PATCH")

    def antrag(self, nummer):
        rows = self.get(
            "raum_antrags?$select=raum_antragid,raum_status,raum_zustaendigkeit,raum_entscheidungstoken,"
            "raum_entscheidungsquelle,raum_tokenbenutzt,raum_entschiedenam,raum_entschiedenvonemail"
            f"&$filter=raum_vorgangsnummer eq '{nummer}'")["value"]
        return rows[0] if rows else None

    def ergebnis_status(self, antrag_id):
        rows = self.get(
            "raum_benachrichtigungs?$select=raum_status"
            f"&$filter=_raum_antrag_value eq {antrag_id} and raum_typ eq {TYP_ERGEBNIS}")["value"]
        return rows[0]["raum_status"] if rows else None


def wait_until(read, ready, timeout=180, step=5):
    """Poll read() until ready(value); the flows run asynchronously after the HTTP answer."""
    deadline = time.monotonic() + timeout
    value = read()
    while not ready(value) and time.monotonic() < deadline:
        time.sleep(step)
        value = read()
    return value


def page(url, token, form=None):
    """Open a decision page like the mail button (GET) or the form button (POST)."""
    full = url + ("&" if "?" in url else "?") + "token=" + urllib.parse.quote(token)
    data = urllib.parse.urlencode(form).encode() if form else None
    req = urllib.request.Request(full, data=data, method="POST" if form else "GET",
                                 headers={"User-Agent": "receiver-flow-test/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


def invalid(html):
    return "ungültig" in html or "ung&uuml;ltig" in html


def main():
    parser = argparse.ArgumentParser(description="Test the receiver flow in Dev (init-demo).")
    parser.add_argument("--only", help="comma-separated test numbers, e.g. 1,5")
    parser.add_argument("--list", action="store_true", help="list the tests and exit")
    args = parser.parse_args()

    tests = [
        (1, "No secret header", "401, no Antrag"),
        (2, "Wrong secret", "401, no Antrag"),
        (3, "Normal case, 50 people", "200 ok with Vorgangsnummer, Team Sachbearbeitung, confirmation mail"),
        (4, "Leitung case, 150 people", "200 ok with Vorgangsnummer, Team Leitung"),
        (5, "Same submission twice", "first 200 ok, second 200 duplicate, one Antrag"),
        (6, "End time before start time", "200 ok with Vorgangsnummer, Fehlerprotokoll VALIDIERUNG"),
        (7, "Broken field (Personenzahl 'abc')", "500, Fehlerprotokoll SPEICHERN, no Antrag"),
        (8, "Mail error forced (#mailfehler in title)", "200 ok with Vorgangsnummer, Benachrichtigung Fehler, Fehlerprotokoll MAIL, admin mail"),
        (9, "Freigabe by email link, 150 people", "Leitung, token; decision page; Freigegeben via E-Mail-Link; result mail Gesendet; link then invalid"),
        (10, "Ablehnung in the back office, 50 people", "Sachbearbeitung; status set to Abgelehnt; Entscheidungsquelle Backoffice; result mail Gesendet"),
    ]
    if args.list:
        for n, name, expected in tests:
            print(f"{n}. {name}  →  expected: {expected}")
        return
    selected = {int(x) for x in args.only.split(",")} if args.only else {n for n, _, _ in tests}

    env = load_env()
    url, secret = env.get("TALLY_WEBHOOK_URL_DEV"), env.get("TALLY_WEBHOOK_SECRET_DEV")
    if not url or not secret:
        sys.exit("TALLY_WEBHOOK_URL_DEV and TALLY_WEBHOOK_SECRET_DEV are needed in .env")

    dv = Dev(env) if all(env.get(k) for k in DV_KEYS) else None
    links = all(env.get(k) for k in LINK_KEYS)
    if not dv and selected & {9, 10}:
        print(f"Note: tests 9 and 10 need {', '.join(DV_KEYS)} in .env; skipped.\n")
        selected -= {9, 10}
    if not links and 9 in selected:
        print(f"Note: test 9 needs {', '.join(LINK_KEYS)} in .env; skipped.\n")
        selected.discard(9)

    fixture = json.loads(FIXTURE.read_text(encoding="utf-8")) if FIXTURE.exists() else None
    if fixture is None and selected - {1, 2}:
        print(f"Note: {FIXTURE.relative_to(Path.cwd()) if FIXTURE.is_relative_to(Path.cwd()) else FIXTURE} "
              "is missing, so only tests 1 and 2 run.\n")
        selected &= {1, 2}
    minimal = {"eventId": "TEST-auth", "eventType": "FORM_RESPONSE", "data": {"submissionId": "TEST-auth", "fields": []}}

    results = []

    def check(n, name, status, body, seconds, ok):
        mark = "PASS" if ok else "FAIL"
        results.append(ok)
        print(f"[{mark}] {n}. {name}: HTTP {status} {json.dumps(body, ensure_ascii=False)} ({seconds:.1f}s)")

    for n, name, expected in tests:
        if n not in selected:
            continue
        if n == 1:
            s, b, t = post(url, minimal)
            check(n, name, s, b, t, s == 401)
        elif n == 2:
            s, b, t = post(url, minimal, secret="wrong-" + str(int(time.time())))
            check(n, name, s, b, t, s == 401)
        elif n in (3, 4):
            people, zust = (50, SACHBEARBEITUNG) if n == 3 else (150, LEITUNG)
            s, b, t = post(url, with_people(fresh(fixture, env, n), people), secret)
            ok = stored(s, b)
            if ok and dv:  # routing runs after the HTTP answer: check it in Dataverse
                a = wait_until(lambda: dv.antrag(b["vorgangsnummer"]),
                               lambda a: a and a["raum_status"] == IN_PRUEFUNG)
                ok = bool(a) and a["raum_status"] == IN_PRUEFUNG and a["raum_zustaendigkeit"] == zust
                b = {**b, "routed": "Leitung" if a and a["raum_zustaendigkeit"] == LEITUNG
                     else "Sachbearbeitung" if a and a["raum_zustaendigkeit"] == SACHBEARBEITUNG else "not routed"}
            check(n, name, s, b, t, ok)
        elif n == 5:
            p = with_people(fresh(fixture, env, n), 20)
            s1, b1, t1 = post(url, p, secret)
            s2, b2, t2 = post(url, p, secret)
            ok = stored(s1, b1) and s2 == 200 and isinstance(b2, dict) and b2.get("status") == "duplicate"
            check(n, name, f"{s1}/{s2}", [b1, b2], t1 + t2, ok)
        elif n == 6:
            p = with_people(fresh(fixture, env, n), 30)
            field(p, LABEL_VON)["value"], field(p, LABEL_BIS)["value"] = "20:00", "18:00"
            s, b, t = post(url, p, secret)
            check(n, name, s, b, t, stored(s, b))
        elif n == 7:
            s, b, t = post(url, with_people(fresh(fixture, env, n), "abc"), secret)
            check(n, name, s, b, t, s == 500)
        elif n == 8:
            p = with_people(fresh(fixture, env, n), 40)
            field(p, LABEL_TITEL)["value"] = "Testveranstaltung #mailfehler"
            s, b, t = post(url, p, secret)
            check(n, name, s, b, t, stored(s, b))
        elif n == 9:
            started = time.monotonic()
            p = with_people(fresh(fixture, env, n), 150)
            field(p, LABEL_TITEL)["value"] = "Testveranstaltung Freigabe per Link"
            s, b, t = post(url, p, secret)
            steps = {"stored": stored(s, b)}
            if steps["stored"]:
                nummer = b["vorgangsnummer"]
                a = wait_until(lambda: dv.antrag(nummer),
                               lambda a: a and a["raum_status"] == IN_PRUEFUNG and a["raum_entscheidungstoken"])
                steps["Leitung + token"] = bool(a and a["raum_zustaendigkeit"] == LEITUNG and a["raum_entscheidungstoken"])
                if steps["Leitung + token"]:
                    token = a["raum_entscheidungstoken"]
                    gs, html = page(env["RAUM_ENTSCHEIDUNG_URL_DEV"], token)
                    steps["decision page"] = gs == 200 and nummer in html and not invalid(html)
                    ps, html = page(env["RAUM_ENTSCHEIDUNG_POST_URL_DEV"], token,
                                    {"entscheidung": "freigeben", "kommentar": "Test 9: Freigabe per Link (test_receiver)"})
                    steps["Danke page"] = ps == 200 and "Danke" in html
                    a = wait_until(lambda: dv.antrag(nummer), lambda a: a and a["raum_status"] == FREIGEGEBEN, timeout=60)
                    steps["Freigegeben via link"] = (a["raum_status"] == FREIGEGEBEN and a["raum_entscheidungsquelle"] == QUELLE_LINK
                                                     and a["raum_tokenbenutzt"] is True)
                    steps["approver email"] = bool(a.get("raum_entschiedenvonemail"))
                    mail = wait_until(lambda: dv.ergebnis_status(a["raum_antragid"]), lambda v: v == MAIL_GESENDET)
                    steps["result mail Gesendet"] = mail == MAIL_GESENDET
                    _, html = page(env["RAUM_ENTSCHEIDUNG_URL_DEV"], token)
                    steps["link now invalid"] = invalid(html)
            ok = all(steps.values())
            check(n, name, s, {"vorgangsnummer": (b or {}).get("vorgangsnummer"),
                               "steps": {k: "ok" if v else "FAIL" for k, v in steps.items()}},
                  time.monotonic() - started, ok)
        elif n == 10:
            started = time.monotonic()
            p = with_people(fresh(fixture, env, n), 50)
            field(p, LABEL_TITEL)["value"] = "Testveranstaltung Ablehnung Backoffice"
            s, b, t = post(url, p, secret)
            steps = {"stored": stored(s, b)}
            if steps["stored"]:
                nummer = b["vorgangsnummer"]
                a = wait_until(lambda: dv.antrag(nummer), lambda a: a and a["raum_status"] == IN_PRUEFUNG)
                steps["Sachbearbeitung"] = bool(a and a["raum_zustaendigkeit"] == SACHBEARBEITUNG)
                if steps["Sachbearbeitung"]:
                    # what a clerk does in the app: set the status and a comment, save
                    dv.patch(f"raum_antrags({a['raum_antragid']})",
                             {"raum_status": ABGELEHNT, "raum_kommentar": "Test 10: Ablehnung im Backoffice (test_receiver)"})
                    a = wait_until(lambda: dv.antrag(nummer), lambda a: a and a["raum_entscheidungsquelle"] == QUELLE_BACKOFFICE)
                    steps["Entscheidungsquelle Backoffice"] = (a["raum_entscheidungsquelle"] == QUELLE_BACKOFFICE
                                                               and bool(a["raum_entschiedenam"]))
                    mail = wait_until(lambda: dv.ergebnis_status(a["raum_antragid"]), lambda v: v == MAIL_GESENDET)
                    steps["result mail Gesendet"] = mail == MAIL_GESENDET
            ok = all(steps.values())
            check(n, name, s, {"vorgangsnummer": (b or {}).get("vorgangsnummer"),
                               "steps": {k: "ok" if v else "FAIL" for k, v in steps.items()}},
                  time.monotonic() - started, ok)
        print(f"     expected: {expected}")

    print(f"\n{sum(results)}/{len(results)} passed. Check Dataverse (Anträge, Fehlerprotokolle) and the mailbox for the rest.")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
