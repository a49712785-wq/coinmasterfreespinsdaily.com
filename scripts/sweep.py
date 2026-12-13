#!/usr/bin/env python3
"""sweep.py — Coin Master tracker sweep (repo scripts/sweep.py).

Fetches the tracker pages via curl, extracts campaign codes/amounts/
dates, applies the owner's corroborated-publishing rule, liveness-checks
candidates on Moon Active's official host, then rebuilds the site and
pushes whenever files changed (owner fix Dec 14 2026: rebuild on EVERY
run so expiry crossings and fresh check stamps publish the same sweep).

Time model (owner, Dec 14 2026): ALL day logic is UTC — "today" is the
UTC date, drop dates come from the link-code suffix (the UTC campaign
date), and every stamp written is ISO Z. The collection log line keeps
a PKT reading in parentheses for the owner; the page never shows PKT.

Usage:
  python3 scripts/sweep.py --dry-run    # read-only: fetch, parse, compare, report
  python3 scripts/sweep.py --run        # full run: update data, rebuild, commit, push

Corroboration (owner rule, adapted from Match Masters Oct 29 2026):
  A new Levvvel code publishes ONLY if a second independent source agrees:
    (a) Coin Master Daily lists a gift with the SAME amount on the SAME
        date (CMD hides codes behind gift IDs — corroboration is at the
        amount/date level), OR
    (b) mycoinmaster lists the SAME exact code (code presence only —
        MCM amounts are unreliable, so an amount conflict = HOLD).
  PLUS the built official URL must return HTTP 200 on rewards.coinmaster.com.
  Anything else goes on the HOLD list (rechecked next sweep, dropped
  quietly when its ~3-day window ends). Single-source items NEVER publish.

CMD discovery (owner decision Nov 30 2026 — the first-hand audit proved
  every coinmaster-daily.com link resolves HTTP 200 to a genuine Moon
  Active campaign code, so CMD is a trusted source, not just a
  corroborator): a code found ONLY on CMD also publishes — its ?gift= URL
  is resolved to the campaign code and the built official URL must return
  HTTP 200 — provided the gift still has at least one full day of life
  left (gift date + 3 days > today). Gifts expiring today are HELD, never
  added. Gift IDs attach to live links ONLY by resolution, never by
  timestamp inference (Nov 30 lesson: the inferred 2217691 pairing was
  wrong; resolution proved it is the Nov 27 email code).

Public copy NEVER says "tracker"/"corroborated" — published links are
tagged "official gift link" only. No typed redeem codes exist for Coin
Master; mycoinmaster's "100K spins" strings are ignored, never published.

Expiry: a link is live while UTC today <= drop_date + 3 days. Expired
links stay in data 5 more days for the site's "Recently expired"
section, then prune. Every run also watches the owner's Gmail for
Moon Active gift emails and logs channel completeness
(missing_today / missing_yesterday).
"""
import argparse
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GOAL = Path('/home/hatch/workspace/goals/coin-master-free-spins-daily-site')
DATA = ROOT / 'data' / 'links.json'
LOGF = ROOT / 'data' / 'status-log.json'
COLLOG = GOAL / 'hidden_files' / 'collection.log'
SNAP = GOAL / 'hidden_files' / 'snapshots'
UTC = timezone.utc
PKT = timezone(timedelta(hours=5))  # only for the owner's log-line reading


def now_utc():
    """Sweep clock (UTC). CM_NOW_UTC overrides it for local tests only."""
    override = os.environ.get('CM_NOW_UTC')
    if override:
        return datetime.fromisoformat(override.replace('Z', '+00:00')).astimezone(UTC)
    return datetime.now(UTC)


def iso_z(dt):
    return dt.astimezone(UTC).strftime('%Y-%m-%dT%H:%M:%SZ')


def suffix_date(code):
    """Drop date from the campaign-code suffix (the UTC campaign date)."""
    m = re.search(r'_(\d{8})$', code or '')
    return datetime.strptime(m.group(1), '%Y%m%d').date() if m else None


def parse_instant(s):
    """Parse an ISO instant; naive values are read as UTC."""
    try:
        dt = datetime.fromisoformat(str(s).replace('Z', '+00:00'))
        return (dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt).astimezone(UTC)
    except (ValueError, TypeError):
        return None
EXPIRY_DAYS = 3
RECENT_DAYS = 5  # expired links stay in data this long past expiry so the
# site can show them greyed under "Recently expired" (owner fix Dec 14)
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")

URL_TMPL = ("https://rewards.coinmaster.com/rewards/rewards.html"
            "?deep_link_value=coinmaster%3A%2F%2F&af_xp=social&c={code}"
            "&af_ad=coinmasterfreespinsdaily.com&af_force_deeplink=true"
            "&af_adset={prefix}&deep_link_sub1=promotions"
            "&af_dp=coinmaster%3A%2F%2Fpromotions&pid=Reward%20link")

PREFIXES = ['EMAIL', 'LINE', 'CHATB', 'CHAT', 'TWI', 'INS', 'FCB', 'HELP', 'WATS']
PREFIX_CHANNEL = {'EMAIL': 'Email', 'LINE': 'LINE', 'CHATB': 'Chat', 'CHAT': 'Chat',
                  'TWI': 'X', 'INS': 'Instagram', 'FCB': 'Facebook',
                  'HELP': 'Support', 'WATS': 'WhatsApp'}
FAKE_CODES = ('9buj47f', '8f74jh5', '5d7v5a8', '3k8dg6d', '8j37fbz')

SOURCES = {
    'levvvel': 'https://levvvel.com/coin-master/free-spins/',
    'coinmaster-daily': 'https://coinmaster-daily.com',
    'mycoinmaster': 'https://mycoinmaster.com/',
    'xpdibs': 'https://xpdibs.com/games/coin-master',
}


def prefix_of(code):
    for p in sorted(PREFIXES, key=len, reverse=True):
        if code.startswith('pe_' + p):
            return p
    return 'OFFICIAL'


def build_url(code):
    return URL_TMPL.format(code=code, prefix=prefix_of(code))


def curl(url, timeout=30):
    r = subprocess.run(['curl', '-sL', '--max-time', str(timeout), '-A', UA, url],
                       capture_output=True, text=True)
    return r.stdout if r.returncode == 0 and r.stdout else None


def liveness(url, timeout=20):
    """GET the official URL; ok only on HTTP 200 staying on the official host
    AND serving an HTML deep-link page (never an image fallback).
    Lesson 2026-12-08: the old template pointed at playonmobile.png, which
    also returns 200 on rewards.coinmaster.com — a bare status check passed
    a link that only ever showed a banner image and never opened the game."""
    r = subprocess.run(['curl', '-s', '-o', '/dev/null', '-w', '%{http_code}|%{url_effective}|%{content_type}',
                        '--max-time', str(timeout), '-A', UA, url],
                       capture_output=True, text=True)
    try:
        code, final, ctype = r.stdout.strip().split('|', 2)
        return (int(code) == 200 and 'rewards.coinmaster.com' in final
                and ctype.startswith('text/html')), code
    except (ValueError, IndexError):
        return False, 'error'


def resolve_cmd_gift(gift_id, timeout=20):
    """Follow a coinmaster-daily.com ?gift= URL to the official reward URL.
    Returns (gift_id, campaign code or None, ok). The resolution itself is
    the verification: ok only when the final URL is on rewards.coinmaster.com
    with HTTP 200 and a c= campaign code."""
    r = subprocess.run(['curl', '-s', '-L', '-o', '/dev/null', '-w',
                        '%{http_code}|%{url_effective}', '--max-time',
                        str(timeout), '-A', UA,
                        f'https://coinmaster-daily.com/?gift={gift_id}'],
                       capture_output=True, text=True)
    try:
        code, final = r.stdout.strip().split('|', 1)
    except ValueError:
        return gift_id, None, False
    m = re.search(r'[?&]c=(pe_[A-Za-z0-9_]+)', final)
    ok = int(code) == 200 and 'rewards.coinmaster.com' in final and bool(m)
    return gift_id, (m.group(1) if m else None), ok


# ---------- parsers (each returns a list of dicts) ----------

def parse_levvvel(html):
    """Per <li class="coin-master-reward-item">: code, amount, added time.
    Anchored on the <li> only — data-reward-id also appears on the inner
    <a>, and matching that would steal the NEXT item's amount."""
    out, seen = [], set()
    pat = re.compile(
        r'<li class="coin-master-reward-item" data-reward-id="(pe_[A-Za-z0-9_]+)"'
        r'[\s\S]{0,900}?'
        r'coin-master-reward-item__label">(\d+) spins[\s\S]{0,300}?'
        r'<time datetime="([^"]+)"')
    for code, amount, added in pat.findall(html):
        if code in seen:
            continue
        seen.add(code)
        m = re.search(r'_(\d{8})$', code)
        if not m:
            continue
        drop = datetime.strptime(m.group(1), '%Y%m%d').date()
        out.append({'code': code, 'amount': int(amount), 'drop_date': drop,
                    'added': added, 'source': 'levvvel'})
    return out


def parse_cmd(html):
    """Per <div class="fs-block" data-id>: gift id, amount, publish timestamp."""
    out = []
    pat = re.compile(
        r'data-id="(\d+)"[\s\S]{0,800}?'
        r'fs-bonus">(\d+) spins[\s\S]{0,800}?'
        r'fs-clicks">(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})')
    for gid, amount, posted in pat.findall(html):
        out.append({'gift_id': int(gid), 'amount': int(amount),
                    'date': datetime.strptime(posted[:10], '%Y-%m-%d').date(),
                    'posted_at': posted,
                    'source': 'coinmaster-daily'})
    return out


def parse_mcm(html):
    """Per collect button: amount (fs-spincount) + code (onelink c= param).
    Code presence only — MCM amounts are unreliable. Deduped by code; a
    code listed twice with different amounts is reported, not trusted."""
    out, seen, conflicts = [], {}, []
    pat = re.compile(r'fs-spincount">\+(\d+)[\s\S]{0,800}?c=(pe_[A-Za-z0-9_]+)')
    for amount, code in pat.findall(html):
        m = re.search(r'_(\d{8})$', code)
        if not m:
            continue
        if code in seen:
            if seen[code] != int(amount):
                conflicts.append((code, seen[code], int(amount)))
            continue
        seen[code] = int(amount)
        out.append({'code': code, 'amount': int(amount),
                    'drop_date': datetime.strptime(m.group(1), '%Y%m%d').date(),
                    'source': 'mycoinmaster'})
    return out, conflicts


def parse_xpdibs(html):
    """Per <article class="game-seo-reward">: source date + coin-master.co short link."""
    out = []
    pat = re.compile(
        r'<article class="game-seo-reward">[\s\S]{0,2000}?'
        r'<dt>Source dated</dt><dd>([^<]+)</dd>[\s\S]{0,2000}?'
        r'href="https://coin-master\.co/([A-Za-z0-9]+)"')
    for date_s, short in pat.findall(html):
        try:
            d = datetime.strptime(date_s.strip(), '%d %B %Y').date()
        except ValueError:
            continue
        out.append({'short': 'coin-master.co/' + short, 'date': d,
                    'source': 'xpdibs'})
    return out


# ---------- sweep ----------

def load_data():
    return json.loads(DATA.read_text())


def save_data(data, now):
    data['updated'] = iso_z(now)
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n')


def all_links(data):
    return [l for d in data.get('days', []) for l in d.get('links', [])]


def expiry_date(drop_date):
    return datetime.strptime(drop_date, '%Y-%m-%d').date() + timedelta(days=EXPIRY_DAYS)


def run_sweep(dry_run):
    now = now_utc()
    today = now.date()  # UTC date drives all day logic
    today_str = today.strftime('%Y-%m-%d')
    report = {'mode': 'dry-run' if dry_run else 'run', 'fetched': {}, 'errors': []}

    # 1. fetch trackers (snapshots only in real runs)
    pages = {}
    for name, url in SOURCES.items():
        html = curl(url)
        if html:
            pages[name] = html
            report['fetched'][name] = len(html)
            if not dry_run:
                SNAP.mkdir(parents=True, exist_ok=True)
                (SNAP / f"{today_str}-{now.strftime('%H%M')}-{name}.html").write_text(html)
        else:
            report['errors'].append(f'{name}: fetch failed')
            report['fetched'][name] = 0
    if not dry_run:
        # prune snapshots older than 7 days
        cutoff = now - timedelta(days=7)
        for f in SNAP.glob('*.html'):
            try:
                if datetime.fromtimestamp(f.stat().st_mtime, tz=UTC) < cutoff:
                    f.unlink()
            except OSError:
                pass

    lev = parse_levvvel(pages.get('levvvel', '')) if 'levvvel' in pages else []
    cmd = parse_cmd(pages.get('coinmaster-daily', '')) if 'coinmaster-daily' in pages else []
    mcm, mcm_conflicts = parse_mcm(pages.get('mycoinmaster', '')) \
        if 'mycoinmaster' in pages else ([], [])
    xpd = parse_xpdibs(pages.get('xpdibs', '')) if 'xpdibs' in pages else []
    report['parsed'] = {'levvvel': len(lev), 'cmd': len(cmd),
                        'mcm': len(mcm), 'xpdibs': len(xpd)}
    mcm_by_code = {m['code']: m for m in mcm}
    cmd_by_date_amount = {}
    for c in cmd:
        cmd_by_date_amount.setdefault((c['date'], c['amount']), []).append(c['gift_id'])
    fake_present = ('mycoinmaster' in pages and
                    any(fc in pages['mycoinmaster'] for fc in FAKE_CODES))
    report['mcm_fake_codes_present'] = fake_present

    data = load_data()
    known = {l.get('code'): l for l in all_links(data)}
    log = json.loads(LOGF.read_text())
    log_dates = {e['date'] for e in log.get('entries', [])}

    new_links, held_new, held_promoted, pruned = [], [], [], []

    # 2. new Levvvel codes in the live window
    # BACKFILL GUARD (launch decision, sweep #1): the sweep publishes only
    # drops from TODAY and YESTERDAY. Older in-window codes are HELD for
    # an owner decision — trackers disagree on older days' sets, and the
    # Nov 29 launch set was verified as one coherent set. Never silently
    # rebuild an older day from trackers.
    earliest_new = today - timedelta(days=1)
    for item in lev:
        code, amount, drop = item['code'], item['amount'], item['drop_date']
        if code in known:
            continue
        if drop + timedelta(days=EXPIRY_DAYS) < today:
            continue  # too old to publish even if new to us
        if drop < earliest_new:
            held_new.append({'code': code, 'amount': amount, 'drop_date': str(drop),
                             'reason': 'older-day backfill — held for owner decision'})
            continue
        mcm_hit = mcm_by_code.get(code)
        cmd_ok = (drop, amount) in cmd_by_date_amount
        if mcm_hit and mcm_hit['amount'] != amount:
            held_new.append({'code': code, 'amount': amount, 'drop_date': str(drop),
                             'reason': f"amount conflict: Levvvel {amount} vs "
                                       f"mycoinmaster {mcm_hit['amount']}"})
            continue
        sources = ['levvvel']
        if cmd_ok:
            sources.append('coinmaster-daily')
        if mcm_hit:
            sources.append('mycoinmaster')
        if len(sources) < 2:
            held_new.append({'code': code, 'amount': amount, 'drop_date': str(drop),
                             'reason': 'single-source (Levvvel only)'})
            continue
        url = build_url(code)
        ok, status = liveness(url)
        if not ok:
            held_new.append({'code': code, 'amount': amount, 'drop_date': str(drop),
                             'reason': f'dead on official host ({status})'})
            continue
        entry = {'code': code, 'amount': amount,
                 'channel': PREFIX_CHANNEL.get(prefix_of(code), 'Official'),
                 'drop_date': str(drop), 'posted_at': iso_z(parse_instant(item.get('added')) or datetime(drop.year, drop.month, drop.day, 12, tzinfo=UTC)),
                 'added_at': iso_z(now),
                 'checked_at': iso_z(now), 'last_status': 'ok',
                 'source': 'official gift link', 'url': url, 'source_url': url,
                 'sources': sources, 'cmd_gift_id': None, 'cmd_time': None}
        new_links.append(entry)

    # 3. re-check code-based holds (promote if now corroborated)
    holds = data.setdefault('holds', [])
    kept_holds = []
    for h in holds:
        code = h.get('code')
        drop = datetime.strptime(h['drop_date'], '%Y-%m-%d').date() \
            if h.get('drop_date') else None
        if drop and drop + timedelta(days=EXPIRY_DAYS) < today:
            continue  # window ended, drop quietly
        if code and code not in known:
            lev_hit = next((i for i in lev if i['code'] == code), None)
            # backfill guard applies to promotions too
            if lev_hit and lev_hit['drop_date'] >= earliest_new:
                mcm_hit = mcm_by_code.get(code)
                cmd_ok = (lev_hit['drop_date'], lev_hit['amount']) in cmd_by_date_amount
                if (cmd_ok or mcm_hit) and not (mcm_hit and mcm_hit['amount'] != lev_hit['amount']):
                    url = build_url(code)
                    ok, status = liveness(url)
                    if ok:
                        sources = ['levvvel'] + (['coinmaster-daily'] if cmd_ok else []) + \
                                  (['mycoinmaster'] if mcm_hit else [])
                        held_promoted.append({'code': code, 'amount': lev_hit['amount'],
                                              'drop_date': str(lev_hit['drop_date']),
                                              'posted_at': iso_z(parse_instant(lev_hit.get('added')) or datetime(lev_hit['drop_date'].year, lev_hit['drop_date'].month, lev_hit['drop_date'].day, 12, tzinfo=UTC)),
                                              'added_at': iso_z(now),
                                              'checked_at': iso_z(now),
                                              'last_status': 'ok', 'source': 'official gift link',
                                              'url': url, 'source_url': url, 'sources': sources,
                                              'channel': PREFIX_CHANNEL.get(prefix_of(code), 'Official'),
                                              'cmd_gift_id': None, 'cmd_time': None})
                        continue
        kept_holds.append(h)
    data['holds'] = kept_holds

    # 3b. Coin Master Daily discovery (owner decision Nov 30 2026 — the
    # first-hand audit proved every CMD link resolves to a genuine Moon
    # Active code). Resolve every in-window CMD gift not already attached
    # to a live link; attach its ID to the matching live link BY RESOLUTION
    # only, and publish CMD-only codes that still have at least one full
    # day of life left. Gifts expiring today are HELD, never added.
    cmd_new, cmd_attached = [], []
    known_codes = set(known) | {e['code'] for e in new_links + held_promoted}
    known_cmd_ids = {l.get('cmd_gift_id') for l in all_links(data)
                     if l.get('cmd_gift_id')}
    to_resolve = [c for c in cmd
                  if c['gift_id'] not in known_cmd_ids
                  and c['date'] + timedelta(days=EXPIRY_DAYS) >= today]
    resolved = {}
    if to_resolve:
        with ThreadPoolExecutor(max_workers=8) as ex:
            for gid, code, ok in ex.map(resolve_cmd_gift,
                                        [c['gift_id'] for c in to_resolve]):
                if code:
                    resolved[gid] = (code, ok)
    cmd_by_gid = {c['gift_id']: c for c in cmd}
    held_codes = {h.get('code') for h in data.get('holds', [])}
    for gid, (code, res_ok) in resolved.items():
        gift = cmd_by_gid[gid]
        if code in known_codes:
            link = known.get(code) or next(
                (e for e in new_links + held_promoted if e['code'] == code), None)
            if link is not None and not link.get('cmd_gift_id'):
                link['cmd_gift_id'] = gid
                link['cmd_time'] = gift['posted_at']
                cmd_attached.append(code)
            continue
        # CMD-only candidate — drop date from the code suffix (UTC
        # campaign date), not CMD's page timestamp (owner, Dec 14 2026)
        drop = suffix_date(code) or gift['date']
        if drop + timedelta(days=EXPIRY_DAYS) <= today:
            if code not in held_codes:
                held_new.append({'code': code, 'amount': gift['amount'],
                                 'drop_date': str(drop),
                                 'reason': 'CMD-only, expires today — held',
                                 'source': 'coinmaster-daily'})
            continue
        lev_hit = next((i for i in lev if i['code'] == code), None)
        mcm_hit = mcm_by_code.get(code)
        if (lev_hit and lev_hit['amount'] != gift['amount']) or \
           (mcm_hit and mcm_hit['amount'] != gift['amount']):
            if code not in held_codes:
                held_new.append({'code': code, 'amount': gift['amount'],
                                 'drop_date': str(drop),
                                 'reason': 'amount conflict with Levvvel/mycoinmaster — held',
                                 'source': 'coinmaster-daily'})
            continue
        if not res_ok:
            if code not in held_codes:
                held_new.append({'code': code, 'amount': gift['amount'],
                                 'drop_date': str(drop),
                                 'reason': 'CMD gift does not resolve to the official host — held',
                                 'source': 'coinmaster-daily'})
            continue
        url = build_url(code)
        ok, status = liveness(url)
        if not ok:
            if code not in held_codes:
                held_new.append({'code': code, 'amount': gift['amount'],
                                 'drop_date': str(drop),
                                 'reason': f'dead on official host ({status})',
                                 'source': 'coinmaster-daily'})
            continue
        entry = {'code': code, 'amount': gift['amount'],
                 'channel': PREFIX_CHANNEL.get(prefix_of(code), 'Official'),
                 'drop_date': str(drop),
                 'posted_at': iso_z(parse_instant(gift['posted_at']) or datetime(drop.year, drop.month, drop.day, 12, tzinfo=UTC)),
                 'added_at': iso_z(now),
                 'checked_at': iso_z(now), 'last_status': 'ok',
                 'source': 'official gift link', 'url': url, 'source_url': url,
                 'sources': ['coinmaster-daily'],
                 'cmd_gift_id': gid, 'cmd_time': gift['posted_at']}
        cmd_new.append(entry)
        known_codes.add(code)
    if cmd_new:
        data['holds'] = [h for h in data.get('holds', [])
                         if h.get('code') not in {e['code'] for e in cmd_new}]

    # 3c. Gmail EMAIL-channel watch (owner fix Dec 14): the day's EMAIL
    # link reaches trackers late; if Moon Active's gift email lands in
    # the owner's Gmail, publish it first-party the same sweep.
    seen_codes = ({l.get('code') for l in all_links(data)}
                  | {e['code'] for e in new_links + held_promoted + cmd_new})
    email_new, email_holds = gmail_gift_finds(now, today, earliest_new, seen_codes)
    held_new.extend(email_holds)

    # 4. add new + promoted links into day buckets
    for entry in new_links + held_promoted + cmd_new + email_new:
        bucket = next((d for d in data.setdefault('days', [])
                       if d.get('date') == entry['drop_date']), None)
        if bucket is None:
            bucket = {'date': entry['drop_date'], 'links': []}
            data['days'].append(bucket)
        if entry['code'] not in {l.get('code') for l in bucket['links']}:
            bucket['links'].append(entry)
    data['days'] = sorted(data.get('days', []),
                          key=lambda d: d.get('date', ''), reverse=True)[:10]

    # 5. prune past-window links (pre-sweep live set captured for the diff).
    # Retention (owner fix Dec 14): expired links stay in data for
    # RECENT_DAYS past expiry so the site shows them greyed under
    # "Recently expired"; only then are they dropped from data.
    pre_live_codes = {l.get('code') for l in all_links(data)
                      if expiry_date(l.get('drop_date', '')) >= today}
    for d in data['days']:
        d['links'] = [l for l in d['links']
                      if expiry_date(l.get('drop_date', '')) + timedelta(days=RECENT_DAYS) >= today]
    data['days'] = [d for d in data['days'] if d['links']]
    post_live_codes = {l.get('code') for l in all_links(data)
                       if expiry_date(l.get('drop_date', '')) >= today}
    pruned = sorted(pre_live_codes - post_live_codes)

    # 6. re-verify liveness of everything still live
    live_now = [l for l in all_links(data) if expiry_date(l.get('drop_date', '')) >= today]
    dead = []
    for l in live_now:
        ok, status = liveness(l['url'])
        l['checked_at'] = iso_z(now)
        l['last_status'] = 'ok' if ok else f'dead ({status})'
        if not ok:
            dead.append(l.get('code'))

    # channel completeness guard (owner fix Dec 14): Coin Master issues
    # one link per channel daily and EMAIL routinely arrives late.
    # Record which channels are still missing for today/yesterday so the
    # gap stays visible in every log line until it closes; sweeps keep
    # watching and the backfill guard lets yesterday's late EMAIL publish.
    EXPECTED_CHANNELS = {'WATS', 'CHATB', 'FCB', 'HELP', 'EMAIL'}

    def missing_for(dstr):
        present = {prefix_of(l.get('code', ''))
                   for d in data['days'] if d.get('date') == dstr
                   for l in d['links']}
        return sorted(EXPECTED_CHANNELS - present)

    missing_today = missing_for(today_str)
    missing_yesterday = missing_for(str(today - timedelta(days=1)))

    # change detection: new links, prunes, or a new day (rollover)
    changed = bool(new_links or held_promoted or cmd_new or email_new or pruned or today_str not in log_dates)
    report.update({
        'new': [{'code': e['code'], 'amount': e['amount'],
                 'drop_date': e['drop_date'], 'sources': e['sources']}
                for e in new_links + held_promoted + cmd_new + email_new],
        'email_new': len(email_new),
        'missing_today': missing_today,
        'missing_yesterday': missing_yesterday,
        'cmd_discovered': len(cmd_new),
        'cmd_attached': len(cmd_attached),
        'held_new': held_new,
        'mcm_amount_conflicts': mcm_conflicts,
        'holds_total': len(data['holds']),
        'pruned': pruned,
        'dead_live': dead,
        'live_count': len(live_now),
        'live_spins': sum(l.get('amount', 0) for l in live_now),
        'xpdibs_today': [x for x in xpd if x['date'] == today],
        'changed': changed,
    })

    if dry_run:
        report['action'] = 'dry-run: no writes'
        return report

    # real run: persist data + log, rebuild + push only if changed
    # A code published by THIS run must never be re-recorded as a hold
    # (the §2 backfill holds for it are stale the moment CMD publishes it).
    published = {e['code'] for e in new_links + held_promoted + cmd_new + email_new}
    new_held = [h for h in held_new
                if h['code'] not in {x.get('code') for x in data['holds']}
                and h['code'] not in published]
    if new_held:
        data['holds'].extend([{**h, 'first_seen': iso_z(now),
                               'source': h.get('source', 'levvvel')} for h in new_held])
    save_data(data, now)

    # Rebuild on EVERY run (owner fix Dec 14): expiry crossings and fresh
    # check stamps must publish even when no new link arrived — a quiet
    # sweep used to leave expired cards on the live board with stale
    # header counts until the next activation. Push only when the build
    # actually changed files.
    push_result = 'skipped (no change)'
    r = subprocess.run([sys.executable, 'scripts/build.py'], cwd=ROOT,
                       capture_output=True, text=True)
    if r.returncode != 0:
        report['errors'].append('build.py failed: ' + r.stderr.strip()[:200])
        push_result = 'FAILED (build)'
    else:
        subprocess.run(['git', 'add', '-A'], cwd=ROOT, capture_output=True)
        d = subprocess.run(['git', 'diff', '--cached', '--quiet'], cwd=ROOT)
        if d.returncode != 0:
            n_new = len(new_links) + len(held_promoted) + len(cmd_new) + len(email_new)
            msg = (f"sweep: {n_new} new link(s), {len(pruned)} pruned — {today_str}"
                   if n_new or pruned else f"sweep: refresh board/stamps — {today_str} {now.strftime('%H:%M')}")
            c = subprocess.run(['git', 'commit', '-qm', msg], cwd=ROOT,
                               capture_output=True, text=True)
            if c.returncode != 0:
                # A failed commit must NEVER read as a successful push:
                # `git push` with nothing new returns 0 ("Everything
                # up-to-date"), so skip the push and say so plainly.
                push_result = ('FAILED (commit): ' +
                               (c.stderr.strip()[:200] or c.stdout.strip()[:200] or
                                'commit failed'))
            else:
                p = subprocess.run(['git', '-c',
                                    'credential.helper=/home/hatch/.github-credential-helper.sh',
                                    'push', 'origin', 'main'],
                                   cwd=ROOT, capture_output=True, text=True)
                push_result = 'ok' if p.returncode == 0 else 'FAILED: ' + p.stderr.strip()[:200]
    report['push'] = push_result

    line = (f"{now.strftime('%Y-%m-%d %H:%M')}Z ({now.astimezone(PKT).strftime('%H:%M')} PKT) sweep: "
            f"levvvel={len(lev)} cmd={len(cmd)} mcm={len(mcm)} xpd={len(xpd)} | "
            f"new={len(new_links) + len(held_promoted) + len(cmd_new) + len(email_new)} "
            f"({sum(e['amount'] for e in new_links + held_promoted + cmd_new + email_new)} spins) | "
            f"cmd_new={len(cmd_new)} cmd_attached={len(cmd_attached)} email_new={len(email_new)} | "
            f"held+={len(new_held)} held_total={len(data['holds'])} | "
            f"pruned={len(pruned)} | dead_live={dead} | "
            f"missing_today={','.join(missing_today) or 'none'} "
            f"missing_yesterday={','.join(missing_yesterday) or 'none'} | "
            f"live={len(live_now)} ({report['live_spins']} spins) | push={push_result}")
    if report['errors']:
        line += ' | ERRORS: ' + '; '.join(report['errors'])
    COLLOG.parent.mkdir(parents=True, exist_ok=True)
    with COLLOG.open('a') as f:
        f.write(line + '\n')
    report['log_line'] = line
    return report


def gmail_gift_finds(now, today, earliest_new, seen_codes):
    """First-party EMAIL channel watch (owner fix Dec 14).

    Moon Active's gift email carries the day's pe_EMAIL link, which the
    trackers surface a day late. Read the owner's Gmail for recent reward
    emails, extract the campaign code, and return publishable entries.
    Publishes only with a stated spin amount and a live official URL;
    anything else becomes a hold for tracker corroboration. Any Gmail
    failure returns empty — the tracker sweep never depends on Gmail.
    """
    finds, holds = [], []
    cli = '/opt/hatch/bin/hatch_gws_cli'
    try:
        r = subprocess.run([cli, 'gmail', '+triage', '--query',
                            'newer_than:3d (rewards.coinmaster.com OR from:moonactive OR from:coinmaster)',
                            '--max', '10', '--format', 'json'],
                           capture_output=True, text=True, timeout=60)
        msgs = json.loads(r.stdout).get('messages', [])
    except Exception:
        return finds, holds
    for m in msgs[:5]:
        mid = m.get('id')
        if not mid:
            continue
        try:
            rr = subprocess.run([cli, 'gmail', '+read', '--id', mid, '--format', 'json'],
                                capture_output=True, text=True, timeout=60)
            body = rr.stdout
        except Exception:
            continue
        for code in sorted(set(re.findall(r'c=(pe_[A-Za-z0-9_]+_\d{8})', body))):
            if code in seen_codes:
                continue
            try:
                drop = datetime.strptime(code[-8:], '%Y%m%d').date()
            except ValueError:
                continue
            if drop + timedelta(days=EXPIRY_DAYS) < today:
                continue
            am = re.search(r'(\d{2,4})\s*(?:free\s*)?spins', body, re.I)
            amount = int(am.group(1)) if am else None
            if drop < earliest_new or not amount:
                holds.append({'code': code, 'amount': amount or 0,
                              'drop_date': str(drop),
                              'reason': 'email find, amount unstated or older-day — held for tracker corroboration',
                              'source': 'gmail'})
                continue
            url = build_url(code)
            ok, status = liveness(url)
            if not ok:
                holds.append({'code': code, 'amount': amount, 'drop_date': str(drop),
                              'reason': f'email find dead on official host ({status})',
                              'source': 'gmail'})
                continue
            finds.append({'code': code, 'amount': amount,
                          'channel': PREFIX_CHANNEL.get(prefix_of(code), 'Official'),
                          'drop_date': str(drop), 'posted_at': iso_z(parse_instant(item.get('added')) or datetime(drop.year, drop.month, drop.day, 12, tzinfo=UTC)),
                          'added_at': iso_z(now),
                          'checked_at': iso_z(now), 'last_status': 'ok',
                          'source': 'official gift link', 'url': url, 'source_url': url,
                          'sources': ['official-email'], 'cmd_gift_id': None, 'cmd_time': None})
            seen_codes.add(code)
    return finds, holds


def cmd_add(a):
    """Add one link found on an OFFICIAL channel (browser step) — the
    counterpart of MM's collect.py add. Builds the official URL from the
    campaign code, dedupes, liveness-checks, stamps checked_at. Does NOT
    build or push — the caller runs build.py + commit + push after adding.
    Never invent a code: it must come verbatim from the official post's
    resolved reward URL."""
    data = load_data()
    now = now_utc()
    code = a.code.strip()
    if not re.fullmatch(r'pe_[A-Za-z0-9_]+_\d{8}', code):
        print(f"bad --code '{code}' (expect pe_<CAMPAIGN>_YYYYMMDD). Skipped.")
        return 3
    known = {l.get('code') for l in all_links(data)}
    if code in known:
        print(f"DUPLICATE — {code} already live. Skipped.")
        return 1
    url = build_url(code)
    ok, status = liveness(url)
    print(f"liveness: ok={ok} status={status}")
    if not ok:
        print("REFUSED — link does not resolve on rewards.coinmaster.com. Not published.")
        return 2
    posted = parse_instant(a.posted_at)
    if posted is None:
        print("bad --posted-at (use ISO like 2026-11-30T12:00Z).")
        return 3
    # Drop date = code suffix (UTC campaign date); --posted-at is the
    # post instant, kept as posted_at only.
    drop = suffix_date(code).strftime('%Y-%m-%d')
    entry = {
        'code': code, 'amount': int(a.amount),
        'channel': a.channel or PREFIX_CHANNEL.get(prefix_of(code), 'Official'),
        'drop_date': drop, 'posted_at': iso_z(posted),
        'added_at': iso_z(now),
        'checked_at': iso_z(now), 'last_status': 'ok',
        'source': 'official gift link', 'url': url, 'source_url': a.source_url or url,
        'sources': ['official-' + (a.source or 'post')], 'cmd_gift_id': None, 'cmd_time': None,
    }
    bucket = next((d for d in data.setdefault('days', []) if d.get('date') == drop), None)
    if bucket is None:
        bucket = {'date': drop, 'links': []}
        data['days'].append(bucket)
    bucket['links'].append(entry)
    data['days'] = sorted(data['days'], key=lambda d: d.get('date', ''), reverse=True)[:10]
    # a first-party find resolves a matching hold (e.g. the FB short link)
    data['holds'] = [h for h in data.get('holds', [])
                     if h.get('code') != code]
    save_data(data, now)
    print(f"ADDED {code} ({a.amount} spins, {drop}). Now run: python3 scripts/build.py")
    return 0


def main():
    ap = argparse.ArgumentParser(description='Coin Master tracker sweep')
    ap.add_argument('--dry-run', action='store_true', help='read-only (default)')
    ap.add_argument('--run', action='store_true', help='full run: write, rebuild, push')
    sub = ap.add_subparsers(dest='cmd')
    p = sub.add_parser('add', help='add one official-channel link by campaign code')
    p.add_argument('--code', required=True, help='e.g. pe_CHATBLivbyb_20261129')
    p.add_argument('--amount', required=True, type=int, help='spins, e.g. 100')
    p.add_argument('--channel', default='', help='e.g. Facebook (default: from code prefix)')
    p.add_argument('--source', default='post', help='e.g. facebook')
    p.add_argument('--source-url', default='', help='the official post URL')
    p.add_argument('--posted-at', required=True, help='ISO instant, e.g. 2026-11-30T12:00Z (naive = UTC)')
    p.set_defaults(fn=cmd_add)
    a = ap.parse_args()
    if getattr(a, 'fn', None):
        return a.fn(a)
    dry = not a.run
    rep = run_sweep(dry)
    print(f"== Coin Master sweep ({rep['mode']}) — "
          f"{now_utc().strftime('%Y-%m-%d %H:%M')}Z ==")
    print(f"fetched: {rep['fetched']}")
    print(f"parsed: {rep['parsed']}")
    if rep['errors']:
        print(f"ERRORS: {'; '.join(rep['errors'])}")
    print(f"MCM fake '100K spins' codes still listed: {rep['mcm_fake_codes_present']} (ignored)")
    if rep['new']:
        for n in rep['new']:
            print(f"NEW: {n['code']} — {n['amount']} spins, drop {n['drop_date']}, "
                  f"sources: {', '.join(n['sources'])}")
    else:
        print('NEW: none')
    if rep['held_new']:
        for h in rep['held_new']:
            print(f"HELD: {h['code']} — {h['reason']}")
    if rep.get('mcm_amount_conflicts'):
        for c in rep['mcm_amount_conflicts']:
            print(f"MCM amount conflict (ignored): {c[0]} listed as {c[1]} and {c[2]}")
    print(f"holds on file: {rep['holds_total']}")
    if rep['dead_live']:
        print(f"DEAD on live check (kept, needs browser verify): {rep['dead_live']}")
    print(f"LIVE: {rep['live_count']} links, {rep['live_spins']} spins "
          f"(expiry ~drop+3d)")
    if rep.get('xpdibs_today'):
        print(f"xpdibs short links dated today: {[x['short'] for x in rep['xpdibs_today']]}")
    print(f"changed: {rep['changed']} | action: {rep.get('action', 'push=' + str(rep.get('push')))}")
    if rep.get('log_line'):
        print('logged: ' + rep['log_line'])
    return 2 if (rep['errors'] and rep.get('push', '').startswith('FAILED')) else \
        (1 if rep['errors'] else 0)


if __name__ == '__main__':
    sys.exit(main())
