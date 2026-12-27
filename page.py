#!/usr/bin/env python3
"""Собирает top.html: топ SubSource с постерами RPDB и рейтингом IMDb.

python3 page.py [--top 50] [--type movie|tvseries] [--language english,arabic]
Карточки фильмов (IMDb ID, постер) кэшируются в movies.json.
"""
import argparse, base64, concurrent.futures as cf, datetime, html, json, re, time
import urllib.error, urllib.request
import top as t

CACHE = t.HERE / "movies.json"
RPDB = "https://api.ratingposterdb.com/t0-free-rpdb/imdb/poster-default/{}.jpg"
IMDB = ("https://p.media-imdb.com/static-content/documents/v1/title/{}/"
        "ratings%3Fjsonp=imdb.rating.run:imdb.api.title.ratings/data.json")
LANGS = {"english": "английский", "arabic": "арабский", "indonesian": "индонезийский", "bengali": "бенгальский",
         "farsi_persian": "персидский", "vietnamese": "вьетнамский", "russian": "русский", "turkish": "турецкий",
         "malay": "малайский", "french": "французский", "danish": "датский", "norwegian": "норвежский",
         "swedish": "шведский", "finnish": "финский", "dutch": "нидерландский", "italian": "итальянский",
         "korean": "корейский", "german": "немецкий", "greek": "греческий", "hebrew": "иврит",
         "romanian": "румынский", "polish": "польский", "thai": "тайский", "japanese": "японский"}


def get(url, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept-Encoding": "identity", **(headers or {})})
    with urllib.request.urlopen(req, timeout=30, context=t.TLS) as r:
        return r.read()


def movie(mid, key):
    for attempt in range(9):
        try:
            d = json.loads(get(f"https://api.subsource.net/api/v1/movies/{mid}", {"X-API-Key": key}))["data"]
            return {"imdbId": d.get("imdbId"), "poster": (d.get("posters") or {}).get("large"),
                    "year": d.get("releaseYear"), "season": d.get("season")}
        except urllib.error.HTTPError as e:
            if e.code != 429 or attempt == 8:
                raise
            time.sleep(10)  # лимит 60 запросов в минуту


def imdb(tt):
    """Рейтинг и число голосов; (None, причина), если их нет."""
    try:
        raw = get(IMDB.format(tt))
        if raw[:2] == b"\x1f\x8b":
            import gzip
            raw = gzip.decompress(raw)
        res = json.loads(re.search(r"\((.*)\)", raw.decode(), re.S).group(1))["resource"]
        return (res["rating"], res["ratingCount"]) if res.get("rating") else (None, "нет оценок")
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"


def poster(m):
    """Постер как data-URI: RPDB с рейтингами, иначе обычный из SubSource."""
    for name, url in (("rpdb", m["imdbId"] and RPDB.format(m["imdbId"])), ("subsource", m["poster"])):
        try:
            raw = get(url) if url else b""
        except Exception:
            continue
        mime = "image/jpeg" if raw[:2] == b"\xff\xd8" else "image/png" if raw[:4] == b"\x89PNG" else "image/webp" if raw[8:12] == b"WEBP" else None
        if mime and len(raw) > 1000:
            return name, f"data:{mime};base64,{base64.b64encode(raw).decode()}"
    return None, None


def page_link(m):
    """Страница названия на сайте; если её нет, страница самых популярных субтитров к нему."""
    slug = m["link"].split("/")[2]
    if m["type"] == "tvseries":
        base = re.sub(r"-season-\d+(-\d{4})?$", "", slug)
        slug = f"{base}-{m['year']}/season-{m['season']}"
    url = "https://subsource.net/subtitles/" + slug
    try:
        if b"Bad Request" not in get(url)[:20000]:
            return url, True
    except Exception:
        pass
    return "https://subsource.net" + m["link"], False


def num(n):
    return f"{n:,}".replace(",", "\u202f")


CSS = """
:root{--bg:#f4f3f0;--card:#fff;--ink:#1c1b19;--mute:#6b6760;--line:#dedbd4;--acc:#8a4b08}
@media(prefers-color-scheme:dark){:root{--bg:#161513;--card:#211f1c;--ink:#efece6;--mute:#a39d93;--line:#38342f;--acc:#f0b35e}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.4 system-ui,sans-serif}
main{max-width:1320px;margin:auto;padding:28px 20px 48px}h1{font-size:28px;margin:0 0 6px}
.note{color:var(--mute);margin:0 0 18px;max-width:75ch}.tabs{display:flex;gap:8px;margin-bottom:20px}
.tabs button{font:inherit;padding:7px 14px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--ink);cursor:pointer}
.tabs button[aria-pressed=true]{background:var(--ink);color:var(--bg)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:18px}
article{background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden;display:flex;flex-direction:column}
article[hidden]{display:none}article img{display:block;width:100%;aspect-ratio:580/859;object-fit:cover;background:var(--line)}
.b{padding:10px 12px 12px;display:flex;flex-direction:column;gap:5px;flex:1}h2{font-size:15px;line-height:1.3;margin:0}
a{color:inherit}h2 a{text-decoration:none}h2 a:hover{text-decoration:underline}.d{font-size:19px;font-weight:650;color:var(--acc);font-variant-numeric:tabular-nums}
.m{color:var(--mute);font-size:13px}.r{margin-top:auto;padding-top:4px;font-size:14px}
@media(max-width:480px){main{padding:20px 12px}.grid{grid-template-columns:1fr 1fr;gap:10px}}
"""


def card(i, m):
    e = html.escape
    img = f'<img src="{m["img"]}" alt="Постер: {e(m["title"])}">' if m["img"] else '<img alt="Нет постера">'
    url = m["url"]
    langs = ", ".join(LANGS.get(l, l.replace("_", " ")) for l, _ in m["languages"].most_common(3))
    rate = "IMDb: нет оценки"
    if m["rating"][0]:
        rate = f'<a href="https://www.imdb.com/title/{e(m["imdbId"])}/">IMDb {m["rating"][0]:.1f}</a> <span class="m">{num(m["rating"][1])} голосов</span>'
    kind = "сериал" if m["type"] == "tvseries" else "фильм"
    return (f'<article data-type="{e(m["type"])}"><a href="{e(url)}">{img}</a><div class="b">'
            f'<h2>{i}. <a href="{e(url)}">{e(m["title"])}</a></h2><div class="d">{num(m["downloads"])}</div>'
            f'<div class="m">{kind}, субтитров: {m["subtitles"]}<br>{e(langs)}</div><div class="r">{rate}</div></div></article>')


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--top", type=int, default=50)
    p.add_argument("--type", choices=["movie", "tvseries"])
    p.add_argument("--language")
    a = p.parse_args()
    key = t.api_key()
    params = {k: v for k, v in {"type": a.type, "language": a.language}.items() if v}
    subs, ranked, *_ = t.collect(params, key)
    ranked = ranked[:a.top]

    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    todo = [m["movieId"] for m in ranked if not cache.get(str(m["movieId"]), {}).get("year")]
    with cf.ThreadPoolExecutor(4) as ex:
        futs = {ex.submit(movie, mid, key): mid for mid in todo}
        try:
            for f in cf.as_completed(futs):
                cache[str(futs[f])] = f.result()
        finally:
            CACHE.write_text(json.dumps(cache, indent=1))
    for m in ranked:
        m.update(cache[str(m["movieId"])])
    with cf.ThreadPoolExecutor(6) as ex:
        ids = [m["imdbId"] for m in ranked]
        rates = list(ex.map(lambda x: imdb(x) if x else (None, "нет IMDb ID"), ids))
        posters = list(ex.map(poster, ranked))
        links = list(ex.map(page_link, ranked))
    for m, r, (src, img), (url, ok) in zip(ranked, rates, posters, links):
        m.update(rating=r, src=src, img=img, url=url, page_ok=ok)

    cards = "\n".join(card(i, m) for i, m in enumerate(ranked, 1))
    now = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")
    (t.HERE / "top.html").write_text(f"""<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="robots" content="noindex,nofollow"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Топ-{len(ranked)} SubSource</title><style>{CSS}</style></head><body><main>
<h1>Топ-{len(ranked)} по скачиваниям субтитров</h1>
<p class="note">Данные SubSource на {now}. Учтены субтитры, загруженные за последние 30 дней. У сериалов скачивания складываются по сериям, поэтому с фильмами их напрямую сравнивать нельзя. Рейтинг на постере может отставать от числа IMDb под ним.</p>
<div class="tabs"><button data-f="" aria-pressed="true">Все</button><button data-f="movie" aria-pressed="false">Фильмы</button><button data-f="tvseries" aria-pressed="false">Сериалы</button></div>
<div class="grid">{cards}</div></main><script>
document.querySelectorAll('.tabs button').forEach(b=>b.onclick=()=>{{document.querySelectorAll('.tabs button').forEach(x=>x.setAttribute('aria-pressed',x===b));
document.querySelectorAll('article').forEach(c=>c.hidden=!!b.dataset.f&&c.dataset.type!==b.dataset.f)}});
</script></body></html>""")
    print(f"top.html: {len(ranked)} названий, запрошено карточек: {len(todo)}, постеров RPDB: {sum(m['src'] == 'rpdb' for m in ranked)}, "
          f"рейтингов IMDb: {sum(bool(m['rating'][0]) for m in ranked)}, ссылок на страницу названия: {sum(m['page_ok'] for m in ranked)}")
    for m in ranked:
        if not m["rating"][0] or m["src"] != "rpdb" or not m["page_ok"]:
            print(f"  {m['title']} | {m['imdbId']} | постер: {m['src']} | IMDb: {m['rating']} | {m['url']}")


if __name__ == "__main__":
    main()
