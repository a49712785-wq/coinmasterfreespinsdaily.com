#!/usr/bin/env python3
"""Build the Coin Master Facebook 'Myth-buster' reel (Format 3).

Sun Dec 20, 2026 slot per reel plan v2 calendar: Myth-buster #2,
"No 100K spins codes exist". Adapted from the Dec 14 prep builder
(~/workspace/proactivity/myth-buster-prep/make_fb_reel_myth_buster.py,
Myth-buster #1 generators topic, test-rendered but never delivered).

Reads data/links.json AT BUILD TIME and uses the live board total
(live links + live spins, UTC day logic, mirroring build.py expiry),
so the pack must be rendered on the posting day — never reuse an
older render's numbers. Reel number == caption number == board total.

Verified facts used (live site FAQ + Dec 11 research):
- Coin Master has no typed-code box; rewards come via tap-to-claim
  official links. Any "100K spins code" listing is not real.
- Biggest verified single official link = 500 spins.

Rules carried from reel plan v2 (owner, Dec 7, 2026):
- Real verified numbers in the reel AND the caption.
- Spins, never coins. Site link ONLY in the caption; no first comment.
- Audio mandatory: TTS voiceover muxed over the silent track, then
  verified (audio stream + volumedetect mean above -60 dB).
- Plain ASCII in video text (drawtext font has no emoji glyphs).
- "tracker"/"corroborated" never appear in any public field.
  Honesty: "checked today", never "verified working in-game".

Usage:
  python3 scripts/make_fb_reel_myth_buster.py [--out-dir DIR]
Default out: brand/reels/daily/<UTC date>/myth-buster/
"""
import argparse
import datetime
import json
import os
import subprocess
import sys

sys.path.insert(0, "/home/hatch/workspace/coinmasterfreespinsdaily.com/scripts")
import make_reel as mr

REPO = "/home/hatch/workspace/coinmasterfreespinsdaily.com"
TTS = "/opt/hatch/bin/tts"
BIGGEST_REAL_LINK = 500  # verified Dec 11, 2026 research; update only on evidence


def live_board(data, today):
    """Live links + spins across all buckets (mirror build.py expiry)."""
    n, total, seen = 0, 0, set()
    for day in data.get("days", []):
        for l in day.get("links", []):
            if l.get("last_status") != "ok" or not mr.is_live(l, today):
                continue
            url = (l.get("url") or "").strip()
            if not url or url in seen:
                continue
            seen.add(url)
            n += 1
            total += mr.amt(l)
    return n, total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=None)
    args = ap.parse_args()

    today = datetime.datetime.now(datetime.timezone.utc).date()
    data = json.load(open(os.path.join(REPO, "data", "links.json")))
    n, total = live_board(data, today)
    if n == 0 or total == 0:
        print("SKIP: board empty — myth-buster needs a real live total")
        return 0
    total_s = f"{total:,}"
    print(f"board: {n} live links / {total_s} spins (UTC {today})")

    out_dir = args.out_dir or os.path.join(
        REPO, "brand", "reels", "daily", today.isoformat(), "myth-buster")
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(mr.BASE_DIR, exist_ok=True)
    if not os.path.exists(mr.BG_PNG):
        mr.make_bg(mr.BG_PNG)

    # Segments (24s): hook myth -> why fake -> real alternative -> live
    # numbers -> CTA. Live total appears at 15s and in the caption.
    hook = [("NO 100K SPIN", 96, -170), ("CODES EXIST", 96, -30)]
    segments = [
        ("No code box in Coin Master", "#FFD34D", -140,
         "spins come from official links", 3.0, 9.0),
        (f"Biggest real link: {BIGGEST_REAL_LINK} spins", "#FFD34D", -140,
         "100K promises are not real", 9.0, 15.0),
        (f"{total_s} FREE SPINS LIVE", "#FFD34D", -140,
         f"{n} official links, checked today", 15.0, 20.0),
        ("LINK IN DESCRIPTION", "#FFD34D", -140,
         mr.SITE_HOST, 20.0, 24.0),
    ]
    filters = [mr.draw(line, "#FFD34D", size, y, 0.0, 3.0)
               for line, size, y in hook]
    for main_t, color, y, sub, t0, t1 in segments:
        filters.append(mr.draw(main_t, color, mr.fontsize_for(main_t), y, t0, t1))
        filters.append(mr.draw(sub, "white", mr.fontsize_sub(sub), 10, t0, t1))
    total_dur = 24.0
    frames = int(total_dur * 30)
    vf = (f"zoompan=z='min(zoom+0.0006,1.10)':x='iw/2-(iw/zoom/2)':"
          f"y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30,"
          + ",".join(filters))

    silent_mp4 = os.path.join(out_dir, "reel.mp4")
    cmd = ["ffmpeg", "-y", "-i", mr.BG_PNG,
           "-f", "lavfi", "-t", str(total_dur),
           "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
           "-vf", vf, "-map", "0:v", "-map", "1:a",
           "-t", str(total_dur), "-c:v", "libx264", "-preset", "medium",
           "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac",
           "-movflags", "+faststart", silent_mp4]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print("ERROR: ffmpeg failed\n" + r.stderr[-2000:], file=sys.stderr)
        return 1

    # Voiceover (mandatory audio rule): same numbers as on screen.
    vo_text = (f"No one hundred thousand spin codes exist in Coin Master. "
               f"There is no code box to type them in. Real spins come "
               f"from official links, and the biggest real link is five "
               f"hundred spins. Right now, {total_s} free spins are live "
               f"across {n} official links, checked today. "
               f"Link in description.")
    vo_mp3 = os.path.join(out_dir, "reel-voiceover.mp3")
    r = subprocess.run([TTS, "--text", vo_text, "--output", vo_mp3],
                       capture_output=True, text=True)
    voiced_mp4 = os.path.join(out_dir, "reel-voiced.mp4")
    if r.returncode == 0 and os.path.exists(vo_mp3):
        # Pad voiceover with silence to the full video length — never
        # -shortest (a short VO would truncate the numbers/CTA frames).
        cmd = ["ffmpeg", "-y", "-i", silent_mp4, "-i", vo_mp3,
               "-map", "0:v", "-map", "1:a", "-c:v", "copy",
               "-af", f"apad=whole_dur={total_dur}",
               "-c:a", "aac", "-t", str(total_dur),
               "-movflags", "+faststart", voiced_mp4]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            print("ERROR: voice mux failed\n" + r.stderr[-1500:], file=sys.stderr)
            return 1
        final_mp4 = voiced_mp4
    else:
        print("WARNING: TTS failed, keeping silent render:\n" + r.stderr[-800:],
              file=sys.stderr)
        final_mp4 = silent_mp4

    # Verify audio: stream exists + mean volume above -60 dB.
    r = subprocess.run(["ffmpeg", "-i", final_mp4, "-af", "volumedetect",
                        "-f", "null", "-"], capture_output=True, text=True)
    mean = None
    for line in r.stderr.splitlines():
        if "mean_volume" in line:
            mean = float(line.split(":")[-1].replace("dB", "").strip())
    print(f"audio mean_volume: {mean} dB")
    if mean is None or mean <= -60:
        print("ERROR: audio verification failed (silent or missing track)",
              file=sys.stderr)
        return 1

    caption = (f"No 100K spin codes exist in Coin Master \u2014 there is no "
               f"code box to type them in. Real spins come from official "
               f"links: {total_s} free spins live now across {n} links, "
               f"checked today. Claim here: {mr.SITE_URL}\n"
               f"#CoinMaster #FreeSpins #CoinMasterFreeSpins")
    with open(os.path.join(out_dir, "caption.txt"), "w") as f:
        f.write(caption + "\n")
    youtube = (f"No 100K Spin Codes Exist in Coin Master \u2014 Here's the "
               f"Real Total #shorts\n\n{caption}\n")
    with open(os.path.join(out_dir, "youtube.txt"), "w") as f:
        f.write(youtube)
    with open(os.path.join(out_dir, "voiceover.txt"), "w") as f:
        f.write(vo_text + "\n")
    stale_comment = os.path.join(out_dir, "comment.txt")
    if os.path.exists(stale_comment):
        os.remove(stale_comment)

    problems = []
    if caption.count("http") != 1:
        problems.append("caption must carry exactly one link (site link)")
    if total_s not in caption:
        problems.append("caption number != board total")
    if "rewards.coinmaster.com" in caption:
        problems.append("caption carries a direct spin link")
    for bad in ("tracker", "corroborated"):
        if bad in caption.lower():
            problems.append(f"caption contains forbidden word '{bad}'")
    if problems:
        print("VERIFY FAILED: " + "; ".join(problems), file=sys.stderr)
        return 1
    print(f"pack ready: {final_mp4}")
    print(f"caption: {caption}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
