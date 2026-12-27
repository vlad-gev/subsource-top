# subsource-top

Топ-50 фильмов и сериалов по скачиваниям субтитров на SubSource за последние 30 дней.
GitHub Actions пересобирает страницу каждые 6 часов и публикует её в GitHub Pages.

- `top.py`: собирает топ из API SubSource
- `page.py`: добавляет постеры и рейтинги, создаёт `top.html`
- `movies.json`: кэш IMDb ID и постеров, чтобы не запрашивать их повторно

Локальный запуск: `SUBSOURCE_API_KEY=... python3 page.py`
