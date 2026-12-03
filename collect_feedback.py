#!/usr/bin/env python3
"""Private feedback register and Friday-only summary for Jack.

Website submissions are stored immediately by the feedback service. Legacy
feedback emails are imported without marking them read. Only unsent feedback is
summarised. No visitor details or request text are committed to the public repo.
"""
import argparse
import email
import email.header
import email.utils
import hashlib
import html
import imaplib
import json
import os
import re
import urllib.request
from datetime import datetime

from send_fights import SYD, send

TAG = "[BAWA FEEDBACK]"
OWNER = "jack@topsecretimports.com.au"


def api(action=None, **values):
    base = os.environ.get("FEEDBACK_SERVICE_URL", "").rstrip("/")
    token = os.environ.get("FEEDBACK_ADMIN_TOKEN", "")
    if not base.startswith("https://") or not token:
        raise RuntimeError("Feedback service connection is not configured")
    data = json.dumps({"action": action, **values}).encode() if action else None
    request = urllib.request.Request(base + "/api/admin", data=data,
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json",
                 "User-Agent": "FightRadarFeedback/1.0", "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def decoded(value):
    return str(email.header.make_header(email.header.decode_header(value or "")))


def body_of(message):
    parts = message.walk() if message.is_multipart() else [message]
    for part in parts:
        if part.get_content_type() == "text/plain":
            raw = part.get_payload(decode=True)
            if raw:
                try:
                    return raw.decode(part.get_content_charset() or "utf-8", errors="replace")
                except LookupError:
                    return raw.decode("utf-8", errors="replace")
    return ""


def select_all_mail(mailbox):
    # Gmail's All Mail includes archived feedback and sent summaries. Its name
    # is localised, so find the special-use flag rather than assuming English.
    typ, folders = mailbox.list()
    if typ != "OK":
        raise RuntimeError("Could not list feedback mailbox folders")
    for folder in folders:
        if folder and b"\\All" in folder:
            match = re.match(r'\(.*\) (?:"[^"]*"|NIL) (.+)', folder.decode())
            if match:
                typ, _ = mailbox.select(match.group(1), readonly=True)
                if typ == "OK":
                    return
    raise RuntimeError("Could not open Gmail All Mail for reliable feedback tracking")


def fetch(mailbox):
    typ, data = mailbox.search(None, "SUBJECT", '"' + TAG + '"')
    if typ != "OK":
        raise RuntimeError("Could not search feedback mailbox")
    items = []
    for number in data[0].split():
        typ, raw = mailbox.fetch(number, "(BODY.PEEK[])")
        if typ != "OK" or not raw or not isinstance(raw[0], tuple):
            raise RuntimeError("Could not read a feedback message")
        content = raw[0][1]
        message = email.message_from_bytes(content)
        subject = decoded(message.get("Subject"))
        if TAG.lower() not in subject.lower():
            continue
        name, address = email.utils.parseaddr(decoded(message.get("From")))
        details = (subject + "\n\n" + body_of(message)).strip()[:4000]
        identity = message.get("Message-ID", "").strip() or hashlib.sha256(content).hexdigest()
        category = "Problem" if "problem" in subject.lower() else "Suggested change" if "request" in subject.lower() else "General feedback"
        items.append({"id": hashlib.sha256(identity.encode()).hexdigest(), "category": category,
                      "details": details, "section": "", "name": name[:100], "email": address[:254]})
    return items


def already_sent(mailbox, message_id):
    typ, data = mailbox.search(None, "HEADER", "Message-ID", '"' + message_id + '"')
    if typ != "OK":
        raise RuntimeError("Could not check whether the feedback summary was already sent")
    return bool(data and data[0].strip())


def build_summary(items):
    parts = []
    for item in items:
        esc = lambda key: html.escape(str(item.get(key) or ""))
        detail = esc("details").replace("\n", "<br>")
        parts.append(f'<li style="margin-bottom:24px"><b>{esc("id")[:8]} · {esc("category")}</b>'
                     f'<p>{detail}</p><p style="color:#555">Section: {esc("section") or "Not specified"}'
                     f'<br>From: {esc("name") or "Anonymous"}'
                     f'{" · " + esc("email") if item.get("email") else ""}'
                     f'<br>Status: Awaiting Jack’s decision</p></li>')
    return ('<html><body style="font:16px/1.5 Arial,sans-serif;color:#1b1b1b;max-width:720px">'
            '<h1 style="font-size:24px">Fight Radar — suggested fixes</h1>'
            f'<p>{len(items)} new feedback item(s) for your review:</p><ol>{"".join(parts)}</ol>'
            '<p>Reply with the reference numbers you want to <b>approve</b>, <b>decline</b> or '
            '<b>leave for later</b>. Suggestions stay in the private project register until you decide.</p>'
            '<p>No changes are implemented automatically.</p>'
            '<hr><p style="font-size:14px;color:#555">BAWA Fight Radar · Private Friday feedback summary</p>'
            '</body></html>')


def main(now=None, check=False):
    now = now or datetime.now(SYD)
    if not check and now.astimezone(SYD).weekday() != 4:
        print("Not Friday in Sydney — no feedback email sent")
        return
    user = os.environ.get("GMAIL_USER", "").strip()
    password = os.environ.get("GMAIL_APP_PASSWORD", "").replace(" ", "").strip()
    if not user or not password:
        raise RuntimeError("Feedback mailbox connection is not configured")
    health = api()
    with imaplib.IMAP4_SSL("imap.gmail.com") as mailbox:
        mailbox.login(user, password)
        select_all_mail(mailbox)
        emails = fetch(mailbox)
        if check:
            print(f'Connections verified: {health["counts"]["total"]} private records; '
                  f'{len(emails)} feedback email(s). Check only — no email sent.')
            return
        for item in emails:
            api("import", item=item)
        last_sent = health.get("last_sent_at")
        if last_sent and datetime.fromisoformat(last_sent.replace("Z", "+00:00")).astimezone(SYD).date() == now.astimezone(SYD).date():
            print("Friday summary already sent — later feedback stays queued for next Friday")
            return
        batch = api("prepare")
        if not batch["items"]:
            print("No new feedback — no email sent")
            return
        message_id = f'<feedback-{batch["digest"]["id"]}@bawa-fight-radar.local>'
        if not already_sent(mailbox, message_id):
            # Never merge the family/subscriber mailing list into an admin digest.
            os.environ["MAIL_TO"] = OWNER
            os.environ["FROM_NAME"] = "Fight Radar Feedback"
            os.environ["REPLY_TO"] = user
            send(f'Fight Radar — {len(batch["items"])} suggested fix(es) for your approval',
                 build_summary(batch["items"]), include_subscribers=False, message_id=message_id)
        else:
            print("Summary already in Sent Mail — completing its saved receipt")
        api("sent", id=batch["digest"]["id"])
        print(f'Recorded summary receipt for {len(batch["items"])} item(s); all await Jack’s decision')


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="Verify connections without sending or updating records")
    main(check=parser.parse_args().check)
