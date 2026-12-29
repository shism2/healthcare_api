"""Command line entry point. Submits only when --submit is passed."""

import argparse
import json
import logging
import os
import sys
from dataclasses import asdict

import httpx

from .client import ApiError, DemoMedClient
from .scoring import assess_patient, build_alert_lists


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score DemoMed patients and build alert lists.")
    parser.add_argument("--submit", action="store_true", help="submit (uses 1 of 3 attempts)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    api_key = os.environ.get("DEMOMED_API_KEY", "").strip()
    if not api_key:
        print("DEMOMED_API_KEY is not set. See README.md.", file=sys.stderr)
        return 2

    try:
        with DemoMedClient(api_key) as client:
            assessments = [assess_patient(record) for record in client.fetch_all_patients()]
            alerts = build_alert_lists(assessments)
            print(f"{'patient':<10}{'bp':>3}{'temp':>6}{'age':>5}{'total':>7}  invalid")
            for a in sorted(assessments, key=lambda a: a.patient_id):
                print(
                    f"{a.patient_id:<10}{a.bp_score:>3}{a.temp_score:>6}{a.age_score:>5}"
                    f"{a.total:>7}  {', '.join(a.invalid_fields)}"
                )
            print(json.dumps(asdict(alerts), indent=2))
            if args.submit:
                print(json.dumps(client.submit(alerts), indent=2))
            else:
                print("Dry run: nothing submitted. Pass --submit to submit.")
    except (ApiError, httpx.HTTPError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0
