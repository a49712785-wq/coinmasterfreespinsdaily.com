#!/usr/bin/env python3
"""Daily links PDF for coinmasterfreespinsdaily.com (owner experiment, Dec 18 2026).

Called from build.py on every build with build.py's own live list, so the
PDF always matches the homepage exactly (same data, same expiry rule).
Writes the fixed URL file coin-master-free-spins-links.pdf at repo root;
only the content is replaced, the name never changes. Design matches the
owner-approved reference PDF (Dec 17, 2026).

reportlab lives in ~/workspace/pylibs (installed Dec 18, 2026). If the
import ever fails, build.py logs and skips the PDF — the homepage build
must never break because of this file. Reinstall with:
  pip install --break-system-packages --target ~/workspace/pylibs reportlab
"""
import sys
from datetime import timedelta
from pathlib import Path

for _p in (Path.home() / "workspace/pylibs", Path("/tmp/pylibs")):
    if _p.is_dir() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from reportlab.lib.colors import HexColor, white
from reportlab.pdfgen import canvas

SITE_UTM = ("https://coinmasterfreespinsdaily.com/"
            "?utm_source=pdf&utm_medium=download&utm_campaign=daily_links")

PAGE_W, PAGE_H = 420, 820
MARGIN = 18
SLIM_HEADER_H = 34
FOOTER_Y = 22

PURPLE_BG = HexColor("#2E1065")
PURPLE = HexColor("#5B21B6")
GOLD = HexColor("#F5B301")
GREEN = HexColor("#22A355")
RED = HexColor("#DC2626")
MUTED = HexColor("#6B7280")
CARD_BG = HexColor("#F1EBFD")
LILAC = HexColor("#C4B5FD")


def _fmt(d):
    return d.strftime("%b %-d")


def _footer(c):
    c.setFillColor(MUTED)
    c.setFont("Helvetica", 7.5)
    c.drawCentredString(PAGE_W / 2, FOOTER_Y,
                        "Fan made list. Not affiliated with or endorsed by Moon Active, the maker of Coin Master.")


def _slim_header(c, today):
    c.setFillColor(PURPLE_BG)
    c.rect(0, PAGE_H - SLIM_HEADER_H, PAGE_W, SLIM_HEADER_H, stroke=0, fill=1)
    c.setFillColor(white)
    c.setFont("Helvetica-Bold", 10.5)
    c.drawCentredString(PAGE_W / 2, PAGE_H - 22,
                        f"Coin Master free spins links, checked {today.strftime('%B %-d, %Y')}")
    c.linkURL(SITE_UTM, (0, PAGE_H - SLIM_HEADER_H, PAGE_W, PAGE_H), relative=0)


def _hero(c, today, total_links, total_spins):
    h = 148
    c.setFillColor(PURPLE_BG)
    c.rect(0, PAGE_H - h, PAGE_W, h, stroke=0, fill=1)
    cx = PAGE_W / 2
    c.setFillColor(GOLD)
    c.setFont("Helvetica-Bold", 20)
    c.drawCentredString(cx, PAGE_H - 36, "Coin Master Free Spins Links")
    c.setFillColor(white)
    c.setFont("Helvetica-Bold", 13)
    c.drawCentredString(cx, PAGE_H - 58, f"Links checked: {today.strftime('%B %-d, %Y')}")
    c.setFont("Helvetica", 10.5)
    c.drawCentredString(cx, PAGE_H - 76,
                        f"{total_links} live links worth {total_spins:,} spins. Expired links removed.")
    c.setFillColor(LILAC)
    c.setFont("Helvetica", 9.5)
    c.drawCentredString(cx, PAGE_H - 95, "Open this file on the phone with Coin Master installed,")
    c.drawCentredString(cx, PAGE_H - 108, "then tap each card. Collect the oldest ones first.")
    c.setFillColor(white)
    c.setFont("Helvetica", 9.5)
    c.drawCentredString(cx, PAGE_H - 128, "This file is updated every day with new links.")
    c.linkURL(SITE_UTM, (0, PAGE_H - h, PAGE_W, PAGE_H), relative=0)
    return PAGE_H - h - 14


def _gold_cta(c, y):
    h = 58
    c.setFillColor(GOLD)
    c.roundRect(MARGIN, y - h, PAGE_W - 2 * MARGIN, h, 14, stroke=0, fill=1)
    c.setFillColor(PURPLE_BG)
    c.setFont("Helvetica-Bold", 14)
    c.drawCentredString(PAGE_W / 2, y - 25, "Get today's newest links on our site")
    c.setFont("Helvetica", 9)
    c.drawCentredString(PAGE_W / 2, y - 41,
                        "Link not working? This file may be old. Tap here for the live list.")
    c.linkURL(SITE_UTM, (MARGIN, y - h, PAGE_W - MARGIN, y), relative=0)
    return y - h - 10


def _card(c, y, link, is_today, amt, expiry_date, parse_dt):
    h = 56
    x0, x1 = MARGIN, PAGE_W - MARGIN
    c.setFillColor(CARD_BG)
    c.roundRect(x0, y - h, x1 - x0, h, 12, stroke=0, fill=1)
    c.setFillColor(PURPLE)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(x0 + 14, y - 24, f"{amt(link)} Free Spins")
    added = parse_dt(link.get("added_at", ""))
    added_s = _fmt(added.date()) if added else _fmt(expiry_date(link["drop_date"]) - timedelta(days=3))
    meta = (f"Added {added_s} | via {link.get('channel', 'Official')} "
            f"| expires ~{_fmt(expiry_date(link['drop_date']))}")
    c.setFont("Helvetica", 8.5)
    x = x0 + 14
    if is_today:
        c.setFillColor(GREEN)
        c.setFont("Helvetica-Bold", 8.5)
        c.drawString(x, y - 42, "NEW today")
        x += c.stringWidth("NEW today  ", "Helvetica-Bold", 8.5)
        c.setFont("Helvetica", 8.5)
    c.setFillColor(MUTED)
    c.drawString(x, y - 42, meta)
    pw, ph = 92, 26
    px, py = x1 - pw - 10, y - 41
    c.setFillColor(GREEN)
    c.roundRect(px, py, pw, ph, 13, stroke=0, fill=1)
    c.setFillColor(white)
    c.setFont("Helvetica-Bold", 11)
    c.drawCentredString(px + pw / 2, py + 9, "Collect")
    c.linkURL(f"https://coinmasterfreespinsdaily.com/go/{link['code']}/", (x0, y - h, x1, y), relative=0)
    return y - h - 7


def _group_head(c, y, drop, today):
    c.setFillColor(PURPLE_BG)
    c.setFont("Helvetica-Bold", 13)
    label = (f"Today's drops ({_fmt(drop)})" if drop == today
             else f"Still active from {_fmt(drop)}")
    c.drawString(MARGIN, y - 14, label)
    if drop + timedelta(days=3) == today:
        c.setFillColor(RED)
        c.setFont("Helvetica-Bold", 9.5)
        c.drawRightString(PAGE_W - MARGIN, y - 14, "Expire today, collect now")
    return y - 24


def generate(live, today, amt, expiry_date, parse_dt, root):
    """Build the PDF from build.py's live list. Returns the output path."""
    out = Path(root) / "coin-master-free-spins-links.pdf"
    total_links = len(live)
    total_spins = sum(amt(l) for l in live)

    groups = {}
    for l in live:
        groups.setdefault(l["drop_date"], []).append(l)

    c = canvas.Canvas(str(out), pagesize=(PAGE_W, PAGE_H))
    c.setTitle(f"Coin Master Free Spins Links ({today.strftime('%B %-d, %Y')})")
    c.setAuthor("coinmasterfreespinsdaily.com")
    c.setSubject("Daily checked Coin Master free spins and coins links")

    _footer(c)
    y = _hero(c, today, total_links, total_spins)

    card_count = 0
    for dstr in sorted(groups, reverse=True):
        from datetime import datetime
        drop = datetime.strptime(dstr, "%Y-%m-%d").date()
        if y < FOOTER_Y + 170:  # keep group header with at least 2 cards
            c.showPage(); _slim_header(c, today); _footer(c)
            y = PAGE_H - SLIM_HEADER_H - 14
        y = _group_head(c, y, drop, today)
        for link in groups[dstr]:
            if y < FOOTER_Y + 68:
                c.showPage(); _slim_header(c, today); _footer(c)
                y = PAGE_H - SLIM_HEADER_H - 14
            y = _card(c, y, link, drop == today, amt, expiry_date, parse_dt)
            card_count += 1
            if card_count == 3:
                if y < FOOTER_Y + 74:
                    c.showPage(); _slim_header(c, today); _footer(c)
                    y = PAGE_H - SLIM_HEADER_H - 14
                y = _gold_cta(c, y)

    if y < FOOTER_Y + 96:
        c.showPage(); _slim_header(c, today); _footer(c)
        y = PAGE_H - SLIM_HEADER_H - 14
    y = _gold_cta(c, y)
    c.setFillColor(MUTED)
    c.setFont("Helvetica", 9)
    c.drawCentredString(PAGE_W / 2, y - 8, "Saved this file days ago? Links last about 3 days.")
    c.drawCentredString(PAGE_W / 2, y - 21,
                        "Download it again or open coinmasterfreespinsdaily.com for fresh links.")
    c.showPage()
    c.save()
    return out
