"""Compare the live form with the code version, question by question.

    python3 tally/export.py                # first: download the live Dev form
    python3 tally/compare.py               # tally/form.json vs tally/export/form.live.json

Use it after a change in the Tally editor: it lists which questions were added,
removed or changed, so the same change can be made in build_form.py. Block IDs
are ignored (the editor gives new blocks random IDs, build_form.py fixed ones).
Exit code 1 if there are differences.
"""

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).parent
INPUT_TYPES = {
    "INPUT_TEXT", "INPUT_EMAIL", "INPUT_PHONE_NUMBER", "INPUT_NUMBER", "INPUT_DATE",
    "INPUT_TIME", "INPUT_LINK", "TEXTAREA", "FILE_UPLOAD", "CHECKBOX", "DROPDOWN_OPTION",
    "MULTIPLE_CHOICE_OPTION", "CHECKBOXES", "LINEAR_SCALE", "RATING", "SIGNATURE",
}


def text_of(payload):
    """Visible text of a block: 'html' in our payload, 'safeHTMLSchema' in the live export."""
    if "html" in payload:
        return re.sub(r"<[^>]+>", "", payload["html"]).strip()
    def flat(node):
        if isinstance(node, str):
            return node
        if isinstance(node, list):
            return "".join(flat(n) for n in node if not isinstance(n, dict))
        return ""
    return flat(payload.get("safeHTMLSchema", "")).strip()


def questions(path):
    blocks = json.loads(Path(path).read_text(encoding="utf-8"))["blocks"]
    result, title, page = {}, None, 1
    for b in blocks:
        p = b.get("payload", {})
        if b["type"] == "PAGE_BREAK":
            page += 1
        elif b["type"] == "TITLE":
            title = text_of(p)
        elif b["type"] in INPUT_TYPES:
            key = p.get("name") or title or b["uuid"]
            q = result.setdefault(key, {
                "type": b["type"], "title": title, "page": page,
                "required": bool(p.get("isRequired")), "hidden": bool(p.get("isHidden")),
                "options": [],
            })
            if b["type"].endswith("_OPTION") or b["type"] == "CHECKBOX":
                q["options"].append(p.get("text") or text_of(p))
    return result, page


def main():
    code_path = HERE / "form.json"
    live_path = HERE / "export" / "form.live.json"
    if not live_path.exists():
        sys.exit("No live export yet: run python3 tally/export.py first")
    code, code_pages = questions(code_path)
    live, live_pages = questions(live_path)

    diffs = 0
    for key in live.keys() - code.keys():
        q = live[key]
        print(f"+ ADDED in Tally   '{key}' ({q['type']}, page {q['page']}, title '{q['title']}', "
              f"required {q['required']}{', options ' + str(q['options']) if q['options'] else ''})")
        if key == q["title"]:
            print("    note: no field name set; the webhook will send the title as label. "
                  "Give it a short name in build_form.py.")
        diffs += 1
    for key in code.keys() - live.keys():
        print(f"- MISSING in Tally '{key}' ({code[key]['type']}, page {code[key]['page']})")
        diffs += 1
    for key in sorted(code.keys() & live.keys()):
        for attr in ("type", "title", "page", "required", "hidden", "options"):
            if code[key][attr] != live[key][attr]:
                print(f"~ CHANGED '{key}' {attr}: code {code[key][attr]!r} -> live {live[key][attr]!r}")
                diffs += 1
    if code_pages != live_pages:
        print(f"~ pages: code {code_pages} -> live {live_pages}")
        diffs += 1

    if diffs:
        print(f"\n{diffs} difference(s). Make the same change in build_form.py, then "
              "build_form.py and deploy.py --target dev.")
        sys.exit(1)
    print(f"No differences: {len(code)} questions, {code_pages} pages. Live form = code.")


if __name__ == "__main__":
    main()
