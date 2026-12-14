"""Solution export/import through the Dataverse Web API, signed in as the app.

    python3 tools/dataverse.py export Raumvergabe out/Raumvergabe.zip [--managed]

Why not pac or the powerplatform-actions: both look up the environment through
the Power Platform admin API, which needs the app registered as a tenant-wide
management app (tenant admin right). The Web API only needs the app as
application user in the environment.

Reads from the environment: PP_URL (https://<org>.crm<N>.dynamics.com),
PP_TENANT_ID, PP_APP_ID, PP_CLIENT_SECRET.
"""

import argparse
import base64
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

API = "/api/data/v9.2/"


def env(name):
    value = os.environ.get(name, "").strip()
    if not value:
        sys.exit(f"{name} is not set")
    return value


def get_token(url):
    body = urllib.parse.urlencode(
        {
            "grant_type": "client_credentials",
            "client_id": env("PP_APP_ID"),
            "client_secret": env("PP_CLIENT_SECRET"),
            "scope": url.rstrip("/") + "/.default",
        }
    ).encode()
    req = urllib.request.Request(
        f"https://login.microsoftonline.com/{env('PP_TENANT_ID')}/oauth2/v2.0/token", data=body
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)["access_token"]


def call(url, token, action, payload, timeout=600):
    req = urllib.request.Request(
        url.rstrip("/") + API + action,
        data=json.dumps(payload).encode(),
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "OData-MaxVersion": "4.0",
            "OData-Version": "4.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            text = r.read().decode()
            return json.loads(text) if text else {}
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:2000]
        sys.exit(f"{action} failed: HTTP {e.code}\n{detail}")


def export(args):
    url = env("PP_URL")
    token = get_token(url)
    result = call(url, token, "ExportSolution", {"SolutionName": args.solution, "Managed": args.managed})
    data = base64.b64decode(result["ExportSolutionFile"])
    os.makedirs(os.path.dirname(args.path) or ".", exist_ok=True)
    with open(args.path, "wb") as f:
        f.write(data)
    kind = "managed" if args.managed else "unmanaged"
    print(f"Exported {args.solution} ({kind}, {len(data)} bytes) to {args.path}")


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("export")
    p.add_argument("solution")
    p.add_argument("path")
    p.add_argument("--managed", action="store_true")
    p.set_defaults(func=export)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
