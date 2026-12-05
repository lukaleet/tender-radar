#!/usr/bin/env python3
"""Create the Domain and the glossary Page of the semantic layer (build plan 2.5, DR-20).

Usage: python3 scripts/setup_semantics.py --profile tender-radar-ci

Run once after the first deploy and before the job tender-radar-semantics first runs, then
again whenever src/semantics/glossary.md changes. It creates, or leaves as they are:

1. the governed tag `public_procurement` (a tag policy), which assets carry to join the Domain;
2. the Domain on that tag;
3. the Page "Tender Radar glossary" in the Domain, from src/semantics/glossary.md, published.
   An existing Page of that name gets the file's text.

None of the three is a bundle resource. The jobs tag the assets (src/semantics/domain.sql as
tender-radar-ci, certify.sql as the owner), because the semantics job replaces the metric
views and must tag them again each time. Only the standard library and the Databricks CLI
are needed. Safe to run again.
"""

import argparse
import json
import pathlib
import subprocess
import sys

TAG_KEY = "public_procurement"
TAG_DESCRIPTION = (
    "Tender Radar: assets about Polish public tenders on TED. Carrying this tag puts an asset "
    "in the Public procurement Domain."
)
DOMAIN_SUBTITLE = "Polish public tenders on TED: notices, lots, awards and buyer spend"
DOMAIN_DESCRIPTION = (
    "Public procurement data of Tender Radar: tenders and awards of Polish buyers published on "
    "TED since January 2024, refreshed daily. Numbers come from the certified metric views "
    "mv_tenders and mv_awards in tender_radar_gold.tenders. Covers tenders above the EU "
    "thresholds only; spend means awarded value, and sums count plausible values only."
)
PAGE_NAME = "Tender Radar glossary"
PAGE_DESCRIPTION = (
    "What Tender Radar's terms and numbers mean: coverage, tenders and lots, CPV, estimated "
    "value, spend and value status."
)
PAGE_SYNONYMS = [
    "tender glossary",
    "procurement glossary",
    "słownik przetargów",
    "slownik przetargow",
    "TED glossary",
    "what is spend",
    "value status",
]
GLOSSARY = pathlib.Path(__file__).resolve().parent.parent / "src" / "semantics" / "glossary.md"


def cli(profile: str, *args: str) -> dict | list:
    """Run a Databricks CLI command and return its JSON output; exit on failure."""
    cmd = ["databricks", *args, "--profile", profile]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        sys.exit(f"Failed: databricks {' '.join(args[:2])}\n{result.stderr.strip()}")
    return json.loads(result.stdout) if result.stdout.strip() else {}


def tag_policy(profile: str) -> None:
    keys = [p["tag_key"] for p in cli(profile, "tag-policies", "list-tag-policies", "-o", "json")]
    if TAG_KEY in keys:
        print(f"Governed tag {TAG_KEY}: exists")
        return
    cli(
        profile,
        "tag-policies",
        "create-tag-policy",
        TAG_KEY,
        "--description",
        TAG_DESCRIPTION,
        "-o",
        "json",
    )
    print(f"Governed tag {TAG_KEY}: created")


def domain(profile: str) -> str:
    """Return the Domain's resource name, `domains/<id>`."""
    found = [
        d
        for d in cli(profile, "domains", "list-domains", "-o", "json")
        if d.get("tag_key") == TAG_KEY
    ]
    if found:
        print(f"Domain on {TAG_KEY}: exists")
        return found[0]["name"]
    created = cli(
        profile,
        "domains",
        "create-domain",
        TAG_KEY,
        "--subtitle",
        DOMAIN_SUBTITLE,
        "--description",
        DOMAIN_DESCRIPTION,
        "--draft=false",
        "-o",
        "json",
    )
    print(f"Domain on {TAG_KEY}: created")
    return created["name"]


def pages(profile: str) -> list[dict]:
    out, token = [], ""
    while True:
        path = "/api/2.0/knowledge/pages" + (f"?page_token={token}" if token else "")
        response = cli(profile, "api", "get", path)
        out.extend(response.get("pages", []))
        token = response.get("next_page_token", "")
        if not token:
            return out


def page(profile: str, domain_name: str) -> None:
    body = GLOSSARY.read_text(encoding="utf-8")
    fields = {
        "body": body,
        "description": PAGE_DESCRIPTION,
        "synonyms": PAGE_SYNONYMS,
        "state": "PUBLISHED",
    }
    found = [
        p
        for p in pages(profile)
        if p.get("display_name") == PAGE_NAME and p.get("domain") == domain_name
    ]
    if found:
        mask = ",".join(fields)
        cli(
            profile,
            "api",
            "patch",
            f"/api/2.0/knowledge/{found[0]['name']}?update_mask={mask}",
            "--json",
            json.dumps(fields, ensure_ascii=False),
        )
        print(f"Page {PAGE_NAME!r}: updated from {GLOSSARY.name}")
        return
    created = {"domain": domain_name, "display_name": PAGE_NAME, **fields}
    cli(
        profile,
        "api",
        "post",
        "/api/2.0/knowledge/pages",
        "--json",
        json.dumps(created, ensure_ascii=False),
    )
    print(f"Page {PAGE_NAME!r}: created from {GLOSSARY.name}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--profile", required=True, help="Databricks CLI profile to run as")
    args = parser.parse_args()
    tag_policy(args.profile)
    page(args.profile, domain(args.profile))


if __name__ == "__main__":
    main()
