"""Terminal interface. Only explicit teaching writes a profile."""

import argparse
import json
import sys
from pathlib import Path

from .core import Sorter
from .eml import read_eml

DEMO = (
    (
        "Booking confirmed",
        "Your flight from Sydney to Perth departs tomorrow. Boarding pass attached.",
    ),
    ("Invoice due", "The outstanding balance on invoice 182 is $74.50. Please pay by Friday."),
    (
        "End of season sale",
        "Get 25% off your next order with code SAVE25. Shop now. Offer ends Sunday.",
    ),
    ("?", "..."),
)


def show(result):
    label = result["folder"] or "No suggestion"
    print(label + ("  [review]" if result["review"] else ""))


def interactive(model, path):
    print("Local suggestions only. Leave the subject blank to quit.")
    print(
        "With a profile you can teach a folder after each suggestion."
        if not path
        else "Enter a folder to teach this profile or press Enter to skip."
    )
    while True:
        try:
            subject = input("Subject > ")
            if not subject:
                break
            body = input("Message > ")
            show(model.predict(subject, body))
            if path:
                label = input("Teach folder > ").strip()
                if label:
                    try:
                        model.learn(subject, body, label)
                    except ValueError as exc:
                        print(exc, file=sys.stderr)
                        continue
                    model.save_profile(path)
                    print("Saved.")
        except (EOFError, KeyboardInterrupt):
            break


def messages(stream):
    for number, line in enumerate(stream, 1):
        if line.strip():
            try:
                row = json.loads(line)
                if not isinstance(row, dict) or not ("subject" in row or "body" in row):
                    raise ValueError
                fields = row.get("subject", ""), row.get("body", "")
                if not all(isinstance(field, str) for field in fields):
                    raise ValueError
            except ValueError:
                raise ValueError(
                    f"Line {number} needs a JSON object with subject or body strings"
                ) from None
            yield fields


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="mailwisp",
        description="Suggest email folders offline. Default input is JSON Lines on stdin.",
    )
    parser.add_argument("--model", type=Path, help="Custom .json.gz model")
    parser.add_argument(
        "--profile", type=Path, help="Private correction weights, created on first lesson"
    )
    parser.add_argument(
        "--learn", metavar="FOLDER", help="Teach one message, then print its updated prediction"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--demo", action="store_true", help="Try four sample messages")
    mode.add_argument(
        "--interactive", action="store_true", help="Enter messages and optionally teach a profile"
    )
    mode.add_argument("--eml", type=Path, help="Read a local email export (plain text only)")
    args = parser.parse_args(argv)
    if args.learn is not None and (not args.profile or args.demo or args.interactive):
        parser.error("--learn requires --profile and either --eml or one JSON message")
    try:
        profile = args.profile if args.profile and args.profile.exists() else None
        if args.profile and not profile and not (args.interactive or args.learn is not None):
            parser.error("Profile not found. Use --interactive or --learn to create one.")
        model = Sorter(args.model, profile=profile)
        if args.demo:
            for subject, body in DEMO:
                print(subject, "->", end=" ")
                show(model.predict(subject, body))
        elif args.interactive:
            interactive(model, args.profile)
        else:
            rows = iter([read_eml(args.eml)]) if args.eml else messages(sys.stdin)
            if args.learn is not None:
                row = next(rows, None)
                if row is None or next(rows, None) is not None:
                    parser.error("--learn requires exactly one message")
                model.learn(*row, args.learn)
                model.save_profile(args.profile)
                rows = iter([row])
            for subject, body in rows:
                print(json.dumps(model.predict(subject, body)), flush=True)
    except (OSError, ValueError, KeyError, LookupError, EOFError) as exc:
        parser.error(str(exc))
    return 0
