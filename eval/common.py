"""Standard-library HTTP helpers for the evaluation scripts. No third-party dependencies."""

import json
import os
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TENANT = "northwind-lab"
ROLE_GROUPS = {
    "steward": ["hr", "all-staff"],
    "contributor": ["finance", "all-staff"],
    "reader": ["all-staff"],
}
CALLER_FOR_ROLE = {
    "steward": "ana.hr",
    "contributor": "ben.finance",
    "reader": "cara.contractor",
}


def key_for(role: str) -> str:
    env = {"steward": "P13_STEWARD_KEY", "contributor": "P13_CONTRIBUTOR_KEY", "reader": "P13_READER_KEY"}[role]
    value = os.environ.get(env, "")
    if not value:
        raise SystemExit(f"Set {env} (see .env) before running this script")
    return value


def call(base: str, method: str, path: str, key: str, body=None, headers=None):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(base.rstrip("/") + path, data=data, method=method)
    request.add_header("X-API-Key", key)
    if data is not None:
        request.add_header("Content-Type", "application/json")
    for name, value in (headers or {}).items():
        request.add_header(name, value)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = response.read()
            return response.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as error:
        raw = error.read()
        return error.code, (json.loads(raw) if raw else None)
