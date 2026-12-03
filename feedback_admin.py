#!/usr/bin/env python3
"""Review the private project register; update statuses only on Jack's instruction."""
import argparse
import json
import os
from pathlib import Path
from collect_feedback import api


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    status = commands.add_parser("status")
    status.add_argument("reference")
    status.add_argument("status", choices=["awaiting_jack", "approved", "declined", "deferred", "implemented"])
    args = parser.parse_args()
    config = json.loads((Path.home() / ".codex/private-data/bawa-fight-radar/feedback-service.json").read_text())
    os.environ["FEEDBACK_SERVICE_URL"] = config["url"]
    os.environ["FEEDBACK_ADMIN_TOKEN"] = config["admin_token"]
    # The service bounds this review to the most recent 500 records.
    import urllib.request
    request = urllib.request.Request(config["url"] + "/api/admin?records=1",
        headers={"Authorization": "Bearer " + config["admin_token"], "User-Agent": "FightRadarFeedback/1.0"})
    with urllib.request.urlopen(request, timeout=30) as response:
        records = json.load(response)["records"]
    if args.command == "list":
        print(json.dumps(records, indent=2, ensure_ascii=False))
        return
    matches = [item for item in records if item["id"].startswith(args.reference)]
    if len(args.reference) < 8 or len(matches) != 1:
        parser.error("Use a unique reference of at least eight characters from the private register")
    api("status", id=matches[0]["id"], status=args.status)
    print(f"Recorded status: {args.status}")


if __name__ == "__main__":
    main()
