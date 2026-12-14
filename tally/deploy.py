"""Create or update a Tally form from tally/form.json.

    python3 tally/deploy.py                     # Dev form (default)
    python3 tally/deploy.py --target staging    # Staging form (normally done by GitHub Actions)
    python3 tally/deploy.py --webhook           # also create the webhook for that form

Each target has its own form, its own form id and its own webhook:

    target    form id variable         webhook goes to
    dev       TALLY_FORM_ID_DEV        flow in init-demo
    staging   TALLY_FORM_ID_STAGING    flow in init-staging

Both get the same form.json from the same commit.

Locally, the first run for a target creates the form and stores its id in .env.
In CI (CI=true) a missing form id is an error, so the pipeline never creates
extra forms. Before every update, the live form is saved to
tally/export/backups/ (local only).

--webhook needs TALLY_WEBHOOK_URL_<TARGET> and TALLY_WEBHOOK_SECRET_<TARGET>
(e.g. TALLY_WEBHOOK_URL_DEV). Never commit these values.
"""

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

from tally_api import load_env, request, set_env


def shown(form_id):
    """Form IDs stay out of CI logs (Actions logs are public with a public repo)."""
    return "<form id>" if os.environ.get("CI") else form_id

HERE = Path(__file__).parent
FORM_FILE = HERE / "form.json"
BACKUP_DIR = HERE / "export" / "backups"
TARGETS = ("dev", "staging")
DASHBOARD_NAME = "[{label}] Antrag Veranstaltungsraum"  # only in the Tally dashboard, applicants see the form title


def form_id_for(env, target):
    key = f"TALLY_FORM_ID_{target.upper()}"
    form_id = env.get(key)
    if not form_id and target == "dev":
        form_id = env.get("TALLY_FORM_ID")  # name used before targets existed
    return key, form_id


def backup(env, target, form_id):
    if os.environ.get("CI"):
        return
    live = request(env, "GET", f"/forms/{form_id}")
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    path = BACKUP_DIR / f"{target}-{datetime.now():%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps(live, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Backup of the live form: {path.relative_to(HERE.parent)}")


def deploy_form(env, target):
    form = json.loads(FORM_FILE.read_text(encoding="utf-8"))
    name = DASHBOARD_NAME.format(label=target.upper())
    key, form_id = form_id_for(env, target)
    if form_id:
        backup(env, target, form_id)
        result = request(env, "PATCH", f"/forms/{form_id}", {"name": name, **form})
        print(f"[{target}] Updated form {shown(form_id)} ({len(form['blocks'])} blocks)")
    elif os.environ.get("CI"):
        sys.exit(f"[{target}] {key} is not set. Create the form locally once and store its id as a CI variable.")
    else:
        result = request(env, "POST", "/forms", form)
        form_id = result["id"]
        set_env(key, form_id)
        result = request(env, "PATCH", f"/forms/{form_id}", {"name": name})
        print(f"[{target}] Created form {form_id} and saved {key} in .env")
    if os.environ.get("CI"):
        print(f"Name: {result.get('name')}  Status: {result.get('status')}")
    else:
        print(f"Name: {result.get('name')}  Status: {result.get('status')}  Edit: https://tally.so/forms/{form_id}/edit  Live: https://tally.so/r/{form_id}")
    return form_id


def deploy_webhook(env, target, form_id):
    suffix = target.upper()
    url, secret = env.get(f"TALLY_WEBHOOK_URL_{suffix}"), env.get(f"TALLY_WEBHOOK_SECRET_{suffix}")
    if not url or not secret:
        sys.exit(f"TALLY_WEBHOOK_URL_{suffix} and TALLY_WEBHOOK_SECRET_{suffix} are needed for --webhook")
    existing = request(env, "GET", f"/webhooks?formId={form_id}") or {}
    items = existing.get("webhooks", existing.get("items", [])) if isinstance(existing, dict) else existing
    if items:
        print(f"[{target}] Form already has {len(items)} webhook(s); not creating another. Remove it in Tally first to replace it.")
        return
    result = request(
        env,
        "POST",
        "/webhooks",
        {
            "formId": form_id,
            "url": url,
            "eventTypes": ["FORM_RESPONSE"],
            "httpHeaders": [{"name": "X-Tally-Secret", "value": secret}],
        },
    )
    print(f"[{target}] Created webhook {result.get('id')} (enabled: {result.get('isEnabled')})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--target", choices=TARGETS, default="dev")
    parser.add_argument("--webhook", action="store_true", help="also create the webhook for the target form")
    args = parser.parse_args()

    env = load_env()
    form_id = deploy_form(env, args.target)
    if args.webhook:
        deploy_webhook(env, args.target, form_id)
