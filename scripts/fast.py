#!/usr/bin/env python3
"""fast.py — quick link watcher, run by GitHub Actions (.github/workflows/fast.yml).

Every INTERVAL seconds it reads one page. Only when a code appears that the
site does not have yet does it run the full sweep.py checks, so every publish
rule stays in sweep.py and nothing here can publish by itself.

  --mode test   find and time links, never write, commit or push
  --mode live   publish through sweep.py --run rules, then push

One line per event goes to the run summary, with the time the code was first
seen and the time it passed the checks.
"""
import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sweep  # noqa: E402

FULL_EVERY = 30 * 60      # full check of all sources
STAMP_EVERY = 60 * 60     # live mode: refresh the "checked" times on the page


def say(msg):
    line = f"{sweep.now_utc().strftime('%Y-%m-%d %H:%M:%S')}Z | {msg}"
    print(line, flush=True)
    out = os.environ.get('GITHUB_STEP_SUMMARY')
    if out:
        with open(out, 'a') as f:
            f.write(line + '  \n')


def git(*args):
    return subprocess.run(['git', *args], cwd=sweep.ROOT, capture_output=True, text=True)


def sync():
    """Start every round from the newest published version.

    On GitHub the checkout is throwaway: anything not pushed is dropped here
    and found again in the same round, so two writers cannot block each other.
    """
    r = git('fetch', '--quiet', 'origin', 'main')
    if r.returncode == 0:
        if os.environ.get('GITHUB_ACTIONS'):
            r = git('reset', '--hard', '--quiet', 'origin/main')
        else:
            r = git('merge', '--ff-only', '--quiet', 'origin/main')
    if r.returncode != 0:
        say('sync failed: ' + r.stderr.strip()[:160])
    return r.returncode == 0


def missing_codes():
    """Codes on the first source, recent enough to publish, not on the site."""
    html = sweep.curl(sweep.SOURCES['levvvel'], timeout=20)
    if not html:
        return None
    items = sweep.parse_levvvel(html)
    if not items:
        return None
    have = {l.get('code') for l in sweep.all_links(sweep.load_data())}
    oldest = sweep.now_utc().date() - sweep.timedelta(days=1)
    return [i['code'] for i in items if i['code'] not in have and i['drop_date'] >= oldest]


def publish():
    """One live sweep. A refused push is simply redone next round."""
    rep = sweep.run_sweep(False)
    push = str(rep.get('push', ''))
    return rep, push == 'ok' or push.startswith('skipped'), push


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--mode', choices=['test', 'live'], default='test')
    ap.add_argument('--minutes', type=float, default=0, help='0 = one check and stop')
    ap.add_argument('--interval', type=int, default=120)
    a = ap.parse_args()
    end = time.time() + a.minutes * 60
    seen, passed, fails, last_full, last_stamp = {}, set(), 0, 0.0, time.time()
    say(f'start | mode={a.mode} | {a.minutes:g} min, every {a.interval}s')
    while True:
        t0 = time.time()
        try:
            synced = sync()
            miss = missing_codes()
            if miss is None:
                fails += 1
                if fails in (1, 5) or fails % 30 == 0:
                    say(f'source not readable ({fails} in a row)')
            else:
                fails = 0
                for c in miss:
                    if c not in seen:
                        seen[c] = time.time()
                        say(f'SEEN {c}')
            waiting = [c for c in (miss or []) if c not in passed]
            full = t0 - last_full >= FULL_EVERY
            if waiting or full:
                last_full = t0 if full else last_full
                if a.mode == 'test':
                    rep = sweep.run_sweep(True)
                    ok, push = True, 'test, nothing written'
                elif not synced:
                    rep, ok, push = {'new': [], 'held_new': []}, False, 'skipped, could not sync'
                else:
                    # quiet checks stay out of the history: write only for real news
                    news = sweep.run_sweep(True)
                    due = t0 - last_stamp >= STAMP_EVERY
                    if news['changed'] or due:
                        rep, ok, push = publish()
                        last_stamp = t0
                    else:
                        rep, ok, push = news, True, 'no change'
                for n in rep.get('new', []):
                    c = n['code']
                    if c in passed:
                        continue
                    if ok:
                        passed.add(c)
                    wait = (time.time() - seen.get(c, t0)) / 60
                    say(f"{'WOULD PUBLISH' if a.mode == 'test' else 'PUBLISHED' if ok else 'PUSH FAILED'} "
                        f"{c} | {n['amount']} spins | {wait:.1f} min after first seen | "
                        f"{', '.join(n['sources'])} | {push}")
                for h in rep.get('held_new', []):
                    key = ('held', h['code'], h['reason'])
                    if key not in seen:
                        seen[key] = time.time()
                        say(f"WAITING {h['code']} | {h['reason']}")
                if not ok and not rep.get('new'):
                    say('not pushed: ' + push)
        except Exception as e:  # one bad round must not stop the watch
            say(f'round failed: {type(e).__name__}: {str(e)[:160]}')
        if time.time() + a.interval >= end:
            break
        time.sleep(max(5, a.interval - (time.time() - t0)))
    say(f'end | {len(passed)} link(s)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
