"""A keyboard-first, line-oriented setup that works without curses."""

import getpass
import os
import shutil
import sys
import textwrap
import warnings
from pathlib import Path

from .core import Sorter
from .evaluate import Impact
from .inbox import GMAIL, Message, connect, from_directory, varied
from .setup import GOAL, Session


def default_path():
    return Path.home() / ".mailwisp" / "profile.json"


def safe(text):
    # A message must never send escape sequences or bidi controls to the terminal.
    return " ".join("".join(c if c.isprintable() else " " for c in text).split())


def width():
    return max(28, min(76, shutil.get_terminal_size().columns - 2))


def title(step):
    if sys.stdout.isatty() and os.environ.get("TERM") != "dumb" and not os.getenv("NO_COLOR"):
        print("\033[2J\033[H\033[1;36mMailwisp\033[0m   /   " + step)
    else:
        print("\nMailwisp   /   " + step)
    print("-" * width())


def bar(n):
    done = min(20, n * 20 // GOAL)
    return "[" + "#" * done + "." * (20 - done) + f"]   {n} / {GOAL} labelled"


def examples():
    topics = [
        ("air", "Flight confirmation to Perth"),
        ("billing", "Invoice due for studio rent"),
        ("shop", "Weekend sale ends tonight"),
        ("digest", "Weekly tech newsletter"),
        ("calendar", "Invitation to the project meeting"),
        ("jobs", "Your job application update"),
        ("ticket", "Customer support ticket resolved"),
        ("friends", "Dinner at our place"),
        ("bank", "Your monthly account statement"),
        ("hotel", "Booking confirmation in Sydney"),
    ]
    for i in range(60):
        name, subject = topics[i % len(topics)]
        yield Message(f"demo-{i}", f"{subject} #{i + 1}", f"{name}@example.test")


def read_inbox(host):
    print(f"\nRead-only IMAP over TLS on {safe(host)} (port 993).")
    print("Reads up to 150 recent sender, subject and message ID headers.")
    print("No attachments or bodies. Your login is never saved by Mailwisp.")
    if host == GMAIL:
        print("Use a Google app password from https://myaccount.google.com/apppasswords")
        print("If unavailable, go back and choose exported .eml files.")
    print("An app password can grant wider access. Never give it to an agent.")
    user = input("Email address (blank to go back) > ").strip()
    if not user:
        return None
    if not sys.stdin.isatty():
        raise ValueError("Use a private terminal for sign-in.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            password = getpass.getpass("App password (hidden) > ")
        except getpass.GetPassWarning:
            raise ValueError("Cannot hide input. Use a private terminal.") from None
    if not password:
        return None
    if host == GMAIL:
        password = password.replace(" ", "")
    print("Reading headers, then disconnecting...")
    return connect(host, user, password)


def source(path):
    while True:
        title("1  Connect an inbox")
        print("Teach Mailwisp with 50 examples. Stop and resume any time.")
        print("To label, choose where each message belongs, then press Enter.")
        print("Your inbox stays unchanged. Only your local profile learns.")
        print("Profile  " + safe(str(path)))
        print("\n  1   Gmail          read-only headers")
        print("  2   Other IMAP     read-only headers")
        print("  3   Local folder   exported .eml files")
        print("  4   Practice       fictional messages, nothing saved")
        answer = input("\nChoose 1-4 or q to quit > ").strip().lower()
        if answer == "q":
            return None, False
        if answer == "4":
            return list(examples()), True
        try:
            if answer == "3":
                directory = input("Path to .eml folder > ").strip().strip('"')
                if not directory:
                    continue
                items = list(from_directory(directory))
            elif answer in ("1", "2"):
                host = GMAIL if answer == "1" else input("Trusted IMAP hostname > ").strip()
                if not host:
                    continue
                items = read_inbox(host)
                if items is None:
                    continue
            else:
                continue
            if items:
                return items, False
            print("No messages found.")
        except (ValueError, OSError) as exc:
            print(safe(str(exc)))
        input("Press Enter to return > ")


def preview(model, items):
    title("Preview   /   no mailbox changes")
    if not items:
        print("No new examples. Reopen with more mail to preview suggestions.")
        return
    for item in items[:10]:
        p = item.predict(model)
        folder = p["folder"] or "Unknown"
        status = " [review]" if p["review"] else ""
        print(
            textwrap.shorten(
                safe(f"{folder}{status}  |  {item.subject or item.sender}"),
                width=width(),
                placeholder="...",
            )
        )
    print("\nReview every suggestion. Nothing has been moved or labelled in your inbox.")


def show_message(item):
    print("\nFrom      " + safe(item.sender or "Unknown")[: width() - 10])
    print(
        textwrap.fill(
            safe(item.subject) or "(no subject)",
            width=width(),
            initial_indent="Subject   ",
            subsequent_indent="          ",
        )
    )
    if item.body:
        print(textwrap.fill(safe(item.body)[:180], width=width()))


def show_folders(session):
    print(
        textwrap.fill(
            "   ".join(f"{i} {safe(s)}" for i, s in enumerate(session.choices, 1)),
            width=width(),
        )
    )


def check_suggestions(session, pending):
    """Ask first, then score. Do not update the model or profile."""
    checked = matched = unflagged = wrong_unflagged = 0
    impact = Impact()
    for item in pending[:10]:
        title("Check suggestions   /   no changes saved")
        print("Choose a folder before seeing the prediction. No training.")
        show_message(item)
        show_folders(session)
        while True:
            answer = input("Folder number  /  s skip  /  q see results > ").strip().lower()
            if answer in ("q", "s"):
                break
            if answer.isdecimal() and len(answer) <= 3 and 1 <= int(answer) <= len(session.choices):
                break
            print("Choose a listed number, s or q.")
        if answer == "q":
            break
        if answer == "s":
            continue
        expected = session.choices[int(answer) - 1]
        if session.model.profile.folders:
            prediction = item.predict(session.model)
        else:
            base, prediction = session.model.predict_pair(
                item.subject, item.body, sender=item.sender
            )
            impact.record(base["folder"] == expected, prediction["folder"] == expected)
        correct = prediction["folder"] == expected
        checked += 1
        matched += correct
        unflagged += not prediction["review"]
        wrong_unflagged += not correct and not prediction["review"]
    title("Results   /   no changes saved")
    if checked:
        print(f"Matched {matched} of {checked} choices.")
        if not session.model.profile.folders:
            print(f"Without your lessons, the model matched {impact.both_correct + impact.hurt}.")
            print(f"Your lessons helped on {impact.helped} and hurt on {impact.hurt}.")
        print(f"{wrong_unflagged} mistakes among {unflagged} suggestions without a review flag.")
        print("Small samples can be misleading. Keep reviewing important messages.")
    else:
        print("No messages scored.")


def teach(session, items):
    pending = varied(items, session.model.profile.lessons)
    if not pending:
        preview(session.model, pending)
        return
    title("2  Choose your folders")
    print(f"{len(pending)} available   {bar(session.count)}")
    print("Choose where you would file each message. Skip anything unclear.")
    if session.path:
        print("Saves locally after each label. Keep this profile private.")
    if (
        not session.model.profile.folders
        and not session.model.profile.weights
        and not session.count
    ):
        print("\nBuilt in   " + ", ".join(session.choices))
        print("Press Enter to use these folders and add more as you go.")
        print("Or enter only your own folders, separated by commas.")
        print("For example   Work, Family, Orders, Read later")
        while True:
            answer = input("Folders (q to quit) > ").strip()
            if answer.lower() == "q":
                return
            if not answer:
                break
            try:
                session.configure([s.strip() for s in answer.split(",")])
                break
            except ValueError as exc:
                print(exc)
    notice = ""
    while True:
        title("3  Teach your sorter" if session.path else "Practice   /   no changes saved")
        print(bar(session.count))
        if notice:
            print(safe(notice))
        notice = ""
        finished = session.count >= GOAL or not pending
        if finished:
            if session.count >= GOAL:
                print(
                    "\nSetup complete. Your profile is ready for review."
                    if session.path
                    else "\nPractice complete. Nothing was saved."
                )
            else:
                print("\nOut of examples. Resume with more messages later.")
            if pending:
                print("Type t to check up to 10 suggestions before seeing predictions.")
            undo = "  /  u undo last" if session.history else ""
            answer = input(f"Enter to preview{undo}  /  q finish > ").strip().lower()
            if answer == "t" and pending:
                check_suggestions(session, pending)
                return
            if not answer:
                preview(session.model, pending)
                return
        else:
            item = pending[0]
            result = item.predict(session.model)
            suggestion = result["folder"]
            show_message(item)
            if suggestion:
                print(
                    "\nSuggested   "
                    + safe(suggestion)
                    + ("   [check carefully]" if result["review"] else "")
                )
            else:
                print("\nNo clear suggestion yet. Choose a folder below.")
            show_folders(session)
            print(
                "\nNumber = choose"
                + ("   Enter = accept" if suggestion else "")
                + ("" if session.model.profile.folders else "   + = new folder")
            )
            print("s = skip   u = undo last label   q = finish")
            answer = input("Choice > ").strip().lower()
        if answer == "q":
            return
        if answer == "u":
            try:
                pending.insert(0, session.undo())
                notice = "Last label undone."
            except ValueError as exc:
                notice = str(exc)
            continue
        if finished:
            continue
        if answer == "s":
            pending.pop(0)
            continue
        if not answer and suggestion:
            label = suggestion
        elif answer == "+" and not session.model.profile.folders:
            label = input("New folder > ").strip()
            if not label:
                continue
        elif answer.isdecimal() and len(answer) <= 3 and 1 <= int(answer) <= len(session.choices):
            label = session.choices[int(answer) - 1]
        else:
            notice = "Choose a listed number or command."
            continue
        try:
            session.label(item, label)
        except ValueError as exc:
            notice = str(exc)
            continue
        pending.pop(0)
        notice = ("Saved" if session.path else "Practised") + "  /  " + label


def launch(path=None, model_path=None, *, items=None, preview_only=False):
    """Run setup on an optional iterable supplied by a trusted host application."""
    path = Path(path).expanduser() if path else default_path()
    try:
        demo = False
        if items is None:
            items, demo = source(path)
        if items is None:
            return 0
        if demo:
            path = None
        elif not preview_only:
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        model = Sorter(model_path, profile=path if path and path.exists() else None)
        session = Session(model, path)
        if preview_only:
            preview(model, list(items))
        else:
            teach(session, list(items))
        if path and path.exists():
            print(f"\n{session.count} labelled   /   " + safe(str(path)))
            print("Use this profile again to resume or preview. Keep it private.")
    except (KeyboardInterrupt, EOFError):
        print("\nStopped. Completed labels were saved for non-practice sessions.")
    return 0
