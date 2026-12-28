"""
Opening an email as a draft in the user's own mail program, through a
mailto: link, for them to review and send.

A mailto: draft carries only the To and Bcc addresses, subject, and a
plain-text body: no Reply-To, HTML, or attachments. It's sent from whatever account
the mail program uses.
"""

import subprocess
import sys
import webbrowser
from collections.abc import Sequence
from urllib.parse import quote


def mailto_url(to: str, subject: str, body: str, bcc: Sequence[str] = ()) -> str:
    """Return a mailto: URL that opens a draft with these fields filled in.
    Line breaks are sent as CRLF, as RFC 6068 requires."""
    return (
        f"mailto:{quote(to, safe='@')}"
        f"?subject={quote(subject, safe='')}"
        f"&body={quote(body.replace(chr(10), chr(13) + chr(10)), safe='')}"
        + (f"&bcc={quote(','.join(bcc), safe='@,')}" if bcc else "")
    )


def open_draft(to: str, subject: str, body: str, bcc: Sequence[str] = ()) -> bool:
    """Open the draft in the default mail program. Returns False if no
    program could be opened.

    On a Mac it uses `open`, which gives the link to the app chosen for
    mailto: links: Python's webbrowser (since 3.13) gives every link that
    isn't http(s) to the default browser, which may do nothing with it."""
    url = mailto_url(to, subject, body, bcc)
    if sys.platform == "darwin":
        try:
            return subprocess.run(["open", url], capture_output=True).returncode == 0
        except OSError:
            return False
    return webbrowser.open(url)
