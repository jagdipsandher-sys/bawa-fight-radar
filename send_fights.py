#!/usr/bin/env python3
"""
BAWA Fight Radar — weekly fight email.

UFC/MMA:  pulled live from ESPN's public JSON API (no key needed).
Boxing:   read from boxing.json in this repo (no reliable free boxing API
          exists — update that file when big fights are announced).

Sends via Gmail SMTP (app password) to MAIL_TO. Refuses to send an empty
email. Writes .last_sent marker so the backup cron doesn't double-send.
"""
import json
import os
import re
import ssl
import smtplib
import sys
import time as clock
import urllib.request
from datetime import date, datetime, time, timedelta, timezone
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path
from zoneinfo import ZoneInfo

SYD = ZoneInfo("Australia/Sydney")
DAYS_AHEAD = 9  # cover this weekend + the week ahead
MARKER = ".last_sent"

# Only the Sydney Friday window may send the recurring mail. An out-of-window
# or stale runner must not surprise the list later in the day.
SEND_FROM = (9, 0)
SEND_BY = (9, 15)
PREP_FROM = (8, 45)


def send_window(now_syd):
    now_syd = now_syd.astimezone(SYD)
    hm = (now_syd.hour, now_syd.minute)
    if now_syd.weekday() != 4:
        return "closed"
    if hm < SEND_FROM:
        return "prepare" if hm >= PREP_FROM else "closed"
    return "send" if hm < SEND_BY else "closed"


def weekly_message_id(day):
    return f"<bawa-fight-radar.{day}@jagdipsandher-sys.github.io>"


def event_venue(ev):
    """Venue metadata from the event or its competitions, never the fighters."""
    candidates = [ev.get("venue"), *(c.get("venue") for c in ev.get("competitions", []))]
    records = {}
    for venue in candidates:
        if not isinstance(venue, dict):
            continue
        address = venue.get("address") or {}
        country = (address.get("country") or "").strip()
        if not country:
            continue
        city = (address.get("city") or "").strip()
        key = {"australia": "AU", "au": "AU", "aus": "AU"}.get(
            country.casefold(), country.casefold())
        records.setdefault(key, ", ".join(x for x in (city, country) if x))
    if len(records) != 1:
        return "", ""
    country, venue = next(iter(records.items()))
    return venue, country

# Reliable rule-based AU watch info ONLY — anything else stays blank (never guess).
def au_watch(event_name: str) -> str:
    n = event_name.lower()
    if n.startswith("ufc ") and any(ch.isdigit() for ch in n.split(":")[0]):
        return "Main Event (Foxtel/Kayo PPV $59.95) — prelims Paramount+/10"
    if "ufc fight night" in n or "contender series" in n:
        return "Paramount+"
    return ""


def sydney(dt_utc: datetime) -> str:
    d = dt_utc.astimezone(SYD)
    return d.strftime("%a %d %b · %I:%M%p %Z").replace(" 0", " ").replace("AM", "am").replace("PM", "pm")


def event_when(event) -> str:
    """Do not turn a confirmed date into a made-up Sydney start time."""
    if event.get("time_confirmed", True):
        return sydney(event["when_utc"])
    day = date.fromisoformat(event["local_date"])
    return day.strftime("%a %d %b").replace(" 0", " ") + " · Sydney time TBC"


def fetch_ufc(start: datetime, end: datetime, limit: int = 6):
    url = (
        "https://site.api.espn.com/apis/site/v2/sports/mma/ufc/scoreboard?dates="
        f"{start:%Y%m%d}-{end:%Y%m%d}"
    )
    with urllib.request.urlopen(url, timeout=30) as r:
        data = json.load(r)
    events = []
    for ev in data.get("events", []):
        # Contender Series starts midweek — deliberately excluded from the radar.
        if "contender series" in ev.get("name", "").lower():
            continue
        try:
            when = datetime.fromisoformat(ev["date"].replace("Z", "+00:00"))
        except (KeyError, ValueError):
            continue
        fights = []
        # Fighter -> ESPN athlete id, so headshots can be looked up by id
        # instead of being hand-typed into photos.json and going stale every
        # time the card rolls over. The id sits on the COMPETITOR, not on the
        # nested athlete object.
        ids = {}
        main_utc = None
        # ESPN lists a card in running order, so the MAIN EVENT IS LAST. Take
        # it from the end, or the "headline" bouts are actually early prelims.
        for idx, comp in enumerate(list(reversed(ev.get("competitions", [])))[:limit]):
            names = []
            for c in comp.get("competitors", []):
                nm = (c.get("athlete") or {}).get("displayName", "")
                if not nm:
                    continue
                names.append(nm)
                if c.get("id"):
                    ids[nm.lower()] = str(c["id"])
            if len(names) == 2:
                fights.append(f"{names[0]} vs {names[1]}")
            # the main event carries its own start time, hours after the
            # prelims the event-level date refers to
            if idx == 0 and comp.get("date"):
                try:
                    main_utc = datetime.fromisoformat(comp["date"].replace("Z", "+00:00"))
                except ValueError:
                    main_utc = None
        venue, country = event_venue(ev)
        events.append({
            "sport": "UFC / MMA",
            "name": ev.get("name", "UFC event"),
            "when_utc": when,
            "main_utc": main_utc,
            "fights": fights,
            "ids": ids,
            "venue": venue,
            "venue_country": country,
            "watch": au_watch(ev.get("name", "")),
        })
    return events


def load_boxing(start: datetime, end: datetime):
    try:
        with open("boxing.json") as f:
            raw = json.load(f)
    except FileNotFoundError:
        return []
    events = []
    for ev in raw:
        if ev.get("status") in {"date_tbc", "cancelled"}:
            continue
        try:
            if ev.get("date_utc"):
                when = datetime.fromisoformat(ev["date_utc"].replace("Z", "+00:00"))
                time_confirmed = True
            else:
                local_day = date.fromisoformat(ev["local_date"])
                zone = ZoneInfo(ev.get("timezone") or "Australia/Sydney")
                # Noon is only a sorting/filtering anchor. event_when() keeps
                # the email honest by displaying "Sydney time TBC".
                when = datetime.combine(local_day, time(12, 0), zone).astimezone(timezone.utc)
                time_confirmed = False
        except (KeyError, ValueError):
            continue
        if not (start <= when <= end):
            continue
        events.append({
            "sport": "Boxing · " + ev.get("promotion", ""),
            "name": ev.get("name", ""),
            "when_utc": when,
            "fights": ev.get("fights", []),
            "venue": ev.get("venue", ""),
            "watch": ev.get("watch_au", ""),  # blank = unconfirmed, never guess
            "time_confirmed": time_confirmed,
            "local_date": ev.get("local_date", ""),
            "link": ev.get("link", ""),
        })
    return events


SITE_URL = "https://jagdipsandher-sys.github.io/bawa-fight-radar/"

# Condensed-caps stack: closest email-safe match to the site's Barlow Condensed.
HD = "'Arial Narrow','Helvetica Neue Condensed',Arial,Helvetica,sans-serif"


def build_html(events, owner=""):
    # EMAIL HTML RULES: tables + inline styles only, no JS, single column.
    # Teaser email: the next fight in full, the rest fading to grey — the
    # button to the site is the only way to see everything.
    hero = events[0]
    fights = "<br>".join(hero["fights"][:4]) or "Card TBA"
    watch = hero["watch"] or "AU broadcaster TBC"
    venue = f" · {hero['venue']}" if hero["venue"] else ""
    is_ufc = hero["sport"].startswith("UFC")
    tag_bg = "#000000" if is_ufc else "#00247d"
    tag = "UFC" if is_ufc else "BOX"
    hero_row = f"""
      <tr><td style="padding:18px 20px 14px;">
        <div style="font-family:{HD};font-size:13px;font-weight:bold;letter-spacing:3px;text-transform:uppercase;color:#d20a0a;padding-bottom:8px;">Next Fight</div>
        <div style="font-size:10px;color:#6b6b6b;letter-spacing:3px;text-transform:uppercase;font-weight:bold;">
          <span style="background:{tag_bg};color:#ffffff;padding:2px 7px;letter-spacing:2px;">{tag}</span>
          &nbsp;{hero['sport']}{venue}</div>
        <div style="font-family:{HD};font-size:26px;font-weight:bold;color:#1b1b1b;text-transform:uppercase;padding:6px 0 2px;">{hero['name']}</div>
        <div style="font-family:{HD};font-size:16px;color:#d20a0a;font-weight:bold;text-transform:uppercase;letter-spacing:1px;">{event_when(hero)} (Sydney)</div>
        <div style="font-size:13px;color:#333333;padding-top:6px;line-height:1.5;">{fights}</div>
        <div style="font-size:12px;color:#6b6b6b;padding-top:5px;">Watch: <b>{watch}</b></div>
      </td></tr>"""
    # the fade: each following event lighter than the last, details withheld
    shades = [("#9a9a9a", "#b4b4b4"), ("#c4c4c4", "#d4d4d4"), ("#dddddd", "#e6e6e6")]
    fade_rows = []
    for ev, (c_name, c_meta) in zip(events[1:4], shades):
        fade_rows.append(f"""
      <tr><td style="padding:10px 20px 0;">
        <div style="font-family:{HD};font-size:19px;font-weight:bold;color:{c_name};text-transform:uppercase;">{ev['name']}</div>
        <div style="font-family:{HD};font-size:13px;color:{c_meta};font-weight:bold;text-transform:uppercase;letter-spacing:1px;">{event_when(ev)} (Sydney)</div>
      </td></tr>""")
    more = len(events) - 1
    plural = "s" if more != 1 else ""
    site = SITE_URL
    return f"""<!DOCTYPE html><html><body style="margin:0;background:#f4f4f4;font-family:Arial,Helvetica,sans-serif;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:16px;">
    <table role="presentation" width="600" cellpadding="0" cellspacing="0" style="background:#ffffff;max-width:600px;width:100%;">
      <tr><td style="background:#000000;padding:16px 20px;">
        <span style="font-family:{HD};color:#d20a0a;font-size:26px;font-weight:bold;letter-spacing:1px;">BAWA</span>
        <span style="font-family:{HD};color:#ffffff;font-size:26px;font-weight:bold;letter-spacing:1px;"> FIGHT RADAR</span>
      </td></tr>
      <tr><td style="background:#d20a0a;height:4px;font-size:0;line-height:4px;">&nbsp;</td></tr>
      {hero_row}
      {''.join(fade_rows)}
      <tr><td align="center" style="padding:6px 20px 26px;">
        <div style="font-size:12px;color:#c9c9c9;padding:2px 0 14px;">&#8942;</div>
        <div style="font-family:{HD};font-size:14px;font-weight:bold;letter-spacing:1px;text-transform:uppercase;color:#8a8a8a;padding-bottom:14px;">{more} more fight{plural} on the radar</div>
        <table role="presentation" cellpadding="0" cellspacing="0"><tr>
          <td align="center" bgcolor="#d20a0a" style="background:#d20a0a;">
            <a href="{SITE_URL}" target="_blank"
               style="display:inline-block;padding:15px 36px;font-family:{HD};font-size:18px;font-weight:bold;letter-spacing:2px;text-transform:uppercase;color:#ffffff;text-decoration:none;">
              View The Fight Radar &#8594;</a>
          </td>
        </tr></table>
        <div style="font-size:11px;color:#999999;padding-top:9px;">Full cards · fighter photos · add-to-calendar</div>
      </td></tr>
      <tr><td style="padding:12px 20px 16px;font-size:11px;color:#999999;border-top:1px solid #ececec;">
        All times Sydney. Broadcast details firm up closer to fight week.
      </td></tr>
      <!-- Spam Act basics: say who sent it, why they got it, and how to stop it. -->
      <tr><td style="padding:0 20px 18px;font-size:11px;color:#999999;line-height:1.6;">
        You're getting this because you asked Jack to put you on the BAWA Fight Radar —
        a personal list run for mates, not a business.<br>
        <a href="mailto:{owner}?subject=Unsubscribe%20from%20BAWA%20Radar"
           style="color:#777777;text-decoration:underline;">Unsubscribe</a> —
        one click, replies to Jack, and you'll be taken off before the next one.
        Know someone who'd want it? Send them
        <a href="{site}" style="color:#777777;text-decoration:underline;">the radar</a>
        and they can ask to join themselves.
      </td></tr>
    </table></td></tr></table></body></html>"""


def subscribers():
    """Opted-in friends, on top of the core MAIL_TO list.

    New opt-ins and their consent records live in PRIVATE_SUBSCRIBERS_JSON,
    a repository secret, rather than the public repository.
    """
    try:
        with open("subscribers.json") as f:
            data = json.load(f)
    except (FileNotFoundError, ValueError):
        data = {"subscribers": []}
    private_raw = os.environ.get("PRIVATE_SUBSCRIBERS_JSON", "").strip()
    if private_raw:
        try:
            private = json.loads(private_raw)
        except ValueError:
            raise ValueError("PRIVATE_SUBSCRIBERS_JSON is not valid JSON") from None
        if not isinstance(private, dict) or not isinstance(private.get("subscribers"), list):
            raise ValueError("PRIVATE_SUBSCRIBERS_JSON must contain a subscribers list")
        for entry in private["subscribers"]:
            if not isinstance(entry, dict):
                raise ValueError("Private subscriber must be an object")
            email = entry.get("email")
            consent = entry.get("consent") or {}
            if (not isinstance(email, str)
                    or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)
                    or not isinstance(entry.get("active"), bool)):
                raise ValueError("Private subscriber has an invalid address or active flag")
            if entry["active"] and (not isinstance(consent, dict)
                    or not consent.get("source") or not consent.get("date")):
                raise ValueError("Active private subscriber needs dated consent")
        data.setdefault("subscribers", []).extend(private["subscribers"])
    out = []
    for s in data.get("subscribers", []):
        email = (s.get("email") or "").strip()
        if s.get("active") and "@" in email:
            out.append(email)
    return out


def send(subject, html, include_subscribers=True, message_id=None):
    # SMTP_USER / SMTP_PASSWORD win if set, so moving provider does not mean
    # keeping a secret called GMAIL_ anything. The old names still work.
    user = (os.environ.get("SMTP_USER", "").strip()
            or os.environ.get("GMAIL_USER", "").strip())
    pw = (os.environ.get("SMTP_PASSWORD", "") or
          os.environ.get("GMAIL_APP_PASSWORD", "")).replace(" ", "").strip()
    to = [a.strip() for a in os.environ.get("MAIL_TO", "").replace(";", ",").split(",") if a.strip()]

    # friends who asked to be added, deduped against the core list — skipped
    # for a test or solo send, which would otherwise quietly re-mail every
    # subscriber too instead of just the address(es) asked for
    if include_subscribers:
        seen = {a.lower() for a in to}
        for extra in subscribers():
            if extra.lower() not in seen:
                seen.add(extra.lower())
                to.append(extra)

    if not (user and pw and to):
        print("missing SMTP_USER/GMAIL_USER, SMTP_PASSWORD/GMAIL_APP_PASSWORD or MAIL_TO")
        sys.exit(1)

    if len(to) > 400:      # Gmail's daily ceiling is ~500; stop well short of it
        print(f"refusing to send: {len(to)} recipients is past what a Gmail "
              f"app password can safely carry — move to a mailing provider first")
        sys.exit(1)
    # Gmail SMTP will only send as the account it authenticated with, so the
    # address cannot be changed here. What CAN change is what people actually
    # see: the display name, and where a reply goes. Most mail clients show
    # the name and hide the address entirely, so this reads as "Weekend Radar"
    # rather than Jack's personal mailbox.
    # To genuinely send FROM another address, add it as a verified "Send mail
    # as" alias on the GMAIL_USER account, then set FROM_ADDR to it.
    from_name = os.environ.get("FROM_NAME", "").strip() or "Weekend Radar"
    from_addr = os.environ.get("FROM_ADDR", "").strip() or user
    reply_to = os.environ.get("REPLY_TO", "").strip() or user

    msg = EmailMessage()
    msg["Subject"] = subject
    if message_id:
        msg["Message-ID"] = message_id
    msg["From"] = formataddr((from_name, from_addr))
    msg["Reply-To"] = reply_to
    # one-click unsubscribe for mail clients that offer it, which also keeps
    # Gmail from reading a 20-way BCC as bulk mail. Points at the reply
    # address so an unsubscribe lands in the same place as a reply.
    msg["List-Unsubscribe"] = f"<mailto:{reply_to}?subject=Unsubscribe%20from%20BAWA%20Radar>"
    # BCC, not To — otherwise every recipient sees every other address, which is
    # fine for three brothers and not fine once friends are on the list.
    msg["To"] = formataddr((from_name, from_addr))
    msg["Bcc"] = ", ".join(to)   # send_message strips this header before sending
    msg.set_content("Please view this in an HTML capable email client.")
    msg.add_alternative(html, subtype="html")
    # The mail server is configurable so the radar can move off Gmail without
    # a code change. Gmail will only ever send as the account it logs in with,
    # which is why the From address was stuck as a personal gmail.com address.
    # Point SMTP_HOST at the domain's own provider (Microsoft 365, or a sending
    # service) and FROM_ADDR can finally be a real topsecretimports.com.au
    # address rather than a display name papering over a gmail one.
    #
    # Port 465 is implicit TLS (Gmail). Port 587 is STARTTLS, which is what
    # Microsoft 365 and most sending services require, so both are handled.
    host = os.environ.get("SMTP_HOST", "").strip() or "smtp.gmail.com"
    port = int(os.environ.get("SMTP_PORT", "").strip() or 465)
    ctx = ssl.create_default_context()
    if port == 465:
        with smtplib.SMTP_SSL(host, port, context=ctx, timeout=15) as s:
            s.login(user, pw)
            s.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=15) as s:
            s.ehlo()
            s.starttls(context=ctx)
            s.ehlo()
            s.login(user, pw)
            s.send_message(msg)
    print(f"sent to {len(to)} recipient(s)" + (f" via {host}" if host != "smtp.gmail.com" else ""))


def main():
    # Two kinds of hand-run send, both to an explicit address list rather than
    # the weekly one:
    #
    #   RADAR_TEST  a test. Subject gets a [TEST] prefix.
    #   RADAR_SOLO  a real email to someone who has just joined, so they get
    #               this week's rather than waiting until next Friday. Same
    #               email everyone else got, no prefix.
    #
    # Both skip the subscriber merge, leave the marker alone and ignore the
    # send window. Touching the marker would silently cancel that day's real
    # send; merging the list would mail everyone a second time.
    test = bool(os.environ.get("RADAR_TEST", "").strip())
    solo = bool(os.environ.get("RADAR_SOLO", "").strip())
    one_off = test or solo

    now_syd = datetime.now(SYD)
    today = now_syd.date().isoformat()
    if not one_off:
        if send_window(now_syd) == "closed":
            print("Outside the Sydney Friday send window; no mail sent.")
            return
        if Path(MARKER).exists() and Path(MARKER).read_text().strip() == today:
            print("Already sent this Sydney Friday; skipping.")
            return

    now = datetime.now(timezone.utc)
    end = now + timedelta(days=DAYS_AHEAD)
    events = fetch_ufc(now, end) + load_boxing(now, end)
    events.sort(key=lambda e: e["when_utc"])

    # NEVER send an empty/broken email — a wrong email is worse than no email.
    if not events:
        print("no fixtures found — refusing to send")
        sys.exit(1)

    prefix = "[TEST] " if test else ""      # a solo send is the real thing
    # the footer unsubscribe should land wherever replies land, not in
    # the sending mailbox, which recipients never see
    owner = (os.environ.get("REPLY_TO", "").strip()
             or os.environ.get("GMAIL_USER", "").strip())

    # The email now covers the whole radar, not just the fights. weekend.py
    # reads index.html so the email can never claim something the site does
    # not show. If that fails for any reason, fall back to the fights-only
    # body rather than sending nothing.
    try:
        import weekend
        import email_body
        blocks = weekend.lineup(now_syd)
        if not blocks:
            raise ValueError("No weekend listings in radar page")
        subj = email_body.subject(blocks, now_syd)
        body = email_body.build(blocks, weekend.watchlist(), weekend.sydney_bits(), owner, now_syd)
        print(f"weekend lineup: {sum(len(b['events']) for b in blocks)} events "
              f"across {len(blocks)} tabs")
    except Exception as e:
        print(f"weekend build failed ({type(e).__name__}: {e}) — falling back to fights only")
        syd_sat = (now.astimezone(SYD) + timedelta(days=1)).strftime("%d %b")
        subj = f"BAWA Fight Radar, weekend of {syd_sat}"
        body = build_html(events, owner)

    if not one_off:
        ready = datetime.now(SYD)
        if send_window(ready) == "prepare":
            opens = ready.replace(hour=9, minute=0, second=0, microsecond=0)
            clock.sleep(max(0, (opens - ready).total_seconds()))
        ready = datetime.now(SYD)
        if ready.date().isoformat() != today or send_window(ready) != "send":
            print("Missed the Sydney Friday send window; no mail sent.")
            return

    send(prefix + subj, body, include_subscribers=not one_off,
         message_id=None if one_off else weekly_message_id(today))
    if one_off:
        print(f"{'test' if test else 'one-off'} send — marker left untouched, "
              f"the weekly send is unaffected")
        return
    with open(MARKER, "w") as f:
        f.write(today)


if __name__ == "__main__":
    main()
