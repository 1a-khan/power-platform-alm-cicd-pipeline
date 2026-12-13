"""Create or update the Tally form from tally/form.json.

    python3 tally/deploy.py            # create (first run) or update the form
    python3 tally/deploy.py --webhook  # also create the webhook to Power Automate

First run: creates the form and stores its id as TALLY_FORM_ID in .env.
Later runs: replace all blocks and settings of that form (PATCH).

--webhook needs in .env:
    TALLY_WEBHOOK_URL     HTTP trigger URL of the flow in init-demo (never commit it)
    TALLY_WEBHOOK_SECRET  shared secret, sent as header X-Tally-Secret
"""

import json
import sys
from pathlib import Path

from tally_api import load_env, request, set_env

FORM_FILE = Path(__file__).with_name("form.json")


def deploy_form(env):
    form = json.loads(FORM_FILE.read_text(encoding="utf-8"))
    form_id = env.get("TALLY_FORM_ID")
    if form_id:
        result = request(env, "PATCH", f"/forms/{form_id}", form)
        print(f"Updated form {form_id} ({len(form['blocks'])} blocks)")
    else:
        result = request(env, "POST", "/forms", form)
        form_id = result["id"]
        set_env("TALLY_FORM_ID", form_id)
        print(f"Created form {form_id} and saved TALLY_FORM_ID in .env")
    print(f"Status: {result.get('status')}  Edit: https://tally.so/forms/{form_id}/edit  Live: https://tally.so/r/{form_id}")
    return form_id


def deploy_webhook(env, form_id):
    url, secret = env.get("TALLY_WEBHOOK_URL"), env.get("TALLY_WEBHOOK_SECRET")
    if not url or not secret:
        sys.exit("TALLY_WEBHOOK_URL and TALLY_WEBHOOK_SECRET are needed in .env for --webhook")
    existing = request(env, "GET", f"/webhooks?formId={form_id}") or {}
    items = existing.get("webhooks", existing.get("items", [])) if isinstance(existing, dict) else existing
    if items:
        print(f"Form already has {len(items)} webhook(s); not creating another. Remove it in Tally first to replace it.")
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
    print(f"Created webhook {result.get('id')} (enabled: {result.get('isEnabled')})")


if __name__ == "__main__":
    env = load_env()
    form_id = deploy_form(env)
    if "--webhook" in sys.argv:
        deploy_webhook(env, form_id)
