#!/usr/bin/env python3
"""Build the FIRST Coin Master Facebook reel (Dec 5, 2026 launch).

Compliant with the Dec 5 owner rules: site link ONLY in the description,
NO first comment, end frame says LINK IN DESCRIPTION. Does NOT reuse
make_reel.py's pack (its caption/comment policy is the old MM-style one:
first comment with direct links + "LINK IN 1st COMMENT" end frame).
Reuses make_reel.py's background + draw helpers only.
"""
import datetime
import json
import os
import subprocess
import sys
from zoneinfo import ZoneInfo

sys.path.insert(0, "/home/hatch/workspace/coinmasterfreespinsdaily.com/scripts")
import make_reel as mr

PKT = ZoneInfo("Asia/Karachi")
REPO = "/home/hatch/workspace/coinmasterfreespinsdaily.com"
OUT_DIR = os.path.join(REPO, "brand", "reels", "daily", "2026-12-05")
SEG = 2.5

today = datetime.datetime.now(PKT).date()
today_str = today.isoformat()
assert today_str == "2026-12-05", f"unexpected date {today_str}"

with open(os.path.join(REPO, "data", "links.json")) as f:
    data = json.load(f)

# Today's drops (drop_date == today, live) — same rules as make_reel.today_drops
all_today = mr.today_drops(data, today_str, today)
n = len(all_today)
total = sum(r["amount"] for r in all_today)
print(f"today drops: {n} links, {total} spins")
for r in all_today:
    print(f"  {r['amount']} via {r['channel']}")

# Live total across all days (live while today <= drop_date + 3 days)
live_links = []
for day in data.get("days", []):
    for l in day.get("links", []):
        if l.get("last_status") == "ok" and mr.is_live(l, today):
            live_links.append(l)
live_n = len(live_links)
live_total = sum(mr.amt(l) for l in live_links)
print(f"live total: {live_n} links, {live_total} spins")

assert n == 5 and total == 700, "today numbers differ from brief — STOP, report"
assert live_n == 23 and live_total == 3150, "live numbers differ from brief — STOP, report"

os.makedirs(OUT_DIR, exist_ok=True)
os.makedirs(mr.BASE_DIR, exist_ok=True)
if not os.path.exists(mr.BG_PNG):
    mr.make_bg(mr.BG_PNG)
    print(f"background: generated {mr.BG_PNG}")
else:
    print(f"background: cached {mr.BG_PNG}")

# Segments: (main, main_color, sub, t0, t1) — 2.5s each, 25s total
segments = [
    (f"{total} FREE SPINS", "#FFD34D", "TODAY — 5 NEW LINKS"),
    ("23 LINKS LIVE", "#FFD34D", "3,150 SPINS TOTAL"),
]
for r in all_today:
    segments.append((f"{r['amount']} FREE SPINS", "#FFD34D", f"via {r['channel']}"))
segments += [
    ("LINKS EXPIRE IN ~3 DAYS", "#FFD34D", "claim fast, don't wait"),
    ("OFFICIAL LINKS ONLY", "#FFD34D", "no login — no codes"),
    ("LINK IN DESCRIPTION", "#FFD34D", mr.SITE_HOST),
]

filters = []
t = 0.0
for main, color, sub in segments:
    filters.append(mr.draw(main, color, mr.fontsize_for(main, 96), -140, t, t + SEG))
    filters.append(mr.draw(sub, "white", mr.fontsize_sub(sub), 10, t, t + SEG))
    t += SEG
total_dur = t
print(f"segments: {len(segments)}, duration: {total_dur:.1f}s")

frames = int(total_dur * 30)
vf = (f"zoompan=z='min(zoom+0.0006,1.10)':x='iw/2-(iw/zoom/2)':"
      f"y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30," + ",".join(filters))
out_mp4 = os.path.join(OUT_DIR, "reel.mp4")
cmd = ["ffmpeg", "-y", "-i", mr.BG_PNG,
       "-f", "lavfi", "-t", str(total_dur),
       "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
       "-vf", vf,
       "-map", "0:v", "-map", "1:a",
       "-t", str(total_dur),
       "-c:v", "libx264", "-preset", "medium", "-crf", "20",
       "-pix_fmt", "yuv420p", "-c:a", "aac",
       "-movflags", "+faststart", out_mp4]
r = subprocess.run(cmd, capture_output=True, text=True)
if r.returncode != 0:
    print("ERROR: ffmpeg failed\n" + r.stderr[-2000:], file=sys.stderr)
    sys.exit(1)

caption = (f"\U0001f381 {total} FREE SPINS today — official links only. "
           f"Claim here: https://coinmasterfreespinsdaily.com "
           f"#CoinMaster #FreeSpins #CoinMasterFreeSpins")
with open(os.path.join(OUT_DIR, "caption.txt"), "w") as f:
    f.write(caption)

# Safety checks: no direct spin link, no forbidden words, no comment file
assert "rewards.coinmaster.com" not in caption
for bad in ("tracker", "corroborated"):
    assert bad not in caption.lower()
assert not os.path.exists(os.path.join(OUT_DIR, "comment.txt")), "comment.txt must NOT exist"

print(f"OK: reel built -> {out_mp4} ({total_dur:.1f}s)")
print(f"caption: {caption}")
