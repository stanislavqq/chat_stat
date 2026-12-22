# AGENTS.md

Годовая статистика текстовых сообщений Telegram-экспорта в альбомной ASCII-карточке (PNG + TXT + JSON). Точка входа — `stats.py`, темы — `topics.py`, стоп-слова — `stopwords.txt`.

## Команды
- Запуск: `python3 stats.py -i result.json -y 2026 -o stats.png --txt-out stats.txt --json-out stats.json`
- Все тесты: `python3 -m unittest -v test_stats.py`; один тест: `python3 -m unittest test_stats.StatsTests.test_topic_classification`; проверка альбомности: `test_stats.StatsTests.test_landscape_png`.

## Окружение
- `Pillow` установлен; `pip` и `pymorphy2` отсутствуют, поэтому лемматизация не работает, слова в `words` считаются точными формами (`ё → е`). Моноширинный шрифт с кириллицей ищется автоматически (DejaVu → Noto → Liberation Mono), переопределяется `--font`.
- `stopwords.txt` — строго по одному слову на строку (несколько слов в строке ломали фильтрацию); влияет только на `words` в JSON, не на график.
- `.gitignore` исключает экспорты (`result*.json`, `stas-kate*.json`), `*.png`, `stats.txt/json`, `sample.txt/json`: не коммитить исходные экспорты и сгенерированные картинки/отчёты. При изменении рендера перегенерировать `stats.*` и `sample.*` вместе.

## Docker
- `docker compose run --build --rm stats`: экспорт из каталога проекта в `/data:ro`, результат в `./out` (`OUT_DIR`), переменные `INPUT`, `YEAR`, `OUTPUT`, `TOPICS`, `AUTHORS`, `WIDTH`, `THEME`, `BAR_CHAR`, `UID`, `GID`.
- `Dockerfile` копирует только исходники (экспорты не попадают в образ), ставит `Pillow` и `fonts-dejavu-core`; контейнер работает от root, а `docker-entrypoint.sh` после генерации делает `chown -R ${UID:-1000}:${GID:-1000} /out`, чтобы файлы не оставались root-владельцами на хосте.

## Git
- Remote `git@github.com:stanislavqq/chat_stat.git`, ветка `main`; HTTPS-авторизация не работает, только SSH.
- Локальный `.git/config`: `commit.gpgsign=false`, `user.email=stanislavqq@yandex.ru` (глобальная подпись ключом в этом проекте отключена).

## Особенности кода
- `build_ascii` собирает две колонки фиксированной ширины (`left_inner=70`, `right_inner=62`, `gap=4`): слева вертикальный график по месяцам, справа топ-3 тем и топ-3 авторов. Изменение ширин ломает выравнивание и проверку длины строк в `test_author_map_and_ascii` (≤ 140 символов); `--width` по умолчанию 1600 (альбомный ~1600 × 844).
- `safe_text` заменяет символы с кодом > `0x2588` на `?`: эмодзи и широкие Unicode-символы в подписях/полосах ломают моноширинную выкладку.
- Заголовок формируется автоматически «Итоги года <год> по сообщениям чата <имя>»; подпись «Экспорт Telegram» убрана по требованию.
- `topics.py`: словари маркеров (префиксы слов + фразы/эмодзи), без ML; одно сообщение → одна тема, при ничьей приоритет по порядку в `TOPIC_RULES`; доля считается от классифицированных сообщений (880 из 2496), короткие реплики без маркеров не классифицируются.
- Авторы группируются по `from_id`; `--top-topics` (по умолчанию 3) заменил `--top-words`; `--stopwords` и `--no-lemmatization` влияют только на `words` в JSON; цвета `--theme green|amber|mono` перекрываются явными HEX `--bg --fg --title --accent --dim`, полосы по умолчанию `█` (`--bar-char`).
