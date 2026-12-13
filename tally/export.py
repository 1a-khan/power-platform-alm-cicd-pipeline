"""Export the live Tally form to tally/export/form.live.json.

    python3 tally/export.py

Use it after changing the form in the Tally editor, then compare with
form.json (git diff) and carry the change over into build_form.py.
"""

import json
import sys
from pathlib import Path

from tally_api import load_env, request

OUT = Path(__file__).with_name("export") / "form.live.json"

env = load_env()
form_id = env.get("TALLY_FORM_ID_DEV") or env.get("TALLY_FORM_ID") or sys.exit("TALLY_FORM_ID_DEV is missing in .env (run deploy.py first)")
form = request(env, "GET", f"/forms/{form_id}")
# volatile fields and account IDs (the repo is public)
for volatile in ("updatedAt", "numberOfSubmissions", "isClosed", "id", "createdByUserId", "organizationId", "workspaceId", "folderId"):
    form.pop(volatile, None)
OUT.parent.mkdir(exist_ok=True)
OUT.write_text(json.dumps(form, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(f"Exported form {form_id} to {OUT.relative_to(Path.cwd()) if OUT.is_relative_to(Path.cwd()) else OUT}")
