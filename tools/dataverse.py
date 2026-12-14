"""Solution export/import through the Dataverse Web API, signed in as the app.

    python3 tools/dataverse.py export Raumvergabe out/Raumvergabe.zip [--managed]
    python3 tools/dataverse.py import Raumvergabe out/Raumvergabe_managed.zip \
        --settings out/staging.settings.json [--dry-run]

import: first install = ImportSolutionAsync, later = StageAndUpgradeAsync
(components deleted in Dev are removed in the target, including column data).
Environment variable values and connection references come from a deployment
settings file in pac format ({"EnvironmentVariables": [...], "ConnectionReferences": [...]}).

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
import re
import sys
import time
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


def call(url, token, action, payload=None, timeout=600, method="POST"):
    req = urllib.request.Request(
        url.rstrip("/") + API + action,
        data=None if payload is None else json.dumps(payload).encode(),
        method=method,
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
        sys.exit(f"{action.split('?')[0]} failed: HTTP {e.code}\n{detail}")


def get(url, token, path):
    # Encode spaces and quotes in $filter; keep the OData syntax characters
    return call(url, token, urllib.parse.quote(path, safe="/?$=&(),'"), method="GET", timeout=120)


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


def component_parameters(settings_path):
    """Deployment settings (pac format) -> ComponentParameters of the import."""
    with open(settings_path, encoding="utf-8") as f:
        settings = json.load(f)
    params = []
    for ev in settings.get("EnvironmentVariables", []):
        if ev.get("Value") in (None, ""):
            continue  # keep the value the target already has (or the default)
        params.append(
            {
                "@odata.type": "Microsoft.Dynamics.CRM.environmentvariablevalue",
                "schemaname": ev["SchemaName"],
                "value": ev["Value"],
            }
        )
    for cr in settings.get("ConnectionReferences", []):
        if not cr.get("ConnectionId"):
            sys.exit(f"Connection reference {cr.get('LogicalName')} has no ConnectionId")
        params.append(
            {
                "@odata.type": "Microsoft.Dynamics.CRM.connectionreference",
                "connectionreferencelogicalname": cr["LogicalName"],
                "connectionid": cr["ConnectionId"],
                "connectorid": cr["ConnectorId"],
            }
        )
    placeholders = [p for p in params if re.search(r"__[A-Z_]+__", json.dumps(p))]
    if placeholders:
        sys.exit("Settings still contain __PLACEHOLDER__ values; fill them in first")
    return params


def describe(params):
    """Print what will be set, without values (they can be secrets or personal data)."""
    for p in params:
        if "schemaname" in p:
            print(f"  env var    {p['schemaname']} = <{len(p['value'])} chars>")
        else:
            print(f"  connection {p['connectionreferencelogicalname']} -> <set>")


ASYNC_STATUS = {0: "waiting for resources", 10: "waiting", 20: "in progress", 21: "pausing",
                22: "canceling", 30: "succeeded", 31: "failed", 32: "canceled"}


def wait_for(url, token, operation_id, timeout_minutes=30):
    deadline = time.time() + timeout_minutes * 60
    last = None
    while time.time() < deadline:
        op = get(url, token, f"asyncoperations({operation_id})?$select=statecode,statuscode,message,friendlymessage")
        status = op.get("statuscode")
        if status != last:
            print(f"  import: {ASYNC_STATUS.get(status, status)}")
            last = status
        if op.get("statecode") == 3:  # completed
            if status == 30:
                return
            sys.exit(f"Import {ASYNC_STATUS.get(status, status)}: {op.get('friendlymessage') or op.get('message')}")
        time.sleep(10)
    sys.exit(f"Import did not finish within {timeout_minutes} minutes")


def import_(args):
    params = component_parameters(args.settings) if args.settings else []
    with open(args.path, "rb") as f:
        data = f.read()
    print(f"Package {args.path} ({len(data)} bytes), {len(params)} component parameter(s):")
    describe(params)
    if args.dry_run:
        print("Dry run: nothing sent.")
        return

    url = env("PP_URL")
    token = get_token(url)
    existing = get(url, token, f"solutions?$select=version,ismanaged&$filter=uniquename eq '{args.solution}'")["value"]
    payload = {
        "CustomizationFile": base64.b64encode(data).decode(),
        "OverwriteUnmanagedCustomizations": True,
        "PublishWorkflows": True,  # switch the flows on after import
        "ComponentParameters": params,
    }
    if existing:
        installed = existing[0]
        if not installed.get("ismanaged"):
            sys.exit(f"{args.solution} is installed UNMANAGED in the target; refusing to upgrade it")
        print(f"Installed: {args.solution} {installed['version']} (managed) -> stage and upgrade")
        action = "StageAndUpgradeAsync"
    else:
        print(f"{args.solution} not installed yet -> first import")
        action = "ImportSolutionAsync"
    result = call(url, token, action, payload)
    operation_id = result.get("AsyncOperationId")
    if not operation_id:
        sys.exit(f"{action}: no AsyncOperationId in the answer: {list(result)}")
    wait_for(url, token, operation_id)

    # Fresh token: the import can take longer than the first one is valid
    token = get_token(url)
    now = get(url, token, f"solutions?$select=version&$filter=uniquename eq '{args.solution}'")["value"]
    print(f"Imported: {args.solution} {now[0]['version'] if now else '?'}")


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("export")
    p.add_argument("solution")
    p.add_argument("path")
    p.add_argument("--managed", action="store_true")
    p.set_defaults(func=export)
    p = sub.add_parser("import")
    p.add_argument("solution")
    p.add_argument("path")
    p.add_argument("--settings", help="deployment settings file (pac format)")
    p.add_argument("--dry-run", action="store_true", help="only show what would be imported")
    p.set_defaults(func=import_)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
