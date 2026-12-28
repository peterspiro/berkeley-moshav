"""
Tests for the email_threads Apps Script as a whole: run under Node against
stand-ins for Gmail, the Admin SDK, and the threads sheet
(tests/email_threads_harness.js). Skipped if Node isn't installed.

All names and addresses are fictional.
"""

import base64
import email
import json
import shutil
import subprocess
from email import policy
from email.message import EmailMessage
from pathlib import Path

import pytest

HARNESS = Path(__file__).resolve().parent / "email_threads_harness.js"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node")

DOMAIN = "berkeleymoshav.org"
THREAD = f"thread@{DOMAIN}"
ALL = f"all.members@{DOMAIN}"
FORWARDING = f"admin-forwarding@{DOMAIN}"
DANA = "dana@example.org"
ALEX = "alex@example.org"
SAM = "sam@example.org"
EVE = "eve@example.net"
NOW = "2026-12-09T18:00:00Z"
# The note on a thread's first message.
FIRST_NOTE = ('[This is a "thread" message: it went to the whole list, but replies go only to '
              'the sender and others who reply. To get the replies without posting, reply with '
              'just the word "follow".]')
GROUPS = {ALL: [DANA, ALEX, SAM], f"testing@{DOMAIN}": [DANA], f"technology-circle@{DOMAIN}": [DANA, ALEX]}


def mail(frm, to, subject="Ride to the airport?", body="Anyone going Friday?", cc=None,
         delivered=None, **extra):
    msg = EmailMessage()
    msg["From"] = frm
    msg["To"] = to
    if cc:
        msg["Cc"] = cc
    msg["Subject"] = subject
    msg["Delivered-To"] = delivered or to.split("<")[-1].rstrip(">")
    for name, value in extra.items():
        msg[name.replace("_", "-")] = value
    msg.set_content(body)
    return msg


def gmail_payload(part, attachments):
    """A message part as the Gmail API's "full" format gives it, attachments'
    data kept in attachments (by ID) as Gmail keeps them apart."""
    out = {"mimeType": part.get_content_type(), "filename": part.get_filename() or "",
           "headers": [{"name": k, "value": str(v)} for k, v in part.items()]}
    if part.is_multipart():
        out["parts"] = [gmail_payload(p, attachments) for p in part.iter_parts()]
        out["body"] = {"size": 0}
        return out
    data = base64.urlsafe_b64encode(part.get_payload(decode=True) or b"").decode()
    if out["filename"]:
        key = f"att{len(attachments) + 1}"
        attachments[key] = data
        out["body"] = {"attachmentId": key}
    else:
        out["body"] = {"data": data}
    return out


class Box:
    """A mailbox and sheet carried from one run of the script to the next."""

    def __init__(self, **kw):
        self.mailbox, self.props, self.sheets, self.sent = [], {}, None, []
        self.groups = kw.get("groups", GROUPS)
        self.n = 0
        self.gmail_labels, self.logs = [], []

    def deliver(self, msg, spam=False):
        self.n += 1
        raw = base64.urlsafe_b64encode(bytes(msg)).decode().rstrip("=")
        attachments = {}
        payload = gmail_payload(msg, attachments)
        self.mailbox.append({"id": f"in{self.n}", "raw": raw, "labels": ["SPAM" if spam else "INBOX", "UNREAD"],
                             "payload": payload, "attachments": attachments, "new": True})
        return f"in{self.n}"

    def not_spam(self, msg_id):
        m = next(m for m in self.mailbox if m["id"] == msg_id)
        m["labels"] = ["INBOX"] + [x for x in m["labels"] if x != "SPAM"]
        m["unspammed"] = True

    def run(self, *functions, now=NOW, history_expired=False):
        if self.sheets is None:
            functions = ("installTriggers",) + functions
        data = {"mailbox": self.mailbox, "groups": self.groups,
                "props": self.props, "sheets": self.sheets, "now": now, "run": list(functions),
                "labels": self.gmail_labels, "historyExpired": history_expired}
        result = subprocess.run(["node", str(HARNESS)], input=json.dumps(data),
                                capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
        out = json.loads(result.stdout)
        assert not out["errors"], out["errors"]
        for m in out["mailbox"]:
            m["new"] = m["unspammed"] = m["read"] = False
        self.gmail_labels, self.logs = out["labels"], out["logs"]
        self.mailbox, self.props, self.sheets = out["mailbox"], out["props"], out["sheets"]
        new = [email.message_from_bytes(base64.urlsafe_b64decode(s["raw"] + "=="),
                                        policy=policy.default) for s in out["sent"]]
        self.sent += new
        return new

    def threads(self):
        return self.sheets["Threads"][1:]

    def labels(self, msg_id):
        return next(m for m in self.mailbox if m["id"] == msg_id)["labels"]


def body_text(msg):
    return "\n".join(part.get_content() for part in msg.walk()
                     if part.get_content_type() == "text/plain")


def start(box, **kw):
    box.deliver(mail(f"Dana Smith <{DANA}>", THREAD, **kw))
    (first,) = box.run("processMail")
    code = box.threads()[0][0]
    return first, code


class TestNewThread:
    def test_sent_to_the_audience_with_replies_to_the_thread(self):
        box = Box()
        first, code = start(box, cc=f"Alex Green <{ALEX}>, {ALL}")
        address = f"thread+{code}@{DOMAIN}"
        assert str(first["From"]) == f"Dana Smith via thread <{THREAD}>"
        assert str(first["To"]) == address
        assert str(first["Reply-To"]) == address
        assert str(first["Bcc"]) == ALL
        assert str(first["Subject"]) == "[thread] Ride to the airport?"
        text = body_text(first)
        assert FIRST_NOTE in text
        assert "Anyone going Friday?" in text
        row = box.threads()[0]
        assert row[1] == THREAD and row[4] == DANA and row[8] == "open"
        assert row[5] == f"Dana Smith <{DANA}>\nAlex Green <{ALEX}>"
        assert box.labels("in1") == ["UNREAD", "Label_1"]
        assert box.props["historyId"] == "600"

    def test_note_is_above_the_message_in_its_text(self):
        # A list adds its footer to the end of the first text part, so the
        # note and the message must be one part, or the footer goes between.
        box = Box()
        first, _ = start(box)
        assert first.get_content_type() == "text/plain"
        text = first.get_content()
        assert text.rstrip("\n") == f"{FIRST_NOTE}\n\nAnyone going Friday?"

    def test_html_and_attachment_kept(self):
        box = Box()
        msg = mail(f"Dana Smith <{DANA}>", THREAD, body="Plain version")
        msg.add_alternative("<html><body><p>HTML <b>version</b></p></body></html>", subtype="html")
        msg.add_attachment(b"%PDF-1.4 fake", maintype="application", subtype="pdf",
                           filename="map.pdf")
        box.deliver(msg)
        (first,) = box.run("processMail")
        assert first.get_content_type() == "multipart/mixed"
        body, attachment = first.iter_parts()
        plain, html = body.iter_parts()
        assert plain.get_content().startswith(f"{FIRST_NOTE}\n\nPlain version")
        html_text = html.get_content()
        assert html_text.index("<body>") < html_text.index("replies go only")
        assert html_text.index("replies go only") < html_text.index("<p>HTML <b>version</b></p>")
        assert attachment.get_filename() == "map.pdf"
        assert attachment.get_payload(decode=True) == b"%PDF-1.4 fake"

    def test_non_member_goes_to_the_admins(self):
        box = Box()
        box.deliver(mail(f"Eve <{EVE}>", THREAD))
        (sent,) = box.run("processMail")
        assert str(sent["To"]) == FORWARDING
        assert str(sent["Reply-To"]) == EVE
        assert "Not passed on" in body_text(sent) and f"all.members@" in body_text(sent)
        assert box.threads() == []

    def test_testing_alias_only_for_its_members(self):
        box = Box()
        box.deliver(mail(f"Alex <{ALEX}>", f"thread-testing@{DOMAIN}"))
        (sent,) = box.run("processMail")
        assert str(sent["To"]) == FORWARDING
        box.deliver(mail(f"Dana <{DANA}>", f"thread-tech@{DOMAIN}"))
        (sent,) = box.run("processMail")
        assert str(sent["Bcc"]) == f"technology-circle@{DOMAIN}"
        assert str(sent["Subject"]).startswith("[thread] ")

    def test_everyone_alias_started_by_all_members(self):
        broad = "berkeley.moshav@urbanmoshav" + ".org"
        box = Box()
        box.deliver(mail(f"Dana <{DANA}>", f"thread-everyone@{DOMAIN}"))
        (sent,) = box.run("processMail")
        assert str(sent["Bcc"]) == broad
        box.deliver(mail(f"Eve <{EVE}>", f"thread-everyone@{DOMAIN}"))
        (sent,) = box.run("processMail")
        assert str(sent["To"]) == FORWARDING

    def test_bcc_to_the_alias(self):
        box = Box()
        box.deliver(mail(f"Dana <{DANA}>", ALEX, delivered=THREAD))
        (sent,) = box.run("processMail")
        assert str(sent["Bcc"]) == ALL
        # Alex was in To, so is in the thread from the start.
        assert ALEX in box.threads()[0][5]


class TestReplies:
    def test_newcomer_joins_and_gets_the_summary(self):
        box = Box()
        first, code = start(box, cc=f"Alex Green <{ALEX}>")
        address = f"thread+{code}@{DOMAIN}"
        box.deliver(mail(f"Sam Lee <{SAM}>", address, subject=f"Re: {first['Subject']}",
                         body="I'm going too", In_Reply_To=str(first["Message-ID"])))
        passed, summary = box.run("processMail")
        assert str(passed["Bcc"]) == f"{DANA}, {ALEX}"
        assert str(passed["From"]) == f"Sam Lee via thread <{THREAD}>"
        assert str(passed["Reply-To"]) == address
        assert str(passed["In-Reply-To"]) == str(first["Message-ID"])
        assert str(first["Message-ID"]) in str(passed["References"])
        assert "I'm going too" in body_text(passed)
        assert "[" not in body_text(passed)  # No note on a reply.
        assert str(summary["To"]) == SAM
        assert "Anyone going Friday?" in body_text(summary)
        assert "I'm going too" not in body_text(summary)
        assert SAM in box.threads()[0][5]

    def test_reply_passed_on_as_it_is(self):
        box = Box()
        first, code = start(box)
        msg = mail(f"Sam Lee <{SAM}>", f"thread+{code}@{DOMAIN}", body=(
            "I'm going too\n\nOn Tue, Dana Smith wrote:\n> Anyone going Friday?\n"))
        msg.add_alternative('<div>I\'m going too</div><div class="gmail_quote">'
                            '<div class="gmail_attr">On Tue, Dana wrote:</div><blockquote>'
                            'Anyone going Friday?</blockquote></div>', subtype="html")
        box.deliver(msg)
        passed, _ = box.run("processMail")
        plain, html = passed.iter_parts()
        text = plain.get_content()
        assert text.startswith("I'm going too\n\nOn Tue") and "[" not in text
        assert html.get_content().startswith("<div>I'm going too</div><div class=\"gmail_quote\">")

    def test_reply_all_to_the_first_message_isnt_sent_twice(self):
        box = Box()
        dana_msg = mail(f"Dana Smith <{DANA}>", THREAD, cc=f"Alex <{ALEX}>",
                        Message_ID="<first@example.org>")
        box.deliver(dana_msg)
        box.run("processMail")
        box.deliver(mail(f"Sam <{SAM}>", f"thread+{box.threads()[0][0]}@{DOMAIN}", body="Me too"))
        box.run("processMail")
        # Alex replies to all on Dana's own message: to Dana and the bare alias.
        box.deliver(mail(f"Alex <{ALEX}>", f"Dana <{DANA}>", cc=THREAD, body="Count me in",
                         In_Reply_To="<first@example.org>", delivered=THREAD))
        (passed,) = box.run("processMail")
        assert str(passed["Bcc"]) == SAM

    def test_stop_leaves_the_thread(self):
        box = Box()
        _, code = start(box)
        address = f"thread+{code}@{DOMAIN}"
        box.deliver(mail(f"Sam <{SAM}>", address, body="Me too"))
        box.run("processMail")
        box.deliver(mail(f"Sam <{SAM}>", address, body="stop"))
        (note,) = box.run("processMail")
        assert str(note["To"]) == SAM and "left this thread" in body_text(note)
        assert SAM not in box.threads()[0][5]
        box.deliver(mail(f"Dana <{DANA}>", address, body="Still going?"))
        assert box.run("processMail") == []  # Nobody else left to send it to.

    def test_follow_joins_without_being_passed_on(self):
        box = Box()
        _, code = start(box)
        address = f"thread+{code}@{DOMAIN}"
        box.deliver(mail(f"Sam Lee <{SAM}>", address, body="Follow\n\nSent from my phone"))
        (summary,) = box.run("processMail")  # Nothing passed on to Dana.
        assert str(summary["To"]) == SAM
        text = body_text(summary)
        assert text.startswith("You're following this thread. Here are its messages so far")
        assert "Anyone going Friday?" in text
        assert SAM in box.threads()[0][5]
        box.deliver(mail(f"Dana <{DANA}>", address, body="Still going?"))
        (passed,) = box.run("processMail")
        assert str(passed["Bcc"]) == SAM

    def test_follow_from_someone_in_the_thread_does_nothing(self):
        box = Box()
        _, code = start(box)
        box.deliver(mail(f"Dana <{DANA}>", f"thread+{code}@{DOMAIN}", body="follow"))
        assert box.run("processMail") == []

    def test_follow_after_stop_rejoins(self):
        box = Box()
        _, code = start(box)
        address = f"thread+{code}@{DOMAIN}"
        box.deliver(mail(f"Sam <{SAM}>", address, body="Me too"))
        box.run("processMail")
        box.deliver(mail(f"Sam <{SAM}>", address, body="stop"))
        box.run("processMail")
        box.deliver(mail(f"Sam <{SAM}>", address, body="follow"))
        (summary,) = box.run("processMail")
        assert str(summary["To"]) == SAM and "Me too" in body_text(summary)
        assert SAM in box.threads()[0][5]

    def test_reply_saying_more_than_follow_is_passed_on(self):
        box = Box()
        _, code = start(box)
        box.deliver(mail(f"Sam <{SAM}>", f"thread+{code}@{DOMAIN}", body="Follow the signs"))
        passed, summary = box.run("processMail")
        assert str(passed["Bcc"]) == DANA and "Follow the signs" in body_text(passed)
        assert body_text(summary).startswith("You've joined this thread by replying")

    def test_closed_thread(self):
        box = Box()
        _, code = start(box)
        box.deliver(mail(f"Sam <{SAM}>", f"thread+{code}@{DOMAIN}", body="Late reply"))
        (note,) = box.run("processMail", now="2027-03-20T00:00:00Z")
        assert str(note["To"]) == SAM and "closed" in body_text(note)
        assert box.threads()[0][8] == "closed"

    def test_unknown_code_goes_to_the_admins(self):
        box = Box()
        box.deliver(mail(f"Sam <{SAM}>", f"thread+zzzz@{DOMAIN}"))
        (sent,) = box.run("processMail")
        assert str(sent["To"]) == FORWARDING and "no thread has that code" in body_text(sent)


class TestLeftAlone:
    def test_automatic_reply(self):
        box = Box()
        _, code = start(box)
        box.deliver(mail(f"Sam <{SAM}>", f"thread+{code}@{DOMAIN}", body="I'm away",
                         Auto_Submitted="auto-replied"))
        assert box.run("processMail") == []
        assert "Label_1" in box.labels("in2")
        assert SAM not in box.threads()[0][5]

    def test_own_copy_back_from_the_list(self):
        box = Box()
        first, code = start(box)
        copy = mail(str(first["From"]), f"thread+{code}@{DOMAIN}", subject=str(first["Subject"]),
                    delivered=f"admin@{DOMAIN}", Message_ID=str(first["Message-ID"]))
        box.deliver(copy)
        assert box.run("processMail") == []
        assert box.threads()[0][5] == f"Dana Smith <{DANA}>"

    def test_post_to_a_list_the_alias_is_on(self):
        box = Box()
        box.deliver(mail(f"Dana <{DANA}>", ALL, delivered=THREAD,
                         List_Id=f"<all.members.{DOMAIN}>"))
        assert box.run("processMail") == []
        assert box.threads() == []

    def test_mail_to_admin_itself(self):
        box = Box()
        box.deliver(mail(f"Sam <{SAM}>", f"admin@{DOMAIN}"))
        assert box.run("processMail") == []
        assert box.labels("in1") == ["INBOX", "UNREAD"]


def verified(result="pass"):
    return {"Authentication_Results": f"mx.google.com; dkim=pass header.i=@example.org; "
                                      f"dmarc={result} (p=NONE) header.from=example.org"}


class TestSpam:
    def test_verified_members_message_is_passed_on_once(self):
        box = Box()
        box.deliver(mail(f"Dana Smith <{DANA}>", THREAD, **verified()), spam=True)
        (first,) = box.run("processMail")
        assert str(first["Bcc"]) == ALL and "Anyone going Friday?" in body_text(first)
        assert len(box.threads()) == 1
        assert box.labels("in1") == ["UNREAD", "Label_1"]  # Out of Spam.
        box.not_spam("in1")  # Gmail's history lists it as taken out of Spam.
        assert box.run("processMail") == []

    def test_verified_members_reply_is_passed_on(self):
        box = Box()
        _, code = start(box)
        box.deliver(mail(f"Sam <{SAM}>", f"thread+{code}@{DOMAIN}", body="Me too", **verified()),
                    spam=True)
        passed, summary = box.run("processMail")
        assert str(passed["Bcc"]) == DANA and str(summary["To"]) == SAM

    def test_member_only_of_another_aliass_group_is_not_passed_on(self):
        box = Box()
        box.deliver(mail(f"Alex <{ALEX}>", f"thread-testing@{DOMAIN}", **verified()), spam=True)
        assert box.run("processMail") == []

    def test_unknown_code_from_a_member_goes_to_the_admins(self):
        box = Box()
        box.deliver(mail(f"Dana <{DANA}>", f"thread+zzzz@{DOMAIN}", **verified()), spam=True)
        (sent,) = box.run("processMail")
        assert str(sent["To"]) == FORWARDING and "no thread has that code" in body_text(sent)

    def test_not_spam_works_for_one_that_wasnt_reported(self):
        box = Box()
        box.deliver(mail(f"Dana <{DANA}>", THREAD), spam=True)
        assert box.run("processMail") == []
        box.not_spam("in1")
        (first,) = box.run("processMail")
        assert str(first["Bcc"]) == ALL

    def test_deleted_from_spam_is_not_passed_on(self):
        box = Box()
        box.deliver(mail(f"Dana <{DANA}>", THREAD), spam=True)
        box.run("processMail")
        box.not_spam("in1")
        box.mailbox[0]["labels"] = ["TRASH"]
        assert box.run("processMail") == []

    @pytest.mark.parametrize("extra", [{}, verified("fail")])
    def test_unverified_sender_is_only_logged(self, extra):
        box = Box()
        box.deliver(mail(f"Dana <{DANA}>", THREAD, **extra), spam=True)
        assert box.run("processMail") == []
        assert any("didn't pass DMARC" in line for line in box.logs)

    def test_other_spam_stays_quiet(self):
        box = Box()
        box.deliver(mail(f"Eve <{EVE}>", THREAD, **verified()), spam=True)
        box.deliver(mail(f"Eve <{EVE}>", f"thread+zzzz@{DOMAIN}", **verified()), spam=True)
        box.deliver(mail(f"Dana <{DANA}>", f"admin@{DOMAIN}", **verified()), spam=True)
        box.deliver(mail(f"Dana <{DANA}>", THREAD, Auto_Submitted="auto-replied", **verified()),
                    spam=True)
        assert box.run("processMail") == []

    def test_reply_from_a_nonmember_is_reported_once_then_passed_on(self):
        box = Box()
        _, code = start(box)
        box.deliver(mail(f"Eve <{EVE}>", f"thread+{code}@{DOMAIN}", body="Me too", **verified()),
                    spam=True)
        (notice,) = box.run("processMail")
        assert str(notice["To"]) == FORWARDING and notice["Bcc"] is None
        text = body_text(notice)
        assert EVE in text and "Report not spam" in text and "Me too" not in text
        assert EVE not in box.threads()[0][5]
        assert "SPAM" in box.labels("in2") and "Label_1" not in box.labels("in2")
        next(m for m in box.mailbox if m["id"] == "in2")["new"] = True  # Looked at again.
        assert box.run("processMail") == []
        box.not_spam("in2")
        passed, summary = box.run("processMail")
        assert str(passed["Bcc"]) == DANA and str(summary["To"]) == EVE

    def test_found_when_the_history_has_expired(self):
        box = Box()
        box.run()
        box.deliver(mail(f"Dana <{DANA}>", THREAD, **verified()), spam=True)
        (first,) = box.run("processMail", history_expired=True)
        assert str(first["Bcc"]) == ALL
        assert box.run("processMail", history_expired=True) == []

    def test_losing_another_label_doesnt_matter(self):
        box = Box()
        box.deliver(mail(f"Dana <{DANA}>", THREAD))
        box.run()
        box.mailbox[0].update(new=False, read=True)
        assert box.run("processMail") == []


def test_install_triggers_makes_the_sheet_and_label():
    box = Box()
    box.run()
    assert box.sheets["Threads"][0][0] == "Code"
    assert box.sheets["Messages"][0] == ["Code", "Time", "From", "Text"]
    assert box.props["historyId"] == "500" and box.props["sheetId"] == "sheet-1"
