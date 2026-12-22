#!/usr/bin/env python3
"""Годовая статистика текстовых сообщений Telegram-экспорта в ASCII-стиле (PNG + TXT)."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from topics import compute_topics

try:
    import pymorphy2
except ImportError:
    pymorphy2 = None

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    Image = None

MONTHS_SHORT = ["Янв", "Фев", "Мар", "Апр", "Май", "Июн",
                "Июл", "Авг", "Сен", "Окт", "Ноя", "Дек"]
MONTHS_FULL = ["Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
               "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"]
WORD_RE = re.compile(r"[^\W\d_]+", re.UNICODE)
HEX_RE = re.compile(r"^#?[0-9a-fA-F]{6}$")
SKIP_ENTITIES = {"link", "custom_emoji"}
DEFAULT_STOPWORDS = Path(__file__).with_name("stopwords.txt")
DEFAULT_FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansMono-Regular.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
]
THEMES = {
    "green": {"bg": "#0D1117", "fg": "#7EE787", "title": "#E6EDF3",
              "accent": "#FFC857", "dim": "#3B4A5A"},
    "amber": {"bg": "#14110D", "fg": "#FFC857", "title": "#FFF3D6",
              "accent": "#7EE787", "dim": "#4A4135"},
    "mono": {"bg": "#0D1117", "fg": "#E6EDF3", "title": "#FFFFFF",
             "accent": "#E6EDF3", "dim": "#59636E"},
}
Line = list[tuple[str, str]]


def safe_text(value: str) -> str:
    """Оставляем только моноширинные символы (кириллица, латиница, пунктуация, рамки, блоки)."""
    out = []
    for ch in value:
        code = ord(ch)
        if code < 32 or code > 0x2588 or unicodedata.category(ch).startswith("C"):
            out.append("?")
        else:
            out.append(ch)
    return "".join(out)


def extract_text(msg: dict) -> str:
    """Собираем текст из text_entities (или поля text), пропуская голые ссылки и кастом-эмодзи."""
    entities = msg.get("text_entities")
    if isinstance(entities, list) and entities:
        parts = []
        for ent in entities:
            if isinstance(ent, dict):
                if ent.get("type", "plain") in SKIP_ENTITIES:
                    continue
                text = ent.get("text", "")
                if isinstance(text, str):
                    parts.append(text)
            elif isinstance(ent, str):
                parts.append(ent)
        return "".join(parts)
    raw = msg.get("text", "")
    if isinstance(raw, str):
        return raw
    if isinstance(raw, list):
        parts = []
        for item in raw:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and item.get("type", "plain") not in SKIP_ENTITIES:
                parts.append(item.get("text", ""))
        return "".join(parts)
    return ""


def in_year(msg: dict, year: int) -> bool:
    date = msg.get("date")
    if isinstance(date, str) and len(date) >= 4 and date[:4].isdigit():
        return int(date[:4]) == year
    unix = msg.get("date_unixtime")
    if unix is not None:
        try:
            return datetime.fromtimestamp(int(unix)).year == year
        except (ValueError, OSError, OverflowError):
            return False
    return False


def load_stopwords(path: Path | None) -> set[str]:
    words: set[str] = set()
    sources = [DEFAULT_STOPWORDS] if path is None else [path]
    for src in sources:
        if not src.exists():
            if path is not None:
                raise FileNotFoundError(f"Файл стоп-слов не найден: {src}")
            continue
        for line in src.read_text(encoding="utf-8").splitlines():
            word = line.strip().lower().replace("ё", "е")
            if word and not word.startswith("#"):
                words.add(word)
    return words


def make_normalizer(use_lemmatization: bool):
    morph = pymorphy2.MorphAnalyzer() if (use_lemmatization and pymorphy2) else None

    def normalize(word: str) -> str:
        word = word.lower().replace("ё", "е")
        if morph:
            return morph.parse(word)[0].normal_form
        return word

    return normalize, bool(morph)


def compute_stats(data: dict, year: int, stopwords: set[str], use_lemmatization: bool) -> dict:
    messages = data.get("messages", [])
    if not isinstance(messages, list):
        raise ValueError("Поле 'messages' должно быть списком")

    normalize, lemmatized = make_normalizer(use_lemmatization)
    months = [0] * 12
    word_occurrences: Counter[str] = Counter()
    word_messages: Counter[str] = Counter()
    author_counts: Counter[str] = Counter()
    author_names: dict[str, Counter[str]] = defaultdict(Counter)
    text_total = 0
    texts: list[str] = []

    for msg in messages:
        if not isinstance(msg, dict) or msg.get("type") != "message":
            continue
        if not in_year(msg, year):
            continue
        text = extract_text(msg)
        if not text.strip():
            continue

        text_total += 1
        texts.append(text)
        date = msg.get("date")
        if isinstance(date, str) and len(date) >= 7 and date[5:7].isdigit():
            month_idx = int(date[5:7]) - 1
            if 0 <= month_idx < 12:
                months[month_idx] += 1
        else:
            unix = msg.get("date_unixtime")
            if unix is not None:
                try:
                    months[datetime.fromtimestamp(int(unix)).month - 1] += 1
                except (ValueError, OSError, OverflowError):
                    pass

        author_id = str(msg.get("from_id") or msg.get("from") or "unknown")
        author_name = str(msg.get("from") or author_id)
        author_counts[author_id] += 1
        author_names[author_id][author_name] += 1

        seen_in_message: set[str] = set()
        for raw_word in WORD_RE.findall(text):
            word = normalize(raw_word)
            if not word or len(word) < 3 or word in stopwords:
                continue
            word_occurrences[word] += 1
            seen_in_message.add(word)
        for word in seen_in_message:
            word_messages[word] += 1

    peak_idx = max(range(12), key=lambda i: months[i]) if text_total else None
    peak = {
        "index": peak_idx,
        "month": MONTHS_FULL[peak_idx] if peak_idx is not None else None,
        "count": months[peak_idx] if peak_idx is not None else 0,
        "share": (months[peak_idx] / text_total * 100) if (peak_idx is not None and text_total) else 0.0,
    }

    words = [
        {"word": word, "count": count, "messages": word_messages[word]}
        for word, count in word_occurrences.most_common()
    ]
    authors = []
    for author_id, count in author_counts.most_common():
        name = author_names[author_id].most_common(1)[0][0]
        authors.append({
            "id": author_id,
            "name": name,
            "count": count,
            "share": count / text_total * 100 if text_total else 0.0,
        })

    return {
        "chat": str(data.get("name", "ЧАТ")),
        "year": year,
        "total": text_total,
        "lemmatized": lemmatized,
        "months": [
            {"month": MONTHS_FULL[i], "short": MONTHS_SHORT[i], "count": months[i],
             "share": months[i] / text_total * 100 if text_total else 0.0}
            for i in range(12)
        ],
        "peak": peak,
        "topics": compute_topics(texts),
        "words": words,
        "authors": authors,
    }


def apply_author_map(stats: dict, mapping: dict[str, str]) -> None:
    for author in stats["authors"]:
        custom = mapping.get(author["id"]) or mapping.get(author["name"])
        if custom:
            author["name"] = str(custom)


def fit(value: str, width: int) -> str:
    value = safe_text(value)
    return value if len(value) <= width else value[: width - 1] + "…"


def nice_step(raw: float) -> int:
    if raw <= 0:
        return 1
    exp = 10 ** max(0, math.floor(math.log10(raw)))
    for mult in (1, 2, 5, 10):
        if raw <= mult * exp:
            return max(1, int(mult * exp))
    return max(1, int(10 * exp))


def _column(inner: int):
    """Мини-строитель одной колонки ASCII-карточки."""
    content = inner - 2
    border = ("+" + "-" * inner + "+", "dim")
    lines: list[Line] = []

    def add(text: str, role: str = "normal") -> None:
        lines.append([(text, role)])

    def boxed(text: str, role: str = "normal") -> None:
        lines.append([("| " + fit(text, content).ljust(content) + " |", role)])

    def framed(text: str, role: str = "title") -> None:
        lines.append([("| ", "dim"), (fit(text, content).ljust(content), role), (" |", "dim")])

    return lines, add, boxed, framed, border, content


def build_ascii(stats: dict, top_topics: int, top_authors: int,
                bar_char: str, chart_height: int) -> list[Line]:
    """Альбомная карточка: слева вертикальный график по месяцам, справа темы и авторы."""
    left_inner, right_inner, gap = 70, 62, 4
    left_w, right_w = left_inner + 2, right_inner + 2
    left, l_add, l_boxed, l_framed, l_border, l_content = _column(left_inner)
    right, r_add, r_boxed, r_framed, r_border, _ = _column(right_inner)

    # Левая колонка: заголовок и главный график
    left.append([l_border])
    l_framed(f"=== Итоги года {stats['year']} по сообщениям чата {stats['chat']} ===", "title")
    l_framed(f"текстовых сообщений: {stats['total']}", "normal")
    left.append([l_border])
    l_add("")

    l_add("[ 01 ] СООБЩЕНИЯ ПО МЕСЯЦАМ", "title")
    left.append([l_border])
    max_count = max((m["count"] for m in stats["months"]), default=0)
    step = nice_step(max_count / chart_height)
    label_every = step * max(1, chart_height // 4)
    peak_idx = stats["peak"]["index"]
    col_w, bar_w = 5, 4

    for row in range(chart_height):
        level = (chart_height - 1 - row) * step
        tick = f"{level:>5}" if level % label_every == 0 else "     "
        segs: Line = [("| ", "dim"), (f"{tick} | ", "dim")]
        for idx, m in enumerate(stats["months"]):
            filled = min(chart_height, math.ceil(m["count"] / step))
            active = row >= chart_height - filled and m["count"] > 0
            cell = (bar_char * bar_w if active else " " * bar_w) + " "
            segs.append((cell, "accent" if idx == peak_idx else "normal"))
        pad = l_content - len(tick) - 3 - 12 * col_w
        segs.append((" " * max(0, pad) + " |", "dim"))
        left.append(segs)

    left.append([("+", "dim"), ("-" * 8, "dim"), ("+", "dim"),
                 ("-" * (left_inner - 9), "dim"), ("+", "dim")])
    segs = [("| ", "dim"), ("      | ", "dim")]
    for idx, m in enumerate(stats["months"]):
        label = m["short"] + ("*" if idx == peak_idx else "")
        segs.append((f"{label:<{col_w}}", "accent" if idx == peak_idx else "normal"))
    pad = l_content - 8 - 12 * col_w
    segs.append((" " * max(0, pad) + " |", "dim"))
    left.append(segs)
    left.append([l_border])
    if stats["peak"]["month"]:
        p = stats["peak"]
        l_framed(f"ПИК: {p['month']} - {p['count']} ({p['share']:.1f}% от года)", "accent")
    else:
        l_framed("нет текстовых сообщений за этот год", "dim")
    l_add("")

    # Правая колонка: темы и авторы (выровнены по началу графика)
    for _ in range(5):
        r_add("")

    topics = stats["topics"]["items"]
    shown_topics = topics[:max(0, top_topics)]
    r_add(f"[ 02 ] ТЕМЫ ОБСУЖДЕНИЙ (топ-{len(shown_topics)})", "title")
    right.append([r_border])
    if shown_topics:
        max_topic = max(t["count"] for t in shown_topics)
        for idx, t in enumerate(shown_topics, 1):
            bar = bar_char * max(1, round(t["count"] / max_topic * 12))
            r_boxed(f"{idx}. {fit(t['topic'], 26):<26} {bar:<12} {t['count']:>4} {t['share']:>5.1f}%",
                    "accent" if idx == 1 else "normal")
    else:
        r_boxed("тем не обнаружено", "dim")
    right.append([r_border])
    if stats["topics"]["classified"]:
        r_add(f"  тем отмечено: {stats['topics']['classified']} из {stats['topics']['total']} сообщ.", "dim")
    r_add("")

    shown_authors = stats["authors"][:max(0, top_authors)]
    r_add(f"[ 03 ] КТО БОЛЬШЕ ВСЕГО ПИСАЛ (топ-{len(shown_authors)})", "title")
    right.append([r_border])
    if shown_authors:
        max_author = max(a["count"] for a in shown_authors)
        for idx, a in enumerate(shown_authors, 1):
            bar = bar_char * max(1, round(a["count"] / max_author * 12))
            r_boxed(f"{idx}. {fit(a['name'], 24):<24} {bar:<12} {a['count']:>4} {a['share']:>5.1f}%",
                    "accent" if idx == 1 else "normal")
    else:
        r_boxed("нет авторов для подсчета", "dim")
    right.append([r_border])
    r_add("")
    r_add("  сгенерировано tg-ascii-stats  //  ascii export", "dim")

    # Объединяем колонки в альбомный кадр
    lines: list[Line] = []
    for i in range(max(len(left), len(right))):
        l = left[i] if i < len(left) else []
        r = right[i] if i < len(right) else []
        l_len = sum(len(seg) for seg, _ in l)
        r_len = sum(len(seg) for seg, _ in r)
        lines.append(
            list(l) + [(" " * max(0, left_w - l_len), "normal"), (" " * gap, "normal")]
            + list(r) + [(" " * max(0, right_w - r_len), "normal")]
        )
    return lines


def find_font(path: str | None) -> str | None:
    if path:
        if not Path(path).exists():
            raise FileNotFoundError(f"Шрифт не найден: {path}")
        return path
    for candidate in DEFAULT_FONT_CANDIDATES:
        if Path(candidate).exists():
            return candidate
    return None


def render_png(lines: list[Line], output: Path, colors: dict[str, str],
               font_path: str | None, width: int) -> None:
    if Image is None:
        raise RuntimeError("Для генерации PNG нужна библиотека Pillow (pip install Pillow)")
    font_file = find_font(font_path)
    max_len = max((sum(len(seg) for seg, _ in line) for line in lines), default=1)
    pad_x, pad_y = 36, 32

    chosen_font = None
    for size in range(44, 9, -1):
        font = ImageFont.truetype(font_file, size) if font_file else ImageFont.load_default()
        char_w = font.getlength("M") or size * 0.6
        if max_len * char_w + pad_x * 2 <= width:
            chosen_font = font
            break
    if chosen_font is None:
        chosen_font = ImageFont.truetype(font_file, 12) if font_file else ImageFont.load_default()
    char_w = chosen_font.getlength("M") or 12 * 0.6
    line_h = max(16, round(chosen_font.size * 1.45))

    canvas_w = max(width, round(max_len * char_w + pad_x * 2))
    canvas_h = len(lines) * line_h + pad_y * 2
    img = Image.new("RGB", (canvas_w, canvas_h), colors["bg"])
    draw = ImageDraw.Draw(img)

    for row, line in enumerate(lines):
        x = pad_x
        y = pad_y + row * line_h
        for seg, role in line:
            if seg:
                draw.text((x, y), seg, font=chosen_font,
                          fill=colors.get(role, colors["fg"]))
                x += chosen_font.getlength(seg)
    output.parent.mkdir(parents=True, exist_ok=True)
    img.save(output)


def parse_color(value: str | None, default: str, name: str) -> str:
    if value is None:
        return default
    if not HEX_RE.match(value):
        raise argparse.ArgumentTypeError(f"--{name}: нужен HEX-цвет вида #RRGGBB, получено '{value}'")
    return value if value.startswith("#") else "#" + value


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Годовая ASCII-статистика по текстовым сообщениям экспорта Telegram")
    parser.add_argument("--input", "-i", required=True, type=Path, help="Путь к result.json")
    parser.add_argument("--year", "-y", required=True, type=int, help="Год для статистики")
    parser.add_argument("--output", "-o", default=Path("stats.png"), type=Path, help="Итоговый PNG")
    parser.add_argument("--txt-out", type=Path, help="Сохранить ASCII-таблицу в .txt")
    parser.add_argument("--json-out", type=Path, help="Сохранить сырые метрики в .json")
    parser.add_argument("--stopwords", type=Path, help="Файл стоп-слов (по одному слову на строку)")
    parser.add_argument("--top-topics", type=int, default=3, help="Сколько тем показать")
    parser.add_argument("--top-authors", type=int, default=3, help="Сколько авторов показать")
    parser.add_argument("--authors-map", type=Path, help="JSON-карта from_id/имя -> отображаемое имя")
    parser.add_argument("--bar-char", default="█", help="Символ полос (по умолчанию █)")
    parser.add_argument("--chart-height", type=int, default=18, help="Высота графика по месяцам в строках")
    parser.add_argument("--theme", choices=sorted(THEMES), default="green", help="Пресет цветов")
    parser.add_argument("--bg", help="Фон, HEX (например #0D1117)")
    parser.add_argument("--fg", help="Основной цвет текста, HEX")
    parser.add_argument("--title", help="Цвет заголовков, HEX")
    parser.add_argument("--accent", help="Цвет пика и 1-го места, HEX")
    parser.add_argument("--dim", help="Цвет рамок и подписей, HEX")
    parser.add_argument("--font", help="Путь к моноширинному TTF-шрифту с кириллицей")
    parser.add_argument("--width", type=int, default=1600, help="Ширина PNG в пикселях (альбомный формат)")
    parser.add_argument("--no-lemmatization", action="store_true",
                        help="Отключить лемматизацию (pymorphy2)")
    args = parser.parse_args(argv)
    args.bar_char = safe_text(args.bar_char or "█")[0]
    for key in ("bg", "fg", "title", "accent", "dim"):
        value = getattr(args, key)
        if value is not None:
            try:
                setattr(args, key, parse_color(value, value, key))
            except argparse.ArgumentTypeError as exc:
                parser.error(str(exc))
    return args


def resolve_colors(args: argparse.Namespace) -> dict[str, str]:
    preset = THEMES[args.theme]
    return {
        key: parse_color(getattr(args, key), preset[key], key)
        for key in ("bg", "fg", "title", "accent", "dim")
    }


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        colors = resolve_colors(args)
        data = json.loads(args.input.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, argparse.ArgumentTypeError) as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 1

    stopwords = load_stopwords(args.stopwords)
    stats = compute_stats(data, args.year, stopwords, not args.no_lemmatization)
    if args.authors_map:
        mapping = json.loads(args.authors_map.read_text(encoding="utf-8"))
        if not isinstance(mapping, dict):
            raise ValueError("--authors-map должен содержать JSON-объект")
        apply_author_map(stats, mapping)

    lines = build_ascii(stats, args.top_topics, args.top_authors, args.bar_char, args.chart_height)
    text_out = "\n".join("".join(seg for seg, _ in line) for line in lines) + "\n"

    if args.txt_out:
        args.txt_out.parent.mkdir(parents=True, exist_ok=True)
        args.txt_out.write_text(text_out, encoding="utf-8")
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    render_png(lines, args.output, colors, args.font, args.width)
    print(f"Готово: {args.output} ({stats['total']} текстовых сообщений за {args.year})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
