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

        def fake_translate(_texts, language, _source):
            if language == "hi":
                return [
                    "मैं भुगतान करना चाहता हूँ।",
                    "मैं मदद कर सकती हूं। महान",
                ]
            return ["translation", "translation"]

        with patch("web_app.translate_texts", side_effect=fake_translate):
            scripts = asyncio.run(web_app.translate_dialogue(turns))

        self.assertEqual(scripts["hi"][0]["text"], "मैं payment करना चाहती हूँ।")
        self.assertEqual(scripts["hi"][1]["text"], "मैं मदद कर सकता हूं। ठीक है")

    def test_dialogue_language_is_detected_from_supported_scripts(self):
        examples = {
            "hi": "नमस्ते, मुझे मदद चाहिए।",
            "te": "నమస్తే, నాకు సహాయం కావాలి.",
            "ta": "வணக்கம், எனக்கு உதவி வேண்டும்.",
        }
        for language, text in examples.items():
            with self.subTest(language=language):
                self.assertEqual(
                    web_app.detect_dialogue_language([{"text": text}]),
                    language,
                )
        self.assertEqual(
            web_app.detect_dialogue_language([{"text": "Hello, I need help."}]),
            "en",
        )

    def test_non_english_input_generates_all_four_language_scripts(self):
        turns = [
            {"speaker": "customer", "text": "मैं भुगतान करने के बाद रखूँगा।"},
            {"speaker": "agent", "text": "मैं मदद कर सकता हूँ।"},
        ]
        translated_targets = []

        def fake_translate(texts, target, source):
            translated_targets.append((target, source))
            return [f"{target}: {text}" for text in texts]

        with patch("web_app.translate_texts", side_effect=fake_translate):
            scripts = asyncio.run(web_app.translate_dialogue(
                turns,
                {"customer": "female", "agent": "male"},
            ))

        self.assertEqual(set(scripts), {"en", "hi", "te", "ta"})
        self.assertEqual(
            scripts["hi"][0]["text"],
            "मैं payment करने के बाद रखूँगी।",
        )
        self.assertEqual(scripts["hi"][1]["text"], "मैं मदद कर सकता हूँ।")
        self.assertEqual(
            translated_targets,
            [("en", "hi"), ("te", "hi"), ("ta", "hi")],
        )

    def test_hindi_gender_forms_follow_selected_voice_gender(self):
        self.assertEqual(
            web_app.adjust_hindi_speaker_gender_for_voice(
                "मैं जानना चाहता हूँ।", "customer", "female"
            ),
            "मैं जानना चाहती हूँ।",
        )
        self.assertEqual(
            web_app.adjust_hindi_speaker_gender_for_voice(
                "मैं जानना चाहती हूँ।", "agent", "male"
            ),
            "मैं जानना चाहता हूँ।",
        )
        self.assertEqual(
            web_app.adjust_hindi_speaker_gender_for_voice(
                "मैं पैसे रखूँगा।", "customer", "female"
            ),
            "मैं पैसे रखूँगी।",
        )
        self.assertEqual(
            web_app.adjust_hindi_speaker_gender_for_voice(
                "मैं पैसे रखूंगी।", "agent", "male"
            ),
            "मैं पैसे रखूंगा।",
        )

    def test_hindi_speech_uses_requested_conversational_wording(self):
        self.assertEqual(
            web_app.naturalize_hindi_conversation(
                "भुगतान कर दीजिए। यह महान है।"
            ),
            "payment कर दीजिए। यह ठीक है।",
        )
        self.assertEqual(
            web_app.naturalize_hindi_conversation("यह एक महान व्यक्ति हैं।"),
            "यह एक महान व्यक्ति हैं।",
        )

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

    def test_free_translation_uses_detected_source_language(self):
        response = FakeResponse(json.dumps([
            [["Hello there", None, None, None]],
            None,
            "hi",
        ]).encode("utf-8"))
        with patch("web_app.urlopen", return_value=response) as urlopen:
            translated = web_app.translate_texts(
                ["नमस्ते"], "en", source_language="hi"
            )

        self.assertEqual(translated, ["Hello there"])
        request = urlopen.call_args.args[0]
        query = parse_qs(urlsplit(request.full_url).query)
        self.assertEqual(query["sl"], ["hi"])
        self.assertEqual(query["tl"], ["en"])

    def test_free_translation_enforces_request_size_limit(self):
        with self.assertRaisesRegex(web_app.TranslationError, "4,000 UTF-8 bytes"):
            web_app.translate_texts(["x" * 4001], "hi")

    def test_generate_all_languages_preserves_both_speakers(self):
        turns = [
            {"speaker": "customer", "text": "A customer question"},
            {"speaker": "agent", "text": "An agent reply"},
        ]
        generated = []

        async def fake_translate(_turns, _voice_genders):
            return {language: turns for language in web_app.LANGUAGE_ORDER}

        async def fake_generate(language, translated_turns, *args, **kwargs):
            generated.append((language, translated_turns, args, kwargs))

        with patch("web_app.translate_dialogue", side_effect=fake_translate), \
                patch("web_app.generate_language", side_effect=fake_generate):
            asyncio.run(web_app.generate_all_languages(turns, "job-id"))

        self.assertEqual([item[0] for item in generated], ["en", "hi", "te", "ta"])
        self.assertTrue(all(item[1] == turns for item in generated))
        self.assertTrue(all(item[2][-2:] == ("+15%", "+20%") for item in generated))
        self.assertTrue(all(
            item[3]["voice_genders"] == web_app.DEFAULT_VOICE_GENDERS
            for item in generated
        ))


if __name__ == "__main__":
    unittest.main()
