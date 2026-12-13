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
  - "Today's drops" empty = one slim lavender line, never a big box.
  - Cards: gold coin disc + gold Collect pill, amount + date + checked
    time + channel + "src: official gift link" + expiry pill.
  - Public copy NEVER says "tracker"/"corroborated".

Expiry: a link is live while today <= drop_date + 3 days (Nov 29 links
expire ~Dec 2). Expired links render greyed under "Recently expired"
for 5 more days (owner fix Dec 14), never counted in header totals.
The build does NOT move checked_at — only the sweep updates it when it
actually re-checks liveness. The sweep rebuilds on every run so expiry
crossings and fresh check stamps publish the same sweep.
"""
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "links.json"
LOG = ROOT / "data" / "status-log.json"
OUT = ROOT / "index.html"
PKT = timezone(timedelta(hours=5))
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
    return dt.strftime("%I:%M %p PKT")      # 01:53 AM PKT

def amt(l):
    """Amount as int — data stores ints, but coerce legacy '100 spins' strings."""
    a = l.get("amount", 0)
    if isinstance(a, int):
        return a
    m = re.search(r"\d+", str(a))
    return int(m.group()) if m else 0

def parse_dt(s):
    try:
        dt = datetime.fromisoformat(s)
        return dt.replace(tzinfo=PKT) if dt.tzinfo is None else dt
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

def card(l, today):
    drop = datetime.strptime(l["drop_date"], "%Y-%m-%d").date()
    checked = parse_dt(l.get("checked_at", ""))
    checked_s = fmt_time(checked) if checked else ""
    url = l["url"].replace("&", "&amp;")
    # "Added today" badge (owner fix Dec 14): late finds (the EMAIL link
    # routinely lands a day after its drop date) must be visible as new.
    added = parse_dt(l.get("added_at", ""))
    badge = ('    <span class="pill newb">\U0001f195 Added today</span>\n'
             if added and added.date() == today else "")
    return (f'<a class="gift" href="{url}" rel="nofollow noopener" data-code="{l["code"]}">\n'
            f'  <div class="top">\n'
            f'    <span class="coin">\U0001f3a1</span>\n'
            f'    <div><div class="reward">Free Spins</div>\n'
            f'    <div class="amt">{amt(l)} spins</div></div>\n'
            f'    <span class="collect">Collect \u2192</span>\n'
            f'  </div>\n'
            f'  <div class="meta">\n'
            f'{badge}'
            f'    <span class="pill date">\U0001f4c5 {fmt_med(drop)}</span>\n'
            f'    <span class="pill ok">\u2713 checked {checked_s}</span>\n'
            f'    <span class="pill">via {l.get("channel", "Official")}</span>\n'
            f'    <span class="pill">src: official gift link</span>\n'
            f'    <span class="pill exp2">\u23f3 expires ~{fmt_short(expiry_date(l["drop_date"]))}</span>\n'
            f'  </div>\n'
            f'</a>')

def expired_card(l, today):
    """Greyed card for the Recently expired section: no link, no Collect
    button, never counted in any header total."""
    drop = datetime.strptime(l["drop_date"], "%Y-%m-%d").date()
    return (f'<div class="gift expired">\n'
            f'  <div class="top">\n'
            f'    <span class="coin">\U0001f3a1</span>\n'
            f'    <div><div class="reward">Free Spins</div>\n'
            f'    <div class="amt">{amt(l)} spins</div></div>\n'
            f'    <span class="collect expired-tag">Expired</span>\n'
            f'  </div>\n'
            f'  <div class="meta">\n'
            f'    <span class="pill date">\U0001f4c5 {fmt_med(drop)}</span>\n'
            f'    <span class="pill">via {l.get("channel", "Official")}</span>\n'
            f'    <span class="pill expired">expired ~{fmt_short(expiry_date(l["drop_date"]))}</span>\n'
            f'  </div>\n'
            f'</div>')


def build():
    data = json.loads(DATA.read_text())
    slog = json.loads(LOG.read_text())
    now = datetime.now(PKT)
    today = now.date()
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

    # trailing 3 days before today (the "Dec 8 to 10" figure): links that
    # dropped on those days are all still live, so sum over live links.
    trail3_days = [today - timedelta(days=i) for i in (3, 2, 1)]
    trail3_strs = {d.strftime("%Y-%m-%d") for d in trail3_days}
    trail3_spins = sum(amt(l) for l in live if l.get("drop_date") in trail3_strs)
    if trail3_days[0].month == trail3_days[-1].month:
        trail3_label = f"{fmt_short(trail3_days[0])} to {trail3_days[-1].day}"
    else:
        trail3_label = f"{fmt_short(trail3_days[0])} to {fmt_short(trail3_days[-1])}"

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
    if today_str not in bucket_dates:
        # no drops yet today: keep a fresh no-drop line for today
        e = entries.get(today_str, {"date": today_str})
        e.update({"new": 0, "live": n_live, "spins": total,
                  "amounts": [], "last_drop": last_drop})
        entries[today_str] = e
    ordered = [entries[k] for k in sorted(entries, reverse=True)][:30]
    LOG.write_text(json.dumps({"entries": ordered}, indent=2) + "\n")

    # ---- render dynamic regions ----
    if n_live == 0:
        sub = "No live links right now \u2014 check back after the next official drop."
    elif today_links:
        s = "s" if len(today_links) != 1 else ""
        sub = (f"{len(today_links)} new link{s} today ({today_spins} spins) "
               f"\u2014 {n_live} verified links live")
    else:
        sub = (f"{n_live} verified links from {fmt_short(datetime.strptime(last_drop, '%Y-%m-%d').date())} "
               f"\u2014 no new drops yet today")

    hero = (f'<div class="hero">\n'
            f'<h1>Coin Master Free Spins Today</h1>\n'
            f'<p class="hero-date">\U0001f4c5 {fmt_long(today)}</p>\n'
            f'<p class="bigtotal-line">\U0001fa99 <b>{total}</b> FREE SPINS STILL LIVE</p>\n'
            f'<p class="bigtotal-sub">{sub}</p>\n'
            f'</div>')

    # link groups, newest drop date first
    groups = {}
    for l in live:
        groups.setdefault(l["drop_date"], []).append(l)
    inner = ""
    if not live:
        inner = ('<div class="empty">Today\u2019s links are being checked right now.<br>'
                 'New verified links appear here as soon as they drop. Check back soon.</div>')
    else:
        # "Today's drops" subhead is always present; empty days get the
        # slim line under it (never a big empty box). Days WITH drops get
        # their subhead from the group loop below — never twice.
        if today_str not in groups:
            inner += '<h3 class="subhead">\U0001f195 Today\'s drops</h3>\n'
            inner += (f'<p class="slim-note">No new drops yet today ({fmt_short(today)}) '
                      f'\u2014 new links land here the moment they drop.</p>\n')
        for dstr in sorted(groups, reverse=True):
            label = "\U0001f195 Today's drops" if dstr == today_str else \
                f"Still active \u2014 {fmt_short(datetime.strptime(dstr, '%Y-%m-%d').date())}"
            inner += f'<h3 class="subhead">{label}</h3>\n'
            inner += "\n".join(card(l, today) for l in groups[dstr]) + "\n"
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

    updated = parse_dt(data.get("updated", ""))
    upd_str = (f"{fmt_long(updated.date())} at {fmt_time(updated)}"
               if updated else "—")
    trustbar = (f'\u2713 Updated <b>{upd_str}</b> &nbsp;\u00b7&nbsp; <b>{n_live}</b> '
                f'links checked &nbsp;\u00b7&nbsp; <b>{n_live}</b> live')

    log_lines = ""
    for e in ordered[:7]:
        ds = fmt_short(datetime.strptime(e["date"], "%Y-%m-%d").date())
        if e.get("new"):
            amts = ", ".join(str(a) for a in e.get("amounts", []))
            tail = f" \u2014 {e.get('spins', 0)} spins ({amts})" if amts else \
                f" \u2014 {e.get('spins', 0)} spins"
            log_lines += (f'<div class="logline"><b>{ds}:</b> {e["new"]} new link'
                          f'{"s" if e["new"] != 1 else ""}{tail}</div>\n')
        else:
            if e.get("live"):
                ld = e.get("last_drop")
                ld_s = fmt_short(datetime.strptime(ld, "%Y-%m-%d").date()) if ld else ""
                log_lines += (f'<div class="logline"><b>{ds}:</b> No new drops yet \u2014 '
                              f'{e["live"]} links from {ld_s} still live, re-verified '
                              f'\u2713 ({e.get("spins", 0)} spins)</div>\n')
            else:
                log_lines += (f'<div class="logline"><b>{ds}:</b> No new drops yet \u2014 '
                              f'no live links right now.</div>\n')

    # ---- 2,500-spins section (dynamic totals, re-rendered every build) ----
    # Copy is the approved Dec 11 draft. Totals come from data/links.json,
    # never hardcoded; no em dash anywhere in this block.
    spins2500 = (
        '<div class="note" id="spins-2500">\n'
        '<h3>Can you get 2,500 free spins in Coin Master today?</h3>\n'
        '<p>Short answer: not from one link. No official link gives 2,500 spins in a single tap. '
        'The biggest official link we have verified is 500 spins, and most daily links give 100 or 150. '
        'Coin Master has no typed redeem codes either, so a "2,500-spin code" does not exist. '
        'Any page promising 2,500 spins in one click is not offering a real link.</p>\n'
        '<p>You can still reach 2,500 spins honestly, by adding things up:</p>\n'
        '<ol class="steps">\n'
        f"<li><b>Claim today's links.</b> They add up fast. Today's board totals <b>{total:,}</b> spins "
        f"across <b>{n_live}</b> links, and {trail3_label} alone totalled <b>{trail3_spins:,}</b>.</li>\n"
        '<li><b>Play for in-game rewards.</b> Completing a card set pays 500 to 10,000+ spins, and '
        'tournament milestones pay real spins too. A Wild Carnival milestone lists 2,500 spins on its own.</li>\n'
        '<li><b>Add regen, friend invites, and events on top.</b> Spins stack, and the game holds up to '
        '10,000 at a time.</li>\n'
        '</ol>\n'
        "<p>So 2,500 spins in a day is real, just not from one link. Claim today's links above, then let the game itself do the rest.</p>\n"
        '</div>'
    )

    # ---- replace regions in the live file (assert each anchor once) ----
    html = OUT.read_text()

    def sub_once(pat, repl, name):
        nonlocal html
        n = len(re.findall(pat, html, flags=re.S))
        assert n == 1, f"{name}: anchor found {n}x (expected 1)"
        html = re.sub(pat, repl, html, count=1, flags=re.S)

    # 1. title date (3x: <title>, og:title, twitter:title)
    n = len(re.findall(r"Coin Master Free Spins Today \([A-Z][a-z]{2} \d+\)", html))
    assert n == 3, f"title anchor found {n}x (expected 3)"
    html = re.sub(r"Coin Master Free Spins Today \([A-Z][a-z]{2} \d+\)",
                  f"Coin Master Free Spins Today ({fmt_short(today)})", html)
    # 2. hero block (no nested divs inside it)
    sub_once(r'<div class="hero">.*?</div>',
             lambda m: hero, "hero")
    # 3. live badge
    sub_once(r'<span class="live">\d+ LIVE</span>',
             f'<span class="live">{n_live} LIVE</span>', "live badge")
    # 4. links section (up to the trust-after div)
    sub_once(r'<div class="links">\n<h3 class="subhead">.*?\n</div>\n<div class="trust-after">',
             lambda m: links_block + '\n</div>\n<div class="trust-after">', "links")
    # 5. trustbar line
    sub_once(r'\u2713 Updated <b>[^<]+</b> &nbsp;\u00b7&nbsp; <b>\d+</b> links checked &nbsp;\u00b7&nbsp; <b>\d+</b> live',
             trustbar, "trustbar")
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

    OUT.write_text(html)
    print(f"built {OUT} ({len(html)} bytes, {n_live} live links, {total} spins, "
          f"{len(today_links)} new today)")
    return {"live": n_live, "total": total, "new_today": len(today_links)}


if __name__ == "__main__":
    try:
        build()
    except AssertionError as e:
        print(f"BUILD FAILED: {e}", file=sys.stderr)
        sys.exit(1)
