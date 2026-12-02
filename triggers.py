"""The Buying Triggers page — the first door into the funnel.

A coach tells us their niche, we send them the buying triggers for it. What sits behind it is the
book research: what each market actually buys, read through the buying-trigger lenses. "Best
sellers" must NOT appear in copy a coach reads: it points them at a shortcut they can take alone.
The frameworks and the counts stay on our side of the wall. They never appear on a page a coach sees.

Nothing here touches the coaching-website corpus. That is the audit's job, and it is the NEXT step.
"""
import html
import json
import re
import os

import brand as _brand   # palette, nav and footer

_HERE = os.path.dirname(os.path.abspath(__file__))
_DATA_PATH = os.path.join(_HERE, "triggers_data.json")

# Loaded once at import. ~1.4MB of research; the browser never sees it, it only gets the name list.
try:
    with open(_DATA_PATH, encoding="utf-8") as _f:
        DATA = json.load(_f)
except Exception:                      # a missing data file must not take the whole site down
    DATA = {"niches": {}, "subniches": {}, "totals": {}}

NICHES = DATA.get("niches", {})
SUBNICHES = DATA.get("subniches", {})
TOTALS = DATA.get("totals", {})


def is_complete(name):
    """Can we deliver all six triggers for this market?

    Trigger six is the buyer's own words, and it is the strongest thing in the report. A market with
    no record of how the buyer talks renders five, which would make the "six" on the landing page a
    lie and would send a coach the weakest version of the report. So a market has to be complete to
    be offered at all.
    """
    rec = report_data(name)
    if not rec:
        return False
    if not any((rec.get("voice") or {}).get(k) for k, _ in VOICE_LABELS):
        return False
    return bool(rec.get("lf8_primary") and rec.get("jtbd_job") and rec.get("cialdini"))


def niche_list():
    """The slim list the browser needs for the suggestions: every market we can actually deliver.

    A micro-niche carries its parent so the coach can see which family it sits in, and so two
    similarly named entries can be told apart.
    """
    out = []
    for name in sorted(NICHES):
        if is_complete(name):
            out.append({"n": name, "a": report_data(name).get("audience", "")})
    for name, rec in sorted(SUBNICHES.items()):
        if is_complete(name):
            out.append({"n": name, "p": rec.get("parent", ""),
                        "a": report_data(name).get("audience", "")})
    return out


def have_triggers_for(niche):
    """Do we hold a real lens for what they typed? Exact match first, then a forgiving one.

    Returns the matched name, or "" when we hold nothing. We would rather tell a coach we do not
    have their market yet than send them a report built on nothing.
    """
    if not niche:
        return ""
    q = niche.strip().lower()
    names = [n for n in list(NICHES) + list(SUBNICHES) if is_complete(n)]
    for name in names:
        if name.lower() == q:
            return name
    for name in names:
        if q in name.lower() or name.lower() in q:
            return name
    return ""


_CSS = _brand.FONT_FACES + _brand.BRAND_TOKENS + _brand.CHROME_CSS + """
  *{box-sizing:border-box}
  html{background:var(--navy)}
  body{margin:0;background:var(--navy);color:var(--ivory);
    font-family:'Inter',-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;
    -webkit-font-smoothing:antialiased}
  .wrap{max-width:1020px;margin:0 auto;padding:60px 24px 76px;position:relative;z-index:1}
  /* the glow that stops a black band reading as a flat rectangle */
  body::before{content:"";position:fixed;inset:0;background:var(--halo);pointer-events:none;z-index:0}
  #heroblock{margin-bottom:26px}
  #heroblock .gb-split{gap:40px;align-items:center}
  #heroblock .gb-lede{margin-bottom:0}
  /* The instruction belongs at the point of action, not three lines up in the hero. */
  .f-head{font-size:clamp(22px,2.6vw,28px);margin:0 0 10px;color:#fff}
  /* Angelo has to hold his own against a 76px headline, so he is sized like the portrait
     block on the about page rather than like an icon. */
  .heromascot{width:250px;height:auto;flex-shrink:0;align-self:center}
  @media(max-width:820px){.heromascot{width:150px;align-self:flex-start}}
  .eyebrow{font-size:12px;letter-spacing:.24em;text-transform:uppercase;color:var(--ivory-dim);
    font-weight:600;margin:0 0 18px}
  h1.serif{font-family:var(--serif);font-weight:600;font-size:clamp(30px,5vw,48px);line-height:1.12;
    letter-spacing:-.015em;margin:0 0 20px;color:var(--ivory)}
  .sub{color:var(--ivory);font-weight:300;font-size:17px;line-height:1.7;margin:0 0 14px;max-width:60ch}
  .sub b{font-weight:600}
  form{display:flex;flex-direction:column;gap:12px;background:var(--navy-card);
    border:1px solid var(--navy-line);border-radius:12px;padding:22px;margin:32px 0 0}
  .f-lead{font-size:15px;line-height:1.6;color:var(--ivory);margin:0 0 4px}
  .f-lead .free{color:var(--cta-soft);font-weight:700}
  input[type=text],input[type=email]{border:1px solid var(--navy-line);border-radius:6px;
    padding:14px 16px;font-size:16px;color:var(--ivory);background:var(--navy-deep);width:100%;
    font-family:inherit}
  input::placeholder{color:var(--ivory-dim)}
  input:focus{outline:2px solid var(--glow);outline-offset:1px}
  button{background:var(--cta);color:var(--cta-ink);border:0;border-radius:var(--pill);padding:16px 30px;
    font-size:17px;font-weight:700;cursor:pointer;font-family:inherit}
  button:hover{background:var(--cta-h)}
  button[disabled]{opacity:.55;cursor:default}
  .hint{font-size:13px;color:var(--ivory-dim);margin:14px 0 0;line-height:1.6}
  .err{color:var(--coral);font-size:14px;line-height:1.6;margin:0 0 4px}

  /* The three questions. One screen each when JavaScript is running, stacked when it is not,
     so a plain POST still works. The html element gets a "js" class from the first script. */
  textarea{border:1px solid var(--navy-line);border-radius:6px;padding:14px 16px;font-size:16px;
    color:var(--ivory);background:var(--navy-deep);width:100%;font-family:inherit;line-height:1.5;
    resize:vertical;min-height:96px}
  textarea::placeholder{color:var(--ivory-dim)}
  textarea:focus{outline:2px solid var(--glow);outline-offset:1px}
  .prog{display:none;height:6px;background:var(--navy-deep);border:1px solid var(--navy-line);
    border-radius:4px;overflow:hidden;margin:4px 0 2px}
  .prog i{display:block;height:100%;width:8%;background:var(--cta);border-radius:4px;
    transition:width .5s ease}
  .prog-lab{display:none;font-size:12px;letter-spacing:.14em;text-transform:uppercase;
    color:var(--ivory-dim);font-weight:700;margin:0 0 10px}
  .js .prog,.js .prog-lab{display:block}
  .step{display:flex;flex-direction:column;gap:12px;padding:6px 0 18px;
    border-bottom:1px solid var(--navy-line)}
  .step:last-of-type{border-bottom:0;padding-bottom:0}
  .js .step{display:none;border-bottom:0;padding:0}
  .js .step.on{display:flex}
  .q{font-family:var(--serif);font-size:clamp(21px,2.4vw,26px);font-weight:600;line-height:1.25;
    color:#fff;margin:0}
  .q-note{font-size:15px;line-height:1.6;color:var(--ivory-dim);margin:-4px 0 0}
  .next{display:none;align-self:flex-start}
  .js .next{display:inline-block}
  .reflect{margin:0;padding:14px 18px;border-left:3px solid var(--glow);background:var(--navy-deep);
    border-radius:0 8px 8px 0;font-size:16px;line-height:1.6;color:var(--ivory)}
  .nudge{margin:0;padding:12px 16px;border-radius:8px;background:rgba(245,185,66,.12);
    border:1px solid rgba(245,185,66,.55);color:#F5C86A;font-size:15px;line-height:1.55}
  [hidden]{display:none !important}

  /* The cards: the three or four closest markets, each one a button. */
  .cards{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin:22px 0 0}
  @media(max-width:640px){.cards{grid-template-columns:1fr}}
  .card{display:block;width:100%;text-align:left;background:var(--navy-deep);
    border:1px solid var(--navy-line);border-radius:12px;padding:20px 22px;color:var(--ivory);
    font-family:inherit;cursor:pointer;font-weight:400;font-size:15px;line-height:1.55}
  .card:hover,.card:focus{border-color:var(--glow);background:var(--navy-deep);outline:0;
    box-shadow:0 0 0 3px rgba(111,174,217,.25)}
  .card .cn{display:block;font-family:var(--serif);font-size:21px;font-weight:600;color:#fff;
    line-height:1.25;margin:0 0 4px}
  .card .ca{display:block;font-size:13px;color:var(--cta-soft);font-weight:600;margin:0 0 10px}
  .card .cw{display:block;color:var(--ivory)}
  .card .go{display:block;margin-top:14px;color:var(--glow);font-weight:700;font-size:14px}
  .cards form{display:contents;margin:0;padding:0;border:0;background:none}
  .none{margin:22px 0 0;font-size:15px;line-height:1.6;color:var(--ivory-dim)}
  .none button.lnk{background:none;border:0;padding:0;color:var(--glow);font-size:15px;
    text-decoration:underline;text-underline-offset:3px;cursor:pointer;font-weight:600}
  .none button.lnk:hover{color:var(--cta-soft);background:none}
  .again{margin:14px 0 0;padding:0;border:0;background:none;display:flex;flex-direction:column;gap:12px}
  .js .again[hidden]{display:none}

  .whats{margin:40px 0 0;background:var(--navy-card);border:1px solid var(--navy-line);
    border-radius:12px;padding:26px}
  .whats h2{font-family:var(--serif);font-size:23px;font-weight:600;margin:0 0 14px;color:var(--ivory)}
  .whats ol{margin:0;padding:0;counter-reset:w}
  .whats li{list-style:none;position:relative;padding:0 0 0 42px;margin:0 0 14px;
    color:var(--ivory);font-size:15px;line-height:1.6}
  .whats li:last-child{margin-bottom:0}
  .whats li:before{counter-increment:w;content:counter(w);position:absolute;left:0;top:-1px;
    width:28px;height:28px;border-radius:50%;background:var(--glow);color:var(--navy);
    font-weight:700;font-size:14px;display:flex;align-items:center;justify-content:center}
  .whats b{font-weight:600}
  .base{margin:26px 0 0;font-size:14px;line-height:1.7;color:var(--ivory-dim);
    border-top:1px solid var(--navy-line);padding-top:18px}
  .base b{color:var(--ivory);font-weight:600}

  /* The thank-you state. */
  .done{background:var(--navy-card);border:1px solid var(--navy-line);border-radius:12px;
    padding:30px;margin:32px 0 0}
  .done h2{font-family:var(--serif);font-size:26px;font-weight:600;margin:0 0 12px;color:var(--ivory)}
  .done p{font-size:16px;line-height:1.7;margin:0 0 14px;color:var(--ivory);max-width:62ch}
  .done .tick{width:44px;height:44px;border-radius:50%;background:var(--cta);color:var(--cta-ink);
    display:flex;align-items:center;justify-content:center;font-size:24px;font-weight:700;margin:0 0 16px}
  .nextbtn{display:inline-block;background:var(--cta);color:var(--cta-ink);text-decoration:none;
    font-weight:700;padding:15px 26px;border-radius:6px;font-size:16px;margin-top:6px}
  .nextbtn:hover{background:var(--cta-h)}
  /* Hero, with Angelo alongside the promise. */
  .hero{display:flex;gap:26px;align-items:flex-start;margin:0 0 6px}
  .mascot{width:118px;height:118px;border-radius:50%;object-fit:cover;flex:0 0 auto;
    border:2px solid var(--glow);box-shadow:0 0 0 5px rgba(127,169,221,.16)}
  .hero-copy{flex:1;min-width:0}
  .hero h1.serif{margin-top:0}

  /* The blocks under the form. */
  .whats.real{border-color:var(--cta-soft)}
  .whats .rl{font-size:15.5px;line-height:1.7;color:var(--ivory);margin:0 0 14px;max-width:64ch}
  .whats .rl:last-child{margin-bottom:0}
  .whats h2 + .rl{margin-top:-4px;margin-bottom:18px;color:var(--ivory-dim)}
  /* The six triggers as cards, title on its own line, so the eye takes them one at a time. */
  .whats:not(.real) ol{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:14px;margin-top:22px}
  .whats:not(.real) li{margin:0;padding:18px;background:rgba(255,255,255,.03);border:1px solid var(--navy-line);
    border-radius:10px;font-size:15px;line-height:1.55;color:rgba(244,245,247,.72)}
  .whats:not(.real) li:before{position:static;margin-bottom:12px;width:32px;height:32px;font-size:15px}
  .whats:not(.real) li b{display:block;color:var(--ivory);font-size:16.5px;font-weight:600;margin-bottom:6px;line-height:1.35}
  .whats h2{font-family:Outfit,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
    font-weight:700;font-size:30px;letter-spacing:-.01em;color:#fff}
  .whats h2 + .rl{color:rgba(244,245,247,.85)}
  /* The form needs to stand out from the page behind it. */
  #trigform{border:2px solid rgba(255,255,255,.7);box-shadow:0 0 0 6px rgba(255,255,255,.04),0 10px 40px rgba(0,0,0,.4)}
  #trigform input{border:1px solid rgba(255,255,255,.28)}
  #trigform input:focus{border-color:#fff}
  #trigform a{color:var(--ivory);text-decoration:underline}
  .closer{margin:40px 0 0;background:var(--navy-card);border:1px solid var(--cta);
    border-radius:12px;padding:30px}
  .closer h2{font-family:var(--serif);font-size:24px;font-weight:600;margin:0 0 12px;color:var(--ivory)}
  .closer p{font-size:16px;line-height:1.7;color:var(--ivory);margin:0 0 18px;max-width:62ch}
  .nextbtn{display:inline-block;background:var(--cta);color:var(--cta-ink);text-decoration:none;
    font-weight:700;padding:15px 26px;border-radius:6px;font-size:16px}
  .nextbtn:hover{background:var(--cta-h)}
  .backup{margin:0}
  .backup a{color:var(--glow);font-size:15px;text-decoration:underline;text-underline-offset:3px}
  .backup a:hover{color:var(--cta-soft)}
  @media(max-width:640px){
    .wrap{padding:36px 18px 56px}
    .hero{gap:16px}
    .mascot{width:76px;height:76px}
  }
  /* Angelo standing up beside the headline. Two classes, so this beats .mascot above, which used to
     win and squash him into a small circle. */
  .mascot.heromascot{width:250px;height:auto;aspect-ratio:auto;object-fit:contain;border-radius:0;
    border:0;box-shadow:none}
  @media(max-width:820px){.mascot.heromascot{width:150px}}
  /* The way back up to the form is a real button now, not a small blue link. */
  .backup a.gb-btn{color:var(--cta-ink);text-decoration:none;font-size:16px}
  .backup a.gb-btn:hover{color:var(--cta-ink)}

  /* Angelo pulling the market. Same shape as the audit's progress panel, so the two pages feel
     like one product. */
  #processing{display:none}
  #processing.on{display:block}
  .angelo-loader{display:block;width:150px;aspect-ratio:1;object-fit:cover;margin:0 auto 20px;
    border-radius:50%;border:2px solid var(--glow);box-shadow:0 0 0 5px rgba(127,169,221,.18)}
  /* Two lists and two headings live in the panel, one for the match and one for the report.
     The panel's data-mode picks which pair shows. brand.FUNNEL_CSS styles the panel itself. */
  #processing ul{display:none}
  #processing h3{display:none}
  #processing[data-mode=match] [data-mode=match],
  #processing[data-mode=report] [data-mode=report]{display:block}
"""

_REPORT_CSS = """
  .rwrap{max-width:820px;margin:0 auto;padding:48px 24px 80px}
  .r-eyebrow{font-size:11px;letter-spacing:.24em;text-transform:uppercase;color:var(--ivory-dim);
    font-weight:600;margin:0 0 14px}
  h1.r-title{font-family:var(--serif);font-weight:600;font-size:clamp(28px,4.4vw,42px);line-height:1.14;
    margin:0 0 10px;color:var(--ivory);letter-spacing:-.015em}
  .r-for{font-size:17px;color:var(--ivory);margin:0 0 8px;line-height:1.6;max-width:60ch}
  .r-parent{font-size:15px;color:var(--ivory-dim);margin:0 0 26px;line-height:1.6;max-width:60ch}
  /* The pair: the coach's words, then the buyer's, and white space between. No rule, no arrow, no
     score. Two plain lines is the whole point. */
  .r-pair{margin:8px 0 36px;padding:22px 24px;border-left:3px solid var(--cta-soft);
    background:var(--navy-card);border-radius:0 10px 10px 0;max-width:64ch}
  .r-pair p{margin:0;font-size:18px;line-height:1.6;color:var(--ivory)}
  .r-pair p + p{margin-top:18px}
  .r-pair-lab{display:block;font-size:11px;letter-spacing:.22em;text-transform:uppercase;
    color:var(--ivory-dim);font-weight:600;margin:0 0 6px}
  .r-pair q{quotes:"\\201C" "\\201D";font-family:var(--serif);font-style:italic}
  .r-pair-them q{color:var(--cta-soft)}
  .r-base{background:var(--navy-card);border:1px solid var(--navy-line);border-radius:10px;
    padding:18px 20px;font-size:14px;line-height:1.7;color:var(--ivory);margin:0 0 40px}
  .r-base b{font-weight:600}
  .r-what{font-size:17px;line-height:1.7;color:var(--ivory);margin:0 0 40px;max-width:62ch}
  .r-depth{font-size:16px;line-height:1.72;color:var(--ivory-dim);max-width:64ch;
    margin:44px 0 0;padding:20px 0 0;border-top:1px solid var(--navy-line)}
  /* Every gap used to be roughly the same, 40px between whole triggers and up to 14px inside one,
     with no rule anywhere, so the six ran together as one long column.
     Now each trigger is a numbered row: a narrow rail carrying the number, the trigger beside it.
     The numerals give the left edge a steady beat, which is what keeps very uneven block lengths
     from reading as a lurch, and the hairline says plainly where one ends. */
  section.r{display:grid;grid-template-columns:66px minmax(0,1fr);column-gap:26px;
    margin:0;padding:36px 0 0;border-top:1px solid var(--navy-line)}
  section.r:first-of-type{border-top:0;padding-top:0}
  section.r + section.r{margin-top:36px}

  .r-rail{text-align:right;padding-top:2px}
  .r-n{display:block;font-family:var(--serif);font-size:42px;font-weight:600;line-height:.86;
    color:var(--cta-soft);letter-spacing:-.02em}
  .r-n.r-mark{font-size:54px;line-height:.6}
  .r-lab{display:block;font-size:10px;letter-spacing:.14em;text-transform:uppercase;
    color:var(--ivory-dim);font-weight:700;margin-top:10px;line-height:1.4}

  .r-main{min-width:0}
  .r-cat{font-size:11px;letter-spacing:.2em;text-transform:uppercase;color:var(--ivory-dim);
    font-weight:700;margin:0 0 10px;line-height:1.6}
  .r-main > h2{font-family:var(--serif);font-size:28px;font-weight:600;color:var(--ivory);
    margin:0 0 13px;line-height:1.2;max-width:25ch;letter-spacing:-.012em;
    /* Without this every one of these broke with a single orphan word on line two:
       "feeling / dumb", "pulling / ahead". Balance splits them evenly instead. */
    text-wrap:balance}
  section.r p{font-size:16px;line-height:1.72;color:var(--ivory);margin:0 0 14px;max-width:64ch}
  section.r p:last-of-type{margin-bottom:0}
  .r-force{background:var(--navy-card);border-left:3px solid var(--cta);border-radius:0 8px 8px 0;
    padding:16px 20px;margin:0 0 14px}
  .r-force .fname{font-family:var(--serif);font-size:20px;color:var(--ivory);margin:0 0 4px;font-weight:600}
  .r-force .fplain{font-size:16px;color:var(--cta-soft);line-height:1.6;margin:0}
  .r-sec{font-size:14px;color:var(--ivory-dim);line-height:1.7;margin:10px 0 0}
  .r-ev{font-size:15px;line-height:1.7;color:var(--ivory);background:var(--navy-deep);
    border:1px solid var(--navy-line);border-radius:8px;padding:15px 18px;margin:18px 0 0}
  .r-ev b{color:var(--cta-soft);font-weight:600;display:block;font-size:12px;letter-spacing:.14em;
    text-transform:uppercase;margin:0 0 6px}
  .jt{margin:0;padding:0}
  .jt div{display:grid;grid-template-columns:150px 1fr;gap:14px;padding:13px 0;
    border-bottom:1px solid var(--navy-line);font-size:15px;line-height:1.65}
  .jt div:last-child{border-bottom:0}
  .jt dt{color:var(--cta-soft);font-weight:600}
  .jt dd{margin:0;color:var(--ivory)}
  .voice{background:var(--navy-card);border:1px solid var(--navy-line);border-radius:10px;
    padding:6px 20px;margin:0 0 14px}
  .voice h3{font-size:12px;letter-spacing:.14em;text-transform:uppercase;color:var(--cta-soft);
    font-weight:700;margin:20px 0 10px}
  .voice ul{margin:0 0 18px;padding:0}
  .voice li{list-style:none;font-size:15.5px;line-height:1.6;color:var(--ivory);
    padding:9px 0 9px 20px;border-left:2px solid var(--navy-line);margin:0 0 7px;font-style:italic}
  .jargon{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 20px;padding:0}
  .jargon li{list-style:none;background:var(--navy-deep);border:1px solid var(--navy-line);
    border-radius:20px;padding:6px 14px;font-size:14px;color:var(--ivory)}
  .books{margin:0;padding:0}
  .books li{list-style:none;padding:11px 0;border-bottom:1px solid var(--navy-line);font-size:15px;
    line-height:1.5;color:var(--ivory)}
  .books li:last-child{border-bottom:0}
  .books .au{display:block;font-size:13px;color:var(--ivory-dim);margin-top:2px}
  .r-head{display:flex;gap:26px;align-items:center;justify-content:space-between;margin:0 0 26px}
  .r-headcopy{flex:1;min-width:0}
  .r-head .r-eyebrow{color:var(--cta-soft)}
  .r-head h1.r-title{font-family:var(--display);font-weight:700;letter-spacing:-.03em;color:#fff}
  .r-head .r-for{margin:0}
  .r-glance{margin:0 0 48px}
  section.r{scroll-margin-top:20px}
  .r-next{background:linear-gradient(160deg,rgba(200,16,46,.16),transparent 45%),var(--navy-card);
    border:1px solid var(--cta-soft);border-radius:16px;padding:28px;margin:48px 0 0;
    box-shadow:0 18px 50px rgba(0,0,0,.4)}
  .r-next h2{font-family:var(--display);font-size:30px;font-weight:700;letter-spacing:-.025em;
    margin:0 0 12px;color:#fff}
  .r-next .nextbtn{border-radius:var(--pill);padding:16px 30px;font-size:17px;margin-top:6px}
  .r-next p{font-size:16px;line-height:1.72;color:var(--ivory);margin:0 0 14px;max-width:64ch}
  .r-foot{margin:36px 0 0;padding-top:18px;border-top:1px solid var(--navy-line);
    font-size:13px;line-height:1.7;color:var(--ivory-dim)}
  @media(max-width:640px){
    .rwrap{padding:32px 18px 56px}
    .r-head{flex-direction:column-reverse;align-items:flex-start;gap:16px}
    .r-next{padding:22px 18px}
    .r-next h2{font-size:25px}
    .jt div{grid-template-columns:1fr;gap:3px}
    /* The rail becomes a single line above the trigger. A 66px column is 66px a phone cannot spare,
       and the numeral still has to arrive before the words it belongs to. */
    section.r{grid-template-columns:1fr}
    .r-rail{display:flex;align-items:baseline;gap:11px;text-align:left;margin:0 0 16px;padding:0}
    .r-n{font-size:31px;line-height:1}
    .r-n.r-mark{font-size:38px;line-height:1}
    .r-lab{margin-top:0;line-height:1.25;white-space:nowrap}
    .r-main > h2{font-size:24px;max-width:none}
    /* .2em of tracking is generous on a desktop and wasteful on a 375px phone, where it pushes
       a short category label onto two lines for no gain. */
    .r-cat{letter-spacing:.11em}
  }
"""


_JS = """
// Marks the page as scripted. Without this class every question shows at once and the plain POST
// does the whole job, which is the no-JavaScript path.
document.documentElement.className += ' js';

(function(){
  var form = document.getElementById('trigform');
  if(!form) return;
  var steps = [].slice.call(form.querySelectorAll('.step'));
  var bar = document.getElementById('qbar');
  var lab = document.getElementById('qlab');
  var answers = {}, nudged = {}, cur = 1;
  var LABELS = ['Question 1 of 3', 'Question 2 of 3', 'Question 3 of 3', 'Last step'];

  function show(n){
    cur = n;
    steps.forEach(function(s){ s.classList.toggle('on', parseInt(s.getAttribute('data-step'), 10) === n); });
    if(bar) bar.style.width = (8 + (n - 1) * 30) + '%';
    if(lab) lab.textContent = LABELS[n - 1] || '';
    var s = steps[n - 1];
    var box = s && s.querySelector('textarea, input');
    if(box) setTimeout(function(){ box.focus({preventScroll:true}); }, 80);
  }

  function next(n){
    var s = steps[n - 1];
    var ta = s.querySelector('textarea');
    var btn = s.querySelector('.next');
    var ref = s.querySelector('.reflect');
    var nud = s.querySelector('.nudge');
    var v = ta.value.trim();
    if(!v){ ta.focus(); return; }
    if(btn.getAttribute('data-ready') === '1'){ show(n + 1); return; }
    btn.disabled = true;
    btn.textContent = 'Reading that\\u2026';
    fetch('/triggers/reflect', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({step: n, answers: answers, answer: v})
    }).then(function(r){ return r.json(); })
      .catch(function(){ return {reflection: '', thin: false, ask: ''}; })
      .then(function(d){
        btn.disabled = false;
        // One nudge per question. If the second answer is still thin we take it and carry on.
        if(d.thin && d.ask && !nudged[n]){
          nudged[n] = true;
          nud.textContent = d.ask;
          nud.hidden = false;
          btn.textContent = 'Next';
          ta.focus();
          return;
        }
        nud.hidden = true;
        answers[ta.name] = v;
        if(d.reflection){
          ref.textContent = d.reflection;
          ref.hidden = false;
          btn.setAttribute('data-ready', '1');
          btn.textContent = n < 3 ? 'Next question' : 'Last step';
        } else {
          show(n + 1);
        }
      });
  }

  steps.forEach(function(s, i){
    var btn = s.querySelector('.next');
    var ta = s.querySelector('textarea');
    if(!btn || !ta) return;
    btn.addEventListener('click', function(){ next(i + 1); });
    // A changed answer gets read back again rather than carried forward on an old reflection.
    ta.addEventListener('input', function(){
      btn.removeAttribute('data-ready');
      btn.textContent = 'Next';
      var ref = s.querySelector('.reflect');
      if(ref && !ref.hidden) ref.hidden = true;
    });
    ta.addEventListener('keydown', function(e){
      if(e.key === 'Enter' && (e.metaKey || e.ctrlKey)){ e.preventDefault(); next(i + 1); }
    });
  });

  var start = parseInt(form.getAttribute('data-start') || '1', 10);
  // A page re-rendered with an error already holds the three answers. Keep them for the match
  // call and start the coach on the screen that needs fixing.
  if(start > 1){
    steps.slice(0, 3).forEach(function(s){
      var ta = s.querySelector('textarea');
      if(ta && ta.value.trim()) answers[ta.name] = ta.value.trim();
    });
  }
  show(start);
})();

// The back-to-the-form link at the bottom of the page.
(function(){
  var cta = document.getElementById('cta2');
  if(cta) cta.addEventListener('click', function(ev){
    ev.preventDefault();
    var form = document.getElementById('trigform');
    if(form) form.scrollIntoView({behavior:'smooth', block:'center'});
  });
})();

// Angelo works while the server matches or builds the report, then the result opens on this page.
// Any fetch failure hands the form back to the browser, whose plain POST returns the same thing.
(function(){
  var proc = document.getElementById('processing');
  var slot = document.getElementById('reportslot');
  if(!proc || !slot) return;
  var busy = false;

  function setStep(el, state){
    el.className = state === 'DONE' ? 'is-done' : state === 'WORKING' ? 'is-working' : '';
    var st = el.querySelector('.st');
    if(st) st.textContent = state === 'DONE' ? 'Done' : state === 'WORKING' ? 'Working' : 'Waiting';
  }

  function run(form, mode, hold){
    if(busy) return;
    busy = true;
    var hide = ['trigform', 'whatsin', 'heroblock', 'belowfold'];
    hide.forEach(function(id){ var el = document.getElementById(id); if(el) el.style.display = 'none'; });
    slot.innerHTML = '';
    proc.setAttribute('data-mode', mode);
    proc.className = 'gb-work on';
    var list = proc.querySelector('ul[data-mode="' + mode + '"]');
    var items = list ? [].slice.call(list.querySelectorAll('li')) : [];
    var bar = proc.querySelector('.pbar i');
    var n = items.length;
    window.scrollTo({top: 0, behavior: 'smooth'});
    items.forEach(function(el, i){ setStep(el, i === 0 ? 'WORKING' : 'WAITING'); });
    if(bar){ bar.style.width = '0%'; setTimeout(function(){ bar.style.width = '4%'; }, 60); }
    var step = 0;
    var tick = setInterval(function(){
      if(step < n) setStep(items[step], 'DONE');
      step++;
      if(step < n) setStep(items[step], 'WORKING');
      if(bar) bar.style.width = Math.round(Math.min(step, n) / n * 96) + '%';
      if(step >= n) clearInterval(tick);
    }, hold / n);

    var started = Date.now();
    var body = new URLSearchParams(new FormData(form)).toString() + '&fragment=1';
    fetch(form.getAttribute('action') || '/triggers', {
      method: 'POST',
      headers: {'Content-Type': 'application/x-www-form-urlencoded'},
      body: body
    }).then(function(r){ if(!r.ok) throw new Error(r.status); return r.text(); })
      .then(function(htmlText){
        var wait = Math.max(0, hold - (Date.now() - started));
        setTimeout(function(){
          clearInterval(tick);
          items.forEach(function(el){ setStep(el, 'DONE'); });
          if(bar) bar.style.width = '100%';
          setTimeout(function(){
            proc.className = 'gb-work';
            slot.innerHTML = htmlText;
            window.scrollTo({top: 0, behavior: 'smooth'});
            busy = false;
          }, 450);
        }, wait);
      }).catch(function(){
        clearInterval(tick);
        busy = false;
        proc.className = 'gb-work';
        form.submit();
      });
  }

  var trig = document.getElementById('trigform');
  if(trig) trig.addEventListener('submit', function(ev){
    if(!trig.checkValidity()) return;          // the browser shows its own message
    ev.preventDefault();
    run(trig, 'match', 7000);
  });

  // The cards and the "none of these" form arrive inside the slot, so their events are delegated.
  slot.addEventListener('submit', function(ev){
    var f = ev.target;
    if(f.classList.contains('pick')){ ev.preventDefault(); run(f, 'report', 12000); }
    else if(f.classList.contains('again')){
      if(!f.checkValidity()) return;
      ev.preventDefault(); run(f, 'match', 7000);
    }
  });
  slot.addEventListener('click', function(ev){
    var b = ev.target.closest && ev.target.closest('button.lnk');
    if(!b) return;
    var f = document.getElementById('noneform');
    if(f){ f.hidden = false; var ta = f.querySelector('textarea'); if(ta) ta.focus(); }
    b.parentNode.style.display = 'none';
  });
})();
"""


_SHELL = """<!doctype html><html lang="en-GB"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="preload" href="/outfit.woff2" as="font" type="font/woff2" crossorigin>
<link rel="icon" href="/favicon.ico">
__SEO__
<style>__CSS__</style></head><body>
__NAV__
<main class="wrap">
__BODY__
</main>
__FOOTER__
<script>__JS__</script>
</body></html>"""


_HOME_TITLE = "6 buying triggers that turn strangers into coaching clients"


def _title(suffix=""):
    """The homepage title, plus whatever a report view wants after it.

    It leads on the triggers rather than on the product name because nobody is searching
    for "Buying Triggers" yet, and a searcher scanning a results page is looking for their
    own problem, not for what we called our page.
    """
    return f"{_HOME_TITLE}{suffix}" if suffix else _HOME_TITLE


def _shell(body, title_suffix=""):
    # The report is injected into the landing page after the progress bar, so its stylesheet has to be
    # on every page, not only on the standalone report URL.
    return (_SHELL
            .replace("__CSS__", _CSS + _brand.FUNNEL_CSS + _REPORT_CSS)
            .replace("__JS__", _JS)
            .replace("__SEO__", _brand.head_meta("/", _title(title_suffix),
                     "Why your coaching market actually buys, worked out from 2,004 books they paid for and 1,547 things real buyers wrote. Free, and takes about 20 seconds.", True)
                     + "\n" + _brand.site_schema())
            .replace("__NAV__", _brand.nav_html("home"))
            .replace("__FOOTER__", _brand.footer_html())
            .replace("__BODY__", body))


PLAIN_FORCE = {
    "survival/health/life-extension":   "to stay well and live longer",
    "survival, enjoyment of life, life extension": "to stay well and live longer",
    "enjoyment of food and beverages":  "to enjoy food and drink",
    "freedom from fear, pain & danger": "to stop something that frightens them or hurts",
    "freedom from fear, pain and danger": "to stop something that frightens them or hurts",
    "sexual companionship":             "to be wanted and not be on their own",
    "comfortable living conditions":    "to have an easier life",
    "to be superior / win / keep up":   "to be better at something or keep up with the people around them",
    "care & protection of loved ones":  "to look after the people they love",
    "social approval":                  "to be thought well of by other people",
    "to be informed":                   "to understand what is happening to them",
    "to be informed / curiosity":       "to understand what is happening to them",
    "curiosity":                        "to find out for themselves",
    "efficiency":                       "to stop wasting time",
    "convenience":                      "an easier way of doing it",
    "dependability/quality":            "something that actually works",
    "beauty/style":                     "to look good",
    "economy/profit":                   "to save or make money",
    "economy/profit (survival of the business)": "to keep the business alive",
    "cleanliness":                      "to feel clean",
    "bargains":                         "a good deal",
}

# Where the buyer's head is when they find you.
PLAIN_AWARENESS = {
    "unaware":        "they still hadn't put a name to what was wrong. They only knew they felt bad.",
    "problem-aware":  "they knew something was wrong. They just didn't know what fixes it, so they "
                      "were searching for a name for it, not for a coach.",
    "solution-aware": "they already knew help like yours exists. So they weren't asking whether to "
                      "get help. They were asking who from.",
    "product-aware":  "they already knew who you are. They were weighing you up against the others.",
    "most-aware":     "they were ready to go. The only question left was when.",
}

# How worn out the promises in the market already are.
PLAIN_SOPH = {
    "1": "Nobody has made this promise to your market yet. It's new to them.",
    "2": "A few coaches have promised this already. Your market has heard it, but they're not sick "
         "of it yet.",
    "3": "Your market has heard this promise so many times they don't believe it on its own any "
         "more. Now they want to hear how it works.",
    "4": "They've heard coaches explain how it works too. A vague explanation doesn't move them "
         "now. They only believe one that is exact, or clearly built for someone like them.",
    "5": "They've heard all of it before. Being told something works doesn't move them any more. "
         "They need to see it.",
}

# The plain sentence only. The framework's name for each lever stays on our side of the wall.
PLAIN_LEVER = {
    "authority":     "They want someone who plainly knows more than they do.",
    "social proof":  "They want to see people like them who came out the other side.",
    "unity":         "They want someone who is one of them, not someone looking in.",
    "reciprocity":   "Give them something real first and they feel the pull to come back.",
    "commitment/consistency": "A small first step makes the bigger one feel normal to them.",
    "liking":        "They buy from someone they warm to.",
    "scarcity":      "A real limit moves them. A made-up one costs you the sale.",
}

# The six triggers.
#
# Every one is a thing that actually moves a buyer. The old structure numbered a state ("where their
# head is"), a history ("what they've heard") and the evidence as triggers, which they are not. David:
# "we are after triggers, that is what this whole thing is about."
#
# `cat` is the fixed category, shown small above the heading. `key` is the field holding the name we
# wrote for this market, which becomes the heading. `plain` is the fallback for any market that has
# not been through the naming pass, so a raw slot never renders.
SECTION_HEADINGS = [
    {"n": "Buying Trigger 1", "key": "t1_name", "plain": "What they're really buying"},
    {"n": "Buying Trigger 2", "key": "t2_name", "plain": "What made them start looking for help"},
    {"n": "Buying Trigger 3", "key": "t3_name", "plain": "What they want to happen instead"},
    {"n": "Buying Trigger 4", "key": "t4_name", "plain": "What stops them buying"},
    {"n": "Buying Trigger 5", "key": "t5_name", "plain": "What they've stopped believing"},
    {"n": "Buying Trigger 6", "key": "t6_name", "plain": "What makes them pick one coach over another"},
]

# The category line, so the reader knows what each trigger covers even when the name is specific.
SECTION_CATS = [
    "What they're really buying",
    "What made them start looking for help",
    "What they want to happen instead",
    "What stops them buying",
    "What they've stopped believing",
    "What makes them pick one coach over another",
]


def _heading(i, rec):
    """Trigger i, named for this market. Falls back to the plain category if it has no name yet."""
    h = SECTION_HEADINGS[i]
    return (rec.get(h["key"]) or "").strip() or h["plain"]


VOICE_LABELS = [
    ("pain",   "How they describe the problem"),
    ("desire", "What they say they want"),
    ("blame",  "Who or what they blame"),
    ("tried",  "What they have already tried"),
    ("trigger", "What made them start looking"),
    ("jargon", "Words they use that outsiders don't"),
]


def _plain(mapping, key, fallback=""):
    return mapping.get((key or "").strip().lower(), fallback)

# The three questions and the lead's answers come from the matcher, so the page and the prompts can
# never disagree about what was asked.
import matcher as _matcher

# What Angelo is doing while the server works. Two lists: the match and the report.
_PROCESSING = """
  <div id="processing" class="gb-work" aria-live="polite">
    <div class="gb-work-head">
      <img src="/angelo_reading.webp" width="560" height="373" loading="lazy" alt="Angelo at his desk, reading your market">
      <div>
        <p class="gb-eyebrow">Working on it</p>
        <h3 data-mode="match">Angelo is reading your answers</h3>
        <h3 data-mode="report">Angelo is pulling your market</h3>
        <p>A few seconds. Leave this page open. It opens here on its own.</p>
      </div>
    </div>
    <div class="pbar"><i></i></div>
    <ul data-mode="match">
      <li class="is-working"><span class="ic"></span>Reading your three answers<span class="st">Working</span></li>
      <li><span class="ic"></span>Looking for your buyer in the markets we&rsquo;ve read<span class="st">Waiting</span></li>
      <li><span class="ic"></span>Lining up the closest ones<span class="st">Waiting</span></li>
    </ul>
    <ul data-mode="report">
      <li class="is-working"><span class="ic"></span>Finding your market in the research<span class="st">Working</span></li>
      <li><span class="ic"></span>Pulling what your buyers already spend money on<span class="st">Waiting</span></li>
      <li><span class="ic"></span>Reading what they say is wrong, in their words<span class="st">Waiting</span></li>
      <li><span class="ic"></span>Working out what they&rsquo;re really paying for<span class="st">Waiting</span></li>
      <li><span class="ic"></span>Putting your six triggers together<span class="st">Waiting</span></li>
    </ul>
  </div>
  <div id="reportslot"></div>
"""


def render_triggers(values=None, error=""):
    """The landing page.

    Three questions, one screen each, then the name and the email. The form sits high because the
    whole promise is that nothing has to be read first. Everything under the form is there for the
    coach who wants to know who we are before handing over an address.

    `values` holds what the coach already typed when the page is re-rendered with an error, so
    nothing is lost. Without JavaScript the four screens stack and the plain POST does the same job.

    The "what you get" list is generated from SECTION_HEADINGS, so the page can never promise a
    section the report does not have.
    """
    e = html.escape
    v = values or {}
    err_html = '<p class="err">' + e(error) + '</p>' if error else ""

    # What each trigger gives them. Paired with the real headings, in the report's own order.
    PROMISE = [
        "The deep thing your market is trying to get, or trying to get away from.",
        "The moment it got too much for them.",
        "The picture in their head of what life looks like once this is sorted.",
        "The fear that keeps their card in their pocket, and what they do instead of buying.",
        "The promises they have heard so often they no longer believe them.",
        "Why a buyer picks one coach and not the next one, in your market.",
    ]
    gets = ""
    for i, why in enumerate(PROMISE):
        gets += ('<li><b>' + e(SECTION_HEADINGS[i]["plain"]) + '.</b> ' + why + '</li>')

    steps = ""
    for i, q in enumerate(_matcher.QUESTIONS):
        n = i + 1
        steps += (
            '<section class="step" data-step="' + str(n) + '">'
            '<label class="q" for="' + q["key"] + '">' + e(q["ask"]) + '</label>'
            '<p class="q-note">' + e(q["note"]) + '</p>'
            '<textarea name="' + q["key"] + '" id="' + q["key"] + '" rows="3" required '
            'maxlength="' + str(_matcher.ANSWER_LIMIT) + '" placeholder="' + e(q["hint"], quote=True) + '">'
            + e(v.get(q["key"], "")) + '</textarea>'
            '<div class="nudge" role="status" hidden></div>'
            '<div class="reflect" role="status" hidden></div>'
            '<button type="button" class="next">Next</button>'
            '</section>')

    # An error puts the coach straight on the screen that needs fixing.
    start = "4" if error and all(v.get(k) for k in _matcher.KEYS) else "1"

    body = """
  <div id="heroblock">
  <div class="gb-split">
    <div class="gb-copy">
      <p class="gb-eyebrow">Buying triggers</p>
      <h1 class="gb-display">The 6 <span class="gb-grad">buying triggers</span> that turn a
        stranger into a coaching client</h1>
      <p class="gb-lede"><b>Your client buys for a reason, and they won't tell you what it
      is.</b> So we went and worked out what your market already buys, and why.</p>
    </div>
    <img class="mascot heromascot" src="/angelo-hero.webp" width="250" height="222" fetchpriority="high"
         alt="Angelo, who works out what your market already buys">
  </div>
  </div>

  <form method="post" action="/triggers/match" id="trigform" autocomplete="on" data-start=\"""" + start + """\">
    """ + err_html + """
    <h2 class="gb-display f-head">Tell us who you coach, and we will tell you why they&nbsp;buy</h2>
    <p class="f-lead">Three questions, answered in your own words. Then your 6 triggers open on
    this page. <span class="free">Nothing to pay.</span></p>
    <div class="prog"><i id="qbar"></i></div>
    <p class="prog-lab" id="qlab">Question 1 of 3</p>
    """ + steps + """
    <section class="step" data-step="4">
      <p class="q">Where do we send them?</p>
      <p class="q-note">Your 6 triggers open on this page the moment you press the button.
      <span class="free">Nothing to pay.</span> We built this research for our own work, so it
      costs us nothing to hand you a copy.</p>
      <input type="text"  name="first_name" id="fnameinput" aria-label="Your first name" placeholder="Your first name"
             autocomplete="given-name" value=\"""" + e(v.get("first_name", ""), quote=True) + """\" required>
      <input type="email" name="email"      id="emailinput" aria-label="Your email address" placeholder="Your best email address"
             autocomplete="email" value=\"""" + e(v.get("email", ""), quote=True) + """\" required>
      <button type="submit">Show me my buying triggers</button>
      <!-- Says what actually happens to the address. The law wants people told at the point
           they type it. -->
      <p class="hint">We'll email you about the work we sell, and one click in any email stops
      that. <a href="/privacy">What we do with your details</a>.</p>
    </section>
  </form>
""" + _PROCESSING + """
  <div id="belowfold">
  <div class="whats" id="whatsin">
    <h2>The <span class="gb-grad">6 triggers</span> Angelo pulls for your market</h2>
    <p class="rl">He does it on this page while you watch.</p>
    <ol>""" + gets + """</ol>
  </div>

  <div class="whats real">
    <h2>Why this isn't another AI freebie</h2>
    <p class="rl">We didn't guess these, and we didn't ask an AI what it reckons. We went to what your
    market already spends money on. Then we got the words your buyers use about their own problem,
    written by them, not by a coach.</p>
    <p class="rl">Answer the three questions above and we show you the closest markets we've already
    read, so you can pick the one that's yours. If none of them is, we'll say so, rather than send you
    somebody else's market with your name on it.</p>
  </div>

  <div class="closer">
    <h2>Your buyer already told us why they buy</h2>
    <p>They wrote it down. We went and read it. Costs you nothing to see, and the coaches you're up
    against are working without it.</p>
    <p class="backup"><a href="#trigform" id="cta2" class="gb-btn primary">Take me back up to the questions</a></p>
  </div>

  <p class="base" id="baseline">Buying Triggers comes from what your market already buys, and from your
  buyers describing the problem in their own words. <b>Going Beyond The Illusion.</b></p>
  </div>
"""
    return _shell(body)


def render_cards(token, matches, first_name="", asked_again=False, fragment=False):
    """The three or four closest markets, each one a button. Tapping one runs the report.

    `asked_again` is True once the coach has already said "none of these" and answered the extra
    question. The second time round, "none of these" goes to the honest page that says we have not
    read their market, rather than asking them to type it a third time.
    """
    e = html.escape
    fn = first_name.strip().split(" ")[0] if first_name.strip() else ""
    if fn.islower():
        fn = fn.capitalize()
    lede = ((e(fn) + ", we") if fn else "We") + \
        " read your three answers against the markets we hold. These are the closest. Tap the one " \
        "that's yours, and your six triggers open here."
    cards = ""
    for m in matches:
        where = (' <span class="ca">inside ' + e(m["parent"]) + '</span>') if m.get("parent") else \
                ('<span class="ca">for ' + e(m["audience"]) + '</span>' if m.get("audience") else "")
        cards += (
            '<form method="post" action="/triggers" class="pick">'
            '<input type="hidden" name="token" value="' + e(token, quote=True) + '">'
            '<input type="hidden" name="niche" value="' + e(m["name"], quote=True) + '">'
            '<button type="submit" class="card">'
            '<span class="cn">' + e(m["name"]) + '</span>' + where
            + ('<span class="cw">' + e(m["why"]) + '</span>' if m.get("why") else "")
            + '<span class="go">Show me these triggers &rarr;</span>'
            '</button></form>')
    if asked_again:
        none = ('<p class="none">Still not yours? '
                '<a href="/triggers/none?lead=' + e(token, quote=True) + '">Tell us, and we’ll say '
                'so straight</a>.</p>')
    else:
        none = ('<p class="none">None of these? <button type="button" class="lnk">Say it another way'
                '</button>, and we’ll look again.</p>'
                '<form method="post" action="/triggers" class="again" id="noneform" hidden>'
                '<input type="hidden" name="token" value="' + e(token, quote=True) + '">'
                '<label class="q" for="moreinput">What would you call your market, in your own words?</label>'
                '<p class="q-note">Who they are and what’s going on for them. A line is plenty.</p>'
                '<textarea name="more" id="moreinput" rows="2" required maxlength="'
                + str(_matcher.ANSWER_LIMIT) + '" placeholder="people who…"></textarea>'
                '<button type="submit">Look again</button>'
                '</form>')
    body = """
  <div class="rwrap">
  <p class="r-eyebrow">Nearly there</p>
  <h1 class="r-title">Is it one of these?</h1>
  <p class="r-for">""" + lede + """</p>
  <div class="cards">""" + cards + """</div>
  """ + none + """
  </div>
"""
    return body if fragment else _shell(body, title_suffix="&mdash; Is it one of these?")


def render_none(first_name="", market_words=""):
    """The honest page for a coach whose market is not one we have read."""
    e = html.escape
    said = (' You called it &ldquo;' + e(market_words) + '&rdquo;.') if market_words else ""
    body = ('<div class="done"><h2>We haven’t read your market yet.</h2>'
            '<p>We hold a long list of markets, and the smaller ones inside them, and none of them is '
            'yours.' + said + ' We’d rather tell you straight than hand you somebody else’s '
            'market with your name typed over the top.</p>'
            '<p>We’ve kept your answers and put your market on the list to read. When it’s '
            'done, the email you gave us is where it goes.</p>'
            '<a class="nextbtn" href="/">Back to the start</a></div>')
    return _shell(body)


# The research prose was written for us, not for a coach. It carries analyst shorthand: category tags
# in brackets like "(health/pain/appearance)", "(comfort)", "(tried: medication)", and semicolons
# joining two thoughts. None of that belongs on a page a coach reads.
_TAG_WORDS = {
    "health", "pain", "appearance", "comfort", "validation", "danger", "fear", "superiority",
    "winning", "status", "approval", "social", "belonging", "identity", "money", "profit",
    "curiosity", "efficiency", "convenience", "beauty", "style", "survival", "companionship",
    "authority", "proof", "unity", "scarcity", "liking", "reciprocity", "commitment", "consistency",
    "self", "directed", "external", "blame", "tried", "trigger", "desire", "pull", "push",
}


def _is_tag(inner):
    """A bracket is analyst shorthand when every word inside it is a category label."""
    if inner.lower().startswith(("tried:", "blame:", "trigger:", "source:")):
        return True
    words = [w for w in re.split(r"[\s/,&+-]+", inner.lower()) if w]
    return bool(words) and len(words) <= 5 and all(w in _TAG_WORDS for w in words)


def _clean(text):
    """Research prose goes through here on its way to the page.

    Three things come out. Em dashes, which David bans. The bracketed category tags we wrote for
    ourselves. And semicolons, which become full stops, because a coach reading this should get two
    plain sentences rather than one long one.
    """
    t = str(text or "")
    t = re.sub(r"\s*\(([^()]*)\)", lambda m: "" if _is_tag(m.group(1)) else m.group(0), t)
    t = t.replace("\u2014", ",").replace("\u2013", ",").replace(" -- ", ", ")
    t = re.sub(r"\s*;\s*", ". ", t)
    t = re.sub(r"\s*,\s*", ", ", t)
    t = re.sub(r",\s*([.;:,])", r"\1", t)
    t = re.sub(r"\s+", " ", t).strip().rstrip(",").strip()
    # A full stop from a semicolon leaves the next word lowercase. Lift it.
    t = re.sub(r"(?<=\.\s)([a-z])", lambda m: m.group(1).upper(), t)
    return t[:1].upper() + t[1:] if t else t


def report_data(name):
    """Pull the research for one market. A micro-niche that does not diverge falls back to its parent,
    and says so, rather than pretending to be its own study."""
    if name in NICHES:
        rec = dict(NICHES[name])
        rec.update(rec.get("prose_plain") or {})   # the plain rewrite wins where we have one
        rec["level"] = "niche"
        rec["shown_as"] = name
        return rec
    if name in SUBNICHES:
        sub = SUBNICHES[name]
        parent = NICHES.get(sub.get("parent", ""), {})
        rec = dict(parent)
        rec.update(parent.get("prose_plain") or {})
        rec.update({k: v for k, v in sub.items() if v and k not in ("voice", "books", "prose_plain")})
        rec.update(sub.get("prose_plain") or {})
        # A micro-niche only overrides the parent where the research says it genuinely differs.
        if sub.get("lf8"):
            rec["lf8_primary"] = sub["lf8"]
        if sub.get("voice"):
            rec["voice"] = sub["voice"]
        if sub.get("books"):
            rec["books"] = sub["books"]
            rec["book_count"] = sub.get("book_count", 0)
        rec["level"] = "subniche"
        rec["shown_as"] = name
        rec["parent"] = sub.get("parent", "")
        rec["diverges"] = sub.get("diverges", False)
        return rec
    return {}





_LEVER_WORDS = ("authority", "social proof", "unity", "reciprocity", "liking", "scarcity",
                "commitment", "consistency")


def _strip_levers(text):
    """The research prose names the persuasion framework in brackets, like "(Social Proof)". We keep
    the framework on our side of the wall, so the brackets come out and the sentence stands alone."""
    t = str(text or "")
    t = re.sub(r"\s*\((?:[^()]*)\)", lambda m: "" if any(
        w in m.group(0).lower() for w in _LEVER_WORDS) else m.group(0), t)
    return re.sub(r"\s+", " ", t).strip(" ,;")


def _pair_block(lead, voice):
    """The coach's own words about their buyer, next to a real buyer's words. One pair, no score,
    no verdict. The reader sees the distance, or the match, on their own.

    Needs a lead with answers behind it. A report rendered with no lead (the copy checks, a plain
    market preview) shows nothing here. Any failure shows nothing here too; the report never breaks
    for it.
    """
    if not lead:
        return ""
    answers = {k: (lead.get(k) or "") for k in _matcher.KEYS}
    if not any(answers.values()):
        return ""
    quotes, seen = [], set()
    for key, _label in VOICE_LABELS:
        if key == "jargon":
            continue
        for phrase in (voice.get(key) or []):
            phrase = _clean(phrase)
            if phrase and phrase.lower() not in seen:
                seen.add(phrase.lower())
                quotes.append(phrase)
    try:
        got = _matcher.pair(answers, quotes)
    except Exception as ex:   # belt and braces: pair() already catches its own
        print(f"[triggers] pair failed: {type(ex).__name__}: {ex}", flush=True)
        got = None
    if not got:
        return ""
    e = html.escape
    return ('<div class="r-pair">'
            '<p class="r-pair-you"><span class="r-pair-lab">You said</span>'
            '<q>' + e(got["you_said"]) + '</q></p>'
            '<p class="r-pair-them"><span class="r-pair-lab">Your buyers say</span>'
            '<q>' + e(got["they_say"]) + '</q></p>'
            '</div>')


def render_report(niche, first_name="", audit_url="/", fragment=False, lead=None):
    """One market's buying triggers, straight off the research.

    Three rules the copy obeys, all for the same reason. We never name the frameworks the research was
    read against, we never list the books by title, and we never give a count of anything. Each one
    hands the coach a shortcut to doing it themselves, and none of them makes the report more useful.
    """
    # The gate is enforced HERE as well as in the box, because the POST falls back to whatever the
    # coach typed when nothing matched, and that raw string can still name a market we hold but hold
    # back. Without this check a held-back market renders five triggers under a headline promising six.
    rec = report_data(niche) if is_complete(niche) else {}
    e = html.escape
    if not rec:
        # No promise of an email here. Nothing in the app sends one. What we CAN do is hand them
        # straight back to the form, where the list only ever offers markets we actually hold.
        miss = ('<div class="done"><h2>We haven’t read this market yet.</h2>'
                f'<p>We hold a long list of markets, and the smaller ones inside them. {e(niche)} '
                'isn’t on it. We’d rather tell you straight than hand you somebody else’s market '
                'with your name typed over the top.</p>'
                '<p>We’ve kept your details and put it on the list to read. If something close enough '
                'to yours is on the list, type that in and we’ll build it now. Every market the box '
                'offers you is one we’ve read.</p>'
                '<a class="nextbtn" href="/triggers">Try another market</a></div>')
        return miss if fragment else _shell(miss)

    shown = rec.get("shown_as", niche)
    voice = rec.get("voice", {}) or {}
    audience = rec.get("audience", "")
    H = [_heading(i, rec) for i in range(len(SECTION_HEADINGS))]

    def sect(i, paras, box=None, box_label="How we know"):
        """One trigger. Category, name, explanation. The explanation only ever describes the buyer."""
        # A numbered rail on the left, the trigger beside it. The six ARE a sequence, so numbering
        # them states something true rather than decorating. It also gives the page a steady beat
        # down the left edge, which is what stops wildly uneven block lengths reading as a lurch.
        out = ('<section class="r" id="t' + str(i + 1) + '">'
               '<div class="r-rail"><span class="r-n">' + str(i + 1) + '</span>'
               '<span class="r-lab">Buying Trigger</span></div>'
               '<div class="r-main">'
               '<p class="r-cat">' + e(SECTION_CATS[i]) + '</p>'
               '<h2>' + e(H[i]) + '</h2>')
        for para in paras:
            if para:
                out += "<p>" + para + "</p>"
        if box:
            out += '<div class="r-ev"><b>' + e(box_label) + '</b>' + e(box) + '</div>'
        return out + "</div></section>"

    # 1. What they're really buying. Written as one paragraph, not floating fragments in boxes.
    primary = [x for x in (_plain(PLAIN_FORCE, f, "") for f in rec.get("lf8_primary", [])[:2]) if x]
    if len(primary) > 1:
        want = "Here it's two things: " + e(primary[0]) + ", and " + e(primary[1]) + "."
    elif primary:
        want = "Here it's one thing: " + e(primary[0]) + "."
    else:
        want = ""
    secondary = [x for x in (_plain(PLAIN_FORCE, y, "") for y in rec.get("lf8_secondary", [])[:2]) if x]
    if len(secondary) > 1:
        want += (" Wanting " + e(secondary[0]) + " and " + e(secondary[1])
                 + " comes into it too, but those are smaller reasons.")
    elif secondary:
        want += " Wanting " + e(secondary[0]) + " comes into it too, but that's a smaller reason."
    s1 = sect(0, ["Nobody buys coaching. They buy what coaching gets them. " + want],
              _clean(rec.get("lf8_evidence", "")) or None)

    # 2. What made them start looking. The push, plus how far along they already were.
    aw = (rec.get("awareness") or "").lower()
    aw_plain = ""
    for stage in sorted(PLAIN_AWARENESS, key=len, reverse=True):
        if stage in aw:
            aw_plain = PLAIN_AWARENESS[stage]
            break
    aw_line = ("By the time they started looking, " + aw_plain) if aw_plain else ""
    s2 = sect(1, [e(_clean(rec.get("push",""))), aw_line])

    # 3. What they're reaching for.
    s3 = sect(2, [e(_clean(rec.get("pull","")))])

    # 4. What stops them, and what they do instead of buying.
    s4 = sect(3, [e(_clean(rec.get("anxiety",""))),
                  ("So instead of buying, " + e(_clean(rec.get("habit",""))[0:1].lower()
                   + _clean(rec.get("habit",""))[1:])) if rec.get("habit") else ""])

    # 5. What they've stopped believing.
    soph_digit = re.search(r"[1-5]", str(rec.get("sophistication", "")))
    soph_plain = PLAIN_SOPH.get(soph_digit.group(0), "") if soph_digit else ""
    s5 = sect(4, [soph_plain, e(_clean(rec.get("implication","")))])

    # 6. What tips them to one coach over another.
    # A list of lines, not a pre-wrapped blob. sect() does the wrapping, and handing it HTML that
    # was already wrapped nested a <p> inside a <p>.
    lev = [e(line) for line in
           (_plain(PLAIN_LEVER, l, "") for l in rec.get("cialdini", [])[:3]) if line]
    # Built through sect() like every other trigger rather than by splicing onto a closing tag.
    # The old version string-replaced "</section>", which put this content on the wrong side of
    # the div that closes the text column the moment the markup grew one, and the levers ended up
    # rendering down the number rail a word at a time.
    s6 = sect(5, lev,
              box=_clean(_strip_levers(rec.get("cialdini_why", ""))) or None,
              box_label="Why these three work")

    # The proof. Deliberately NOT numbered as a trigger: their own words are evidence, not a trigger.
    vhtml = ""
    seen = set()
    for key, label in VOICE_LABELS:
        items = []
        for phrase in (voice.get(key) or []):
            phrase = _clean(phrase)
            if phrase and phrase.lower() not in seen:
                seen.add(phrase.lower())
                items.append(phrase)
            if len(items) == 4:
                break
        if not items:
            continue
        if key == "jargon":
            vhtml += ("<h3>" + label + "</h3><ul class='jargon'>"
                      + "".join("<li>" + e(x) + "</li>" for x in items) + "</ul>")
        else:
            vhtml += ("<h3>" + label + "</h3><ul>"
                      + "".join("<li>&ldquo;" + e(x) + "&rdquo;</li>" for x in items) + "</ul>")
    voice_section = ""
    if vhtml:
        voice_section = ('<section class="r"><div class="r-rail">'
                         '<span class="r-n r-mark">&ldquo;</span>'
                         '<span class="r-lab">The proof</span></div>'
                         '<div class="r-main">'
                         '<h2>In their own words</h2>'
                         "<p>These are your buyer's own words. This is how they talk about it to "
                         "each other, not to a coach.</p>"
                         '<div class="voice">' + vhtml + '</div></div></section>')

    fn = first_name.strip().split(" ")[0] if first_name.strip() else ""
    if fn.islower():
        fn = fn.capitalize()
    fn = e(fn)
    for_line = ((fn + ", here are your buying triggers. This is why people buy&hellip;")
                if fn else "Here are your buying triggers. This is why people buy&hellip;")
    parent_line = ""
    if rec.get("level") == "subniche" and rec.get("parent"):
        if rec.get("diverges"):
            parent_line = ("Your market sits inside " + e(rec["parent"])
                           + ", and it buys its own way.")
        else:
            parent_line = ("Your market buys the same way as " + e(rec["parent"])
                           + ", so that's the research you're getting.")

    # Built here, not inside the body string. A quote escaped next to the triple-quote terminator
    # silently produced "href= + e(audit_url) +" as literal text, and the button had no link at all.
    glance = _brand.six_cards([(SECTION_CATS[i], H[i]) for i in range(6)], link=True)
    cta_link = ('<a class="nextbtn" href="' + e(audit_url, quote=True)
                + '">Show me what a potential client sees</a>')

    # The pair sits under the headline, before anything else, because it is the one line in the
    # report that is about this coach rather than about the market.
    pair_html = _pair_block(lead, voice)
    bridge = ("That pair came from three sentences you typed. Next you see your own words the way a "
              "stranger sees them, and the four questions they're asking while they read. It's free "
              "like this one&hellip;"
              if pair_html else
              "You've just read the words your buyers use. Next you see your own words the way a "
              "stranger sees them, and the four questions they're asking while they read. It's free "
              "like this one&hellip;")

    body = """
  <div class="rwrap">
  <div class="r-head">
    <div class="r-headcopy">
      <p class="r-eyebrow">Your buying triggers are ready</p>
      <h1 class="r-title">""" + e(shown) + """</h1>
      <p class="r-for">""" + for_line + """</p>
    </div>
    <img class="gb-angelo" src="/angelo_up.png" alt="Angelo giving you a thumbs up">
  </div>
  """ + ('<p class="r-parent">' + parent_line + "</p>" if parent_line else "") + """
  """ + pair_html + """

  <div class="r-base"><b>We didn't guess at these triggers.</b> They're real. This isn't an AI making
  things up when it doesn't know. You see, we went direct to your niche, worked out exactly what they
  already spend money on, and took the words your next buyers use to describe their problem. Your
  competitors don't have this.</div>

  <p class="r-what">A trigger is anything that pushes your buyer towards you, or holds them back. Here
  are the 6 in your market.</p>

  <nav class="r-glance" aria-label="The six at a glance">""" + glance + """</nav>

  """ + s1 + s2 + s3 + s4 + s5 + s6 + voice_section + """



  <div class="r-next">
    """ + _brand.steps_html(2) + """
    <h2>Now let's look at you</h2>
    <p>We pulled those six in about 20 seconds, and they're an excellent view of your market. But
    there's more to find, and more you can use to your advantage. So let's look at your social media
    profile, and your website if you have one.</p>
    <p>""" + bridge + """</p>
    """ + cta_link + """
  </div>

  <p class="r-foot">Buying Triggers comes from what your market already buys, and from your buyers
  describing the problem in their own words. Going Beyond The Illusion.</p>
  </div>
"""
    if fragment:
        return body
    page = _shell(body, title_suffix=" — " + shown)
    return page.replace("</style>", _REPORT_CSS + "</style>")
