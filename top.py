#!/usr/bin/env python3
"""Топ SubSource по скачиваниям субтитров, загруженных за последние 30 дней.

python3 top.py [--type movie|tvseries] [--language english,russian] [--top 20] [--pages 20]
Каждый запуск сохраняет полный результат в snapshots/.
"""
import argparse, collections, concurrent.futures as cf, datetime, json, os, pathlib, ssl
import urllib.error, urllib.parse, urllib.request

HERE = pathlib.Path(__file__).resolve().parent
URL = "https://api.subsource.net/api/v1/subtitles/recent"
# У Python с python.org на macOS может не быть корневых сертификатов: берём системные.
CA = "/etc/ssl/cert.pem"
TLS = ssl.create_default_context(cafile=CA if os.path.exists(CA) else None)


def api_key():
    if os.environ.get("SUBSOURCE_API_KEY"):
        return os.environ["SUBSOURCE_API_KEY"]
    for line in (HERE / ".env").read_text().splitlines():
        if line.startswith("SUBSOURCE_API_KEY="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("Нет SUBSOURCE_API_KEY")


def fetch(page, params, key):
    q = urllib.parse.urlencode({**params, "sort": "popular", "limit": 100, "page": page})
    req = urllib.request.Request(f"{URL}?{q}", headers={"X-API-Key": key, "User-Agent": "subsource-top/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=30, context=TLS) as r:
            return json.load(r), dict(r.headers)
    except urllib.error.HTTPError as e:
        raise SystemExit(f"HTTP {e.code}, страница {page}: {e.read().decode()[:300]}")


def collect(params, key, pages=20):
    first, headers = fetch(1, params, key)
    pg = first["pagination"]
    last = min(pg["pages"], pages, 20)
    with cf.ThreadPoolExecutor(4) as ex:
        rest = list(ex.map(lambda n: fetch(n, params, key)[0], range(2, last + 1)))
    subs = {s["subtitleId"]: s for d in [first, *rest] for s in d["data"]}

    movies = {}
    for s in subs.values():
        m = movies.setdefault(s["movieId"], {"movieId": s["movieId"], "title": s["title"], "type": s["mediaType"],
                                             "downloads": 0, "subtitles": 0, "languages": collections.Counter(),
                                             "link": s["link"]})
        m["downloads"] += s["downloads"]
        m["subtitles"] += 1
        m["languages"][s["language"]] += s["downloads"]
    top = sorted(movies.values(), key=lambda m: -m["downloads"])
    return subs, top, pg, last, headers


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--type", choices=["movie", "tvseries"])
    p.add_argument("--language")
    p.add_argument("--top", type=int, default=20)
    p.add_argument("--pages", type=int, default=20)
    a = p.parse_args()
    params = {k: v for k, v in {"type": a.type, "language": a.language}.items() if v}
    key = api_key()

    subs, top, pg, last, headers = collect(params, key, a.pages)

    for i, m in enumerate(top[:a.top], 1):
        langs = ", ".join(l for l, _ in m["languages"].most_common(3))
        print(f"{i:>3} {m['downloads']:>7} {m['subtitles']:>4} суб.  {m['type']:<8} {m['title']}  [{langs}]")
    print(f"\nСубтитров: {len(subs)}, названий: {len(top)}, страниц: {last}, pagination: {pg}")
    print("Лимиты:", {k: v for k, v in headers.items() if "ratelimit" in k.lower()})
    if subs:
        print("Минимум скачиваний в выборке:", min(s["downloads"] for s in subs.values()),
              "| самая старая загрузка:", min(s["createdAt"] for s in subs.values()))
    out = HERE / "snapshots"
    out.mkdir(exist_ok=True)
    f = out / f"{datetime.datetime.now():%Y-%m-%d_%H%M%S}.json"
    f.write_text(json.dumps({"params": params, "top": top}, ensure_ascii=False, indent=1))
    print("Сохранено:", f.relative_to(HERE))


if __name__ == "__main__":
    main()
