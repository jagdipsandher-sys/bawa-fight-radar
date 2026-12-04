#!/usr/bin/env python3
"""
Rebuilds the Man Utd tab from ESPN's football feeds.

The point of this tab for an Australian is the CLOCK, not the fixture: a 3pm
Saturday kick-off at Old Trafford is midnight here. Everything is converted to
Sydney time and the awkward ones are called out.

ESPN's team-schedule endpoint returns nothing useful, so this walks the league
scoreboards a fortnight at a time and keeps the matches United are in. Cup
competitions are included on a best-effort basis — a competition that errors or
has no fixtures is skipped rather than failing the build.
"""
import html
import json
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

from espn_dates import months_covering
from send_fights import SYD

TEAM = "Manchester United"
WEEKS_AHEAD = 16
PAGE = "index.html"
FEED = "https://site.api.espn.com/apis/site/v2/sports/soccer/{}/scoreboard?dates={}"
COMPS = [
    ("eng.1", "Premier League", "PL"),
    ("eng.fa", "FA Cup", "FA"),
    ("eng.league_cup", "EFL Cup", "EFL"),
    ("uefa.champions", "Champions League", "UCL"),
    ("uefa.europa", "Europa League", "UEL"),
]
WATCH = "https://www.stan.com.au/sport"      # AU rights for the Premier League


def esc(t):
    return html.escape(str(t or ""), quote=True)


def syd(dt):
    return dt.astimezone(SYD)


def fetch(code, label, abbr, ym):
    """One competition, one calendar month.

    ESPN answers 400 to a date range on soccer now, so the window is a
    month at a time. See espn_dates.py.
    """
    url = FEED.format(code, ym)
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            data = json.load(r)
    except Exception as e:
        # None means the REQUEST broke; an empty list means the feed answered
        # and had nothing. main() needs to tell those apart.
        print(f"  {code} {ym}: FAILED ({type(e).__name__}: {e})")
        return None
    out = []
    for ev in data.get("events", []):
        if TEAM not in ev.get("name", ""):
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
        # ESPN gives the FULL club name ("Penrith Panthers", "Canberra
        # Raiders", "Manchester United"), not the short form TEAM holds, so
        # this has to be a substring test. An exact-equality check here reads
        # every game as "away" and shows our own name back as the opponent
        # for real home games — exactly the bug the Wolves tab had.
        home = TEAM in teams.get("home", "")
        out.append({
            "when": when, "comp": label, "abbr": abbr,
            "home": home,
            "opponent": teams.get("away" if home else "home", "TBC"),
            "venue": (comp.get("venue") or {}).get("fullName", ""),
            "logo": logos.get("away" if home else "home", ""),
            "mylogo": logos.get("home" if home else "away", ""),
        })
    return out


def collect():
    """Upcoming fixtures, plus how many requests were tried and how many broke,
    so main() can tell an empty calendar from a feed that is down."""
    now = datetime.now(timezone.utc)
    games, seen = [], set()
    months = months_covering(now, WEEKS_AHEAD)
    tried = failed = 0
    for code, label, abbr in COMPS:
        for ym in months:
            tried += 1
            got = fetch(code, label, abbr, ym)
            if got is None:
                failed += 1
                continue
            for g in got:
                key = g["when"].isoformat()
                if key not in seen and g["when"] > now:
                    seen.add(key)
                    games.append(g)
    games.sort(key=lambda g: g["when"])
    return games, tried, failed


def watchability(g):
    """The honest Australian verdict on the kick-off time."""
    d = syd(g["when"])
    day = d.strftime("%A")
    if 6 <= d.hour < 12:
        return f"{day} morning here — coffee and a replay-free watch", "good"
    if d.hour >= 22 or d.hour < 3:
        return f"Kicks off {d:%-I:%M%p} {day} Sydney time — a proper late one", "late"
    if 3 <= d.hour < 6:
        return f"{d:%-I:%M%p} {day} — alarm-clock territory", "brutal"
    return f"{day} {d:%-I:%M%p} Sydney — a civilised one for once", "good"


BADGE = {"good": '<span class="badge home">Good Time</span>',
         "late": '<span class="badge soon">Late Night</span>',
         "brutal": '<span class="badge ppv">Set An Alarm</span>'}


def cid(g):
    return f"utd{syd(g['when']):%m%d%H%M}"


def ends(g):
    return (syd(g["when"]) + timedelta(hours=2)).isoformat()


def crest(url, name, size=""):
    """Club crest with an initials fallback."""
    if not url:
        return ""
    ini = "".join(w[0] for w in str(name).split()[:2]).upper()
    style = f' style="{size}"' if size else ""
    return f'<img class="crest-ico"{style} src="{esc(url)}" alt="" onerror="imgFail(this,\'{ini}\')">'


def title(g):
    return f"Man Utd v {g['opponent']}" if g["home"] else f"{g['opponent']} v Man Utd"


def row(g):
    verdict, band = watchability(g)
    ha = '<span class="badge home">Home</span>' if g["home"] else '<span class="badge away">Away</span>'
    return f"""      <tr{' class="big"' if band == 'good' else ''} data-sport="utd" data-ends="{ends(g)}" data-card="{cid(g)}">
        <td class="d">{syd(g['when']):%a %-d %b}<small>{syd(g['when']):%-I:%M%p} {syd(g['when']):%Z}</small></td>
        <td><span class="sporttag b">{esc(g['abbr'])}</span></td>
        <td>{crest(g['logo'], g['opponent'])}<span class="ev">{esc(title(g))}</span> {ha} {BADGE[band]}<br><span class="sub">{esc(verdict)} · {esc(g['comp'])}</span></td>
        <td>{esc(g['venue'])}</td>
        <td><a class="mini buy" href="{WATCH}">Watch · Stan Sport</a><button class="mini" onclick="openCard('{cid(g)}')">Details</button><button class="mini" onclick="addCal('{cid(g)}')">+ Cal</button></td>
      </tr>"""


def hero(g, label):
    verdict, band = watchability(g)
    ha = '<span class="badge home">Home</span>' if g["home"] else '<span class="badge away">Away</span>'
    return f"""    <div class="card" data-slot="utd" data-ends="{ends(g)}">
      <div class="sport">{esc(label)} &nbsp;{ha} {BADGE[band]} <span class="badge soon"><span class="cd" data-until="{syd(g['when']):%Y-%m-%d}"></span></span></div>
      <div class="crest dark">
        <div class="big">{crest(g['mylogo'] if g['home'] else g['logo'], 'x', 'width:34px;height:34px;vertical-align:middle;margin-right:8px')}{esc(g['opponent'] if not g['home'] else 'Man Utd')} <em>v</em> {esc('Man Utd' if not g['home'] else g['opponent'])}{crest(g['logo'] if g['home'] else g['mylogo'], 'x', 'width:34px;height:34px;vertical-align:middle;margin-left:8px')}</div>
        <div class="lil">{esc(g['comp'])} · {esc(g['venue'] or 'venue TBC')}</div>
      </div>
      <div class="inner">
        <div class="fight hd">{esc(title(g))}
          <small>{esc(verdict)}</small>
        </div>
        <div class="when">{syd(g['when']):%a %-d %b} · <span class="t">{syd(g['when']):%-I:%M%p} Sydney</span></div>
        <div class="meta">{esc(g['venue'])} · {esc(g['comp'])} · {syd(g['when']):%-I:%M%p %Z}</div>
        <div class="btns">
          <a class="btn red" href="{WATCH}">Watch · Stan Sport</a>
          <button class="btn ghost" onclick="openCard('{cid(g)}')">Match Details</button>
          <button class="btn ghost" onclick="addCal('{cid(g)}')">+ Calendar</button>
        </div>
      </div>
    </div>"""


def card(g):
    verdict, _ = watchability(g)
    start, end = g["when"], g["when"] + timedelta(hours=2)
    b = ",".join(json.dumps(x) for x in [
        [title(g), g["comp"] + (" · home" if g["home"] else " · away"), 1],
        ["Kick-off", f"{syd(start):%A %-d %B, %-I:%M%p} Sydney time"],
        ["Local kick-off", f"{start:%-I:%M%p} UK"],
        ["Ground", g["venue"] or "TBC"],
        ["The verdict", verdict],
    ])
    return f"""  {cid(g)}: {{
    emoji:"⚽",
    cal:{{s:"{start:%Y-%m-%dT%H:%M:%S}Z",e:"{end:%Y-%m-%dT%H:%M:%S}Z",loc:{json.dumps(g['venue'] or 'TBC')}}},
    title:{json.dumps(title(g))},
    when:{json.dumps(f"{syd(start):%a %-d %b} · {syd(start):%-I:%M%p} Sydney · {g['comp']}")},
    link:{json.dumps(WATCH)},
    linkLabel:"Watch on Stan Sport ↗",
    secs:[{{h:"The Match",b:[{b}]}}],
    note:"Kick-off times move when games are picked for TV — this follows the live feed, so check back closer to the date."
  }}"""


def splice(page, marker, block):
    pat = re.compile(rf"(<!--BUILD:{marker}-->|/\*BUILD:{marker}\*/).*?(<!--/BUILD:{marker}-->|/\*/BUILD:{marker}\*/)", re.S)
    if not pat.search(page):
        sys.exit(f"marker {marker} not found in {PAGE}")
    return pat.sub(lambda m: m.group(1) + "\n" + block + "\n" + m.group(2), page, count=1)


def main():
    games, tried, failed = collect()
    if not games and failed == tried:
        # Every request broke. Say so loudly instead of implying the fixture
        # list is genuinely empty. Exit non-zero so the log shows a failure;
        # the workflow has continue-on-error set, so the rest of the site
        # still rebuilds — an earlier bare sys.exit() here is what froze the
        # whole page for three days in September.
        print(f"FEED FAILURE: all {tried} requests to the soccer feed failed. "
              "The Man Utd tab has been left exactly as it was. "
              "This is a broken feed, not an empty fixture list.")
        sys.exit(1)
    if not games:
        if failed:
            print(f"warning: {failed} of {tried} requests failed")
        print("the soccer feed answered and had no upcoming Manchester United "
              "fixtures — leaving the Man Utd tab as it is.")
        return

    print(f"{len(games)} upcoming fixtures:")
    for g in games:
        print(f"  {syd(g['when']):%a %d %b %-I:%M%p} {'v' if g['home'] else 'away to'} "
              f"{g['opponent']} ({g['comp']})")

    # one hero only — the standings panel takes the left half of the grid
    heroes = [hero(games[0], "Next Match")]

    page = open(PAGE).read()
    before = page
    page = splice(page, "UTD-HERO", "\n".join(heroes))
    page = splice(page, "UTD-ROWS", "\n".join(row(g) for g in games))
    page = splice(page, "UTD-CARDS", ",\n".join(card(g) for g in games))
    if page == before:
        print("united tab already current")
        return
    open(PAGE, "w").write(page)
    print(f"rebuilt the Man Utd tab: {len(games)} fixtures")


if __name__ == "__main__":
    main()
