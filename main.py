import argparse
import asyncio
from io import BytesIO
import json
import re
import sys
from pathlib import Path

import edge_tts
from pydub import AudioSegment

VOICE_MAP = {
    "en": {"customer": "en-IN-NeerjaNeural", "agent": "en-IN-PrabhatNeural"},
    "hi": {"customer": "hi-IN-SwaraNeural", "agent": "hi-IN-MadhurNeural"},
    "ta": {"customer": "ta-IN-PallaviNeural", "agent": "ta-IN-ValluvarNeural"},
    "te": {"customer": "te-IN-ShrutiNeural", "agent": "te-IN-MohanNeural"},
}

LANGUAGE_NAMES = {"en": "English", "hi": "Hindi", "ta": "Tamil", "te": "Telugu"}
MAX_CONCURRENT_SYNTHESIS = 4

def safe_name(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "_", value).strip("_").lower() or "scenario"

async def synthesize(text: str, voice: str, rate: str,
                     semaphore: asyncio.Semaphore) -> AudioSegment:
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
    return AudioSegment.from_file(BytesIO(audio), format="mp3")

async def generate_language(lang: str, turns: list, scenario_name: str,
                            output_root: Path, pause_ms: int, rate: str,
                            agent_rate: str):
    if lang not in VOICE_MAP:
        raise ValueError(f"Unsupported language code: {lang}")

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
        voice = VOICE_MAP[lang][speaker]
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
