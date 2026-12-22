import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import main
from pydub import AudioSegment


class GenerateLanguageTests(unittest.TestCase):
    def test_saves_only_combined_audio_and_speeds_up_agent(self):
        requests = []

        async def fake_synthesize(text, voice, rate, semaphore):
            requests.append((voice, rate))
            return AudioSegment.silent(duration=100, frame_rate=24000)

        turns = [
            {"speaker": "customer", "text": "Hi", "pause_after_ms": 600},
            {"speaker": "agent", "text": "Hello", "pre_pause_ms": 350},
        ]
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch("main.synthesize", side_effect=fake_synthesize):
                result = asyncio.run(main.generate_language(
                    "en", turns, "admissions", Path(temp_dir), 300, "+15%", "+20%"
                ))

            expected = Path(temp_dir) / "admissions" / "en" / "admissions-en.mp3"
            self.assertEqual(result, expected)
            self.assertTrue(expected.is_file())
            self.assertEqual(
                [path for path in Path(temp_dir).rglob("*") if path.is_file()],
                [expected],
            )
            self.assertEqual([rate for _, rate in requests], ["+15%", "+20%"])
            duration_ms = len(AudioSegment.from_file(expected, format="mp3"))
            self.assertGreaterEqual(duration_ms, 750)
            self.assertLessEqual(duration_ms, 900)

    def test_parses_labeled_multiline_dialogue(self):
        turns = main.parse_dialogue(
            "Customer: Hi there.\nI have a question.\n\nAgent: Happy to help."
        )
        self.assertEqual(turns, [
            {"speaker": "customer", "text": "Hi there. I have a question."},
            {"speaker": "agent", "text": "Happy to help."},
        ])

    def test_parses_localized_speaker_labels(self):
        turns = main.parse_dialogue("ग्राहक: नमस्ते।\nएजेंट: नमस्कार।")
        self.assertEqual(
            [turn["speaker"] for turn in turns],
            ["customer", "agent"],
        )

    def test_rejects_dialogue_without_both_speakers(self):
        with self.assertRaisesRegex(ValueError, "Start each turn"):
            main.parse_dialogue("Hi, I need help.")
        with self.assertRaisesRegex(ValueError, "at least one Customer"):
            main.parse_dialogue("Customer: Hi.")

    def test_selected_genders_choose_matching_voices(self):
        requests = []

        async def fake_synthesize(text, voice, rate, semaphore):
            requests.append(voice)
            return AudioSegment.silent(duration=100, frame_rate=24000)

        with tempfile.TemporaryDirectory() as temp_dir:
            with patch("main.synthesize", side_effect=fake_synthesize):
                asyncio.run(main.generate_language(
                    "hi",
                    [
                        {"speaker": "customer", "text": "नमस्ते"},
                        {"speaker": "agent", "text": "नमस्कार"},
                    ],
                    "genders",
                    Path(temp_dir),
                    300,
                    "+15%",
                    "+20%",
                    {"customer": "male", "agent": "female"},
                ))

        self.assertEqual(requests, ["hi-IN-MadhurNeural", "hi-IN-SwaraNeural"])


if __name__ == "__main__":
    unittest.main()
