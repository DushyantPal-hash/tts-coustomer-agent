import argparse
import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import html
import json
import re
import shutil
import uuid
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

import aiohttp
from edge_tts.exceptions import EdgeTTSException
from pydub.exceptions import CouldntDecodeError, CouldntEncodeError

from main import (
    DEFAULT_VOICE_GENDERS,
    LANGUAGE_NAMES,
    MAX_SCRIPT_LENGTH,
    VOICE_MAP,
    generate_language,
    parse_dialogue,
)

WEB_ROOT = Path(__file__).resolve().parent / "web"
OUTPUT_ROOT = Path(__file__).resolve().parent / "output" / "web"
MAX_REQUEST_BYTES = MAX_SCRIPT_LENGTH * 4 + 1024
GOOGLE_TRANSLATE_URL = "https://translate.googleapis.com/translate_a/single"
MAX_TRANSLATION_QUERY_BYTES = 4000
LANGUAGE_ORDER = ("en", "hi", "te", "ta")
JOB_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")
CSS_IMPORT_PATTERN = re.compile(
    r'@import\s+url\(["\']\./([a-z0-9-]+\.css)["\']\);'
)
HINDI_GENDER_PAIRS = (
    ("चाहता हूँ", "चाहती हूँ"),
    ("चाहता हूं", "चाहती हूं"),
    ("करता हूँ", "करती हूँ"),
    ("करता हूं", "करती हूं"),
    ("सकता हूँ", "सकती हूँ"),
    ("सकता हूं", "सकती हूं"),
    ("रहा हूँ", "रही हूँ"),
    ("रहा हूं", "रही हूं"),
    ("गया हूँ", "गई हूँ"),
    ("गया हूं", "गई हूं"),
    ("आया हूँ", "आई हूँ"),
    ("आया हूं", "आई हूं"),
    ("चाहूँगा", "चाहूँगी"),
    ("चाहूंगा", "चाहूंगी"),
    ("करूँगा", "करूँगी"),
    ("करूंगा", "करूंगी"),
    ("जाऊँगा", "जाऊँगी"),
    ("जाऊंगा", "जाऊंगी"),
    ("रखूँगा", "रखूँगी"),
    ("रखूंगा", "रखूंगी"),
    ("दूँगा", "दूँगी"),
    ("दूंगा", "दूंगी"),
    ("लूँगा", "लूँगी"),
    ("लूंगा", "लूंगी"),
    ("हूँगा", "हूँगी"),
    ("हूंगा", "हूंगी"),
)
HINDI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
HINDI_NUMBER_PATTERN = re.compile(
    r"(?<!\w)(?P<currency>₹\s*)?(?P<sign>-)?"
    r"(?P<number>(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?)"
    r"(?P<percent>\s*%)?(?!\w)"
)
HINDI_SMALL_NUMBERS = (
    "शून्य", "एक", "दो", "तीन", "चार", "पाँच", "छह", "सात", "आठ", "नौ",
    "दस", "ग्यारह", "बारह", "तेरह", "चौदह", "पंद्रह", "सोलह", "सत्रह",
    "अठारह", "उन्नीस", "बीस", "इक्कीस", "बाईस", "तेईस", "चौबीस", "पच्चीस",
    "छब्बीस", "सत्ताईस", "अट्ठाईस", "उनतीस", "तीस", "इकतीस", "बत्तीस",
    "तैंतीस", "चौंतीस", "पैंतीस", "छत्तीस", "सैंतीस", "अड़तीस", "उनतालीस",
    "चालीस", "इकतालीस", "बयालीस", "तैंतालीस", "चवालीस", "पैंतालीस",
    "छियालीस", "सैंतालीस", "अड़तालीस", "उनचास", "पचास", "इक्यावन",
    "बावन", "तिरपन", "चौवन", "पचपन", "छप्पन", "सत्तावन", "अट्ठावन",
    "उनसठ", "साठ", "इकसठ", "बासठ", "तिरसठ", "चौंसठ", "पैंसठ", "छियासठ",
    "सड़सठ", "अड़सठ", "उनहत्तर", "सत्तर", "इकहत्तर", "बहत्तर", "तिहत्तर",
    "चौहत्तर", "पचहत्तर", "छिहत्तर", "सतहत्तर", "अठहत्तर", "उन्नासी",
    "अस्सी", "इक्यासी", "बयासी", "तिरासी", "चौरासी", "पचासी", "छियासी",
    "सतासी", "अट्ठासी", "नवासी", "नब्बे", "इक्यानवे", "बानवे", "तिरानवे",
    "चौरानवे", "पंचानवे", "छियानवे", "सत्तानवे", "अट्ठानवे", "निन्यानवे",
)
ENGLISH_NUMBER_WORDS = {
    "zero": "शून्य",
    "one": "एक",
    "two": "दो",
    "three": "तीन",
    "four": "चार",
    "five": "पाँच",
    "six": "छह",
    "seven": "सात",
    "eight": "आठ",
    "nine": "नौ",
    "ten": "दस",
    "eleven": "ग्यारह",
    "twelve": "बारह",
    "thirteen": "तेरह",
    "fourteen": "चौदह",
    "fifteen": "पंद्रह",
    "sixteen": "सोलह",
    "seventeen": "सत्रह",
    "eighteen": "अठारह",
    "nineteen": "उन्नीस",
    "twenty": "बीस",
    "thirty": "तीस",
    "forty": "चालीस",
    "fifty": "पचास",
    "sixty": "साठ",
    "seventy": "सत्तर",
    "eighty": "अस्सी",
    "ninety": "नब्बे",
    "hundred": "सौ",
    "thousand": "हजार",
    "lakh": "लाख",
    "crore": "करोड़",
}
ENGLISH_NUMBER_PATTERN = re.compile(
    r"(?<![A-Za-z])(?:" + "|".join(
        re.escape(word) for word in sorted(ENGLISH_NUMBER_WORDS, key=len, reverse=True)
    ) + r")(?![A-Za-z])",
    re.IGNORECASE,
)


class TranslationError(RuntimeError):
    pass


def adjust_hindi_speaker_gender(text: str, speaker: str) -> str:
    if speaker not in ("customer", "agent"):
        raise ValueError("Speaker must be 'customer' or 'agent'.")
    target_gender = DEFAULT_VOICE_GENDERS[speaker]
    return adjust_hindi_speaker_gender_for_voice(text, speaker, target_gender)


def adjust_hindi_speaker_gender_for_voice(text: str, speaker: str,
                                          gender: str) -> str:
    if speaker not in ("customer", "agent"):
        raise ValueError("Speaker must be 'customer' or 'agent'.")
    if gender not in ("female", "male"):
        raise ValueError("Voice gender must be 'female' or 'male'.")
    for masculine, feminine in HINDI_GENDER_PAIRS:
        source, replacement = (masculine, feminine) if gender == "female" else (
            feminine, masculine
        )
        text = text.replace(source, replacement)
    return text


DEVANAGARI_RANGE = (0x0900, 0x097F)
TELUGU_RANGE = (0x0C00, 0x0C7F)
TAMIL_RANGE = (0x0B80, 0x0BFF)
LANGUAGE_SCRIPT_RANGES = {
    "hi": DEVANAGARI_RANGE,
    "te": TELUGU_RANGE,
    "ta": TAMIL_RANGE,
}


def detect_dialogue_language(turns: list) -> str:
    counts = {language: 0 for language in LANGUAGE_SCRIPT_RANGES}
    for turn in turns:
        for character in turn["text"]:
            codepoint = ord(character)
            for language, (start, end) in LANGUAGE_SCRIPT_RANGES.items():
                if start <= codepoint <= end:
                    counts[language] += 1
                    break
    detected = max(counts, key=counts.get)
    return detected if counts[detected] else "en"


def number_to_hindi_words(number: int) -> str:
    if number < 0:
        return f"माइनस {number_to_hindi_words(-number)}"
    if number < 100:
        return HINDI_SMALL_NUMBERS[number]
    if number < 1000:
        hundreds, remainder = divmod(number, 100)
        words = f"{HINDI_SMALL_NUMBERS[hundreds]} सौ"
        return words + (f" {number_to_hindi_words(remainder)}" if remainder else "")

    words = []
    for scale, name in ((10000000, "करोड़"), (100000, "लाख"), (1000, "हजार")):
        group, number = divmod(number, scale)
        if group:
            words.append(f"{number_to_hindi_words(group)} {name}")
    if number:
        words.append(number_to_hindi_words(number))
    return " ".join(words)


def hindi_words_for_numeric_value(value: str) -> str:
    normalized = value.replace(",", "")
    integer_part, decimal_part = (normalized.split(".", 1) + [""])[:2]
    if len(integer_part) >= 13 or (10 <= len(integer_part) <= 12 and "," not in value):
        words = " ".join(HINDI_SMALL_NUMBERS[int(digit)] for digit in integer_part)
    else:
        digits = integer_part.lstrip("0") or "0"
        words = number_to_hindi_words(int(digits))
    if decimal_part:
        words += " पॉइंट " + " ".join(
            HINDI_SMALL_NUMBERS[int(digit)] for digit in decimal_part
        )
    return words


def convert_hindi_numbers_to_hindi_words(text: str) -> str:
    text = text.translate(HINDI_DIGITS)

    def replace_number(match):
        words = hindi_words_for_numeric_value(match.group("number"))
        if match.group("sign") == "-":
            words = f"माइनस {words}"
        if match.group("currency"):
            words += " rupees"
        if match.group("percent"):
            words += " percent"
        return words

    text = HINDI_NUMBER_PATTERN.sub(replace_number, text)
    text = re.sub(r"rupees\s+रुप(?:ये|ए)", "rupees", text)
    return ENGLISH_NUMBER_PATTERN.sub(
        lambda match: ENGLISH_NUMBER_WORDS[match.group().lower()], text
    )


def naturalize_hindi_conversation(text: str) -> str:
    text = text.replace("भुगतान", "payment")
    text = re.sub(r"(?<!\w)महान\s+है(?!\w)", "ठीक है", text)
    return re.sub(r"(?<!\w)महान(?=\s*[.!?।,]|$)", "ठीक है", text)


def read_stylesheet(filename: str) -> bytes:
    css_path = WEB_ROOT / "css" / filename
    stylesheet = css_path.read_text(encoding="utf-8")
    if filename == "style.css":
        stylesheet = CSS_IMPORT_PATTERN.sub(
            lambda match: (css_path.parent / match.group(1)).read_text(
                encoding="utf-8"
            ),
            stylesheet,
        )
    return stylesheet.encode("utf-8")


def translate_texts(texts: list, target_language: str,
                    source_language: str = "en") -> list:
    if source_language == target_language:
        return list(texts)
    translated = []
    try:
        for text in texts:
            if len(text.encode("utf-8")) > MAX_TRANSLATION_QUERY_BYTES:
                raise TranslationError(
                    "Each dialogue turn must be 4,000 UTF-8 bytes or fewer for translation."
                )
            query = urlencode({
                "client": "gtx",
                "sl": source_language,
                "tl": target_language,
                "dt": "t",
                "q": text,
            })
            request = Request(
                f"{GOOGLE_TRANSLATE_URL}?{query}",
                headers={"User-Agent": "Mozilla/5.0"},
            )
            with urlopen(request, timeout=30) as response:
                response_data = json.loads(response.read().decode("utf-8"))
            segments = response_data[0]
            translation = html.unescape("".join(
                segment[0] for segment in segments if segment and segment[0]
            )).strip()
            if not translation:
                raise TranslationError("Google returned an empty translation.")
            translated.append(translation)
    except HTTPError as exc:
        raise TranslationError(
            f"Google's free translation endpoint returned HTTP {exc.code}; it may be rate-limited."
        ) from exc
    except (TimeoutError, URLError) as exc:
        raise TranslationError(
            "Google's free translation endpoint could not be reached. Check the internet connection."
        ) from exc
    except (IndexError, KeyError, TypeError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TranslationError("Google's free translation endpoint returned an invalid response.") from exc
    return translated


async def translate_dialogue(turns: list,
                             voice_genders: dict = None) -> dict:
    if voice_genders is None:
        voice_genders = DEFAULT_VOICE_GENDERS
    source_language = detect_dialogue_language(turns)
    source_texts = [turn["text"] for turn in turns]
    target_languages = [
        language for language in LANGUAGE_ORDER if language != source_language
    ]
    translations = await asyncio.gather(*(
        asyncio.to_thread(
            translate_texts, source_texts, language, source_language
        )
        for language in target_languages
    ))
    scripts = {
        source_language: [
            {
                "speaker": turn["speaker"],
                "text": (
                    convert_hindi_numbers_to_hindi_words(
                        naturalize_hindi_conversation(
                            adjust_hindi_speaker_gender_for_voice(
                                turn["text"],
                                turn["speaker"],
                                voice_genders[turn["speaker"]],
                            )
                        )
                    )
                    if source_language == "hi" else turn["text"]
                ),
            }
            for turn in turns
        ]
    }
    for language, translated_texts in zip(target_languages, translations):
        scripts[language] = [
            {
                "speaker": turn["speaker"],
                "text": (
                    convert_hindi_numbers_to_hindi_words(
                        naturalize_hindi_conversation(
                            adjust_hindi_speaker_gender_for_voice(
                                translated_text,
                                turn["speaker"],
                                voice_genders[turn["speaker"]],
                            )
                        )
                    )
                    if language == "hi" else translated_text
                ),
            }
            for turn, translated_text in zip(turns, translated_texts)
        ]
    return scripts


async def generate_all_languages(turns: list, job_id: str,
                                 voice_genders: dict = None):
    if voice_genders is None:
        voice_genders = DEFAULT_VOICE_GENDERS
    scripts = await translate_dialogue(turns, voice_genders)
    for language in LANGUAGE_ORDER:
        await generate_language(
            language,
            scripts[language],
            job_id,
            OUTPUT_ROOT,
            300,
            "+15%",
            "+20%",
            voice_genders=voice_genders,
        )


class StudioHandler(BaseHTTPRequestHandler):
    def _send(self, status: int, content_type: str, body: bytes,
              extra_headers=None, cache_control: str = "no-store"):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache_control)
        for name, value in (extra_headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, data: dict):
        body = json.dumps(data).encode("utf-8")
        self._send(status, "application/json; charset=utf-8", body)

    def _serve_audio(self, job_id: str, language: str, download: bool):
        if not JOB_ID_PATTERN.fullmatch(job_id) or language not in VOICE_MAP:
            self._send_json(404, {"error": "Audio not found."})
            return
        audio_path = OUTPUT_ROOT / job_id / language / f"{job_id}-{language}.mp3"
        try:
            audio = audio_path.read_bytes()
        except FileNotFoundError:
            self._send_json(404, {"error": "Audio not found."})
            return
        except OSError as exc:
            self._send_json(500, {"error": f"Unable to read generated audio: {exc}"})
            return
        disposition = "attachment" if download else "inline"
        filename = f"freevoice-{language}.mp3"
        self._send(
            200,
            "audio/mpeg",
            audio,
            {"Content-Disposition": f'{disposition}; filename="{filename}"'},
        )

    def do_GET(self):
        path = urlsplit(self.path).path
        audio_match = re.fullmatch(r"/api/(audio|download)/([^/]+)/([^/]+)", path)
        if audio_match:
            kind, job_id, language = audio_match.groups()
            self._serve_audio(job_id, language, kind == "download")
            return

        css_match = re.fullmatch(r"/css/([a-z0-9-]+\.css)", path)
        if css_match:
            try:
                body = read_stylesheet(css_match.group(1))
            except FileNotFoundError:
                self._send_json(404, {"error": "Not found."})
                return
            except OSError as exc:
                self._send_json(500, {"error": f"Unable to load the stylesheet: {exc}"})
                return
            self._send(
                200,
                "text/css; charset=utf-8",
                body,
                cache_control="public, max-age=300",
            )
            return

        pages = {
            "/": ("index.html", "text/html; charset=utf-8"),
            "/app.js": ("app.js", "text/javascript; charset=utf-8"),
            "/favicon.svg": ("favicon.svg", "image/svg+xml"),
        }
        page = pages.get(path)
        if page is None:
            self._send_json(404, {"error": "Not found."})
            return
        filename, content_type = page
        try:
            body = (WEB_ROOT / filename).read_bytes()
        except OSError as exc:
            self._send_json(500, {"error": f"Unable to load the web interface: {exc}"})
            return
        self._send(
            200,
            content_type,
            body,
            cache_control="public, max-age=300",
        )

    def do_POST(self):
        if urlsplit(self.path).path != "/api/generate":
            self._send_json(404, {"error": "Not found."})
            return
        if self.headers.get_content_type() != "application/json":
            self._send_json(415, {"error": "Send the request as application/json."})
            return
        try:
            content_length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            self._send_json(400, {"error": "A valid Content-Length header is required."})
            return
        if content_length < 0:
            self._send_json(400, {"error": "Content-Length cannot be negative."})
            return
        if content_length > MAX_REQUEST_BYTES:
            self._send_json(413, {"error": "The request is too large."})
            return
        try:
            payload = json.loads(self.rfile.read(content_length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json(400, {"error": "The request body must be valid JSON."})
            return
        if not isinstance(payload, dict):
            self._send_json(400, {"error": "The request body must be a JSON object."})
            return

        text = payload.get("text")
        if not isinstance(text, str):
            self._send_json(400, {"error": "Enter a script before generating audio."})
            return

        voice_genders = {}
        for speaker in ("customer", "agent"):
            gender = payload.get(
                f"{speaker}_gender", DEFAULT_VOICE_GENDERS[speaker]
            )
            if gender not in ("female", "male"):
                self._send_json(
                    400,
                    {"error": f"{speaker.title()} voice must be female or male."},
                )
                return
            voice_genders[speaker] = gender

        try:
            turns = parse_dialogue(text)
        except ValueError as exc:
            self._send_json(400, {"error": str(exc)})
            return
        job_id = uuid.uuid4().hex
        job_directory = OUTPUT_ROOT / job_id
        try:
            asyncio.run(generate_all_languages(turns, job_id, voice_genders))
        except (EdgeTTSException, aiohttp.ClientError,
                asyncio.TimeoutError, OSError, RuntimeError, ValueError,
                CouldntDecodeError, CouldntEncodeError) as exc:
            if job_directory.exists():
                shutil.rmtree(job_directory)
            self._send_json(502, {"error": f"Audio generation failed: {exc}"})
            return

        self._send_json(200, {
            "job_id": job_id,
            "languages": [
                {"code": code, "name": LANGUAGE_NAMES[code]}
                for code in LANGUAGE_ORDER
            ],
            "voices": voice_genders,
        })


def main():
    parser = argparse.ArgumentParser(description="Run the FreeVoice Studio web interface.")
    parser.add_argument("--host", default="127.0.0.1", help="Interface to bind (default: 127.0.0.1).")
    parser.add_argument("--port", type=int, default=8000, help="Port to listen on (default: 8000).")
    args = parser.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), StudioHandler)
    print(f"FreeVoice Studio is running at http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping FreeVoice Studio.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
