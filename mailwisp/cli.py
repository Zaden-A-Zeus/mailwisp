"""Terminal interface. Only explicit teaching writes a profile."""

import argparse
import json
import sys
from pathlib import Path

from .core import Sorter
from .evaluate import evaluate, json_rows
from .inbox import exported, from_directory
from .setup import GOAL, Session, agent
from .tui import launch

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
                if not isinstance(row, dict) or not row:
                    raise ValueError
                fields = row.get("subject", ""), row.get("body", ""), row.get("sender", "")
                if not all(isinstance(field, str) for field in fields):
                    raise ValueError
                if "subject" not in row and "body" not in row and not fields[2].strip():
                    raise ValueError
            except ValueError:
                raise ValueError(
                    f"Line {number} needs a JSON object with a subject, body or sender string"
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
    mode.add_argument(
        "--setup", action="store_true", help="Guide me through 50 examples (default in a terminal)"
    )
    mode.add_argument(
        "--preview", action="store_true", help="Preview ten messages without learning"
    )
    mode.add_argument(
        "--agent", action="store_true", help="JSON Lines onboarding API, requires --profile"
    )
    parser.add_argument(
        "--eml-dir", type=Path, help="Use this export directory for setup or preview"
    )
    mode.add_argument(
        "--evaluate",
        action="store_true",
        help="Score labelled JSON Lines oldest first and print aggregate results",
    )
    parser.add_argument(
        "--train-count", type=int, help="First N distinct examples for --evaluate (default 50)"
    )
    parser.add_argument(
        "--compare-after",
        type=int,
        metavar="N",
        help="Also score the first N lessons on the same test set (0 < N < --train-count)",
    )
    parser.add_argument(
        "--custom-only",
        action="store_true",
        help="For --evaluate, use only the folders in a leading configure object",
    )
    args = parser.parse_args(argv)
    if args.train_count is not None and not args.evaluate:
        parser.error("--train-count requires --evaluate")
    if args.compare_after is not None and not args.evaluate:
        parser.error("--compare-after requires --evaluate")
    if args.custom_only and not args.evaluate:
        parser.error("--custom-only requires --evaluate")
    if args.evaluate:
        if args.profile or args.learn is not None or args.model or args.eml_dir:
            parser.error("--evaluate uses only labelled JSON Lines and a fresh bundled model")
        try:
            count = args.train_count if args.train_count is not None else GOAL
            report = evaluate(
                json_rows(sys.stdin),
                count,
                custom_only=args.custom_only,
                compare_after=args.compare_after,
            )
            print(json.dumps(report, indent=2))
        except ValueError as exc:
            parser.error(str(exc))
        return 0
    guided = (
        args.setup
        or args.preview
        or (
            sys.stdin.isatty()
            and sys.stdout.isatty()
            and not (
                args.agent or args.demo or args.interactive or args.eml or args.learn is not None
            )
        )
    )
    if args.eml_dir and not guided:
        parser.error("--eml-dir requires --setup or --preview")
    if args.agent and not args.profile:
        parser.error("Choose a private --profile path for agent mode")
    if args.profile:
        args.profile = args.profile.expanduser()
    if args.learn is not None and (
        not args.profile or args.demo or args.interactive or guided or args.agent
    ):
        parser.error("--learn requires --profile and either --eml or one JSON message")
    try:
        if guided:
            items = from_directory(args.eml_dir) if args.eml_dir else None
            return launch(args.profile, args.model, items=items, preview_only=args.preview)
        profile = args.profile if args.profile and args.profile.exists() else None
        if (
            args.profile
            and not profile
            and not (args.interactive or args.agent or args.learn is not None)
        ):
            parser.error("Profile not found. Use --interactive or --learn to create one.")
        model = Sorter(args.model, profile=profile)
        if args.agent:
            return agent(Session(model, args.profile))
        if args.demo:
            for subject, body in DEMO:
                print(subject, "->", end=" ")
                show(model.predict(subject, body))
        elif args.interactive:
            interactive(model, args.profile)
        else:
            if args.eml:
                item = exported(args.eml)
                rows = iter([(item.subject, item.body, item.sender)])
            else:
                rows = messages(sys.stdin)
            if args.learn is not None:
                row = next(rows, None)
                if row is None or next(rows, None) is not None:
                    parser.error("--learn requires exactly one message")
                model.learn(row[0], row[1], args.learn, sender=row[2])
                model.save_profile(args.profile)
                rows = iter([row])
            for subject, body, sender in rows:
                print(json.dumps(model.predict(subject, body, sender=sender)), flush=True)
    except (OSError, ValueError, KeyError, LookupError, EOFError) as exc:
        parser.error(str(exc))
    return 0
