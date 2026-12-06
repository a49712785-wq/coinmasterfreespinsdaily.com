#!/usr/bin/env python3
"""
make_reel.py — builds the daily Facebook reel / YouTube Short for
Coin Master Free Spins Daily (coinmasterfreespinsdaily.com).

Port of Match Masters' scripts/make_reel.py, rebranded Purple & Gold
(owner pick 2026-11-30). Reads data/links.json, renders a 1080x1920
vertical video with Purple & Gold overlays, and writes the pack texts.

Usage:
  TZ=Asia/Karachi python3 scripts/make_reel.py            # today's drops (PKT)
  TZ=Asia/Karachi python3 scripts/make_reel.py --test     # synthetic test reel
  python3 scripts/make_reel.py --data /tmp/links.json --out-root /tmp/packs

Output: brand/reels/daily/YYYY-MM-DD/{reel.mp4, caption.txt,
youtube.txt} — NO comment.txt is ever written (owner rule Dec 5 2026:
site link ONLY in the description, no coin links anywhere, no first
comment at all).

Rules (standing — do not weaken):
- BREAKING-ONLY: a reel exists ONLY for genuine new drops TODAY (PKT). Links
  are taken ONLY from days with drop_date == today. 0 today drops ->
  "SKIP: no new drops today — no reel", exit 0.
- DAY TOTAL, not run count (MM Nov 16-17 lesson): the hook and the Short title
  use the FULL day total — all of today's live drops (count + summed spins) —
  never the count this run happened to find. A later run rebuilds with the
  full day total.
- Cap 4 link cards in the video (MM rule). If today dropped more than 4, the
  video shows the LATEST 4 + a "+N MORE ON THE SITE" segment; the first
  site carries the full list (the claim path must be complete).
- Dates anchored to Asia/Karachi ALWAYS (MM lesson: the VM system date is UTC;
  a bare date.today() puts overnight runs in the wrong folder).
  TZ=Asia/Karachi on the command line is belt-and-braces; the script itself
  uses ZoneInfo("Asia/Karachi").
- No comment.txt ever exists: verify_pack asserts it is absent (a stale one
  left in the output dir is deleted on every build). Fix the DATA, not the
  txt files, and re-check the caption after every regeneration.
- Video: 1080x1920, Purple & Gold. No base gameplay video exists for CM, so
  the background is generated in-script with PIL (purple gradient + gold
  coins, cached at brand/reel-base/cm-bg.png) and given slow-zoom motion via
  ffmpeg zoompan. Text overlays via drawtext (Noto Sans Bold). Plain ASCII
  only in video text (the drawtext font has no emoji glyphs); emoji live
  only in the txt files.
- Audio: a silent AAC track (the PNG input has no audio stream).
- Content policy (owner rule Dec 5 2026 — CM Facebook is site-link-only):
  caption = one hook line + site link + 3 hashtags, NOTHING else; NO first
  comment is ever posted and NO direct spin link appears anywhere (caption,
  video, or youtube.txt); the video end frame says "LINK IN DESCRIPTION".
  youtube.txt: FIRST LINE = Short title ending with #shorts, rest = the
  description verbatim (site link only, NEVER direct spin links). Honesty:
  "checked daily", never "verified working in-game". Public tag is exactly
  "official gift link" — the words "tracker"/"corroborated" NEVER appear in
  any public field.
"""
import argparse
import datetime
import json
import math
import os
import random
import re
import subprocess
import sys
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFilter, ImageFont

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LINKS_JSON = os.path.join(REPO, "data", "links.json")
BASE_DIR = os.path.join(REPO, "brand", "reel-base")
BG_PNG = os.path.join(BASE_DIR, "cm-bg.png")
OUT_ROOT = os.path.join(REPO, "brand", "reels", "daily")
FONT = "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"
SITE_URL = "https://coinmasterfreespinsdaily.com/"
SITE_HOST = "coinmasterfreespinsdaily.com"
SEG = 2.5          # seconds per text segment
MAX_CARDS = 4
PKT = ZoneInfo("Asia/Karachi")
EXPIRY_DAYS = 3    # mirror scripts/build.py


def esc(t: str) -> str:
    """Escape drawtext special characters. NOTE: an ASCII apostrophe BREAKS
    ffmpeg's filtergraph quoting (the overflow test 2026-11-30 failed with
    "No such filter: '12.5'" because "today's" in a sub-line unbalanced the
    quotes and the parser then split on the comma inside
    enable='between(t,12.5,15.0)'). Replace ' with the typographic ’
    (U+2019, in the font, renders identically) instead of backslash-escaping
    it — MM's esc() has the same flaw but MM's video texts never contain one."""
    return (t.replace("\\", "\\\\")
             .replace("'", "\u2019")
             .replace(":", "\\:"))


def fontsize_for(text: str, base: int = 96) -> int:
    n = len(text)
    if n <= 14:
        return base
    if n <= 20:
        return 76
    if n <= 28:
        return 60
    return 48


def fontsize_sub(text: str, base: int = 52) -> int:
    """Smaller shrink ladder for sub-lines: the hook sub can be ~45 chars,
    which overflows 1080px at 52px (caught on the test render 2026-11-30)."""
    n = len(text)
    if n <= 20:
        return base
    if n <= 28:
        return 44
    if n <= 38:
        return 36
    return 32


def amt(l) -> int:
    """Amount as int — mirror build.py's amt()."""
    a = l.get("amount", 0)
    if isinstance(a, int):
        return a
    m = re.search(r"\d+", str(a))
    return int(m.group()) if m else 0


def is_live(link, today) -> bool:
    """Mirror build.py: live while today <= drop_date + 3 days."""
    try:
        drop = datetime.datetime.strptime(link.get("drop_date", ""),
                                          "%Y-%m-%d").date()
        return today <= drop + datetime.timedelta(days=EXPIRY_DAYS)
    except ValueError:
        return False


def today_drops(data, today_str, today):
    """All live links dropped today (PKT), latest first, deduped by URL."""
    out = []
    for day in data.get("days", []):
        if day.get("date", "") != today_str:
            continue
        for l in reversed(day.get("links", [])):
            if l.get("last_status") == "ok" and is_live(l, today):
                url = (l.get("url") or "").strip()
                if url and not any(x["url"] == url for x in out):
                    out.append({
                        "amount": amt(l),
                        "channel": (l.get("channel") or "Official").strip(),
                        "url": url,
                    })
    return out


# ---------------------------------------------------------------- background
def _lerp(c1, c2, t):
    return tuple(round(a + (b - a) * t) for a, b in zip(c1, c2))


def _star(cx, cy, r_out, r_in, points=5):
    pts = []
    for i in range(points * 2):
        r = r_out if i % 2 == 0 else r_in
        a = math.radians(-90 + i * 180 / points)
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def _coin(d, cx, cy, r, alpha=255):
    """Gold coin disc with a star centre."""
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(245, 179, 1, alpha))
    d.ellipse([cx - r * 0.88, cy - r * 0.88, cx + r * 0.88, cy + r * 0.88],
              fill=(217, 119, 6, alpha))
    d.ellipse([cx - r * 0.72, cy - r * 0.72, cx + r * 0.72, cy + r * 0.72],
              fill=(255, 211, 77, alpha))
    d.polygon(_star(cx, cy, r * 0.45, r * 0.19), fill=(180, 83, 9, alpha))


def make_bg(path):
    """Purple & Gold 1080x1920 background (deterministic, seeded)."""
    W, H = 1080, 1920
    top, mid, bot = (46, 16, 101), (76, 29, 149), (109, 40, 217)
    strip = Image.new("RGB", (1, H))
    sp = strip.load()
    for y in range(H):
        t = y / (H - 1)
        sp[0, y] = _lerp(top, mid, t / 0.5) if t < 0.5 else _lerp(mid, bot, (t - 0.5) / 0.5)
    img = strip.resize((W, H)).convert("RGBA")

    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse([140, 180, 940, 900], fill=(124, 58, 237, 70))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(140)))

    # One large faint coin behind the centre (text boxes sit on top of it).
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    _coin(ImageDraw.Draw(layer), 540, 960, 300, alpha=16)
    img.alpha_composite(layer)

    rnd = random.Random(20261130)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    # Small coins: top band, bottom band, side margins (centre kept clear).
    spots = [(140, 300, 90), (930, 260, 70), (1010, 560, 55), (80, 700, 60),
             (960, 1500, 95), (130, 1560, 75), (1010, 1100, 50), (70, 1250, 55)]
    for cx, cy, r in spots:
        _coin(d, cx, cy, r, alpha=235)
    for _ in range(26):  # gold bokeh dust
        x, y = rnd.randint(0, W), rnd.randint(0, H)
        r = rnd.randint(4, 22)
        d.ellipse([x - r, y - r, x + r, y + r],
                  fill=(245, 179, 1, rnd.randint(26, 70)))
    img.alpha_composite(layer)

    d = ImageDraw.Draw(img)
    f_big = ImageFont.truetype(FONT, 48)
    f_med = ImageFont.truetype(FONT, 34)
    f_small = ImageFont.truetype(FONT, 32)
    # Brand texts sit ~120px inside the top/bottom edges: the zoompan crops
    # up to ~87px at max zoom (1.10), and text at the very edge gets clipped
    # (caught on the test render 2026-11-30).
    for text, font, y, fill in (
            ("COIN MASTER", f_big, 120, (255, 255, 255, 255)),
            ("FREE SPINS DAILY", f_med, 178, (245, 179, 1, 255)),
            (SITE_HOST, f_small, 1760, (245, 179, 1, 255))):
        w = d.textbbox((0, 0), text, font=font)[2]
        d.text(((W - w) / 2, y), text, font=font, fill=fill)
    img.convert("RGB").save(path, "PNG")
    return path


# ---------------------------------------------------------------- pack texts
def build_caption(total, n, breaking):
    """Site-link-only caption (owner rule Dec 5 2026): one hook line + the
    site link + 3 hashtags. No per-link lines, no first-comment pointer,
    no direct spin link anywhere."""
    if breaking:
        head = (f"\U0001f195 JUST DROPPED: {total} FREE SPINS "
                f"({n} new link{'s' if n > 1 else ''}) \u2014 official links "
                f"only, claim fast: {SITE_URL}")
    else:
        head = (f"\U0001f381 {total} FREE SPINS today \u2014 official links "
                f"only. Claim here: {SITE_URL}")
    return head + "\n#CoinMaster #FreeSpins #CoinMasterFreeSpins"


# NOTE (Dec 5 2026 owner rule): there is NO first comment on CM
# Facebook — the old comment builder was deleted. No
# comment.txt is ever written.


def build_youtube(total, n, breaking):
    if breaking:
        title = (f"{total} FREE SPINS ({n} NEW LINKS) JUST DROPPED "
                 f"in Coin Master! #shorts")
    else:
        title = (f"{total} FREE SPINS ({n} NEW LINKS) TODAY "
                 f"in Coin Master! #shorts")
    # Caption already carries the site link only — reuse it verbatim.
    return f"{title}\n\n{build_caption(total, n, breaking)}"


def verify_pack(out_dir, total, n):
    """Re-read the pack files and verify them against the CM policy (owner
    rule Dec 5 2026: site link ONLY, no first comment, no direct spin link
    anywhere). Returns a list of problems."""
    problems = []
    try:
        caption = open(os.path.join(out_dir, "caption.txt")).read()
        youtube = open(os.path.join(out_dir, "youtube.txt")).read()
    except OSError as e:
        return [f"cannot read pack files: {e}"]
    if os.path.exists(os.path.join(out_dir, "comment.txt")):
        problems.append("comment.txt exists (no first comment on CM Facebook)")
    if SITE_URL.rstrip("/") not in caption:
        problems.append("caption has no site URL")
    if caption.count("http") != 1:
        problems.append("caption must contain exactly one link (the site link)")
    if "rewards.coinmaster.com" in caption:
        problems.append("caption carries a direct spin link (site link only)")
    if "rewards.coinmaster.com" in youtube:
        problems.append("youtube.txt carries a direct spin link (site link only)")
    if youtube.count("http") != 1:
        problems.append("youtube.txt must contain exactly one link (the site link)")
    first = youtube.splitlines()[0] if youtube.splitlines() else ""
    if not first.endswith("#shorts"):
        problems.append("youtube.txt first line does not end with #shorts")
    if str(total) not in first:
        problems.append("youtube.txt title lacks the day-total spins")
    for bad in ("tracker", "corroborated"):
        for name, text in (("caption", caption), ("youtube", youtube)):
            if bad in text.lower():
                problems.append(f"{name}.txt contains forbidden word '{bad}'")
    return problems


# ---------------------------------------------------------------- video
def draw(text, color, size, y_off, t0, t1):
    y = f"(h-text_h)/2{'+' if y_off >= 0 else ''}{y_off}" if y_off else "(h-text_h)/2"
    box = "box=1:boxcolor=black@0.55:boxborderw=24"
    return (f"drawtext=fontfile={FONT}:text='{esc(text)}':fontcolor={color}:"
            f"fontsize={size}:x=(w-text_w)/2:y={y}:{box}:"
            f"enable='gte(t,{t0})*lt(t,{t1})'")


def main():
    ap = argparse.ArgumentParser(description="Build the Coin Master daily reel pack")
    ap.add_argument("--data", default=LINKS_JSON)
    ap.add_argument("--out-root", default=OUT_ROOT)
    ap.add_argument("--test", action="store_true",
                    help="synthetic test reel (fake TEST codes) -> /tmp/cm-reel-test")
    ap.add_argument("--rebuild-bg", action="store_true")
    args = ap.parse_args()

    now = datetime.datetime.now(PKT)
    today = now.date()
    today_str = today.isoformat()
    breaking = now.hour >= 12  # wording only; reel is today-only in both modes

    if args.test:
        test_root = "/tmp/cm-reel-test"
        args.out_root = test_root
        data = {"days": [{"date": today_str, "links": [
            {"amount": 100, "channel": "Facebook",
             "url": "https://rewards.coinmaster.com/rewards/playonmobile.png?deep_link_value=coinmaster%3A%2F%2F&af_xp=social&c=pe_TESTAAAA_20261130&af_ad=coinmasterfreespinsdaily.com&af_force_deeplink=true&af_adset=TEST&deep_link_sub1=promotions&af_dp=coinmaster%3A%2F%2Fpromotions&pid=Reward%20link",
             "last_status": "ok", "drop_date": today_str,
             "posted_at": today_str + "T08:00", "checked_at": today_str + "T08:05"},
            {"amount": 300, "channel": "Chat",
             "url": "https://rewards.coinmaster.com/rewards/playonmobile.png?deep_link_value=coinmaster%3A%2F%2F&af_xp=social&c=pe_TESTBBBB_20261130&af_ad=coinmasterfreespinsdaily.com&af_force_deeplink=true&af_adset=TEST&deep_link_sub1=promotions&af_dp=coinmaster%3A%2F%2Fpromotions&pid=Reward%20link",
             "last_status": "ok", "drop_date": today_str,
             "posted_at": today_str + "T09:30", "checked_at": today_str + "T09:35"},
        ]}]}
    else:
        with open(args.data) as f:
            data = json.load(f)

    all_today = today_drops(data, today_str, today)
    if not all_today:
        print("SKIP: no new drops today — no reel")
        return 0
    n = len(all_today)
    total = sum(r["amount"] for r in all_today)
    shown = all_today[:MAX_CARDS]
    overflow = n - len(shown)

    out_dir = os.path.join(args.out_root, today_str)
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(BASE_DIR, exist_ok=True)
    if args.rebuild_bg or not os.path.exists(BG_PNG):
        make_bg(BG_PNG)
        print(f"background: generated {BG_PNG}")
    else:
        print(f"background: cached {BG_PNG}")

    # ---- video segments (2.5s each) ----
    filters = []
    t = 0.0
    if args.test:
        filters.append(draw("TEST REEL", "white", 96, -140, t, t + SEG))
        filters.append(draw("DO NOT PUBLISH", "#F5B301", 56, 10, t, t + SEG))
        t += SEG
    hook_main = f"{total} FREE SPINS"
    if breaking:
        subs = [f"JUST DROPPED \u2014 {n} new link{'s' if n > 1 else ''}, claim FAST",
                f"fresh drop \u2014 {n} new link{'s' if n > 1 else ''}, be quick!"]
    else:
        subs = [f"{n} new link{'s' if n > 1 else ''} today \u2014 claim before they expire",
                "fresh links \u2014 no catch, just tap & claim"]
    hook_sub = subs[today.timetuple().tm_yday % len(subs)]
    filters.append(draw(hook_main, "#FFD34D", fontsize_for(hook_main, 96), -140, t, t + SEG))
    filters.append(draw(hook_sub, "white", fontsize_sub(hook_sub), 10, t, t + SEG))
    t += SEG
    for r in shown:
        filters.append(draw(f"{r['amount']} FREE SPINS", "#FFD34D",
                            fontsize_for(f"{r['amount']} FREE SPINS"), -100, t, t + SEG))
        filters.append(draw(f"via {r['channel']}", "white", fontsize_sub(f"via {r['channel']}"), 60, t, t + SEG))
        t += SEG
    if overflow:
        filters.append(draw(f"+{overflow} MORE ON THE SITE", "#FFD34D",
                            fontsize_for(f"+{overflow} MORE ON THE SITE"), -100, t, t + SEG))
        filters.append(draw("all of today's links", "white", fontsize_sub("all of today's links"), 60, t, t + SEG))
        t += SEG
    filters.append(draw("LINK IN DESCRIPTION", "#FFD34D",
                        fontsize_for("LINK IN DESCRIPTION", 88), -140, t, t + SEG))
    filters.append(draw(SITE_HOST, "white", fontsize_sub(SITE_HOST), 10, t, t + SEG))
    t += SEG

    total_dur = t
    vf = ("zoompan=z='min(zoom+0.0006,1.10)':x='iw/2-(iw/zoom/2)':"
          "y='ih/2-(ih/zoom/2)':d=660:s=1080x1920:fps=30," + ",".join(filters))
    out_mp4 = os.path.join(out_dir, "reel.mp4")
    cmd = ["ffmpeg", "-y", "-i", BG_PNG,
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
        return 1

    caption = build_caption(total, n, breaking)
    youtube = build_youtube(total, n, breaking)
    if args.test:
        marker = "--- TEST PACK \u2014 DO NOT PUBLISH (synthetic data) ---"
        caption += "\n\n" + marker
        youtube += "\n\n" + marker
    with open(os.path.join(out_dir, "caption.txt"), "w") as f:
        f.write(caption)
    with open(os.path.join(out_dir, "youtube.txt"), "w") as f:
        f.write(youtube)
    # No comment.txt on CM Facebook — delete a stale one if present.
    stale = os.path.join(out_dir, "comment.txt")
    if os.path.exists(stale):
        os.remove(stale)

    problems = verify_pack(out_dir, total, n)
    if problems:
        print("ERROR: pack verification failed:", file=sys.stderr)
        for p in problems:
            print("  - " + p, file=sys.stderr)
        return 1

    print(f"OK: reel built -> {out_mp4} ({n} today, {total} spins, "
          f"{len(shown)} cards, {total_dur:.1f}s)")
    print(f"day total: {n} link{'s' if n != 1 else ''}, {total} spins "
          f"({'breaking' if breaking else 'morning'} mode)")
    print("pack verified: caption/youtube.txt re-read and checked")
    return 0


if __name__ == "__main__":
    sys.exit(main())
