#!/usr/bin/env python3
"""
Opens a draft email asking the Gather members who haven't linked a Google
account to do so, with their addresses in Bcc.

Gather's invitation lets a member choose a password instead of signing in
with Google, without saying what that costs them: Gather shares the Shared
Drive with a member's Google address, and groups_drive_sync.gs fills the
email lists from the drive, so a member with no Google address gets
neither. Only the member can link one: an admin can't fill it in.

It finds the adults in the Gather directory who haven't left, have an
email address outside the Workspace, and have no Google Email, and lists
them. -m keeps only those whose name contains it, and -x leaves out those
whose name does (both can be repeated). Then it opens the draft in your
own mail program, for you to review and send: the script sends nothing,
and changes nothing in Gather. The draft comes from whatever account your
mail program uses, with To left empty (put your own address there if it
won't send without one).

A member who only appears in the directory, and can't sign in to Gather,
is listed too, since the directory's export doesn't tell them apart:
leave them out with -x.

Requires your Gather login in ~/.gather; doesn't use Google.

Usage:
    python email_google_sign_in.py -n
    python email_google_sign_in.py
    python email_google_sign_in.py -m Dana -m "Alex Green"
    python email_google_sign_in.py -x Smith
"""

import argparse
import sys
from datetime import date

from playwright.sync_api import sync_playwright

from util.credentials import load_credentials
from util.gather_utils import (GATHER_BASE_URL, GatherUser, close_log, fetch_all_gather_users, init_log,
                               launch_browser, log, login)
from util.mail_draft import open_draft
from util.super_admins import candidates, personal_address

SUBJECT = "Please sign in to Gather with Google"
BODY = f"""\
Hi,

You should have received an invitation to Gather, our community's website ({GATHER_BASE_URL}). Please choose "Sign in with Google" when you use it. That's also what gives you access to our shared files and adds you to the community email list.

If you don't have a Google account, you can make one with your current email address, and you don't need Gmail. Go to https://accounts.google.com/signup and choose "Use your existing email".

If you've already set a Gather password, sign in, edit your profile, and click "link one" beside "Google ID".

If your invitation link has expired, let me know and I'll send a new one.

Thanks!
"""


def fetch_users() -> list[GatherUser]:
    email, password = load_credentials()
    init_log()
    with sync_playwright() as pw:
        browser = launch_browser(pw)
        page = browser.new_page()
        try:
            login(page, GATHER_BASE_URL, email, password)
            return fetch_all_gather_users(page, GATHER_BASE_URL)
        except RuntimeError as e:
            log("ERROR", "login", str(e))
            sys.exit(f"Error: couldn't log in to Gather: {e}")
        finally:
            close_log()
            browser.close()


def without_google(users: list[GatherUser], today: date, only: list[str] = (),
                   exclude: list[str] = ()) -> list[GatherUser]:
    """The current adults with an address to write to and no Google Email,
    sorted by name: those whose name contains any of `only` (if given) and
    none of `exclude`, ignoring case and accents."""
    def ids(query: str) -> set[str]:
        return {u.user_id for u in candidates(users, today, query)}

    kept = set().union(*(ids(q) for q in only or [""]))
    kept -= set().union(*(ids(q) for q in exclude))
    return [u for u in candidates(users, today)
            if u.user_id in kept and not u.google_email and personal_address(u)]


def bcc_addresses(users: list[GatherUser]) -> list[str]:
    """Their addresses, each once (a household may share one)."""
    return list(dict.fromkeys(personal_address(u) for u in users))


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("-m", "--member", action="append", default=[],
                        help="write only to members whose name contains this (repeatable)")
    parser.add_argument("-x", "--exclude", action="append", default=[],
                        help="leave out members whose name contains this (repeatable)")
    parser.add_argument("-n", "--dry-run", action="store_true",
                        help="print the email and who it's for, without opening a draft")
    args = parser.parse_args()
    if not all(q.strip() for q in args.member + args.exclude):
        parser.error("-m and -x need a name")

    users = without_google(fetch_users(), date.today(), args.member, args.exclude)
    if not users:
        print("No matching member lacks a Google account in Gather.")
        return
    print(f"{len(users)} member(s) with no Google account in Gather:")
    for u in users:
        print(f"  {u.full_name} <{personal_address(u)}>")

    bcc = bcc_addresses(users)
    if not args.dry_run:
        if open_draft("", SUBJECT, BODY, bcc):
            print("\nOpened a draft email to them, in Bcc. Check it, then send it.")
            return
        print("\nCouldn't open a mail program. Send this yourself:")
    print(f"\nBcc: {', '.join(bcc)}\nSubject: {SUBJECT}\n\n{BODY}")


if __name__ == "__main__":
    main()
