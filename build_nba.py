#!/usr/bin/env python3
"""
Rebuilds followed-team fixtures inside the NBA tab from ESPN's NBA feed.

Same idea as the Man Utd tab — the point is the CLOCK. NBA tip-offs are US
evening times, which land anywhere from a Sydney lunchtime to a Sydney
sunrise depending on which US time zone the game is in, so everything is
converted to Sydney and the awkward ones are called out.

The top-level page is organised by conference; this builder owns the followed
teams subsection. Keep the team definitions together so another club can be
added here without creating another top-level navigation tab.
"""
import html
import json
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

from espn_dates import months_covering
from send_fights import SYD

FOLLOWED_TEAMS = [
    {"key": "wlv", "match": "Timberwolves", "short": "Wolves",
     "name": "Minnesota Timberwolves", "conference": "Western Conference"},
]
TEAM = FOLLOWED_TEAMS[0]
WEEKS_AHEAD = 16          # off-season now; this needs to reach the October tip-off
PAGE = "index.html"
FEED = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={}"
WATCH = "https://kayosports.com.au/"      # AU NBA rights holder


def esc(t):
    return html.escape(str(t or ""), quote=True)


def syd(dt):
    return dt.astimezone(SYD)


def fetch_month(ym):
    """One calendar month. ESPN answers 400 to a date range on this sport
    now, so the window is a month at a time. See espn_dates.py."""
    url = FEED.format(ym)
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            data = json.load(r)
    except Exception as e:
        # None means the REQUEST broke. An empty list means the feed answered
        # and had nothing. main() needs to tell those apart: reporting a dead
        # feed as "season over" is how four tabs sat empty for three weeks.
        print(f"  {ym}: fetch FAILED ({type(e).__name__}: {e})")
        return None
    out = []
    for ev in data.get("events", []):
        if TEAM["match"] not in ev.get("name", ""):
            continue
        comp = (ev.get("competitions") or [{}])[0]
        teams = {t.get("homeAway"): (t.get("team") or {}).get("displayName", "")
                 for t in comp.get("competitors", [])}
        try:
            when = datetime.fromisoformat(ev["date"].replace("Z", "+00:00"))
        except (KeyError, ValueError):
            continue
        logos = {t_.get("homeAway"): ((t_.get("team") or {}).get("logo")
                 or (((t_.get("team") or {}).get("logos") or [{}])[0] or {}).get("href") or "")
                 for t_ in comp.get("competitors", [])}
        # ESPN's NBA feed uses full "Minnesota Timberwolves" as the display
        # name, not the short form TEAM is matched against, so this has to be
        # a substring test — an exact-equality check here left every game
        # reading as "away" and, for actual home games, showed the Wolves'
        # own name back as the "opponent".
        home = TEAM["match"] in teams.get("home", "")
        out.append({
            "when": when,
            "home": home,
            "opponent": teams.get("away" if home else "home", "TBC"),
            "venue": (comp.get("venue") or {}).get("fullName", ""),
            "logo": logos.get("away" if home else "home", ""),
            "mylogo": logos.get("home" if home else "away", ""),
        })
    return out


def collect():
    """Upcoming fixtures, plus how many month queries were tried and how many
    broke, so main() can tell a finished season from a feed that is down."""
    now = datetime.now(timezone.utc)
    games, seen = [], set()
    months = months_covering(now, WEEKS_AHEAD)
    failed = 0
    for ym in months:
        got = fetch_month(ym)
        if got is None:
            failed += 1
            continue
        for g in got:
            key = g["when"].isoformat()
            if key not in seen and g["when"] > now:
                seen.add(key)
                games.append(g)
    games.sort(key=lambda g: g["when"])
    return games, len(months), failed


def watchability(g):
    """The honest Australian verdict on the tip-off time."""
    d = syd(g["when"])
    day = d.strftime("%A")
    if 6 <= d.hour < 12:
        return f"{day} morning here — coffee and a replay-free watch", "good"
    if d.hour >= 22 or d.hour < 3:
        return f"Tips off {d:%-I:%M%p} {day} Sydney time — a proper late one", "late"
    if 3 <= d.hour < 6:
        return f"{d:%-I:%M%p} {day} — alarm-clock territory", "brutal"
    return f"{day} {d:%-I:%M%p} Sydney — a civilised one for once", "good"


BADGE = {"good": '<span class="badge home">Good Time</span>',
         "late": '<span class="badge soon">Late Night</span>',
         "brutal": '<span class="badge ppv">Set An Alarm</span>'}


def cid(g):
    return f"{TEAM['key']}{syd(g['when']):%m%d%H%M}"


def ends(g):
    return (syd(g["when"]) + timedelta(hours=3)).isoformat()


def crest(url, name, size=""):
    """Team crest with an initials fallback."""
    if not url:
        return ""
    ini = "".join(w[0] for w in str(name).split()[:2]).upper()
    style = f' style="{size}"' if size else ""
    return f'<img class="crest-ico"{style} src="{esc(url)}" alt="" onerror="imgFail(this,\'{ini}\')">'


def title(g):
    return (f"{TEAM['short']} v {g['opponent']}" if g["home"]
            else f"{g['opponent']} v {TEAM['short']}")


def row(g):
    verdict, band = watchability(g)
    ha = '<span class="badge home">Home</span>' if g["home"] else '<span class="badge away">Away</span>'
    return f"""      <tr{' class="big"' if band == 'good' else ''} data-sport="{TEAM['key']}" data-ends="{ends(g)}" data-card="{cid(g)}">
        <td class="d">{syd(g['when']):%a %-d %b}<small>{syd(g['when']):%-I:%M%p} {syd(g['when']):%Z}</small></td>
        <td><span class="sporttag b">NBA</span></td>
        <td>{crest(g['logo'], g['opponent'])}<span class="ev">{esc(title(g))}</span> {ha} {BADGE[band]}<br><span class="sub">{esc(verdict)}</span></td>
        <td>{esc(g['venue'])}</td>
        <td><a class="mini buy" href="{WATCH}">Watch · Kayo Sports</a><button class="mini" onclick="openCard('{cid(g)}')">Details</button><button class="mini" onclick="addCal('{cid(g)}')">+ Cal</button></td>
      </tr>"""


def hero(g):
    verdict, band = watchability(g)
    ha = '<span class="badge home">Home</span>' if g["home"] else '<span class="badge away">Away</span>'
    return f"""    <div class="card" data-slot="{TEAM['key']}" data-ends="{ends(g)}">
      <div class="sport">Next Game &nbsp;{ha} {BADGE[band]} <span class="badge soon"><span class="cd" data-until="{syd(g['when']):%Y-%m-%d}"></span></span></div>
      <div class="crest dark">
        <div class="big">{crest(g['mylogo'] if g['home'] else g['logo'], 'x', 'width:34px;height:34px;vertical-align:middle;margin-right:8px')}{esc(g['opponent'] if not g['home'] else TEAM['short'])} <em>v</em> {esc(TEAM['short'] if not g['home'] else g['opponent'])}{crest(g['logo'] if g['home'] else g['mylogo'], 'x', 'width:34px;height:34px;vertical-align:middle;margin-left:8px')}</div>
        <div class="lil">{esc(g['venue'] or 'venue TBC')}</div>
      </div>
      <div class="inner">
        <div class="fight hd">{esc(title(g))}
          <small>{esc(verdict)}</small>
        </div>
        <div class="when">{syd(g['when']):%a %-d %b} · <span class="t">{syd(g['when']):%-I:%M%p} Sydney</span></div>
        <div class="meta">{esc(g['venue'])} · {syd(g['when']):%-I:%M%p %Z}</div>
        <div class="btns">
          <a class="btn red" href="{WATCH}">Watch · Kayo Sports</a>
          <button class="btn ghost" onclick="openCard('{cid(g)}')">Game Details</button>
          <button class="btn ghost" onclick="addCal('{cid(g)}')">+ Calendar</button>
        </div>
      </div>
    </div>"""


def card(g):
    verdict, _ = watchability(g)
    start, end = g["when"], g["when"] + timedelta(hours=3)
    b = ",".join(json.dumps(x) for x in [
        [title(g), "home game" if g["home"] else "away game", 1],
        ["Tip-off", f"{syd(start):%A %-d %B, %-I:%M%p} Sydney time"],
        ["Arena", g["venue"] or "TBC"],
        ["The verdict", verdict],
    ])
    return f"""  {cid(g)}: {{
    emoji:"🏀",
    cal:{{s:"{start:%Y-%m-%dT%H:%M:%S}Z",e:"{end:%Y-%m-%dT%H:%M:%S}Z",loc:{json.dumps(g['venue'] or 'TBC')}}},
    title:{json.dumps(title(g))},
    when:{json.dumps(f"{syd(start):%a %-d %b} · {syd(start):%-I:%M%p} Sydney")},
    link:{json.dumps(WATCH)},
    linkLabel:"Watch on Kayo Sports ↗",
    secs:[{{h:"The Game",b:[{b}]}}],
    note:"Tip-off times move for national TV picks — this follows the live NBA schedule feed, so check back closer to the date."
  }}"""


def splice(page, marker, block):
    pat = re.compile(rf"(<!--BUILD:{marker}-->|/\*BUILD:{marker}\*/).*?(<!--/BUILD:{marker}-->|/\*/BUILD:{marker}\*/)", re.S)
    if not pat.search(page):
        sys.exit(f"marker {marker} not found in {PAGE}")
    return pat.sub(lambda m: m.group(1) + "\n" + block + "\n" + m.group(2), page, count=1)


def main():
    games, tried, failed = collect()
    if not games and failed == tried:
        # Every single request broke. This is NOT a finished season, it is a
        # dead feed, and calling it "season over" is exactly how this tab sat
        # empty for three weeks without anyone noticing. Exit non-zero so the
        # log shows a failure; the workflow has continue-on-error set, so the
        # rest of the site still rebuilds.
        print(f"FEED FAILURE: all {tried} month queries to the NBA feed failed. "
              "The NBA followed-team section has been left exactly as it was. "
              "This is a broken feed, not an empty season — it needs looking at.")
        sys.exit(1)
    if not games:
        if failed:
            print(f"warning: {failed} of {tried} month queries failed")
        print("the NBA feed answered and had no upcoming Timberwolves fixtures — "
              "season finished, or next season's draw is not out yet. "
              "Leaving the NBA followed-team section as it is.")
        return

    print(f"{len(games)} upcoming {TEAM['name']} fixtures:")
    for g in games:
        print(f"  {syd(g['when']):%a %d %b %-I:%M%p} {'v' if g['home'] else 'away to'} {g['opponent']}")

    page = open(PAGE).read()
    before = page
    page = splice(page, "NBA-HERO", hero(games[0]))
    page = splice(page, "NBA-ROWS", "\n".join(row(g) for g in games))
    page = splice(page, "NBA-CARDS", ",\n".join(card(g) for g in games))
    if page == before:
        print("NBA followed-team section already current")
        return
    open(PAGE, "w").write(page)
    print(f"rebuilt the NBA followed-team section: {len(games)} fixtures")


if __name__ == "__main__":
    main()
