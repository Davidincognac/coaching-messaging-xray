"""
Coaching Website Audit, runnable web demo.

Launch:   python3 app.py
Then open http://localhost:8000 in your browser, type a coach's website, and
watch the Report Card render. This is your product's free tier, running locally.

No extra installs, uses only Python's built-in web server. The AI diagnosis
turns on automatically once ANTHROPIC_API_KEY is set in your environment.
"""

import base64
import html
import json as _json
import os
import re
import ssl
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, quote as _url_quote

try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"), override=False)
except ImportError:
    pass

from audit import (audit_url, LABELS, DEFINITIONS, DISPLAY_CRIT, websites_read_count,   # the engine we built
                   PCT_FAIL_5SEC, BUYER_VOICE_1_IN, MARKET_AVG_10, TOP10_10, BENCH,
                   COACH_WORDS)   # market stats: single source of truth in audit.py
# "1 in 14 speak their buyer's language" => the other 93%. Derived, so the pair can never disagree.
PCT_NOT_BUYER_VOICE = 100 - round(100 / BUYER_VOICE_1_IN)
from storage import (save_audit, get_audit, save_trigger_lead, get_trigger_lead,
                     update_trigger_lead, mark_step, UPLOADS_DIR)
import multipart as _mp                 # the multipart parser, tested in test_multipart.py
import banner_image as _banner          # turns an upload into a safe, small WebP
import social_page as _social           # the form and the two exits
import social_section, combined_parts   # the report itself, already built and checked
import triggers as _triggers            # the Buying Triggers page (book + Cashvertising research)
import matcher as _matcher              # the three-question market matcher behind it
import hubspot as _hubspot              # the contact and the note, once a coach signs up
import brand as _brand                  # palette, nav and footer: one source for all three stylesheets
import pages as _pages                  # about, blog and the legal pages

PORT = int(os.getenv("PORT", "8000"))
# On Render, set APP_BASE_URL to your service URL (e.g. https://your-app.onrender.com).
# Locally it falls back to localhost so email links still work during development.
APP_BASE_URL = os.getenv("APP_BASE_URL", f"http://localhost:{PORT}").rstrip("/")

def _pick_screenshots_dir():
    """Persistent disk on Render, app folder locally. Same fail-soft rule as storage.py: a
    missing /var/data degrades to non-persistent screenshots, never a dead site."""
    if os.getenv("RENDER"):
        d = "/var/data/screenshots"
        try:
            os.makedirs(d, exist_ok=True)
            return d
        except Exception as e:
            print(f"[screenshots] WARNING: {d} unavailable ({e}); using the app folder (not persistent).",
                  flush=True)
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "screenshots")
    os.makedirs(d, exist_ok=True)
    return d

SCREENSHOTS_DIR = _pick_screenshots_dir()

# urllib needs an explicit CA bundle on python.org macOS builds (their Python ships without system certs
# wired in, so every https urlopen dies with CERTIFICATE_VERIFY_FAILED). certifi ships with requests,
# which the audit engine already depends on, so it's always installed.
try:
    import certifi
    _SSL_CTX = ssl.create_default_context(cafile=certifi.where())
except Exception:
    _SSL_CTX = ssl.create_default_context()

def _screenshot_filename(domain: str) -> str:
    """Safe filename from a domain: strip protocol, keep alphanum/hyphen, collapse underscores."""
    clean = re.sub(r"https?://", "", domain).strip("/")
    return re.sub(r"[^a-zA-Z0-9\-]", "_", clean) + ".png"

def _save_playwright_shot(domain: str, thumbnail: str) -> str:
    """Persist the audit's own Playwright screenshot (a base64 data URI) to the screenshots folder.
    We already rendered the page during the audit, so saving it costs nothing and keeps microlink
    as a rare fallback instead of a per-audit dependency. Returns the web path, or '' if the
    thumbnail isn't a usable data URI (then the caller falls back to microlink)."""
    if not (thumbnail or "").startswith("data:image/png;base64,"):
        return ""
    try:
        raw = base64.b64decode(thumbnail.split(",", 1)[1])
        if len(raw) < 1000:
            return ""
        fname = _screenshot_filename(domain)
        with open(os.path.join(SCREENSHOTS_DIR, fname), "wb") as f:
            f.write(raw)
        return "/screenshots/" + fname
    except Exception:
        return ""

def _save_screenshot(domain: str) -> str:
    """Fetch a screenshot from microlink.io and write it to the screenshots folder.
    Returns the web-accessible path (/screenshots/<filename>) or, when the fetch fails but a
    previously saved PNG for this domain is still on disk, the path to that old image, so a
    rate-limit blip never blanks a screenshot we already had. '' only when we have nothing.
    A PNG younger than 24h (the audit-cache window) is reused WITHOUT calling microlink — the
    anonymous tier is ~50 requests/day per IP, and refetching on every report view was burning
    that quota, which is why screenshots 'randomly' went missing later in the day."""
    fname = _screenshot_filename(domain)
    web_path = "/screenshots/" + fname
    disk_path = os.path.join(SCREENSHOTS_DIR, fname)
    try:
        if os.path.isfile(disk_path) and (time.time() - os.path.getmtime(disk_path)) < 24 * 3600:
            return web_path
    except Exception:
        pass
    try:
        encoded = _url_quote("https://" + domain, safe="")
        api_url = f"https://api.microlink.io/?url={encoded}&screenshot=true&embed=screenshot.url"
        req = urllib.request.Request(api_url, headers={"User-Agent": "CoachAudit/1.0"})
        with urllib.request.urlopen(req, timeout=55, context=_SSL_CTX) as resp:
            img_bytes = resp.read()
        if not img_bytes or len(img_bytes) < 1000:
            # A tiny body is a microlink error payload (rate limit JSON etc.), not an image.
            print(f"[screenshot] {domain}: response too small ({len(img_bytes)} bytes), not an image", flush=True)
            return web_path if os.path.isfile(disk_path) else ""
        with open(disk_path, "wb") as f:
            f.write(img_bytes)
        return web_path
    except Exception as e:
        print(f"[screenshot] {domain}: {e}", flush=True)
        # Rate limit / timeout / network blip: fall back to the last good PNG if we have one.
        return web_path if os.path.isfile(disk_path) else ""

# Angelo, David's mascot. Drop the image in as coach_audit_app/angelo.png and it appears automatically.
MASCOT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "angelo.png")

def mascot_img():
    """Show Angelo only if the file is actually there, so we never render a broken image."""
    return ('<img class="mascot" src="/angelo.png" alt="Angelo, who reads your website like a potential client">'
            if os.path.exists(MASCOT_PATH) else "")

# The website step in the same dark look as the triggers and social steps. Two parts: the landing
# band (heading, form, Angelo), and a remap that turns the report from a light page into a dark one.
# The report's own classes are left alone. Inside #result the light colour tokens are pointed at the
# dark ones, and the handful of hard-coded light tints are replaced, so render_result needs no change.
_WEB_CSS = """
  /* The red glow sits on the page, not on the band, so it does not stop in a hard line when the
     band shrinks to nothing under a report. */
  body::before{content:"";position:fixed;inset:0;background:var(--halo);pointer-events:none;z-index:0}
  .gb-nav,.hero-band,#result,.gb-foot{position:relative;z-index:1}
  .hero-band{background:transparent}
  .hero-band .wrap{padding-top:44px}
  .whero{display:flex;gap:30px;align-items:center;margin:0 0 26px}
  .whero-copy{flex:1;min-width:0}
  .whero h1.gb-display{font-size:clamp(34px,5.4vw,56px);color:#fff;margin:0 0 18px}
  .whero .wlede{font-size:17px;line-height:1.65;color:var(--ivory);margin:0;max-width:58ch}
  .whero .wlede b{color:#fff;font-weight:700}
  .whero-angelo{width:200px;height:auto;flex-shrink:0}
  @media(max-width:700px){.whero{flex-direction:column-reverse;align-items:flex-start;gap:14px}
    .whero-angelo{width:130px}}
  #auditform{border:2px solid rgba(255,255,255,.7);border-radius:14px;padding:22px;
    box-shadow:0 0 0 6px rgba(255,255,255,.04),0 10px 40px rgba(0,0,0,.4)}
  #auditform .f-head{font-size:clamp(22px,2.6vw,28px);margin:0 0 4px;color:#fff}
  #auditform .f-lead{font-size:15px;line-height:1.6;color:var(--ivory);margin:0 0 6px}
  #auditform .f-lead .free{color:var(--cta-soft);font-weight:700}
  #auditform input{border:1px solid rgba(255,255,255,.28)}
  #auditform input:focus{border-color:#fff;outline:2px solid var(--glow)}
  #auditform button{border-radius:var(--pill);padding:17px 30px;font-size:17px}
  .plan2{display:flex;gap:24px;align-items:center;border-radius:14px;padding:22px 24px}
  .plan2 .plan-wrap{width:210px;flex-shrink:0;margin:0}
  .plan2 .pbody{flex:1;min-width:0}
  .plan2 .plan-say{margin:0}
  .plan2 .ps-h{font-family:var(--display);font-weight:700;letter-spacing:-.02em}
  .plan2 .ps-steps li::before{background:var(--cta);color:#fff}
  .plan2 .p2-cap{text-align:left}
  @media(max-width:640px){.plan2{flex-direction:column;align-items:flex-start}
    .plan2 .plan-wrap{width:170px}}
  #processing.gb-work{display:none}
  #processing.gb-work.on{display:block}
  .webhead-hide #webhead{display:none}
  .webhead-hide .hero-band .wrap{padding-top:0;padding-bottom:0}

  /* ---------- the report, dark ---------- */
  #result{--surface:var(--navy-card);--paper:transparent;--ink:var(--ivory);--muted:var(--ivory-dim);
    --line:var(--navy-line);--soft:rgba(111,174,217,.10);--accent-ink:var(--glow);--accent:#4F8FCB;
    --critical:#F0707E;--warn-ink:#E4B456;--warn:#C9962F;color:var(--ivory)}
  #result:not(:empty){padding:44px 24px 88px}
  #result .gb-steps{max-width:760px;margin:0 auto 18px}
  #result .card,#result .sec,#result .diag,#result .ev,#result .voice,#result .reveal,#result .steps{
    box-shadow:0 18px 50px rgba(0,0,0,.35);border-radius:16px}
  #result .card{border-color:var(--navy-line)}
  #result .ev{box-shadow:0 18px 50px rgba(0,0,0,.35);border-color:rgba(111,174,217,.35)}
  #result .sec-h,#result .scores-h,#result .ev .h,#result .voice h4,#result .diag h3,#result .steps-h,
  #result .sum-h,#result .cta-h,#result .taste .th,#result .ps-h{font-family:var(--display);font-weight:700;
    letter-spacing:-.02em;color:#fff}
  #result .voice h4{color:#fff}
  #result .voice.good h4{color:var(--good-glow)}
  #result .num.good{color:var(--good-glow)}
  #result .barwrap{background:rgba(255,255,255,.03)}
  #result .track{background:var(--navy-deep)}
  #result .chip.good{background:rgba(92,184,140,.15);color:var(--good-glow)}
  #result .chip.warn{background:rgba(201,150,47,.16);color:var(--warn-ink)}
  #result .chip.crit{background:rgba(240,112,126,.14);color:var(--critical)}
  #result .mark.ok::before,#result .check.ok::before{color:var(--good-glow)}
  #result .sum-good,#result .strength{background:rgba(92,184,140,.10);border-color:rgba(92,184,140,.35)}
  #result .sum-good{border-left-color:var(--good)}
  #result .sum-good b,#result .strength b{color:var(--good-glow)}
  #result .checklist,#result .scope{background:var(--navy-deep)}
  #result .fault{background:rgba(240,112,126,.08);border-color:rgba(240,112,126,.35)}
  #result .pricing{background:rgba(201,150,47,.10);border-color:rgba(201,150,47,.35)}
  #result .pricing b{color:var(--warn-ink)}
  #result .media,#result .voice .statpane,#result .taste{border-color:rgba(111,174,217,.30)}
  #result .qchip,#result .taste .bw{background:var(--navy-deep);color:#fff}
  #result .taste .dvd{background:var(--navy-line)}
  #result .tag.no{background:rgba(240,112,126,.14)}
  #result .tag.neutral{background:rgba(255,255,255,.06)}
  #result .verdict-note{color:var(--ivory)}
  #result .cta,#result .positioning{background:linear-gradient(160deg,rgba(200,16,46,.16),transparent 45%),var(--navy-card);
    border:1px solid var(--cta-soft);box-shadow:0 18px 50px rgba(0,0,0,.4)}
  #result .cta-btn{border-radius:var(--pill);padding:16px 30px}
  #result .verdict-img,#result .sec-angelo{border-radius:12px;aspect-ratio:4/3;object-fit:cover;
    background:#fff;border:1px solid var(--navy-line);box-shadow:0 10px 26px rgba(0,0,0,.4)}
  #result .verdict-img{width:130px}
  #result .sec-angelo{width:110px}
  #result .thumb,#result .sum-shot{border-color:var(--navy-line)}
  #result img[style*="#ddd"]{border-color:var(--navy-line)!important}
  #result .dead{color:var(--cta-soft)}
  #result .again{margin:18px 0 0}

  /* Easier reading. Bigger type, more air between lines and paragraphs, shorter lines, and bold
     phrases in plain white rather than blue, so they no longer look like links. */
  #result .analysed p,#result .reframe p,#result .voice p,#result .diag .row p,#result .barnote p,
  #result .sum-row p,#result .cta p,#result .steplist li{font-size:16.5px;line-height:1.75;max-width:62ch}
  #result .voice p,#result .reframe p,#result .diag .row p{margin:0 0 18px}
  #result .voice b,#result .reframe b,#result .analysed b,#result .diag b,#result .steplist li b,
  #result .gap,#result .ben{color:#fff}
  #result .ev .meta{font-size:14.5px;line-height:1.65}
  #result .def{font-size:14px}
  #result .gap{font-weight:500;font-size:14.5px;line-height:1.65}
  #result .sum-next{margin:22px 0 0;padding:14px 16px;border-radius:10px;background:var(--navy-deep);
    border:1px dashed rgba(255,255,255,.22);font-size:15px;line-height:1.6;color:var(--ivory)}
  #result .sum-next b{color:#fff}
  #result .verdict-card .secnum{margin-bottom:12px}
  #result .gap{max-width:62ch}
  #result .reveal .grade{flex-wrap:nowrap;align-items:flex-start}
  #result .reveal .grade > div:not(.num){flex:1;min-width:0}
  @media(max-width:560px){#result .reveal .grade{flex-wrap:wrap}}

  /* The hand-over between parts: a short red rule, where you are, what comes next. */
  #result .rnext{max-width:760px;margin:52px auto 18px;padding:0 4px;display:flex;flex-direction:column;
    align-items:flex-start;gap:4px}
  #result .rnext::before{content:"";width:44px;height:3px;border-radius:2px;background:var(--grad);margin:0 0 10px}
  #result .rn-l{font-size:11.5px;font-weight:700;letter-spacing:.16em;text-transform:uppercase;color:var(--cta-soft)}
  #result .rn-t{font-family:var(--display);font-weight:700;font-size:22px;letter-spacing:-.02em;color:#fff;line-height:1.2}
  #result .report > .rnext + *{margin-top:0}

  /* The ask between sections: outline, with room to breathe above and below. */
  #result .cta-inline.mid{margin:40px auto 0}
  #result .cta-btn.ghost{background:transparent;color:#fff;border:1.5px solid rgba(255,255,255,.35)}
  #result .cta-btn.ghost:hover{border-color:#fff;background:rgba(255,255,255,.06)}
  @media(max-width:560px){#result:not(:empty){padding:30px 16px 64px}}
"""

PAGE = """<!doctype html><html lang="en-GB"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<!--SEO-->
<style>""" + _brand.fmt(_brand.FONT_FACES + _brand.BRAND_TOKENS + _brand.CHROME_CSS) + """
  *{{box-sizing:border-box}}
  html{{background:var(--navy)}}
  body{{margin:0;background:var(--navy);color:var(--ink);
    font-family:"Inter",-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;line-height:1.6}}
  .wrap{{max-width:760px;margin:0 auto;padding:64px 24px 72px}}
  .hero-band{{background:var(--navy);color:var(--ivory)}}
  /* The slim band on the pages after the homepage. Same navy, same mascot, none of the
     height the homepage hero needs for a headline and a form. */
  .hero-band.slim .wrap{{padding-top:22px;padding-bottom:22px}}
  .hero-band.slim .hero{{margin-bottom:0;gap:20px;align-items:center}}
  .hero-band.slim .mascot{{width:86px}}
  .hero-band.slim .eyebrow{{margin:0}}
  .serif{{font-family:"Inter",sans-serif}}
  .eyebrow{{font-family:"Inter",sans-serif;font-size:12px;letter-spacing:.24em;
    text-transform:uppercase;color:var(--ivory-dim);font-weight:600}}
  h1{{font-family:"Inter",sans-serif;font-weight:700;font-size:clamp(30px,6.5vw,52px);
    letter-spacing:-.025em;line-height:1.08;margin:.35em 0 .3em;color:#fff}}
  .sub{{color:var(--ivory);font-weight:300;font-size:17px;line-height:1.7;margin:0 0 32px;max-width:58ch}}
  .sub b{{color:var(--glow);font-weight:600}}
  .hero{{display:flex;align-items:center;gap:32px;margin-bottom:32px}}
  .hero-copy{{flex:1;min-width:0}}
  .hero-copy h1{{margin-top:.1em}} .hero-copy .sub{{margin-bottom:0}}
  .mascot{{width:160px;height:auto;flex-shrink:0}}
  @media(max-width:560px){{.hero{{flex-direction:column;align-items:flex-start;gap:10px}}
    .mascot{{width:120px}}}}
  form{{display:flex;flex-direction:column;gap:12px;background:var(--navy-card);border:1px solid var(--navy-line);
    border-radius:10px;padding:24px}}
  input[type=text],input[type=email]{{border:1px solid var(--navy-line);border-radius:6px;
    padding:14px 16px;font-size:16px;color:var(--ivory);background:var(--navy-deep);width:100%}}
  input[type=text]::placeholder,input[type=email]::placeholder{{color:var(--ivory-dim)}}
  input[type=text]:focus,input[type=email]:focus{{outline:2px solid var(--accent);border-color:var(--accent)}}
  input[type=url],textarea{{border:1px solid var(--navy-line);border-radius:6px;
    padding:14px 16px;font-size:16px;color:var(--ivory);background:var(--navy-deep);width:100%;
    font-family:inherit;line-height:1.5}}
  textarea{{resize:vertical;min-height:96px}}
  input[type=url]::placeholder,textarea::placeholder{{color:var(--ivory-dim)}}
  input[type=url]:focus,textarea:focus{{outline:2px solid var(--accent);border-color:var(--accent)}}
  input[type=file]{{font-size:15px;color:var(--ivory-dim);width:100%}}
  input[type=file]::file-selector-button{{background:var(--navy-line);color:var(--ivory);border:0;
    border-radius:6px;padding:11px 16px;font-family:inherit;font-size:15px;font-weight:600;
    cursor:pointer;margin-right:12px}}
  input[type=file]::file-selector-button:hover{{background:var(--accent);color:var(--navy)}}
  .fieldset{{display:flex;flex-direction:column;gap:7px}}
  .fieldset > label{{font-size:15px;font-weight:700;color:var(--ivory)}}
  .fieldset .sub{{font-size:13.5px;color:var(--ivory-dim);margin:0;line-height:1.5}}
  .formerr{{background:rgba(214,80,74,.13);border:1px solid rgba(214,80,74,.5);border-radius:6px;
    padding:13px 16px;font-size:15px;color:var(--ivory)}}
  button{{background:var(--cta);color:var(--cta-ink);border:0;border-radius:6px;padding:16px 24px;
    font-family:inherit;font-size:16px;font-weight:700;letter-spacing:.01em;cursor:pointer;margin-top:4px}}
  button:hover{{background:var(--cta-h)}}
  .hint{{font-size:13px;color:var(--ivory-dim);margin-top:16px;line-height:1.6}}
  .hint b{{color:var(--glow)}}
  .plan2{{margin-top:14px;background:var(--navy-card);border:1px solid var(--navy-line);
    border-radius:10px;padding:20px 22px}}
  .plan-wrap{{position:relative;display:block;width:min(560px,100%);margin:0 auto;container-type:inline-size}}
  .plan-img{{display:block;width:100%;height:auto}}
  .plan-lbl{{position:absolute;left:63%;top:15%;width:23.5%;height:44%;display:flex;flex-direction:column;
    justify-content:center;gap:7%;transform:rotate(-1deg)}}
  .pl-h{{font-weight:700;color:#141414;font-size:13px;font-size:2.8cqw;line-height:1.2}}
  .pl-step{{position:relative;padding-left:14%;color:#141414;font-size:11px;font-size:2.1cqw;
    line-height:1.3;font-weight:600}}
  .pl-step span{{position:absolute;left:0;top:.1em;width:10%;aspect-ratio:1;border-radius:50%;
    background:var(--cta);color:var(--cta-ink);font-weight:700;display:flex;align-items:center;
    justify-content:center;font-size:1.7cqw}}
  .plan-say{{margin:18px auto 0;max-width:560px}}
  .ps-h{{font-family:var(--serif);font-weight:600;font-size:clamp(20px,3.4vw,25px);line-height:1.25;
    color:#fff;margin:0 0 14px}}
  .ps-steps{{list-style:none;counter-reset:ps;margin:0;padding:0}}
  .ps-steps li{{position:relative;padding:2px 0 0 42px;margin:0 0 10px;color:var(--ivory);
    font-size:16px;line-height:1.5}}
  .ps-steps li:last-child{{margin-bottom:0}}
  .ps-steps li::before{{counter-increment:ps;content:counter(ps);position:absolute;left:0;top:0;
    width:28px;height:28px;border-radius:50%;background:var(--glow);color:var(--navy);
    font-weight:700;font-size:14px;display:flex;align-items:center;justify-content:center}}
  .p2-cap{{color:var(--ivory);font-size:14px;line-height:1.6;margin:12px 0 0;text-align:center}}
  .p2-cap b{{color:var(--glow)}}
  .p2-note{{color:var(--ivory);font-size:14px;line-height:1.6;margin:12px 0 0;border-top:1px solid var(--navy-line);
    padding-top:12px}}
  .p2-note+.p2-note{{border-top:0;padding-top:0;margin-top:10px}}
  #result:not(:empty){{background:var(--paper);padding:56px 24px 88px}}
  #result>*{{max-width:760px;margin-left:auto;margin-right:auto}}
  #result>.card:first-child{{margin-top:0}}
  .card{{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:32px;
    box-shadow:0 1px 3px rgba(11,19,43,.08);margin-top:28px}}
  @media(max-width:560px){{.card{{padding:24px 18px}}}}
  .report>*+*{{margin-top:28px}}
  .sec{{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:36px 32px;
    box-shadow:0 1px 3px rgba(11,19,43,.08)}}
  @media(max-width:560px){{.sec{{padding:26px 18px}}}}
  .grade{{display:flex;align-items:baseline;gap:16px;flex-wrap:wrap;border-bottom:1px solid var(--line);
    padding-bottom:18px;margin-bottom:20px}}
  .num{{font-family:var(--serif);font-size:72px;font-weight:650;letter-spacing:-.02em;line-height:1}}
  .num.crit{{color:var(--critical)}} .num.warn{{color:var(--warn-ink)}} .num.good{{color:var(--good)}}
  .den{{font-family:"Inter",sans-serif;color:var(--muted);font-size:15px}}
  .tier{{margin-left:auto;font-family:"Inter",sans-serif;font-size:12px;letter-spacing:.12em;
    text-transform:uppercase;color:var(--muted)}}
  .barwrap{{padding:20px 22px;margin:0 0 14px;background:#F8F9FB;border:1px solid var(--line);
    border-left:4px solid var(--line);border-radius:0 10px 10px 0}}
  .barwrap:last-child{{margin-bottom:0}}
  .barwrap.good{{border-left-color:var(--good)}}
  .barwrap.warn{{border-left-color:var(--warn)}}
  .barwrap.crit{{border-left-color:var(--critical)}}
  @media(max-width:560px){{.barwrap{{padding:16px 14px}}}}
  .barhead{{display:flex;align-items:baseline;justify-content:space-between;gap:16px}}
  .lbl{{font-size:16px;font-weight:600;color:var(--ink);line-height:1.3}}
  .chip{{display:inline-block;font-weight:700;font-size:16px;padding:4px 12px;border-radius:8px;line-height:1.3}}
  .chip .den{{color:inherit;opacity:.65;font-weight:600;font-size:12px}}
  .chip.good{{background:#EDF5F0;color:var(--good)}}
  .chip.warn{{background:#F8F3E7;color:var(--warn-ink)}}
  .chip.crit{{background:#F8EEEE;color:var(--critical)}}
  .mark{{display:inline-block;width:22px}}
  .mark.ok::before{{content:"✓";color:var(--good);font-weight:700}}
  .mark.no::before{{content:"✗";color:var(--critical);font-weight:700}}
  .mark.na::before{{content:"–";color:var(--muted);font-weight:700}}
  .track{{height:8px;background:#ECEFF4;border-radius:6px;overflow:hidden;margin:12px 0 0}}
  .fill{{height:100%;border-radius:6px}}
  .fill.crit{{background:var(--critical)}} .fill.warn{{background:var(--warn)}} .fill.good{{background:var(--good)}}
  .fill.na{{background:transparent}}
  .vs{{font-size:16px;font-weight:700;color:var(--ink);white-space:nowrap;text-align:right;line-height:1.1}}
  .vs .den{{font-weight:600;color:var(--muted);font-size:13px}}
  .vs .mkt{{display:block;font-weight:500;color:var(--muted);font-size:12px;margin-top:3px}}
  .def{{font-size:13px;color:var(--muted);margin:12px 0 0;line-height:1.5;max-width:64ch}}
  .barnote{{font-size:15px;color:var(--ink);margin:8px 0 0;line-height:1.6;max-width:62ch}}
  .barnote p{{margin:0 0 10px}} .barnote p:last-child{{margin:0}}
  .scores-h{{font-family:var(--serif);font-size:19px;color:var(--ink);line-height:1.55;margin:0 0 8px;max-width:58ch}}
  .honest{{margin-top:16px;font-size:14px;color:var(--muted);line-height:1.55;border-top:1px solid var(--line);
    padding-top:14px}}
  .diag{{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:36px 32px;
    box-shadow:0 1px 3px rgba(11,19,43,.08);margin:0;line-height:1.65}}
  @media(max-width:560px){{.diag{{padding:26px 18px}}}}
  .diag h3{{font-family:var(--serif);font-size:25px;font-weight:600;margin:0 0 16px}}
  .diag .row{{margin:26px 0}}
  .diag .row p{{margin:0 0 10px}} .diag .row p:last-child{{margin-bottom:0}}
  .diag .k{{display:flex;align-items:center;gap:9px;font-family:"Inter",sans-serif;font-size:13px;
    letter-spacing:.12em;text-transform:uppercase;color:var(--accent-ink);font-weight:700;margin:0 0 10px}}
  .diag .k::before{{content:"";width:18px;height:4px;background:var(--accent);border-radius:2px;flex-shrink:0}}
  .diag ul{{margin:6px 0 0;padding-left:20px}} .diag li{{margin:0 0 14px}}
  .diag li p{{margin:0 0 8px}} .diag li p:last-child{{margin-bottom:0}}
  .diag .row+.row{{border-top:1px solid var(--line);padding-top:26px}}
  .fixlist{{margin:6px 0 0;padding:0;list-style:none;counter-reset:fix}}
  .fixlist li{{position:relative;padding:0 0 18px 44px;margin:0}}
  .fixlist li:last-child{{padding-bottom:0}}
  .fixlist li::before{{counter-increment:fix;content:counter(fix);position:absolute;left:0;top:0;
    width:28px;height:28px;border-radius:50%;background:var(--accent);color:#fff;font-weight:700;
    display:flex;align-items:center;justify-content:center;font-size:14px}}
  .verdict-note{{background:var(--soft);border-left:4px solid var(--accent);border-radius:0 8px 8px 0;
    padding:16px 20px;font-family:var(--serif);font-style:italic;font-size:17px;line-height:1.6}}
  .verdict-note p{{margin:0 0 10px}} .verdict-note p:last-child{{margin:0}}
  .qchip{{display:inline-block;background:#fff;border:1px solid var(--line);border-left:3px solid var(--accent);
    border-radius:8px;padding:2px 10px;margin:2px 0;font-weight:600}}
  .voice .statpane{{background:var(--soft);border:1px solid #CBD9EC;border-radius:10px;padding:16px 20px}}
  .verdict-img{{width:112px;aspect-ratio:1;object-fit:cover;border-radius:50%;flex-shrink:0;
    border:2px solid var(--accent);box-shadow:0 0 0 5px var(--soft);margin-left:auto;align-self:center}}
  @media(max-width:560px){{.verdict-img{{width:88px}}}}
  .ev-head{{display:flex;align-items:center;justify-content:space-between;gap:18px;margin-bottom:16px}}
  .ev-head .h{{margin-bottom:0}}
  .sec-angelo{{width:96px;aspect-ratio:1;object-fit:cover;border-radius:50%;flex-shrink:0;
    border:2px solid var(--accent);box-shadow:0 0 0 5px var(--soft)}}
  @media(max-width:560px){{.sec-angelo{{width:76px}}}}
  .mi-img{{display:block;width:min(300px,72%);height:auto;margin:0 auto 18px;
    filter:drop-shadow(0 8px 20px rgba(0,0,0,.4))}}
  .verdict-card{{border-top:4px solid var(--line)}}
  .verdict-card.good{{border-top-color:var(--good)}}
  .verdict-card.warn{{border-top-color:var(--warn)}}
  .verdict-card.crit{{border-top-color:var(--critical)}}
  .eyebrow-dark{{font-family:"Inter",sans-serif;font-size:12px;letter-spacing:.16em;text-transform:uppercase;
    color:var(--muted);font-weight:700;margin-bottom:12px}}
  .sum-h{{font-family:var(--serif);font-size:clamp(24px,4vw,28px);font-weight:600;letter-spacing:-.015em;
    line-height:1.2;margin:0 0 12px;color:var(--ink)}}
  .sum-verdict{{font-family:var(--serif);font-size:19px;line-height:1.45;margin:0 0 4px;color:var(--ink)}}
  .sum-shot{{display:block;width:100%;height:210px;object-fit:cover;object-position:top center;
    border:1px solid var(--line);border-radius:10px;margin:0 0 20px}}
  @media(max-width:560px){{.sum-shot{{height:150px}}}}
  .sec-h{{font-family:var(--serif);font-size:25px;font-weight:600;margin:0 0 14px;color:var(--ink)}}
  .sum-row{{margin:20px 0}}
  .sum-row .k{{display:flex;align-items:center;gap:9px;font-family:"Inter",sans-serif;font-size:13px;
    letter-spacing:.12em;text-transform:uppercase;color:var(--accent-ink);font-weight:700;margin:0 0 8px}}
  .sum-row .k::before{{content:"";width:18px;height:4px;background:var(--accent);border-radius:2px;flex-shrink:0}}
  .sum-row p{{margin:0;font-size:16px;line-height:1.6}}
  .sum-good{{background:#EDF5F0;border:1px solid #CBE2D6;border-left:4px solid var(--good);
    border-radius:0 8px 8px 0;padding:16px 20px;margin:20px 0;font-size:16px;line-height:1.6}}
  .sum-good b{{color:var(--good)}}
  .sum-foot{{margin-top:18px;padding-top:14px;border-top:1px solid var(--line);font-size:14px;color:var(--muted)}}
  .cta-inline{{text-align:center}}
  .cta-angelo-wrap{{position:relative;display:block;width:min(400px,90%);margin:28px auto 0;
    container-type:inline-size}}
  .cta-angelo{{display:block;width:100%;height:auto}}
  .bubble-txt{{position:absolute;left:8%;top:14%;width:33%;height:23%;display:flex;
    align-items:center;justify-content:center;text-align:center;font-weight:700;color:#141414;
    font-size:13px;font-size:3.7cqw;line-height:1.25}}
  .caveat{{margin-top:12px;padding:16px 18px;background:var(--soft);border-left:4px solid var(--accent);
    border-radius:0 8px 8px 0;font-size:15px;line-height:1.55}}
  .caveat b{{color:var(--accent-ink)}}
  .caveat p{{margin:0 0 10px}} .caveat p:last-child{{margin:0}}
  .badge{{display:inline-block;font-family:"Inter",sans-serif;font-size:12px;
    padding:3px 8px;border-radius:20px;background:var(--soft);color:var(--accent-ink);margin-left:8px}}
  .dead{{color:var(--critical);font-size:17px}}
  .err{{color:var(--critical)}}
  .pctl{{font-family:"Inter",sans-serif;font-size:13px;color:var(--accent-ink);font-weight:600}}
  .ev{{background:var(--surface);border:1.5px solid var(--accent);border-radius:12px;padding:36px 32px;
    box-shadow:0 0 0 5px var(--soft),0 1px 3px rgba(11,19,43,.08);margin:0}}
  @media(max-width:560px){{.ev{{padding:26px 18px}}}}
  .ev .h{{font-family:var(--serif);font-size:21px;font-weight:600;color:var(--ink);line-height:1.4;margin-bottom:18px}}
  .ev .q{{font-family:var(--serif);font-style:italic;font-size:19px;line-height:1.5;color:var(--ink);
    border-left:3px solid var(--accent);padding-left:16px;margin:10px 0}}
  .ev .meta{{font-size:13px;color:var(--muted);margin-top:6px}}
  .ev .tag{{display:inline-block;font-family:"Inter",sans-serif;font-size:12px;padding:2px 8px;
    border-radius:20px;margin:4px 6px 0 0}}
  .tag.no{{background:#F5E9E9;color:var(--critical)}} .tag.yes{{background:var(--soft);color:var(--accent-ink)}}
  .tag.neutral{{background:#EEF0F4;color:var(--muted)}}
  .analysed{{font-family:var(--serif);font-size:clamp(19px,2.8vw,21px);line-height:1.5;
    margin:0 0 22px;padding-bottom:20px;border-bottom:1px solid var(--line)}}
  .analysed p{{margin:0 0 14px}} .analysed p:last-child{{margin:0}}
  .analysed b{{color:var(--accent-ink)}}
  .reframe{{background:var(--soft);color:var(--ink);border-left:4px solid var(--accent);
    border-radius:0 10px 10px 0;padding:22px 24px;margin:0 0 24px;line-height:1.6;font-size:15px}}
  .reframe p{{margin:0 0 12px}} .reframe p:last-child{{margin:0}}
  .reframe b{{color:var(--accent-ink)}}
  .checklist{{background:#F7F8FA;border:1px solid var(--line);border-radius:10px;padding:20px 22px;margin:0 0 24px}}
  .checklist .h{{font-family:"Inter",sans-serif;font-size:12px;letter-spacing:.1em;text-transform:uppercase;
    color:var(--muted);margin-bottom:10px}}
  .checklist ul{{margin:0;padding-left:20px;columns:2;column-gap:26px}}
  .checklist li{{margin:5px 0;font-size:14px;break-inside:avoid}}
  .checklist .foot{{margin-top:14px;padding-top:12px;border-top:1px solid var(--line);font-size:14px}}
  @media(max-width:560px){{.checklist ul{{columns:1}}}}
  .reveal{{margin:0;padding:36px 32px;background:var(--surface);border:1px solid var(--line);border-radius:12px;
    box-shadow:0 1px 3px rgba(11,19,43,.08);border-top:4px solid var(--line)}}
  @media(max-width:560px){{.reveal{{padding:26px 18px}}}}
  .reveal.good{{border-top-color:var(--good)}}
  .reveal.warn{{border-top-color:var(--warn)}}
  .reveal.crit{{border-top-color:var(--critical)}}
  .reveal .h{{font-family:"Inter",sans-serif;font-size:12px;letter-spacing:.12em;text-transform:uppercase;
    color:var(--muted);margin-bottom:10px}}
  .verdict{{font-family:var(--serif);font-size:19px;line-height:1.45}}
  .strength{{background:#EDF5F0;border:1px solid #CBE2D6;border-radius:10px;padding:14px 18px;margin:18px 0;
    font-size:14px}}
  .strength b{{color:var(--good)}}
  .scope{{font-size:13px;color:var(--muted);margin:0 0 18px;padding:9px 13px;background:#F7F8FA;border-radius:8px}}
  .scope .date{{color:var(--accent-ink);font-weight:600}}
  .gap{{font-family:"Inter",sans-serif;font-size:13px;color:var(--accent-ink);font-weight:600;max-width:52ch}}
  .gap p{{margin:0 0 10px}} .gap p:last-child{{margin:0}}
  .secnum{{display:block;width:fit-content;font-family:"Inter",sans-serif;font-size:12px;
    letter-spacing:.14em;color:var(--accent-ink);background:transparent;border:1px solid var(--accent);
    font-weight:700;margin:0 0 12px;padding:5px 14px;border-radius:20px}}
  .thumb{{width:100%;border-radius:8px;border:1px solid var(--line);margin-bottom:14px;display:block}}
  .q.sm{{font-size:16px}}
  .fault{{margin-top:14px;padding:14px 16px;background:#F8EEEE;border:1px solid #E3CACA;border-radius:8px;
    font-size:14px;line-height:1.55}}
  .fault b{{color:var(--critical)}}
  .pricing{{background:#F8F3E7;border:1px solid #E6DAB9;border-radius:10px;padding:14px 18px;margin:18px 0;
    font-size:14px;line-height:1.5}}
  .pricing b{{color:#7A5A16}}
  .media{{background:var(--soft);border:1px solid #CBD9EC;border-radius:10px;padding:14px 18px;margin:0 0 20px;
    font-size:14px;line-height:1.5}}
  .voice{{background:var(--surface);border:1px solid var(--line);border-left:4px solid var(--accent);
    border-radius:0 12px 12px 0;padding:36px 32px;margin:0;line-height:1.65;font-size:16px;
    box-shadow:0 1px 3px rgba(11,19,43,.08)}}
  @media(max-width:560px){{.voice{{padding:26px 18px}}}}
  .voice h4{{font-family:var(--serif);font-size:25px;font-weight:600;margin:0 0 14px;color:var(--accent-ink)}}
  .voice b{{color:var(--accent-ink)}}
  .voice.good{{border-left-color:var(--good)}}
  .voice.good h4{{color:var(--good)}}
  .voice p{{margin:0 0 12px}} .voice p:last-child{{margin:0}}
  .checks{{margin-top:14px;display:flex;flex-direction:column;gap:2px}}
  .checks .h{{font-family:"Inter",sans-serif;font-size:12px;letter-spacing:.1em;text-transform:uppercase;
    color:var(--muted);margin-bottom:8px}}
  .check{{font-size:14px;padding:6px 0;padding-left:26px;position:relative}}
  .check::before{{position:absolute;left:0;font-weight:700}}
  .check.ok{{color:var(--ink)}} .check.ok::before{{content:"✓";color:var(--good)}}
  .check.no{{color:var(--critical)}} .check.no::before{{content:"✗";color:var(--critical)}}
  .checks-foot{{margin-top:12px;padding-top:12px;border-top:1px solid var(--line);font-size:14px;
    line-height:1.55;color:var(--ink)}}
  .cta{{margin-top:32px;padding:40px 32px;background:var(--navy);color:var(--ivory);border-radius:16px;text-align:left}}
  @media(max-width:560px){{.cta{{padding:28px 20px}}}}
  .cta-h{{font-family:var(--serif);font-size:25px;font-weight:600;color:#fff;margin-bottom:16px;text-align:center}}
  .cta p{{max-width:60ch;margin:0 auto 16px;line-height:1.65;font-size:16px;color:var(--ivory)}}
  .cta ul{{max-width:60ch;margin:0 auto 16px;padding-left:24px;line-height:1.55;font-size:16px;color:var(--ivory)}}
  .cta li{{margin:5px 0}}
  .cta .hook{{max-width:60ch;margin:0 auto 24px;padding:18px 20px;border-radius:8px;
    background:rgba(166,38,38,.16);border:1px solid rgba(198,90,90,.55);
    font-size:17px;line-height:1.55;font-weight:600;color:#fff}}
  .cta .hook.good{{background:rgba(58,118,189,.16);border-color:rgba(127,169,221,.5)}}
  .cta .hook .sc{{color:#fff;font-size:19px;font-weight:700}}
  .cta .hook .hl{{color:var(--coral)}}
  .cta .hook.good .hl{{color:var(--glow)}}
  .cta .hook .hl .sc{{color:inherit}}
  .cta .curi{{font-weight:600;color:#fff;font-size:17px}}
  .cta .btnwrap{{text-align:center;margin-top:8px}}
  .cta-btn{{display:inline-block;background:var(--cta);color:var(--cta-ink);text-decoration:none;font-weight:700;
    padding:16px 32px;border-radius:6px;font-size:16px}}
  .cta-btn:hover{{background:var(--cta-h)}}
  .positioning{{margin-top:32px;padding:24px;background:var(--navy);color:var(--ivory);border-radius:16px;line-height:1.6;font-size:15px}}
  .positioning h4{{font-family:"Inter",sans-serif;font-size:20px;margin:0 0 10px;color:#fff}}
  .positioning b{{color:var(--glow)}}
  .steps{{margin-top:26px;padding:26px 26px;background:var(--surface);border:1px solid var(--line);
    border-radius:14px}}
  .steps-h{{font-family:var(--serif);font-size:25px;font-weight:600;margin-bottom:6px;color:var(--ink)}}
  .steps>p{{color:var(--muted);font-size:15px;margin:0 0 16px}}
  .steplist{{margin:0;padding:0;list-style:none;counter-reset:step}}
  .steplist li{{position:relative;padding:0 0 16px 46px;margin:0;line-height:1.55;font-size:16px}}
  .steplist li:before{{counter-increment:step;content:counter(step);position:absolute;left:0;top:0;
    width:30px;height:30px;border-radius:50%;background:var(--accent);color:#fff;font-weight:700;
    display:flex;align-items:center;justify-content:center;font-size:15px}}
  .steplist li b{{color:var(--accent-ink)}}
  .ben{{display:block;margin-top:6px;color:var(--accent-ink);font-weight:600;font-size:15px}}
  .ben:before{{content:"\\2192  ";font-weight:700}}
  .steps-foot{{margin:8px 0 20px;font-weight:600;color:var(--ink);font-size:15px}}
  .steps .cta-btn{{margin-top:0}}
  .taste{{background:var(--soft);border:1px solid #CBD9EC;border-left:4px solid var(--accent);
    border-radius:0 10px 10px 0;padding:24px;margin:24px 0}}
  .taste{{margin:0}}
  .taste .th{{font-family:var(--serif);font-weight:600;font-size:21px;color:var(--ink);margin-bottom:16px}}
  .taste .grid{{display:grid;grid-template-columns:118px 1fr;gap:12px 16px;align-items:center}}
  .taste .lbl{{font-size:12px;font-weight:700;color:var(--muted);line-height:1.3}}
  .taste .lbl.b{{color:var(--accent-ink)}}
  .taste .cw{{font-style:italic;color:var(--ink);font-size:16px}}
  .taste .bw{{background:#fff;border:1px solid var(--line);border-left:4px solid var(--accent);border-radius:0 8px 8px 0;
    padding:9px 13px;font-weight:600;color:var(--ink);font-size:16px}}
  .taste .dvd{{grid-column:1/-1;height:1px;background:#C9D4E4;margin:2px 0}}
  .taste .kick{{margin-top:16px;font-weight:700;color:var(--accent-ink);font-size:16px}}
  .curi{{font-weight:600;color:var(--ink)}}
  .freegift{{margin-top:12px;font-size:14px;color:var(--muted)}}
  .report>.cta,.report>.steps,.report>.strength,.report>.pricing,.report>.media,.report>.scope,
  .report>.checklist{{margin-top:28px;margin-bottom:0}}
  .report>*:first-child{{margin-top:0}}
  /* ONE type spec for every numbered section headline. These four used to run 19px, 21px and 25px in
     three different colours, which read as drift. Margins stay per-section (the evidence heading sits
     in a flex row); only the type is unified. .voice.good h4 keeps its green by higher specificity. */
  .ev .h,.scores-h,.voice h4,.diag h3{{font-family:var(--serif);font-size:25px;font-weight:600;
    color:var(--ink);line-height:1.3;letter-spacing:-.01em}}
  .sec-lede{{font-size:16px;line-height:1.6;color:var(--muted);margin:0 0 18px;max-width:62ch}}
""" + _brand.fmt(_brand.FUNNEL_CSS + _WEB_CSS) + """
</style></head><body>""" + _brand.fmt(_brand.nav_html(links=False)) + """
<div class="hero-band"><div class="wrap">
  <div id="webhead">
  <!--STEPS-->
  <div class="whero">
    <div class="whero-copy">
      <p class="gb-eyebrow" id="webeyebrow">{count} coaching websites read, and counting</p>
      <h1 class="gb-display">Coaches: in five seconds, does your website say
        <span class="gb-grad">&ldquo;I can fix your problem&rdquo;</span>?</h1>
      <p class="wlede"><b>That's all the time a potential client gives you.</b> If they don't see it, they leave, and you
      never even know they came. Paste your coaching website in and in about half a minute Angelo shows you what that
      potential client sees, why they stay or go, and how you score against <b>{count}</b> other coaching sites. More than 8 in 10
      get it wrong. (83%, for those who like it exact.)</p>
    </div>
    <img class="whero-angelo" src="/angelo.png" alt="Angelo, who reads your website like a potential client">
  </div>
  <form method="get" action="/website" id="auditform">
    <h2 class="gb-display f-head">Paste in your website</h2>
    <p class="f-lead">Your report opens on this page in about half a minute. <span class="free">Nothing to pay.</span></p>
    {identity}
    <input type="text" name="url" id="urlinput" placeholder="yourcoachingwebsite.com" value="{url_value}">
    <button type="submit">Show me what a potential client sees</button>
  </form>
  <!-- Angelo explains the plan. The pad in the artwork stays BLANK and the words sit beside it as a
       real subheading. Text baked into the picture shrinks with it (about 7px on a phone). -->
  <div class="plan2">
    <div class="plan-wrap">
      <img class="plan-img" src="/angelo_plan.png" alt="Angelo at his flipchart">
    </div>
    <div class="pbody">
      <div class="plan-say">
        <div class="ps-h">Your homepage is a mirror.</div>
        <ol class="ps-steps">
          <li>Your report. Free, about half a minute.</li>
          <li>What to do about it.</li>
        </ol>
      </div>
      <p class="p2-cap">It shows how you <b>think</b> about your marketing, and Angelo reads it the way a potential client does.</p>
      <p class="p2-note">One thing before you start. This is not consultancy, coaching or mentoring, and we are
      not here to work on your mindset.</p>
      <p class="p2-note">You can leave with the report straight away, it will nail a few things down for you.
      And if you have 6 or 7 minutes more, there is a deeper dig waiting, into how to direct your marketing
      and put you on the right track.</p>
    </div>
  </div>
  <div class="hint">This messaging X-ray normally costs £127, but your private results are entirely free. Angelo takes about half a minute to read your homepage exactly as a potential client would, then saves your dashboard link straight to your inbox.</div>
  </div>
  <!--PROGRESS-->
</div></div>
<div id="result">{result}</div>
""" + _brand.fmt(_brand.footer_html()) + """
</body></html>"""

# The live-progress overlay. Kept as a PLAIN string (real braces) and injected into PAGE after .format(), so its
# CSS/JS braces don't collide with the template's format fields.
PROGRESS_UI = """
<div id="processing" class="gb-work" aria-live="polite">
  <div class="gb-work-head">
    <img src="/angelo_typing.png" alt="Angelo at his computer, reading your website">
    <div>
      <p class="gb-eyebrow">Working on it</p>
      <h3>Angelo is reading your website</h3>
      <p>About half a minute. Leave this page open. Your report opens here on its own.</p>
    </div>
  </div>
  <div class="pbar"><i></i></div>
  <ul>
    <li id="ps1" class="is-working"><span class="ic"></span>Opening your homepage<span class="st">Working</span></li>
    <li id="ps2"><span class="ic"></span>Reading it the way a stranger would<span class="st">Waiting</span></li>
    <li id="ps3"><span class="ic"></span>Finding your headline and what you offer<span class="st">Waiting</span></li>
    <li id="ps4"><span class="ic"></span>Checking it against the ten things buyers look for<span class="st">Waiting</span></li>
    <li id="ps5"><span class="ic"></span>Comparing you with every coaching site we've read<span class="st">Waiting</span></li>
    <li id="ps6"><span class="ic"></span>Writing up your report<span class="st">Waiting</span></li>
  </ul>
</div>
<script>
// The submit. Angelo works while the report is fetched behind him, then the report opens on this page.
// Without JavaScript the form is a plain GET to /website, which returns the same report.
document.addEventListener('DOMContentLoaded',function(){
  var form=document.getElementById('auditform');
  if(!form) return;
  var proc=document.getElementById('processing');
  var result=document.getElementById('result');
  var bar=proc.querySelector('.pbar i');
  var STEPS=6, busy=false;
  // Roughly where each step falls in a 30 second run. The last one waits for the real answer.
  var AT=[0,4000,9000,15000,21000,27000];

  function setStep(n,state){
    var el=document.getElementById('ps'+n);
    if(!el) return;
    el.className=state==='DONE'?'is-done':state==='WORKING'?'is-working':'';
    el.querySelector('.st').textContent=state==='DONE'?'Done':state==='WORKING'?'Working':'Waiting';
  }

  form.addEventListener('submit',function(e){
    function val(id){var el=document.getElementById(id);return el?el.value.trim():'';}
    var url=val('urlinput');
    // A coach who came through the funnel has no name, surname or email box on the page, only a
    // hidden token. Reading a missing box directly threw, and the whole form stopped working.
    var fn=val('firstnameinput');
    var ln=val('lastnameinput');
    var em=val('emailinput');
    var lead=val('leadinput');
    if(!url) return;
    e.preventDefault();
    if(busy) return;
    busy=true;

    // Just Angelo on screen while he works.
    document.body.classList.add('webhead-hide');
    result.innerHTML='';
    proc.classList.add('on');
    window.scrollTo(0,0);
    for(var i=1;i<=STEPS;i++) setStep(i,i===1?'WORKING':'WAITING');
    setTimeout(function(){bar.style.width='4%';},60);
    var timers=[];
    for(var k=1;k<STEPS;k++)(function(k){
      timers.push(setTimeout(function(){
        setStep(k,'DONE'); setStep(k+1,'WORKING');
        bar.style.width=Math.round(k/STEPS*100)+'%';
      },AT[k]));
    })(k);
    function stop(){ timers.forEach(clearTimeout); }

    var qs='url='+encodeURIComponent(url);
    if(fn) qs+='&first_name='+encodeURIComponent(fn);
    if(ln) qs+='&last_name='+encodeURIComponent(ln);
    if(em) qs+='&email='+encodeURIComponent(em);
    // The token instead of their details. Their email never goes in a URL.
    if(lead) qs+='&lead='+encodeURIComponent(lead);

    fetch('/audit?'+qs+'&_t='+Date.now(),{cache:'no-store'}).then(function(r){return r.text();}).then(function(html){
      stop();
      for(var i=1;i<=STEPS;i++) setStep(i,'DONE');
      bar.style.width='100%';
      setTimeout(function(){
        proc.classList.remove('on');
        result.innerHTML=html;
        // A real report replaces the pitch. Anything else (a site we could not load, say) leaves the
        // form on screen so they can try another address straight away.
        busy=false;
        if(result.querySelector('.report')){ window.scrollTo(0,0); return; }
        document.body.classList.remove('webhead-hide');
        result.scrollIntoView({block:'start'});
      },450);
    }).catch(function(){
      stop();
      proc.classList.remove('on');
      document.body.classList.remove('webhead-hide');
      busy=false;
      window.location.href='/website?'+qs;
    });
  });
});
</script>
"""


# HubSpot is the database and the sender for every lead: the Buying Triggers sign-up and the
# website audit. Each push is two writes, the contact then a note, in a daemon thread, logged on
# failure and never allowed to touch what the coach sees. The lead is in our own database before
# either runs, so nothing is lost if HubSpot is down.

def _hubspot_audit(email, first_name, domain, headline, score, salespage_url):
    """A finished website audit. Tick "Website Audit" on the contact and put the headline we read,
    the score they saw and the sales page link on the timeline as one note."""
    try:
        cid = _hubspot.upsert_contact(email, first_name, lead_magnet=_hubspot.LEAD_MAGNET_AUDIT)
        if cid:
            _hubspot.create_audit_note(cid, domain, headline, score, salespage_url)
    except Exception as e:
        print(f"[hubspot] audit push failed: {type(e).__name__}: {e}", flush=True)


def _hubspot_signup(token, email, first_name, answers, offered):
    """Create or update the contact, then put the three answers on its timeline as one note. The
    ids come back onto the lead row so the note can be rewritten when the coach picks a market."""
    try:
        cid = _hubspot.upsert_contact(email, first_name)
        if not cid:
            return
        update_trigger_lead(token, hubspot_contact_id=str(cid))
        nid = _hubspot.create_note(cid, answers, _matcher.QUESTIONS, offered=offered)
        if nid:
            update_trigger_lead(token, hubspot_note_id=str(nid))
    except Exception as e:
        print(f"[hubspot] signup push failed: {type(e).__name__}: {e}", flush=True)


def _hubspot_chosen(token):
    """The coach picked a card. Rewrite the note with the market on it. If the sign-up thread has
    not finished yet, or failed, this does the whole job itself."""
    try:
        lead = get_trigger_lead(token) or {}
        answers = {k: lead.get(k, "") for k in _matcher.KEYS + ["q_more"]}
        try:
            offered = _json.loads(lead.get("offered") or "[]")
        except Exception:
            offered = []
        market = lead.get("niche_match", "")
        if lead.get("hubspot_note_id"):
            if _hubspot.update_note(lead["hubspot_note_id"], answers, _matcher.QUESTIONS, market, offered):
                return
        cid = lead.get("hubspot_contact_id") or _hubspot.upsert_contact(lead.get("email", ""),
                                                                         lead.get("first_name", ""))
        if not cid:
            return
        update_trigger_lead(token, hubspot_contact_id=str(cid))
        nid = _hubspot.create_note(cid, answers, _matcher.QUESTIONS, market, offered)
        if nid:
            update_trigger_lead(token, hubspot_note_id=str(nid))
    except Exception as e:
        print(f"[hubspot] chosen push failed: {type(e).__name__}: {e}", flush=True)


# Every reflection costs a model call, and the endpoint is open to anyone with a browser. A coach
# needs at most nine (three questions, a nudge each, a retype each). This holds each address to a
# modest number per ten minutes and answers the rest with an empty reflection, which the page treats
# as "nothing to say, carry on", so a real coach behind a shared address is never shown an error.
_REFLECT_HITS = {}
_REFLECT_LOCK = threading.Lock()
REFLECT_LIMIT = 40
REFLECT_WINDOW = 600


def _reflect_allowed(ip):
    now = time.time()
    with _REFLECT_LOCK:
        hits = [t for t in _REFLECT_HITS.get(ip, []) if now - t < REFLECT_WINDOW]
        if len(hits) >= REFLECT_LIMIT:
            _REFLECT_HITS[ip] = hits
            return False
        hits.append(now)
        _REFLECT_HITS[ip] = hits
        if len(_REFLECT_HITS) > 5000:            # a flood of addresses must not grow this forever
            for k in [k for k, v in _REFLECT_HITS.items() if not v or now - v[-1] > REFLECT_WINDOW]:
                _REFLECT_HITS.pop(k, None)
    return True


def sev_class(v):
    return "crit" if v < 3.5 else "warn" if v < 6 else "good"

# Bold the "we won't hand you a line to copy" line in the fallback headline critique (David's ask). Runs AFTER
# html.escape, and the phrase has no HTML-special characters, so a plain replace is safe.
_EMPH_PHRASES = [
    "We’re not going to hand you a line to copy, that would just be our guess",
]
def emph(escaped_html):
    for p in _EMPH_PHRASES:
        if p in escaped_html:
            escaped_html = escaped_html.replace(p, "<b>" + p + "</b>")
    return escaped_html

# Long AI-written blocks can run 7+ lines deep as one wall of text. David's readability rule: after
# ~4 lines there must be a gap. At our ~62ch measure, 4 lines ≈ 260 characters, so regroup whole
# sentences into <p> chunks under that budget. Words are untouched — only paragraph breaks added.
_SENT_RE = re.compile(r"(?<=[.!?])\s+")
def para_split(text, max_chars=260):
    text = (text or "").strip()
    if not text:
        return ""
    chunks, cur = [], ""
    for s in _SENT_RE.split(text):
        if cur and len(cur) + len(s) + 1 > max_chars:
            chunks.append(cur)
            cur = s
        else:
            cur = (cur + " " + s).strip()
    if cur:
        chunks.append(cur)
    return "".join(f"<p>{html.escape(c)}</p>" for c in chunks)

# What we check, plain, buyer-focused, so they know it's quick and what's coming.
# HARD RULE (David): this list must match the criteria the report actually details below —
# one item per DISPLAY_CRIT entry, in the same order. If the taxonomy changes, change this too.
CHECKLIST = [
    "Whether a stranger gets it <b>in five seconds</b>",          # clarity_5sec
    "Whether it's instantly clear <b>who you help</b>",           # specificity
    "Whether a visitor sees <b>their own problem</b> on the page",# symptom_resonance
    "Whether there's <b>proof</b> you can deliver",               # proof_cred
    "Whether your <b>offer</b> is clear",                         # offer_clarity
    "Whether there's <b>one obvious next step</b>",               # next_step
    "How easy it is to <b>take the first step</b>",               # friction
    "Whether saying yes feels <b>safe</b>",                       # shield
]

# Constructive verdicts, no harsh one-word labels
VERDICTS = {
    "strong": "Strong. Anyone who arrives gets it fast, and you're ahead of the field.",
    "decent": "Nearly there. A few clear fixes, and more of the people who do come would get in touch.",
    "weak": "Not working hard enough yet. When someone arrives on your page, they can't quickly tell it's for them, so they leave.",
    "poor": "Right now, when someone arrives on your page, they can't quickly tell that you're the one who can help them, so they don't get in touch.",
}


def overall_copy(clarity, tier, in_top_tier):
    """The three lines of the overall-score box — VERDICT, STANDING (den) and GAP — all derived from the SAME two
    facts so they can NEVER contradict each other: does the page read fast (the 5-second CLARITY score is the only
    thing that decides whether a stranger can tell who it's for), and how it ranks overall (tier / top-tier).
    ONE rule, obeyed by all three lines: if it reads fast we never say 'they can't tell it's for them'; if it doesn't
    we never say 'gets it fast'. Returns (verdict, den_line, gap_line). Pure + unit-tested across every combination."""
    reads_fast = clarity is not None and clarity >= 6
    if reads_fast:
        # A stranger CAN tell who this is for, fast. The only thing left to fix is turning that into action — never clarity.
        if tier == "strong":
            return (
                "Strong. A visitor gets who you help fast, and you're ahead of the field.",
                "You're in the top few coaching homepages we've read. The notes below are the final polish.",
                "<p>A visitor here gets it fast, and your page reads like the answer to a problem. That's rare. The "
                "notes below are where the last few clients are hiding.</p>")
        if tier == "decent":
            return (
                "Nearly there. A visitor gets who you help fast, so the gaps below are what stand between you and a "
                "page that turns readers into enquiries.",
                "You're ahead of most coaching homepages we've read. Close the gaps below and more of the people who "
                "land here get in touch.",
                "<p>A visitor gets who you help fast, which most coaching pages never manage. What's left is turning "
                "that recognition into action, and the notes below show where it leaks, usually the proof a stranger "
                "can check, or no way to catch the ones who aren't ready to book yet.</p>")
        # Reads fast, but weak/poor overall: the message LANDS, yet real gaps (thin proof, no opt-in, hazy offer) cost
        # clients. We say exactly that — never 'they can't tell it's for them', which would contradict the clear score.
        return (
            "A visitor can tell who you help, and quickly, so that part works. What's costing you clients sits below: "
            "real gaps a potential client trips on before they act.",
            "You read more clearly than most coaching homepages. But clear isn't the same as convincing, and the gaps "
            "below are where the clients slip away.",
            "<p>Your page does the hard part, a stranger gets who it's for. But getting it and acting on it are two "
            "different things. Without strong proof they can check, and without a way to catch the ones who aren't "
            "ready to book yet, they read, nod, and leave.</p>"
            "<p>The notes below are exactly where that happens, and what to do about it.</p>")
    if in_top_tier:
        # Doesn't read fast, yet ranks top-tier (a strong booking / CTA / story propping up a weak headline). Ahead of
        # most, but the 5-second test still fails — so we say THAT, and never 'gets it fast'.
        return (
            "You're ahead of most coaching pages, but the first thing a stranger sees still doesn't tell them who it's "
            "for in five seconds, so people leave before they reach the good stuff.",
            "You're in the top few coaching homepages we've read. But that's a low bar, most are poor, and top few "
            "still isn't landing in five seconds. Your headline doesn't yet. That's what the notes below are for.",
            "<p>Here's the honest bit. You're already ahead of most coaching pages, and plenty on here works. But the "
            "first thing a stranger sees, your headline, doesn't tell them in five seconds who it's for or what you "
            "fix. So even here, people leave before they reach the good stuff.</p>"
            "<p>Ahead of most isn't the same as landing. Getting a stranger to think &lsquo;that's me&rsquo; in "
            "seconds isn't a headline you polish on your own. It's knowing their real problem in their own words, and "
            "that's the part you can't see from the inside.</p>")
    # Doesn't read fast, and behind the field: the 5-second test failing IS the headline problem. The verdict MUST be a
    # clarity-fail line here (never VERDICTS['strong']/['decent'], which claim 'gets it fast') — a not-fast page can
    # never say it reads fast, whatever the tier nominally is.
    return (
        VERDICTS["poor"] if tier == "poor" else VERDICTS["weak"],
        "Only about 1 in 10 coaching homepages score 6 or more. That's the difference between a page people scroll "
        "past and one that gets you enquiries and paying clients.",
        "<p>The best coaching homepages make a visitor think &lsquo;that's exactly my problem, and they can fix "
        "it&rsquo; within seconds. Yours doesn't yet, so a potential client looks, doesn't see themselves in it, and "
        "leaves to find someone who does.</p>"
        "<p>And getting a stranger to feel that isn't a headline you can polish on your own. It's knowing their real "
        "problem in their own words, and that's the part you can't see from the inside.</p>")

def usable_name(raw):
    """A first name we're willing to print INSIDE a sentence. The salespage drops the name mid-copy
    ('a fresh coat of paint, {fn}.'), so a stray keystroke reads as a typo in our own writing: a real
    record in the DB has first_name 'd', which renders 'a fresh coat of paint, d.'. Anything under two
    characters, or with no letters in it, falls back to the page's existing neutral 'Coach'."""
    n = (raw or "").strip()
    if len(n) < 2 or not any(c.isalpha() for c in n):
        return "Coach"
    # People type their name in lower case. Capitalise the first letter only, so 'david' reads right
    # mid-sentence without mangling a name that already carries its own capitals ('McDonald').
    return n[0].upper() + n[1:] if n.islower() else n


def _first_sentence(text, cap=280, sentences=2):
    """Opening sentences of an AI-written block, for the skim summary. TWO by default: the first is
    usually only the set-up ('Your headline reads X'), and the actual point arrives in the second.
    Splits on sentence ends so a decimal score ('4.6 out of 10') can never be cut in half."""
    t = (text or "").strip()
    if not t:
        return ""
    out = " ".join(_SENT_RE.split(t)[:sentences]).strip()
    if len(out) > cap:
        out = out[:cap].rsplit(" ", 1)[0].rstrip(",;:") + "…"   # literal …, so html.escape leaves it alone
    return out


def possibility_note(res):
    """The GOOD-NEWS beat of the summary sandwich (David's call): never a compliment about their copy,
    always POSSIBILITY built from the real market numbers. Two hard rules baked in:
    (1) framed as OPPORTUNITY ('a weak field is cheap to win'), never as reassurance ('everyone else is
        bad too'), which would breed complacency, and
    (2) TIER-SAFE — a coach already at the top of the field is never told they're 'not far from the top'.
    Numbers come from the audit constants, so this can never disagree with the scores."""
    if res.get("in_top_tier"):
        return (f"<b>Here's the good news.</b> {PCT_FAIL_5SEC}% of the coaching homepages we've read fail that "
                f"same five-second test, and you're already ahead of the field. That lead is your biggest asset, "
                f"and it grows the moment your words come from real buyer research instead of instinct.")
    # Distance measured from the DISPLAYED score, not the rounded integer the engine stores: a coach
    # reading "you scored 4.6, the best reach 5.7, you're 0.7 away" would spot the arithmetic instantly.
    try:
        _gap = max(round(TOP10_10 - float(res.get("score_10_display", res.get("score_10", 0))), 1), 0)
    except (TypeError, ValueError):
        _gap = res.get("gap_to_top", 0)
    _dist = (f"You're <b>{_gap} points</b> from the top of everything we've read, and closing that distance isn't "
             f"a rebuild or a bigger budget." if _gap else
             "And closing that distance isn't a rebuild or a bigger budget.")
    return (f"<b>Here's the good news.</b> {PCT_FAIL_5SEC}% of coaching homepages fail that same five-second test, "
            f"and the best ones we score only reach {TOP10_10} out of 10. This isn't a hard field to stand out in. "
            f"{_dist} It's a message that finally matches what your buyers are already thinking, and the coach who "
            f"gets there first takes the enquiries everyone else is leaking.")


# The list above reads like a to-do. This stops a coach thinking the checklist IS the cure. It isn't:
# every one of those fixes needs their buyer's real words, and that's the part you can't guess.
FIXES_CAVEAT = (
    '<div class="caveat"><p><b>But here\'s the catch. You probably feel sure you already know your client.</b> Maybe '
    'you do. But feeling sure and being right aren\'t the same thing, and you can\'t build a business on a hunch, '
    'even one you feel certain about.</p>'
    '<p>The words that make a stranger act are <b>their</b> words, not the ones you\'d reach for, and you can\'t '
    'pull those from your own head. Even done well, this was never a wording tweak. It\'s finding what your market '
    'actually buys, and why. That\'s the hard part. That\'s the part we do.</p></div>'
)


def render_result(res, first_name="", lead_token=""):
    if not res.get("ok"):
        return f'<div class="card"><p class="err">{html.escape(res.get("error",""))}</p></div>'
    if res.get("status") == "dead":
        return (f'<div class="card"><p class="dead">We couldn\'t load '
                f'<b>{html.escape(res["domain"])}</b> at all.</p><p>{html.escape(res["message"])}</p></div>')
    if res.get("status") == "blocked":
        shot = (f'<img src="{res["thumbnail"]}" alt="security check screenshot" '
                f'style="max-width:100%;border:1px solid #ddd;border-radius:8px;margin-top:12px">'
                if res.get("thumbnail") else "")
        return (f'<div class="card"><p class="dead">We couldn\'t read '
                f'<b>{html.escape(res.get("page_display") or res["domain"])}</b>.</p>'
                f'<p>{html.escape(res["message"])}</p>{shot}</div>')
    if res.get("status") == "not_coaching":
        shot = (f'<img src="{res["thumbnail"]}" alt="page screenshot" '
                f'style="max-width:100%;border:1px solid #ddd;border-radius:8px;margin-top:12px">'
                if res.get("thumbnail") else "")
        return (f'<div class="card"><p class="dead">'
                f'<b>{html.escape(res.get("page_display") or res["domain"])}</b> '
                f'doesn\'t look like a coaching or therapy website.</p>'
                f'<p>{html.escape(res["message"])}</p>{shot}</div>')
    if res.get("status") == "policy_page":
        shot = (f'<img src="{res["thumbnail"]}" alt="page screenshot" '
                f'style="max-width:100%;border:1px solid #ddd;border-radius:8px;margin-top:12px">'
                if res.get("thumbnail") else "")
        return (f'<div class="card"><p class="dead">We landed on a cookie or privacy page for '
                f'<b>{html.escape(res.get("page_display") or res["domain"])}</b>, not the real homepage.</p>'
                f'<p>{html.escape(res["message"])}</p>{shot}</div>')

    # Overall verdict colour aligned with Angelo's thumbs (David): green only at 7+, so a 6.5 never
    # shows a green number next to an unsure Angelo. Per-criterion chips/bars keep sev_class bands.
    try:
        _sd = float(res.get("score_10_display", res["score_10"]) or 0)
    except (TypeError, ValueError):
        _sd = float(res["score_10"])
    g = "crit" if _sd < 3.5 else "warn" if _sd < 7 else "good"
    ev = res["evidence"]
    cnt = f'{res.get("corpus_count", 10954):,}'   # the living count of coaching websites read
    # RULEBOOK §0: never claim "homepage" when a subpage was audited. Every personal claim below
    # that names their page uses this word, so it's right for both cases.
    _page_word = "homepage" if res.get("is_home", True) else "page"
    # The "who's really buying" step needs a vague-avatar example to push against. Pin it to THEIR OWN niche so a
    # leadership coach never reads a divorce-coach example and thinks "that's not me". Neutral fallback if unknown.
    _niche = ev.get("niche")
    # Raw niche words like "life" don't work as an adjective for "clients" ("life clients" is nonsense), so say
    # "life coaching clients", "leadership coaching clients", etc. Reads right for every niche.
    _niche_clients = f'{html.escape(_niche)} coaching clients' if _niche else 'clients'
    avatar_eg = (f'the vague avatar every coach gets handed, like &ldquo;{_niche_clients}, 35 to 55, '
                 f'who want to grow&rdquo;' if _niche else 'the vague avatar every coach gets handed')
    # Tie the file to the EXACT hole this page has: their weakest message score + their niche. Turns the CTA from
    # a generic upsell into "here's the fix for the specific wound we just showed you".
    # DAVID'S HOOK RULE: praise is earned, not defaulted. The candidates below are the criteria a Marketing
    # Intelligence File genuinely fixes. If ANY of them sits at 5/10 or under, the hook must name the weakest
    # one — never compliment Mind Reading while the page has a real message hole. The positive Mind-Reading
    # hook only shows when every candidate is 6+, i.e. there is truly nothing weak to point at.
    _HOLE = {"specificity": "who it's for", "clarity_5sec": "a stranger getting it in five seconds",
             "offer_clarity": "showing what you actually fix",
             "symptom_resonance": "describing the problem in your buyer's own words"}
    _sc = res.get("scores", {})
    _weak = min(_HOLE, key=lambda k: _sc.get(k, 99))
    hole_phrase, hole_score = _HOLE[_weak], _sc.get(_weak, 0)
    _mr_score = _sc.get("symptom_resonance", 0)
    niche_word = f'{_niche_clients} '   # "life coaching clients " / "clients " — used as "the real words your {…}use"
    steps_btn = (f'Show me how it works for {html.escape(_niche)} coaches &rarr;' if _niche
                 else 'Show me how it&rsquo;d work for me &rarr;')
    # Carry the coach's identity into the offer page. The domain is the DB key to everything we saved
    # (name, score, tokens, screenshot), so as long as it rides in the URL, every page downstream can
    # look the full record up — no other parameters needed.
    _offer_href = ("/salespage?domain=" + _url_quote(res.get("domain", ""), safe="")
                   if res.get("domain") else "/salespage")
    # And the token, when we have one. The domain alone loses the thread for a coach who came
    # through the funnel: it finds the audit, but not the person, their market or their profile.
    if lead_token:
        _offer_href += ("&" if "?" in _offer_href else "?") + "lead=" + _url_quote(lead_token, safe="")

    # scope: make it unmistakable we looked at the homepage only, + date
    scope = (f'<div class="scope">{html.escape(res["scope_note"])} '
             f'<span class="date">Analysed {html.escape(res["analysed_on"])}.</span></div>')

    # Verdict, standing and gap all come from ONE function driven by the same two facts (clarity + tier/top-tier), so
    # they can never disagree — see overall_copy(). Unit-tested across every (clarity, tier, top-tier) combination.
    _clar = (res["comparison"].get("clarity_5sec") or {}).get("you")
    verdict, den_line, gap_line = overall_copy(_clar, res.get("tier"), res.get("in_top_tier"))

    # Thumbnail: Playwright base64 or the /screenshots/ microlink path — whichever the /audit handler filled.
    # When BOTH failed, show Angelo instead of dead white space, so the layout never has an unexplained hole.
    thumb = (f'<img class="thumb" src="{res["thumbnail"]}" alt="Your homepage">' if res.get("thumbnail")
             else '<div class="thumb" style="display:flex;flex-direction:column;align-items:center;'
                  'justify-content:center;padding:26px 0;background:var(--surface);border:1px solid var(--line);'
                  'border-radius:10px"><img src="/angelo.png" alt="Angelo" '
                  'style="width:64px;height:auto;opacity:.55;margin-bottom:10px">'
                  '<div style="font-size:13px;color:var(--muted)">Screenshot unavailable — the words below are what count.</div></div>')

    # Headline block. Two things matter here, for different reasons: the biggest words a visitor reads
    # first (what we analyse), and the <h1> tag Google reads first (an SEO finding when they're not the same).
    quotes = ""
    if ev["headline"]:
        quotes += ('<div class="meta">This is the biggest text on your page, so it\'s the first thing a stranger\'s '
                   'eye goes to. We\'re taking it as your main headline:</div>')
        quotes += f'<div class="q">{html.escape(ev["headline"])}</div>'
        quotes += ('<div class="meta">Read it the way a stranger would, someone who\'s never heard of you. '
                   'Does it tell them <b>who you help</b>? Does it tell them <b>what changes for them</b>? '
                   'That\'s all a headline has to do.</div>')
    if ev.get("headline_differs_from_h1") and ev.get("h1_tag"):
        quotes += ('<div class="meta" style="margin-top:14px">There\'s a second headline on your page. People don\'t '
                   'see it, but Google does. It\'s called the <b>H1 tag</b>. On your page it isn\'t that big line. '
                   'It\'s this:</div>')
        quotes += f'<div class="q sm">{html.escape(ev["h1_tag"])}</div>'
        quotes += ('<div class="meta">So you\'ve got two headlines doing two jobs. The big one, the one a human reads '
                   'first, has to grab a stranger in a second. The H1 tag is what Google leans on to work out what '
                   'you do. Worth a look: does yours describe the problem people are searching for, or is it a '
                   'slogan or a brand line?</div>')
    elif not ev.get("h1_tag"):
        quotes += ('<div class="meta" style="margin-top:14px">There\'s a second headline Google reads first, called '
                   'the <b>H1 tag</b>. We couldn\'t find one on your page. That\'s worth fixing on its own.</div>')
    if ev["subheadings"]:
        subs = "".join(f'<div class="q sm">{html.escape(s)}</div>' for s in ev["subheadings"][:4])
        quotes += f'<div class="meta" style="margin-top:12px">The section headings we found on the page:</div>{subs}'
    # Always prompt them to read their own headings back — as a question, framed around the MARKET, not a verdict.
    if ev["subheadings"]:
        quotes += ('<div class="fault">Read those headings back like a stranger would. Do they name your buyer\'s '
                   '<b>problem</b>? Do they name how you fix it? Now the big one: is that how your <b>market</b> sees '
                   'it too, in their words? And is it something they\'ll pay to fix? It can all make sense to you '
                   'but not to them.</div>')

    evidence_html = (
        f'<div class="ev"><div class="ev-head"><div class="h"><span class="secnum">Section 1 of 4</span>What we read on your {_page_word}: {html.escape(ev.get("page_display") or ev["domain"])}</div>'
        f'<img class="sec-angelo" src="/angelo_reading.png" alt="Angelo reading your page"></div>'
        f'{thumb}{quotes}</div>'
    )

    # --- the signature finding: whose words are these? (never a verdict on whether it sells) ---
    v = res.get("voice", {})
    coach_terms = ", ".join(f"&lsquo;{html.escape(t)}&rsquo;" for t in v.get("coach_terms", [])) or "coach language"
    first_coach = html.escape(v.get("coach_terms", ["clarity"])[0]) if v.get("coach_terms") else "clarity"
    if v.get("leaning") == "expert":
        voice_html = (
            '<div class="voice"><h4><span class="secnum">Section 3 of 4</span>Whose words are these? Yours, or your buyer\'s?</h4>'
            f'<p>On your {_page_word} you reach for coach words like {coach_terms}. They\'re good words. But they\'re '
            '<b>your</b> words, not your customer\'s.</p>'
            '<p>Right now you\'re talking expert to expert. Another coach would read this and understand you easily. '
            'But your buyer isn\'t another expert. <b>They still have the problem.</b> They need you to talk '
            '<b>expert to buyer</b>.</p>'
            f'<p>Picture the person you help, lying awake at night, worried. <b>What do they type into Google?</b> Probably '
            f'not &lsquo;{first_coach}&rsquo;. More likely something real. A career coach\'s buyer might type '
            '<span class="qchip">&ldquo;I keep getting passed over at work&rdquo;</span>. A health coach\'s buyer might type '
            '<span class="qchip">&ldquo;why am I tired all the time&rdquo;</span>. '
            'Your buyer has their own version, in their own words.</p>'
            '<p>You talk like the expert who fixed the problem. They talk like someone who still has it. Those are two '
            'different languages.</p>'
            f'<p class="statpane">And hardly any coaches get this right. We looked at <b>{cnt}</b> coaching websites. Only about '
            f'<b>1 in {BUYER_VOICE_1_IN}</b> use their customer\'s words. The other <b>{PCT_NOT_BUYER_VOICE}%</b> sound just like this page does.</p>'
            '<p>That\'s good news for you. Nearly every coach sounds the same, so people can\'t tell them apart. Use '
            'the words your customers actually use, and <b>you stand out straight away</b>. You become <b>the coach who '
            'understands them</b>.</p>'
            '<p>And there\'s a bigger catch. Maybe you had this problem yourself once, and got through it. Maybe '
            'you\'ve helped a few people do the same. That feels like proof. But it\'s just a handful of people. It '
            'doesn\'t tell you there are <b>enough others out there who\'ll pay for exactly this</b>, said in exactly these '
            'words.</p>'
            '<p>And when your whole page is built on your own story and your own view, the people you want to reach '
            'don\'t feel understood. They don\'t feel you get them, so they move on to another coach, one who feels '
            'like they understand them better.</p>'
            '<p>You can\'t see your own blind spot, and you can\'t guess what your customers are really thinking. '
            'Finding it takes real digging into who is buying, and why. It isn\'t a five-minute rewrite. It isn\'t a '
            'weekend job either. <b>The words you need aren\'t in your own head to find.</b></p></div>')
    elif v.get("leaning") == "customer":
        voice_html = (
            '<div class="voice good"><h4><span class="secnum">Section 3 of 4</span>You\'re speaking your buyer\'s language</h4>'
            f'<p>Here\'s something you\'re doing well. Your {_page_word} talks about the problem in words your customer '
            'would actually use, not just coach words.</p>'
            f'<p>That\'s rarer than you\'d think. Of the {cnt} coaching sites we scored, only about 1 in {BUYER_VOICE_1_IN} do this. The '
            f'other {PCT_NOT_BUYER_VOICE}% talk like the expert. You sound more like the person with the problem, and <b>that\'s a real edge</b>. '
            'Keep using the real words your clients say.</p></div>')
    else:
        voice_html = (
            '<div class="voice"><h4><span class="secnum">Section 3 of 4</span>Whose words are these? Yours, or your buyer\'s?</h4>'
            f'<p>Your {_page_word} mixes your words with your customer\'s words.</p>'
            '<p>The closer you get to how your customer really talks, the words they\'d use for their own problem, the '
            'more of them will get in touch instead of just nodding and leaving.</p>'
            '<p>And that\'s harder than it sounds. You know your work so well that you\'ve forgotten how your customer '
            'talks about it. <b>Finding their real words takes proper digging, not a quick rewrite.</b></p></div>')

    strength_html = (f'<div class="strength">✓ <b>What you\'re doing right:</b> {html.escape(res["strength"])}</div>'
                     if res.get("strength") else "")

    pricing_html = (f'<div class="pricing">💷 <b>A note on pricing.</b> {html.escape(res["pricing_note"])}</div>'
                    if res.get("pricing_note") else "")

    rows = []
    # Render in the grouped, readable DISPLAY_CRIT order (opt-in -> focus -> booking sit together), not worst-first.
    for k in DISPLAY_CRIT:
        c = res["comparison"].get(k)
        if not c:
            continue
        info = res["notes"].get(k, {"pass": None, "note": ""})
        _def = html.escape(DEFINITIONS.get(k, ""))
        if c["you"] is None:                     # N/A: no bar, no red cross, an honest 'N/A'
            rows.append(
                f'<div class="barwrap na"><div class="barhead">'
                f'<div class="lbl"><span class="mark na"></span>{html.escape(LABELS[k])}</div>'
                f'<div class="vs" style="color:var(--muted);font-size:14px">N/A</div></div>'
                f'<div class="def">{_def}</div>'
                f'<div class="barnote">{para_split(info["note"])}</div></div>'
            )
            continue
        pct = c["you"] * 10
        mark = "ok" if info["pass"] else "no"
        # technical_health is shown but NOT part of the overall score, so it shows 'not counted', not a market gap.
        _mkt = 'not counted' if k == "technical_health" else f'market {c["market"]}'
        rows.append(
            f'<div class="barwrap {sev_class(c["you"])}"><div class="barhead">'
            f'<div class="lbl"><span class="mark {mark}"></span>{html.escape(LABELS[k])}</div>'
            f'<div class="vs"><span class="chip {sev_class(c["you"])}">{c["you"]}<span class="den">/10</span></span>'
            f'<span class="mkt">{_mkt}</span></div></div>'
            f'<div class="track"><div class="fill {sev_class(c["you"])}" style="width:{pct}%"></div></div>'
            f'<div class="def">{_def}</div>'
            f'<div class="barnote">{para_split(info["note"])}</div></div>'
        )
    cr = res["critique"]
    fixes = "".join(f"<li>{para_split(f)}</li>" for f in cr["top_fixes"])
    ai = ('<span class="badge">AI diagnosis</span>' if res["ai_powered"]
          else '<span class="badge">add API key for AI</span>')
    # Greet the coach by name when the form gave us one. Falls back cleanly to the old opener.
    _greet = f'{html.escape(first_name.strip())}, we' if first_name.strip() else 'We'
    # Beckoning Angelo: the bubble in the artwork is blank; the words are HTML overlaid on it, so
    # each placement speaks its own personalised line (clean fallback when we have no name).
    _fn = html.escape(first_name.strip()) if first_name.strip() else ""
    # Personalised gold button in the pitch block (David): Angelo-voice, coach's name in the label.
    _mid_btn = (f'{_fn}, let me show you what a buyer actually wants &rarr;' if _fn
                else 'Let me show you what a buyer actually wants &rarr;')
    _bub_end = (f'Come on, {_fn}. Let me show you.' if _fn else 'Come on. Let me show you.')
    def _angelo_speaks(text, href):
        return (f'<a class="cta-angelo-wrap" href="{href}">'
                f'<img class="cta-angelo" src="/angelo_cta.png" alt="Angelo: {text}">'
                f'<span class="bubble-txt">{text}</span></a>')
    opener = (f'<h2 class="sec-h">The deep dive</h2>'
              f'<div class="analysed"><p>{_greet} can tell in a few seconds what a potential client thinks when they arrive on your '
              f'page. We\'ve watched it go right and wrong on thousands of coaching sites.</p>'
              f'<p>We looked at '
              f'<b>{html.escape(ev.get("page_display") or ev["domain"])}</b>, scored it against all <b>{cnt}</b> of '
              f'them, and the screenshot below is your real page, not a template. Here\'s what we found.</p></div>')
    media = (f'<div class="media">🎬 {html.escape(res["media_note"])}</div>' if res.get("media_note") else "")
    popup = (f'<div class="media">🚫 {html.escape(res["popup_note"])}</div>' if res.get("popup_note") else "")
    reframe = ('<div class="reframe"><p>You\'ve probably had a website audit before. This isn\'t that. '
               'This isn\'t about how good your website <i>looks</i>. Forget the design for a minute.</p>'
               '<p>A stranger arrives on your page. In a few seconds they decide one thing about you: '
               '<b>&ldquo;can this person fix my problem?&rdquo;</b> If the answer isn\'t a clear yes, they leave. '
               'And you never even knew they were there.</p>'
               f'<p>We read {cnt} coaching homepages, and <b>{PCT_FAIL_5SEC}% fail that '
               'test.</b> The checks below show what\'s going wrong. The real reason is simpler: '
               '<b>the words on your page aren\'t the words your buyer uses in their own head.</b></p></div>')
    checklist_html = (
        '<div class="checklist"><div class="h">What we have looked at (detailed below)</div><ul>'
        + "".join(f"<li>{c}</li>" for c in CHECKLIST)
        + '</ul><div class="foot">You have the score already. Below is <b>the reason behind every part of it</b>, '
          'and what to do about it.</div></div>'
    )

    # Angelo's verdict image (David's rule): under 5 = thumbs down, 5-6 = unsure, 7+ = thumbs up.
    _verdict_img = ("angelo_down.png" if _sd < 5 else "angelo_unsure.png" if _sd < 7 else "angelo_up.png")
    score_reveal = (
        f'<div class="reveal {g}"><div class="h"><span class="secnum">In summary</span>Your overall score</div>'
        '<div class="grade">'
        f'<div class="num {g}">{res.get("score_10_display", res["score_10"])}<span class="den">/10</span></div>'
        f'<div><div class="verdict">{verdict}</div>'
        f'<div class="den">{den_line}</div></div>'
        f'<img class="verdict-img" src="/{_verdict_img}" alt="Angelo&rsquo;s verdict">'
        '</div>'
        f'<div class="gap" style="margin-top:14px">{gap_line}</div>'
        f'<div class="honest">A word on your {res.get("score_10_display", res["score_10"])}/10. We\'re not marking you down to make a sale. Every '
        'homepage gets scored the same way, against the same potential clients, and we call it exactly as we see it. A low '
        'number isn\'t us being harsh on you. It just shows how far the page is from where your buyers already are. '
        'What you do about it is up to you.</div></div>'
    )

    # ONE ask, repeated. Our own rulebook counts the SAME job repeated as one CTA (it's competing,
    # different asks that score a page down), so every button on this report is identical in
    # wording and destination.
    def _cta_block():
        return f'<div class="cta-inline"><a class="cta-btn" href="{_offer_href}">{_mid_btn}</a></div>'

    def _mid_cta():
        """The same ask between sections, as an outline button with room around it, so it does not
        shout over the section underneath. The filled red stays for the summary and the close."""
        return f'<div class="cta-inline mid"><a class="cta-btn ghost" href="{_offer_href}">{_mid_btn}</a></div>'

    def _next(label, title):
        """The hand-over between two parts of the report: a rule, where you are, and what is next."""
        return (f'<div class="rnext"><span class="rn-l">{label}</span>'
                f'<span class="rn-t">{title}</span></div>')

    # PART 1 — THE VERDICT. The whole report in one card for skim readers, in David's
    # bad / good / bad order, with the first CTA inside it. The score is stated here rather than
    # saved for the end: a reader who skims must still leave knowing the number and the next step.
    _score_disp = res.get("score_10_display", res["score_10"])
    # Their own page, right at the top of the verdict: proof this is about THEM, not a template.
    # Cropped to the top of the shot on purpose — the first screen is the part being judged.
    _sum_shot = (f'<img class="sum-shot" src="{res["thumbnail"]}" alt="Your {_page_word}">'
                 if res.get("thumbnail") else "")
    _report_head = (f'{_fn}, your report is ready.' if _fn else 'Your report is ready.')
    summary_html = (
        f'<div class="sec verdict-card {g}">'
        f'<span class="secnum">Part 1 of 3: the quick summary</span>'
        f'<h2 class="sum-h">{_report_head}</h2>'
        f'<p class="sec-lede">This is the quick summary. If you read nothing else, read this. The full version '
        f'comes straight after it.</p>'
        f'{_sum_shot}'
        f'<div class="grade">'
        f'<div class="num {g}">{_score_disp}<span class="den">/10</span></div>'
        f'<img class="verdict-img" src="/{_verdict_img}" alt="Angelo&rsquo;s verdict">'
        f'</div>'
        f'<div class="sum-verdict">{verdict}</div>'
        f'<div class="sum-row"><div class="k">The biggest thing in the way</div>'
        f'<p>{emph(html.escape(_first_sentence(cr["headline_problem"])))}</p></div>'
        f'<div class="sum-good">{possibility_note(res)}</div>'
        f'<div class="sum-row"><div class="k">What it&rsquo;s costing you</div>'
        f'<p>{html.escape(_first_sentence(cr["why_it_costs_clients"]))}</p></div>'
        f'<div class="sum-next"><b>That\'s the quick version.</b> The full report is below: what we read on '
        f'your {_page_word}, every score with the reason behind it, then what to do about it.</div>'
        f'{_cta_block()}'
        f'</div>'
    )

    if hole_score > 5:
        hook_html = (
            f'<div class="hook good"><span class="hl">Your {_page_word} scored a strong <span class="sc">{_mr_score}/10</span> on Mind Reading.</span> '
            f'This means your instincts are lightyears ahead of the market average. However, maintaining that accuracy '
            f'across all your outbound copy, emails, and ads without a continuous stream of hard consumer data is '
            f'exhausting. The Marketing Intelligence File scales what you are already doing right, for the '
            f'{niche_word}you want more of.</div>'
        )
    else:
        hook_html = (
            f'<div class="hook"><span class="hl">Your {_page_word} scored <span class="sc">{hole_score}/10</span> on {hole_phrase},</span> not '
            f'because you don&rsquo;t know your clients, but because it&rsquo;s written in your words, not the words '
            f'a potential client uses in their own head. Getting those exact words, the ones your {niche_word}really use, '
            f'is the whole game.</div>'
        )

    _n1 = _next("Next", f"Section 1 of 4: what we read on your {_page_word}") if evidence_html else ""
    _n3 = _next("Next", "Section 3 of 4: whose words are these?") if voice_html else ""
    return f"""<div class="report" data-sites="{cnt}">
      {summary_html}
      {_next("Part 2 of 3", "The full report")}
      <div class="sec">
      {opener}
      {reframe}
      {checklist_html}
      </div>
      {_n1}
      {scope}
      {media}
      {popup}
      {evidence_html}
      {_next("Next", "Section 2 of 4: your scores, one by one")}
      <div class="sec">
      <h3 class="scores-h"><span class="secnum">Section 2 of 4</span>Your scores, one by one</h3>
      <p class="sec-lede">Here is every score, with the reason behind it. A green tick means it's working for you. A red cross means it's costing you clients.</p>
      <div>{''.join(rows)}</div>
      </div>
      {_mid_cta()}
      {strength_html}
      {pricing_html}
      {_n3}
      {voice_html}
      {_next("Next", "Section 4 of 4: what a visitor sees")}
      <div class="diag">
        <h3><span class="secnum">Section 4 of 4</span>What a visitor sees{ai}</h3>
        <div class="row"><div class="k">The biggest thing in the way</div>{emph(para_split(cr['headline_problem']))}</div>
        <div class="row"><div class="k">What it's costing you</div>{para_split(cr['why_it_costs_clients'])}</div>
        <div class="row"><div class="k">The obvious fixes</div><ol class="fixlist">{fixes}</ol>{FIXES_CAVEAT}</div>
        <div class="row"><div class="k">Bottom line</div><div class="verdict-note">{para_split(cr['money_left_on_table'])}</div></div>
      </div>
      {_mid_cta()}
      {_next("Part 3 of 3", "Where that leaves you, and what to do about it")}
      {score_reveal}
      <div class="taste">
        <div class="th">Here's the whole game, in two examples from the coaching world:</div>
        <div class="grid">
          <div class="lbl">Career coach</div>
          <div class="cw">&ldquo;I help professionals reach their full potential and find alignment.&rdquo;</div>
          <div class="lbl b">Her buyer, 11pm</div>
          <div class="bw">&ldquo;how do I quit my job without throwing away my salary.&rdquo;</div>
          <div class="dvd"></div>
          <div class="lbl">Health coach</div>
          <div class="cw">&ldquo;I help you become the healthiest, happiest version of yourself.&rdquo;</div>
          <div class="lbl b">Her buyer, 6am</div>
          <div class="bw">&ldquo;why do I start every diet on Monday and quit by Friday.&rdquo;</div>
        </div>
        <div class="kick">Same person, two languages. Whatever you coach, the one who writes the second line gets the call.</div>
      </div>
      <div class="cta">
        <div class="cta-h">So what do your buyers actually want?</div>
        {hook_html}
        <p>You've probably worked hard on this already. Rewritten the page, paid a designer, done the course, maybe
        hired a coach. And you know your clients, you've coached plenty of them.</p>
        <p>But your {_page_word} has to win over the people who aren't your clients yet. Cold strangers, deciding in five
        seconds, who've never heard of you. What's in their head before they meet you is the hard part, and no one
        sees the whole market from inside their own business.</p>
        <p>So here's what we make you: a <b>Marketing Intelligence File</b>. In plain English, it's everything we can
        find out about the person you're really selling to, pulled from thousands of real buyers, not just the handful
        you've worked with:</p>
        <img class="mi-img" src="/angelo_file.png" alt="Angelo with your Marketing Intelligence File">
        <ul>
          <li>the exact words your {niche_word}use for their problem</li>
          <li>the fears that hold them back</li>
          <li>the desires that make them pick up the phone</li>
          <li>what they'll pay to fix, and what they won't</li>
        </ul>
        <p>This isn't a rewrite of your website, and it isn't about swapping a few words. It's the understanding
        underneath them. Because right now, a potential client arrives on your page, feels nothing, and leaves for a
        coach whose words happen to fit. That won't change on its own.</p>
        <p>It isn't for everyone. If you already know the whole market better than they know themselves, you don't
        need it. If you want that edge, this is where it comes from.</p>
        <p class="curi">There's one thing your buyer wants that you've never put into words. It's the reason they pick
        one coach over another.</p>
        <div class="btnwrap"><a class="cta-btn" href="{_offer_href}">{_mid_btn}</a></div>
      </div>
      <div class="steps">
        <div class="steps-h">So how do you fix it?</div>
        <p>You have seen the problem. Here is the way out, step by step.</p>
        <ol class="steplist">
          <li><b>We find out what makes people want to invest in you.</b> Not {avatar_eg}. We find the real person and the exact burning problem
          they will pull out their wallet to fix. We go deep into your market: how they talk about the problem,
          how they buy, when they buy, and what finally makes them pay.
          <span class="ben">So you are talking to the people who actually buy, not a vague avatar.</span></li>
          <li><b>We uncover how your market lives and buys.</b> We do not estimate. Our research maps out exactly
          how your target audience describes their day, what empty promises they are tired of hearing, and the exact
          language that causes them to click &lsquo;buy.&rsquo;
          <span class="ben">So your marketing says what they are already thinking, and they feel understood.</span></li>
          <li><b>You get it all in your Marketing Intelligence File.</b> This is the exact data map you have been
          missing. No more staring at a blank page wondering what to write. Your website, your posts, and your
          emails will finally say exactly what your buyer is already thinking.
          <span class="ben">So everything you put out pulls the same way, not a different message in every place.</span></li>
        </ol>
        <p class="steps-foot">When your marketing sounds like your buyer, more of the right people get in touch, and more of them buy. More clients, the right ones, and the growth to reach your next level.</p>
        <a class="cta-btn" href="{_offer_href}">{steps_btn}</a>
        {_angelo_speaks(_bub_end, _offer_href)}
      </div>
    </div>"""


# ============================================================================
#  THE OFFER PAGE  (/offer), separate, trackable landing page for retargeting.
#  DRAFT COPY, David to refine. Payment/checkout not wired yet.
#  <<< Meta Pixel / Google tag goes in the <head> here once you have the IDs. >>>
# ============================================================================
OFFER_PAGE = """<!doctype html><html lang="en-GB"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>The Marketing Intelligence File</title>
<!-- RETARGETING: paste your Meta Pixel and/or Google tag here. A visit to /offer = a warm audience. -->
<style>""" + _brand.FONT_FACES + _brand.BRAND_TOKENS + _brand.CHROME_CSS + """
  *{box-sizing:border-box}
  body{margin:0;background:var(--paper);color:var(--ink);
    font-family:"Inter",-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;line-height:1.6}
  .wrap{max-width:760px;margin:0 auto;padding:44px 22px 80px}
  .eyebrow{font-family:"Inter",sans-serif;font-size:12px;letter-spacing:.16em;text-transform:uppercase;
    color:var(--accent-ink);font-weight:600}
  h1{font-family:var(--serif);font-weight:600;font-size:clamp(26px,3.6vw,44px);line-height:1.15;
    letter-spacing:-.02em;margin:.3em 0 .3em;text-wrap:balance}
  .lede{font-size:19px;color:var(--muted);margin:0 0 30px}
  h2{font-family:var(--serif);font-weight:600;font-size:clamp(19px,3.4vw,25px);line-height:1.3;
    margin:38px 0 14px;color:var(--ink)}
  p{margin:0 0 16px}
  .card{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:36px 32px;margin:24px 0;
    box-shadow:0 1px 3px rgba(11,19,43,.08)}
  @media(max-width:560px){.card{padding:26px 18px}}
  ul{margin:8px 0 0;padding-left:22px}
  li{margin:9px 0}
  li b{color:var(--accent-ink)}
  .built li{margin:12px 0}
  .cta{margin-top:34px;padding:40px 32px;background:var(--navy);color:var(--ivory);border-radius:16px;text-align:center}
  @media(max-width:560px){.cta{padding:28px 20px}}
  .cta h2{color:#fff;margin-top:0}
  .cta p{max-width:48ch;margin:0 auto 20px;color:var(--ivory);font-size:16px}
  .btn{display:inline-block;background:var(--cta);color:var(--cta-ink);text-decoration:none;font-weight:700;
    padding:16px 32px;border-radius:6px;font-size:16px}
  .btn:hover{background:var(--cta-h)}
  .note{font-size:13px;color:var(--ivory-dim);margin-top:14px}
  .back{display:inline-block;margin-bottom:24px;color:var(--accent-ink);text-decoration:none;font-size:14px}
</style></head><body data-domain="__DOMAIN__"><div class="wrap">
  <a class="back" href="/website">&larr; Back to your free audit</a>
  <div class="eyebrow">The Marketing Intelligence File</div>
  <h1>Your buyers are already telling you exactly what to say. You just can't hear it yet.</h1>
  <p class="lede">A deep-research file on the exact people you help, their real problem, the words they use,
  and what makes them buy, so your marketing finally speaks their language instead of yours.</p>

  <div class="card">
    <h2 style="margin-top:0">Why you can't just do this yourself</h2>
    <p>You know your work too well. You describe it like the expert who <i>solved</i> the problem, not the person
    still living it. That's why your marketing sounds right to you, and to other coaches, but slides straight past the
    people you're trying to reach. And you probably feel sure you've got your buyer figured out. Feeling sure and
    being right aren't the same thing. You have to hear your buyer in their own words, and that takes research,
    not a rewrite.</p>
  </div>

  <h2>What's actually in it</h2>
  <ul>
    <li><b>Who your buyer really is</b>, well past "women, 35&ndash;50".</li>
    <li><b>The exact words and phrases</b> they use for their problem, so you can use them back.</li>
    <li><b>The real problem behind the problem</b>, the thing they'll actually pay to fix.</li>
    <li><b>The triggers and fears</b> that turn a browser into a booking.</li>
    <li><b>Ready-to-use language</b> for your website, lead magnets, emails and social, all built around your
    buyer, not your theory.</li>
  </ul>

  <h2>Why it's not guesswork</h2>
  <p>We don't use templates and we don't guess. Your file is built from three things almost nobody has together:</p>
  <ul class="built">
    <li><b>Your answers</b>, the deep detail you give us about your work and your clients.</li>
    <li><b>Our analysis of 10,000+ real coaching websites</b>, what works, what's ignored, and where your
    competitors leave the door wide open.</li>
    <li><b>2,000 books people bought to fix their own problems.</b> Every book that sells is a vote. It shows what
    people struggle with, and why they'll pay to fix it. We've studied why each one works, and mapped it to your
    niche.</li>
  </ul>

  <div class="cta">
    <h2>Become the coach who "just gets it"</h2>
    <p>When your buyer reads their own words on your page, they stop asking about price. You become the obvious
    choice.</p>
    <p style="color:#cdd8d4;font-size:14px">We build every file by hand, so we only take a few on each month. And
    it's not for everyone. It's for the coach who's ready to hear what their buyer really thinks, even the bits
    that sting.</p>
    <a class="btn" href="#">Get my Marketing Intelligence File</a>
    <div class="note">[Draft page &middot; pricing &amp; secure checkout to be added]</div>
  </div>
</div></body></html>"""


# ============================================================================
#  THE SALES PAGE  (/salespage) — the personalised Marketing Intelligence File
#  pitch. Keyed off everything the audit stored in pipeline.db (raw_json), and
#  wearing the same design system as the report: navy/ivory/gold, Angelo blue,
#  Inter + Source Serif, chapter cards. Static, no animations.
#  Every personalised block degrades to "" (or a generic fallback) when the
#  page is opened with URL params only and there is no stored record.
# ============================================================================

# Plain string (not a template), so the CSS braces need no doubling.
_SALES_CSS = _brand.FONT_FACES + _brand.BRAND_TOKENS + _brand.CHROME_CSS + """
  *{box-sizing:border-box}
  html{background:var(--navy)}
  body{margin:0;background:var(--paper);color:var(--ink);
    font-family:"Inter",-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;line-height:1.6}
  .wrap{max-width:760px;margin:0 auto;padding:44px 22px 80px}
  h2{font-family:var(--serif);font-weight:600;font-size:clamp(19px,3.4vw,25px);margin:0 0 14px;line-height:1.3;color:var(--ink)}
  h3{font-weight:600;font-size:16px;margin:0 0 8px;color:var(--ink)}
  p{margin:0 0 14px;font-size:15px;line-height:1.65;color:var(--ink)}
  p:last-child{margin-bottom:0}
  .card{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:36px 32px;
    box-shadow:0 1px 3px rgba(11,19,43,.08);margin-bottom:28px}
  @media(max-width:560px){.card{padding:26px 18px}}
  .label{font-size:12px;letter-spacing:.14em;text-transform:uppercase;color:var(--accent-ink);font-weight:700;margin-bottom:12px}
  .section-eyebrow{font-size:12px;letter-spacing:.16em;text-transform:uppercase;color:var(--accent-ink);
    font-weight:700;margin-bottom:16px}
  .chip{display:inline-block;font-weight:700;font-size:15px;padding:3px 11px;border-radius:8px;line-height:1.3}
  .chip .den{opacity:.65;font-weight:600;font-size:12px}
  .chip.good{background:#EDF5F0;color:var(--good)}
  .chip.warn{background:#F8F3E7;color:var(--warn-ink)}
  .chip.crit{background:#F8EEEE;color:var(--critical)}

  /* ---------- sticky nav ---------- */
  .site-nav{background:var(--navy-deep);border-bottom:1px solid var(--navy-line);padding:0 28px;
    display:flex;align-items:center;gap:12px;height:58px;
    position:sticky;top:0;z-index:100}
  .site-nav img{height:36px;width:auto;display:block}
  .site-nav .brand-name{font-size:12px;font-weight:700;letter-spacing:.08em;
    text-transform:uppercase;color:var(--ivory);line-height:1.2}

  /* ---------- first fold (navy hero band) ---------- */
  .first-fold-section{background:var(--navy);color:var(--ivory);padding:60px 40px 56px}
  .ff-header{max-width:1100px;margin:0 auto 36px}
  .ff-eyebrow{font-size:12px;letter-spacing:.24em;text-transform:uppercase;
    color:var(--ivory-dim);font-weight:600;margin-bottom:18px}
  .ff-h1{font-size:clamp(26px,3.6vw,44px);font-weight:700;color:#fff;
    letter-spacing:-.02em;line-height:1.14;margin:0}
  .first-fold-inner{max-width:1100px;margin:0 auto;display:grid;
    grid-template-columns:1fr 1fr;gap:48px;align-items:center}
  @media(max-width:800px){.first-fold-inner{grid-template-columns:1fr;gap:32px}
    .first-fold-section{padding:44px 22px 48px}
    .ff-header{margin-bottom:24px}}
  .ff-body{font-size:16px;font-weight:300;color:var(--ivory);line-height:1.72;margin:0 0 16px}
  .ff-body:last-child{margin-bottom:0}
  .ff-body strong{color:var(--glow);font-weight:600}
  .ff-score{color:#fff;font-weight:700}
  .hook{max-width:1100px;margin:28px auto 0;padding:18px 20px;border-radius:8px;
    background:rgba(166,38,38,.16);border:1px solid rgba(198,90,90,.55);
    font-size:17px;line-height:1.55;font-weight:600;color:#fff}
  .hook.good{background:rgba(58,118,189,.16);border-color:rgba(127,169,221,.5)}
  .hook .sc{color:#fff;font-size:19px;font-weight:700}
  .hook .hl{color:var(--coral)}
  .hook.good .hl{color:var(--glow)}
  .hook .hl .sc{color:inherit}
  .steps-wrap{position:relative;display:block;width:min(860px,96%);margin:36px auto 0;
    container-type:inline-size}
  .steps-img{display:block;width:100%;height:auto}
  .step-lbl{position:absolute;display:flex;align-items:center;justify-content:center;text-align:center;
    font-weight:700;color:#141414;font-size:13px;font-size:2.1cqw;line-height:1.15}
  .step-lbl.s1{left:34%;top:46.5%;width:17%;height:22%;transform:rotate(-4deg)}
  .step-lbl.s2{left:55%;top:26.5%;width:18%;height:21%;transform:rotate(-2deg)}
  .step-lbl.s3{left:76.5%;top:6.5%;width:18%;height:22%}
  .ff-bridge{max-width:1100px;margin:32px auto 0;padding:0 0 8px}
  .ff-bridge p{font-family:var(--serif);font-size:19px;font-weight:500;color:var(--ivory);line-height:1.55;margin:0;
    border-top:1px solid var(--navy-line);padding-top:28px}
  .ff-right{display:flex;align-items:stretch}
  .screenshot-container{width:100%;border-radius:12px;
    background:var(--navy-card);border:1px solid var(--navy-line);
    box-shadow:0 16px 56px rgba(0,0,0,.35);
    overflow:hidden;min-height:340px;
    display:flex;align-items:center;justify-content:center}
  .screenshot-container img{width:100%;height:100%;object-fit:cover;object-position:top;
    display:block}
  .sc-placeholder{font-size:13px;color:var(--ivory-dim);text-align:center;
    padding:48px 24px;line-height:1.7}

  /* ---------- parser / tokens ---------- */
  .xray-box{margin:22px 0 0;display:grid;grid-template-columns:1fr 1fr;gap:14px}
  @media(max-width:560px){.xray-box{grid-template-columns:1fr}}
  .xray-panel{border-radius:11px;overflow:hidden;border:1px solid var(--line)}
  .xray-panel.before{border-color:#E3CACA}
  .xray-panel.after{border-color:#CBD9EC}
  .xray-screen{min-height:120px;display:flex;align-items:center;justify-content:center;
    font-weight:600}
  .xray-panel.before .xray-screen{background:#F8EEEE;color:var(--critical)}
  .xray-panel.after .xray-screen{background:var(--soft);color:var(--accent-ink)}
  .xray-meta{padding:14px 16px;background:var(--surface)}
  .xray-meta .xm-label{font-size:11px;letter-spacing:.12em;text-transform:uppercase;font-weight:700;margin-bottom:6px}
  .xray-panel.before .xm-label{color:var(--critical)}
  .xray-panel.after .xm-label{color:var(--accent-ink)}
  .xray-meta .xm-body{font-size:13px;color:var(--muted);line-height:1.55}
  .xray-meta .xm-body em{color:var(--ink);font-style:normal;font-weight:600}

  /* ---------- voice (whose words) ---------- */
  .voice{background:var(--surface);border:1px solid var(--line);border-left:4px solid var(--accent);
    border-radius:0 12px 12px 0;padding:36px 32px;margin-bottom:28px;line-height:1.65;font-size:16px;
    box-shadow:0 1px 3px rgba(11,19,43,.08)}
  @media(max-width:560px){.voice{padding:26px 18px}}
  .voice h4{font-family:var(--serif);font-size:25px;font-weight:600;margin:0 0 14px;color:var(--accent-ink)}
  .voice b{color:var(--accent-ink)}
  .voice.good{border-left-color:var(--good)}
  .voice.good h4{color:var(--good)}
  .voice p{margin:0 0 12px}.voice p:last-child{margin:0}
  .voice .statpane{background:var(--soft);border:1px solid #CBD9EC;border-radius:10px;padding:16px 20px}

  /* ---------- criteria + capture + strength ---------- */
  .evidence-section{margin-bottom:28px}
  .video-section{margin-bottom:28px}
  .video-section>p{font-size:14px;color:var(--muted);line-height:1.7;margin:0 0 22px}
  .evidence-grid{display:grid;grid-template-columns:1fr 1fr;gap:32px;margin-bottom:28px;align-items:start}
  @media(max-width:800px){.evidence-grid{grid-template-columns:1fr;gap:32px}}
  .evidence-eyebrow{font-size:12px;letter-spacing:.15em;text-transform:uppercase;font-weight:700;
    color:var(--accent-ink);margin-bottom:18px}
  .area-h{font-family:var(--serif);font-size:clamp(20px,3.6vw,27px);font-weight:600;color:var(--ink);
    margin:0 0 18px;line-height:1.3}
  .crit-block{background:var(--surface);border:1px solid var(--line);border-radius:12px;
    padding:20px 24px;margin-bottom:14px;box-shadow:0 1px 3px rgba(11,19,43,.08)}
  .crit-header{display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:6px}
  .crit-name{font-size:14px;font-weight:700;color:var(--ink)}
  .crit-vs{text-align:right;white-space:nowrap}
  .crit-mkt{display:block;font-size:12px;color:var(--muted);margin-top:3px}
  .crit-defn{font-size:13px;letter-spacing:.09em;text-transform:uppercase;color:var(--muted);
    margin-bottom:10px;line-height:1.5}
  .crit-quote{font-family:var(--serif);font-style:italic;font-size:15px;color:var(--ink);border-left:3px solid var(--accent);
    padding-left:12px;margin:10px 0;line-height:1.55}
  .crit-obs{font-size:14px;color:var(--ink);line-height:1.65;margin:0}
  .crit-fallback{background:var(--soft);border:1px solid #CBD9EC;border-radius:12px;padding:20px 24px}
  .crit-fallback p{font-size:14px;color:var(--ink);line-height:1.65;margin:0}

  /* ---------- videos ---------- */
  .video-col{display:flex;flex-direction:column;gap:18px}
  .video-block{background:var(--surface);border:1px solid var(--line);border-radius:12px;
    overflow:hidden;box-shadow:0 1px 3px rgba(11,19,43,.08);margin-bottom:0}
  .video-embed{position:relative;width:100%;padding-top:56.25%}
  .video-embed iframe{position:absolute;inset:0;width:100%;height:100%;border:0}
  .video-embed.shorts{padding-top:177.78%}
  .video-copy{padding:20px 24px}
  .video-copy h3{font-size:16px;font-weight:700;color:var(--ink);margin:0 0 10px;line-height:1.35}
  .video-copy p{font-size:14px;color:var(--muted);line-height:1.6;margin:0}

  /* ---------- "you are here" progress markers (reuse the signposts art + its base rules) ---------- */
  .steps-wrap.mini{width:min(600px,94%);margin:0 auto 26px}
  .step-lbl.dim{color:#A3ACB8;font-weight:600}
  .step-here{position:absolute;background:var(--cta);color:var(--cta-ink);font-weight:700;
    font-size:10px;font-size:max(2.2cqw, 9px);letter-spacing:.06em;text-transform:uppercase;
    padding:.35em .8em;border-radius:999px;white-space:nowrap;box-shadow:0 1px 4px rgba(11,19,43,.25)}
  .step-here.pos2{left:56.5%;top:50%}
  .step-here.pos3{left:78%;top:31%}

  /* ---------- the roots map (the four roots in one picture) ----------
     Desktop: drawn in chalk on Angelo's blackboard (.board-wrap). Small screens: the plain
     card version (.roots-map) — the board is too small there to hold readable text. */
  .board-wrap{display:none;position:relative;width:min(820px,100%);margin:0 auto 14px;
    container-type:inline-size}
  .board-img{display:block;width:100%;height:auto}
  .board-lay{position:absolute;left:7.5%;top:29.5%;width:85%;height:60%;display:flex;
    flex-direction:column;justify-content:center}
  .board-lay .rm-h{color:var(--cta-soft);font-size:1.35cqw;margin-bottom:.7em}
  .board-lay .rm-col:first-child .rm-h{padding-left:17%;white-space:nowrap}
  .board-lay .rm-pill{background:transparent;border:1.5px solid rgba(244,245,247,.75);
    color:#F4F5F7;font-size:1.75cqw;padding:.4em .8em;margin-bottom:.45em}
  .board-lay .rm-arrow.ok .rm-glyph{color:#F4F5F7;font-size:2.6cqw}
  .board-lay .rm-arrow.ok .rm-albl{color:var(--cta-soft);font-size:1.15cqw}
  .board-lay .rm-arrow.no .rm-glyph{color:var(--coral);font-size:2.3cqw}
  .board-lay .rm-arrow.no .rm-albl{color:var(--coral);font-size:1.15cqw}
  .board-lay .rm-page{background:transparent;border:1.5px solid #F4F5F7;color:#F4F5F7;
    box-shadow:none;font-size:1.75cqw;padding:2.6em 1em 1.1em}
  .board-lay .rm-page::before{background:rgba(244,245,247,.3)}
  .board-lay .rm-page::after{background:#F4F5F7;box-shadow:10px 0 0 rgba(244,245,247,.6),
    20px 0 0 rgba(244,245,247,.35)}
  .board-lay .rm-buyer{background:transparent;border:1.5px solid rgba(244,245,247,.75);
    border-left:4px solid var(--cta-soft);color:#F4F5F7;font-size:1.7cqw}
  .board-lay .rm-cap{color:rgba(244,245,247,.85);font-size:1.4cqw;margin:.8em 0 0}
  @media(min-width:701px){.board-wrap{display:block}.roots-map{display:none}}
  .roots-map{background:var(--surface);border:1px solid var(--line);border-radius:12px;
    padding:26px 26px 20px;box-shadow:0 1px 3px rgba(11,19,43,.08);margin-bottom:14px}
  .rm-flow{display:grid;grid-template-columns:1fr 76px auto 76px 1fr;gap:10px;align-items:center}
  .rm-h{font-size:13px;letter-spacing:.12em;text-transform:uppercase;color:var(--accent-ink);
    font-weight:700;margin-bottom:14px}
  /* PHONE version of the roots map. The old one stacked into a downward arrow that read backwards
     (homepage -> none of it -> buyer, when the point is the buyer's words never got IN). Now it's a
     numbered list whose 1-4 match the Root cards directly below it, then the one absent voice. */
  .rm-list{list-style:none;counter-reset:rm;margin:0 0 18px;padding:0}
  .rm-list li{position:relative;min-height:28px;padding:2px 0 0 40px;margin:0 0 12px;font-size:15px;
    font-weight:600;color:var(--ink);line-height:1.4}
  .rm-list li:last-child{margin-bottom:0}
  .rm-list li::before{counter-increment:rm;content:counter(rm);position:absolute;left:0;top:0;
    width:28px;height:28px;border-radius:50%;background:var(--accent);color:#fff;font-weight:700;
    font-size:14px;display:flex;align-items:center;justify-content:center}
  .rm-mid{font-size:14px;color:var(--muted);margin:0 0 16px;padding-top:16px;border-top:1px solid var(--line)}
  .rm-missing{background:#F8EEEE;border:1px solid #E3CACA;border-left:4px solid var(--critical);
    border-radius:0 8px 8px 0;padding:14px 18px}
  .rm-mh{font-size:13px;letter-spacing:.1em;text-transform:uppercase;color:var(--critical);
    font-weight:700;margin-bottom:8px}
  .rm-missing .rm-buyer{background:transparent;border:0;padding:0}
  .rm-pill{background:var(--soft);border:1px solid #CBD9EC;border-radius:8px;padding:8px 12px;
    font-size:13px;font-weight:600;color:var(--ink);line-height:1.35;margin-bottom:8px}
  .rm-pill:last-child{margin-bottom:0}
  .rm-arrow{display:flex;flex-direction:column;align-items:center;gap:2px}
  .rm-glyph{font-size:26px;line-height:1;font-weight:700}
  .rm-arrow.ok .rm-glyph{color:var(--accent)}
  .rm-arrow.no .rm-glyph{color:var(--critical);font-size:22px}
  .rm-albl{font-size:11px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;white-space:nowrap}
  .rm-arrow.ok .rm-albl{color:var(--accent-ink)}
  .rm-arrow.no .rm-albl{color:var(--critical)}
  .rm-page{position:relative;border:1.5px solid var(--accent);border-radius:8px;padding:28px 14px 16px;
    text-align:center;font-weight:700;font-size:14px;color:var(--ink);line-height:1.3;background:#fff;
    box-shadow:0 0 0 4px var(--soft);overflow:hidden}
  .rm-page::before{content:"";position:absolute;top:0;left:0;right:0;height:14px;background:var(--accent)}
  .rm-page::after{content:"";position:absolute;top:4px;left:8px;width:6px;height:6px;border-radius:50%;
    background:#fff;box-shadow:10px 0 0 rgba(255,255,255,.7),20px 0 0 rgba(255,255,255,.45)}
  .rm-buyer{background:#fff;border:1px solid var(--line);border-left:4px solid var(--accent);
    border-radius:0 8px 8px 0;padding:12px 14px;font-family:var(--serif);font-style:italic;
    font-size:14px;color:var(--ink);line-height:1.5}
  .rm-cap{font-size:13px;color:var(--muted);text-align:center;margin:16px 0 0;line-height:1.5}
  @media(max-width:700px){
    .rm-flow{grid-template-columns:1fr}
    .rm-arrow{flex-direction:row;gap:8px;justify-content:center}
    .rm-arrow.ok .rm-glyph{transform:rotate(90deg)}
    .rm-page{justify-self:center;min-width:180px}
  }
  .roots-grid{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-bottom:14px}
  @media(max-width:700px){.roots-grid{grid-template-columns:1fr}}
  .roots-grid .protocol-container{margin-bottom:0}

  /* ---------- the cost note (closes the areas section) ---------- */
  .cost-note{background:var(--soft);border:1px solid #CBD9EC;border-left:4px solid var(--accent);
    border-radius:0 10px 10px 0;padding:20px 22px;margin-top:14px}
  .cost-note .cn-h{font-size:12px;letter-spacing:.14em;text-transform:uppercase;color:var(--accent-ink);
    font-weight:700;margin-bottom:10px}
  .cost-note p{font-size:15px;line-height:1.65;margin:0 0 10px}
  .cost-note p:last-child{margin-bottom:0}

  /* ---------- protocol / bridge / choices ---------- */
  .protocol-section{margin-bottom:28px}
  .protocol-section .section-eyebrow{margin-bottom:8px}
  /* This section justifies the price, so it gets a real headline rather than being announced by the
     smallest type on the page. Eyebrow says what it is; the headline says what it does for them. */
  /* The hinge between problem and product. By this point the reader has scrolled past eight white
     cards and is scanning, so a bare header in that same rhythm reads as a caption for the next card
     rather than a chapter break. Changing the SURFACE is what makes the eye stop. Spans the container
     by matched negative margins (not 100vw, which includes the scrollbar and can overflow). */
  .reveal-plate{background:var(--soft);border-top:2px solid var(--accent-ink);
    border-bottom:1px solid var(--line);margin:44px -22px 24px;padding:30px 22px 28px}
  .protocol-h{font-family:var(--serif);font-weight:600;font-size:clamp(25px,4.4vw,30px);
    line-height:1.18;letter-spacing:-.015em;color:var(--navy);margin:0;max-width:19ch}
  .reveal-meta{margin:16px 0 0;padding-top:14px;border-top:1px solid #CBD9EC;font-size:15px;
    line-height:1.5;color:var(--muted);max-width:42ch}
  .protocol-container{background:var(--surface);border:1px solid var(--line);border-radius:12px;
    padding:24px 28px;margin-bottom:14px;box-shadow:0 1px 3px rgba(11,19,43,.08)}
  .protocol-container .pc-label{font-size:11px;letter-spacing:.14em;text-transform:uppercase;
    color:var(--accent-ink);font-weight:700;margin-bottom:10px}
  .protocol-container h3{font-family:var(--serif);font-size:19px;font-weight:600;color:var(--ink);margin:0 0 12px;line-height:1.3}
  .protocol-container p{font-size:15px;color:var(--muted);line-height:1.65;margin:0 0 10px}
  .protocol-container p:last-child{margin-bottom:0}
  .protocol-container p b{color:var(--ink)}
  .protocol-container ul{margin:8px 0 0;padding-left:20px}
  .protocol-container li{font-size:15px;color:var(--muted);line-height:1.6;margin:6px 0}
  .protocol-container li b{color:var(--ink)}
  .pitch-gate{background:var(--navy);border:1.5px solid var(--cta);border-radius:16px;
    padding:44px 34px;margin-bottom:28px;text-align:center;
    box-shadow:0 10px 34px rgba(11,19,43,.28)}
  @media(max-width:560px){.pitch-gate{padding:32px 20px}}
  .pitch-gate .pg-label{display:inline-block;font-size:12px;letter-spacing:.22em;text-transform:uppercase;
    color:var(--cta-soft);font-weight:700;margin-bottom:16px;padding:6px 16px;
    border:1px solid rgba(212,175,55,.45);border-radius:999px}
  .pitch-gate h2{font-family:var(--serif);color:#fff;font-size:clamp(23px,4vw,30px);margin:0 0 14px;
    line-height:1.25}
  .pitch-gate p{color:var(--ivory);font-size:17px;line-height:1.7;max-width:56ch;margin:0 auto}
  .pitch-gate p b{color:var(--glow)}
  .narrative-bridge{background:var(--surface);border:1px solid var(--line);border-radius:12px;
    padding:36px 32px;box-shadow:0 1px 3px rgba(11,19,43,.08);margin-bottom:28px}
  @media(max-width:560px){.narrative-bridge{padding:26px 18px}}
  .narrative-bridge .nb-label{font-size:11px;letter-spacing:.14em;text-transform:uppercase;
    color:var(--critical);font-weight:700;margin-bottom:12px}
  .narrative-bridge h2{margin-bottom:14px}
  .three-choices{margin-bottom:28px}
  .three-choices .tc-label{font-size:12px;letter-spacing:.16em;text-transform:uppercase;
    color:var(--accent-ink);font-weight:700;margin-bottom:14px}
  .choice-block{background:var(--surface);border:1px solid var(--line);border-radius:12px;
    padding:20px 24px;margin-bottom:12px;box-shadow:0 1px 3px rgba(11,19,43,.08)}
  .choice-block:last-child{border:1.5px solid var(--accent);background:var(--surface);
    box-shadow:0 0 0 5px var(--soft),0 1px 3px rgba(11,19,43,.08)}
  .choice-block .cb-num{font-size:11px;letter-spacing:.14em;text-transform:uppercase;
    font-weight:700;margin-bottom:8px}
  .choice-block:nth-child(2) .cb-num{color:var(--critical)}
  .choice-block:nth-child(3) .cb-num{color:var(--warn-ink)}
  .choice-block:last-child .cb-num{color:var(--accent-ink)}
  .choice-block h3{font-family:var(--serif);font-size:18px;font-weight:600;color:var(--ink);margin:0 0 10px;line-height:1.3}
  .choice-block p{font-size:15px;color:var(--muted);line-height:1.65;margin:0}
  .choice-block:last-child p{color:var(--ink)}

  /* ---------- payoffs / assumptions ---------- */
  .payoffs-section{margin-bottom:28px}
  .payoffs-grid{display:grid;grid-template-columns:repeat(2,1fr);gap:14px;margin-top:14px}
  @media(max-width:540px){.payoffs-grid{grid-template-columns:1fr}}
  .payoff-tile{background:var(--surface);border:1px solid var(--line);border-radius:12px;
    padding:20px 22px;box-shadow:0 1px 3px rgba(11,19,43,.08);display:flex;flex-direction:column}
  .payoff-tile .pt-icon{font-size:24px;margin-bottom:10px}
  .payoff-tile .pt-title{font-size:14px;font-weight:700;color:var(--ink);margin-bottom:8px;line-height:1.3}
  .payoff-tile .pt-body{font-size:13px;color:var(--muted);line-height:1.6;flex:1}
  .assumptions-section{margin-bottom:28px}
  .a-intro{font-size:16px;color:var(--ink);line-height:1.65;margin:0 0 18px;max-width:62ch}
  /* Illustrated belief card: art left, copy right. The picture carries the metaphor, which is why
     the copy beside it can be shorter than the plain cards were. Stacks on phones. */
  .assumption.has-art{display:flex;align-items:flex-start;gap:24px}
  .a-art{width:170px;flex-shrink:0;height:auto;display:block}
  .a-body{flex:1;min-width:0}
  @media(max-width:620px){
    .assumption.has-art{flex-direction:column;gap:14px}
    .a-art{width:150px;margin:0 auto}
  }
  .assumption{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:24px 28px;
    margin-bottom:14px;box-shadow:0 1px 3px rgba(11,19,43,.08)}
  .assumption .a-label{font-size:11px;letter-spacing:.14em;text-transform:uppercase;color:var(--warn-ink);
    font-weight:700;margin-bottom:10px}
  .assumption h3{font-family:var(--serif);font-size:19px;font-weight:600;color:var(--ink);margin:0 0 12px;line-height:1.3}
  .assumption p{font-size:15px;color:var(--muted);line-height:1.65;margin:0 0 10px}
  .assumption p:last-child{margin-bottom:0}
  .assumption p b{color:var(--ink)}

  /* ---------- product reveal / guarantee / checkout ---------- */
  .product-reveal{border:1.5px solid var(--accent);border-radius:12px;padding:36px 32px;margin-bottom:28px;
    background:var(--surface);box-shadow:0 0 0 5px var(--soft),0 1px 3px rgba(11,19,43,.08)}
  @media(max-width:560px){.product-reveal{padding:26px 18px}}
  .product-reveal .pr-eyebrow{font-size:12px;letter-spacing:.16em;text-transform:uppercase;
    color:var(--accent-ink);font-weight:700;margin-bottom:10px}
  .product-reveal h2{color:var(--accent-ink);margin-bottom:14px}
  .mi-img{display:block;width:min(280px,72%);height:auto;margin:0 auto 20px;
    filter:drop-shadow(0 10px 22px rgba(11,19,43,.25))}
  .fasc{list-style:none;margin:18px 0 20px;padding:0}
  .fasc li{position:relative;padding:0 0 16px 34px;font-size:16px;line-height:1.55;color:var(--ink)}
  .fasc li:last-child{padding-bottom:0}
  .fasc li::before{content:"✓";position:absolute;left:0;top:.12em;width:21px;height:21px;
    border-radius:50%;background:var(--cta);color:var(--cta-ink);font-size:12px;font-weight:700;
    display:flex;align-items:center;justify-content:center}
  .fasc li b{color:var(--accent-ink)}
  .fasc-close{font-size:14px;color:var(--muted);line-height:1.6}
  .next-section{background:var(--surface);border:1px solid var(--line);border-radius:12px;
    padding:32px 30px;box-shadow:0 1px 3px rgba(11,19,43,.08);margin-bottom:28px}
  @media(max-width:560px){.next-section{padding:24px 18px}}
  .next-steps{margin:0;padding:0;list-style:none;counter-reset:nx}
  .next-steps li{position:relative;padding:0 0 18px 44px;font-size:16px;line-height:1.6;color:var(--ink)}
  .next-steps li:last-child{padding-bottom:0}
  .next-steps li::before{counter-increment:nx;content:counter(nx);position:absolute;left:0;top:0;
    width:28px;height:28px;border-radius:50%;background:var(--cta);color:var(--cta-ink);font-weight:700;
    display:flex;align-items:center;justify-content:center;font-size:14px}
  .next-steps li b{color:var(--accent-ink)}
  .price-anchor{font-size:14px;color:var(--muted);margin:16px 0 6px}
  .price-main{font-family:var(--serif);font-size:30px;font-weight:700;color:var(--accent-ink);margin:0 0 4px}
  .price-main span{font-family:"Inter",sans-serif;font-size:14px;font-weight:500;color:var(--muted)}
  .guarantee-block{background:var(--soft);border:1px solid #CBD9EC;border-left:4px solid var(--accent);
    border-radius:0 11px 11px 0;padding:20px 22px;margin-top:22px;
    display:flex;gap:20px;align-items:center}
  @media(max-width:560px){.guarantee-block{flex-direction:column}}
  .guarantee-block .g-copy{flex:1;min-width:0}
  .guarantee-block .g-label{font-size:11px;letter-spacing:.14em;text-transform:uppercase;
    color:var(--accent-ink);font-weight:700;margin-bottom:10px}
  .guarantee-block p{font-size:14px;color:var(--ink);line-height:1.65;margin:0 0 10px}
  .guarantee-block p:last-child{margin-bottom:0}
  .guarantee-block p b{color:var(--accent-ink)}
  .angelo-relax{width:120px;aspect-ratio:1;object-fit:cover;border-radius:50%;flex-shrink:0;
    border:2px solid var(--accent);box-shadow:0 0 0 5px #fff}
  .cta-angelo-wrap{position:relative;display:block;width:min(400px,90%);margin:0 auto 20px;
    container-type:inline-size}
  .cta-angelo{display:block;width:100%;height:auto}
  .bubble-txt{position:absolute;left:8%;top:14%;width:33%;height:23%;display:flex;
    align-items:center;justify-content:center;text-align:center;font-weight:700;color:#141414;
    font-size:13px;font-size:3.7cqw;line-height:1.25}
  .checkout-section{background:var(--navy);border-radius:16px;padding:40px 32px;margin-bottom:28px}
  @media(max-width:560px){.checkout-section{padding:28px 20px}}
  .checkout-section h2{font-family:var(--serif);color:#fff;margin-bottom:6px;font-size:clamp(20px,4vw,26px)}
  .checkout-section .cs-sub{color:var(--ivory-dim);font-size:15px;margin-bottom:24px}
  .checkout-form-placeholder{background:var(--navy-card);border:1px dashed var(--navy-line);border-radius:11px;
    padding:28px 24px;text-align:center}
  .checkout-form-placeholder .cf-label{font-size:11px;letter-spacing:.14em;text-transform:uppercase;
    color:var(--ivory-dim);font-weight:600;margin-bottom:12px}
  .checkout-form-placeholder .cf-note{font-size:14px;color:var(--ivory-dim);line-height:1.55}
  .checkout-form-placeholder .lock-icon{font-size:28px;margin-bottom:10px}
  .cta-btn{display:inline-block;background:var(--cta);color:var(--cta-ink);text-decoration:none;font-weight:700;
    font-family:inherit;   /* a <button> does NOT inherit the page font: without this it renders in Arial */
    padding:16px 30px;border-radius:6px;font-size:16px;margin-top:18px;border:0;cursor:pointer;width:100%;
    text-align:center}
  .cta-btn:hover{background:var(--cta-h)}
  .cta-btn:disabled{opacity:.55;cursor:default}
  .guarantee{font-size:13px;color:var(--ivory-dim);margin-top:14px;text-align:center;line-height:1.5}
  .btnwrap{text-align:center;margin-top:22px}
  .cta-btn.mid{width:auto;margin-top:0;padding:14px 26px}

  /* ================= the dark funnel look =================
     Same colours, type and pieces as the triggers, profile and website pages. The light tokens are
     pointed at the dark ones on body, and the few hard-coded light tints are replaced below. */
""" + _brand.FUNNEL_CSS + """
  body{--paper:var(--navy);--surface:var(--navy-card);--ink:var(--ivory);--muted:var(--ivory-dim);
    --line:var(--navy-line);--soft:rgba(111,174,217,.10);--accent-ink:var(--glow);--accent:#4F8FCB;
    --critical:#F0707E;--warn-ink:#E4B456;background:var(--navy)}
  body::before{content:"";position:fixed;inset:0;background:var(--halo);pointer-events:none;z-index:0}
  .site-nav{z-index:100}
  .first-fold-section,.wrap,.gb-foot{position:relative;z-index:1}
  .first-fold-section{background:transparent}
  .ff-header .gb-steps{margin-bottom:26px}
  .ff-eyebrow{color:var(--cta-soft);letter-spacing:.16em;font-weight:700}
  .ff-h1{font-family:var(--display);letter-spacing:-.03em;line-height:1.08}
  .ff-body strong{color:#fff}
  .hero-banner{display:block;width:100%;height:auto}
  /* No website screenshot: Angelo with the file, centred, and no big empty frame around him. */
  .screenshot-container.no-shot{min-height:0;background:transparent;border:0;box-shadow:none}
  .screenshot-container.no-shot .sc-placeholder{display:flex;align-items:center;justify-content:center;
    background:transparent;padding:0}
  .screenshot-container.no-shot img{width:min(320px,80%);height:auto;object-fit:contain;border:0;box-shadow:none}
  @media(max-width:800px){.screenshot-container.no-shot img{width:180px}}
  h2,.area-h,.protocol-h,.protocol-container h3,.pitch-gate h2,.choice-block h3,.assumption h3,
  .checkout-section h2,.voice h4{font-family:var(--display);font-weight:700;letter-spacing:-.02em;color:#fff}
  .card,.crit-block,.protocol-container,.payoff-tile,.assumption,.narrative-bridge,.choice-block,
  .next-section,.roots-map,.video-block,.voice,.product-reveal{border-radius:16px;
    box-shadow:0 18px 50px rgba(0,0,0,.35)}
  .chip.good{background:rgba(92,184,140,.15);color:var(--good-glow)}
  .chip.warn{background:rgba(201,150,47,.16);color:var(--warn-ink)}
  .chip.crit{background:rgba(240,112,126,.14);color:var(--critical)}
  .xray-panel.before{border-color:rgba(240,112,126,.4)}
  .xray-panel.after{border-color:rgba(111,174,217,.4)}
  .xray-panel.before .xray-screen{background:rgba(240,112,126,.10)}
  .xray-panel.after .xray-screen{background:rgba(111,174,217,.10)}
  .voice .statpane,.crit-fallback,.rm-pill,.cost-note,.guarantee-block{border-color:rgba(111,174,217,.30)}
  .reveal-meta{border-top-color:var(--navy-line)}
  .rm-missing{background:rgba(240,112,126,.08);border-color:rgba(240,112,126,.35)}
  .rm-page,.rm-buyer{background:var(--navy-deep);color:#fff}
  .step-lbl.dim{color:#7d8394}
  .a-art{background:#fff;border-radius:12px;padding:6px}
  .angelo-relax{box-shadow:none}
  .choice-block:last-child{border-color:var(--cta-soft);
    background:linear-gradient(160deg,rgba(200,16,46,.14),transparent 55%),var(--navy-card)}
  .cta-btn{border-radius:var(--pill)}

  /* ---------- everything we've looked at ---------- */
  .know-section{margin:0 0 48px}
  .know-card{background:var(--navy-card);border:1px solid var(--navy-line);border-radius:16px;padding:24px 22px;
    margin:0 0 14px;box-shadow:0 18px 50px rgba(0,0,0,.35)}
  .know-h{margin:0 0 16px}
  .know-h .kn{display:inline-block;font-size:10.5px;font-weight:700;letter-spacing:.14em;text-transform:uppercase;
    color:var(--glow);border:1px solid rgba(111,174,217,.55);border-radius:var(--pill);padding:3px 10px;margin:0 0 10px}
  .know-h h3{font-family:var(--display);font-weight:700;font-size:22px;letter-spacing:-.02em;color:#fff;margin:0;line-height:1.25}
  .know-card .gb-six .gb-sixc{background:var(--navy-deep)}
  .know-banner,.know-shot{display:block;width:100%;border-radius:10px;border:1px solid var(--navy-line);margin:0 0 14px}
  .know-shot{max-height:300px;object-fit:cover;object-position:top}
  .know-k{font-size:11.5px;font-weight:700;letter-spacing:.14em;text-transform:uppercase;color:var(--ivory-dim);
    margin:14px 0 6px}
  .know-q{font-family:var(--serif);font-style:italic;font-size:18px;line-height:1.5;color:#fff;background:var(--navy-deep);
    border-left:3px solid var(--cta);border-radius:0 8px 8px 0;padding:14px 18px;white-space:pre-line}
  .know-q.sm{font-size:16px}
  .know-score{display:flex;align-items:baseline;gap:8px;flex-wrap:wrap}
  .ks-num{font-family:var(--serif);font-size:52px;font-weight:650;line-height:1;color:var(--warn-ink)}
  .ks-den{color:var(--ivory-dim);font-size:15px}
  .ks-lbl{color:var(--ivory-dim);font-size:14.5px;margin-left:8px}
  .know-card p{font-size:16px;line-height:1.65}
  .know-join{margin:18px 0 0;padding:18px 20px;border-radius:12px;border:1px dashed rgba(255,255,255,.25);
    background:var(--navy-deep);font-size:16px;line-height:1.65;color:var(--ivory)}
  .know-join b{color:#fff}
  @media(max-width:560px){.know-card{padding:20px 16px}.ks-lbl{margin-left:0;flex-basis:100%}}
"""

# The Stripe Payment Link the checkout button points at. Until it is set, the button stays
# disabled and the note says checkout opens soon — builder's notes never reach the customer.
STRIPE_PAYMENT_LINK = os.environ.get("STRIPE_PAYMENT_LINK", "").strip()

# The criteria a Marketing Intelligence File genuinely fixes, and the plain phrase the hook uses
# for each. Mirrors render_result's hook: never praise while one of these sits at 5/10 or under.
_SALES_HOLE = {
    "specificity": "who it's for",
    "clarity_5sec": "a stranger getting it in five seconds",
    "offer_clarity": "showing what you actually fix",
    "symptom_resonance": "describing the problem in your buyer's own words",
}


def _sales_hook(data, page_word, niche_word):
    """The personalised hook box for the hero. Same rule as the report: if any MI-fixable
    criterion is 5/10 or under, name the weakest one; praise only when nothing is weak."""
    scores = (data or {}).get("scores") or {}
    if not scores:
        return ""
    weak = min(_SALES_HOLE, key=lambda k: scores.get(k, 99))
    hole_score = scores.get(weak, 0)
    mr_score = scores.get("symptom_resonance", 0)
    # The hook must explain its own number (David): the overall score is one figure, this is one
    # of the eight checks INSIDE it — say so, or a 4.6 followed by a bare 3/10 reads like a typo.
    if hole_score > 5:
        return (
            f'<div class="hook good"><span class="hl">Your overall score is built from eight separate checks, '
            f'and you scored a strong <span class="sc">{mr_score}/10</span> on Mind Reading.</span> '
            f'That is rare. Your writing already sits closer to your buyer&rsquo;s real words than nearly every '
            f'page we have scored. The hard part is keeping that up in everything you write, week after week, '
            f'on instinct alone. Real facts about your buyers make that far easier, for the '
            f'{niche_word}you want more of.</div>'
        )
    return (
        f'<div class="hook"><span class="hl">Your overall score is built from eight separate checks. The one '
        f'holding yours down is {_SALES_HOLE[weak]}: <span class="sc">{hole_score}/10</span>.</span> Not '
        f'because you don&rsquo;t know your clients, but because the page is written in your words, not the words '
        f'a potential client uses in their own head. Getting those exact words, the ones your {niche_word}really use, '
        f'is the whole game.</div>'
    )


def _sales_voice(voice, page_word, cnt):
    """Follow-on to the X-ray card. Dissolved from the old 'whose words are these' card (David:
    it re-told the X-ray, and its best lines now live in Root 4) down to the two beats nothing
    else on the page carries: the 1-in-14 stat and the good-news flip. The rare coach who already
    speaks buyer language keeps their short praise variant instead. Empty without voice data."""
    leaning = (voice or {}).get("leaning")
    if not leaning:
        return ""
    if leaning == "customer":
        return (
            '<div class="voice good"><h4>You&rsquo;re speaking your buyer&rsquo;s language</h4>'
            f'<p>Here&rsquo;s something you&rsquo;re doing well. Your {page_word} talks about the problem in words your customer '
            'would actually use, not just coach words.</p>'
            f'<p>That&rsquo;s rarer than you&rsquo;d think. Of the {cnt} coaching sites we scored, only about 1 in {BUYER_VOICE_1_IN} do this. The '
            f'other {PCT_NOT_BUYER_VOICE}% talk like the expert. You sound more like the person with the problem, and <b>that&rsquo;s a real edge</b>. '
            'Keep using the real words your clients say.</p></div>')
    return (
        '<div class="voice">'
        f'<p class="statpane">And hardly any coaches get this right. We looked at <b>{cnt}</b> coaching websites. Only about '
        f'<b>1 in {BUYER_VOICE_1_IN}</b> use their customer&rsquo;s words. The other <b>{PCT_NOT_BUYER_VOICE}%</b> sound just like this page does.</p>'
        '<p>That&rsquo;s good news for you. Nearly every coach sounds the same, so people can&rsquo;t tell them apart. Use '
        'the words your customers actually use, and <b>you stand out straight away</b>. You become <b>the coach who '
        'understands them</b>. The rest of this page shows you where those words come from.</p></div>')


def _sales_cost(critique):
    """The one part of the stored diagnosis the criteria cards above don't already say: the COST.
    (David's call: 'the biggest thing in the way' and 'bottom line' re-told the cards; the fixes
    list never belonged on a salespage. What remains closes the areas section with why it hurts.)"""
    cost = (critique or {}).get("why_it_costs_clients")
    if not cost:
        return ""
    return (f'<div class="cost-note"><div class="cn-h">What it&rsquo;s costing you</div>'
            f'{para_split(cost)}</div>')


def _build_criteria_html(data, hero_quote):
    """Return the 3 lowest-scoring criteria blocks (with the you-vs-market number for each),
    or a plain fallback if no stored record is available."""
    _fallback = (
        '<div class="crit-fallback">'
        "<p>Your homepage copy does not name a specific, daily problem your buyer is living through. "
        "It describes what coaching does rather than what a stranger is already searching for. "
        "That is why cold visitors leave without making contact.</p>"
        "</div>"
    )
    if not data:
        return _fallback
    try:
        scores = data.get("scores", {})
        notes = data.get("notes", {})
        hero = html.escape(hero_quote or "")
        scored = [(k, scores[k]) for k in DISPLAY_CRIT if k in scores]
        scored.sort(key=lambda x: x[1])
        worst3 = scored[:3]
        if not worst3:
            return _fallback
        blocks = []
        for k, s in worst3:
            label = html.escape(LABELS.get(k, k))
            defn = html.escape(DEFINITIONS.get(k, ""))
            note_obj = notes.get(k, {})
            raw_note = (note_obj.get("note", "") if isinstance(note_obj, dict) else "") or ""
            # First sentence only — split on ". " so decimal numbers don't break it.
            dot = raw_note.find(". ")
            first_sent = html.escape((raw_note[:dot + 1] if dot != -1 else raw_note[:200]).strip())
            # Verbatim headline quote for criteria where the headline IS the evidence.
            quote_html = ""
            if k in ("clarity_5sec", "symptom_resonance", "specificity") and hero:
                quote_html = f'<blockquote class="crit-quote">&ldquo;{hero}&rdquo;</blockquote>'
            # The market number for the same criterion — read live from audit.py's BENCH (the single
            # source of truth), never from the stored record, so a re-benchmark updates old pages too.
            mkt = BENCH.get(k)
            mkt_html = f'<span class="crit-mkt">market {mkt}</span>' if mkt is not None else ""
            blocks.append(
                f'<div class="crit-block">'
                f'<div class="crit-header">'
                f'<span class="crit-name">{label}</span>'
                f'<span class="crit-vs"><span class="chip {sev_class(s)}">{s}<span class="den">/10</span></span>{mkt_html}</span>'
                f'</div>'
                f'<div class="crit-defn">{defn}</div>'
                f'{quote_html}'
                f'<p class="crit-obs">{first_sent}</p>'
                f'</div>'
            )
        return "\n".join(blocks)
    except Exception:
        return _fallback


def _render_salespage(first_name, headline, tokens, score, screenshot="", raw_json="", lead=None):
    """The Marketing Intelligence File sales page. One page for every route through the funnel.

    It shows whatever we actually hold on this coach and nothing we don't:
      - their market (six buying triggers), when they came through the triggers page
      - their profile (banner, bio, last post), when they did the social step
      - their website (screenshot, score, weakest areas), when their site was read
    A coach with no website never sees a website section, or a line about not having one. A coach
    who came straight to the website tool, with no lead behind them, gets the website version alone.
    """
    fn = html.escape(first_name)
    shot = html.escape(screenshot, quote=True)
    cnt = f"{websites_read_count():,}"
    lead = lead or {}
    has_site = bool(raw_json or screenshot)
    rec = _triggers.report_data(lead.get("niche_match") or "") if lead.get("niche_match") else {}
    if rec and not _triggers.is_complete(lead.get("niche_match") or ""):
        rec = {}
    audience = html.escape((rec or {}).get("audience", "") or "")
    trigs = ([(_triggers.SECTION_CATS[k], _triggers._heading(k, rec)) for k in range(6)] if rec else [])
    banner = lead.get("banner_path") or ""
    banner_url = html.escape(f"/uploads/{banner}", quote=True) if banner else ""
    bio = (lead.get("bio") or "").strip()
    post = (lead.get("last_post") or "").strip()
    has_profile = bool(banner_url or bio or post)

    # Parse the stored audit once. Every personalised block below degrades cleanly without it,
    # so the param-only fallback URL still renders a complete page.
    data = None
    if raw_json:
        try:
            data = _json.loads(raw_json)
        except Exception:
            data = None
    ev = (data or {}).get("evidence") or {}
    voice = (data or {}).get("voice") or {}
    critique = (data or {}).get("critique") or {}

    # RULEBOOK §0: never claim "homepage" when a subpage was audited. With no website at all, the
    # thing we read was their profile, so that is the word.
    if has_site:
        page_word = "homepage" if (data or {}).get("is_home", True) else "page"
    else:
        page_word = "profile"
    # Where their writing lives, for the lines about using the file everywhere.
    surface = "homepage" if has_site else "bio"
    # Prefer the stored 1-decimal score over the coarse URL param.
    sc = html.escape(str((data or {}).get("score_10_display") or score))
    # The coach's actual words from the voice sweep beat the old generic-tokens param.
    _terms = [t for t in voice.get("coach_terms", []) if t]
    if not has_site and (bio or post):
        # No website, so the coach words come from what they pasted on the social step, checked
        # against the same list the website audit uses.
        _low = (bio + " " + post).lower()
        _terms = sorted({w.strip() for w in COACH_WORDS if w in _low})[:6]
    tok = html.escape(tokens or ", ".join(_terms) or "")
    if not tok:
        # Nothing on the list. Show the opening of their own bio instead, which is still their words.
        tok = html.escape(social_section.first_line(bio or post, 90)) if (bio or post) else "generic coaching terms"
    # The niche from the triggers page beats the one the website audit guessed.
    # Niche → "life coaching clients" (raw niche words don't work as an adjective on their own).
    _niche = ev.get("niche")
    niche_word = (f"{audience} " if audience else
                  f"{html.escape(_niche)} coaching clients " if _niche else "clients ")

    hook_html = _sales_hook(data, page_word, niche_word) if has_site else ""
    voice_html = _sales_voice(voice, page_word, cnt) if has_site else ""
    cost_html = _sales_cost(critique) if has_site else ""
    criteria_html = _build_criteria_html(data, headline) if has_site else ""

    # Softer opener for low scorers (David's rule + his copy): under 5 there is no "brutal",
    # the average is framed as within reach, and the low score as easier to improve. 5 and up
    # keeps the original opener. An unparseable score gets the soft version — it is safe for
    # everyone, the harsh one is only right for a page that can take it.
    try:
        _sc_num = float((data or {}).get("score_10_display") or score)
    except (TypeError, ValueError):
        _sc_num = 0.0
    if _sc_num <= 4.9:
        # The "bigger picture" line has to be true against the market average, not just under 5:
        # a 4.6 is ABOVE the 4.5 average, so "a few steps away from improving yours" read wrong
        # (David caught it). Below average -> David's original line; at/above it -> honest version:
        # ahead of the average, but the average page doesn't bring in clients, the top level does.
        if _sc_num > MARKET_AVG_10:
            _bigger = (
                f'<p class="ff-body">To give you the bigger picture, the average is {MARKET_AVG_10} out of ten, '
                f'so you are already above the average. But the average coaching homepage is not bringing in '
                f'clients, so that is a low bar. The top pages score {TOP10_10} or higher, and that is where a '
                f'page starts working. You are close to that level, and we are here to help you get there today.</p>')
        else:
            _bigger = (
                f'<p class="ff-body">To give you the bigger picture, the average is {MARKET_AVG_10} out of ten, '
                f'so you are only a few steps away from improving yours. Remember this, it&rsquo;s easier to '
                f'improve when the score is lower, and we are here to help you do that today.</p>')
        opener_html = (
            f'<p class="ff-body">Hi {fn}. It&rsquo;s never nice having a low score, we remember what '
            f'that was like at school. Your {page_word} text scored <strong class="ff-score">{sc}/10</strong>.</p>'
            + _bigger +
            f'<p class="ff-body">But please see this score for what it is: <strong>an area of easy growth</strong>. '
            f'This is not about a 1% shift in your business. It is about taking one big stride forward.</p>')
    elif _sc_num >= TOP10_10:
        # Top-tier (David's catch): at 5.7+ they ARE the top 10% — say so, then sell the last
        # edge, not a rescue job. The hook below still names a weak criterion if one exists.
        opener_html = (
            f'<p class="ff-body">Hello {fn}. Your {page_word} text scored <strong class="ff-score">{sc}/10</strong>. '
            f'Across the {cnt} coaching homepages we have read, the average is {MARKET_AVG_10} out of 10, and only '
            f'the top 10% score {TOP10_10} or higher. <strong>You are one of them.</strong></p>'
            f'<p class="ff-body">So this page is not about fixing a broken page. It is about the last edge: the '
            f'distance between a page that reads well and a page built on your buyer&rsquo;s actual words.</p>')
    else:
        opener_html = (
            f'<p class="ff-body">Hello {fn}. Your {page_word} text scored <strong class="ff-score">{sc}/10</strong>. '
            f'For context: across the {cnt} coaching homepages we have read, the average score is {MARKET_AVG_10} '
            f'out of 10, and the top 10% score {TOP10_10} or higher.</p>')

    if not has_site:
        _who = f"the six buying triggers for {audience}" if audience else "your six buying triggers"
        opener_html = (
            f'<p class="ff-body">Hi {fn}. You&rsquo;ve read {_who}, and you&rsquo;ve seen your profile the '
            f'way a stranger sees it.</p>'
            f'<p class="ff-body">Those two things have one question in common. Your buyer already has the '
            f'words for their problem. <strong>Do yours match them?</strong></p>')
        stranger_html = ""

    # Benefit-first headline (David + Ogilvy panel): name the prize, never the product the
    # reader hasn't met yet. The coach's name leads when we have it.
    h1_line = (f'{fn}, here&rsquo;s what your buyers actually want, and the exact words that bring them to you.'
               if fn else
               'Here&rsquo;s what your buyers actually want, and the exact words that bring them to you.')

    # Beckoning Angelo: the bubble in the artwork is blank; the words are HTML overlaid on it
    # (same pattern as the report's _angelo_speaks), so the line is personalised per coach.
    # fn is never empty here — the handler falls back to "Coach" — but guard anyway.
    bub = f'Come on, {fn}. Let me show you.' if fn else 'Come on. Let me show you.'
    buy_btn = (f'{fn}, get your Marketing Intelligence File &rarr;' if fn
               else 'Get My Marketing Intelligence File &rarr;')
    # Mid-page buy buttons, so a reader convinced early never has to hunt for the checkout.
    mid_cta = f'<div class="btnwrap"><a class="cta-btn mid" href="#checkout">{buy_btn}</a></div>'

    # The stranger story must not contradict a top-tier opener ("you are one of them"):
    # strong pages get the same scene with a true ending, everyone else keeps the original.
    if not has_site:
        stranger_html = (
            '<p class="ff-body">Someone found your profile yesterday. They&rsquo;d seen one of your posts '
            'and clicked your name. They read your bio. If it didn&rsquo;t describe their problem, they '
            'moved on. You never knew they were there.</p>')
    elif _sc_num >= TOP10_10:
        stranger_html = (
            '<p class="ff-body">Someone arrived on your page yesterday with a specific, painful problem. '
            'They gave it five seconds. The closer your words sit to the ones already in their head, the '
            'more of those strangers stay and get in touch. That is the edge the rest of this page is about.</p>')
    else:
        stranger_html = (
            '<p class="ff-body">Someone arrived on your page yesterday with a specific, painful problem. '
            'They gave it five seconds. Your words did not describe their problem. They left. You never knew '
            'they were there.</p>')

    # Everything we have looked at, in one place. Each part appears only when we hold it.
    _parts = []
    if trigs:
        _parts.append(
            '<div class="know-card"><div class="know-h"><span class="kn">Your market</span>'
            f'<h3>What {audience or "your buyers"} buy on</h3></div>'
            + _brand.six_cards(trigs) + '</div>')
    if has_profile:
        _p = ""
        if banner_url:
            _p += f'<img class="know-banner" src="{banner_url}" alt="Your banner">'
        if bio:
            _p += f'<div class="know-k">Your bio</div><div class="know-q">{html.escape(bio)}</div>'
        if post:
            _p += (f'<div class="know-k">How your last post opens</div>'
                   f'<div class="know-q sm">{html.escape(social_section.first_line(post))}</div>')
        _parts.append(
            '<div class="know-card"><div class="know-h"><span class="kn">Your profile</span>'
            '<h3>What a stranger sees when they click your name</h3></div>' + _p + '</div>')
    if has_site:
        _w = ""   # the screenshot itself is already at the top of the page
        _big = _first_sentence((critique or {}).get("headline_problem", ""))
        _w += (f'<div class="know-score"><span class="ks-num">{sc}</span><span class="ks-den">/10</span>'
               f'<span class="ks-lbl">Your {page_word} score. The average is {MARKET_AVG_10}.</span></div>')
        if _big:
            _w += f'<div class="know-k">The biggest thing in the way</div><p>{html.escape(_big)}</p>'
        _parts.append(
            '<div class="know-card"><div class="know-h"><span class="kn">Your website</span>'
            f'<h3>What a stranger sees when they land on your {page_word}</h3></div>' + _w + '</div>')
    _seen = [n for n, ok in (("your market", trigs), ("your profile", has_profile),
                             ("your website", has_site)) if ok]
    if len(_seen) > 1:
        _seen_txt = ", ".join(_seen[:-1]) + " and " + _seen[-1]
        _join = (f'<div class="know-join"><b>You&rsquo;ve now seen {_seen_txt}.</b> They should all be '
                 'saying the same thing, in your buyer&rsquo;s words. Right now each one is written in '
                 'yours. The rest of this page is about closing that gap.</div>')
    else:
        _join = ""
    # A coach with only a website (no triggers, no profile) already has all of it in the hero above.
    know_html = ("" if not (_parts and lead) else
                 '<div class="know-section"><div class="section-eyebrow">Everything we&rsquo;ve looked at, '
                 'in one place</div>' + "".join(_parts) + _join + '</div>')

    # The hero picture: their website if we have it, otherwise Angelo with the file. Their banner
    # sits in the section below, so it is not shown twice.
    if shot:
        hero_pic = f'<img src="{shot}" alt="Your coaching website homepage" loading="eager">'
    else:
        hero_pic = ('<div class="sc-placeholder"><img src="/angelo_file.png" alt="Angelo with your '
                    'Marketing Intelligence File"></div>')

    # Where they are in the funnel. A coach with no website skipped step 3.
    _skipped = () if (has_site or not lead) else (3,)
    steps_bar = _brand.steps_html(4, skipped=_skipped) if lead else ""
    eyebrow = f"Prepared for {fn}" if first_name and first_name.lower() != "coach" else "Your Marketing Intelligence File"
    if has_site:
        bridge = ('So here is the plan. First, the areas that will grow your business fastest, the ones we '
                  'found when we read your page. Then, why this happens to almost every coach. Once you can '
                  'see the why, you can make a sound decision about what to do next.')
    else:
        bridge = ('So here is the plan. First, everything we&rsquo;ve looked at so far, in one place. Then, '
                  'why this happens to almost every coach. Once you can see the why, you can make a sound '
                  'decision about what to do next.')

    # Customer-safe checkout: a live Stripe link when configured, an honest note when not.
    if STRIPE_PAYMENT_LINK:
        checkout_inner = (
            '<div class="lock-icon">&#128274;</div>'
            '<div class="cf-label">Secure checkout</div>'
            '<div class="cf-note">Card payment handled securely by Stripe.</div>'
            f'<a class="cta-btn" href="{html.escape(STRIPE_PAYMENT_LINK, quote=True)}">{buy_btn}</a>')
    else:
        checkout_inner = (
            '<div class="lock-icon">&#128274;</div>'
            '<div class="cf-label">Secure checkout</div>'
            '<div class="cf-note">Checkout opens here very soon. Your link stays live, so you can come back any time.</div>'
            f'<button class="cta-btn" disabled>{buy_btn}</button>')

    return f"""<!doctype html><html lang="en-GB"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Your Marketing Intelligence File | {fn}</title>
{_brand.head_meta("/salespage", index=False)}
<style>{_SALES_CSS}</style></head><body>

  <nav class="site-nav">
    <img src="/angelo.png" alt="Going Beyond The Illusion">
    <span class="brand-name">GOING BEYOND THE ILLUSION</span>
  </nav>

  <div class="first-fold-section">
    <div class="ff-header">
      {steps_bar}
      <div class="ff-eyebrow">{eyebrow}</div>
      <h1 class="ff-h1">{h1_line}</h1>
    </div>
    <div class="first-fold-inner">
      <div class="ff-left">
        {opener_html}
        {stranger_html}
      </div>
      <div class="ff-right">
        <div class="screenshot-container{'' if shot else ' no-shot'}">
          {hero_pic}
        </div>
      </div>
    </div>
    {hook_html}
    <div class="ff-bridge">
      <p>{bridge}</p>
    </div>
    <div class="steps-wrap">
      <img class="steps-img" src="/angelo_steps.png" alt="Angelo pointing up the three steps of this page">
      <span class="step-lbl s1">The areas</span>
      <span class="step-lbl s2">The why</span>
      <span class="step-lbl s3">Your decision</span>
    </div>
  </div>

  <div class="wrap">

  {know_html}

  <!-- SECTION 2: THE AREAS — their own evidence, growth-framed heading (David's pick).
       Website only: these are the weakest of their website scores. -->
  {"" if not has_site else f'''<div class="evidence-section">
    <h2 class="area-h">The areas that will grow your business fastest</h2>
    {criteria_html}
    {cost_html}
  </div>'''}

  <!-- SECTION 3: THE WHY — the report said WHAT is wrong; this chapter explains WHY it happens.
       Thesis + their own words as live evidence, then the four roots. -->
  <div class="why-section">
    <div class="steps-wrap mini">
      <img class="steps-img" src="/angelo_steps.png" alt="You are here: the why">
      <span class="step-lbl s1 dim">The areas</span>
      <span class="step-lbl s2">The why</span>
      <span class="step-lbl s3 dim">Your decision</span>
      <span class="step-here pos2">You are here</span>
    </div>
    <div class="section-eyebrow">Why this happens to almost every coach</div>

    <div class="card">
      <h2>Your words do not match the thoughts already inside your client&rsquo;s head.</h2>
      <p>That does not happen because you are careless or short of talent. To see what is
      actually going on, look at the words we found on your {page_word}, next to the words your buyer
      actually uses.</p>

      <div style="margin-top:18px;font-size:12px;letter-spacing:.14em;text-transform:uppercase;
        color:var(--accent-ink);font-weight:700;margin-bottom:10px">The Messaging X-Ray</div>
      <div class="xray-box">
        <div class="xray-panel before">
          <div class="xray-screen" style="font-size:16px;letter-spacing:.02em;font-style:italic;padding:18px 22px;text-align:center">{tok}</div>
          <div class="xray-meta">
            <div class="xm-label">What your {page_word} says</div>
            <div class="xm-body">These words describe what you offer. A potential client is not searching for what you offer.
            They are searching for relief from a specific problem. These words do not name it.</div>
          </div>
        </div>
        <div class="xray-panel after">
          <div class="xray-screen" style="font-size:13px;line-height:1.6;padding:18px 22px;text-align:left">&ldquo;I cannot stop thinking about&hellip;&rdquo;<br>&ldquo;I wake up every morning and&hellip;&rdquo;<br>&ldquo;I have tried everything and&hellip;&rdquo;</div>
          <div class="xray-meta">
            <div class="xm-label">What your buyer actually says</div>
            <div class="xm-body">The sort of thing your market really types when they go looking for help and
            nobody is watching. When your page uses words like these, strangers stop and read.</div>
          </div>
        </div>
      </div>

      <p style="margin-top:16px">Each one is abstract. Each one could sit on any coaching page on the internet.
      When a stranger arrives on your page and reads words that do not describe their specific problem,
      they do not think &ldquo;this coach is too generic.&rdquo; They think &ldquo;this is not for me&rdquo;
      and they leave. The problem is not your design or your badges. It is the words.</p>
      <p>Each of those terms means something specific to you.
      To a cold stranger who has never met you, they describe nobody&rsquo;s life in particular.
      Replacing them with different abstract terms is not a fix. The fix is to find out what language
      your specific buyer uses when they describe their own problem, and use those words instead.
      That is a research question, not a writing question.</p>
    </div>

    {voice_html}

    <!-- The four roots in one picture: four suppliers of words feed the page from the coach's
         side; the buyer's head sits apart with nothing flowing from it. The missing arrow IS
         the argument — the cards below just expand what the eye already agreed to.
         Desktop draws it in chalk on Angelo's blackboard; small screens get the card version. -->
    <div class="board-wrap">
      <img class="board-img" src="/angelo_board.png" alt="Angelo at the blackboard: where your words came from">
      <div class="board-lay">
        <div class="rm-flow">
          <div class="rm-col">
            <div class="rm-h">Where your words came from</div>
            <div class="rm-pill">Your view from the inside</div>
            <div class="rm-pill">Coaches copying coaches</div>
            <div class="rm-pill">The opinions you paid for</div>
            <div class="rm-pill">Your own way out</div>
          </div>
          <div class="rm-arrow ok"><span class="rm-glyph">&rarr;</span><span class="rm-albl">all of it</span></div>
          <div class="rm-page">Your<br>{page_word}</div>
          <div class="rm-arrow no"><span class="rm-glyph">&#10005;</span><span class="rm-albl">none of it</span></div>
          <div class="rm-col">
            <div class="rm-h">Your buyer&rsquo;s head</div>
            <div class="rm-buyer">&ldquo;I cannot stop thinking about&hellip;&rdquo;</div>
          </div>
        </div>
        <p class="rm-cap">All four of those wrote your page. The one voice that never arrived is your buyer&rsquo;s.</p>
      </div>
    </div>
    <div class="roots-map">
      <div class="rm-h">Where your words came from</div>
      <ol class="rm-list">
        <li>Your view from the inside</li>
        <li>Trends: coaches copying coaches</li>
        <li>The opinions you paid for</li>
        <li>Your own way out of the problem</li>
      </ol>
      <p class="rm-mid">All four of those wrote your {page_word}. Here is the one voice that never arrived.</p>
      <div class="rm-missing">
        <div class="rm-mh">Your buyer&rsquo;s head</div>
        <div class="rm-buyer">&ldquo;I cannot stop thinking about&hellip;&rdquo;</div>
      </div>
    </div>

    <div class="roots-grid">
    <div class="protocol-container">
      <div class="pc-label">Root of the problem 1</div>
      <h3>Nobody can see their own business from the outside.</h3>
      <p>You built this business from the inside, so you describe it from the inside. You know what your
      coaching does, so that is what the page says. But your buyer has never been inside. They only know
      what their problem feels like.</p>
      <p>Nobody sees their own business the way a stranger sees it. Not you, and not us either.</p>
    </div>

    <div class="protocol-container">
      <div class="pc-label">Root of the problem 2</div>
      <h3>The trends are coaches copying coaches.</h3>
      <p>When you look around for how to write your page, you look at other coaches. The sites that look
      professional. The phrases everyone uses. But we have read {cnt} coaching homepages, and
      {PCT_FAIL_5SEC}% fail the five-second test.</p>
      <p>That is who the trends come from. Follow them, and you inherit their results.</p>
    </div>

    <div class="protocol-container">
      <div class="pc-label">Root of the problem 3</div>
      <h3>The people you hired could only give you opinions.</h3>
      <p>Maybe you paid for help. A designer, a brand expert, a business coach, a course. Here is the
      problem: they gave you their opinion. It may have been a good opinion.</p>
      <p>But an opinion is not evidence, and nobody you hired was holding your buyer&rsquo;s actual words.</p>
    </div>

    <div class="protocol-container">
      <div class="pc-label">Root of the problem 4</div>
      <h3>You got through the problem you now fix.</h3>
      <p>That is exactly why you are good at fixing it. But it also means you talk like someone on the
      other side of it, while your buyer is still in it.</p>
      <p>You talk like the expert who fixed the problem. They talk like someone who still has it.
      Those are two different languages.</p>
    </div>
    </div>

    <div class="card">
      <p><strong>Put those together and the mystery disappears.</strong> Nothing in your world contains
      your buyer&rsquo;s actual words. Not your own head, and not anyone you hired. So the page sounds
      like you, because your view is all anyone ever had to work with.</p>
      <p>That is why rewriting the page with the same ingredients gets the same result.</p>
    </div>
  </div>

  <!-- SECTION 4: PERMISSION, THEN THE CURE. The pitch-gate is the page's hinge (David): navy like
       the hero and the checkout, gold at the door, so the reader visibly crosses into the pitch. -->
  <div class="pitch-gate">
    <div class="pg-label">Before we go on</div>
    <h2>May we show you what the fix looks like?</h2>
    <p>More opinions will not fix it, and neither will trying harder with the same ingredients. The
    missing ingredient is <b>your buyer&rsquo;s actual words, as real evidence</b>. Here it is.</p>
  </div>

  <!-- What the File is -->
  <div class="product-reveal" id="file">
    <img class="mi-img" src="/angelo_file.png" alt="Angelo with your Marketing Intelligence File">
    <div class="pr-eyebrow">The Marketing Intelligence File</div>
    <h2>The exact words your buyers use when they describe their own problem.</h2>
    <p>The raw version, not the polished one. Here is what the file puts in your hands:</p>
    <ul class="fasc">
      <li><b>The exact words your buyers type at 11pm,</b> so your headline says what they are already thinking.</li>
      <li><b>What your market will happily pay to fix, and what they will not,</b> so you never build the wrong offer again.</li>
      <li><b>The real reason buyers talk themselves out of hiring a coach,</b> and the line that answers it before they say it.</li>
      <li><b>The one thing your buyer wants that you have never put into words.</b> It is the reason they pick one coach over another.</li>
      <li><b>Who is actually spending money in your market right now,</b> built from evidence, not an avatar exercise.</li>
      <li><b>The fears they do not say out loud,</b> and the outcome they picture when they imagine the problem gone.</li>
      <li><b>The raw material for everything you write, from your {surface} to your emails.</b> Load the file into any AI tool and what comes out stops sounding like every other coach alive.</li>
    </ul>
    <p class="fasc-close">There is no template here and nothing to fill in yourself. This is real
    research into your specific market, built on {cnt} coaching websites read and 2,000 books your market
    bought to fix their own problems.</p>
    {mid_cta}
  </div>

  <!-- The benefits -->
  <div class="payoffs-section">
    <div class="section-eyebrow">What becomes possible when your words match your buyer&rsquo;s thoughts</div>
    <div class="payoffs-grid">

      <div class="payoff-tile">
        <div class="pt-icon">&#127919;</div>
        <div class="pt-title">The right people get in touch</div>
        <div class="pt-body">
          <p>When your page says what your buyer is already thinking, the right people recognise themselves and reach out.</p>
          <p>More clients, the right ones, and the growth to reach your next level.</p>
        </div>
      </div>

      <div class="payoff-tile">
        <div class="pt-icon">&#9997;&#65039;</div>
        <div class="pt-title">Writing stops being the hard part</div>
        <div class="pt-body">
          <p>The file gives you the words for everything you write, from your {surface} to your emails. No more staring at a blank page wondering what to say.</p>
          <p>You read what your buyer says, and you answer it.</p>
        </div>
      </div>

      <div class="payoff-tile">
        <div class="pt-icon">&#128222;</div>
        <div class="pt-title">Sales calls get easier</div>
        <div class="pt-body">
          <p>When your public words show you understand the problem, people arrive at the call already half-decided.</p>
          <p>You spend less time convincing and more time coaching.</p>
        </div>
      </div>

      <div class="payoff-tile">
        <div class="pt-icon">&#129517;</div>
        <div class="pt-title">You stop wondering and start knowing</div>
        <div class="pt-body">
          <p>Every decision, from your next offer to your next post, rests on real facts about what your market pays to fix.</p>
          <p>Feeling sure and being right finally point the same way.</p>
        </div>
      </div>

    </div>
  </div>

  <!-- The four things coaches say back. Each card concedes the point, then answers it.
       Two short paragraphs each, one idea per paragraph. -->
  <div class="assumptions-section">
    <div class="section-eyebrow">The four things coaches go back to</div>
    <p class="a-intro">Every one of them feels like progress. None of them move the business forward,
    because they all start in the same place: what you already believe, not what your buyer said.</p>

    <div class="assumption has-art">
      <img class="a-art" src="/belief1.png" alt="Angelo painting fresh colour over a cracked website">
      <div class="a-body">
        <div class="a-label">Belief 1</div>
        <h3>&ldquo;I just need to tweak my messaging.&rdquo;</h3>
        <p>The paint was never the problem, {fn}. The page is built around what you offer, and a
        stranger is searching for their problem.</p>
        <p>And any new words come from the same place the old ones did. <b>Feeling sure and being
        right are not the same thing.</b> Nothing changes.</p>
      </div>
    </div>

    <div class="assumption has-art">
      <img class="a-art" src="/belief2.png" alt="Angelo looking past a handful of happy clients at the crowd of strangers">
      <div class="a-body">
      <div class="a-label">Belief 2</div>
      <h3>&ldquo;I already talk to my clients every day. I know exactly what they want.&rdquo;</h3>
      <p>Your clients talk to you after they decided to hire you. A small, loyal sample. It tells you
      almost nothing about <b>the strangers who arrived last Tuesday and left without getting in
      touch.</b></p>
      <p>Those strangers are most of your market. They searched in their own words, and your clients
      cannot tell you what those words are.</p>
      </div>
    </div>

    <div class="assumption has-art">
      <img class="a-art" src="/belief3.png" alt="Angelo watching paid traffic pour in one door of a website and straight out the other">
      <div class="a-body">
        <div class="a-label">Belief 3</div>
        <h3>&ldquo;My words are fine. I just need more people to see the page.&rdquo;</h3>
        <p>If ten people arrive and nobody gets in touch, a hundred will give you ten times the
        silence, and you will have paid for the ads.</p>
        <p>Traffic multiplies what a page already does. Fix the words first, so the traffic has
        something to work with.</p>
      </div>
    </div>

    <div class="assumption has-art">
      <img class="a-art" src="/belief4.png" alt="Angelo at a laptop, surrounded by AI tools and question marks">
      <div class="a-body">
        <div class="a-label">Belief 4</div>
        <h3>&ldquo;Can&rsquo;t I just use AI to write my research for free?&rdquo;</h3>
        <p>Ask AI about your market and it hands back the same words every other coaching page uses:
        &ldquo;empower&rdquo;, &ldquo;mindset&rdquo;, &ldquo;clarity&rdquo;. That is what it learned
        from. <b>It is the problem you started with.</b></p>
        <p>We don&rsquo;t ask AI what your market wants. We read where your market speaks, and pull out
        the words they use when nobody is selling to them.</p>
      </div>
    </div>
  </div>

  <!-- Proof of the cure: three coaches on video -->
  <div class="video-section">
    <div class="evidence-eyebrow">Three coaches who fixed the same problem</div>
    <p>They had low scores. Their words described what they offered, not what their buyers were already searching for. Below is what happened when that changed.</p>
    <div class="evidence-grid">

      <div class="video-col">
        <div class="video-block">
          <div class="video-embed shorts">
            <iframe src="https://www.youtube.com/embed/I2Q-BU3CQjo"
              title="Chad Peterson case study"
              allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
              allowfullscreen></iframe>
          </div>
          <div class="video-copy">
            <h3>A language fix that corrected a blind spot for a coach in South America.</h3>
            <p>Chad explains how the Marketing Intelligence data forced him to change who he was speaking to. He discovered the exact questions his audience asks online at two in the morning.</p>
          </div>
        </div>
      </div>

      <div class="video-col">
        <div class="video-block">
          <div class="video-embed">
            <iframe src="https://www.youtube.com/embed/bdnCbMnHaZo"
              title="David Hyner case study"
              allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
              allowfullscreen></iframe>
          </div>
          <div class="video-copy">
            <h3>Why ignoring standard advice gives you real authority.</h3>
            <p>David breaks down what happened when he replaced fill-in-the-blank templates with hard customer facts.</p>
          </div>
        </div>
        <div class="video-block">
          <div class="video-embed">
            <iframe src="https://www.youtube.com/embed/JJf6rFjWqds"
              title="Brandon Croud deep-dive case study"
              allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
              allowfullscreen></iframe>
          </div>
          <div class="video-copy">
            <h3>Long-term results after switching from instinct to evidence.</h3>
            <p>Brandon shows the financial difference, in his own numbers, between pages built on instinct and pages built on real buyer data.</p>
          </div>
        </div>
      </div>

    </div>
  </div>

  <!-- What you get -->
  <div class="protocol-section" id="inside">
    <div class="reveal-plate">
      <div class="section-eyebrow">Inside your Marketing Intelligence File</div>
      <h2 class="protocol-h">Everything you need to stop sounding like every other coach.</h2>
      <p class="reveal-meta">Three parts. Built from research into your market, not from a template.</p>
    </div>

    <div class="protocol-container">
      <div class="pc-label">Part one of three</div>
      <h3>The Buyer Portrait</h3>
      <p>A detailed picture of the real person buying in your niche, built from evidence, so readers
      stop leaving without a word.</p>
      <ul>
        <li><b>Your real buyer.</b> A precise profile of who is actually spending money in your market right now, built from real buying signals, not a generic age bracket.</li>
        <li><b>3 AM Crisis Log.</b> A map of the specific real-life situations that keep your buyer awake, and what they typed into their phone at midnight.</li>
        <li><b>The Deep Emotions.</b> The feelings driving those moments: what they are scared of, and what they are desperate to stop feeling.</li>
        <li><b>What they want to feel, see, and touch.</b> The exact outcomes they are picturing when they imagine the problem being gone. In their words, not yours.</li>
        <li><b>Their secret hangups.</b> The hidden reasons they talk themselves out of buying. The doubts they do not say out loud when they speak to a coach.</li>
      </ul>
    </div>

    <div class="protocol-container">
      <div class="pc-label">Part two of three</div>
      <h3>The Buyer Language Guide</h3>
      <p>A cut-list of the words on your page and the words to use instead, so readers stop skimming
      past you.</p>
      <ul>
        <li><b>The clich&eacute; cut list.</b> A line-by-line audit of the abstract terms already found on your page, including the ones we found ourselves: <em>{tok}</em>. Each one explained plainly, with the reason it registers as noise to a potential client.</li>
        <li><b>The AI slop list.</b> A reference list of the predictable phrase styles that mark your writing as generated and generic. Things like &ldquo;unlock your potential&rdquo;, &ldquo;on your journey&rdquo;, and &ldquo;transform your life&rdquo;. Buyers have seen these lines everywhere, so they slide right past them.</li>
        <li><b>The words premium buyers use.</b> The specific phrases clients reach for when they are ready to spend money. The language that shows them you understand the problem they are living with, not just the solution you sell.</li>
      </ul>
    </div>

    <div class="protocol-container">
      <div class="pc-label">Part three of three</div>
      <h3>The Master Prompt</h3>
      <p>Everything above, packed into one prompt for any AI tool, copywriter or VA, so you never face
      a blank page again.</p>
      <p>Paste it into ChatGPT or Claude and the output reads like a real human wrote it about a real
      problem.</p>
      <p>Without this data sitting underneath it, any AI tool just repeats the same coaching clich&eacute;s it has seen a thousand times. <b>With this data loaded in, it writes from your buyer&rsquo;s actual reality.</b> The output stops sounding like every other coach on the internet and starts sounding like someone who understands the specific person reading it.</p>
      <p>You are not locked into using AI. You can hand this file to a copywriter, a VA, or use it yourself. It works the same way in any of those hands because the facts it contains do not change.</p>
    </div>
  </div>

  <!-- What happens next: the door they can see behind (objective 5). Step 1 carries their
       goals (objective 4): the questions ask where they want the business to go. -->
  <div class="next-section">
    <div class="section-eyebrow">What happens next</div>
    <ol class="next-steps">
      <li><b>You tell us about your business.</b> A few short questions: who you serve, what you sell,
      and where you want the business to go.</li>
      <li><b>We run the research.</b> The engine reads the evidence for your specific market, and a
      person checks every file before it goes out.</li>
      <li><b>Your Marketing Intelligence File arrives in your inbox,</b> within 5 working days.</li>
      <li><b>You put it to work everywhere.</b> Your {surface}, your posts, your emails, your next offer.
      One file, every surface, all of it pulling toward the same buyers.</li>
    </ol>
  </div>

  <!-- Price and guarantee -->
  <div class="product-reveal">
    <div class="pr-eyebrow">The price, and the guarantee</div>
    <p class="price-anchor">Real market research is normally something only big companies can pay for.
    Agencies charge thousands of pounds for even a small study, because a human analyst combs through the
    sources one by one. Our research engine has already done years of that reading, and a person still checks
    every file before it goes out. That is how corporate-level research reaches you at a coach&rsquo;s price.</p>
    <div class="price-main">&pound;75 <span>(one payment, nothing recurring)</span></div>

    <div class="guarantee-block">
      <div class="g-copy">
        <div class="g-label">7-Day Certainty Guarantee</div>
        <p>Read your file. If it does not show you words and facts about your buyers that are new to you,
        tell us within 7 days and we will refund you in full. No forms, no awkward conversation.</p>
        <p>The person who checks every file before it goes out is me, <b>David Poole</b>. If a file is not
        right, it does not go out.</p>
        <p>We can make this offer because the evidence is already in: {cnt} coaching websites read, and 2,000
        books analysed, the books your market bought to fix their own problems. We know what your market keeps
        paying for. <b>The risk is on us, not your wallet.</b></p>
      </div>
      <img class="angelo-relax" src="/angelo_relaxed.png" alt="Angelo, relaxed. The risk is on us.">
    </div>
    {mid_cta}
  </div>

  <!-- The close -->
  <div class="steps-wrap mini">
    <img class="steps-img" src="/angelo_steps.png" alt="You are here: your decision">
    <span class="step-lbl s1 dim">The areas</span>
    <span class="step-lbl s2 dim">The why</span>
    <span class="step-lbl s3">Your decision</span>
    <span class="step-here pos3">You are here</span>
  </div>
  <div class="narrative-bridge">
    <div class="nb-label">So what now?</div>
    <h2>You cannot write your way out of this.</h2>
    <p>You can rewrite your {page_word}. You can hire a copywriter. You can ask AI to help. None of it
    changes what your buyer is already thinking before they arrive.</p>
    <p>The only fix is finding out what they think, in their words. That is what the Marketing
    Intelligence File gives you.</p>
    <p>You now have three options.</p>
  </div>

  <div class="three-choices">
    <div class="tc-label">Three options</div>

    <div class="choice-block">
      <div class="cb-num">Option 1</div>
      <h3>Do nothing</h3>
      <p>The strangers who left your page last month will leave it again next month.
      Without new facts about your buyers, the words on your page stay where they are, and so do the results.</p>
    </div>

    <div class="choice-block">
      <div class="cb-num">Option 2</div>
      <h3>Rewrite it yourself</h3>
      <p>Rewrite your {page_word} using the same instinct that wrote the current version.
      The words will change. The facts behind them will not.</p>
    </div>

    <div class="choice-block">
      <div class="cb-num">Option 3</div>
      <h3>Get the facts</h3>
      <p>For &pound;75, one time, our research engine maps the exact vocabulary your specific buyers
      use when they are ready to spend money. Your page starts working.</p>
      {mid_cta}
    </div>
  </div>

  <!-- CHECKOUT -->
  <div class="checkout-section" id="checkout">
    <div class="cta-angelo-wrap">
      <img class="cta-angelo" src="/angelo_cta.png" alt="Angelo: {bub}">
      <span class="bubble-txt">{bub}</span>
    </div>
    <h2>Get My Marketing Intelligence File</h2>
    <div class="cs-sub">Your niche. Your buyers&rsquo; actual language. &pound;75, one-time. No subscription.</div>
    <div class="checkout-form-placeholder">
      {checkout_inner}
    </div>
    <p class="guarantee">Secure payment &middot; Instant confirmation &middot; Delivered within 5 working days &middot; 7-Day Certainty Guarantee</p>
  </div>

</div>""" + _brand.footer_html() + """</body></html>"""


# The PAGE template above IS the homepage: hero, the audit form, Angelo's plan, then {result}
# underneath. Every later page in the funnel wants its stylesheet and nothing else. Rendering a
# later page in the full shell puts the homepage form back on screen, asking for the first name and
# the email we already hold, which is the one thing the whole token design exists to prevent.
#
# The head half carries no placeholders, so the doubled braces the CSS needs for .format() are
# undoubled by hand here instead.
_HEAD = PAGE.split('<div class="hero-band"><div class="wrap">', 1)[0].replace("{{", "{").replace("}}", "}")


IDENTITY_FIELDS = (
    '<input type="text" name="first_name" id="firstnameinput" placeholder="Your first name" '
    'autocomplete="given-name" autofocus>\n'
    '    <input type="text" name="last_name" id="lastnameinput" placeholder="Your last name" '
    'autocomplete="family-name">\n'
    '    <input type="email" name="email" id="emailinput" placeholder="Your best email address" '
    'autocomplete="email">')


def identity_block(lead):
    """The three identity boxes, or nothing but a token.

    A coach who came through the triggers page already gave us all three, and asking again is the
    exact thing the token exists to stop. The token also keeps their email out of the query string,
    which the three boxes did not: /audit used to be called with the address sitting in the URL.
    """
    if not lead:
        return IDENTITY_FIELDS
    return ('<input type="hidden" name="lead" id="leadinput" value="'
            + html.escape(lead.get("token", "") or "", quote=True) + '">')


def inner_page(result, eyebrow=""):
    """A page in the funnel after the first one. Same styling, no second ask for identity."""
    brow = f'<div class="eyebrow">{eyebrow}</div>' if eyebrow else ""
    return (_HEAD.replace("<!--SEO-->", _brand.head_meta(
                "/social", "Your coaching social media, read the way a stranger reads it",
                index=False))
            + '<div class="hero-band slim"><div class="wrap"><div class="hero">'
            + mascot_img()
            + f'<div class="hero-copy">{brow}</div>'
            + '</div></div></div>'
            + f'<div id="result">{result}</div>\n'
            + _brand.footer_html()
            + '\n</body></html>')


def social_page_form(lead, error="", values=None):
    """The social form for a known coach, with their market's audience worked out."""
    rec = _triggers.report_data(lead.get("niche_match") or "") or {}
    return _social.render_form(
        first_name = lead.get("first_name", "") or "",
        audience   = rec.get("audience", "") or "",
        token      = lead.get("token", "") or "",
        error      = error,
        values     = values,
    )


class Handler(BaseHTTPRequestHandler):
    # socketserver hands this to socket.settimeout, and _read_body leans on it as the stall
    # window: 25 seconds with nothing arriving at all. Any data resets it, so a slow upload is
    # fine and a stopped one is not. Without a timeout, one dead POST parks a worker forever.
    timeout = 25

    def _social_page(self, frag):
        """Wrap a fragment in the social pages' own dark shell, the same look as the triggers pages.

        It used to go through inner_page, the audit's light shell, which also printed a stray
        "11,009 coaching websites read" line above everything.
        """
        return _social.page(frag)

    def _social_report(self, lead):
        """Their profile read back to them, then the two exits. No audit runs here.

        The website half deliberately does not happen on this request. Auditing a site takes real
        time, and making someone wait for it behind a form they have just submitted is how you lose
        them. They gave us the address, we store it, and the website route picks it up.
        """
        rec = _triggers.report_data(lead.get("niche_match") or "") or {}
        audience = rec.get("audience", "") or "your market"
        banner = lead.get("banner_path") or ""
        frag = social_section.render(
            banner_url    = f"/uploads/{banner}" if banner else "",
            bio           = lead.get("bio") or "",
            post          = lead.get("last_post") or "",
            section_label = "Your profile",
        )
        trigs = [(_triggers.SECTION_CATS[k], _triggers._heading(k, rec)) for k in range(6)] if rec else []
        return (_social.report_head(lead.get("first_name", "") or "", audience)
                + (_social.reminder(audience, trigs) if trigs else "")
                + frag
                + _social.exits(lead.get("token", "") or "", lead.get("website") or "",
                                f"{websites_read_count():,}"))

    def _post_social(self):
        """The one route on this app that takes a file from a stranger.

        Order matters. The boundary is checked before the body is read, the body is capped before
        it is allocated, the parts are capped before they are parsed, and the image is opened by
        Pillow before it is ever called an image. Nothing is stored until all of that has passed.
        """
        try:
            boundary = _mp.boundary_from(self.headers.get("Content-Type"))
        except _mp.BadForm:
            self.send_response(400); self.end_headers(); return
        body = self._read_body(11 * 1024 * 1024)    # 10MB image plus the text fields and framing
        if body is None:
            return

        # The token first, because without a coach behind it there is nothing to do and nothing we
        # would be willing to write to disk.
        try:
            fields, files = _mp.parse(body, boundary)
        except _mp.BadForm:
            self.send_response(400); self.end_headers(); return
        lead = get_trigger_lead(_mp.text(fields, "token", 64))
        if not lead:
            self.send_response(302)
            self._safety()
            self.send_header("Location", "/")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return

        bio     = _mp.text(fields, "bio", 2000, keep_newlines=True)
        post    = _mp.text(fields, "post", 4000, keep_newlines=True)
        website = _mp.text(fields, "website", 200)
        values  = {"bio": bio, "post": post, "website": website}

        def again(msg):
            self._send(self._social_page(social_page_form(lead, error=msg, values=values)))

        raw = files.get("banner") or b""            # a browser sends an empty part when none chosen
        banner_name = ""
        if raw:
            try:
                banner_name = _banner.save_for(lead["token"], raw, UPLOADS_DIR)
            except _banner.BadImage as ex:
                again(str(ex)); return
            except OSError:
                again("We couldn't save that image. Try the upload again."); return

        if not (banner_name or bio or post or website):
            again("Give us something to read. Any one of the four is enough."); return

        update_trigger_lead(lead["token"], banner_path=banner_name, bio=bio,
                            last_post=post, website=website)
        mark_step(lead["token"], "social")
        fresh = get_trigger_lead(lead["token"]) or lead
        self._send(self._social_page(self._social_report(fresh)))

    def _read_body(self, max_bytes):
        """Read a request body, or refuse it. Returns bytes, or None having already replied.

        Everything an attacker controls is bounded before anything is allocated. Content-Length is
        required, because it is the only way to apply the cap before reading rather than after.
        Chunked bodies are refused outright: we have no use for them, and accepting a framing we do
        not need is how request smuggling gets in.
        """
        if (self.headers.get("Transfer-Encoding") or "").strip():
            self.send_response(411); self.end_headers(); return None
        raw_len = self.headers.get("Content-Length")
        if raw_len is None:
            self.send_response(411); self.end_headers(); return None
        try:
            length = int(raw_len)
        except (TypeError, ValueError):
            self.send_response(400); self.end_headers(); return None
        if length < 0:
            self.send_response(400); self.end_headers(); return None
        if length > max_bytes:
            self.send_response(413); self.end_headers(); return None

        # Reading a body from a stranger, slowly, without being held open by one.
        #
        # Two facts about a BufferedReader decide the shape of this. It cannot be read again after
        # a timeout, so there is no retrying: the first TimeoutError is the end. And read(n) blocks
        # until it has the whole n, which means a coach on bad mobile data sending 10KB and then
        # pausing loses that 10KB and the request with it. read1() hands back whatever has arrived,
        # so a slow upload makes progress instead of failing.
        #
        # The socket timeout is therefore the stall window: every read that returns data starts a
        # fresh one. An upload that is slow but moving finishes. One that has stopped gets a 408,
        # which still writes fine, because only the read side of the socket is spent.
        hard_stop = time.monotonic() + 180      # a dribbler cannot stay all day by sending a byte
        buf = bytearray()
        while len(buf) < length:
            if time.monotonic() > hard_stop:
                self.send_response(408); self.end_headers(); return None
            try:
                chunk = self.rfile.read1(min(65536, length - len(buf)))
            except TimeoutError:
                self.send_response(408); self.end_headers(); return None
            except OSError:
                return None             # connection is gone, so there is nobody left to reply to
            if not chunk:
                break                   # client stopped early; hand back what we actually got
            buf.extend(chunk)
        return bytes(buf)

    # Sent on every response. A site that takes names and email addresses and has none of
    # these is relying on nothing going wrong. HSTS has no preload: preloading is a one-way
    # door and this does not need it.
    SAFETY_HEADERS = (
        ("Strict-Transport-Security", "max-age=31536000; includeSubDomains"),
        ("X-Content-Type-Options", "nosniff"),
        ("Referrer-Policy", "strict-origin-when-cross-origin"),
        ("X-Frame-Options", "SAMEORIGIN"),
    )

    def _safety(self):
        for k, v in self.SAFETY_HEADERS:
            self.send_header(k, v)

    # One-line cookie banner, Microsoft Clarity (heatmaps and recordings) and Google Analytics 4.
    # Both only load after the visitor clicks OK. Personal pages (noindex) get neither: a coach's
    # own report is theirs and is never recorded.
    CONSENT_BAR = (
        '<div id="ck" style="display:none;position:fixed;left:0;right:0;bottom:0;z-index:9999;'
        'background:#111;color:#fff;font:14px/1.4 system-ui,sans-serif;padding:10px 16px;'
        'text-align:center">This site uses cookies to see how pages are used. '
        '<a href="/cookies" style="color:#fff">Cookie policy</a> '
        '<button id="ck-ok" style="margin-left:8px;padding:4px 12px;cursor:pointer">OK</button> '
        '<button id="ck-no" style="margin-left:4px;padding:4px 12px;cursor:pointer">No thanks</button></div>'
        '<script>(function(){var k="gbti_ck",v=null;try{v=localStorage.getItem(k)}catch(e){}'
        'function go(){(function(c,l,a,r,i,t,y){c[a]=c[a]||function(){(c[a].q=c[a].q||[]).push(arguments)};'
        't=l.createElement(r);t.async=1;t.src="https://www.clarity.ms/tag/"+i;y=l.getElementsByTagName(r)[0];'
        'y.parentNode.insertBefore(t,y);})(window,document,"clarity","script","yxrw0ubway");'
        'var g=document.createElement("script");g.async=1;g.src="https://www.googletagmanager.com/gtag/js?id=G-44PR8ZZ71X";'
        'document.head.appendChild(g);window.dataLayer=window.dataLayer||[];'
        'window.gtag=function(){dataLayer.push(arguments)};gtag("js",new Date());gtag("config","G-44PR8ZZ71X");}'
        'if(v==="yes"){go();return}if(v==="no")return;var b=document.getElementById("ck");b.style.display="block";'
        'function set(x){try{localStorage.setItem(k,x)}catch(e){}b.style.display="none";if(x==="yes")go()}'
        'document.getElementById("ck-ok").onclick=function(){set("yes")};'
        'document.getElementById("ck-no").onclick=function(){set("no")};})();</script>'
    )

    def _send(self, body, code=200):
        if (code == 200 and "</body>" in body and "noindex" not in body
                and 'id="ck"' not in body):
            i = body.rfind("</body>")
            body = body[:i] + self.CONSENT_BAR + body[i:]
        self.send_response(code)
        self._safety()
        self.send_header("Content-Type", "text/html; charset=utf-8")
        # Never cache the tool's HTML, so a code change always shows on a plain refresh (no more stale pages).
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        self.send_header("Pragma", "no-cache")
        data = body.encode("utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _send_bytes(self, data, ctype, cache=""):
        self.send_response(200)
        self._safety()
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        if cache:
            self.send_header("Cache-Control", cache)
        self.end_headers()
        # A HEAD asks the same question as a GET and wants only the answer's headers, so
        # everything above runs and the body is the one thing left out.
        if self.command != "HEAD":
            self.wfile.write(data)

    def do_HEAD(self):
        """Same work as a GET, minus the body.

        Left unimplemented this returned 501, which is what a link checker or an uptime
        monitor sees when it asks politely whether a page is there. _send and _send_bytes
        drop the body when the method is HEAD, so the headers a caller gets here are the
        headers a browser would get.
        """
        self.do_GET()

    def _redirect_to_canonical_host(self, parsed):
        """Send anything arriving on an old hostname to the one address we publish.

        The site answered on go.goingbeyondtheillusion.com before it answered on the apex,
        so that name is in sent emails, in the sitemap Google already read, and in whatever
        anybody bookmarked. Serving the same pages on both addresses is two sites competing
        for one set of words, and a canonical tag only asks a crawler to ignore the copy.
        A 301 says the copy is gone and moves the link with it.

        Only the host changes. The path and the query string are carried across untouched,
        because a coach following a link with their token in it must land on their own page
        and not on the homepage.
        """
        canonical = urlparse(_brand.BASE_URL).netloc
        host = (self.headers.get("Host") or "").split(",")[0].strip()
        # A missing Host, or one we cannot read, is not a reason to bounce anybody.
        if not host or not canonical or host.lower() == canonical.lower():
            return False
        # Local runs answer on localhost and 127.0.0.1 and must stay where they are.
        if host.split(":")[0] in ("localhost", "127.0.0.1", "[::1]"):
            return False
        target = f"{urlparse(_brand.BASE_URL).scheme}://{canonical}{parsed.path}"
        if parsed.query:
            target += "?" + parsed.query
        self.send_response(301)
        self._safety()
        self.send_header("Location", target)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        return True

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if self._redirect_to_canonical_host(parsed):
            return
        if path in ("/angelo.png", "/inter.woff2", "/serif.woff2", "/outfit.woff2", "/angelo_up.png", "/angelo_down.png",
                    "/angelo_unsure.png", "/angelo_reading.png", "/angelo_typing.png", "/angelo_file.png",
                    "/angelo_cta.png", "/angelo_relaxed.png", "/angelo_steps.png", "/angelo_plan.png",
                    "/angelo_board.png",
                    "/belief1.png", "/belief2.png", "/belief3.png", "/belief4.png",
                    "/david.jpg", "/angelo-hero.webp", "/angelo-nav.webp", "/angelo_reading.webp",
                    "/david-sm.webp", "/favicon.ico"):
            fpath = os.path.join(os.path.dirname(os.path.abspath(__file__)), path.lstrip("/"))
            if os.path.exists(fpath):
                ctype = ("font/woff2" if path.endswith(".woff2")
                         else "image/jpeg" if path.endswith(".jpg")
                         else "image/webp" if path.endswith(".webp")
                         else "image/x-icon" if path.endswith(".ico") else "image/png")
                with open(fpath, "rb") as f:
                    # A year, because these are our own fonts and drawings and they change
                    # about never. When one does change it needs a new filename, which is
                    # the price of not making every visitor fetch Angelo twice.
                    self._send_bytes(f.read(), ctype, cache="public, max-age=31536000, immutable")
            else:
                self.send_response(404); self.end_headers()
            return
        if path.startswith("/blog/images/"):
            # Pictures that belong to blog posts. Everything here is a file we committed,
            # but the name still gets basename()'d and checked against a list of types
            # rather than trusted, so no request can walk out of the directory.
            name = os.path.basename(path[len("/blog/images/"):])
            ext = os.path.splitext(name)[1].lower()
            fpath = os.path.join(_pages.IMAGE_DIR, name)
            if name and ext in _pages._IMG_TYPES and os.path.isfile(fpath):
                with open(fpath, "rb") as f:
                    self._send_bytes(f.read(), _pages._IMG_TYPES[ext],
                                     cache="public, max-age=31536000, immutable")
            else:
                self.send_response(404); self.end_headers()
            return
        if path.startswith("/uploads/"):
            # A coach's own uploaded banner. Everything we write here is a .webp we made
            # ourselves and named from the lead token, so the filename is checked against that
            # shape rather than trusted. basename() on top of it, so no path can climb out of
            # the uploads directory.
            name = os.path.basename(path[len("/uploads/"):])
            ok = name.endswith(".webp") and name[:-5].replace("-", "").replace("_", "").isalnum()
            fpath = os.path.join(UPLOADS_DIR, name) if ok else ""
            if fpath and os.path.isfile(fpath):
                with open(fpath, "rb") as f:
                    self._send_bytes(f.read(), "image/webp")
            else:
                self.send_response(404); self.end_headers()
            return
        if path == "/offer":
            # /offer used to serve a short generic draft. The real pitch is now the PERSONALISED
            # salespage, so this redirects and carries the domain across. Kept as a route (rather than
            # deleted) because the address is already out in the wild: sent emails, the report's older
            # CTAs, and anything retargeting-tagged. OFFER_PAGE stays defined but is no longer served.
            _dom = (parse_qs(parsed.query).get("domain", [""])[0]).strip()
            _to = "/salespage?domain=" + _url_quote(_dom, safe="") if _dom else "/salespage"
            self.send_response(302)
            self._safety()
            self.send_header("Location", _to)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return
        if path == "/social":
            # Step two. We already have their name, email and market from the triggers page, so the
            # token is the identity and this form asks for none of it again. No token means we have
            # nobody to attach the upload to and no way to reach them, so they go back to step one
            # rather than leaving us an orphan row and a file nobody owns.
            lead = get_trigger_lead((parse_qs(parsed.query).get("lead", [""])[0]).strip())
            if not lead:
                self.send_response(302)
                self._safety()
                self.send_header("Location", "/")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                return
            # Somebody who has already done this step gets their report back, not a blank form.
            # The link lands in an email and gets bookmarked, and a coach returning to it should
            # find what they filled in, not be asked for it a second time.
            if lead.get("social_at"):
                self._send(self._social_page(self._social_report(lead)))
            else:
                self._send(self._social_page(social_page_form(lead)))
            return
        if path == "/llms.txt":
            # Plain-language brief for language models. The numbers in it are ours, so a
            # model that uses them has to name us.
            self._send_bytes(_brand.llms_txt(_pages._read_posts()).encode("utf-8"),
                             "text/plain; charset=utf-8")
            return
        if path == "/robots.txt":
            self._send_bytes(_brand.robots_txt().encode("utf-8"), "text/plain; charset=utf-8")
            return
        if path in ("/feed.xml", "/rss.xml"):
            self._send_bytes(_brand.rss_xml(_pages._read_posts()).encode("utf-8"),
                             "application/rss+xml; charset=utf-8")
            return
        if path == "/sitemap.xml":
            # Blog posts are files on disk, so the sitemap is built from whatever is
            # actually there rather than a list that drifts out of date.
            posts = [(f"/blog/{p['slug']}", p.get("date", "")) for p in _pages._read_posts()]
            self._send_bytes(_brand.sitemap_xml(posts).encode("utf-8"),
                             "application/xml; charset=utf-8")
            return
        # The WordPress site that was here until 2024 left 490 addresses behind, and links
        # to some of them are still out there. Where a post on the new site answers the same
        # question, that is a permanent move and gets a 301. Everything else falls through
        # to the 404 it deserves. See brand.LEGACY_REDIRECTS for why most of them do.
        _legacy = _brand.legacy_target(path)
        if _legacy:
            self.send_response(301)
            self._safety()
            self.send_header("Location", _legacy)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return
        if path == "/triggers":
            # The landing page moved to the root. This address is already in sent emails and
            # links, so it redirects rather than 404s, and it is a permanent move.
            self.send_response(301)
            self._safety()
            self.send_header("Location", "/")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return
        # The pages that are not the funnel. Flat routes, no query strings, nothing
        # stored: these are the ones a stranger or a regulator reads.
        if path in ("/about", "/blog", "/book-a-call", "/methodology", "/privacy", "/terms", "/cookies"):
            self._send({
                "/about": _pages.render_about,
                "/blog": _pages.render_blog_index,
                "/book-a-call": _pages.render_book_call,
                "/methodology": _pages.render_methodology,
                "/privacy": _pages.render_privacy,
                "/terms": _pages.render_terms,
                "/cookies": _pages.render_cookies,
            }[path]())
            return
        if path.startswith("/blog/"):
            # The slug comes off the filename of a post WE wrote, so anything that is not
            # a plain slug is a probe rather than a reader. Send it back to the index.
            slug = path[len("/blog/"):].strip("/")
            # Posts used to live at /blog/2026-09-29-slug. Those addresses are in Google and in
            # sent emails, so a dated slug is a permanent move to the undated one.
            _m = re.fullmatch(r"\d{4}-\d{2}-\d{2}-([a-z0-9-]{1,80})", slug)
            if _m and any(p_["slug"] == _m.group(1) for p_ in _pages._read_posts()):
                self.send_response(301)
                self._safety()
                self.send_header("Location", "/blog/" + _m.group(1))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                return
            post = _pages.render_post(slug) if re.fullmatch(r"[a-z0-9-]{1,80}", slug) else None
            if post:
                self._send(post)
            else:
                # A post that does not exist gets a 404, not a redirect to the index. A
                # redirect tells a search engine the page moved, so it keeps the dead URL
                # alive and reads the whole thing as a soft 404.
                self._send(_pages.render_missing_post(), code=404)
            return
        if path == "/mockup/website":
            # NOT a mockup. This re-renders a REAL stored audit, so David is looking at what the
            # product actually produces today rather than something I drew.
            #
            # Which is exactly why it cannot be open on the live site. It takes a domain off the
            # query string, looks the audit up with no token, and renders it with the coach's
            # first name on it. Every real report is gated by a lead token; this route walked
            # round that gate. It now answers only where DEV_TOOLS is set, which is nowhere on
            # Render unless David turns it on deliberately.
            if not os.getenv("DEV_TOOLS"):
                self._send(_pages.render_missing_post(), code=404)
                return
            qs = parse_qs(parsed.query)
            dom = (qs.get("domain", [""])[0]).strip() or "reachingbetteralternatives.com"
            row = get_audit(dom)
            if not row or not row.get("raw_json"):
                self._send(f"<p>no stored audit for {html.escape(dom)}</p>")
                return
            res = _json.loads(row["raw_json"])
            if row.get("screenshot_path"):
                res["thumbnail"] = row["screenshot_path"]
            frag = render_result(res, first_name=usable_name(row.get("first_name", "")))
            page = PAGE.format(url_value="", result=frag, identity=IDENTITY_FIELDS,
                               count=f"{websites_read_count():,}", mascot=mascot_img())
            self._send(page.replace("<!--PROGRESS-->", "")
                           .replace("<!--SEO-->", _brand.head_meta(
                               "/mockup/website", "Website report mockup", index=False)))
            return
        if path == "/combined":
            # Order: opening, their triggers, SOCIAL, bridge, WEBSITE, ending. Social first because
            # it ends with questions the coach answers, and the website half answers questions for
            # them. Question then answer, not the other way round.
            qs = parse_qs(parsed.query)
            have = (qs.get("have", ["both"])[0]).strip()
            if have not in ("both", "website", "social"):
                have = "both"
            dom = (qs.get("domain", [""])[0]).strip() or "reachingbetteralternatives.com"
            import social_section, combined_parts, importlib
            importlib.reload(social_section); importlib.reload(combined_parts)

            # Decide what is ACTUALLY going on the page before numbering or wrapping anything.
            audit_frag = ""
            if have in ("both", "website"):
                row = get_audit(dom)
                if row and row.get("raw_json"):
                    res = _json.loads(row["raw_json"])
                    if row.get("screenshot_path"):
                        res["thumbnail"] = row["screenshot_path"]
                    audit_frag = render_result(res, first_name=usable_name(row.get("first_name", "")))
            social_frag = ""
            if have in ("both", "social"):
                social_frag = social_section.render(
                    banner_url=((qs.get("banner", [""])[0]).strip()
                                or "/screenshots/christie_banner.png"),
                    bio=("I help people with chronic pain find relief using spiritually connected "
                         "mind-body techniques."),
                    post="What area of your life no longer fits the person you're becoming?",
                    section_label="__SOCIAL_LABEL__")

            has_soc, has_web = bool(social_frag), bool(audit_frag)
            # Social comes first now, so it is section one and the audit's four follow it.
            if has_soc and has_web:
                social_frag = social_frag.replace("__SOCIAL_LABEL__", "Section 1 of 5")
                for n in (4, 3, 2, 1):
                    audit_frag = audit_frag.replace(f"Section {n} of 4", f"Section {n + 1} of 5")
            else:
                social_frag = social_frag.replace("__SOCIAL_LABEL__", "Your profile")

            mkt = _triggers.have_triggers_for("chronic pain")
            rec = _triggers.report_data(mkt)
            audience = rec.get("audience", "your market")
            trigs = [(_triggers.SECTION_CATS[k], _triggers._heading(k, rec)) for k in range(6)]

            if not (has_soc or has_web):
                frag = ('<div class="card"><p class="dead">We have nothing to show for that yet. '
                        'Give us a social profile, a website, or both.</p></div>')
            else:
                frag = (combined_parts.opening("Christie", audience, has_soc, has_web)
                        + combined_parts.trigger_reminder(audience, trigs)
                        + social_frag
                        + (combined_parts.bridge() if (has_soc and has_web) else "")
                        + audit_frag
                        + combined_parts.ending(audience, has_soc, has_web))
            self._send(inner_page(frag, eyebrow=f"{websites_read_count():,} coaching websites read"))
            return
        if path == "/mockup/social":
            # A drawn mockup so David can see the shape before we build the plumbing. Throwaway.
            import mockup_social
            import importlib; importlib.reload(mockup_social)
            self._send(mockup_social.render())
            return
        if path == "/triggers/report":
            # The report answers to the lead token and nothing else. It used to take a market name
            # off the query string and render for anyone, which made every market a public page and
            # the report nobody's in particular. Now a link only works for the coach it was built for,
            # and the market comes off their row, so the gate on offered markets holds here too.
            qs = parse_qs(parsed.query)
            lead = get_trigger_lead((qs.get("lead", [""])[0]).strip())
            if not lead or not lead.get("niche_match"):
                self.send_response(302)
                self._safety()
                self.send_header("Location", "/")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                return
            # Step two is the social page, not the website audit. The report's own closing words
            # already say we will look at the profile first.
            nxt = f"{APP_BASE_URL}/social?lead={_url_quote(lead['token'], safe='')}"
            self._send(_triggers.render_report(
                niche      = lead.get("niche_match", ""),
                first_name = lead.get("first_name", ""),
                audit_url  = nxt,
                lead       = lead,
            ))
            return
        if path == "/triggers/none":
            # The honest end for a coach whose market we have not read. Keyed to the lead like the
            # report, so the page can say back what they called it.
            qs = parse_qs(parsed.query)
            lead = get_trigger_lead((qs.get("lead", [""])[0]).strip()) or {}
            self._send(_triggers.render_none(lead.get("first_name", ""),
                                             lead.get("q_more") or lead.get("q_who") or ""))
            return
        if path == "/salespage":
            qs = parse_qs(parsed.query)
            domain = (qs.get("domain", [""])[0]).strip()
            # A coach who came through the funnel carries a token. That gives us their market and
            # their profile, and their website when it was read, so the page can show all of it.
            lead = get_trigger_lead((qs.get("lead", [""])[0]).strip())
            if lead:
                mark_step(lead["token"], "sales")
                site = domain or ((lead.get("website") or "").strip() if lead.get("website_at") else "")
                row = get_audit(site) if site else None
                self._send(_render_salespage(
                    first_name = usable_name(lead.get("first_name", "")),
                    headline   = (row or {}).get("headline", "") or "your website text",
                    tokens     = (row or {}).get("tokens", ""),
                    score      = (row or {}).get("score", "") or "0.0",
                    screenshot = (row or {}).get("screenshot_path", "") or "",
                    raw_json   = (row or {}).get("raw_json", "") or "",
                    lead       = lead,
                ))
                return
            if domain:
                row = get_audit(domain)
                if row:
                    # LAZY RETRY: if the audit-time screenshot fetch failed (rate limit, timeout), try once
                    # more now — the salespage is usually visited hours later, so the window has reset.
                    # A success is persisted so every later visit is instant; a failure just shows the
                    # placeholder again, same as before.
                    shot = row.get("screenshot_path", "")
                    if not shot:
                        shot = _save_screenshot(domain)
                        if shot:
                            save_audit(
                                domain=domain,
                                first_name=row.get("first_name", ""),
                                email=row.get("email", ""),
                                headline=row.get("headline", ""),
                                score=row.get("score", ""),
                                tokens=row.get("tokens", ""),
                                screenshot_path=shot,
                                raw_json=row.get("raw_json", ""),
                            )
                    self._send(_render_salespage(
                        first_name = usable_name(row.get("first_name", "")),
                        headline   = row.get("headline", "")         or "your website text",
                        # No fallback here: when the stored tokens are empty, _render_salespage
                        # falls back to the coach's actual words from the voice sweep instead.
                        tokens     = row.get("tokens", ""),
                        score      = row.get("score", "")            or "0.0",
                        screenshot = shot,
                        raw_json   = row.get("raw_json", ""),
                    ))
                    return
                # Domain recognised but no record yet — fall through to param fallback.
            # Backward-compatibility: read individual URL parameters (immediate post-audit flow).
            first_name = usable_name((qs.get("first_name", [""])[0]).strip())
            headline   = (qs.get("headline",   [""])[0]).strip() or "your website text"
            tokens     = (qs.get("tokens",     [""])[0]).strip()   # _render_salespage supplies the generic fallback
            score      = (qs.get("score",      [""])[0]).strip() or "0.0"
            screenshot = (qs.get("screenshot", [""])[0]).strip()
            self._send(_render_salespage(first_name, headline, tokens, score, screenshot))
            return
        if path.startswith("/screenshots/"):
            fname = os.path.basename(path)
            fpath = os.path.join(SCREENSHOTS_DIR, fname)
            if os.path.isfile(fpath) and fname.endswith(".png"):
                with open(fpath, "rb") as f:
                    self._send_bytes(f.read(), "image/png")
            else:
                self.send_response(404); self.end_headers()
            return
        if path == "/audit":   # JUST the report fragment, so the page can fetch it and show live progress
            qs = parse_qs(parsed.query)
            url = (qs.get("url", [""])[0]).strip()
            first_name = (qs.get("first_name", [""])[0]).strip()
            last_name = (qs.get("last_name", [""])[0]).strip()
            email = (qs.get("email", [""])[0]).strip()
            # With a token we look the coach up rather than trusting what the query string says
            # they are called. It also means the address never has to travel in the URL.
            lead = get_trigger_lead((qs.get("lead", [""])[0]).strip())
            if lead:
                first_name = lead.get("first_name", "") or first_name
                last_name  = lead.get("last_name", "") or last_name
                email      = lead.get("email", "") or email
            res = audit_url(url) if url else {}
            shot_path = ""
            if url and res.get("ok") and res.get("status") == "ok":
                # OUR OWN RENDER FIRST: the audit's Playwright pass already screenshotted the page
                # (res["thumbnail"], a base64 data URI), so persist THAT to disk — the salespage and
                # every refresh reuse it for free, no third-party call, no quota. Microlink is only
                # the fallback for runs where Playwright produced no image (heavy sites, low-RAM
                # containers) — and _save_screenshot itself reuses a same-day PNG before refetching.
                _shot_key = res.get("page_display") or res.get("domain", url)   # subpages get their own PNG
                shot_path = _save_playwright_shot(_shot_key, res.get("thumbnail", ""))
                if not shot_path:
                    shot_path = _save_screenshot(_shot_key)
                if not res.get("thumbnail") and shot_path:
                    res["thumbnail"] = shot_path
            frag = (render_result(res, first_name=first_name,
                                  lead_token=(lead or {}).get("token", "")) if url else "")
            if frag and lead and res.get("status") == "ok":
                frag = _brand.steps_html(3) + frag
            # Subpage audits are never SAVED: the DB record for a domain is its homepage audit (the
            # salespage and email funnel key off it), and a subpage result must not overwrite that.
            if url and res.get("ok") and res.get("status") == "ok" and res.get("is_home", True):
                # Strip the thumbnail before serialising — a base64 blob is huge, and a /screenshots/ path
                # is re-injected fresh on every request anyway, so the stored JSON never needs it.
                storable = {k: v for k, v in res.items() if k != "thumbnail"}
                tokens_raw = res.get("generic_tokens_found", [])
                tokens_str = (", ".join(tokens_raw) if isinstance(tokens_raw, list)
                              else str(tokens_raw or ""))
                save_audit(
                    domain=res.get("domain", url),
                    first_name=first_name,
                    email=email,
                    headline=res.get("hero_quote", ""),
                    score=str(res.get("score_10", "")),
                    tokens=tokens_str,
                    screenshot_path=shot_path,
                    raw_json=_json.dumps(storable),
                )
                # Tie the finished audit to the coach, so the sales page and any later email
                # know this is the same person who read their triggers and their profile.
                if lead:
                    update_trigger_lead(lead["token"], website=res.get("domain", url))
                    mark_step(lead["token"], "website")
                # The token rides along to the sales page. Today that page still keys off the
                # domain, so both go, and the token is there for when it stops needing the domain.
                salespage_url = f"{APP_BASE_URL}/salespage?domain={res.get('domain', url)}"
                if lead:
                    salespage_url += f"&lead={_url_quote(lead['token'], safe='')}"
                if email:
                    threading.Thread(
                        target=_hubspot_audit,
                        args=(
                            email, first_name,
                            res.get("domain", url),
                            res.get("hero_quote", ""),
                            res.get("score_10_display", res.get("score_10", "")),
                            salespage_url,
                        ),
                        daemon=True,
                    ).start()
            self._send(frag)
            return
        if path in ("/", ""):
            # Step one. Buying Triggers is the front door of the whole funnel, so it owns the
            # root; the website audit that used to live here is at /website.
            self._send(_triggers.render_triggers())
            return
        if path != "/website":
            self.send_response(404); self.end_headers(); return
        qs = parse_qs(parsed.query)
        # A coach arriving from the social page carries a token. We already hold their name, their
        # email and, if they filled it in, their website, so none of it gets asked for again.
        lead = get_trigger_lead((qs.get("lead", [""])[0]).strip())
        url = (qs.get("url", [""])[0]).strip()
        # Two different things, and merging them cost a coach thirty seconds of blank screen.
        # `url` is an instruction to go and audit a site, and only ever comes from the query
        # string. `prefill` is just what sits in the box, so a coach who already told us their
        # address on the social form does not type it twice. Filling the box must not start a run.
        prefill = url or ((lead.get("website") or "").strip() if lead else "")
        result_html = ""
        if url:
            res = audit_url(url)
            if res.get("ok") and res.get("status") == "ok" and not res.get("thumbnail"):
                # Same microlink fallback as /audit — a refresh or shared link must never lock in the
                # placeholder. Cheap on repeat views: _save_screenshot reuses a same-day PNG from disk.
                _sp = _save_screenshot(res.get("page_display") or res.get("domain", url))
                if _sp:
                    res["thumbnail"] = _sp
            result_html = render_result(
                res,
                first_name=(lead or {}).get("first_name", "") or (qs.get("first_name", [""])[0]).strip(),
                lead_token=(lead or {}).get("token", ""))
        if result_html and lead and res.get("status") == "ok":
            result_html = _brand.steps_html(3) + result_html
        page = PAGE.format(url_value=html.escape(prefill, quote=True), result=result_html,
                           identity=identity_block(lead),
                           count=f"{websites_read_count():,}", mascot=mascot_img())
        if lead:
            # The coach is on step 3 of 3. Say so, the same way the two steps before did.
            page = page.replace("<!--STEPS-->", _brand.steps_html(3), 1)
            page = page.replace(
                f'<p class="gb-eyebrow" id="webeyebrow">{websites_read_count():,} coaching websites read, and counting</p>',
                '<p class="gb-eyebrow" id="webeyebrow">Step 3: Your website</p>', 1)
        if result_html and 'class="report"' in result_html:
            page = page.replace("<body>", '<body class="webhead-hide">', 1)
        _seo = _brand.head_meta(
            "/website",
            "Have your coaching website read the way a stranger reads it",
            "Your homepage read the way a stranger reads it, scored out of 10 on the same "
            "ten checks we ran across 10,954 live coaching websites. Free, no signup.",
            index=not (url or lead))
        if not (url or lead):
            _seo += "\n" + _brand.tool_schema(
                "The Coaching Website Report Card",
                "A free messaging X-ray of your homepage, scored against the market.",
                "/website")
        self._send(page.replace("<!--SEO-->", _seo).replace("<!--PROGRESS-->", PROGRESS_UI))

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path == "/social":
            self._post_social()
            return
        if parsed.path == "/triggers/reflect":
            self._post_reflect()
            return
        if parsed.path == "/triggers/match":
            self._post_match()
            return
        if parsed.path != "/triggers":
            self.send_response(404); self.end_headers(); return
        self._post_pick()

    def _send_json(self, obj, code=200):
        data = _json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self._safety()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _client_ip(self):
        # Render sits in front of the app, so the socket address is the proxy's.
        fwd = (self.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
        return fwd or (self.client_address[0] if self.client_address else "")

    def _post_reflect(self):
        """One answer read back, as JSON, for the page's JavaScript. Always answers 200 with the
        reflect shape, even when the model is unreachable or the caller is over the limit: the page
        treats an empty reflection as "nothing to add" and moves on, and a coach never sees an error.
        """
        body = self._read_body(8 * 1024)
        if body is None:
            return
        empty = {"reflection": "", "thin": False, "ask": ""}
        try:
            data = _json.loads(body.decode("utf-8", "replace")) or {}
            step = int(data.get("step", 0))
            answer = str(data.get("answer", ""))
            answers = {k: str(v) for k, v in (data.get("answers") or {}).items() if k in _matcher.KEYS}
        except Exception:
            self._send_json(empty); return
        if step not in (1, 2, 3) or not answer.strip() or not _reflect_allowed(self._client_ip()):
            self._send_json(empty); return
        self._send_json(_matcher.reflect(step, answers, answer))

    def _form(self, limit=64 * 1024):
        """A url-encoded form body, as a flat dict of cleaned strings. None if already refused."""
        body = self._read_body(limit)
        if body is None:
            return None
        form = parse_qs(body.decode("utf-8", "replace"))
        return {k: v[0] for k, v in form.items()}

    def _post_match(self):
        """The sign-up. Three answers, a first name and an email. Saves the lead, starts the HubSpot
        push, matches the answers against the markets we hold, and returns the cards.

        The page asks for a fragment so it can drop the cards in behind Angelo's progress bar. A
        plain POST (no JavaScript) gets the whole page instead, with the same cards on it.
        """
        form = self._form()
        if form is None:
            return
        # Same control-character stripping the social form uses. A name or an email carrying a null
        # or an escape sequence is either a mistake or an attempt, and neither belongs in the
        # database or in a note on somebody's timeline.
        first_name = _mp.text(form, "first_name", 80)
        email      = _mp.text(form, "email", 160)
        answers = {k: _matcher.clean_answer(_mp.text(form, k, _matcher.ANSWER_LIMIT, keep_newlines=True))
                   for k in _matcher.KEYS}
        values = dict(answers, first_name=first_name, email=email)

        # Deliberately loose: a real address we cannot parse is worse than a typo we let through.
        bad = ""
        if any(len(answers[k]) < 2 for k in _matcher.KEYS):
            bad = "Answer all three questions, even roughly, so we know which research to send."
        elif not first_name:
            bad = "We need a first name, so the report knows who it is for."
        elif "@" not in email or "." not in email.split("@")[-1] or len(email) < 6:
            bad = "That email address does not look right. Have another look."
        if bad:
            self._send(_triggers.render_triggers(values, error=bad))
            return

        token = ""
        try:
            token = save_trigger_lead(email, first_name, "", answers["q_who"], "",
                                      q_who=answers["q_who"], q_problem=answers["q_problem"],
                                      q_fix=answers["q_fix"])
        except Exception as e:
            print(f"[triggers] lead save failed: {type(e).__name__}: {e}", flush=True)
        # The HubSpot push does not wait for the match. The match takes a few seconds, and a coach
        # who closes the tab during it is still a lead. The note gets the offered and chosen
        # markets written onto it when the coach picks a card.
        if token:
            threading.Thread(target=_hubspot_signup,
                             args=(token, email, first_name, answers, []),
                             daemon=True).start()
        matches = _matcher.match(answers)
        if token:
            update_trigger_lead(token, offered=_json.dumps([m["name"] for m in matches]))
        fragment = (form.get("fragment") or "").strip() == "1"
        if not matches:
            # The list is long and the fallback matcher nearly always finds something, so this is
            # rare. The honest page rather than an empty grid.
            self._send(_triggers.render_none(first_name, answers["q_who"]))
            return
        self._send(_triggers.render_cards(token, matches, first_name, fragment=fragment))

    def _post_pick(self):
        """A coach tapped a card, or said none of them fit.

        token + niche: the chosen market. Checked against the complete list again, written onto the
        lead, and the report returned. The HubSpot note is rewritten with the market on it.

        token + more: none of the cards fit, and this is what they would call their market. One more
        match with that added and the first cards excluded. A second "none" goes to the honest page.
        """
        form = self._form()
        if form is None:
            return
        token = _mp.text(form, "token", 64)
        lead = get_trigger_lead(token)
        if not lead:
            self.send_response(302)
            self._safety()
            self.send_header("Location", "/")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return
        fragment = (form.get("fragment") or "").strip() == "1"
        niche = _mp.text(form, "niche", 160)
        more  = _matcher.clean_answer(_mp.text(form, "more", _matcher.ANSWER_LIMIT, keep_newlines=True))
        answers = {k: lead.get(k, "") for k in _matcher.KEYS}

        if niche:
            market = _matcher.market_by_name(niche)
            # The gate, one more time: only a market on the complete list can be chosen, whatever
            # name arrives in the form.
            if not market or not _triggers.is_complete(market["name"]):
                self._send(_triggers.render_none(lead.get("first_name", ""), niche))
                return
            update_trigger_lead(token, niche_match=market["name"])
            threading.Thread(target=_hubspot_chosen, args=(token,), daemon=True).start()
            nxt = f"{APP_BASE_URL}/social?lead={_url_quote(token, safe='')}"
            self._send(_triggers.render_report(
                niche      = market["name"],
                first_name = lead.get("first_name", ""),
                audit_url  = nxt,
                fragment   = fragment,
                lead       = lead,
            ))
            return

        if more and not lead.get("q_more"):
            try:
                offered = _json.loads(lead.get("offered") or "[]")
            except Exception:
                offered = []
            exclude = [m["id"] for m in (_matcher.market_by_name(n) for n in offered) if m]
            update_trigger_lead(token, q_more=more)
            matches = _matcher.match(answers, exclude_ids=exclude, extra=more)
            if matches:
                update_trigger_lead(token, offered=_json.dumps(offered + [m["name"] for m in matches]))
                threading.Thread(target=_hubspot_chosen, args=(token,), daemon=True).start()
                self._send(_triggers.render_cards(token, matches, lead.get("first_name", ""),
                                                  asked_again=True, fragment=fragment))
                return
        self._send(_triggers.render_none(lead.get("first_name", ""), more or lead.get("q_more") or ""))

    def log_message(self, *a):
        pass  # quiet


if __name__ == "__main__":
    print(f"\n  Coaching Website Audit is running.")
    print(f"  Open this in your browser:  http://localhost:{PORT}\n")
    if not _hubspot.enabled():
        # Said once, loudly, at startup. Without the token every sign-up is saved here and
        # nowhere else, and nothing on a page would ever show that.
        print("  [hubspot] HUBSPOT_TOKEN is not set: leads will NOT reach HubSpot.\n", flush=True)
    print(f"  [matcher] model {_matcher.MODEL}\n", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
