#!/usr/bin/env python3
# Copyright (C) 2026 Phillip M. Sullivan. All rights reserved. Part of Tacheo (proprietary).
# Caver News for the Tacheo phone app's landing page (Sully, 29 Nov 2026, 11:42: "a more professional landing page for the app ... with
# caver news on it too in the background"). A phone page can't read other sites' feeds (no CORS), so this runs on GitHub's machines every
# few hours (.github/workflows/news.yml) and writes news.json beside index.html. Same sources and rules as Topside's CaverNews.cs: the NSS,
# the caving bodies and press, and five news searches; caving stories only; NSS first, one per caving body, then the press; no source more
# than 3; no story twice. Headlines, sources, dates and links only (plus the story's own picture address) - no article text.
import json, re, sys, html, datetime as dt, urllib.request, urllib.parse, email.utils, concurrent.futures as cf

UA = {"User-Agent": "Mozilla/5.0 (Tacheo caver news; +https://p0sull02.github.io/cartotable-app/)"}
def gn(q): return "https://news.google.com/rss/search?q=" + urllib.parse.quote(q + " when:30d") + "&hl=en-US&gl=US&ceid=US:en"
FEEDS = [
    ("https://british-caving.org.uk/feed/", "British Caving Association", False),
    ("https://www.descentmagazine.co.uk/feed/", "Descent", False),
    ("https://nckri.org/feed/", "NCKRI", False),
    ("https://caves.org.au/feed", "Australian Speleological Federation", False),
    ("https://www.batcon.org/feed/", "Bat Conservation International", True),
    ("https://www.sci.news/archaeology/feed", "Sci.News", True),
    (gn('"cave rescue" OR "cave rescuers" OR "trapped in a cave"'), None, True),
    (gn('"cave diving" OR "cave diver" OR "cave divers"'), None, True),
    (gn('speleology OR speleologist OR speleologists OR spelunking OR "caving club" OR "grotto" cavers'), None, True),
    (gn('"cave explorers" OR "newly discovered cave" OR "cave system" explored OR "longest cave" OR "deepest cave"'), None, True),
    (gn('"Mammoth Cave" OR "Carlsbad Caverns" OR "Lechuguilla" OR "cave survey" OR "cave map"'), None, True),
]
NSS_POSTS = "https://caves.org/wp-json/wp/v2/posts?per_page=8&_fields=title,link,date,jetpack_featured_media_url"
NSS_FEED = "https://caves.org/feed/"
CAVE = re.compile(r"\b(caves?|cavers?|caverns?|speleo\w*|spelunk\w*|grottos?|karst|sinkholes?|cave-?div\w*|stalact\w*|stalagm\w*)\b", re.I)
NOTCAVING = re.compile(r"\b(man ?caves?|cav(e|es|ed|ing) (in|to|on|under|over)\b(?! (a|the|an) cave)|caved|caving (to|in|on|under) (pressure|demands|trump|biden|china|iran|russia|critics))", re.I)
NOTNEWS = re.compile(r"\b(GTA|video ?games?|gaming|steam|xbox|playstation|nintendo|minecraft|fortnite|achievements?|walkthrough|recipe|dining|restaurant|lodge)\b", re.I)
def about_caves(t): return not NOTCAVING.search(t) and not NOTNEWS.search(t) and (CAVE.search(t) or re.search(r"\bcaving (club|trip|expedition|community|rescue|accident|group|season|team)s?\b", t, re.I))
STOP = set("the a an of to in on for and at from with by after as is its new set".split())
def words(t):
    out = []
    for w in re.findall(r"[a-z0-9]+", (t or "").lower()):
        if w in STOP: continue
        if len(w) > 4 and w.endswith("s"): w = w[:-1]
        if w not in out: out.append(w)
    return out

def get(url, n=1_500_000):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=20) as r: return r.read(n).decode("utf-8", "replace")
def text(s): return html.unescape(re.sub(r"<[^>]+>", "", s or "")).strip()
def tag(s, t):
    m = re.search(r"<" + t + r"\b[^>]*>(.*?)</" + t + ">", s, re.S | re.I)
    if not m: return ""
    v = m.group(1); c = re.match(r"\s*<!\[CDATA\[(.*?)\]\]>\s*$", v, re.S)
    return c.group(1) if c else v
def when(s):
    try: return email.utils.parsedate_to_datetime(s).astimezone(dt.timezone.utc)
    except Exception: pass
    try: return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(dt.timezone.utc)
    except Exception: return None

def rss(url, source, filt):
    out = []
    try: x = get(url)
    except Exception as e: print("skip", source or url[:60], e, file=sys.stderr); return out
    for it in re.findall(r"<item\b.*?</item>", x, re.S | re.I):
        t = text(tag(it, "title")); l = text(tag(it, "link")); src = source
        if not t or not l: continue
        if source is None:   # Google News: "Headline - Paper"
            s2 = text(tag(it, "source"))
            if s2: src = s2; t = re.sub(r"\s+-\s+" + re.escape(s2) + r"\s*$", "", t)
            else: src = "News"
        if filt and not about_caves(t): continue
        img = ""
        m = re.search(r"<(?:media:content|media:thumbnail|enclosure)\b[^>]*\burl=\"([^\"]+)\"", it, re.I)
        if m: img = html.unescape(m.group(1))
        out.append({"title": t, "link": l, "source": src, "when": when(text(tag(it, "pubDate"))), "nss": False, "image": img})
    return out

def nss():
    out = []
    try:
        for p in json.loads(get(NSS_POSTS)):
            out.append({"title": text(p["title"]["rendered"]), "link": p["link"], "source": "NSS", "when": when(p["date"] + "Z"), "nss": True, "image": p.get("jetpack_featured_media_url") or ""})
    except Exception as e:
        print("NSS posts:", e, file=sys.stderr)
        for i in rss(NSS_FEED, "NSS", False): i["nss"] = True; out.append(i)
    return out

BADIMG = re.compile(r"(google|gstatic)\.com/.*(logo|news_)|/favicon|googleusercontent\.com|gstatic\.com", re.I)
def picture(n):
    if n["image"] and not BADIMG.search(n["image"]): return n
    n["image"] = ""
    if "news.google.com" in n["link"]: return n   # its page is Google's, not the story's
    try:
        h = get(n["link"], 400_000)
        m = re.search(r"<meta[^>]+(?:property|name)=[\"'](?:og:image|twitter:image)[\"'][^>]*content=[\"']([^\"']+)", h, re.I) or \
            re.search(r"<meta[^>]+content=[\"']([^\"']+)[\"'][^>]*(?:property|name)=[\"'](?:og:image|twitter:image)", h, re.I)
        if m:
            u = html.unescape(m.group(1)); u = "https:" + u if u.startswith("//") else u
            if u.startswith("https://") and not BADIMG.search(u): n["image"] = u
    except Exception: pass
    return n

def main(out_path):
    now = dt.datetime.now(dt.timezone.utc)
    with cf.ThreadPoolExecutor(8) as ex:
        f_nss = ex.submit(nss); parts = list(ex.map(lambda f: rss(*f), FEEDS))
        n_list = f_nss.result()
    press = [i for p in parts for i in p]
    age = lambda i: (now - i["when"]).total_seconds() / 86400 if i["when"] else 999
    keep, per = [], {}
    def dup(n):
        a = words(n["title"])
        if len(a) < 3: return True
        for k in keep:
            b = words(k["title"]); both = sum(1 for w in a if w in b)
            if both >= 3 and both >= 0.5 * min(len(a), len(b)): return True
        return False
    def take(n, cap):
        c = per.get(n["source"], 0)
        if c >= cap or dup(n): return False
        per[n["source"]] = c + 1; keep.append(n); return True
    for n in sorted(n_list, key=lambda i: i["when"] or now, reverse=True):
        if len(keep) >= 3: break
        take(n, 3)
    bodies = {f[1] for f in FEEDS if f[1]}
    groups = {}
    for i in press:
        if i["source"] in bodies and age(i) < 120: groups.setdefault(i["source"], []).append(i)
    for src, g in sorted(groups.items(), key=lambda kv: min(age(i) for i in kv[1])):
        for n in sorted(g, key=lambda i: i["when"] or now, reverse=True):
            if take(n, 1): break
    for n in sorted([i for i in press if i["source"] not in bodies and age(i) < 45], key=lambda i: i["when"] or now, reverse=True):
        if len(keep) >= 16: break
        take(n, 3)
    keep.sort(key=lambda i: i["when"] or now, reverse=True)
    with cf.ThreadPoolExecutor(8) as ex: keep = list(ex.map(picture, keep))
    if not keep:
        print("no stories - keeping the old news.json", file=sys.stderr); return 1
    doc = {"about": "Caver News for the Tacheo app: headlines and links from the NSS, caving bodies and the press. Built by tools/news/build_news.py.",
           "updated": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
           "items": [{"title": i["title"], "link": i["link"], "source": i["source"], "when": i["when"].strftime("%Y-%m-%dT%H:%M:%SZ") if i["when"] else "", "nss": i["nss"], "image": i["image"]} for i in keep]}
    old = None
    try: old = json.load(open(out_path))
    except Exception: pass
    if old and old.get("items") == doc["items"]: print("unchanged"); return 0
    json.dump(doc, open(out_path, "w"), ensure_ascii=False, indent=1); print(len(keep), "stories,", sum(1 for i in keep if i["image"]), "with pictures")
    return 0

if __name__ == "__main__": sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "news.json"))
