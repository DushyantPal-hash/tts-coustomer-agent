import asyncio
import json
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from urllib.request import urlopen

import web_app


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return self.body


class WebStaticAssetTests(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), web_app.StudioHandler)
        self.server_thread = threading.Thread(target=self.server.serve_forever)
        self.server_thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.server_thread.join()

    def test_css_files_are_served_with_css_content_type(self):
        with urlopen(f"{self.base_url}/") as response:
            page = response.read().decode("utf-8")
        self.assertIn('href="/css/style.css"', page)

        with urlopen(f"{self.base_url}/css/style.css") as response:
            stylesheet = response.read().decode("utf-8")
            self.assertEqual(response.headers.get_content_type(), "text/css")
            self.assertEqual(
                response.headers.get("Cache-Control"),
                "public, max-age=300",
            )

        self.assertIn(":root {", stylesheet)
        self.assertIn(".site-footer {", stylesheet)
        self.assertNotIn("@import", stylesheet)
        with urlopen(f"{self.base_url}/css/footer.css") as response:
            self.assertIn("footer {", response.read().decode("utf-8"))


class WebTranslationTests(unittest.TestCase):
    def test_hindi_first_person_gender_matches_speaker(self):
        self.assertEqual(
            web_app.adjust_hindi_speaker_gender("मैं और जानना चाहता हूँ।", "customer"),
            "मैं और जानना चाहती हूँ।",
        )
        self.assertEqual(
            web_app.adjust_hindi_speaker_gender("मैं मदद कर सकती हूं।", "agent"),
            "मैं मदद कर सकता हूं।",
        )

    def test_hindi_numbers_use_natural_hindi_words(self):
        self.assertEqual(
            web_app.convert_hindi_numbers_to_hindi_words(
                "मुझे ₹15,000 चाहिए और 3% टैक्स है।"
            ),
            "मुझे पंद्रह हजार rupees चाहिए और तीन percent टैक्स है।",
        )
        self.assertEqual(
            web_app.convert_hindi_numbers_to_hindi_words("मेरे पास १२ ग्राहक हैं।"),
            "मेरे पास बारह ग्राहक हैं।",
        )
        self.assertEqual(
            web_app.convert_hindi_numbers_to_hindi_words("मेरे पास 1 form भरा है।"),
            "मेरे पास एक form भरा है।",
        )
        self.assertEqual(
            web_app.convert_hindi_numbers_to_hindi_words("मेरे पास one form है।"),
            "मेरे पास एक form है।",
        )

    def test_translated_hindi_turns_use_customer_feminine_and_agent_masculine(self):
        turns = [
            {"speaker": "customer", "text": "I want to know more."},
            {"speaker": "agent", "text": "I can help."},
        ]

        def fake_translate(_texts, language):
            if language == "hi":
                return ["मैं और जानना चाहता हूँ।", "मैं मदद कर सकती हूं।"]
            return ["translation", "translation"]

        with patch("web_app.translate_texts", side_effect=fake_translate):
            scripts = asyncio.run(web_app.translate_dialogue(turns))

        self.assertEqual(scripts["hi"][0]["text"], "मैं और जानना चाहती हूँ।")
        self.assertEqual(scripts["hi"][1]["text"], "मैं मदद कर सकता हूं।")

    def test_free_translation_request_returns_decoded_text(self):
        response = FakeResponse(json.dumps([
            [["Hola &amp; gracias", "Hello & thanks", None, None]],
            None,
            "en",
        ]).encode("utf-8"))
        with patch("web_app.urlopen", return_value=response) as urlopen:
            translated = web_app.translate_texts(["Hello & thanks"], "hi")

        self.assertEqual(translated, ["Hola & gracias"])
        request = urlopen.call_args.args[0]
        query = parse_qs(urlsplit(request.full_url).query)
        self.assertEqual(query["sl"], ["en"])
        self.assertEqual(query["tl"], ["hi"])
        self.assertNotIn("key=", request.full_url)

    def test_free_translation_enforces_request_size_limit(self):
        with self.assertRaisesRegex(web_app.TranslationError, "4,000 UTF-8 bytes"):
            web_app.translate_texts(["x" * 4001], "hi")

    def test_generate_all_languages_preserves_both_speakers(self):
        turns = [
            {"speaker": "customer", "text": "A customer question"},
            {"speaker": "agent", "text": "An agent reply"},
        ]
        generated = []

        async def fake_translate(_turns):
            return {language: turns for language in web_app.LANGUAGE_ORDER}

        async def fake_generate(language, translated_turns, *args):
            generated.append((language, translated_turns, args))

        with patch("web_app.translate_dialogue", side_effect=fake_translate), \
                patch("web_app.generate_language", side_effect=fake_generate):
            asyncio.run(web_app.generate_all_languages(turns, "job-id"))

        self.assertEqual([item[0] for item in generated], ["en", "hi", "te", "ta"])
        self.assertTrue(all(item[1] == turns for item in generated))
        self.assertTrue(all(item[2][-2:] == ("+15%", "+20%") for item in generated))


if __name__ == "__main__":
    unittest.main()
