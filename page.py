#!/usr/bin/env python3
"""Собирает top.html: топ SubSource с постерами RPDB и рейтингом IMDb на трёх языках.
Названия без вьетнамских субтитров помечаются.

python3 page.py [--top 50] [--type movie|tvseries] [--language english,arabic]
Карточки фильмов (IMDb ID, постер, наличие вьетнамских субтитров) кэшируются в movies.json.
"""
import argparse, base64, concurrent.futures as cf, datetime, html, json, re, time
import urllib.error, urllib.request
import top as t

CACHE = t.HERE / "movies.json"
RPDB = "https://api.ratingposterdb.com/t0-free-rpdb/imdb/poster-default/{}.jpg"
IMDB = ("https://p.media-imdb.com/static-content/documents/v1/title/{}/"
        "ratings%3Fjsonp=imdb.rating.run:imdb.api.title.ratings/data.json")
UI = ("ru", "en", "vi")
LANGS = {  # код SubSource: (русский, английский, вьетнамский)
    "english": ("английский", "English", "tiếng Anh"),
    "vietnamese": ("вьетнамский", "Vietnamese", "tiếng Việt"),
    "russian": ("русский", "Russian", "tiếng Nga"),
    "arabic": ("арабский", "Arabic", "tiếng Ả Rập"),
    "indonesian": ("индонезийский", "Indonesian", "tiếng Indonesia"),
    "bengali": ("бенгальский", "Bengali", "tiếng Bengal"),
    "farsi_persian": ("персидский", "Persian", "tiếng Ba Tư"),
    "malay": ("малайский", "Malay", "tiếng Mã Lai"),
    "korean": ("корейский", "Korean", "tiếng Hàn"),
    "japanese": ("японский", "Japanese", "tiếng Nhật"),
    "thai": ("тайский", "Thai", "tiếng Thái"),
    "khmer": ("кхмерский", "Khmer", "tiếng Khmer"),
    "sinhala": ("сингальский", "Sinhala", "tiếng Sinhala"),
    "hindi": ("хинди", "Hindi", "tiếng Hindi"),
    "turkish": ("турецкий", "Turkish", "tiếng Thổ Nhĩ Kỳ"),
    "french": ("французский", "French", "tiếng Pháp"),
    "german": ("немецкий", "German", "tiếng Đức"),
    "italian": ("итальянский", "Italian", "tiếng Ý"),
    "dutch": ("нидерландский", "Dutch", "tiếng Hà Lan"),
    "danish": ("датский", "Danish", "tiếng Đan Mạch"),
    "swedish": ("шведский", "Swedish", "tiếng Thụy Điển"),
    "norwegian": ("норвежский", "Norwegian", "tiếng Na Uy"),
    "finnish": ("финский", "Finnish", "tiếng Phần Lan"),
    "greek": ("греческий", "Greek", "tiếng Hy Lạp"),
    "hebrew": ("иврит", "Hebrew", "tiếng Do Thái"),
    "polish": ("польский", "Polish", "tiếng Ba Lan"),
    "czech": ("чешский", "Czech", "tiếng Séc"),
    "bulgarian": ("болгарский", "Bulgarian", "tiếng Bulgaria"),
    "romanian": ("румынский", "Romanian", "tiếng Romania"),
    "portuguese": ("португальский", "Portuguese", "tiếng Bồ Đào Nha"),
    "brazilian_portuguese": ("португальский (Бразилия)", "Portuguese (Brazil)", "tiếng Bồ Đào Nha (Brazil)"),
    "spanish": ("испанский", "Spanish", "tiếng Tây Ban Nha"),
    "spanish_spain": ("испанский (Испания)", "Spanish (Spain)", "tiếng Tây Ban Nha (châu Âu)"),
    "spanish_latin_america": ("испанский (Лат. Америка)", "Spanish (Latin America)", "tiếng Tây Ban Nha (Mỹ Latinh)"),
}


def get(url, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept-Encoding": "identity", **(headers or {})})
    with urllib.request.urlopen(req, timeout=30, context=t.TLS) as r:
        return r.read()


def api(path, key):
    for attempt in range(9):
        try:
            return json.loads(get("https://api.subsource.net/api/v1" + path, {"X-API-Key": key}))
        except urllib.error.HTTPError as e:
            if (e.code != 429 and e.code < 500) or attempt == 8:
                raise
            time.sleep(10)  # лимит 60 запросов в минуту


def movie(mid, key):
    d = api(f"/movies/{mid}", key)["data"]
    return {"imdbId": d.get("imdbId"), "poster": (d.get("posters") or {}).get("large"),
            "year": d.get("releaseYear"), "season": d.get("season")}


def has_vietnamese(mid, key):
    return api(f"/subtitles?movieId={mid}&language=vietnamese&limit=1", key)["pagination"]["total"] > 0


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


def tr(ru, en, vi):
    """Текст сразу на трёх языках; CSS показывает только выбранный."""
    return "".join(f'<span class="t" lang="{l}">{s}</span>' for l, s in zip(UI, (ru, en, vi)))


def num(n):
    s = f"{n:,}"
    return s.replace(",", "\u202f"), s, s.replace(",", ".")


CSS = """
:root{--bg:#f4f3f0;--card:#fff;--ink:#1c1b19;--mute:#6b6760;--line:#dedbd4;--acc:#8a4b08}
@media(prefers-color-scheme:dark){:root{--bg:#161513;--card:#211f1c;--ink:#efece6;--mute:#a39d93;--line:#38342f;--acc:#f0b35e}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.4 system-ui,sans-serif}
main{max-width:1320px;margin:auto;padding:28px 20px 48px}h1{font-size:28px;margin:0 0 6px}
.note{color:var(--mute);margin:0 0 18px;max-width:75ch}.top{display:flex;flex-wrap:wrap;justify-content:space-between;gap:10px 16px;margin-bottom:20px}.tabs{display:flex;gap:8px}
html[lang=ru] .t:not([lang=ru]),html[lang=en] .t:not([lang=en]),html[lang=vi] .t:not([lang=vi]){display:none}
.tabs button{font:inherit;padding:7px 14px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--ink);cursor:pointer}
.tabs button[aria-pressed=true]{background:var(--ink);color:var(--bg)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:18px}
article{background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden;display:flex;flex-direction:column}
article[hidden]{display:none}article img{display:block;width:100%;aspect-ratio:580/859;object-fit:cover;background:var(--line)}
.p{position:relative;display:block}.novi .p img{filter:grayscale(1);opacity:.45}
.badge{position:absolute;inset:0 0 auto;padding:7px 10px;background:#b3261e;color:#fff;font-size:13px;font-weight:650;line-height:1.25}
article.novi{border-color:#b3261e}
.b{padding:10px 12px 12px;display:flex;flex-direction:column;gap:5px;flex:1}h2{font-size:15px;line-height:1.3;margin:0}
a{color:inherit}h2 a{text-decoration:none}h2 a:hover{text-decoration:underline}.d{font-size:19px;font-weight:650;color:var(--acc);font-variant-numeric:tabular-nums}
.m{color:var(--mute);font-size:13px}.r{margin-top:auto;padding-top:4px;font-size:14px}
@media(max-width:480px){main{padding:20px 12px}.grid{grid-template-columns:1fr 1fr;gap:10px}}
"""


def card(i, m):
    e = html.escape
    img = f'<img src="{m["img"]}" alt="Постер: {e(m["title"])}">' if m["img"] else '<img alt="Нет постера">'
    url = m["url"]
    codes = [l for l, _ in m["languages"].most_common(3)]
    names = [LANGS.get(c, (c.replace("_", " "),) * 3) for c in codes]
    langs = [e(", ".join(n[i] for n in names)) for i in range(3)]
    if m["rating"][0]:
        v = num(m["rating"][1])
        rate = (f'<a href="https://www.imdb.com/title/{e(m["imdbId"])}/">IMDb {m["rating"][0]:.1f}</a> '
                f'<span class="m">{tr(f"голосов: {v[0]}", f"{v[1]} votes", f"{v[2]} lượt")}</span>')
    else:
        rate = tr("IMDb: нет оценки", "IMDb: no rating", "IMDb: chưa có điểm")
    kind = ("сериал", "series", "phim bộ") if m["type"] == "tvseries" else ("фильм", "movie", "phim lẻ")
    n = m["subtitles"]
    info = tr(f"{kind[0]}, субтитров: {n}<br>{langs[0]}", f"{kind[1]}, subtitles: {n}<br>{langs[1]}",
              f"{kind[2]}, phụ đề: {n}<br>{langs[2]}")
    badge = "" if m["vi"] else ('<span class="badge">' + tr("Нет вьетнамских субтитров", "No Vietnamese subtitles",
                                                           "Không có phụ đề tiếng Việt") + "</span>")
    return (f'<article data-type="{e(m["type"])}"{"" if m["vi"] else ' class="novi"'}><a class="p" href="{e(url)}">{img}{badge}</a><div class="b">'
            f'<h2>{i}. <a href="{e(url)}">{e(m["title"])}</a></h2><div class="d">{tr(*num(m["downloads"]))}</div>'
            f'<div class="m">{info}</div><div class="r">{rate}</div></div></article>')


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
        # Найденные субтитры запоминаем навсегда, отсутствующие перепроверяем при каждой сборке.
        for m in ranked:
            if "vietnamese" in m["languages"]:
                cache[str(m["movieId"])]["vi"] = True
        check = [m["movieId"] for m in ranked if not cache[str(m["movieId"])].get("vi")]
        for mid, ok in zip(check, ex.map(lambda x: has_vietnamese(x, key), check)):
            cache[str(mid)]["vi"] = ok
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
    now, n = datetime.datetime.now(), len(ranked)
    titles = (f"Топ-{n} по скачиваниям субтитров", f"Top {n} by subtitle downloads", f"Top {n} phim có phụ đề được tải nhiều nhất")
    note = tr(
        f"Данные SubSource на {now:%d.%m.%Y %H:%M} (Ханой). Учтены субтитры, загруженные за последние 30 дней. У сериалов скачивания складываются по сериям, поэтому с фильмами их напрямую сравнивать нельзя. Рейтинг на постере может отставать от числа IMDb под ним.",
        f"SubSource data as of {now:%Y-%m-%d %H:%M} (Hanoi). Counts subtitles uploaded in the last 30 days. Series downloads add up across episodes, so they are not directly comparable with movies. The rating on the poster may lag behind the IMDb number below it.",
        f"Dữ liệu SubSource lúc {now:%H:%M %d/%m/%Y} (Hà Nội). Chỉ tính phụ đề được đăng trong 30 ngày qua. Lượt tải của phim bộ được cộng từ các tập nên không thể so sánh trực tiếp với phim lẻ. Điểm trên áp phích có thể cũ hơn điểm IMDb bên dưới.")
    tabs = "".join(f'<button data-f="{f}" aria-pressed="{str(not f).lower()}">{tr(*x)}</button>' for f, x in (
        ("", ("Все", "All", "Tất cả")), ("movie", ("Фильмы", "Movies", "Phim lẻ")), ("tvseries", ("Сериалы", "Series", "Phim bộ"))))
    langs = "".join(f'<button data-l="{l}" lang="{l}" aria-pressed="false">{x}</button>' for l, x in zip(UI, ("Русский", "English", "Tiếng Việt")))
    # Язык ставится до отрисовки: сохранённый выбор, затем язык браузера, затем английский.
    head_js = """const L=['ru','en','vi'],T=%s;let l;try{l=localStorage.getItem('lang')}catch{}
if(!L.includes(l))l=(navigator.languages||[]).map(x=>x.slice(0,2)).find(x=>L.includes(x))||'en';
function setLang(x){document.documentElement.lang=l=x;document.title=T[L.indexOf(x)];
document.querySelectorAll('[data-l]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.l===x))}setLang(l);""" % json.dumps(titles, ensure_ascii=False)
    ui_js = """setLang(l);document.querySelectorAll('[data-l]').forEach(b=>b.onclick=()=>{setLang(b.dataset.l);try{localStorage.setItem('lang',l)}catch{}});
document.querySelectorAll('[data-f]').forEach(b=>b.onclick=()=>{document.querySelectorAll('[data-f]').forEach(x=>x.setAttribute('aria-pressed',x===b));
document.querySelectorAll('article').forEach(c=>c.hidden=!!b.dataset.f&&c.dataset.type!==b.dataset.f)});"""
    (t.HERE / "top.html").write_text(f"""<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="robots" content="noindex,nofollow"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{titles[0]}</title><style>{CSS}</style><script>{head_js}</script></head><body><main>
<h1>{tr(*titles)}</h1><p class="note">{note}</p>
<div class="top"><div class="tabs">{tabs}</div><div class="tabs">{langs}</div></div><script>{ui_js}</script>
<div class="grid">{cards}</div></main></body></html>""")
    print(f"Без вьетнамских субтитров: {sum(not m['vi'] for m in ranked)}, проверено запросом: {len(check)}")
    print(f"top.html: {len(ranked)} названий, запрошено карточек: {len(todo)}, постеров RPDB: {sum(m['src'] == 'rpdb' for m in ranked)}, "
          f"рейтингов IMDb: {sum(bool(m['rating'][0]) for m in ranked)}, ссылок на страницу названия: {sum(m['page_ok'] for m in ranked)}")
    for m in ranked:
        if not m["rating"][0] or m["src"] != "rpdb" or not m["page_ok"]:
            print(f"  {m['title']} | {m['imdbId']} | постер: {m['src']} | IMDb: {m['rating']} | {m['url']}")


if __name__ == "__main__":
    main()
