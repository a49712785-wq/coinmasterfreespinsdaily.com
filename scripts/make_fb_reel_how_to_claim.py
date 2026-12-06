#!/usr/bin/env python3
"""Build the Coin Master Facebook 'How to Claim' reel (Sun Dec 6, 2026).

Pulled forward from the Mon Dec 8 slot on the owner's word (he picked
Format 2 — How to Claim, 3 steps — in chat Dec 6). VIDEO BUILD ONLY:
no upload, no post, no browser.

Compliant with the Dec 5 owner rules: site link ONLY in the description,
NO first comment (no comment.txt), end frame says LINK IN DESCRIPTION.
Reuses make_reel.py's background + draw helpers only (same technique as
the Dec 5 launch reel, scripts/make_fb_reel.py).

Segments (30s total, 1080x1920, H.264+AAC, yuv420p, faststart, 30fps):
  0-3s   hook:  "Is Coin Master / free spins REAL?" (gold, biggest)
  3-11s  "1 — Tap the link" / "official Moon Active link"
  11-19s "2 — Game opens" / "no login, no code to type"
  19-26s "3 — Spins added!" / "claim before ~3 days — links expire"
  26-30s "LINK IN DESCRIPTION" / "coinmasterfreespinsdaily.com" (hold 4s)

NOTE (2026-12-06): the check mark U+2713 is NOT in NotoSans-Bold.ttf
(fontTools cmap check — MISSING), so step 3 uses "!" not "✓".
Em dash, ’, ~ and ! are all present in the font.
"""
import datetime
import os
import subprocess
import sys
from zoneinfo import ZoneInfo

sys.path.insert(0, "/home/hatch/workspace/coinmasterfreespinsdaily.com/scripts")
import make_reel as mr

PKT = ZoneInfo("Asia/Karachi")
REPO = "/home/hatch/workspace/coinmasterfreespinsdaily.com"
OUT_DIR = os.path.join(REPO, "brand", "reels", "daily", "2026-12-06")

today = datetime.datetime.now(PKT).date()
today_str = today.isoformat()
assert today_str == "2026-12-06", f"unexpected date {today_str}"

os.makedirs(OUT_DIR, exist_ok=True)
os.makedirs(mr.BASE_DIR, exist_ok=True)
if not os.path.exists(mr.BG_PNG):
    mr.make_bg(mr.BG_PNG)
    print(f"background: generated {mr.BG_PNG}")
else:
    print(f"background: cached {mr.BG_PNG}")

# Segments: (main, color, size, y_off, sub, sub_size, sub_y_off, t0, t1)
# Hook is two lines at 96px so it reads as the BIGGEST frame; the single-line
# form at 60px would be smaller than the step frames.
HOOK_LINES = [("Is Coin Master", 96, -160), ("free spins REAL?", 96, -20)]
segments = [
    ("1 \u2014 Tap the link", "#FFD34D", mr.fontsize_for("1 \u2014 Tap the link"),
     -140, "official Moon Active link",
     mr.fontsize_sub("official Moon Active link"), 10, 3.0, 11.0),
    ("2 \u2014 Game opens", "#FFD34D", mr.fontsize_for("2 \u2014 Game opens"),
     -140, "no login, no code to type",
     mr.fontsize_sub("no login, no code to type"), 10, 11.0, 19.0),
    ("3 \u2014 Spins added!", "#FFD34D", mr.fontsize_for("3 \u2014 Spins added!"),
     -140, "claim before ~3 days \u2014 links expire",
     mr.fontsize_sub("claim before ~3 days \u2014 links expire"), 10, 19.0, 26.0),
    ("LINK IN DESCRIPTION", "#FFD34D", mr.fontsize_for("LINK IN DESCRIPTION"),
     -140, mr.SITE_HOST,
     mr.fontsize_sub(mr.SITE_HOST), 10, 26.0, 30.0),
]

filters = []
for line, size, y_off in HOOK_LINES:
    filters.append(mr.draw(line, "#FFD34D", size, y_off, 0.0, 3.0))
for main, color, size, y_off, sub, sub_size, sub_y, t0, t1 in segments:
    filters.append(mr.draw(main, color, size, y_off, t0, t1))
    filters.append(mr.draw(sub, "white", sub_size, sub_y, t0, t1))
total_dur = 30.0
print(f"segments: hook (2 lines) + {len(segments)}, duration: {total_dur:.1f}s")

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

caption = (
    "Is Coin Master free spins real? Yes \u2014 if it's an official link. "
    "Tap it, the game opens, spins added. No login, no code to type. "
    "Claim here: https://coinmasterfreespinsdaily.com\n"
    "#CoinMaster #FreeSpins #CoinMasterFreeSpins"
)
with open(os.path.join(OUT_DIR, "caption.txt"), "w") as f:
    f.write(caption)

# Safety checks: exactly one link (the site link), no coin links,
# no forbidden words, no comment file, no fake/scam wording on screen.
assert caption.count("https://") == 1, "caption must contain exactly one link"
assert "https://coinmasterfreespinsdaily.com" in caption
assert "rewards.coinmaster.com" not in caption
for bad in ("tracker", "corroborated", "unlimited", "generator", "hack"):
    assert bad not in caption.lower(), f"caption contains forbidden word '{bad}'"
on_screen = [line for line, _, _ in HOOK_LINES]
on_screen += [s[0] for s in segments] + [s[4] for s in segments]
for text in on_screen:
    assert "http" not in text and "rewards.coinmaster.com" not in text
    for bad in ("tracker", "corroborated", "unlimited", "generator", "hack"):
        assert bad not in text.lower(), f"on-screen text contains '{bad}': {text}"
assert not os.path.exists(os.path.join(OUT_DIR, "comment.txt")), \
    "comment.txt must NOT exist"

print(f"OK: reel built -> {out_mp4} ({total_dur:.1f}s)")
print(f"caption: {caption!r}")
