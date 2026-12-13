# German homepage renderer (owner spec, Dec 14 2026).
# Renders /de/ from the SAME live data and board computation as the
# English homepage, in the same build run. All fixed text comes from
# scripts/strings/de.json — no machine translation at build time.
# The DE page is fully generated (no anchors): this module owns it.

import json
import re
from datetime import datetime, timedelta
from pathlib import Path

STRINGS = json.loads((Path(__file__).resolve().parent / "strings" / "de.json")
                     .read_text())
SITE = "https://coinmasterfreespinsdaily.com"


def _fmt_num(n):
    """German thousands separator: 3150 -> 3.150"""
    return f"{n:,}".replace(",", ".")


def _fmt_date(d, long=False):
    mon = STRINGS["months_short"][d.month - 1]
    return f"{d.day}. {mon} {d.year}" if long else f"{d.day}. {mon}"


def _fmt_time(dt):
    return dt.strftime("%H:%M Uhr UTC")


def _card_de(l, today, now, amt, parse_dt, iso_z, expiry_date):
    drop = datetime.strptime(l["drop_date"], "%Y-%m-%d").date()
    exp = expiry_date(l["drop_date"])
    checked = parse_dt(l.get("checked_at", ""))
    checked_pill = (f'<span class="pill ok">\u2713 <time datetime="{iso_z(checked)}" '
                    f'data-rel="checked">{STRINGS["checked_word"]} {_fmt_time(checked)}</time></span>'
                    if checked else "")
    url = l["url"].replace("&", "&amp;")
    added = parse_dt(l.get("added_at", ""))
    badge = (f'    <span class="pill newb">\U0001f195 {STRINGS["badge_new"]}, '
             f'<time datetime="{iso_z(added)}" data-rel="added">{_fmt_time(added)}</time> '
             f'hinzugefügt</span>\n'
             if added and timedelta(0) <= now - added <= timedelta(hours=24) else "")
    exp_tag = f'<time datetime="{exp.isoformat()}">{_fmt_date(exp)}</time>'
    return (f'<a class="gift" href="{url}" rel="nofollow noopener" data-code="{l["code"]}">\n'
            f'  <div class="top">\n'
            f'    <span class="coin">\U0001f3a1</span>\n'
            f'    <div><div class="reward">{STRINGS["card_title"]}</div>\n'
            f'    <div class="amt">{STRINGS["amt"].format(x=amt(l))}</div></div>\n'
            f'    <span class="collect">{STRINGS["collect"]}</span>\n'
            f'  </div>\n'
            f'  <div class="meta">\n'
            f'{badge}'
            f'    <span class="pill date">\U0001f4c5 <time datetime="{l["drop_date"]}">{_fmt_date(drop, long=True)}</time></span>\n'
            f'    {checked_pill}\n'
            f'    <span class="pill">{STRINGS["via"].format(channel=STRINGS["channels"].get(l.get("channel", "Official"), l.get("channel", "Official")))}</span>\n'
            f'    <span class="pill">{STRINGS["src"]}</span>\n'
            f'    <span class="pill exp2">\u23f3 {STRINGS["expires"].format(date=exp_tag)}</span>\n'
            f'  </div>\n'
            f'</a>')


def _expired_card_de(l, amt, expiry_date):
    drop = datetime.strptime(l["drop_date"], "%Y-%m-%d").date()
    exp = expiry_date(l["drop_date"])
    return (f'<div class="gift expired">\n'
            f'  <div class="top">\n'
            f'    <span class="coin">\U0001f3a1</span>\n'
            f'    <div><div class="reward">{STRINGS["card_title"]}</div>\n'
            f'    <div class="amt">{STRINGS["amt"].format(x=amt(l))}</div></div>\n'
            f'    <span class="collect expired-tag">{STRINGS["expired_tag"]}</span>\n'
            f'  </div>\n'
            f'  <div class="meta">\n'
            f'    <span class="pill date">\U0001f4c5 <time datetime="{l["drop_date"]}">{_fmt_date(drop, long=True)}</time></span>\n'
            f'    <span class="pill">{STRINGS["via"].format(channel=STRINGS["channels"].get(l.get("channel", "Official"), l.get("channel", "Official")))}</span>\n'
            f'    <span class="pill expired">{STRINGS["expired_tag"]} ~<time datetime="{exp.isoformat()}">{_fmt_date(exp)}</time></span>\n'
            f'  </div>\n'
            f'</div>')


def render_de(live, expired, batch, today, now, updated_dt, ordered,
              amt, parse_dt, iso_z, expiry_date, en_html):
    """Build the full /de/ page. Returns the HTML string."""
    S = STRINGS
    n_live = len(live)
    total = sum(amt(l) for l in live)
    batch_str = batch.strftime("%Y-%m-%d")
    batch_links = [l for l in live if l.get("drop_date") == batch_str]
    bn, bs = len(batch_links), sum(amt(l) for l in batch_links)
    batch_is_today = batch == today

    # Reuse the English page's CSS so both pages share one design.
    # Join ALL style blocks: the head block plus later overrides (the
    # trustbar override and claimed-marks styles live outside it).
    style = "\n".join(re.findall(r"<style>(.*?)</style>", en_html, re.S))
    style += ("\n.langswitch{text-align:right;font-size:.85rem;margin:0 4px 8px}"
              ".langswitch a{color:var(--mut)}")
    # Reuse GA + AdSense snippets from the English head verbatim.
    ga = re.search(r"<!-- Google tag.*?gtag\('config'[^<]*</script>", en_html, re.S)
    ads = re.search(r'<script async src="https://pagead2[^>]*></script>', en_html)
    head_scripts = (ga.group(0) if ga else "") + ("\n" + ads.group(0) if ads else "")

    title = S["title_template"].format(date=_fmt_date(batch))
    if n_live == 0:
        intro1 = S["intro_empty"]
    elif batch_is_today:
        intro1 = S["intro_today"].format(date=_fmt_date(batch), n=bn, s=_fmt_num(bs),
                                         L=n_live, S=_fmt_num(total))
    else:
        intro1 = S["intro_latest"].format(date=_fmt_date(batch), n=bn, s=_fmt_num(bs),
                                          L=n_live, S=_fmt_num(total))

    # Link groups, newest batch first.
    by_date = {}
    for l in live:
        by_date.setdefault(l["drop_date"], []).append(l)
    groups_html = ""
    for dstr in sorted(by_date, reverse=True):
        d = datetime.strptime(dstr, "%Y-%m-%d").date()
        if d == batch and batch_is_today:
            head = "\U0001f195 " + S["group_today"].format(date=_fmt_date(d))
        elif d == batch:
            head = "\U0001f195 " + S["group_latest"].format(date=_fmt_date(d))
        else:
            head = S["group_still"].format(date=_fmt_date(d))
        cards = "\n".join(_card_de(l, today, now, amt, parse_dt, iso_z, expiry_date)
                          for l in by_date[dstr])
        groups_html += f'<h3 class="subhead">{head}</h3>\n<div class="links">\n{cards}\n</div>\n'
    if expired:
        ecards = "\n".join(_expired_card_de(l, amt, expiry_date) for l in expired)
        groups_html += (f'<h3 class="subhead">\U0001f550 {S["group_expired"]}</h3>\n'
                        f'<div class="links">\n{ecards}\n</div>\n')

    # 2,500 section (same dynamic logic as English).
    breakdown = " \u00b7 ".join(
        f"{_fmt_date(d)}: {_fmt_num(sum(amt(l) for l in live if l.get('drop_date') == d.strftime('%Y-%m-%d')))}"
        for d in sorted({datetime.strptime(l["drop_date"], "%Y-%m-%d").date()
                         for l in live}, reverse=True))
    if n_live == 0:
        math_line = S["s2500_math_empty"]
        verdict = ""
    elif batch_is_today:
        math_line = S["s2500_math_today"].format(S=_fmt_num(total), L=n_live, breakdown=breakdown)
        verdict = _verdict_de(total)
    else:
        math_line = S["s2500_math_latest"].format(date=_fmt_date(batch), S=_fmt_num(total),
                                                  L=n_live, breakdown=breakdown)
        verdict = _verdict_de(total)
    prefixes = {re.match(r"pe_([A-Z]+)", l["code"]).group(1)
                for l in batch_links if re.match(r"pe_([A-Z]+)", l["code"])}
    landing = (S["s2500_landing"].format(n=bn)
               if batch_is_today and {"WATS", "CHATB", "FCB", "HELP", "EMAIL"} - prefixes
               else "")
    ways = "\n".join(f"<li>{w}</li>" for w in S["s2500_ways"])
    closing = (S["s2500_closing_today"] if batch_is_today else S["s2500_closing_latest"])
    s2500 = (f'<div class="note" id="spins-2500">\n<h3>{S["s2500_heading"]}</h3>\n'
             f'<p>{S["s2500_short"]}</p>\n'
             f'<p>{math_line} {verdict}{landing}</p>\n'
             f'<p>{S["s2500_ways_intro"]}</p>\n<ul class="steps">\n{ways}\n</ul>\n'
             f'<p>{closing}<a href="/how-to-get-free-spins/">{S["guide_link_text"]}</a>.</p>\n</div>')

    # Daily Spin Log from the same ordered entries as English.
    log_lines, shown = "", 0
    for e in ordered:
        if shown >= 7 or not e.get("new"):
            continue
        shown += 1
        ds = _fmt_date(datetime.strptime(e["date"], "%Y-%m-%d").date())
        amts = ", ".join(str(a) for a in e.get("amounts", []))
        tpl = S["log_line_one"] if e["new"] == 1 else S["log_line"]
        log_lines += f'<div class="logline"><b>{tpl.format(date=ds, n=e["new"], s=_fmt_num(e.get("spins", 0)), amounts=amts)}</b></div>\n'

    faq_items = "\n".join(
        f'<details><summary>{f["q"]}</summary><p>{f["a"]}</p></details>' for f in S["faq"])
    faq_ld = json.dumps({"@context": "https://schema.org", "@type": "FAQPage",
                         "inLanguage": "de",
                         "mainEntity": [{"@type": "Question", "name": f["q"],
                                         "acceptedAnswer": {"@type": "Answer", "text": f["a"]}}
                                        for f in S["faq"]]}, ensure_ascii=False)
    webpage_ld = json.dumps({"@context": "https://schema.org", "@type": "WebPage",
                             "inLanguage": "de", "name": title,
                             "url": SITE + "/de/", "dateModified": iso_z(updated_dt)},
                            ensure_ascii=False)
    footer_links = " \u00b7 ".join(f'<a href="{u}">{t}</a>' for t, u in S["footer_links"])
    howcheck = "\n".join(f"<li>{s}</li>" for s in S["howcheck_steps"])

    html = f"""<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{S["meta"]}">
<link rel="canonical" href="{SITE}/de/">
<link rel="alternate" hreflang="en" href="{SITE}/">
<link rel="alternate" hreflang="de" href="{SITE}/de/">
<link rel="alternate" hreflang="x-default" href="{SITE}/">
<meta property="og:type" content="website">
<meta property="og:locale" content="de_DE">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{S["meta"]}">
<meta property="og:url" content="{SITE}/de/">
<meta property="og:updated_time" content="{iso_z(updated_dt)}">
<meta name="twitter:card" content="summary">
<meta name="twitter:title" content="{title}">
<meta name="twitter:description" content="{S["meta"]}">
{head_scripts}
<script type="application/ld+json">{webpage_ld}</script>
<script type="application/ld+json">{faq_ld}</script>
<style>{style}</style>
</head>
<body>
<header><div class="wrap">
<a class="brand" href="/de/">\U0001fa99 Coin Master <span>Free Spins</span></a>
<nav><a href="/de/">Heutige Spins</a><a href="/how-to-get-free-spins/">Free Spins bekommen (auf Englisch)</a><a href="/methodology/">So prüfen wir (auf Englisch)</a> <span class="langswitch"><a href="/">EN</a> | <b>DE</b></span></nav>
</div></header>
<main><div class="wrap">
<div class="hero">
<h1>{S["h1"]}</h1>
<p class="hero-date">\U0001f4c5 {_fmt_date(batch, long=True)}</p>
<p class="bigtotal-line">\U0001fa99 <b>{_fmt_num(total)}</b> {S["bigtotal"]}</p>
<p class="bigtotal-sub">{intro1}</p>
<p class="hero-intro">{S["intro2"]}</p>
{f'<p class="hero-intro">{S["intro3"]}</p>' if n_live else ''}
</div>
<div class="dayhead">
<h2>\U0001f7e2 {S["live_now_heading"]} <span class="live">{S["live_badge"].format(L=n_live)}</span></h2>
</div>
{groups_html}
<div class="trust-after"><p class="trustbar">\u2713 {S["trust_updated"]} <b><time datetime="{iso_z(updated_dt)}" data-rel="updated">{_fmt_date(updated_dt.date(), long=True)}, {_fmt_time(updated_dt)}</time></b> &nbsp;\u00b7&nbsp; {S["trust_checked"].format(L=n_live)} &nbsp;\u00b7&nbsp; {S["trust_live"].format(L=n_live)}<br><a href="/methodology/">{S["trust_verify_link"]}</a> {S["trust_tail"]}</p></div>
{s2500}
<div class="claim">
<h3>{S["howto_heading"]}</h3>
<p>{S["howto_body"]}</p>
<p>{S["howto_warn"]}</p>
</div>
<div class="note">
<h3>\U0001f4c5 {S["log_heading"]}</h3>
{log_lines}
</div>
<div class="note">
<h3>{S["howcheck_heading"]}</h3>
<ol class="steps">
{howcheck}
</ol>
</div>
<div class="note">
<h3>{S["faq_heading"]}</h3>
{faq_items}
</div>
</div></main>
<footer><div class="wrap">
<p>{S["footer_guides_label"]} {footer_links}</p>
<p>{S["footer_disclaimer"]}</p>
<p><a href="#" id="clear-claimed">{S["claimed_clear"]}</a></p>
</div></footer>
<script>
(function(){{
  var KEY='cm_claimed_v1';
  function load(){{try{{return JSON.parse(localStorage.getItem(KEY)||'[]')}}catch(e){{return[]}}}}
  function save(a){{try{{localStorage.setItem(KEY,JSON.stringify(a))}}catch(e){{}}}}
  var claimed=load();
  document.querySelectorAll('a.gift[data-code]').forEach(function(a){{
    if(claimed.indexOf(a.getAttribute('data-code'))>-1){{a.classList.add('claimed');var c=a.querySelector('.collect');if(c)c.textContent='{S["claimed_text"]}';}}
    a.addEventListener('click',function(){{
      var code=a.getAttribute('data-code');
      if(claimed.indexOf(code)===-1){{claimed.push(code);save(claimed);}}
    }});
  }});
  var clr=document.getElementById('clear-claimed');
  if(clr)clr.addEventListener('click',function(e){{e.preventDefault();save([]);location.reload();}});
}})();
</script>
<script>
(function(){{
  var rtf=new Intl.RelativeTimeFormat('de',{{numeric:'auto'}});
  var dtf=new Intl.DateTimeFormat('de-DE',{{hour:'2-digit',minute:'2-digit'}});
  var ddf=new Intl.DateTimeFormat('de-DE',{{day:'numeric',month:'short'}});
  function rel(d){{
    var diff=(Date.now()-d.getTime())/1000;
    if(diff<90)return rtf.format(-Math.max(1,Math.round(diff/60)),'minute');
    if(diff<5400)return rtf.format(-Math.round(diff/60),'minute');
    if(diff<86400)return rtf.format(-Math.round(diff/3600),'hour');
    return null;
  }}
  document.querySelectorAll('time[data-rel]').forEach(function(t){{
    var d=new Date(t.getAttribute('datetime'));
    if(isNaN(d))return;
    var kind=t.getAttribute('data-rel'), r=rel(d);
    if(kind==='checked')t.textContent=r?('{S["checked_word"]} '+r):('{S["checked_word"]} '+ddf.format(d)+', '+dtf.format(d)+' Uhr');
    else if(kind==='added')t.textContent=r?r:(ddf.format(d)+', '+dtf.format(d)+' Uhr');
    else if(kind==='updated'){{
      var today=new Date().toDateString()===d.toDateString();
      t.textContent=today?(dtf.format(d)+' Uhr'):(ddf.format(d)+', '+dtf.format(d)+' Uhr');
    }}
  }});
}})();
</script>
</body>
</html>
"""
    return html


def _verdict_de(total):
    S = STRINGS
    if total >= 2500:
        return S["s2500_verdict_pass"]
    gap = 2500 - total
    if gap <= 900:
        return S["s2500_verdict_gap_small"].format(gap=_fmt_num(gap))
    return S["s2500_verdict_gap_big"].format(gap=_fmt_num(gap), days=-(-gap // 800))
