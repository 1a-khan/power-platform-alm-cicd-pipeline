"""Fail if files contain data that must not be in a public repo.

    python3 tools/check_public.py            # all files tracked by Git
    python3 tools/check_public.py solution/  # one folder

Looks for email addresses (except example and no-reply addresses), Dataverse
environment URLs, signed flow trigger URLs and Tally API keys. Extra strings
(e.g. your own name or domain) can be listed one per line in
.public-denylist, which is ignored by Git.
"""

import re
import subprocess
import sys
from pathlib import Path

ALLOWED_EMAIL_DOMAINS = (
    "example.org", "example.com", "beispiel.de", "users.noreply.github.com", "anthropic.com", "odata.bind",
)
PATTERNS = {
    "email address": re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+\.)+[A-Za-z]{2,}"),
    "Dataverse environment URL": re.compile(r"[a-z0-9]+\.crm\d*\.dynamics\.com", re.I),
    "signed trigger URL": re.compile(r"[?&]sig=[A-Za-z0-9_\-%]{10,}"),
    "Tally API key": re.compile(r"\btly-[A-Za-z0-9]{10,}"),
}


def files(args):
    if args:
        return [p for a in args for p in (Path(a).rglob("*") if Path(a).is_dir() else [Path(a)]) if p.is_file()]
    out = subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=True).stdout
    return [Path(l) for l in out.splitlines() if l]


def main():
    deny = []
    if Path(".public-denylist").exists():
        deny = [l.strip() for l in Path(".public-denylist").read_text(encoding="utf-8").splitlines() if l.strip()]
    problems = 0
    for path in files(sys.argv[1:]):
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for no, line in enumerate(text.splitlines(), 1):
            for label, rx in PATTERNS.items():
                for m in rx.finditer(line):
                    if label == "email address" and m.group(0).lower().endswith(ALLOWED_EMAIL_DOMAINS):
                        continue
                    problems += 1
                    print(f"{path}:{no}: {label}")
            for d in deny:
                if d.lower() in line.lower():
                    problems += 1
                    print(f"{path}:{no}: denylisted text")
    if problems:
        sys.exit(f"{problems} finding(s). Not safe for a public repo.")
    print("No confidential data found.")


if __name__ == "__main__":
    main()
