import argparse
import asyncio
from io import BytesIO
import json
import re
import sys
from pathlib import Path

import edge_tts
from pydub import AudioSegment

VOICE_GENDER_MAP = {
    "en": {"female": "en-IN-NeerjaNeural", "male": "en-IN-PrabhatNeural"},
    "hi": {"female": "hi-IN-SwaraNeural", "male": "hi-IN-MadhurNeural"},
    "ta": {"female": "ta-IN-PallaviNeural", "male": "ta-IN-ValluvarNeural"},
    "te": {"female": "te-IN-ShrutiNeural", "male": "te-IN-MohanNeural"},
}

DEFAULT_VOICE_GENDERS = {"customer": "female", "agent": "male"}
VOICE_MAP = {
    lang: {
        speaker: VOICE_GENDER_MAP[lang][gender]
        for speaker, gender in DEFAULT_VOICE_GENDERS.items()
    }
    for lang in VOICE_GENDER_MAP
}
LANGUAGE_NAMES = {"en": "English", "hi": "Hindi", "ta": "Tamil", "te": "Telugu"}
MAX_CONCURRENT_SYNTHESIS = 4
MAX_SCRIPT_LENGTH = 10000
MAX_TURNS = 50

def safe_name(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "_", value).strip("_").lower() or "scenario"

def parse_dialogue(text: str) -> list:
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Enter a script before generating audio.")
    if len(text) > MAX_SCRIPT_LENGTH:
        raise ValueError(f"Scripts must be {MAX_SCRIPT_LENGTH} characters or fewer.")

    turns = []
    current_speaker = None
    current_text = []
    speaker_labels = {
        "customer": ("customer", "ग्राहक", "வாடிக்கையாளர்", "కస్టమర్"),
        "agent": ("agent", "एजेंट", "முகவர்", "ఏజెంట్"),
    }
    labels = {
        label.casefold(): speaker
        for speaker, names in speaker_labels.items()
        for label in names
    }
    speaker_pattern = re.compile(
        r"^(" + "|".join(
            re.escape(label) for label in sorted(labels, key=len, reverse=True)
        ) + r")\s*:\s*(.*)$",
        re.IGNORECASE,
    )

    def save_turn():
        if current_speaker is None:
            return
        turn_text = " ".join(current_text).strip()
        if not turn_text:
            raise ValueError(f"{current_speaker.title()} turns cannot be empty.")
        turns.append({"speaker": current_speaker, "text": turn_text})
        if len(turns) > MAX_TURNS:
            raise ValueError(f"Scripts must have {MAX_TURNS} turns or fewer.")

    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        match = speaker_pattern.match(line)
        if match:
            save_turn()
            current_speaker = labels[match.group(1).casefold()]
            current_text = [match.group(2).strip()] if match.group(2).strip() else []
        elif current_speaker is None:
            raise ValueError("Start each turn with 'Customer:' or 'Agent:'.")
        else:
            current_text.append(line)
    save_turn()

    speakers = {turn["speaker"] for turn in turns}
    if "customer" not in speakers or "agent" not in speakers:
        raise ValueError("Include at least one Customer turn and one Agent turn.")
    return turns

async def synthesize_mp3(text: str, voice: str, rate: str,
                        semaphore: asyncio.Semaphore) -> bytes:
    communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate)
    audio = bytearray()
    async with semaphore:
        async for message in communicate.stream():
            if message["type"] == "audio":
                chunk = message.get("data")
                if chunk is None:
                    raise RuntimeError(f"Audio chunk from voice {voice} has no data.")
                audio.extend(chunk)
    if not audio:
        raise RuntimeError(f"No audio received for voice {voice}.")
    return bytes(audio)

async def synthesize(text: str, voice: str, rate: str,
                     semaphore: asyncio.Semaphore) -> AudioSegment:
    audio = await synthesize_mp3(text, voice, rate, semaphore)
    return AudioSegment.from_file(BytesIO(audio), format="mp3")

async def generate_language(lang: str, turns: list, scenario_name: str,
                            output_root: Path, pause_ms: int, rate: str,
                            agent_rate: str, voice_genders: dict = None):
    if lang not in VOICE_MAP:
        raise ValueError(f"Unsupported language code: {lang}")
    if voice_genders is None:
        voice_genders = DEFAULT_VOICE_GENDERS
    if not isinstance(voice_genders, dict):
        raise ValueError("Voice genders must be selected for Customer and Agent.")
    for speaker in ("customer", "agent"):
        if voice_genders.get(speaker) not in ("female", "male"):
            raise ValueError(f"{speaker.title()} voice gender must be 'female' or 'male'.")

    turn_specs = []

    for index, turn in enumerate(turns, start=1):
        speaker = turn.get("speaker", "").strip().lower()
        text = turn.get("text", "").strip()
        if speaker not in ("customer", "agent"):
            raise ValueError(f"Turn {index}: speaker must be 'customer' or 'agent'.")
        if not text:
            raise ValueError(f"Turn {index}: text cannot be empty.")

        if index > 1:
            previous_pause = turns[index - 2].get("pause_after_ms", pause_ms)
            current_pause = turn.get("pre_pause_ms", 0)
            if not isinstance(previous_pause, int) or previous_pause < 0:
                raise ValueError(f"Turn {index - 1}: pause duration must be a non-negative integer.")
            if not isinstance(current_pause, int) or current_pause < 0:
                raise ValueError(f"Turn {index}: pause duration must be a non-negative integer.")
        turn_specs.append((speaker, text))

    semaphore = asyncio.Semaphore(MAX_CONCURRENT_SYNTHESIS)
    requests = []
    for index, (speaker, text) in enumerate(turn_specs, start=1):
        voice = VOICE_GENDER_MAP[lang][voice_genders[speaker]]
        speech_rate = agent_rate if speaker == "agent" else rate
        print(f"[{lang}] {index}/{len(turns)} {speaker} -> {voice} ({speech_rate})")
        requests.append(synthesize(text, voice, speech_rate, semaphore))

    clips = await asyncio.gather(*requests)
    lang_dir = output_root / safe_name(scenario_name) / lang
    lang_dir.mkdir(parents=True, exist_ok=True)
    combined = AudioSegment.empty()
    for index, (turn, clip) in enumerate(zip(turns, clips)):
        if index:
            previous_pause = turns[index - 1].get("pause_after_ms", pause_ms)
            current_pause = turn.get("pre_pause_ms", 0)
            pause_duration = max(previous_pause, current_pause)
            combined += AudioSegment.silent(duration=pause_duration, frame_rate=24000)
        combined += clip

    final_path = lang_dir / f"{safe_name(scenario_name)}-{lang}.mp3"
    with final_path.open("wb") as output_file:
        combined.export(output_file, format="mp3", bitrate="192k")
    print(f"[DONE] {LANGUAGE_NAMES.get(lang, lang)}: {final_path}")
    return final_path

async def main():
    parser = argparse.ArgumentParser(
        description="Generate two-speaker Indian-language conversation MP3s."
    )
    parser.add_argument("--input", default="scripts/all_voice_scenarios.json",
                        help="Path to a scenario JSON file.")
    parser.add_argument("--scenario",
                        help="Generate only this scenario (default: generate all scenarios).")
    parser.add_argument("--output", default="output", help="Output directory.")
    parser.add_argument("--languages", nargs="+", choices=["en", "hi", "ta", "te"],
                        default=["en", "hi", "ta", "te"])
    parser.add_argument("--pause-ms", type=int, default=300,
                        help="Pause between speakers/turns in milliseconds.")
    parser.add_argument("--rate", default="+15%",
                        help="Customer speech rate, e.g. +0%%, -5%%, +15%%.")
    parser.add_argument("--agent-rate", default="+20%",
                        help="Agent speech rate (default: +20%%).")
    args = parser.parse_args()

    if args.pause_ms < 0 or args.pause_ms > 5000:
        parser.error("--pause-ms must be between 0 and 5000.")

    input_path = Path(args.input)
    if not input_path.exists():
        print(f"Input file not found: {input_path}", file=sys.stderr)
        sys.exit(1)

    data = json.loads(input_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Scenario JSON must contain an object.")
    if "languages" in data:
        scenarios = {data.get("scenario_name", input_path.stem): data["languages"]}
    else:
        scenarios = data
    if args.scenario:
        if args.scenario not in scenarios:
            parser.error(f"Unknown scenario '{args.scenario}'. Choose from: {', '.join(scenarios)}")
        scenarios = {args.scenario: scenarios[args.scenario]}

    output_root = Path(args.output)
    for scenario_name, all_turns in scenarios.items():
        if not isinstance(all_turns, dict):
            raise ValueError(f"Scenario '{scenario_name}' must contain language scripts.")
        for lang in args.languages:
            turns = all_turns.get(lang)
            if not turns:
                print(f"[SKIP] No '{lang}' script found for '{scenario_name}' in {input_path}")
                continue
            await generate_language(lang, turns, scenario_name, output_root,
                                    args.pause_ms, args.rate, args.agent_rate)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nStopped by user.")
    except Exception as exc:
        print(f"\nERROR: {exc}", file=sys.stderr)
        print("Check your internet connection, voice availability, and FFmpeg installation.")
        sys.exit(1)
