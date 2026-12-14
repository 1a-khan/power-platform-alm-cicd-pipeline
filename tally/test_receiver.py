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
"""

import argparse
import copy
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from tally_api import load_env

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
        elif n == 3:
            s, b, t = post(url, with_people(fresh(fixture, env, n), 50), secret)
            check(n, name, s, b, t, stored(s, b))
        elif n == 4:
            s, b, t = post(url, with_people(fresh(fixture, env, n), 150), secret)
            check(n, name, s, b, t, stored(s, b))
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
        print(f"     expected: {expected}")

    print(f"\n{sum(results)}/{len(results)} passed. Check Dataverse (Anträge, Fehlerprotokolle) and the mailbox for the rest.")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
