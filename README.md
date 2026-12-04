# BAWA Fight Radar — weekly fight email

Emails the opted-in mailing list every **Friday at 9am Sydney**. Nothing is
sent outside the 9:00–9:15am window by the recurring job. Dot checks at 9:15
for a sent copy and flags a miss; provider acceptance does not prove every
subscriber received it.

## Setup (one time, ~5 minutes)

1. Create a **private** repo on github.com and upload these files
   (keep the `.github/workflows/` folder structure exactly).
2. Repo → **Settings → Secrets and variables → Actions → New repository secret**
   - Name: `GMAIL_APP_PASSWORD`
   - Value: your 16-character Google app password, **spaces removed**
3. Done. It runs itself every Friday.

## Test it now

Repo → **Actions** → **BAWA Fight Radar** → **Run workflow**. Leave inputs
blank for no-email checks. Use `test_to` only for an explicit test address.
`weekly` is reserved for the regular Friday dispatch; do not combine it with
recipient overrides.

## How it works

- `send_fights.py` pulls UFC/MMA events from ESPN's public feed (no key needed),
  reads boxing from `boxing.json`, converts everything to Sydney time, and emails
  via Gmail SMTP (port 465 SSL). Venue country comes only from explicit event
  venue metadata, independently of any fighter affiliation badge.
- The primary dispatch is from Dot at 9am Sydney; GitHub has an 8:53am backup
  schedule that can prepare ahead and waits to send until 9am. Both paths use
  the same concurrency group and read the latest Sydney-dated `.last_sent`
  marker. The 9:15 Dot check looks for the unique weekly Gmail Message-ID.
  A miss is reported instead of automatically sending late.
- It **refuses to send an empty email** — no fixtures, no email, run marked failed.
- AU broadcast info only appears when it's reliable (UFC PPV → Main Event $59.95,
  UFC Fight Night → Paramount+, or whatever is set in `boxing.json`). Blank means
  unconfirmed — deliberately never guessed.

## The radar page (`index.html`)

Eight permanent sections replace the old list of seventeen individual feeds.
On desktop they sit in the left-hand rail; on mobile the **Sections** button
opens the same rail. Each section has a compact internal switcher and remembers
the visitor's last-opened subsection. The eight sections can still be reordered.

- **My Radar** — the same private, completely manual shortlist and alerts.
- **Combat Sports** — separate UFC, Boxing and Bare Knuckle subsections. Boxing
  is divided into Heavyweights, Big Names & Title Fights, and Exhibitions so a
  showcase is never confused with a professional contest.
- **Team Sports** — NRL followed teams, Man Utd/football and NBA. Panthers and
  Raiders appear beneath NRL during the season; during the off-season they are
  replaced by one compact NRL status page. They return automatically when a
  confirmed fixture is within four weeks.
- **Motorsport** — Formula 1, MotoGP and other live vehicle events in one place.
  Future Supercars or rally feeds belong here and only appear when populated.
- **Golf & Tennis** — PGA Golf and the combined ATP/WTA radar.
- **Watch** — latest movies and the 33-show personalised series library.
- **What's On** — the Sydney city guide and the 12-month comedy calendar.
- **Food & Drinks** — the existing location-aware 4.1+ restaurant and bar
  explorer, including Chai & Paratha, Sunday Lunch and CBD client venues.

The content pages retain their hero cards, tables, detail drawers, live links,
calendar actions and My Radar save controls; only the navigation hierarchy has
changed.

Subsections remain directly linkable: `index.html#fights`, `index.html#boxing`, `index.html#other`, `index.html#comedy`, `index.html#movies`,
`index.html#series`, `index.html#panthers`, `index.html#raiders`,
`index.html#united`, `index.html#f1`, `index.html#motogp`, `index.html#pga`, `index.html#tennis`, `index.html#nba`, `index.html#food`,
`index.html#myradar`, `index.html#sydney`.

Universal search sits above the desktop tab list; on mobile, a **Search** button
appears beside **Sections**. It searches names, teams, venues, dates, listing
details and streaming services across every current tab, with category, upcoming
week, month, free-event and streaming-service filters. Results can open their
original tab or detail card, be saved to My Radar and—once saved—have alerts
configured. Closing search returns the visitor to the tab they were previously
viewing.

### How each section stays current

| Tab | Source | Refresh |
| --- | --- | --- |
| My Radar | The other tabs + choices stored in the visitor's browser | Immediate, on that device |
| Food & Drinks | Google Maps JavaScript API + Places API (New) | Live on every search; only Google Place IDs are retained from Google place content |
| What's On Sydney | Official organiser pages + City of Sydney and Destination NSW guides | Human web search; current weekend through major forward dates |
| UFC | ESPN MMA feed | `build_radar.py`, daily — rolling 4 weeks |
| Boxing | Official promoter, sanctioning-body and broadcaster announcements stored in `boxing.json` | `build_boxing.py`, daily — rolling 12 months plus date-TBC exhibitions |
| Panthers | ESPN NRL feed | `build_panthers.py`, daily — finals appear when published |
| Raiders | ESPN NRL feed | `build_raiders.py`, daily — finals appear when published |
| Man Utd | ESPN football feed | `build_united.py`, daily |
| F1 | ESPN motorsport feed | `build_f1.py`, daily |
| MotoGP | Official MotoGP feed | `build_motogp.py`, daily |
| PGA Golf | ESPN PGA TOUR calendar + official PGA TOUR schedule and FedExCup table | `build_pga.py`, daily; exact broadcast sessions link to Kayo |
| Tennis | ESPN ATP/WTA feeds + official ATP/WTA calendars and rankings | `build_tennis.py`, daily; viewing routes to beIN Sports or Stan without guessing match times |
| NBA | ESPN NBA feed | `build_nba.py` + `build_standings.py`, daily |
| Other Action | Human web search | Scheduled Claude session, Sun night 1am Sydney |
| Comedy | Official venue, promoter and ticket pages | Human web search; 12-month Sydney watch window |
| Movies | Official studio and Australian cinema listings | Human web search; current and coming-soon releases |
| Series | Official streamer pages + current Australian availability listings | Human web search; new seasons plus a 33-show classic library |

### Activating the embedded Food & Drinks map

The tab works without credentials as a location-aware launcher into live Google
Maps searches. The two-panel results list, live ratings/photos/hours and map
pins activate after this one-time Google Cloud setup:

1. In Google Cloud, create or select a project with billing and enable **Maps
   JavaScript API** and **Places API (New)**.
2. Create a browser API key. Under **Application restrictions**, choose HTTP
   referrers and allow only the exact production HTTPS site, plus localhost while
   testing. Under **API restrictions**, allow only those two APIs.
3. Put the restricted browser key in `maps-config.js` as `apiKey`. A browser key
   is visible to visitors by design; the referrer/API restrictions are what make
   it safe. Never put a service-account credential, server key or unrestricted
   key in this repository.
4. Set billing budgets and API quotas in Google Cloud, test the `#food` tab on
   desktop and mobile, then deploy normally.

Google ratings, review counts, hours, prices, photos and place names are rendered
live and are not cached. Photo contributor attribution is displayed with each
Google photo. The browser stores only the visitor’s location preference and
filters. A selected Google starting area or saved venue is persisted only by its
Place ID so current details can be fetched again. `privacy.html` and `terms.html` cover the public
location and Places disclosures.

### My Radar views

My Radar has three internal views without adding another sidebar tab:

- **Saved** — every item the visitor deliberately added, with status and alert
  controls.
- **Alerts** — current changes and approaching-event notices, all dismissible.
- **Planner** — only saved items with confirmed dates, filtered by Today, This
  Weekend, Next 30 Days or All Upcoming. It flags overlapping times and provides
  individual calendar buttons. Undated movies and series remain in Saved.

Alerts are off by default and can be enabled separately for each manually saved
item. **Changes only** watches for updated dates, times, booking links and listing
details. **Changes + reminders** also flags saved events that begin within seven
days or 24 hours. Active alerts appear inside My Radar and as a count on its tab;
they stay visible until dismissed.

This first version checks when the visitor opens the page. It does not send email
or phone push notifications, and its saved state does not follow the visitor to a
different browser or device.

The automated builders rewrite only the blocks between the `BUILD:` markers in
`index.html` and commit when the output changes (`.github/workflows/radar.yml`).
**Never hand-edit inside those markers** — it gets overwritten next morning.

Monster trucks and motorsport have no feed worth trusting, so Other Action is
researched by a **weekly scheduled Claude session** (a Routine, 1am Monday
Sydney — i.e. Sunday night, off-peak) that searches for newly announced Sydney dates, updates that tab and
pushes. As a backstop, `check_stale.py` runs Mondays 8am
(`.github/workflows/upkeep.yml`) and emails only if that tab drops below three
events or its last one comes inside six weeks — so a silent failure still
surfaces. Set a `MAINTENANCE_TO` secret to keep that nag off the family list.

The page also prunes itself in the browser: every event carries a `data-ends`
timestamp, past events are dropped on load, and a hero card whose event has
finished is rebuilt from the next one up.

Anything not yet published (kick-off times, finals venues, future dates) carries
a **TBC** badge rather than a guess — same rule as the email.

Supporting data files: `photos.json` (surname → headshot, missing ones fall back
to initials), `aussies.json` (surnames that earn a flag and an Aussie/NZ badge).

## The mailing list

Recipients are the `MAIL_TO` secret (the original core list) **plus** anyone
marked `active` in the legacy `subscribers.json` or the repository Actions secret
`PRIVATE_SUBSCRIBERS_JSON`. Addresses are deduplicated and everyone is BCC'd.

**Adding a friend.** They ask via the "Add Me To The List" button on the page,
which opens an email to Jack. Record their consent and add new entries to
`PRIVATE_SUBSCRIBERS_JSON`, never to the public file. The secret contains an
object with a `subscribers` list, using the same entry format:

```json
{ "email": "mate@example.com", "name": "Mate", "active": true,
  "consent": { "source": "asked by email 14 Aug", "date": "2026-08-14" } }
```

Keep the complete private list in a restricted local file outside the repository
(`~/.codex/private-data/bawa-fight-radar/subscribers.json` on the office Mac).
GitHub secrets cannot be read back: edit that file and upload its entire content
with `gh secret set PRIVATE_SUBSCRIBERS_JSON --repo jagdipsandher-sys/bawa-fight-radar < path/to/private/subscribers.json`.
Preserve existing entries when updating it. The workflow passes the secret only
to the sender; test and one-recipient sends still exclude both subscriber lists.

**Removing.** Set `"active": false` — don't delete the entry, so an unsubscribe
can't be undone by a later edit. Edit the source containing that entry, then
re-upload the secret when changing a private subscriber. `verify_page.py` checks
legacy entries; the sender validates private addresses, active flags and dated
consent before sending. It never logs the private addresses.

**Why the referral button doesn't sign anyone up.** Australia's Spam Act needs
consent from the person themselves; a mate can't consent on their behalf. So
"Send It To A Mate" just forwards them the page, and they ask for themselves.
Every email carries sender identification, a one-click unsubscribe, and a
`List-Unsubscribe` header.

**Ceiling.** A Gmail app password does roughly 500 recipients a day. The sender
refuses to run past 400 and tells you to move to a mailing provider. Twenty
friends is nowhere near it.

## Feedback

The three feedback buttons open an embedded form hosted at
https://bawa-fight-radar-feedback.jagdipsandher.chatgpt.site/.
Visitors can report a problem, request a change or leave general feedback
without an email app or an account. A successful submission returns a reference
and is saved immediately in the private project register (Sites D1).

Every new record starts as `awaiting_jack`. Nothing applies suggestions to the
website automatically. Jack can approve, decline or defer specific references;
record his decision with `feedback_admin.py` and implement only approved work.

`collect_feedback.py` runs on Fridays through `.github/workflows/feedback.yml`.
It imports older `[BAWA FEEDBACK]` emails from Gmail All Mail without marking
messages read, then sends new suggestions only to `jack@topsecretimports.com.au`.
No new feedback means no email. A completed Friday summary is not repeated;
subsequent feedback waits for next Friday. Existing subscribers are never merged
into this recipient list.

The primary attempt is Thursday 22:17 UTC (Friday 9:17am AEDT / 8:17am AEST),
with a Friday 01:47 UTC retry. GitHub can delay attempts. The sender checks the
Sydney weekday and never sends a feedback summary outside Friday. Persistent
batches and Gmail Sent Mail checks recover failed attempts without deliberately
resending a summary accepted by Gmail.

Configuration: `FEEDBACK_SERVICE_URL` is a GitHub Actions variable;
`FEEDBACK_ADMIN_TOKEN`, `GMAIL_USER` and `GMAIL_APP_PASSWORD` are secrets.
The manual workflow defaults to a connection-only check that sends nothing.

Private service source is in the ignored `.feedback-service/` checkout and its
Sites source repository, project `appgprj_6b10da7561cc8191b9b1b96d352a6b1a`.
The office Mac's private connection file is
`~/.codex/private-data/bawa-fight-radar/feedback-service.json` (permissions 600).
Do not put it, exported records, email bodies or visitor details in this public
repository. `feedback/log.md` is now a pointer only, not the feedback ledger.

## Updating boxing

No reliable free boxing API covers the distinction this radar needs, so
`boxing.json` is the reviewed source of truth. `build_boxing.py` rebuilds the
page daily, removes a completed fight only after its 24-hour grace period and
keeps date-TBC exhibitions out of the professional schedule.

The inclusion rules are:

- every announced headline, world-title or leading-contender heavyweight bout;
- major champions, recognisable names and meaningful title fights at other weights;
- celebrity or legend exhibitions in the separate **Exhibitions & Showcases** lane.

Each entry links back to an official promoter, sanctioning body or broadcaster.
Use `date_utc` only when the start time is confirmed:

```json
{
  "name": "Fighter A vs Fighter B",
  "promotion": "Official promoter",
  "category": "heavyweight",
  "status": "confirmed",
  "date_utc": "2026-08-29T21:00:00Z",
  "venue": "O2 Arena, London",
  "fights": ["Main event (title)", "Co-feature"],
  "watch_au": "DAZN",
  "link": "https://official-source.example/event",
  "verified_on": "2026-10-25"
}
```

If only the day is confirmed, use `local_date` and `timezone`; the page will say
**Sydney time TBC** and withhold the calendar button rather than guessing. For a
signed exhibition without a date, use `"status": "date_tbc"` and omit both date
fields. Leave `watch_au` as `"Australian broadcaster TBC"` when unconfirmed.
