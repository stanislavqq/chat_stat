import unittest

from stats import apply_author_map, build_ascii, compute_stats, extract_text, in_year, load_stopwords
from topics import classify_topic, compute_topics


SAMPLE = {
    "name": "Тест Чат",
    "messages": [
        {"type": "service", "date": "2026-01-01T10:00:00", "action": "invite_members"},
        {"type": "message", "date": "2026-01-05T10:00:00", "from": "Аня", "from_id": "user1",
         "text": "", "text_entities": [], "photo": "file"},
        {"type": "message", "date": "2026-01-06T10:00:00", "from": "Аня", "from_id": "user1",
         "text": "Кот на диване",
         "text_entities": [{"type": "plain", "text": "Кот на диване"}]},
        {"type": "message", "date": "2026-03-10T12:00:00", "from": "Аня", "from_id": "user1",
         "text": ["Кот ", {"type": "text_link", "text": "гуляет", "href": "https://example.com"},
                  {"type": "custom_emoji", "text": "🐱", "document_id": ""}],
         "text_entities": [
             {"type": "plain", "text": "Кот "},
             {"type": "text_link", "text": "гуляет", "href": "https://example.com"},
             {"type": "custom_emoji", "text": "🐱", "document_id": ""},
         ]},
        {"type": "message", "date": "2026-03-11T12:00:00", "from": "Аня", "from_id": "user1",
         "text": "коты", "text_entities": [{"type": "plain", "text": "коты"}]},
        {"type": "message", "date": "2026-03-12T12:00:00", "from": "Аня Петрова", "from_id": "user1",
         "text": "диван", "text_entities": [{"type": "plain", "text": "диван"}]},
        {"type": "message", "date": "2026-03-13T12:00:00", "from": "Боря", "from_id": "user2",
         "text": [{"type": "plain", "text": "Кот "}, {"type": "link", "text": "https://t.me/x"}]},
        {"type": "message", "date": "2025-12-31T23:59:00", "from": "Боря", "from_id": "user2",
         "text": "прошлый год", "text_entities": [{"type": "plain", "text": "прошлый год"}]},
    ],
}


class StatsTests(unittest.TestCase):
    def test_extract_text_skips_links_and_custom_emoji(self):
        msg = SAMPLE["messages"][3]
        self.assertEqual(extract_text(msg), "Кот гуляет")
        self.assertEqual(extract_text(SAMPLE["messages"][6]).strip(), "Кот")

    def test_in_year_by_date_and_unixtime(self):
        self.assertTrue(in_year({"date": "2026-03-10T12:00:00"}, 2026))
        self.assertFalse(in_year({"date": "2025-12-31T23:59:00"}, 2026))
        self.assertTrue(in_year({"date_unixtime": "1767225600"}, 2026))  # 2026-01-01 UTC

    def test_compute_stats(self):
        stopwords = {"на"}
        stats = compute_stats(SAMPLE, 2026, stopwords, use_lemmatization=False)
        self.assertEqual(stats["total"], 5)
        self.assertEqual([m["count"] for m in stats["months"]], [1, 0, 4, 0, 0, 0, 0, 0, 0, 0, 0, 0])
        self.assertEqual(stats["peak"]["month"], "Март")
        self.assertEqual(stats["peak"]["count"], 4)
        self.assertAlmostEqual(stats["peak"]["share"], 4 / 5 * 100)
        self.assertEqual([(a["id"], a["count"], a["name"]) for a in stats["authors"]],
                         [("user1", 4, "Аня"), ("user2", 1, "Боря")])
        top_words = [w["word"] for w in stats["words"][:3]]
        self.assertEqual(top_words[0], "кот")
        self.assertIn("диване", top_words)
        self.assertNotIn("на", [w["word"] for w in stats["words"]])
        self.assertEqual(next(w for w in stats["words"] if w["word"] == "кот")["messages"], 3)

    def test_author_map_and_ascii(self):
        stats = compute_stats(SAMPLE, 2026, load_stopwords(None), use_lemmatization=False)
        apply_author_map(stats, {"user1": "Аноним"})
        self.assertEqual(stats["authors"][0]["name"], "Аноним")
        lines = build_ascii(stats, 3, 3, "█", 18)
        text = "\n".join("".join(seg for seg, _ in line) for line in lines)
        self.assertIn("=== Итоги года 2026 по сообщениям чата Тест Чат ===", text)
        self.assertIn("ПИК: Март", text)
        self.assertIn("Аноним", text)
        self.assertIn("█", text)
        self.assertIn("Мар*", text)
        self.assertNotIn("ЧАСТЫЕ СЛОВА", text)
        self.assertIn("ТЕМЫ ОБСУЖДЕНИЙ", text)
        self.assertGreaterEqual(len(text.splitlines()[0]), 120)
        for line in lines:
            self.assertLessEqual(sum(len(seg) for seg, _ in line), 140)

    def test_landscape_png(self):
        import tempfile
        from pathlib import Path
        from PIL import Image
        from stats import render_png, THEMES
        stats = compute_stats(SAMPLE, 2026, load_stopwords(None), use_lemmatization=False)
        lines = build_ascii(stats, 3, 3, "█", 18)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "landscape.png"
            render_png(lines, out, THEMES["green"], None, 1600)
            with Image.open(out) as img:
                width, height = img.size
            self.assertEqual(width, 1600)
            self.assertLess(height, width)

    def test_topic_classification(self):
        self.assertEqual(classify_topic("Новая нейросеть пишет код на Python"), "ИИ, код и технологии")
        self.assertEqual(classify_topic("Цена подорожника выросла до 65 рублей"), "Деньги, цены и транспорт")
        self.assertEqual(classify_topic("С Новым годом!"), "Праздники и поздравления")
        self.assertIsNone(classify_topic("Ага"))
        result = compute_topics(["код на python", "нейросеть", "ага"])
        self.assertEqual(result["classified"], 2)
        self.assertEqual(result["total"], 3)
        self.assertEqual(result["items"][0], {
            "topic": "ИИ, код и технологии", "count": 2, "share": 100.0,
        })

    def test_colors_override_and_defaults(self):
        from stats import parse_args, resolve_colors
        args = parse_args(["-i", "result.json", "-y", "2026"])
        self.assertEqual(args.bar_char, "█")
        self.assertEqual(args.top_topics, 3)
        self.assertEqual(args.top_authors, 3)
        self.assertEqual(resolve_colors(args)["fg"], "#7EE787")
        args.bg = "112233"
        args.accent = "#FF00AA"
        colors = resolve_colors(args)
        self.assertEqual(colors["bg"], "#112233")
        self.assertEqual(colors["accent"], "#FF00AA")
        import contextlib, io
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            parse_args(["-i", "result.json", "-y", "2026", "--fg", "red"])


if __name__ == "__main__":
    unittest.main()
