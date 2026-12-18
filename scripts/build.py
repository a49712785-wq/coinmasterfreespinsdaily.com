#!/usr/bin/env python3
"""Daily build for coinmasterfreespinsdaily.com — Purple & Gold, compact hero.

Reads data/links.json + data/status-log.json, regenerates index.html by
replacing ONLY the dynamic regions (title date, hero, live badge, link
cards, trustbar, Daily Spin Log). Everything else — CSS, FAQ, guides,
claim box, footer — is never touched, so the design cannot drift.

Run:  python3 scripts/build.py        (from the repo root)
Design contract (owner picks, Nov 30 2026):
  - COMPACT HERO: short H1 + gold date pill + total on ONE line;
    trustbar + method lines live BELOW the link cards.
  - Headline date follows the NEWEST DROP BATCH (owner, Dec 14 2026):
    title/hero/top group show the batch date; the top group reads
    "Today's drops (Dec 14)" only when the batch is today's UTC date,
    otherwise "Latest drops (Dec 13)". Never an empty today block.
  - Cards: gold coin disc + gold Collect pill, amount + date + checked
    time + channel + "src: official gift link" + expiry pill.
  - Public copy NEVER says "tracker"/"corroborated".

Time model (owner, Dec 14 2026 — audience is UK/India/US, not PKT):
ALL day logic is UTC. Drop dates are the UTC dates in the link codes.
Times render as <time datetime="...Z"> with UTC fallback text; a small
script rewrites them to the visitor's local/relative form. The word
"PKT" never appears on the page. Legacy naive stamps in data are PKT
wall-clock and are converted on read; new stamps are ISO Z.

Expiry: a link is live while UTC today <= drop_date + 3 days. Expired
links render greyed under "Recently expired" for 5 more days (owner
fix Dec 14), never counted in header totals. The build does NOT move
checked_at — only the sweep updates it when it actually re-checks
liveness. The sweep rebuilds on every run so expiry crossings and
fresh check stamps publish the same sweep.
"""
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "links.json"
LOG = ROOT / "data" / "status-log.json"
OUT = ROOT / "index.html"
SITEMAP = ROOT / "sitemap.xml"
UTC = timezone.utc
PKT_LEGACY = timezone(timedelta(hours=5))  # pre-Dec-14 naive stamps


def now_utc():
    """Build clock (UTC). CM_NOW_UTC overrides it for local tests only."""
    override = os.environ.get("CM_NOW_UTC")
    if override:
        return datetime.fromisoformat(override.replace("Z", "+00:00")).astimezone(UTC)
    return datetime.now(UTC)
EXPIRY_DAYS = 3
RECENT_DAYS = 5  # "Recently expired" display window past expiry

REPORT_DIV = ('<div style="text-align:right;margin:-6px 4px 12px;font-size:.75rem">'
              '<a href="/contact/" style="color:var(--mut)">Report broken link</a></div>')


def fmt_long(d):
    return d.strftime("%B %d, %Y")          # November 30, 2026

def fmt_med(d):
    return d.strftime("%b %-d, %Y")         # Nov 29, 2026

def fmt_short(d):
    return d.strftime("%b %-d")             # Nov 29

def fmt_time(dt):
    return dt.astimezone(UTC).strftime("%I:%M %p UTC")   # 08:19 PM UTC

def iso_z(dt):
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

def amt(l):
    """Amount as int — data stores ints, but coerce legacy '100 spins' strings."""
    a = l.get("amount", 0)
    if isinstance(a, int):
        return a
    m = re.search(r"\d+", str(a))
    return int(m.group()) if m else 0

def parse_dt(s):
    """Parse a stored stamp to an aware UTC datetime. Naive stamps are
    legacy PKT wall-clock (pre-Dec-14) and convert by -5h."""
    try:
        dt = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=PKT_LEGACY)
        return dt.astimezone(UTC)
    except (ValueError, TypeError):
        return None

def expiry_date(drop_date):
    return datetime.strptime(drop_date, "%Y-%m-%d").date() + timedelta(days=EXPIRY_DAYS)

def is_live(link, today):
    try:
        return today <= expiry_date(link.get("drop_date", ""))
    except ValueError:
        return False

def is_recently_expired(link, today):
    try:
        exp = expiry_date(link.get("drop_date", ""))
        return exp < today <= exp + timedelta(days=RECENT_DAYS)
    except ValueError:
        return False

def card(l, today, now):
    # Clean PDF-style card (owner, Dec 18 2026): amount headline, NEW
    # tag, one meta line. Checked/src facts live once in the trust
    # bar below the cards, not repeated on every card.
    drop = datetime.strptime(l["drop_date"], "%Y-%m-%d").date()
    exp = expiry_date(l["drop_date"])
    url = l["url"].replace("&", "&amp;")
    added = parse_dt(l.get("added_at", ""))
    is_new = bool(added and timedelta(0) <= now - added <= timedelta(hours=24))
    newtag = '<span class="newtag">NEW today</span>' if is_new else ""
    if added:
        added_txt = (f'Added <time datetime="{iso_z(added)}" '
                     f'data-rel="added">{fmt_time(added)}</time>')
    else:
        added_txt = f'Added <time datetime="{l["drop_date"]}">{fmt_med(drop)}</time>'
    amount = amt(l)
    headline = f"{amount} Free Spins" if amount else "Free Spins"
    return (f'<a class="gift clean" href="{url}" rel="nofollow noopener" data-code="{l["code"]}">\n'
            f'  <div class="top">\n'
            f'    <div><div class="amtline">{headline} {newtag}</div>\n'
            f'    <div class="metaline">{added_txt} \u00b7 via {l.get("channel", "Official")} '
            f'\u00b7 expires ~<time datetime="{exp.isoformat()}">{fmt_short(exp)}</time></div></div>\n'
            f'    <span class="collect">Collect</span>\n'
            f'  </div>\n'
            f'</a>')

def expired_card(l, today):
    """Greyed card for the Recently expired section: no link, no Collect
    button, never counted in any header total."""
    drop = datetime.strptime(l["drop_date"], "%Y-%m-%d").date()
    exp = expiry_date(l["drop_date"])
    return (f'<div class="gift expired">\n'
            f'  <div class="top">\n'
            f'    <span class="coin">\U0001f3a1</span>\n'
            f'    <div><div class="reward">Free Spins</div>\n'
            f'    <div class="amt">{amt(l)} spins</div></div>\n'
            f'    <span class="collect expired-tag">Expired</span>\n'
            f'  </div>\n'
            f'  <div class="meta">\n'
            f'    <span class="pill date">\U0001f4c5 <time datetime="{l["drop_date"]}">{fmt_med(drop)}</time></span>\n'
            f'    <span class="pill">via {l.get("channel", "Official")}</span>\n'
            f'    <span class="pill expired">expired ~<time datetime="{exp.isoformat()}">{fmt_short(exp)}</time></span>\n'
            f'  </div>\n'
            f'</div>')


# --- Redirect tracking (owner test-publish go, Dec 18 2026) ---
# /go/<code>/ pages fire a GA4 pdf_collect event and instantly redirect
# to the official reward URL. Pages are noindex + robots-disallowed +
# never in the sitemap; destination identical for every visitor and
# crawler. PDF cards switch to these URLs only on the owner's full go
# after his phone deep-link test.
GO_DIR = ROOT / "go"
GA_ID = "G-65SS39MH1Y"

def _go_page(l):
    url = l["url"]
    url_attr = url.replace("&", "&amp;")
    import json as _json
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>Opening your Coin Master reward</title>
<meta http-equiv="refresh" content="1; url={url_attr}">
<link rel="preconnect" href="https://rewards.coinmaster.com">
<link rel="dns-prefetch" href="https://rewards.coinmaster.com">
<script async src="https://www.googletagmanager.com/gtag/js?id={GA_ID}"></script>
<script>
window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments);}}
gtag('js',new Date());gtag('config','{GA_ID}');
var _done=false;function _go(){{if(_done)return;_done=true;location.replace({_json.dumps(url)});}}
gtag('event','pdf_collect',{{code:'{l["code"]}',channel:'{l.get("channel", "Official")}',amount:{amt(l)},drop_date:'{l["drop_date"]}',transport_type:'beacon',event_callback:_go,event_timeout:300}});
setTimeout(_go,350);
</script>
</head>
<body>
<p>Opening your Coin Master reward&hellip; <a href="{url_attr}">Tap here if it does not open</a>.</p>
</body>
</html>
"""

def _write_go_pages(all_links):
    """One redirect page per known link (live + retained expired, so a
    PDF saved days ago still resolves). Stale pages are removed."""
    GO_DIR.mkdir(exist_ok=True)
    codes = set()
    for l in all_links:
        code = l["code"]
        codes.add(code)
        page = _go_page(l)
        assert 'content="noindex, nofollow"' in page, f"go page {code} lost noindex"
        assert l["url"].replace("&", "&amp;") in page, f"go page {code} lost official URL"
        assert "pdf_collect" in page, f"go page {code} lost tracking event"
        d = GO_DIR / code
        d.mkdir(exist_ok=True)
        (d / "index.html").write_text(page)
    for d in GO_DIR.iterdir():
        if d.is_dir() and d.name not in codes:
            (d / "index.html").unlink(missing_ok=True)
            d.rmdir()
    assert "/go/" not in SITEMAP.read_text(), "sitemap must never list /go/ pages"
    print(f"go pages: {len(codes)} redirect pages written")


_COLLECT_TRACK_MARKER = "cm-collect-track"
def _inject_collect_tracking(html, lang):
    """Homepage Collect clicks counted with a GA4 event (no redirect on
    the homepage: the click itself is the measurable moment). Owner
    full go Dec 18, 2026."""
    if _COLLECT_TRACK_MARKER in html:
        return html
    script = f"""<script>
/* {_COLLECT_TRACK_MARKER}: count Collect clicks per link code */
document.querySelectorAll('a.gift.clean').forEach(function(a){{
  a.addEventListener('click',function(){{
    if(window.gtag){{gtag('event','collect_click',{{code:a.getAttribute('data-code'),page_lang:'{lang}',transport_type:'beacon'}});}}
  }});
}});
</script>
"""
    assert "</body>" in html, "no </body> to inject collect tracking"
    return html.replace("</body>", script + "</body>", 1)


def build():
    data = json.loads(DATA.read_text())
    slog = json.loads(LOG.read_text())
    now = now_utc()
    today = now.date()          # UTC date drives all day logic
    today_str = today.strftime("%Y-%m-%d")

    all_links = [l for d in data.get("days", []) for l in d.get("links", [])]
    # newest drop date first; stable sort keeps Levvvel listing order in a day
    live = sorted((l for l in all_links if is_live(l, today)),
                  key=lambda l: l.get("drop_date", ""), reverse=True)
    n_live = len(live)
    total = sum(amt(l) for l in live)
    today_links = [l for l in live if l.get("drop_date") == today_str]
    today_spins = sum(amt(l) for l in today_links)
    last_drop = max((l["drop_date"] for l in live), default=None)

    # Headline date = newest drop batch (owner, Dec 14 2026): the title,
    # hero date and top group follow the batch, switching only when the
    # new UTC day's first link publishes. Falls back to the newest batch
    # in data (all expired), then to today, when nothing is live.
    batch_str = last_drop or max((l["drop_date"] for l in all_links),
                                 default=today_str)
    batch = datetime.strptime(batch_str, "%Y-%m-%d").date()

    # trailing 3 days before the batch date (the "Dec 8 to 10" figure):
    # links that dropped on those days are all still live, so sum over
    # live links.
    # (trail3 subtotal removed Dec 14, 2026: the 2,500 section now shows
    # the full live breakdown including the newest batch.)

    # ---- status log: recompute every retained bucket date from data ----
    # (owner fix Dec 14) Each log line must be that date's links only:
    # count, every amount, and their sum. The old upsert froze a date's
    # line at first build and printed the BOARD total as the day's spins,
    # so late EMAIL attaches never reached their drop-date line. Bucket
    # dates recompute on every build while retained, then freeze correct.
    entries = {e["date"]: e for e in slog.get("entries", []) if e.get("date")}
    bucket_dates = set()
    for d in data.get("days", []):
        ds = d.get("date")
        if not ds:
            continue
        bucket_dates.add(ds)
        links_d = d.get("links", [])
        e = entries.get(ds, {"date": ds})
        e.update({
            "new": len(links_d),
            "live": n_live,
            "spins": sum(amt(l) for l in links_d),
            "amounts": [amt(l) for l in links_d],
            "last_drop": last_drop,
        })
        entries[ds] = e
    # No synthetic no-drop line (owner, Dec 14 2026): the log lists real
    # drop days only, matching the headline-date rule.
    ordered = [entries[k] for k in sorted(entries, reverse=True)][:30]
    LOG.write_text(json.dumps({"entries": ordered}, indent=2) + "\n")

    # ---- render dynamic regions ----
    # Intro (owner, Dec 14 2026): counts live ONLY here, built from live
    # data — title/meta carry no counts because Google may show them
    # hours old. Line 1 = batch + board numbers; Lines 2-3 = how to
    # claim + expiry guidance.
    batch_links = [l for l in live if l.get("drop_date") == batch_str]
    bn, bs = len(batch_links), sum(amt(l) for l in batch_links)
    if n_live == 0:
        sub = "No live links right now \u2014 check back after the next official drop."
    elif batch == today:
        s = "s" if bn != 1 else ""
        sub = f"{fmt_short(batch)}: {bn} new link{s} worth {bs} spins \u00b7 {n_live} live now"
    else:
        s = "s" if bn != 1 else ""
        sub = f"Latest drops {fmt_short(batch)}: {bn} link{s} worth {bs} spins \u00b7 {n_live} live now"

    # Compact hero (owner, Dec 18 2026): heading + date + one counts
    # line + PDF button only, so the first card is in the first view.
    # The collect instructions moved below the cards (collect-note).
    hero = (f'<div class="hero">\n'
            f'<h1>Coin Master Free Spins Today</h1>\n'
            f'<p class="hero-date">\U0001f4c5 {fmt_long(batch)}</p>\n'
            f'<p class="bigtotal-line">\U0001fa99 <b>{total:,}</b> FREE SPINS STILL LIVE</p>\n'
            f'<p class="bigtotal-sub">{sub}</p>\n'
            + ('<div class="pdfdl">\n'
               '<p>All of today\'s live links in one PDF, updated daily.</p>\n'
               '<a href="/coin-master-free-spins-links.pdf" target="_blank" rel="noopener" '
               'onclick="if(window.gtag){gtag(\'event\',\'pdf_download\','
               '{event_category:\'engagement\',event_label:\'daily_links_pdf\'});}">'
               '\U0001f4c4 Download today\'s links (PDF)</a>\n'
               '</div>\n' if n_live else "")
            + f'</div>')

    # link groups, newest drop date first. The top group is the newest
    # batch: "Today's drops" only when the batch is today's UTC date,
    # otherwise "Latest drops" — never an empty today block (owner,
    # Dec 14 2026).
    groups = {}
    for l in live:
        groups.setdefault(l["drop_date"], []).append(l)
    inner = ""
    if not live:
        inner = ('<div class="empty">Links are being checked right now.<br>'
                 'New verified links appear here as soon as they drop. Check back soon.</div>')
    else:
        for dstr in sorted(groups, reverse=True):
            d = datetime.strptime(dstr, "%Y-%m-%d").date()
            if dstr == batch_str:
                label = (f"\U0001f195 Today's drops ({fmt_short(d)})"
                         if batch == today else
                         f"\U0001f195 Latest drops ({fmt_short(d)})")
            else:
                label = f"Still active from {fmt_short(d)}"
            inner += f'<h3 class="subhead">{label}</h3>\n'
            inner += "\n".join(card(l, today, now) for l in groups[dstr]) + "\n"
        # Collect instructions (moved out of the hero, owner Dec 18
        # 2026): guidance stays on the page, cards get the first view.
        inner += ('<p class="collect-note">Open this page on the phone where '
                  'Coin Master is installed and tap Collect on each link. '
                  'Links last about 3 days, so collect the oldest live ones '
                  'first.</p>\n')
    # Recently expired (owner fix Dec 14): expired links leave the live
    # board the sweep their expiry passes and sit greyed here for
    # RECENT_DAYS, so nobody taps a dead Collect button.
    expired = sorted((l for l in all_links if is_recently_expired(l, today)),
                     key=lambda l: l.get("drop_date", ""), reverse=True)
    if expired:
        inner += '<h3 class="subhead">Recently expired</h3>\n'
        inner += ('<p class="slim-note">These links ended in the last few days '
                  'and no longer work. They stay here briefly so you can see '
                  'what just finished.</p>\n')
        inner += "\n".join(expired_card(l, today) for l in expired) + "\n"
    links_block = ('<div class="links">\n' + inner.rstrip("\n") + "\n" + REPORT_DIV)

    updated = parse_dt(data.get("updated", "")) or now
    trustbar = (f'\u2713 Updated <b><time datetime="{iso_z(updated)}" data-rel="updated">'
                f'{fmt_long(updated.date())} at {fmt_time(updated)}</time></b> '
                f'&nbsp;\u00b7&nbsp; <b>{n_live}</b> '
                f'links checked &nbsp;\u00b7&nbsp; <b>{n_live}</b> live')

    # Real drop days only (owner, Dec 14 2026): no "No new drops yet"
    # lines — a missing date in the log means nothing dropped that day.
    log_lines = ""
    shown = 0
    for e in ordered:
        if shown >= 7:
            break
        if not e.get("new"):
            continue
        shown += 1
        ds = fmt_short(datetime.strptime(e["date"], "%Y-%m-%d").date())
        amts = ", ".join(str(a) for a in e.get("amounts", []))
        tail = f": {e.get('spins', 0)} spins ({amts})" if amts else \
            f": {e.get('spins', 0)} spins"
        log_lines += (f'<div class="logline"><b>{ds}:</b> {e["new"]} new link'
                      f'{"s" if e["new"] != 1 else ""}{tail}</div>\n')

    # ---- 2,500-spins section (dynamic, re-rendered every build) ----
    # Combined version (owner, Dec 14 2026): dynamic live math + compact
    # ways guide, built for AI Overview citation. The heading, the
    # short-answer opener and the verified facts (biggest link 500, no
    # typed codes) stay stable; the numbers, verdict and batch wording
    # follow live data. No em dash anywhere in this block.
    breakdown = " \u00b7 ".join(
        f"{fmt_short(d)}: {sum(amt(l) for l in live if l.get('drop_date') == d.strftime('%Y-%m-%d')):,}"
        for d in sorted({datetime.strptime(l["drop_date"], "%Y-%m-%d").date()
                         for l in live}, reverse=True))
    def code_prefix(code: str) -> str:
        m = re.match(r"pe_([A-Z]+)", code or "")
        return m.group(1) if m else ""

    batch_prefixes = {code_prefix(l["code"]) for l in batch_links}
    batch_partial = batch == today and bool(
        {"WATS", "CHATB", "FCB", "HELP", "EMAIL"} - batch_prefixes)
    if n_live == 0:
        math_line = ("No links are live right now. The ways below still add "
                     "spins, and new official links land daily.")
    elif batch == today:
        math_line = (f"Right now, claiming every live link on this page gives "
                     f"you <b>{total:,} spins from {n_live} links</b> ({breakdown}).")
    else:
        math_line = (f"Latest drops {fmt_short(batch)}: claiming every live "
                     f"link on this page gives you <b>{total:,} spins from "
                     f"{n_live} links</b> ({breakdown}).")
    if n_live and total >= 2500:
        verdict = ("That already passes 2,500, so the links above alone get "
                   "you there.")
    elif n_live:
        gap = 2500 - total
        if gap <= 900:
            verdict = (f"That leaves <b>{gap:,} spins</b> to find. One more "
                       f"daily batch (about 700 to 900 spins) closes the gap, "
                       f"and spins store up to 10,000 so nothing is wasted.")
        else:
            days_needed = -(-gap // 800)
            verdict = (f"That leaves <b>{gap:,} spins</b> to find. The ways "
                       f"below close the gap, and claiming links daily "
                       f"passes 2,500 in about {days_needed} days because "
                       f"spins store up to 10,000.")
    else:
        verdict = ""
    landing = (f" Today's batch is still landing ({bn} link"
               f"{'s' if bn != 1 else ''} so far), and this total grows as "
               f"each new link is checked." if batch_partial else "")
    claim_word = "today's links" if batch == today else "the latest links"
    spins2500 = (
        '<div class="note" id="spins-2500">\n'
        '<h3>Can you get 2,500 free spins in Coin Master today?</h3>\n'
        '<p>Short answer: yes, but not from one link. No official link gives 2,500 spins in a single tap. '
        'The biggest official link we have verified is 500 spins, and most daily links give 100 or 150. '
        'Coin Master has no typed redeem codes either, so a "2,500-spin code" does not exist. '
        'Any page promising 2,500 spins in one click is not offering a real link.</p>\n'
        f'<p>{math_line} {verdict}{landing}</p>\n'
        '<p>Every honest way to add spins:</p>\n'
        '<ul class="steps">\n'
        '<li><b>Daily gift links:</b> about 700 to 900 spins a day across 6 official links. '
        'Claim them daily; each link lasts about 3 days.</li>\n'
        '<li><b>Card sets:</b> completing a set pays 500 to 10,000+ spins. Building villages unlocks '
        'new sets, so village progress is how you reach the bigger set rewards.</li>\n'
        '<li><b>Events and tournaments:</b> milestones pay real spins, and event milestones can list '
        '2,500 spins on their own (Wild Carnival has).</li>\n'
        '<li><b>Regen:</b> your spin bar refills over time up to a 50-spin stored cap, so spending '
        'spins through the day keeps regen working instead of sitting full.</li>\n'
        '<li><b>Friends:</b> gifts from friends and invite rewards add spins on top of the links.</li>\n'
        '</ul>\n'
        f"<p>Add them together and 2,500 is a normal target, just never a single tap. Claim {claim_word} above, "
        'then let sets, events and regen do the rest. Full breakdown: '
        '<a href="/how-to-get-free-spins/">How to get free spins in Coin Master</a>.</p>\n'
        '</div>'
    )

    # ---- replace regions in the live file (assert each anchor once) ----
    html = OUT.read_text()

    def sub_once(pat, repl, name):
        nonlocal html
        n = len(re.findall(pat, html, flags=re.S))
        assert n == 1, f"{name}: anchor found {n}x (expected 1)"
        html = re.sub(pat, repl, html, count=1, flags=re.S)

    # 1. title = batch date, NO counts (3x: <title>, og:title,
    # twitter:title) — Google may show title/meta hours old, so counts
    # live only in the intro (owner, Dec 14 2026).
    n = len(re.findall(r"Coin Master Free Spins Today \([A-Z][a-z]{2} \d+\)[^\"<]*", html))
    assert n == 3, f"title anchor found {n}x (expected 3)"
    html = re.sub(r"Coin Master Free Spins Today \([A-Z][a-z]{2} \d+\)[^\"<]*",
                  f"Coin Master Free Spins Today ({fmt_short(batch)}): New Official Links",
                  html)
    # 1b. schema dateModified + og:updated_time = last real update (UTC Z)
    sub_once(r'"dateModified":"[^"]*"', f'"dateModified":"{iso_z(updated)}"',
             "dateModified")
    sub_once(r'(<meta property="og:updated_time" content=")[^"]*(")',
             lambda m: m.group(1) + iso_z(updated) + m.group(2), "og:updated_time")
    # 2. hero block. The hero contains a nested pdfdl div (Dec 18), so
    # match up to the dayhead boundary, not the first closing div —
    # the old first-close pattern left a stray </div> that closed the
    # .wrap container early and spread the cards full-width.
    sub_once(r'<div class="hero">.*?(?=\n<div class="dayhead">)',
             lambda m: hero, "hero")
    # 3. live badge
    sub_once(r'<span class="live">\d+ LIVE</span>',
             f'<span class="live">{n_live} LIVE</span>', "live badge")
    # 4. links section (up to the trust-after div)
    sub_once(r'<div class="links">\n<h3 class="subhead">.*?\n</div>\n<div class="trust-after">',
             lambda m: links_block + '\n</div>\n<div class="trust-after">', "links")
    # 5. trustbar line (Updated value is a <time> element since Dec 14)
    sub_once(r'\u2713 Updated <b>.*?</b> &nbsp;\u00b7&nbsp; <b>\d+</b> links checked &nbsp;\u00b7&nbsp; <b>\d+</b> live',
             lambda m: trustbar, "trustbar")
    # 6. daily spin log lines
    sub_once(r'(<h2>\U0001f4c5 Daily Spin Log</h2>\n).*?(\n</div>\n<div class="logbox">)',
             lambda m: m.group(1) + log_lines.rstrip("\n") + m.group(2), "log")
    # 7. 2,500-spins section. It lives in the static explainer area right
    #    after the trust-after block (before the claim box), so no other
    #    region touches it. First build inserts it; later builds replace
    #    it in place (never duplicated).
    if '<div class="note" id="spins-2500">' in html:
        sub_once(r'<div class="note" id="spins-2500">.*?</div>',
                 lambda m: spins2500, "2500 section")
    else:
        anchor = '</div>\n\n<div class="claim">'
        n_anchor = html.count(anchor)
        assert n_anchor == 1, f"2500 insert anchor found {n_anchor}x (expected 1)"
        html = html.replace(anchor, '</div>\n\n' + spins2500 + '\n\n<div class="claim">', 1)

    # Div-balance guard (Dec 18): a stray closing div once closed the
    # .wrap container early and spread the cards full-width on
    # desktop. Fail the build instead of shipping unbalanced markup.
    _depth = 0
    for _m in re.finditer(r"<div\b|</div>", html):
        _depth += -1 if _m.group(0).startswith("</") else 1
        assert _depth >= 0, f"div balance went negative at {_m.start()}"
    assert _depth == 0, f"div balance ended at {_depth}, expected 0"

    html = _inject_collect_tracking(html, "en")
    OUT.write_text(html)

    # German homepage (/de/): same data, same board computation, same
    # build run (owner spec, Dec 14 2026). Fully generated by de_render.
    from de_render import render_de
    de_html = render_de(live, expired, batch, today, now, updated, ordered,
                        amt, parse_dt, iso_z, expiry_date, html)
    (ROOT / "de").mkdir(exist_ok=True)
    de_html = _inject_collect_tracking(de_html, "de")
    (ROOT / "de" / "index.html").write_text(de_html)

    # Hreflang guard: the EN/DE cluster must stay reciprocal on every
    # build. A missing tag breaks the cluster silently, so fail loudly.
    for name, page in (("EN", html), ("DE", de_html)):
        for code in ("en", "de", "x-default"):
            assert f'hreflang="{code}"' in page, \
                f"hreflang {code} missing on {name} homepage"

    # Sitemap: ONLY the homepage lastmod moves with builds (it really
    # changes daily). Guide/other pages keep their content-change dates
    # — a daily bump there would send Google a false signal (owner,
    # Dec 14 2026). /de/ moves with the homepage (same daily data).
    sm = SITEMAP.read_text()
    sm2, n_sm = re.subn(
        r'(<loc>https://coinmasterfreespinsdaily\.com/</loc><lastmod>)[^<]*(</lastmod>)',
        lambda m: m.group(1) + today_str + m.group(2), sm)
    assert n_sm == 1, f"sitemap homepage anchor found {n_sm}x (expected 1)"
    sm2, n_de = re.subn(
        r'(<loc>https://coinmasterfreespinsdaily\.com/de/</loc><lastmod>)[^<]*(</lastmod>)',
        lambda m: m.group(1) + today_str + m.group(2), sm2)
    assert n_de == 1, f"sitemap /de/ anchor found {n_de}x (expected 1)"
    if sm2 != sm:
        SITEMAP.write_text(sm2)

    _write_go_pages(all_links)

    # Daily links PDF (owner experiment, Dec 18 2026): regenerated from
    # the same live list on every build, fixed URL at repo root. Guarded
    # so a PDF failure can never break the homepage build.
    try:
        from make_pdf import generate as _pdf_generate
        _pdf_path = _pdf_generate(live, today, amt, expiry_date, parse_dt, ROOT)
        print(f"pdf: {_pdf_path.name} regenerated ({n_live} links)")
    except Exception as e:  # noqa: BLE001 - PDF must never block the build
        print(f"pdf: SKIPPED ({e})", file=sys.stderr)

    print(f"built {OUT} ({len(html)} bytes, {n_live} live links, {total} spins, "
          f"{len(today_links)} new today, batch {batch_str})")
    return {"live": n_live, "total": total, "new_today": len(today_links)}


if __name__ == "__main__":
    try:
        build()
    except AssertionError as e:
        print(f"BUILD FAILED: {e}", file=sys.stderr)
        sys.exit(1)
