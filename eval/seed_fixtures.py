"""Load the fixture corpus into the running API. Idempotent by content hash.

Each document is submitted by the first writer identity that holds every group it grants, which is
the least-privilege rule the API enforces. Run with the keys from .env:

    python3 eval/seed_fixtures.py --base-url http://127.0.0.1:5213
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CALLER_FOR_ROLE, ROLE_GROUPS, ROOT, TENANT, call, key_for  # noqa: E402

WRITER_ROLES = ("steward", "contributor")


def writer_for(groups: list[str]) -> str:
    for role in WRITER_ROLES:
        if set(groups) <= set(ROLE_GROUPS[role]):
            return role
    raise SystemExit(f"No writer identity holds all of {groups}; widen the fixture or the key set")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", default=os.environ.get("P13_BASE_URL", "http://127.0.0.1:5213"))
    args = parser.parse_args()
    with open(os.path.join(ROOT, "fixtures", "manifest.json"), encoding="utf-8") as handle:
        manifest = json.load(handle)
    for item in manifest["documents"]:
        role = writer_for(item["allowed_groups"])
        with open(os.path.join(ROOT, "fixtures", "documents", item["filename"]), encoding="utf-8") as handle:
            text = handle.read()
        status, body = call(args.base_url, "POST", "/api/v1/documents", key_for(role), {
            "tenant_id": TENANT,
            "caller_id": CALLER_FOR_ROLE[role],
            "purpose": "Load the fixture corpus for the access-filtered knowledge agent",
            "filename": item["filename"],
            "allowed_groups": item["allowed_groups"],
            "text": text,
        })
        if status not in (200, 201):
            print(f"FAILED {item['filename']}: {status} {body}")
            return 1
        print(f"{body['outcome']:>9}  {item['filename']:<30} groups={','.join(item['allowed_groups']):<22} by={role}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
