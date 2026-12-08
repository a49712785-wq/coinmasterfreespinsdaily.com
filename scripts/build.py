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
expire ~Dec 2). The build does NOT move checked_at — only the sweep
updates it when it actually re-checks liveness, so a plain rebuild of
unchanged data is byte-identical.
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

def card(l, today):
    drop = datetime.strptime(l["drop_date"], "%Y-%m-%d").date()
    checked = parse_dt(l.get("checked_at", ""))
    checked_s = fmt_time(checked) if checked else ""
    url = l["url"].replace("&", "&amp;")
    return (f'<a class="gift" href="{url}" rel="nofollow noopener" data-code="{l["code"]}">\n'
            f'  <div class="top">\n'
            f'    <span class="coin">\U0001f3a1</span>\n'
            f'    <div><div class="reward">Free Spins</div>\n'
            f'    <div class="amt">{amt(l)} spins</div></div>\n'
            f'    <span class="collect">Collect \u2192</span>\n'
            f'  </div>\n'
            f'  <div class="meta">\n'
            f'    <span class="pill date">\U0001f4c5 {fmt_med(drop)}</span>\n'
            f'    <span class="pill ok">\u2713 checked {checked_s}</span>\n'
            f'    <span class="pill">via {l.get("channel", "Official")}</span>\n'
            f'    <span class="pill">src: official gift link</span>\n'
            f'    <span class="pill exp2">\u23f3 expires ~{fmt_short(expiry_date(l["drop_date"]))}</span>\n'
            f'  </div>\n'
            f'</a>')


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

    # ---- status log: upsert today (update in place to keep key order) ----
    entries = {e["date"]: e for e in slog.get("entries", []) if e.get("date")}
    today_entry = entries.get(today_str, {"date": today_str})
    today_entry.update({
        "new": len(today_links),
        "live": n_live,
        "spins": total,
        "amounts": [amt(l) for l in today_links],
        "last_drop": last_drop,
    })
    entries[today_str] = today_entry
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
