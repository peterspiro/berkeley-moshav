"""
Tests for email_threads/thread_rules.gs, the email threads project's pure
rules, run under Node (skipped if Node isn't installed).

All names and addresses are fictional.
"""

import base64
import email
import json
import shutil
import subprocess
from email import policy
from pathlib import Path

import pytest

RULES = Path(__file__).resolve().parent.parent / "email_threads" / "thread_rules.gs"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node")

ALIASES = [{"address": "thread@example.org"}, {"address": "thread-tech@example.org"}]
SENDER = {"name": "Dana Smith", "email": "dana@example.org"}


def js(expr: str, **values):
    """Evaluate expr in a context holding thread_rules.gs and values (as
    JSON globals); return the result, converted from JSON."""
    prelude = "".join(f"const {k} = {json.dumps(v)};\n" for k, v in values.items())
    program = f"""
const vm = require('vm'), fs = require('fs');
const ctx = vm.createContext({{}});
vm.runInContext(fs.readFileSync({json.dumps(str(RULES))}, 'utf8'), ctx);
const out = vm.runInContext({json.dumps(prelude + "JSON.stringify(" + expr + ")")}, ctx);
process.stdout.write(out === undefined ? 'null' : out);
"""
    result = subprocess.run(["node", "-e", program], capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


def headers(text: str):
    return js("parseHeaders(t)", t=text)


class TestHeaders:
    def test_unfolds_and_keeps_order(self):
        got = headers("Subject: Ride to\r\n the airport?\r\nTo: a@example.org\r\nTo: b@example.org")
        assert got == [["Subject", "Ride to the airport?"], ["To", "a@example.org"],
                       ["To", "b@example.org"]]

    def test_header_value_ignores_case(self):
        assert js("headerValue(parseHeaders(t), 'message-id')", t="Message-ID: <a@x>") == "<a@x>"

    def test_finds_end_of_headers_crlf_and_lf(self):
        crlf = list(b"A: 1\r\nB: 2\r\n\r\nbody")
        assert js("findHeaderEnd(b)", b=crlf) == {"headerEnd": 11, "bodyStart": 14}
        lf = list(b"A: 1\n\nbody")
        assert js("findHeaderEnd(b)", b=lf) == {"headerEnd": 4, "bodyStart": 6}

    def test_signed_bytes_are_read_as_unsigned(self):
        signed = [b - 256 if b > 127 else b for b in "é".encode()]
        assert js("utf8Decode(b)", b=signed) == "é"


class TestAddresses:
    def test_quoted_name_with_comma(self):
        got = js("parseAddressList(v)", v='"Smith, Dana" <Dana@Example.org>, alex@example.org')
        assert got == [{"name": "Smith, Dana", "email": "dana@example.org"},
                       {"name": "", "email": "alex@example.org"}]

    def test_encoded_name(self):
        got = js("parseAddressList(v)", v="=?UTF-8?B?Sm9zw6kgTMOzcGV6?= <jose@example.org>")
        assert got == [{"name": "José López", "email": "jose@example.org"}]

    def test_q_encoded_name_and_comment(self):
        got = js("parseAddressList(v)", v="=?iso-8859-1?Q?Ren=E9e_Ng?= <renee@example.org>, "
                                          "sam@example.org (Sam Lee)")
        assert got == [{"name": "Renée Ng", "email": "renee@example.org"},
                       {"name": "Sam Lee", "email": "sam@example.org"}]

    def test_group_syntax(self):
        got = js("parseAddressList(v)", v="Friends: a@example.org, b@example.org;")
        assert [p["email"] for p in got] == ["a@example.org", "b@example.org"]

    def test_alias_match_with_and_without_code(self):
        assert js("aliasMatch('Thread@Example.org', a)", a=ALIASES) == {
            "alias": ALIASES[0], "code": None}
        assert js("aliasMatch('thread-tech+k7q3@example.org', a)", a=ALIASES) == {
            "alias": ALIASES[1], "code": "k7q3"}
        assert js("aliasMatch('threads@example.org', a)", a=ALIASES) is None

    def test_alias_recipient_prefers_a_code(self):
        h = headers("Delivered-To: thread@example.org\nTo: Dana <dana@example.org>\n"
                    "Cc: thread+k7q3@example.org")
        assert js("aliasRecipient(h, a)", h=h, a=ALIASES)["code"] == "k7q3"

    def test_alias_recipient_from_bcc_via_delivered_to(self):
        h = headers("Delivered-To: thread-tech@example.org\nTo: someone@example.org")
        assert js("aliasRecipient(h, a).alias.address", h=h, a=ALIASES) == "thread-tech@example.org"

    def test_alias_recipient_from_gmails_original_to(self):
        h = headers("Delivered-To: admin@example.org\nX-Gm-Original-To: thread@example.org\n"
                    "To: someone@example.org")
        assert js("aliasRecipient(h, a).alias.address", h=h, a=ALIASES) == "thread@example.org"

    def test_not_to_an_alias(self):
        h = headers("Delivered-To: admin@example.org\nTo: admin@example.org")
        assert js("aliasRecipient(h, a)", h=h, a=ALIASES) is None


class TestAutomatic:
    @pytest.mark.parametrize("text", [
        "Auto-Submitted: auto-replied",
        "Precedence: bulk",
        "X-Autoreply: yes",
        "From: Mail Delivery Subsystem <mailer-daemon@example.net>",
        "Content-Type: multipart/report; report-type=delivery-status",
    ])
    def test_automatic(self, text):
        assert js("isAutomatic(parseHeaders(t))", t=text) is True

    def test_person(self):
        assert js("isAutomatic(parseHeaders(t))",
                  t="From: dana@example.org\nAuto-Submitted: no") is False


class TestText:
    def test_strips_gmail_quote(self):
        text = "Count me in!\n\nOn Tue, Dec 8, 2026 at 9:00 AM Dana Smith <dana@example.org>\nwrote:\n> Who's going?"
        assert js("stripQuoted(t)", t=text) == "Count me in!"

    def test_strips_one_line_quote_and_outlook(self):
        assert js("stripQuoted(t)", t="Yes\nOn Mon, Alex wrote:\n> hi") == "Yes"
        assert js("stripQuoted(t)", t="Yes\n-----Original Message-----\nFrom: x") == "Yes"

    def test_stop(self):
        assert js("isStopReply(t)", t="Stop\n\nSent from my phone\n\nOn Mon, Alex wrote:\n> hi")
        assert js("isStopReply(t)", t="stop.")
        assert not js("isStopReply(t)", t="Stop by at five if you can.")
        assert not js("isStopReply(t)", t="I can bring chairs")

    def test_follow(self):
        assert js("isFollowReply(t)", t="Follow\n\nOn Mon, Alex wrote:\n> hi")
        assert js("isFollowReply(t)", t="follow!")
        assert not js("isFollowReply(t)", t="Follow the signs to the park.")
        assert not js("isFollowReply(t)", t="stop")

    @pytest.mark.parametrize("text", [
        "FOLLOW", '"FOLLOW"', "\u201cfollow\u201d", '"Follow."', "*FOLLOW*", "\u200bFOLLOW\u200b",
        # A long signature, after "--" or made long by its links.
        "FOLLOW\n\n-- \nDana Smith\n" + "Example Organization\n" * 20,
        "FOLLOW\n\nDana Smith\nMy site <https://example.org/" + "x" * 300 + ">",
        # Quoted messages not marked with ">".
        "FOLLOW\n\nOn Mon, Dec 28, 2026 at 4:00 PM Dana Smith via thread <\n"
        "thread@example.org>\nwrote:\n\n" + "Long text. " * 40,
        "FOLLOW\n\nFrom: Dana Smith\nSent: Monday\nTo: x\n\n" + "Long text. " * 40,
        "FOLLOW\n\n*From:* Dana Smith\n*Date:* Monday\n\n" + "Long text. " * 40,
    ])
    def test_follow_as_mail_programs_send_it(self, text):
        assert js("isFollowReply(t)", t=text)

    @pytest.mark.parametrize("own", [
        "FOLLOW\r\nSent from my iPhone", "\ufffcFOLLOW\r\nSent from my iPhone",
        "\u200eFOLLOW\u200f\r\nSent from my iPhone", "FOLLOW\u2028Sent from my iPhone",
        "FOLLOW\rSent from my iPhone"])
    def test_follow_from_an_iphone(self, own):
        quoted = ("On Dec 29, 2026, at 12:53\u202fPM, Dana Smith via thread <thread@example.org> "
                  "wrote:\r\n\r\n\ufeff\r\n" + "Long text. " * 40 + "\r\n<A1.jpeg>\r\n\r\n-- \r\nLinks")
        text = own + "\r\n\r\n" + "\r\n".join("> " + line for line in quoted.split("\r\n"))
        assert js("isFollowReply(t)", t=text)

    @pytest.mark.parametrize("text", [
        "", '"Follow" is a good word', "Follow\n\n" + "Here is what I think. " * 20,
        "I'll follow", "following"])
    def test_not_follow(self, text):
        assert not js("isFollowReply(t)", t=text)

    def test_strip_quoted_keeps_similar_text(self):
        for text in ("On Monday I can.\n\nDana wrote:\nhello", "From: the airport\nTo: home"):
            assert js("stripQuoted(t)", t=text) == text

    def test_plain_text_prefers_text_part(self):
        b64 = lambda t, enc="utf-8": base64.urlsafe_b64encode(t.encode(enc)).decode().rstrip("=")
        payload = {"mimeType": "multipart/mixed", "parts": [
            {"mimeType": "multipart/alternative", "parts": [
                {"mimeType": "text/plain", "headers": [
                    {"name": "Content-Type", "value": "text/plain; charset=\"UTF-8\""}],
                 "body": {"data": b64("Café at 5")}},
                {"mimeType": "text/html", "body": {"data": b64("<p>Café</p>")}}]},
            {"mimeType": "text/plain", "filename": "notes.txt", "body": {"attachmentId": "a"}}]}
        assert js("plainTextOf(p)", p=payload) == "Café at 5"

    def test_plain_text_from_latin1_and_html_only(self):
        b64 = lambda t, enc: base64.urlsafe_b64encode(t.encode(enc)).decode()
        latin = {"mimeType": "text/plain", "headers": [
            {"name": "Content-Type", "value": "text/plain; charset=iso-8859-1"}],
            "body": {"data": b64("Renée", "latin-1")}}
        assert js("plainTextOf(p)", p=latin) == "Renée"
        html = {"mimeType": "text/html", "body": {"data": b64(
            "<html><style>p{}</style><p>Count me in &amp; Sam</p><div>Line<br>two</div></html>",
            "utf-8")}}
        assert js("plainTextOf(p)", p=html) == "Count me in & Sam\nLine\ntwo"
        assert js("plainTextOf({mimeType: 'image/png', body: {}})") == ""

    def test_html_block_after_bare_text_starts_a_line(self):
        # As an iPhone sends it: the word isn't in a block of its own.
        html = ('<html><body dir="auto">FOLLOW<div dir="ltr">Sent from my iPhone</div>'
                '<div dir="ltr"><br><blockquote type="cite">On Dec 29, 2026, at 12:53 PM, Dana via '
                'thread &lt;thread@example.org&gt; wrote:<br><br></blockquote></div>'
                '<blockquote type="cite"><div>' + "Long text. " * 40 + "</div></blockquote></body></html>")
        payload = {"mimeType": "text/html", "body": {
            "data": base64.urlsafe_b64encode(html.encode()).decode()}}
        assert js("stripQuoted(plainTextOf(p))", p=payload) == "FOLLOW\nSent from my iPhone"
        assert js("isFollowReply(plainTextOf(p))", p=payload)

    def test_html_blocks_that_meet_make_one_line_break(self):
        assert js("htmlToText(h)", h="<div><p>One</p></div> <div>Two</div><div><br></div>Three<pre>") \
            == "One\nTwo\n\nThree"

    def test_tagged_subject_drops_re_and_old_tags(self):
        assert js("taggedSubject(s)", s="Re: Fwd: Ride to the airport?") == \
            "[thread] Ride to the airport?"
        assert js("taggedSubject(s)", s="Re: [thread-testing abcd] Hi") == "[thread] Hi"
        assert js("taggedSubject(s)", s="Fwd: [thread] Hi") == "[thread] Hi"
        assert js("taggedSubject('')") == "[thread] (no subject)"

    def test_first_note(self):
        assert js("firstNote()") == (
            '[This is a "thread" message: it went to the whole list, but replies go only to '
            'the sender and others who reply. To get the replies without posting, reply with '
            'just the word "follow".]\n')

    def test_stop_note(self):
        assert js("stopNote()") == \
            'You\'ve left this thread and won\'t get its replies. Reply "follow" to rejoin.\n'

    def test_summary(self):
        text = js("summaryText(e)", e=[{"from": "Dana", "date": "Mon", "text": "First\n"},
                                       {"from": "Alex", "date": "Tue", "text": "Second"}])
        assert text.index("From: Dana") < text.index("From: Alex")
        assert "First\n" in text and "Second" in text
        assert 'To leave the thread, reply "stop".' in text
        assert text.startswith("You've joined this thread by replying")
        assert js("summaryText([], true)").startswith("You're following this thread. Here are")


class TestThreads:
    def thread(self, **kw):
        t = {"code": "k7q3", "alias": "thread@example.org", "subject": "[thread] Hi",
             "started": "2026-12-01T00:00:00Z", "initiator": "dana@example.org",
             "people": [SENDER], "messageIds": ["<orig@example.net>", "<thread.1.2@example.org>"],
             "lastMessage": "2026-12-01T00:00:00Z", "status": "open"}
        t.update(kw)
        return t

    def test_row_round_trip(self):
        t = self.thread(people=[SENDER, {"name": "", "email": "alex@example.org"}])
        assert js("threadFromRow(threadToRow(t))", t=t) == t

    def test_short_row_from_the_sheet(self):
        got = js("threadFromRow(['k7q3', 'thread@example.org', 'Hi', 's', 'dana@example.org'])")
        assert got["people"] == [] and got["messageIds"] == [] and got["status"] == "open"

    def test_dates_written_as_text(self):
        row = js("threadToRow(Object.assign(t, {started: new Date(0)}))", t=self.thread())
        assert row[3] == "1970-01-01T00:00:00.000Z"

    def test_found_by_code(self):
        threads = [self.thread(), self.thread(code="abcd")]
        assert js("threadForMessage(t, {code: 'abcd'}, 'thread@example.org').code",
                  t=threads) == "abcd"

    def test_code_of_another_alias_is_not_found(self):
        assert js("threadForMessage(t, {code: 'k7q3'}, 'thread-tech@example.org')",
                  t=[self.thread()]) is None

    def test_found_by_reference(self):
        threads = [self.thread()]
        assert js("threadForMessage(t, {references: ['<ORIG@example.net>']}, "
                  "'thread@example.org').code", t=threads) == "k7q3"
        assert js("threadForMessage(t, {references: ['<other@x>']}, 'thread@example.org')",
                  t=threads) is None

    def test_closed_after_90_days(self):
        t = self.thread(lastMessage="2026-11-01T00:00:00Z")
        assert js("isClosed(t, new Date('2027-01-31T00:00:00Z'))", t=t) is True
        assert js("isClosed(t, new Date('2027-01-29T00:00:00Z'))", t=t) is False
        assert js("isClosed(t, new Date('2026-11-02T00:00:00Z'))", t=self.thread(
            lastMessage="2026-11-01T00:00:00Z", status="closed")) is True

    def test_starting_people_leave_out_lists_and_repeats(self):
        addressed = [{"name": "Alex", "email": "alex@example.org"},
                     {"name": "", "email": "thread@example.org"},
                     {"name": "", "email": "all.members@example.org"},
                     {"name": "Dana", "email": "dana@example.org"},
                     {"name": "", "email": "alex@example.org"}]
        got = js("startingPeople(s, a, e => e.startsWith('thread') || e.startsWith('all.'))",
                 s=SENDER, a=addressed)
        assert [p["email"] for p in got] == ["dana@example.org", "alex@example.org"]

    def test_new_code_avoids_taken(self):
        code = js("newCode(new Set(['aaaa']), (() => { let n = 0; return () => n++ < 4 ? 0 : 0.5; })())")
        assert code != "aaaa" and len(code) == 4

    def test_own_message_ids(self):
        mid = js("newMessageId('example.org', () => 0.5, new Date(0))")
        assert js("isOwnMessageId(m, 'example.org')", m=mid)
        assert not js("isOwnMessageId('<abc@mail.example.net>', 'example.org')")

    def test_references_kept_short(self):
        ids = [f"<{i}@x>" for i in range(15)]
        got = js("referencesFor(i)", i=ids)
        assert got[0] == "<0@x>" and got[1:] == ids[-9:]


class TestBuildMessage:
    def build(self, entity=None, subject="Hi", at_top=False):
        h = [["From", js("formatAddress(p)", p={"name": "Dana Smith via thread",
                                                "email": "thread@example.org"})],
             ["To", "thread+k7q3@example.org"], ["Bcc", "all@example.org"],
             ["Subject", js("encodeSubject(s)", s=subject)]]
        raw = js("buildMessage({headers: h, note: 'Intro ✓', entity: e, boundary: 'BOUND', "
                 "atTop: t})", h=h, e=entity, t=at_top)
        return email.message_from_bytes(bytes(raw), policy=policy.default)

    def test_text_only_has_an_html_version_that_flows(self):
        msg = self.build()
        assert msg.get_content_type() == "multipart/alternative"
        plain, html = msg.get_payload()
        assert plain.get_content().strip() == "Intro ✓"
        assert html.get_content().strip() == "<p>Intro ✓</p>"

    def test_text_to_html(self):
        assert js("textToHtml(t)", t="One long line\n\nFrom: <a@x>\nSecond") == \
            "<p>One long line</p>\n<p>From: &lt;a@x&gt;<br>Second</p>"

    def test_no_note_leaves_the_text_alone(self):
        entity = js("rebuildEntity({mimeType: 'text/plain', headers: []}, p => utf8Encode('Hi'), '', "
                    "() => 'B')")
        assert entity["hasNote"] is True
        msg = self.build(entity)
        assert msg.get_content() == "Hi"
        assert str(msg["From"]) == "Dana Smith via thread <thread@example.org>"

    def test_entity_without_a_text_part_gets_the_intro_in_its_own_part(self):
        entity = js("rebuildEntity(p, part => [104, 105], 'Intro', (() => { let n = 0; return () => 'B' + n++; })())",
                    p={"mimeType": "image/png", "filename": "a.png", "headers": [
                        {"name": "Content-Type", "value": "image/png; name=a.png"},
                        {"name": "Content-Disposition", "value": "attachment; filename=a.png"}],
                       "body": {"attachmentId": "x"}})
        assert entity["hasNote"] is False
        msg = self.build(entity)
        image, note = msg.get_payload()
        assert note.get_content().strip() == "Intro ✓"
        assert image.get_filename() == "a.png" and image.get_payload(decode=True) == b"hi"
        note, image = self.build(entity, at_top=True).get_payload()
        assert note.get_content().strip() == "Intro ✓"
        assert image.get_filename() == "a.png" and image.get_payload(decode=True) == b"hi"

    def test_rebuild_puts_intro_in_text_and_keeps_charset_text(self):
        latin = list("Renée".encode("latin-1"))
        payload = {"mimeType": "multipart/alternative", "headers": [], "parts": [
            {"mimeType": "text/plain", "headers": [
                {"name": "Content-Type", "value": "text/plain; charset=iso-8859-1"}],
             "body": {"data": "x"}},
            {"mimeType": "text/html", "headers": [], "body": {"data": "y"}}]}
        entity = js("rebuildEntity(p, part => part.body.data === 'x' ? l : "
                    "utf8Encode('<p>Hi</p>'), 'Intro', (() => { let n = 0; return () => 'B' + n++; })())",
                    p=payload, l=latin)
        assert entity["hasNote"] is True
        msg = self.build(entity)
        plain, html = msg.get_payload()
        assert plain.get_content() == "Renée\n\nIntro\n"
        assert html.get_content() == '<p>Hi</p><br><div style="color:#555">Intro</div><br>'

    def test_note_at_top_for_the_admins(self):
        assert js("textWithNote('Hello', '[Not passed on]', true)") == "[Not passed on]\n\nHello"
        assert js("htmlWithNote('<body><p>Hi</p></body>', 'Note', true)") == \
            '<body><div style="color:#555">Note</div><br><p>Hi</p></body>'

    @pytest.mark.parametrize("text", [
        "Yes\n\nOn Mon, Alex wrote:\n> hi\n",
        "---------- Forwarded message ---------\nFrom: Alex\n\nPotluck Sunday\n",
        "Just a note\n",
    ])
    def test_text_note_at_the_end(self, text):
        assert js("textWithNote(t, '[N]')", t=text) == text.rstrip() + "\n\n[N]\n"
        assert js("textWithNote('', '[N]')") == "[N]\n"

    def test_html_note_at_the_end_after_quotes_and_forwards(self):
        block = '<br><div style="color:#555">N</div><br>'
        assert js("htmlWithNote('<p>A</p><blockquote type=\"cite\">old</blockquote>', 'N')") == \
            '<p>A</p><blockquote type="cite">old</blockquote>' + block
        fwd = ('<html><body><div class="gmail_quote">---------- Forwarded message ---------'
               '<p>Potluck Sunday</p></div></body></html>')
        assert js("htmlWithNote(h, 'N')", h=fwd) == fwd.replace("</body>", block + "</body>")

    def test_non_ascii_subject_and_name(self):
        msg = self.build(subject="Café night — who's in?")
        assert str(msg["Subject"]) == "Café night — who's in?"
        assert js("parseAddressList(encodePhrase('José López') + ' <j@example.org>')[0].name") == \
            "José López"

    def test_base64_round_trip(self):
        data = list(range(256)) * 3
        encoded = js("base64Encode(d, 0, true)", d=data)
        assert base64.urlsafe_b64decode(encoded) == bytes(data)
        assert js("base64Decode(s)", s=encoded.rstrip("=")) == data


class TestPassesDmarc:
    def passes(self, text):
        return js("passesDmarc(parseHeaders(t))", t=text)

    def test_pass(self):
        assert self.passes("Authentication-Results: mx.google.com;\r\n dkim=pass header.i=@a.example;"
                           "\r\n dmarc=pass (p=NONE sp=QUARANTINE dis=NONE) header.from=a.example")

    def test_fail_or_missing(self):
        assert not self.passes("Authentication-Results: mx.google.com; spf=pass; dmarc=fail")
        assert not self.passes("Authentication-Results: mx.google.com; spf=pass")
        assert not self.passes("Subject: dmarc=pass")

    def test_senders_own_claims_dont_count(self):
        assert not self.passes("Authentication-Results: mail.example; dmarc=pass")
        assert not self.passes("Authentication-Results: mx.google.com; dmarc=fail\r\n"
                               "Authentication-Results: mx.google.com; dmarc=pass")
        assert not self.passes("Authentication-Results: mx.google.com; spf=fail (x; dmarc=pass )")
