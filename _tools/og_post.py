#!/usr/bin/env python3
"""Render a 1200x630 Open Graph card for blog posts into _og/<slug>.png.

Run LOCALLY when you write a post (needs Google Chrome), then commit the PNG:
    python3 _tools/og_post.py <slug> [<slug> ...]
    python3 _tools/og_post.py --missing     # every post without a card yet
The build copies cards for published posts into assets/og/. CI never runs this;
a post without a card just uses the default assets/og-image.png.
"""
import html
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

CARD = """<!doctype html><html><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=DM+Mono:wght@500&family=Sora:wght@500;700&family=Source+Sans+3:wght@400;600&display=swap" rel="stylesheet">
<style>
html{background:#13202c}
body{margin:1px 0 0 1px;width:1200px;height:630px;background:#13202c;color:#fff;font-family:"Source Sans 3",sans-serif;position:relative;overflow:hidden}
.brand{position:absolute;left:88px;top:66px;display:flex;align-items:center;gap:16px}
.brand svg{width:62px;height:62px}
.brand b{font-family:Sora;font-weight:700;font-size:34px;letter-spacing:-1px}
.brand b span{font-weight:500;color:#c9d3dc}
.kicker{position:absolute;left:88px;top:178px;font-family:"DM Mono";font-size:26px;letter-spacing:2px;text-transform:uppercase;color:#e7783a}
h1{position:absolute;left:88px;top:222px;width:1000px;margin:0;font-family:Sora;font-weight:700;font-size:{size}px;line-height:1.12;letter-spacing:-1.5px}
.foot{position:absolute;left:88px;top:492px;font-family:"DM Mono";font-size:26px;color:#9fbbdc}
.bar{position:absolute;left:0;width:1200px;top:566px;height:64px;background:linear-gradient(90deg,#2b64a8 0%,#9fbbdc 44%,#ece6dc 50%,#eebd9c 56%,#c4531c 100%)}
.bar:after{content:"";position:absolute;inset:0;background:repeating-linear-gradient(90deg,transparent 0 22px,rgba(19,32,44,.35) 22px 24px)}
</style></head><body>
<div class="brand"><svg viewBox="0 0 48 48"><path d="M11.01 33.5A15 15 0 0 1 20.12 11.51" fill="none" stroke="#5b93d6" stroke-width="5" stroke-linecap="round"/><path d="M27.88 11.51A15 15 0 0 1 36.99 33.5" fill="none" stroke="#e7783a" stroke-width="5" stroke-linecap="round"/><path d="M24 26V14.2" stroke="#fff" stroke-width="3.6" stroke-linecap="round"/><circle cx="24" cy="26" r="4.4" fill="#fff"/><circle cx="24" cy="26" r="1.6" fill="#13202c"/></svg><b>TMV <span>Servicing</span></b></div>
<div class="kicker">{kicker}</div>
<h1>{title}</h1>
<div class="foot">tmv-servicing.com/blog</div>
<div class="bar"></div></body></html>"""


def meta_for(slug):
    text = (ROOT / "_src" / "blog" / f"{slug}.html").read_text()
    return json.loads(re.match(r"\s*<!--meta(.*?)-->", text, re.S).group(1))


def render(slug):
    m = meta_for(slug)
    title = m.get("title_h1", m["title"])
    size = 64 if len(html.unescape(title)) <= 52 else 56
    card = CARD.replace("{size}", str(size)).replace("{kicker}", m.get("kicker", "Advice")).replace("{title}", title)
    out = ROOT / "_og" / f"{slug}.png"
    out.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "card.html"
        page.write_text(card)
        subprocess.run([CHROME, "--headless=new", "--hide-scrollbars", "--force-device-scale-factor=1",
                        "--window-size=1200,800", "--virtual-time-budget=4000", f"--screenshot={out}",
                        page.as_uri()], check=True, capture_output=True)
    # Headless Chrome's viewport is shorter than its window, so shoot tall and crop the card out.
    # (sips treats a 0,0 offset as "centre", hence the 1px body margin and the 1,1 offset.)
    subprocess.run(["sips", "-c", "630", "1200", "--cropOffset", "1", "1", str(out)], check=True, capture_output=True)
    print(f"wrote {out.relative_to(ROOT)}")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args == ["--missing"]:
        args = [f.stem for f in sorted((ROOT / "_src" / "blog").glob("*.html"))
                if not (ROOT / "_og" / f"{f.stem}.png").exists()]
    if not args:
        raise SystemExit(__doc__)
    for slug in args:
        render(slug)
