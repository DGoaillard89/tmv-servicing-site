#!/usr/bin/env python3
"""Static page builder for tmv-servicing.com.

Page bodies live in _src/ (pages) and _src/blog/ (posts). Each file starts with
an HTML comment holding JSON metadata:  <!--meta { ... } -->
This script wraps each body in the shared head/header/footer and writes the
finished HTML to the site root (or /blog/). It also writes sitemap.xml.

Run from anywhere:  python3 _tools/build.py

Scheduled publishing: every post has a "publish" datetime ("YYYY-MM-DD HH:MM",
Europe/London). Posts whose time hasn't come yet are queued: no HTML is written
for them and they appear nowhere (index, homepage, related blocks, sitemap).
Set BUILD_NOW="2027-01-15 12:00" (Europe/London) to pretend it's another time.
Standard library only, so the GitHub Action can run it on plain Python.
"""
import json
import os
import re
import html
import shutil
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "_src"
DOMAIN = "https://tmv-servicing.com"
BRAND = "TMV Servicing"
# Default sitemap <lastmod> for pages. Bump this when you change pages site-wide;
# a page can override it with "lastmod" in its meta. (Fixed, so a rebuild on
# another day doesn't pretend every page changed.)
TODAY = "2026-10-28"
LONDON = ZoneInfo("Europe/London")
OG_SRC = ROOT / "_og"            # per-post OG cards, rendered locally by _tools/og_post.py
OG_OUT = ROOT / "assets" / "og"  # only published posts' cards are copied here
DEFAULT_OG = "/assets/og-image.png"
PHONE = "020 3633 6064"
TEL = "tel:+442036336064"
FONTS = "https://fonts.googleapis.com/css2?family=DM+Mono:wght@400;500&family=Sora:wght@400;600;700;800&family=Source+Sans+3:ital,wght@0,400;0,600;0,700;1,400&display=swap"

LOGO_MARK = (
    '<svg viewBox="0 0 48 48"><path class="logo__cold" d="M11.01 33.5A15 15 0 0 1 20.12 11.51" />'
    '<path class="logo__hot" d="M27.88 11.51A15 15 0 0 1 36.99 33.5" />'
    '<path class="logo__needle" d="M24 26V14.2" /><circle class="logo__hub" cx="24" cy="26" r="4.4" />'
    '<circle class="logo__pin" cx="24" cy="26" r="1.6" /></svg>'
)

NAV = [
    ("servicing", "tmv-servicing.html", "Servicing"),
    ("installation", "tmv-installation.html", "Installation"),
    ("compliance", "tmv-compliance.html", "Compliance"),
    ("sectors", "sectors.html", "Sectors"),
    ("registers", "asset-registers.html", "Asset registers"),
    ("blog", "blog/", "Advice"),
]

# Service pages that posts can link back to
SERVICE_LINKS = {
    "servicing": ("tmv-servicing.html", "TMV servicing &amp; testing", "valve"),
    "installation": ("tmv-installation.html", "TMV installation &amp; replacement", "wrench"),
    "compliance": ("tmv-compliance.html", "TMV compliance guide", "shield"),
    "sectors": ("sectors.html", "Sectors we work in", "care"),
    "registers": ("asset-registers.html", "Asset registers &amp; reminders", "register"),
    "faqs": ("faqs.html", "TMV FAQs", "book"),
    "process": ("process.html", "How it works", "calendar"),
    "guide": ("htm-04-01-tmv-testing.html", "HTM 04-01 &amp; D 08 testing guide", "book"),
}


BUSINESS_REF = {
    "@type": "ProfessionalService", "@id": DOMAIN + "/#business", "name": BRAND, "url": DOMAIN + "/",
    "telephone": "+44 20 3633 6064",
    "address": {"@type": "PostalAddress", "streetAddress": "The Lightbox G16, 111 Power Road",
                "addressLocality": "London", "addressRegion": "Chiswick", "postalCode": "W4 5PY", "addressCountry": "GB"},
}


def build_now():
    """'Now' in Europe/London, or the BUILD_NOW override."""
    override = os.environ.get("BUILD_NOW", "").strip()
    if override:
        return datetime.strptime(override, "%Y-%m-%d %H:%M").replace(tzinfo=LONDON)
    return datetime.now(LONDON)


def london_dt(value, default_time="09:00"):
    """'YYYY-MM-DD HH:MM' or 'YYYY-MM-DD' (Europe/London) -> aware datetime."""
    value = value.strip()
    if len(value) == 10:
        value += " " + default_time
    return datetime.strptime(value, "%Y-%m-%d %H:%M").replace(tzinfo=LONDON)


def icon(name, prefix):
    return f'<svg class="icon" aria-hidden="true"><use href="{prefix}assets/icons.svg#{name}" /></svg>'


def parse(path):
    text = path.read_text()
    m = re.match(r"\s*<!--meta(.*?)-->\s*", text, re.S)
    if not m:
        raise SystemExit(f"No meta block in {path}")
    meta = json.loads(m.group(1))
    meta["body"] = text[m.end():]
    meta["src"] = path
    return meta


def nice_date(iso):
    d = date.fromisoformat(iso)
    return f"{d.day} {d.strftime('%B %Y')}"


def ld(obj):
    return '<script type="application/ld+json">\n' + json.dumps(obj, indent=2, ensure_ascii=False) + "\n</script>"


def org():
    return {"@type": "Organization", "name": BRAND, "url": DOMAIN + "/",
            "logo": {"@type": "ImageObject", "url": DOMAIN + "/assets/apple-touch-icon.png", "width": 180, "height": 180}}


def breadcrumbs(crumbs):
    items = [{"@type": "ListItem", "position": i + 1, "name": html.unescape(n), "item": DOMAIN + u}
             for i, (n, u) in enumerate(crumbs)]
    return {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": items}


def faq_schema(body):
    qas = re.findall(r"<summary>(.*?)</summary>\s*<div>(.*?)</div>\s*</details>", body, re.S)
    strip = lambda s: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", s))).strip()
    return {"@context": "https://schema.org", "@type": "FAQPage",
            "mainEntity": [{"@type": "Question", "name": strip(q),
                            "acceptedAnswer": {"@type": "Answer", "text": strip(a)}} for q, a in qas]}


def head(meta, prefix, schemas):
    url = DOMAIN + meta["url"]
    og_type = "article" if meta.get("post") else "website"
    t = meta["title"]
    d = meta["description"]
    blocks = "\n  ".join(ld(s) for s in schemas)
    extra = ""
    if meta.get("post"):
        extra = (f'\n  <meta property="article:published_time" content="{meta["published_iso"]}" />'
                 f'\n  <meta property="article:modified_time" content="{meta["modified_iso"]}" />')
    og_image = DOMAIN + meta.get("og_image", DEFAULT_OG)
    og_alt = html.escape(html.unescape(meta["title_h1"])) if meta.get("og_image") else \
        "TMV Servicing: thermostatic mixing valve testing, servicing and installation"
    robots = '\n  <meta name="robots" content="noindex" />' if meta.get("noindex") else ""
    return f"""<!doctype html>
<html lang="en-GB">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <script>document.documentElement.classList.add("js")</script>
  <title>{t}</title>
  <meta name="description" content="{d}" />{robots}
  <link rel="canonical" href="{url}" />
  <meta property="og:site_name" content="{BRAND}" />
  <meta property="og:locale" content="en_GB" />
  <meta property="og:type" content="{og_type}" />
  <meta property="og:title" content="{meta.get('og_title', t)}" />
  <meta property="og:description" content="{d}" />
  <meta property="og:url" content="{url}" />
  <meta property="og:image" content="{og_image}" />
  <meta property="og:image:width" content="1200" />
  <meta property="og:image:height" content="630" />
  <meta property="og:image:alt" content="{og_alt}" />{extra}
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:title" content="{meta.get('og_title', t)}" />
  <meta name="twitter:description" content="{d}" />
  <meta name="twitter:image" content="{og_image}" />
  <meta name="theme-color" content="#13202c" />
  <link rel="icon" href="{prefix}assets/favicon.svg" type="image/svg+xml" />
  <link rel="apple-touch-icon" href="{prefix}assets/apple-touch-icon.png" />
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="{FONTS}" rel="stylesheet" />
  <link rel="stylesheet" href="{prefix}styles.css" />
  {blocks}
</head>"""


def header(prefix, active):
    links = "\n".join(
        f'        <a href="{prefix}{href}" data-nav="{key}">{label}</a>' for key, href, label in NAV)
    return f"""  <a class="skip" href="#main">Skip to content</a>

  <header class="site-header">
    <div class="wrap">
      <a class="logo" href="{prefix or './'}" aria-label="{BRAND} home">
        <span class="logo__mark" aria-hidden="true">{LOGO_MARK}</span>
        <span class="logo__text"><span class="logo__tmv">TMV</span><span class="logo__svc">Servicing</span></span>
      </a>

      <button class="nav-toggle" type="button" aria-label="Menu" aria-expanded="false" aria-controls="site-nav">
        <svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16" /></svg>
      </button>

      <nav class="nav" id="site-nav" aria-label="Main">
{links}
      </nav>

      <div class="header-cta">
        <a class="header-phone" href="{TEL}" aria-label="Call {PHONE}">
          {icon('phone', prefix)}
          <span>{PHONE}</span>
        </a>
        <button class="btn btn--hot" type="button" data-open-enquiry>Get a quote</button>
      </div>
    </div>
  </header>"""


def footer(prefix):
    p = prefix
    home = p or "./"
    return f"""  <footer class="site-footer on-dark">
    <div class="wrap">
      <div class="footer-grid">
        <div>
          <a class="logo" href="{home}" aria-label="{BRAND} home">
            <span class="logo__mark" aria-hidden="true">{LOGO_MARK}</span>
            <span class="logo__text"><span class="logo__tmv">TMV</span><span class="logo__svc">Servicing</span></span>
          </a>
          <p class="footer-blurb">Thermostatic mixing valve servicing, testing and installation. Nationwide, specialising in London and the Home Counties.</p>
        </div>
        <div>
          <h4>Services</h4>
          <ul>
            <li><a href="{p}tmv-servicing.html">TMV servicing</a></li>
            <li><a href="{p}tmv-installation.html">Installation &amp; replacement</a></li>
            <li><a href="{p}tmv-compliance.html">TMV compliance</a></li>
            <li><a href="{p}asset-registers.html">Asset registers &amp; reminders</a></li>
            <li><a href="{p}htm-04-01-tmv-testing.html">HTM 04-01 &amp; D 08 testing guide</a></li>
          </ul>
        </div>
        <div>
          <h4>Company</h4>
          <ul>
            <li><a href="{p}about.html">About us</a></li>
            <li><a href="{p}sectors.html">Sectors</a></li>
            <li><a href="{p}areas/">Areas we cover</a></li>
            <li><a href="{p}process.html">How it works</a></li>
            <li><a href="{p}faqs.html">FAQs</a></li>
            <li><a href="{p}blog/">Advice &amp; blog</a></li>
            <li><a href="{p}privacy.html">Privacy notice</a></li>
          </ul>
        </div>
        <div>
          <h4>Get in touch</h4>
          <address>The Lightbox G16, 111 Power Road<br />Chiswick, London W4 5PY</address>
          <a class="footer-phone" href="{TEL}">{PHONE}</a>
          <p style="margin-top:16px"><button class="btn btn--light" type="button" data-open-enquiry>Request a quote</button></p>
        </div>
      </div>
      <div class="footer-bottom">
        <p>&copy; <span data-year>2026</span> {BRAND}. All rights reserved. <button class="footer-cookie" type="button" data-cookie-settings hidden>Cookie settings</button></p>
        <p>Nationwide TMV servicing, specialising in London &amp; the Home Counties.</p>
      </div>
    </div>
  </footer>

  <div class="mobile-bar">
    <a href="{TEL}">{icon('phone', p)} Call us</a>
    <button type="button" data-open-enquiry>Get a quote</button>
  </div>

  <script src="{p}consent.js" defer></script>
  <script src="{p}script.js" defer></script>
  <script src="{p}enquiry.js" defer></script>
</body>
</html>
"""


def post_card(post, prefix):
    return f"""<a class="post-card" href="{prefix}blog/{post['slug']}.html">
            <time datetime="{post['date']}">{nice_date(post['date'])}</time>
            <h3>{post['title_h1']}</h3>
            <p>{post['excerpt']}</p>
            <span class="link-arrow">Read the article {icon('arrow', prefix)}</span>
          </a>"""


def related_block(posts, prefix, tag, heading="Related articles", exclude=None, limit=3, tags=None):
    """Pick the best-matching posts from the full set.

    Score: 3 if the post's primary tag is the wanted tag, +1 for every other
    shared tag. Ties go to the newest post. Posts that share nothing fill any
    remaining slots, newest first.
    """
    wanted = tags or [tag]

    def score(p):
        ptags = p.get("tags", [])
        s = 3 if ptags and ptags[0] == wanted[0] else 0
        s += sum(1 for t in ptags if t in wanted)
        return s

    pool = [p for p in posts if p["slug"] != exclude]  # posts are newest first
    chosen = sorted(pool, key=lambda p: -score(p))[:limit]
    if not chosen:
        return ""
    cards = "\n          ".join(post_card(p, prefix) for p in chosen)
    return f"""<section class="section section--stone" aria-labelledby="related-heading">
      <div class="wrap">
        <div class="section-head section-head--row">
          <div>
            <span class="eyebrow">From the blog</span>
            <h2 id="related-heading">{heading}</h2>
          </div>
          <a class="link-arrow" href="{prefix}blog/">All articles {icon('arrow', prefix)}</a>
        </div>
        <div class="post-grid">
          {cards}
        </div>
      </div>
    </section>"""


def gauge(angle, readout, caption):
    dial = (Path(__file__).parent / "gauge-dial.svg").read_text()
    return f"""<div class="gauge" aria-hidden="true">
            <svg viewBox="0 24 400 300" width="400" height="300">
{dial}
<path class="gauge__needle" style="--angle:{angle}deg" d="M200 210V126" />
<circle cx="200" cy="210" r="14" fill="#13202c" /><circle cx="200" cy="210" r="5" fill="#fff" />
<text class="gauge__readout" x="200" y="282" text-anchor="middle">{readout}</text>
<text class="gauge__caption" x="200" y="312" text-anchor="middle">{caption}</text>
            </svg>
          </div>"""


def expand(body, posts, prefix, meta):
    body = re.sub(r"\{\{gauge:([-\d.]+):([^:}]+):([^}]+)\}\}", lambda m: gauge(*m.groups()), body)
    body = body.replace("{{P}}", prefix)
    body = re.sub(r"\{\{icon:([\w-]+)\}\}", lambda m: icon(m.group(1), prefix), body)
    body = body.replace("{{PHONE}}", PHONE).replace("{{TEL}}", TEL)
    by_slug = {p["slug"]: p for p in posts}

    def postlink(m):
        if m.group(1) in QUEUED:  # exists but not published yet: plain text, links itself once it's live
            return QUEUED[m.group(1)]["title_h1"]
        if m.group(1) not in by_slug:  # never link to a post that doesn't exist
            raise SystemExit(f"{{{{postlink:{m.group(1)}}}}}: no such post")
        p = by_slug[m.group(1)]
        return f'<a href="{prefix}blog/{p["slug"]}.html">{p["title_h1"]}</a>'
    body = re.sub(r"\{\{postlink:([\w-]+)\}\}", postlink, body)
    body = re.sub(r"\{\{related:(\w+)\}\}", lambda m: related_block(posts, prefix, m.group(1)), body)
    body = body.replace("{{latest_posts}}", related_block(posts, prefix, "__none__", "Latest advice"))
    if "{{post_list}}" in body:
        items = "\n".join(
            f"""          <li><a href="{p['slug']}.html"><time datetime="{p['date']}">{nice_date(p['date'])}</time><h2>{p['title_h1']}</h2><p>{p['excerpt']}</p></a></li>"""
            for p in posts)
        body = body.replace("{{post_list}}", items)
    return body


def page_hero_crumbs(crumbs, prefix):
    out = []
    for i, (name, url) in enumerate(crumbs):
        if i == len(crumbs) - 1:
            out.append(f'<li aria-current="page">{name}</li>')
        else:
            href = prefix + url.lstrip("/") if url != "/" else (prefix or "./")
            if prefix == "/" and url == "/":
                href = "/"
            out.append(f'<li><a href="{href}">{name}</a></li>')
    return '<ol class="crumbs">' + "".join(out) + "</ol>"


def render(meta, posts):
    prefix = meta.get("prefix", "")
    schemas = list(meta.get("schemas", []))
    crumbs = meta.get("crumbs")
    if crumbs:
        schemas.append(breadcrumbs(crumbs))
    if meta.get("service"):
        s = meta["service"]
        schemas.insert(0, {"@context": "https://schema.org", "@type": "Service", "name": s["name"],
                           "serviceType": s.get("type", s["name"]), "description": s["description"],
                           "url": DOMAIN + meta["url"], "provider": BUSINESS_REF,
                           "areaServed": s.get("area") or [{"@type": "Country", "name": "United Kingdom"},
                                                           {"@type": "Place", "name": "London"},
                                                           {"@type": "Place", "name": "Home Counties"}]})
    body = expand(meta["body"], posts, prefix, meta)
    if meta.get("faq"):
        schemas.append(faq_schema(body))
    if meta.get("post"):
        schemas.insert(0, {
            "@context": "https://schema.org", "@type": "BlogPosting",
            "headline": html.unescape(meta["title_h1"]), "description": html.unescape(meta["description"]),
            "datePublished": meta["published_iso"], "dateModified": meta["modified_iso"],
            "author": org(), "publisher": org(),
            "image": DOMAIN + meta.get("og_image", DEFAULT_OG),
            "mainEntityOfPage": {"@type": "WebPage", "@id": DOMAIN + meta["url"]}})
    if crumbs:
        body = body.replace("{{crumbs}}", page_hero_crumbs(crumbs, prefix))
    page = (head(meta, prefix, schemas) + "\n"
            + f'<body data-page="{meta.get("nav", "")}" data-root="{prefix}">\n'
            + header(prefix, meta.get("nav")) + "\n\n  <main id=\"main\">\n"
            + body.rstrip() + "\n  </main>\n\n" + footer(prefix))
    return page


def post_body(meta, posts):
    """Wrap a post's article HTML in the standard post layout."""
    prefix = "../"
    links = "".join(
        f'<li><a href="{prefix}{SERVICE_LINKS[k][0]}">{SERVICE_LINKS[k][1]}</a></li>' for k in meta.get("services", []))
    hero = f"""    <section class="page-hero on-dark">
      <div class="wrap">
        <div>
          {{{{crumbs}}}}
          <span class="eyebrow">{meta.get('kicker', 'Advice')}</span>
          <h1>{meta['title_h1']}</h1>
          <p class="page-hero__lede">{meta['description']}</p>
          <p class="post-meta"><span>By {BRAND}</span><time datetime="{meta['published_iso']}">{nice_date(meta['date'])}</time><span>{meta['read']} min read</span></p>
        </div>
      </div>
    </section>

    <section class="section">
      <div class="wrap post-layout">
        <article class="article">
{meta['body'].strip()}

          <div class="post-cta">
            <h2>{meta.get('cta_title', 'Want us to take a look at your valves?')}</h2>
            <p>{meta.get('cta_text', "Tell us roughly how many TMVs you've got and where you are. We'll come back with a clear, fixed quote.")}</p>
            <div class="actions">
              <button class="btn btn--hot" type="button" data-open-enquiry="{meta.get('topic', 'TMV servicing')}">Get a quote</button>
              <a class="btn btn--line" href="{{{{TEL}}}}">Call {{{{PHONE}}}}</a>
            </div>
          </div>
        </article>

        <aside class="post-aside" aria-label="Related">
          <div class="contact-panel on-dark">
            <h3>Talk to an engineer</h3>
            <p>Questions about your valves? Give us a ring, we're happy to help.</p>
            <a class="big-phone" href="{{{{TEL}}}}">{{{{PHONE}}}}</a>
            <button class="btn btn--hot" type="button" data-open-enquiry="{meta.get('topic', 'TMV servicing')}">Request a quote</button>
          </div>
          <div class="aside-links">
            <h3>Related services</h3>
            <ul>{links}</ul>
          </div>
        </aside>
      </div>
    </section>

    {{{{related:{meta['tags'][0]}:{meta['slug']}}}}}
"""
    return hero


QUEUED = {}  # slug -> meta for posts whose publish time hasn't come yet


def unlink_queued(page_html):
    """Belt and braces: turn any hard-coded link to a queued post into plain text."""
    def fix(m):
        print(f"  note: unlinked queued post {m.group(2)} (it links itself once published)")
        return m.group(3)
    for slug in QUEUED:
        page_html = re.sub(r'<a href="([^"]*?)blog/(' + re.escape(slug) + r')\.html"[^>]*>(.*?)</a>', fix, page_html,
                           flags=re.S)
        page_html = re.sub(r'<a href="(\.?/?)(' + re.escape(slug) + r')\.html"[^>]*>(.*?)</a>', fix, page_html,
                           flags=re.S)
    return page_html


def linked_post_dates(page_html, posts):
    """Dates of published posts a rendered page links to (for an honest sitemap lastmod)."""
    by_slug = {p["slug"]: p for p in posts}
    slugs = set(re.findall(r'href="[^"]*?blog/([\w-]+)\.html"', page_html))
    slugs |= set(re.findall(r'href="([\w-]+)\.html"', page_html))  # relative links on /blog/ pages
    return [by_slug[s]["date"] for s in slugs if s in by_slug]


def main():
    now = build_now()
    print(f"Build time (Europe/London): {now:%Y-%m-%d %H:%M}" + (" [BUILD_NOW]" if os.environ.get("BUILD_NOW") else ""))
    posts = []
    for f in sorted((SRC / "blog").glob("*.html")):
        m = parse(f)
        if "publish" not in m:
            raise SystemExit(f"{f.name}: needs a \"publish\": \"YYYY-MM-DD HH:MM\" (Europe/London)")
        pub = london_dt(m["publish"])
        upd = m.get("updated", m["publish"][:10])
        mod = pub if upd == m["publish"][:10] else london_dt(upd)
        m["date"] = pub.date().isoformat()
        m["updated"] = mod.date().isoformat()
        m["published_iso"] = pub.isoformat()
        m["modified_iso"] = mod.isoformat()
        m["pub_dt"] = pub
        m["post"] = True
        m["prefix"] = "../"
        m["url"] = f"/blog/{m['slug']}.html"
        m["out"] = f"blog/{m['slug']}.html"
        m["nav"] = "blog"
        m.setdefault("title_h1", m["title"])
        words = len(re.sub(r"<[^>]+>", " ", m["body"]).split())
        m["words"] = words
        m["read"] = max(3, round(words / 220))
        m["crumbs"] = [["Home", "/"], ["Advice", "/blog/"], [m.get("crumb", m["title"]), m["url"]]]
        if pub <= now:
            posts.append(m)
        else:
            QUEUED[m["slug"]] = m
    posts.sort(key=lambda p: (p["pub_dt"], p.get("seq", 0)), reverse=True)

    # Per-post OG cards: copy published posts' cards from _og/ into assets/og/.
    # A missing card (e.g. in CI, which has no Chrome) falls back to the default image.
    OG_OUT.mkdir(parents=True, exist_ok=True)
    wanted_og = set()
    for m in posts:
        src = OG_SRC / f"{m['slug']}.png"
        if src.exists():
            dest = OG_OUT / src.name
            if not dest.exists() or dest.read_bytes() != src.read_bytes():
                shutil.copyfile(src, dest)
            wanted_og.add(src.name)
            m["og_image"] = f"/assets/og/{src.name}"
    for f in OG_OUT.glob("*.png"):
        if f.name not in wanted_og:
            f.unlink()
    if not any(OG_OUT.iterdir()):
        OG_OUT.rmdir()

    # Remove generated post pages that shouldn't exist (queued, renamed or deleted posts)
    live = {Path(m["out"]).name for m in posts} | {"index.html"}
    for f in (ROOT / "blog").glob("*.html"):
        if f.name not in live:
            print(f"  removed {f.relative_to(ROOT)} (not published)")
            f.unlink()

    pages = [parse(f) for f in sorted(SRC.glob("*.html"))]
    pages += [parse(f) for f in sorted((SRC / "areas").glob("*.html"))]  # /areas/ hub + area pages
    built = []
    for m in pages:
        out = ROOT / m["out"]
        out.parent.mkdir(parents=True, exist_ok=True)
        page_html = unlink_queued(render(m, posts))
        out.write_text(page_html)
        # lastmod moves on when a newly published post appears on the page (index, homepage, related blocks)
        m["lastmod_eff"] = max([m.get("lastmod", TODAY)] + linked_post_dates(page_html, posts))
        built.append(m)

    for m in posts:
        m_body = post_body(m, posts)
        # related block for posts: same tag, excluding itself
        m_body = re.sub(r"\{\{related:(\w+):([\w-]+)\}\}",
                        lambda x: related_block(posts, "../", x.group(1), "Keep reading", exclude=x.group(2),
                                                tags=m.get("tags")), m_body)
        m2 = dict(m, body=m_body)
        (ROOT / m["out"]).write_text(unlink_queued(render(m2, posts)))
        print(f"post {m['slug']}: {m['words']} words")
    for m in sorted(QUEUED.values(), key=lambda p: p["pub_dt"]):
        print(f"queued {m['slug']}: publishes {m['publish']} ({m['words']} words)")

    # sitemap
    urls = []
    for m in built:
        if m.get("noindex"):
            continue
        urls.append((DOMAIN + m["url"], m["lastmod_eff"]))
    for m in posts:
        urls.append((DOMAIN + m["url"], m["updated"]))
    xml = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    xml += [f"  <url><loc>{u}</loc><lastmod>{d}</lastmod></url>" for u, d in urls]
    xml.append("</urlset>")
    (ROOT / "sitemap.xml").write_text("\n".join(xml) + "\n")
    print(f"Built {len(built)} pages, {len(posts)} posts ({len(QUEUED)} queued), sitemap with {len(urls)} URLs")


if __name__ == "__main__":
    main()
