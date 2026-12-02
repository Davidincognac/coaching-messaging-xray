"""The pages that are not the funnel: about, blog, and the three legal ones.

These share the funnel's palette through brand.py but get their own stylesheet, because
they are for reading rather than converting: one column, generous line height, no gold
button pulling at the corner of the eye.

The blog is file-backed. Drop a .md file in posts/ and push, and it is live. There is a
small markdown reader at the bottom of this file rather than a dependency, because the
only things a post needs are headings, paragraphs, lists, links, bold and quotes.

Pictures go in posts/images/ and are written `![alt text](filename.png)`. The alt text is
part of the syntax rather than an option, so a picture cannot go out without one. A line
that is only a picture becomes a figure at full prose width; one inside a sentence stays
inside the sentence. Width and height are read off the file and put on the tag, so the
words below a picture do not jump when it loads. `image:` in a post's front matter names
the picture it shares itself with, and without one it shares Angelo.
"""

import html
import os
import re
from datetime import datetime

import brand as _brand
from audit import websites_read_count, MARKET_AVG_10

POSTS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "posts")

_PROSE_CSS = """
  *{box-sizing:border-box}
  html{background:var(--paper)}
  body{margin:0;background:var(--paper);color:var(--ink);
    font-family:"Inter",-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
    line-height:1.68;-webkit-font-smoothing:antialiased}
  .gb-hero{padding:72px 24px 78px}
  .gb-herowrap{max-width:1060px;margin:0 auto}
  .gb-hero .gb-lede{margin-bottom:0}
  @media(max-width:720px){.gb-hero{padding:48px 20px 54px}}
  .prose{max-width:680px;margin:0 auto;padding:56px 24px 78px}
  .prose > h2:first-child{margin-top:0}
  /* The citation line on /methodology, set apart so it can be copied as one block. */
  .prose .gb-cite{border-left:3px solid var(--cta);padding:10px 16px;background:var(--surface);
    font-size:15px;line-height:1.6;word-break:break-word}
  .prose h1{font-family:var(--display);font-weight:700;font-size:clamp(32px,5vw,46px);
    line-height:1.06;letter-spacing:-.035em;margin:0 0 28px;color:#111111}
  .prose h2{font-family:var(--display);font-weight:700;font-size:clamp(24px,3.4vw,32px);
    line-height:1.12;letter-spacing:-.028em;margin:52px 0 16px;color:#111111}
  /* the short gradient rule sits above every h2, the way the reference site marks a turn */
  .prose h2::before{content:"";display:block;width:48px;height:4px;border-radius:2px;
    background:var(--grad);margin:0 0 18px}
  .prose h3{font-family:var(--display);font-weight:700;font-size:19px;letter-spacing:-.02em;
    margin:34px 0 10px;color:#111111}
  .prose p{font-size:17px;margin:0 0 18px}
  .prose li{font-size:17px;margin-bottom:9px}
  .prose ul,.prose ol{padding-left:22px;margin:0 0 18px}
  .prose a{color:var(--accent-ink);text-decoration:underline;text-underline-offset:2px}
  .prose a:hover{color:var(--cta)}
  .prose strong{font-weight:700;color:#111111}
  .prose blockquote{margin:0 0 18px;padding:2px 0 2px 18px;border-left:3px solid var(--cta);
    color:var(--muted)}
  .prose .lede{font-size:19px;color:var(--muted);margin:0 0 30px}
  .prose .stamp{font-size:13px;letter-spacing:.14em;text-transform:uppercase;
    color:var(--muted);font-weight:700;margin:0 0 10px}
  /* A table of sentences cannot fold down to a phone, so it scrolls inside its own box
     rather than taking the whole page sideways with it. */
  .prose .gb-scroll{overflow-x:auto;-webkit-overflow-scrolling:touch;margin:0 0 20px}
  .prose .gb-scroll table{margin:0;min-width:min(100%,460px)}
  .prose table{border-collapse:collapse;width:100%;margin:0 0 20px;font-size:15px}
  .prose td,.prose th{border-bottom:1px solid var(--line);padding:9px 12px;text-align:left;
    vertical-align:top}
  .prose th{font-weight:700;color:#111111}
  .prose .gb-source{font-size:15px;color:var(--muted);border-top:1px solid var(--line);
    padding-top:18px;margin:34px 0 0}
  .prose .note{background:#fff;border:1px solid var(--line);border-left:3px solid var(--accent);
    border-radius:0 8px 8px 0;padding:16px 20px;margin:0 0 22px;font-size:15.5px}
  .prose .postlist{list-style:none;padding:0;margin:0}
  .prose .postlist li{border-bottom:1px solid var(--line);padding:26px 0;margin:0}
  .prose .postlist li:first-child{padding-top:0}
  .prose .postlist a{font-family:var(--display);font-size:25px;font-weight:700;
    letter-spacing:-.025em;line-height:1.2;text-decoration:none;color:#111111;display:block}
  .prose .postlist a:hover{color:var(--cta)}
  .prose .postlist .when{display:block;font-size:12.5px;font-weight:700;letter-spacing:.12em;
    text-transform:uppercase;color:var(--cta);margin-top:10px}
  .prose .postlist .sum{margin:8px 0 0;color:var(--muted);font-size:16px}
  /* byline sits inside the dark hero, under the heading */
  .gb-byline{display:flex;align-items:center;gap:11px;margin-top:26px;
    font-size:15px;color:var(--ivory-dim)}
  .gb-byline img{width:40px;height:40px;border-radius:50%;object-fit:cover;
    border:2px solid var(--cta)}
  .gb-byline b{color:var(--ivory);font-weight:600}
  .backlink{display:inline-block;margin-top:40px;font-size:15px}
  /* ---------- blog furniture ---------- */
  .gb-crumbs{font-size:13.5px;color:var(--ivory-dim);margin:0 0 22px}
  .gb-crumbs a{color:var(--ivory-dim);text-decoration:none}
  .gb-crumbs a:hover{color:var(--cta-soft)}
  .gb-crumbs .sep{margin:0 9px;opacity:.45}
  .gb-crumbs [aria-current]{color:var(--ivory)}

  .prose .gb-faq{border-top:1px solid var(--line);padding:20px 0 0;margin:0 0 20px}
  .prose .gb-faq h3{margin:0 0 8px}
  .prose .gb-faq p{margin:0;color:var(--muted)}

  /* The point of the whole post. Dark, so it stops the page rather than blending in. */
  .gb-cta{background:var(--navy);border-radius:18px;padding:36px 34px;margin:52px 0 0;
    position:relative;overflow:hidden}
  .gb-cta::before{content:"";position:absolute;inset:0;background:var(--halo);pointer-events:none}
  .gb-cta > *{position:relative}
  .gb-cta h2{font-size:clamp(23px,3vw,30px);color:#fff;margin:0 0 12px}
  .gb-cta h2::before{display:none}
  .gb-cta p{color:var(--ivory-dim);font-size:16.5px;margin:0 0 22px;max-width:48ch}
  /* the prose column underlines every link; a button is not a link in that sense */
  .gb-cta .gb-btn{text-decoration:none;color:var(--cta-ink)}
  .gb-cta .gb-btn:hover{color:var(--cta-ink)}
  .gb-cta .gb-ctalist{margin:0 0 20px;padding-left:20px;max-width:48ch}
  .gb-cta .gb-ctalist li{color:var(--ivory-dim);font-size:16px;margin-bottom:7px}
  .gb-cta .gb-ctafoot{font-size:15px;margin-bottom:22px}
  @media(max-width:560px){.gb-cta{padding:28px 22px}}

  /* The same offer, halfway down, for a reader who will not reach the bottom. Quiet on
     purpose: it interrupts an argument, so it reads as an aside rather than a second sell. */
  .prose .gb-midcta{background:var(--soft);border-left:3px solid var(--accent);
    border-radius:0 10px 10px 0;padding:18px 22px;margin:38px 0}
  .prose .gb-midcta p{font-size:16px;margin:0}

  /* A picture runs the full prose width and keeps its own shape. The aspect-ratio comes
     from the width and height on the tag, so nothing moves once the file arrives. */
  .prose figure{margin:30px 0}
  .prose figure img{display:block;width:100%;height:auto;border-radius:10px;
    border:1px solid var(--line)}
  .prose figure figcaption{margin-top:10px;font-size:15px;color:#5a5a5a}
  .prose p img{max-width:100%;height:auto}

  .prose .gb-know{background:#f6f6f4;border-left:3px solid var(--cta);
    border-radius:0 10px 10px 0;padding:22px 26px;margin:0 0 34px}
  .prose .gb-know ul{margin:10px 0 0;padding-left:20px}
  .prose .gb-know li{margin:0 0 8px;font-size:17px}
  .prose .gb-know li:last-child{margin-bottom:0}

  .prose .gb-related{list-style:none;padding:0;margin:0}
  .prose .gb-related li{border-bottom:1px solid var(--line);padding:14px 0;margin:0}
  .prose .gb-related a{font-family:var(--display);font-weight:700;font-size:18px;
    letter-spacing:-.02em;text-decoration:none;color:#111111}
  .prose .gb-related a:hover{color:var(--cta)}

"""

_SHELL = """<!doctype html><html lang="en-GB"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
__SEO__
__EXTRA__
<style>__CSS__</style></head><body>
__NAV__
__HERO__
<main class="prose">
__BODY__
</main>
__FOOTER__
</body></html>"""


def hero(eyebrow, heading_html, lede="", buttons="", portrait=""):
    """The dark band every page opens on. `heading_html` is passed through unescaped so a
    single phrase can carry the gradient; everything in it is ours, never a coach's."""
    brow = f'<p class="gb-eyebrow">{html.escape(eyebrow)}</p>' if eyebrow else ""
    led = f'<p class="gb-lede">{lede}</p>' if lede else ""
    copy = f'<div class="gb-copy">{brow}<h1 class="gb-display">{heading_html}</h1>{led}{buttons}</div>'
    inner = f'<div class="gb-split">{copy}{portrait}</div>' if portrait else copy
    return f'<section class="gb-dark gb-hero"><div class="gb-herowrap">{inner}</div></section>'


def shell(body, title, desc="", active="", path="/", index=True, hero_html="", extra_head="",
          image=""):
    return (_SHELL
            .replace("__HERO__", hero_html)
            .replace("__EXTRA__", extra_head)
            .replace("__SEO__", _brand.head_meta(path, title, desc, index, share_image(image)))
            .replace("__CSS__", _brand.FONT_FACES + _brand.BRAND_TOKENS
                     + _brand.CHROME_CSS + _PROSE_CSS)
            .replace("__NAV__", _brand.nav_html(active))
            .replace("__FOOTER__", _brand.footer_html())
            .replace("__BODY__", body))


# --------------------------------------------------------------------------- book a call

# David's Google Calendar booking page. Google draws the calendar inside the frame and
# we cannot style it, so the page crops off Google's own header (name, title, duration
# repeated) and sits the rest in our own card.
BOOKING_URL = ("https://calendar.google.com/calendar/appointments/schedules/"
               "AcZssZ0tEQGA39O77oirvaB9qO0UQjl0QyUugvGJszyKAqBjXLI67IoN2-JbZiTZuIntFA7uBieFJn5C?gv=true")

_BOOK_CSS = """<style>
main.prose{display:none}
.gb-hero.bk-hero{padding:0}
.bk-wrap{max-width:1180px;margin:0 auto;padding:48px 24px 96px;display:grid;
  grid-template-columns:1fr 1.25fr;gap:56px;align-items:start}
.bk-wrap .gb-display{font-size:clamp(40px,5vw,64px)}
.bk-list{list-style:none;padding:0;margin:28px 0 32px}
.bk-list li{position:relative;padding:14px 0 14px 34px;border-top:1px solid var(--card-dark-line);
  color:var(--ivory-dim);line-height:1.55}
.bk-list li:last-child{border-bottom:1px solid var(--card-dark-line)}
.bk-list li b{color:var(--ivory)}
.bk-list li:before{content:"";position:absolute;left:4px;top:22px;width:10px;height:10px;
  border-radius:50%;background:var(--cta)}
.bk-me{display:flex;gap:14px;align-items:center;color:var(--ivory-dim);font-size:15px}
.bk-me img{width:56px;height:56px;border-radius:50%;object-fit:cover;border:2px solid var(--cta-soft)}
.bk-me strong{display:block;color:var(--ivory);font-size:16px}
.bk-card{background:#fff;border-radius:18px;overflow:hidden;
  box-shadow:0 30px 80px rgba(0,0,0,.5),0 0 0 1px var(--card-dark-line)}
.bk-cardhead{background:var(--navy-card);padding:18px 24px;display:flex;justify-content:space-between;
  align-items:center;color:var(--ivory);font-family:var(--display);font-weight:600;font-size:18px;
  border-bottom:3px solid var(--cta)}
.bk-cardhead span{font-weight:400;font-size:14px;color:var(--ivory-dim)}
.bk-crop{height:860px;overflow:hidden}
.bk-crop iframe{border:0;width:100%;height:1100px;display:block;margin-top:-238px}
.bk-fallback{margin:14px 0 0;font-size:14px;color:var(--ivory-dim)}
.bk-fallback a{color:var(--cta-soft)}
@media(max-width:900px){.bk-wrap{grid-template-columns:1fr;gap:36px;padding-top:32px}}
</style>"""


def render_book_call():
    e = html.escape(BOOKING_URL, quote=True)
    hero_html = f"""<section class="gb-dark gb-hero bk-hero"><div class="bk-wrap">
<div>
  <p class="gb-eyebrow">Book a call</p>
  <h1 class="gb-display">A <span class="gb-grad">free 30 minute call</span> with me</h1>
  <p class="gb-lede">Tell me who you coach and what is going on with getting clients. If there
     is a fit, I will tell you. If there isn't, I will tell you that too.</p>
  <ul class="bk-list">
    <li><b>Who you coach</b> and who is actually buying from you right now</li>
    <li><b>Where the enquiries stop.</b> We look at what your market responds to, and what it ignores</li>
    <li><b>A straight answer</b> on what I would change first. Yours to keep, whether we work together or not</li>
  </ul>
  <div class="bk-me"><img src="/david.jpg" alt="David Poole">
    <div><strong>David Poole</strong>On Google Meet. You get the link when you book.</div></div>
</div>
<div>
  <div class="bk-card">
    <div class="bk-cardhead">Pick a time<span>30 minutes &middot; free</span></div>
    <div class="bk-crop"><iframe src="{e}" title="Book a free 30 minute call with David Poole"
         loading="lazy"></iframe></div>
  </div>
  <p class="bk-fallback">Calendar not loading? <a href="{e}" target="_blank" rel="noopener">Open it in a new tab</a>.</p>
</div>
</div></section>"""
    return shell("", "Book a free 30 minute call",
                 "Book a free 30 minute call with David Poole. Tell him who you coach and what's "
                 "going on with getting clients, and get a straight answer on what to change first.",
                 active="book", path="/book-a-call", hero_html=hero_html,
                 extra_head=_BOOK_CSS + _brand.page_schema(
                     "Book a free 30 minute call",
                     "Book a free 30 minute call with David Poole about getting coaching clients.",
                     "/book-a-call", kind="ContactPage"))


# --------------------------------------------------------------------------- about

def render_about():
    # The counts come from the live corpus, not from a number typed in here, so the page
    # can never claim a figure the tool would contradict two clicks later.
    cnt = f"{websites_read_count():,}"

    hero_html = hero(
        eyebrow="About",
        heading_html='I <span class="gb-grad">count things</span>, then I build from what the counting says',
        lede="That is the whole job. Everything below is how I got here and what I have "
             "counted so far.",
        buttons='<div class="gb-btnrow">'
                '<a class="gb-btn primary" href="/">See your buying triggers</a>'
                f'<a class="gb-btn ghost" href="mailto:{_brand.COMPANY["email"]}">Email me</a>'
                '</div>',
        portrait='<div class="gb-portrait">'
                 '<img src="/david.jpg" alt="David Poole">'
                 '<div class="gb-namecard">David Poole<span>Going Beyond The Illusion</span></div>'
                 '</div>',
    )

    body = f"""
<div class="gb-callout">
  <p class="gb-eyebrow">The short answer</p>
  <p>Most people advising coaches start from experience. I start from a count. I read
     {cnt} coaching websites and scored every one of them, and I build from what that
     says rather than from what sounds right.</p>
</div>

<p>Experience has real value and I am not going to pretend otherwise. It is also filtered
through somebody else's market and somebody else's situation, and you are in neither of
those.</p>

<h2>Before this</h2>

<p>I have been selling things since I was eight. Copying computer games at school and
selling them to the other kids, which I am not especially proud of, then a door to door
car wash before I was tall enough to reach the roofs.</p>

<p>In 2007 I went into the driving school market with one eBook about marketing for
driving instructors.</p>

<p>Twelve years followed. A call centre answering sales calls for my clients. A media
centre building their websites and running their local SEO. A column in the national
trade magazine. A Facebook community of 6,000 instructors. Training products, paid
speaking including a trip to Australia, workshops, international retreats, and three
national conferences with 150, 150 and 268 people in the room.</p>

<p>I sold it in 2019.</p>

<p>I never told those instructors what ought to work. I researched how their market
moved, built everything to match it, and ran that for twelve years before I sold it.</p>

<h2>What the counting says</h2>

<p>So far: <a href="/website">{cnt} coaching websites read</a>, 11,384 LinkedIn profiles,
and 2,000 books their buyers actually paid for. 10,954 of those websites are the scored
corpus every figure on the blog comes from, and
<a href="/methodology">here is how they were scored</a>.</p>

<p><a href="/blog/average-coaching-website">The average website scored
{MARKET_AVG_10}</a>.</p>

<p>That number is the reason I keep doing this. A coach who knows their subject cold, who
has done the inner work, who is genuinely good in the room, still ends up with a homepage
scoring under 5 to the stranger who lands on it. Not because they are lazy. Because they
wrote it from the inside, using the words they use with other coaches, and nobody ever
showed them what their buyer types at eleven at night.</p>

<h2>Why a cartoon reads your website</h2>

<p>Angelo does the reading, and Angelo is a cartoon.</p>

<p>That is deliberate. The audit really is a machine reading your homepage the way a
stranger would, in about a minute, and I would rather it looked like a machine than
pretend to be me leaning over your shoulder. When I am the one doing the work, you will
know, because it will have my name on it and it will take longer than a minute.</p>

<h2>Where to start</h2>

<p><a href="/">The buying triggers page</a> is the front door. It takes a couple of
minutes and it tells you what your market is already responding to. Nothing after that
happens unless you want it to.</p>

<p>If you would rather just talk, I am at
<a href="mailto:{_brand.COMPANY['email']}">{_brand.COMPANY['email']}</a>.</p>

<h2>The other things I run</h2>

<p>This site is one of five under {_brand.COMPANY['legal']}. The others are
<a href="https://noneed2shout.com">No Need 2 Shout</a>, marketing for fractional executives;
<a href="https://findafractionalcmo.com">Find a Fractional CMO</a>, for owners thinking of hiring one;
<a href="https://marketing4drivingschools.co.uk">Marketing 4 Driving Schools</a>, the ebook from
the driving-instructor years; and <a href="https://reservezdirect.com">Réservez Direct</a>, a
French magazine for independent restaurants.</p>
"""
    return shell(body, "About David Poole", "David Poole: twelve years building a driving-instructor "
                 "market, sold in 2019, now counting coaching websites. Why the research comes "
                 "before the advice.", active="about", path="/about",
                 hero_html=hero_html, extra_head=_brand.person_schema("/about"))


# --------------------------------------------------------------------------- blog

_FRONT = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.S)


_DATED = re.compile(r"^(\d{4}-\d{2}-\d{2})-")


_BLOG_LINK = re.compile(r"\[([^\]]+)\]\(/blog/([a-z0-9-]+)\)")


def _read_posts(today=None):
    """Every post that is live today, newest first.

    A post dated in the future is written and pushed but not published yet. It stays off
    the blog page, the sitemap, the feed and "Read next", and its address is a 404, until
    its date comes round. The site reads posts on every request, so it appears that
    morning with no deploy.

    Links can be written to posts that are not out yet. Until the post is live, the link
    is shown as its plain words so nobody lands on a 404. On the day it goes live, every
    link pointing at it becomes a real link, on every page at once.
    """
    today = today or datetime.utcnow().strftime("%Y-%m-%d")
    every = _read_all_posts()
    live = [p for p in every if not p["date"] or p["date"] <= today]
    live_slugs = {p["slug"] for p in live}

    def unlink(m):
        return m.group(0) if m.group(2) in live_slugs else m.group(1)

    for p in live:
        p["body"] = _BLOG_LINK.sub(unlink, p["body"])
    return live


def _read_all_posts():
    """Every .md file in posts/, newest first, including ones dated in the future.

    Front matter is optional. Without it the filename becomes the slug and the title is
    the first heading, so a post can be published by saving a file and pushing.
    """
    if not os.path.isdir(POSTS_DIR):
        return []
    out = []
    for name in os.listdir(POSTS_DIR):
        if not name.endswith(".md"):
            continue
        path = os.path.join(POSTS_DIR, name)
        try:
            with open(path, encoding="utf-8") as f:
                raw = f.read()
        except OSError:
            continue
        meta, body = {}, raw
        m = _FRONT.match(raw)
        if m:
            body = raw[m.end():]
            for line in m.group(1).splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    meta[k.strip().lower()] = v.strip()
        title = meta.get("title") or _first_heading(body) or name[:-3].replace("-", " ")
        out.append({
            # The date lives in the filename so posts sort on disk, but not in the address.
            # A dated URL looks stale a year on and ties the page to the day it was written.
            # The old dated addresses 301 to these in app.py.
            "slug": meta.get("slug") or _DATED.sub("", name[:-3]),
            "title": title,
            "date": meta.get("date", "") or (_DATED.match(name).group(1) if _DATED.match(name) else ""),
            "summary": meta.get("summary", ""),
            # The search result can need shorter words than the page. `seo_title:` and
            # `description:` set the <title> and meta description without touching the H1
            # or the "In short" answer, which stay as written.
            "seo_title": meta.get("seo_title", ""),
            "description": meta.get("description", ""),
            # `image:` in front matter is the picture the post shares itself with. A bare
            # filename means posts/images/, anything with a slash is taken as written.
            "image": meta.get("image", ""),
            "body": body,
        })
    out.sort(key=lambda p: (p["date"] or "0000-00-00", p["slug"]), reverse=True)
    return out


def _first_heading(body):
    for line in body.splitlines():
        if line.startswith("#"):
            return line.lstrip("#").strip()
    return ""


def _pretty_date(iso):
    try:
        return datetime.strptime(iso, "%Y-%m-%d").strftime("%d %B %Y")
    except (ValueError, TypeError):
        return iso or ""


_MD_LINK = re.compile(r"\[([^\]]+)\]\([^)\s]+\)")


def plain(text):
    """A FAQ answer with its markdown taken back off.

    The page renders an answer as markdown, because an answer that cannot link is an
    answer that has to repeat itself. Schema wants the sentence a person would read out,
    so the link keeps its words and loses its brackets.
    """
    text = _MD_LINK.sub(r"\1", text)
    return re.sub(r"[*`]", "", text)


WORDS_PER_MINUTE = 300


def reading_time(text):
    """Minutes, counting only what somebody actually reads.

    Two things were wrong with the obvious version. It counted a bulleted list at the same
    rate as prose, and a list of 117 niches is scanned rather than read, which turned a post
    that feels like three minutes into a promise of nine. And 220 words a minute is a book
    on a sofa. Somebody skimming a page on a phone goes a good deal faster.

    So list lines are left out of the count and the rate is 300. Rounded to nearest rather
    than up, because a number that consistently overshoots is the same lie in the other
    direction.
    """
    lines = (text or "").splitlines()
    prose = " ".join(l for l in lines if not l.strip().startswith(("- ", "* ", "#", "|")))
    words = len(re.sub(r"[*`>\[\]()]", " ", prose).split())
    return max(1, round(words / WORDS_PER_MINUTE))


def split_takeaways(body):
    """Lift a `## Things to know` list out of a post.

    Same convention as the FAQ: write an ordinary markdown list under the heading and it
    becomes the box at the top, rather than being kept in a second place that drifts out of
    step with the post. The heading counts its own bullets, so nothing claims four points
    and then shows three.

    Returns (body_without_the_section, [point, ...]).
    """
    lines = body.splitlines()
    start = None
    for i, line in enumerate(lines):
        if re.match(r"^##\s+(Things to know|Key points|What to know)\s*$", line.strip(), re.I):
            start = i
            break
    if start is None:
        return body, []
    end = len(lines)
    for j in range(start + 1, len(lines)):
        if lines[j].startswith("## "):
            end = j
            break
    points = [l.strip()[2:].strip() for l in lines[start + 1:end]
              if l.strip().startswith(("- ", "* "))]
    return "\n".join(lines[:start] + lines[end:]), points


def split_faq(body):
    """Separate a post's `## FAQ` section from the rest.

    The convention is one rule: everything under a `## FAQ` heading, as `### question`
    followed by its answer, until the next `##`. Write ordinary markdown and the schema
    comes out of it, so there is no second place to keep the questions in step.

    Returns (body_without_faq, [(question, answer_text), ...]).
    """
    lines = body.splitlines()
    start = None
    for i, line in enumerate(lines):
        if re.match(r"^##\s+(FAQ|FAQs|Questions)\s*$", line.strip(), re.I):
            start = i
            break
    if start is None:
        return body, []
    end = len(lines)
    for j in range(start + 1, len(lines)):
        if lines[j].startswith("## "):
            end = j
            break
    faqs, q, buf = [], None, []
    for line in lines[start + 1:end]:
        if line.startswith("### "):
            if q:
                faqs.append((q, " ".join(buf).strip()))
            q, buf = line[4:].strip(), []
        elif q and line.strip():
            buf.append(line.strip())
    if q:
        faqs.append((q, " ".join(buf).strip()))
    rest = "\n".join(lines[:start] + lines[end:])
    return rest, [(a, b) for a, b in faqs if a and b]


_POST_LINK = re.compile(r"\]\(/blog/([a-z0-9-]+)\)")


_TOPIC_SKIP = {"how", "to", "a", "an", "the", "for", "of", "and", "in", "on", "your", "you",
               "do", "does", "what", "is", "are", "with", "without", "coaching", "coach",
               "coaches", "business", "ideas", "need", "best", "vs"}


def _topic_words(p):
    return {w for w in p["slug"].split("-") if w not in _TOPIC_SKIP and not w.isdigit()}


def related(posts, slug, limit=4):
    """What to read next, taken from the links the posts already make.

    This used to be the first three posts by date, which meant every post on the site
    pointed at the same three and a getting-clients post sent you to a homepage checklist.
    A post that links to another one has said they belong together, so that is what this
    reads: the ones this post links to first, then the ones that link back to it, then
    whatever is newest to make up the number.
    """
    by_slug = {p["slug"]: p for p in posts if p["slug"] != slug}
    me = next((p for p in posts if p["slug"] == slug), None)
    order = []

    def add(s):
        if s in by_slug and s not in order:
            order.append(s)

    # At most two slots go to the posts this one already links to. Those links mostly point
    # at the same few pillar posts (pricing, the five-second test), so letting them fill every
    # slot meant older posts like the health and financial coaching guides were linked from
    # almost nowhere. Posts sharing a topic word ("health", "career", "website") come next,
    # then the rest of the post's own links, then the ones that link back, then the newest.
    own = [s for s in _POST_LINK.findall(me["body"] if me else "") if s in by_slug]
    for s in own[:2]:
        add(s)
    mine = _topic_words(me) if me else set()
    if mine:
        for p in sorted((p for p in posts if p["slug"] != slug),
                        key=lambda p: -len(mine & _topic_words(p))):
            if len(order) >= limit - 1:
                break
            if mine & _topic_words(p):
                add(p["slug"])
    # The last slot is always the post written just before this one. Without it, posts that
    # share no topic word with anything (names, photos, statistics) were linked from nowhere.
    i = next((n for n, p in enumerate(posts) if p["slug"] == slug), -1)
    for p in posts[i + 1:] + posts[:i + 1]:
        if p["slug"] != slug and p["slug"] not in order:
            add(p["slug"])
            break
    for s in own:
        add(s)
    for p in posts:
        if p["slug"] != slug and slug in _POST_LINK.findall(p["body"]):
            add(p["slug"])
    # Last resort: the posts written just before this one, wrapping round to the newest.
    # Filling with the newest every time left the same handful under every post.
    i = next((n for n, p in enumerate(posts) if p["slug"] == slug), -1)
    for p in posts[i + 1:] + posts[:i + 1]:
        add(p["slug"])
    return [by_slug[s] for s in order[:limit]]


def render_blog_index():
    posts = _read_posts()
    hero_html = hero(
        eyebrow="Blog",
        heading_html='What the <span class="gb-grad">numbers</span> keep saying about coaching websites',
        lede="Not opinion pieces. If something goes up here it has a number in it and I "
             "will tell you where the number came from.",
    )
    if not posts:
        # An honest empty state beats three invented posts. It also says when to come back.
        body = """
<div class="gb-callout">
  <p class="gb-eyebrow">Nothing here yet</p>
  <p>I am writing the first ones. They will cover what the research keeps turning up
     across coaching markets, what the scores look like once you have read enough
     websites, and the parts of the method I am happy to give away.</p>
</div>
<h2>In the meantime</h2>
<p>The useful thing is <a href="/">the buying triggers page</a>. It takes a couple of
minutes and it tells you what your market is already responding to.</p>
"""
        return shell(body, "Blog", "What comes out of scoring 10,954 coaching websites and mapping 918 coaching markets. Research notes, with the numbers behind them.",
                     active="blog", path="/blog", hero_html=hero_html)

    items = []
    for p_ in posts:
        when = _pretty_date(p_["date"])
        meta = " · ".join(x for x in [html.escape(when)] if x)
        summ = f'<p class="sum">{html.escape(p_["summary"])}</p>' if p_["summary"] else ""
        items.append(
            f'<li><a href="/blog/{html.escape(p_["slug"])}">{html.escape(p_["title"])}</a>'
            + (f'<span class="when">{meta}</span>' if meta else "")
            + summ + "</li>")
    body = '<ul class="postlist">' + "".join(items) + "</ul>"
    return shell(body, "Blog", "What comes out of scoring 10,954 coaching websites and mapping 918 coaching markets. Research notes, with the numbers behind them.",
                 active="blog", path="/blog", hero_html=hero_html,
                 extra_head=_brand.page_schema("Blog", "Research notes on coaching websites and coaching markets, with the numbers behind them.", "/blog", kind="CollectionPage"))


def render_post(slug):
    posts = _read_posts()
    for p_ in posts:
        if p_["slug"] != slug:
            continue
        path = "/blog/" + p_["slug"]
        when = _pretty_date(p_["date"])
        trail = [("Home", "/"), ("Blog", "/blog"), (p_["title"], path)]

        byline = (
            '<div class="gb-byline">'
            + ('<img src="/david.jpg" alt="">' if os.path.exists(
                os.path.join(os.path.dirname(os.path.abspath(__file__)), "david.jpg")) else "")
            # The byline names the author; without a link to who that is, a reader who wants
            # to know who counted the websites has to go looking for the about page.
            + '<span>By <a href="/about"><b>David Poole</b></a>'
            + (f" · {html.escape(when)}" if when else "")
            + f" · {reading_time(p_['body'])} minute read"
            + "</span></div>")

        hero_html = hero(
            eyebrow="Blog",
            heading_html=html.escape(p_["title"]),
        ).replace('<div class="gb-herowrap">',
                  '<div class="gb-herowrap">' + _brand.breadcrumbs(trail)
                  ).replace("</div></section>", byline + "</div></section>")

        rest, faqs = split_faq(p_["body"])
        rest, points = split_takeaways(rest)

        # The summary doubles as the answer-first paragraph. A model lifting one passage
        # from this page should be able to lift this one and be right.
        short = (f'<div class="gb-callout"><p class="gb-eyebrow">In short</p>'
                 f'<p>{html.escape(p_["summary"])}</p></div>') if p_["summary"] else ""

        # The box counts its own bullets, so the heading can never promise four and show three.
        know_html = ""
        if points:
            items = "".join(f"<li>{_inline(pt)}</li>" for pt in points)
            know_html = (f'<div class="gb-know"><p class="gb-eyebrow">'
                         f'{len(points)} things to know from this article</p>'
                         f'<ul>{items}</ul></div>')

        faq_html = ""
        if faqs:
            items = "".join(
                f'<div class="gb-faq"><h3>{html.escape(q)}</h3><p>{_inline(a)}</p></div>'
                for q, a in faqs)
            faq_html = f'<h2>Questions coaches ask about this</h2>{items}'

        rel = related(posts, slug)
        rel_html = ""
        if rel:
            links = "".join(
                f'<li><a href="/blog/{html.escape(r["slug"])}">{html.escape(r["title"])}</a></li>'
                for r in rel)
            rel_html = f'<h2>Read next</h2><ul class="gb-related">{links}</ul>'

        # Two callouts stacked is clutter, and "the short answer" answers a question the page
        # never asked. When a post carries its own points, they replace the summary box.
        # A post full of percentages with no way to check what was counted is a post asking
        # to be taken on trust. This is the link that stops that, and it goes on every one.
        source_html = ('<p class="gb-source">The figures here come from our own corpus of '
                       '10,954 scored coaching websites and 918 mapped coaching markets. '
                       '<a href="/methodology">How we built and scored it</a>.</p>')

        # The offer goes in twice: once halfway down for the reader who leaves at sixty
        # percent, once at the end for the one who finishes. Halfway is measured in
        # headings rather than characters, so it never lands mid-argument.
        prose = _mid_cta(markdown(rest))
        # The first picture sits just under the opening answer, so it is on screen when the page
        # opens. Lazy-loading it makes the browser wait, which is the slowest thing on the page.
        prose = prose.replace(' loading="lazy" decoding="async">', ' fetchpriority="high" decoding="async">', 1)

        body = ((know_html or short) + prose + faq_html + source_html
                + _brand.cta_block() + rel_html)

        extra = _brand.article_schema(p_["title"], p_["summary"], path, p_["date"],
                                      [(q, plain(a)) for q, a in faqs], trail,
                                      image=share_image(p_.get("image", "")))
        return shell(body, p_.get("seo_title") or p_["title"],
                     p_.get("description") or p_["summary"], active="blog", path=path,
                     hero_html=hero_html, extra_head=extra, image=p_.get("image", ""))
    return None


# --------------------------------------------------------------------------- legal

def render_privacy():
    c = _brand.COMPANY
    body = f"""
<h1>Privacy</h1>
<p class="lede">What this site collects, why, and who else sees it. Written to match what
the code actually does.</p>

<div class="note">We run no advertising tags. We use Microsoft Clarity to see how people
use the site (where they click and scroll) and Google Analytics to count visits, but only if
you click OK on the banner at the bottom of the page.</div>

<h2>Who is responsible</h2>
<p>{c['legal']}, {c['street']}, {c['town']} {c['postcode']}, {c['country']}.
SIRET {c['siret']}. VAT {c['vat']}.
Contact <a href="mailto:{c['email']}">{c['email']}</a>.</p>

<h2>What we collect, and when</h2>
<table>
  <tr><th>Step</th><th>What we store</th></tr>
  <tr><td>Buying triggers</td><td>Your first name, last name, email address, and the
    market you typed along with the market we matched it to.</td></tr>
  <tr><td>Social review</td><td>The banner image you upload, plus the text you paste
    about yourself and your recent posts.</td></tr>
  <tr><td>Website audit</td><td>The website address you give us, the visible text of that
    page, a screenshot of it, and the scores we work out from both.</td></tr>
  <tr><td>Purchase</td><td>Stripe takes the payment and holds the card details. We never
    see or store a card number.</td></tr>
</table>

<h2>Why</h2>
<p>To produce the report you asked for, to email you the link to it, and to send you
follow-up emails about the work we sell. The lawful basis for the report is performing
what you asked for. The lawful basis for the marketing emails is your consent, given when
you entered your email address, and you can take it back at any time using the
unsubscribe link in any email.</p>

<h2>Who else sees it</h2>
<ul>
  <li><strong>Anthropic</strong> reads the text and screenshot of the website being
    audited so it can score it. Your name and email are not sent.</li>
  <li><strong>Our contact database</strong> holds your name, email and which stage you
    reached, and sends the emails.</li>
  <li><strong>Stripe</strong> handles payment.</li>
  <li><strong>Render</strong> hosts the site and therefore stores the database.</li>
  <li><strong>Microsoft Clarity</strong> records how pages are used (clicks, scrolling,
    page visits) if you click OK on the cookie banner. Text you type into forms is hidden
    from it. It never runs on your own report pages.</li>
  <li><strong>Google Analytics</strong> counts visits and shows which pages and sources
    bring people in, if you click OK on the cookie banner. It never runs on your own report
    pages.</li>
  <li><strong>Google Workspace</strong> carries the mail sent to and from
    {c['email']}.</li>
</ul>
<p>Some of these are based outside the EU. They operate under the transfer safeguards
their own terms describe. We sell your data to nobody, ever.</p>

<h2>How long we keep it</h2>
<p>Your record stays while you are on the email list. Unsubscribe and we stop mailing you
immediately; ask us to delete and we remove the record. Website scores are also kept
without your name as part of the research corpus behind the market averages, and that
anonymous scoring data is not deleted, because the averages depend on it.</p>

<h2>Your rights</h2>
<p>You can ask for a copy of what we hold, ask us to correct it, ask us to delete it, ask
us to stop using it, or object. Email
<a href="mailto:{c['email']}">{c['email']}</a> and we will answer within 30 days. If you
are not happy with how we handle it you can complain to the CNIL, the French data
protection regulator, at cnil.fr.</p>

<h2>Other people's websites</h2>
<p>The audit reads a public web page the way any visitor would, and stores the score and
a screenshot. If a page belongs to you and you want it removed from our corpus, email us
the address and we will remove it.</p>

<p class="stamp">Last updated {datetime.utcnow().strftime('%d %B %Y')}</p>
"""
    return shell(body, "Privacy", "What this site collects, why, how long we keep it and which companies see it. Written to match what the code actually does.", path="/privacy",
                 extra_head=_brand.page_schema("Privacy", "Privacy for {}.".format(_brand.COMPANY["site"]), "/privacy"))


def render_terms():
    c = _brand.COMPANY
    body = f"""
<h1>Terms</h1>
<p class="lede">The short version: the free tools are free and come with no promises
about outcomes, the paid file is a research document, and if it is not what you expected
you get your money back.</p>

<h2>Who you are dealing with</h2>
<p>{c['legal']}, {c['street']}, {c['town']} {c['postcode']}, {c['country']}.
SIRET {c['siret']}. VAT {c['vat']}. Contact
<a href="mailto:{c['email']}">{c['email']}</a>.</p>

<h2>The free tools</h2>
<p>The buying triggers page, the social review and the website audit are free. They are
produced partly by software and partly by an AI model reading a public web page, and
neither is infallible. Treat the output as a considered opinion, not a fact. Nothing in
them is a promise that your business will perform in any particular way.</p>

<h2>The Marketing Intelligence File</h2>
<p>What you buy is a research document about your market: the language your buyers use,
what they are already paying for, and what to stop saying. It is research, not copywriting
and not a done-for-you website. Price and delivery time are stated on the page where you
buy it, and nowhere else.</p>

<h2>Refunds</h2>
<p>If the file is not what you expected, email
<a href="mailto:{c['email']}">{c['email']}</a> and ask for your money back. You do not
have to argue your case.</p>
<p>Because the file is a digital product delivered to you, EU consumer law would normally
let you waive your 14 day right of withdrawal at the point of purchase. We would rather
not rely on that, so the refund above stands regardless.</p>

<h2>What you may do with it</h2>
<p>The file is for you and your business. Use everything in it in your own marketing.
Do not resell it, publish it, or pass it to another coach as their own research.</p>

<h2>Limits</h2>
<p>We are not liable for business losses, lost profit, or decisions you take on the back
of the research. Nothing here limits liability that cannot lawfully be limited.</p>

<h2>Who hosts this site</h2>

<p>French law asks a site to name its host as well as its publisher. This site is hosted by
Render Services, Inc., 525 Brannan Street, Suite&nbsp;300, San Francisco, CA&nbsp;94107,
United States, at <a href="https://render.com" rel="nofollow">render.com</a>. The publisher
and the person responsible for what is on it is David Poole, at the address above.</p>

<h2>Law</h2>
<p>French law applies, and the French courts have jurisdiction. If you are a consumer,
this does not remove the protections of your own country's law.</p>

<p class="stamp">Last updated {datetime.utcnow().strftime('%d %B %Y')}</p>
"""
    return shell(body, "Terms", "The terms covering the free tools and the paid research file, including refunds, what you may do with it, and who you are dealing with.", path="/terms",
                 extra_head=_brand.page_schema("Terms", "Terms for {}.".format(_brand.COMPANY["site"]), "/terms"))


def render_cookies():
    c = _brand.COMPANY
    body = f"""
<h1>Cookies</h1>
<p class="lede">Two tools, and only if you say yes.</p>

<p>We use Microsoft Clarity to see how people use the site: which pages they visit, where
they click and how far they scroll. We use Google Analytics to count visits and see which
pages bring people in. Both set cookies, so neither runs unless you click OK on the line at
the bottom of the page. Click "No thanks" and neither loads. Your own report pages run
neither, whatever you click.</p>

<p>We remember your answer in your browser so we don't ask on every page. To change it,
clear this site's data in your browser and the question comes back.</p>

<p>No advertising tags, ever.</p>

<p>Two things worth knowing anyway.</p>

<p>Our host puts a security check in front of the site, and the network in front of that
may set a short-lived technical cookie to tell a browser apart from a bot. It carries no
advertising data and we cannot read anything from it.</p>

<p>When you buy, the payment page is Stripe's, and Stripe sets what it needs to take a
payment safely. Their policy covers that page, not this one.</p>

<p>Question about any of it, email <a href="mailto:{c['email']}">{c['email']}</a>.</p>

<p class="stamp">Last updated {datetime.utcnow().strftime('%d %B %Y')}</p>
"""
    return shell(body, "Cookies", "The two tools on this site that set cookies, Microsoft Clarity and Google Analytics, and how they only run if you click OK.", path="/cookies",
                 extra_head=_brand.page_schema("Cookies", "Cookies for {}.".format(_brand.COMPANY["site"]), "/cookies"))


_H2 = re.compile(r"<h2>")


def _mid_cta(prose_html, after=3):
    """Put the inline offer before the `after`-th h2, or nowhere if the post is short.

    A post with four sections or fewer already ends soon enough that a second ask is just
    an interruption, so it gets one offer rather than two.
    """
    marks = [m.start() for m in _H2.finditer(prose_html)]
    if len(marks) <= after + 1:
        return prose_html
    at = marks[after]
    return prose_html[:at] + _brand.cta_inline() + prose_html[at:]


def render_missing_post():
    """The page behind a 404 on a blog address that is not a post.

    It used to redirect to the index, which tells a search engine the page moved rather
    than that it never existed, and leaves the dead address in the index as a soft 404.
    """
    posts = _read_posts()[:6]
    links = "".join(
        f'<li><a href="/blog/{html.escape(p["slug"])}">{html.escape(p["title"])}</a></li>'
        for p in posts)
    body = f"""
<h1>That post isn't here</h1>
<p class="lede">Either the address is wrong or it never existed. Nothing has been taken
down, so a typo is the likely culprit.</p>

<p>The newest ones:</p>
<ul>{links}</ul>

<p><a href="/blog">Everything on the blog</a>, or
<a href="/methodology">how the 10,954 websites behind it were scored</a>.</p>
"""
    return shell(body, "That post isn't here",
                 "The blog address you asked for does not exist. The newest research "
                 "notes, and the rest of the blog, are linked from here.",
                 active="blog", path="/blog", index=False)


def render_methodology():
    """How the corpus was built and scored.

    Every post quotes this corpus, and until this page existed a reader had no way to check
    what "scored out of 10 on ten things" meant. The weights below are the ones that produced
    scorecard_FULL.csv: they reproduce all 10,954 published totals exactly.
    """
    body = """
<h1>How we scored 10,954 coaching websites</h1>
<p class="lede">Every figure on this blog comes from one of two datasets we built ourselves.
This page is what is in them, how they were made, and what they cannot tell you.</p>

<h2>The websites</h2>

<p>We started with a list of 12,294 coaching domains. 10,954 of them loaded with readable
text on the homepage and those are the ones in every number we publish. 1,156 would not
load at all. Another 184 loaded with nothing readable on them. We left all 1,340 out
rather than scoring them zero, which would have flattered the average.</p>

<p>One page per site, the homepage, because that is the page a stranger arriving from a
search actually meets. Nothing behind a click is scored.</p>

<h2>The ten things we scored</h2>

<p>Each one is scored 0 to 10 by a program reading the text of the homepage: the headline,
the subheadings, the body copy, the buttons, any testimonial text, any price. The overall
score is a weighted average, because a stranger deciding whether to book a call is not
weighing the SSL certificate against the headline equally, and neither do we.</p>

<table>
  <tr><th>What we check</th><th>Weight</th><th>Market average</th></tr>
  <tr><td>Five-second read: can a stranger tell who it is for and what changes</td><td>2.0</td><td>4.49</td></tr>
  <tr><td>Being specific: is the person and the problem named, or could it be anyone</td><td>2.0</td><td>4.38</td></tr>
  <tr><td>Offer clarity: is there a defined thing to buy and a reason it is worth it</td><td>1.5</td><td>2.89</td></tr>
  <tr><td>Proof: testimonials, named results, case studies, anything checkable</td><td>1.5</td><td>1.51</td></tr>
  <tr><td>Lead capture: a way to stay in touch short of booking a call</td><td>1.0</td><td>4.64</td></tr>
  <tr><td>Credibility: qualifications, affiliations, the things you say about yourself</td><td>1.0</td><td>2.68</td></tr>
  <tr><td>Story: is there a human on the page, and does the copy reach the reader</td><td>1.0</td><td>2.54</td></tr>
  <tr><td>Clear next step: one obvious action rather than none or seven</td><td>0.5</td><td>5.60</td></tr>
  <tr><td>Technical health: loads, works on a phone, secure</td><td>0.3</td><td>9.03</td></tr>
  <tr><td>Pricing shown: is there a number, a range, or anything at all</td><td>0.2</td><td>1.77</td></tr>
</table>

<p>Weights add up to 11. The weighted average is multiplied by 10 to give a score out of
100, and that is rounded to the score out of 10 you see in a post. A site scoring 80 or
more is strong, 60 or more is decent, 40 or more is weak, below that is poor.</p>

<h2>What that produced</h2>

<p>The average live coaching website scores 3.65 out of 10. Of the 10,954: 13 are strong,
633 decent, 3,488 weak and 6,820 poor. Two thirds show no proof of any kind and 82.3% show
no price. Technical health averages 9 out of 10, which is why we keep saying the build is
not the problem.</p>

<h2>The buying triggers</h2>

<p>The second dataset is 117 coaching niches and 918 sub-markets inside them, built from
2,004 books those buyers actually paid for and 1,547 things real buyers wrote about their
own situation. Each market is tagged for what drives the purchase, how aware the buyer is
of her problem and of the solutions, how many times she has heard the claims before, and
which forms of persuasion the evidence supports for that market.</p>

<p>Books and buyer quotes are the source because they are what people spent money and
time on, rather than what they told a survey they wanted.</p>

<h2>What none of this can tell you</h2>

<ul>
  <li>It is one page. Your about page, your booking flow and your first call are outside it.</li>
  <li>It is a program reading text, not a person forming an impression. It is consistent
      rather than sensitive, and on any single site a human would disagree with it somewhere.</li>
  <li>It is a snapshot. A site scored in 2026 may have been rebuilt since.</li>
  <li>It says nothing about whether a coach is any good. It measures what a stranger meets.</li>
  <li>Referrals, DMs, stages and reputation are all invisible to it, and plenty of coaches
      fill a practice on those alone.</li>
</ul>

<h2>How the numbers get into a post</h2>

<p>They are recomputed from source rather than typed in. A script in the site's own repo
holds every figure the blog asserts, recalculates each one from the scorecard file and the
triggers dataset, and fails if a post and the data disagree. It has caught us out once
already, which is the only reason it is worth having.</p>

<p>If you want to see the scoring run on your own homepage, the
<a href="/website">website X-ray</a> uses the same ten checks against the same corpus.</p>

<h2>Two counts you will see, and why they differ</h2>

<p>The <a href="/about">about page</a> shows a live counter of websites read, and it goes up
by one every time somebody runs the X-ray. The 10,954 on this page and in every post is the
scored corpus, fixed when the scoring was run, so that a figure quoted in a post stays
checkable. Quote 10,954 if you quote anything.</p>

<h2>How to cite this</h2>

<p>You are welcome to quote any figure on this site, with a link back to this page so your
readers can check the method. A plain form that works for most publications:</p>

<p class="gb-cite">Poole, D. (2026). <i>How we scored 10,954 coaching websites.</i> Going
Beyond The Illusion, David Poole and Associates.
<a href="https://goingbeyondtheillusion.com/methodology">goingbeyondtheillusion.com/methodology</a></p>

<p>If you want a figure that is not on the blog, or the breakdown for one niche, email
<a href="mailto:david@goingbeyondtheillusion.com">david@goingbeyondtheillusion.com</a> and
say what you are writing. The raw scorecard is not published, because it names 10,954
coaches by domain and the point was never to rank individuals.</p>
"""
    return shell(body, "How we scored 10,954 coaching websites",
                 "The corpus behind every figure on this blog: 12,294 domains attempted, "
                 "10,954 scored on ten things, and what the scoring cannot see.",
                 path="/methodology", extra_head=_methodology_schema())


def _methodology_schema():
    """The two datasets, declared as datasets.

    A journalist or a model looking for something to cite reads this page as a methods note.
    Dataset markup is how a search engine knows it is one, and the creator ids point at the
    same Organization and Person every post already declares, so authorship joins up.
    """
    base = _brand.BASE_URL
    creator = {"@id": base + "/#organisation"}
    author = {"@id": base + "/#david"}
    return _brand._jsonld({"@context": "https://schema.org", "@graph": [
        {
            "@type": "Dataset",
            "@id": base + "/methodology#websites",
            "name": "Coaching website scorecard, 10,954 live homepages",
            "description": "12,294 coaching domains attempted, 10,954 loaded with readable "
                           "text and were scored 0 to 10 on ten criteria by a program reading "
                           "the homepage. Weighted average 3.65 out of 10.",
            "url": base + "/methodology",
            "creator": creator,
            "author": author,
            "temporalCoverage": "2026",
            "isAccessibleForFree": True,
            "variableMeasured": [
                "Five-second read", "Being specific", "Offer clarity", "Proof",
                "Lead capture", "Credibility", "Story", "Clear next step",
                "Technical health", "Pricing shown", "Overall score out of 10",
            ],
            "citation": "Poole, D. (2026). How we scored 10,954 coaching websites. "
                        "Going Beyond The Illusion. " + base + "/methodology",
        },
        {
            "@type": "Dataset",
            "@id": base + "/methodology#triggers",
            "name": "Coaching buying triggers, 117 niches and 918 sub-markets",
            "description": "117 coaching niches and 918 sub-markets, each tagged for what "
                           "drives the purchase, buyer awareness and persuasion type, built "
                           "from 2,004 books buyers paid for and 1,547 things buyers wrote.",
            "url": base + "/methodology",
            "creator": creator,
            "author": author,
            "temporalCoverage": "2026",
            "isAccessibleForFree": True,
            "citation": "Poole, D. (2026). How we scored 10,954 coaching websites. "
                        "Going Beyond The Illusion. " + base + "/methodology",
        },
    ]})


# ------------------------------------------------------------------- tiny markdown

IMAGE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "posts", "images")
IMAGE_URL = "/blog/images/"
_IMG_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
              ".webp": "image/webp", ".gif": "image/gif", ".svg": "image/svg+xml"}
_SIZES = {}


def image_size(name):
    """Intrinsic pixel size of a post image, read once and remembered.

    The numbers go on the tag as width and height. Without them the browser does not know
    how tall the picture will be until it arrives, so the text under it jumps when it does,
    and that jump is the thing Core Web Vitals measures and marks us down for.
    """
    if name in _SIZES:
        return _SIZES[name]
    size = None
    try:
        from PIL import Image
        with Image.open(os.path.join(IMAGE_DIR, name)) as im:
            size = im.size
    except Exception:
        # An unreadable or vector image simply goes out without dimensions rather than
        # taking the post down with it.
        size = None
    _SIZES[name] = size
    return size


def share_image(name):
    """Turn a front-matter `image:` into a path the share tags can use.

    A bare filename is one of ours in posts/images. Anything with a slash is taken as
    written, so a post can point at /angelo.png or at a full address. Empty stays empty
    and head_meta falls back to Angelo.
    """
    if not name:
        return ""
    if name.startswith(("http://", "https://", "/")):
        return name
    return IMAGE_URL + name


def _image_tag(alt, src):
    """A picture in a post. Alt text is required by the syntax, so it cannot be forgotten."""
    local = "/" not in src and "\\" not in src
    url = (IMAGE_URL + src) if local else src
    dims = ""
    if local:
        wh = image_size(src)
        if wh:
            dims = f' width="{wh[0]}" height="{wh[1]}"'
    # Lazy, because a picture below the fold should not hold up the words above it.
    return (f'<img src="{html.escape(url, quote=True)}" alt="{html.escape(alt, quote=True)}"'
            f'{dims} loading="lazy" decoding="async">')


_INLINE = (
    (re.compile(r"!\[([^\]]*)\]\(([^)\s]+)\)"), lambda m: _image_tag(m.group(1), m.group(2))),
    (re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)"), r'<a href="\2">\1</a>'),
    (re.compile(r"\*\*([^*]+)\*\*"), r"<strong>\1</strong>"),
    (re.compile(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])"), r"<em>\1</em>"),
    (re.compile(r"`([^`]+)`"), r"<code>\1</code>"),
)


def _inline(text):
    # Escaped first, always: a post file is ours, but the rule that nothing reaches the page
    # as markup unless a rule below puts it there is what makes that safe to keep saying.
    out = html.escape(text)
    for rx, rep in _INLINE:
        out = rx.sub(rep, out)
    return out


_ONLY_IMAGE = re.compile(r"^!\[[^\]]*\]\([^)\s]+\)$")


# A pipe table. Four posts shipped with one before anything here could read it, so the rows
# came out on the page as literal pipes and dashes. The rule row is what makes the row above
# it headings, and it is the only form a post uses.
_ROW = re.compile(r"^\|.*\|$")
_RULE = re.compile(r"^\|[\s:|-]+\|$")


def _cells(row):
    return [c.strip() for c in row.strip().strip("|").split("|")]


def table_html(rows):
    """Rows of a pipe table, in the order they were written.

    Cells go through the inline reader, so a figure in a table can still carry a link, and a
    ragged row is shown as written rather than padded to match the heading. Padding it would
    hide a typo in a post instead of showing it.
    """
    head, body = [], rows
    if len(rows) > 1 and _RULE.match(rows[1]):
        head, body = _cells(rows[0]), rows[2:]
    out = ['<div class="gb-scroll"><table>']
    if head:
        out.append("<tr>" + "".join(f"<th>{_inline(c)}</th>" for c in head) + "</tr>")
    for r in body:
        if _RULE.match(r):
            continue
        out.append("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in _cells(r)) + "</tr>")
    out.append("</table></div>")
    return "\n".join(out)


def markdown(src):
    """Enough markdown for a blog post and no more.

    Headings, paragraphs, bullet and numbered lists, blockquotes, horizontal rules, pipe
    tables, pictures, and the inline forms above. Everything is escaped before any tag is
    inserted, so a post file cannot inject HTML even though only we can write one.

    A line that is nothing but a picture becomes a <figure> rather than a paragraph with
    an image in it, because the prose column is measured for text and a picture in it
    comes out the width of a sentence.
    """
    out, lst, quote, table = [], None, False, None

    def close():
        nonlocal lst, quote, table
        if lst:
            out.append(f"</{lst}>")
            lst = None
        if quote:
            out.append("</blockquote>")
            quote = False
        if table is not None:
            out.append(table_html(table))
            table = None

    for line in src.splitlines():
        s = line.strip()
        if not s:
            close()
            continue
        if s.startswith("#"):
            close()
            level = min(len(s) - len(s.lstrip("#")), 3)
            out.append(f"<h{level}>{_inline(s.lstrip('#').strip())}</h{level}>")
        elif s in ("---", "***", "___"):
            close()
            out.append("<hr>")
        elif s.startswith(("- ", "* ")):
            if lst != "ul":
                close()
                out.append("<ul>")
                lst = "ul"
            out.append(f"<li>{_inline(s[2:])}</li>")
        elif re.match(r"^\d+\.\s", s):
            if lst != "ol":
                close()
                out.append("<ol>")
                lst = "ol"
            out.append(f"<li>{_inline(re.sub(r'^\d+\.\s', '', s))}</li>")
        elif s.startswith("> "):
            if not quote:
                close()
                out.append("<blockquote>")
                quote = True
            out.append(f"<p>{_inline(s[2:])}</p>")
        elif _ONLY_IMAGE.match(s):
            close()
            out.append(f"<figure>{_inline(s)}</figure>")
        elif _ROW.match(s):
            if table is None:
                close()
                table = []
            table.append(s)
        else:
            close()
            out.append(f"<p>{_inline(s)}</p>")
    close()
    return "\n".join(out)
