"""Remove cached environment variable values from unpacked flow definitions.

    python3 tools/sanitize_solution.py solution/Raumvergabe

Power Automate stores the current value of each environment variable a flow
uses as "defaultValue" inside the flow definition. After an export that would
put the Tally secret and real email addresses into Git. This script blanks
those values in every Workflows/*.json. At runtime the flow reads the values
from the environment variables of the target environment.
"""

import json
import sys
from pathlib import Path

SENSITIVE = {
    "raum_TallySecret",
    "raum_AdminEmail",
    "raum_ApproverLeitung",
    "raum_ApproverSachbearbeitung",
    "raum_EntscheidungUrl",  # signed flow URL (sig=), decision page (GET)
    "raum_EntscheidungPostUrl",  # signed flow URL (sig=), saves the decision (POST)
    "raum_BackofficeUrl",
}


def sanitize(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    params = data.get("properties", {}).get("definition", {}).get("parameters", {})
    changed = []
    for name, p in params.items():
        schema = (p.get("metadata") or {}).get("schemaName") if isinstance(p, dict) else None
        if schema in SENSITIVE and p.get("defaultValue"):
            p["defaultValue"] = ""
            changed.append(schema)
    if changed:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return changed


def main():
    root = Path(sys.argv[1] if len(sys.argv) > 1 else "solution")
    flows = list(root.rglob("Workflows/*.json"))
    for f in flows:
        for schema in sanitize(f):
            print(f"blanked {schema} in {f}")
    # Current values must never be part of the solution
    for f in root.rglob("environmentvariablevalues.json"):
        f.unlink()
        print(f"removed {f}")
    print(f"checked {len(flows)} flow file(s)")


if __name__ == "__main__":
    main()
