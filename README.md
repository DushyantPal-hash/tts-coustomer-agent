# FreeVoice Studio

A small Python workflow that creates two-speaker customer-support conversations and exports one combined MP3 per language.

## Languages and voices

| Language | Customer (female) | Agent (male) |
|---|---|---|
| English (India) | `en-IN-NeerjaNeural` | `en-IN-PrabhatNeural` |
| Hindi | `hi-IN-SwaraNeural` | `hi-IN-MadhurNeural` |
| Tamil | `ta-IN-PallaviNeural` | `ta-IN-ValluvarNeural` |
| Telugu | `te-IN-ShrutiNeural` | `te-IN-MohanNeural` |

The script uses the `edge-tts` Python package, which accesses Microsoft's online Edge text-to-speech service. It does not require an API key or subscription, but it does require internet access. It is an unofficial interface; service availability, limits, and terms can change. Do not use it for confidential customer information without checking the applicable privacy and service terms.

## Requirements

- Python 3.10 or newer
- Internet connection
- FFmpeg installed and available on PATH; pydub uses it to combine speech turns into each MP3.

### Windows setup

1. Install Python from https://www.python.org/downloads/ and enable **Add Python to PATH**.
2. Install FFmpeg. One option with winget:
   `winget install Gyan.FFmpeg`
3. Close and reopen Command Prompt, then check:
   `ffmpeg -version`

## Install and run

Open Command Prompt in this project folder:

```bash
python -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python main.py
```

### Use the web interface

The web app uses Google's free, unofficial Translate endpoint; no Google Cloud
account or API key is needed. Start the server in PowerShell:

```powershell
python web_app.py
```

Open `http://127.0.0.1:8000` in your browser. Enter a conversation in English,
Hindi, Telugu, or Tamil, with each turn prefixed by `Customer:` or `Agent:`.
Hindi, Telugu, and Tamil speaker labels are also accepted. Choose a female or
male voice independently for Customer and Agent, then choose **Generate all
language tracks**. The app detects the input language, translates turns into
the other three languages, generates one combined MP3 per language, and
provides a player and download button for every language. English and translated
audio files are saved under `output/web/`. Scripts can contain up to 50 turns
and 10,000 characters, with each individual turn limited to 4,000 UTF-8 bytes.
Hindi first-person verb forms, including feminine future forms such as
`रखूँगी`, are adjusted to match each speaker's selected voice gender. Hindi
speech also favors common conversational wording (`payment` instead of formal
`भुगतान`, and `ठीक है` for standalone acknowledgment `महान`). Numbers use
natural Hindi words (for example, `एक form`) instead of switching to English
`one`; common English terms remain mixed into Hindi speech. The interface
includes a sample script and HashStudioz Technologies attribution.
Google does not guarantee this unofficial endpoint and may change or rate-limit
it. Google Translate and Microsoft Edge TTS process the script online; do not
enter confidential information. Stop the server with `Ctrl+C`.

The default command generates all four languages for every scenario in
`scripts/all_voice_scenarios.json`. Use `--scenario admissions` to generate just
one scenario.

To generate only Hindi and Tamil:

```bash
python main.py --languages hi ta
```

To use a 600-millisecond default pause when a turn has no custom pause:

```bash
python main.py --pause-ms 600
```

Customer speech is 15% faster by default. To slow it down slightly:

```bash
python main.py --rate=-5%
```

Agent speech is 20% faster by default. Change it with `--agent-rate`, for example
`python main.py --agent-rate=+15%`.

## Output

Only the combined MP3 is saved for each scenario and language. Speech is
synthesized in parallel in memory, so no individual clips or manifest files are
written.

Example: `output/admissions/en/admissions-en.mp3`

## Add your own scenario

Edit `scripts/all_voice_scenarios.json`. Add each scenario as a top-level key,
with language codes containing ordered speaker turns:

```json
{
  "order_status": {
    "en": [
      {"speaker": "customer", "text": "Hi, where is my order?"},
      {"speaker": "agent", "text": "Let me check that for you."}
    ],
    "hi": []
  }
}
```

Each language's turns must be in the desired speaking order. `speaker` must be
`customer` or `agent`. Optional `pre_pause_ms` and `pause_after_ms` values set
turn-specific pauses. The command-line workflow synthesizes provided text as-is; the web interface
detects supported input languages and translates the dialogue before synthesis.

## Troubleshooting

- `ffmpeg not found`: install FFmpeg and reopen the terminal.
- `NoAudioReceived` / connection errors: check internet access and try again later.
- Voice not found: run `edge-tts --list-voices` after installing requirements and update the voice name in `main.py`.
- Pronunciation of order numbers/times: test the audio; write digits with spaces between them for spoken digit sequences when needed.

## Cost note

The unofficial Google Translate endpoint may change or become unavailable. The
Microsoft Edge TTS endpoint is also unofficial and neither service is
guaranteed to be unlimited or suitable for commercial use.
