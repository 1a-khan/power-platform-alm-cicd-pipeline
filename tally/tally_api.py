"""Small Tally API client (standard library only).

Reads settings from .env; environment variables override it (used in CI)."""

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"
API = "https://api.tally.so"


def load_env():
    env = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    # Variables from the process environment (e.g. GitHub Actions) win over .env
    env.update({k: v for k, v in os.environ.items() if k.startswith("TALLY_") and v})
    if not env.get("TALLY_API_KEY"):
        sys.exit("TALLY_API_KEY is missing in .env")
    return env


def set_env(key, value):
    """Add or replace KEY=value in .env."""
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []
    lines = [l for l in lines if not l.startswith(f"{key}=")]
    lines.append(f"{key}={value}")
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def request(env, method, path, body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        API + path,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {env['TALLY_API_KEY']}",
            "Content-Type": "application/json",
            "User-Agent": "tally-deploy-script/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = resp.read()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        sys.exit(f"Tally API {method} {path} failed: HTTP {e.code}\n{detail}")
