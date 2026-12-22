# Sophia – feature audit

Each feature, where it lives, and how it was checked.

**Checked** means an automated test in `tests/` or a real run of the code with real packages in the build environment.
**Needs your PC** means the code path is tested with fakes, but the real service or device has not been used yet.

| Feature | Where | How it was checked | Status |
| --- | --- | --- | --- |
| Greeting and spoken replies | `sophia/speech.py` (Speaker) | Fake speech engine: order, one engine per reply, waiting until finished | Needs your PC for real voice |
| Female voice choice | `speech.py` (configure_voice) | Fake voice list: female chosen, `VOICE_NAME` overrides, default kept if none | Needs your PC for real voices |
| Always-on microphone | `speech.py` (MicCapture) | Fake microphone: buffering, error reporting and retry | Needs your PC for real microphone |
| Request detection (pause ends a sentence) | `speech.py` (Listener) | Synthetic audio: pause ends recording, first word kept, clicks ignored, nothing said times out, audio during speech discarded | Checked |
| Speech to text (Google, en-IN) | `speech.py` (_default_recognize) | Fake recogniser: language passed, unknown words silent, internet error reported | Needs your PC and internet |
| Listening pauses while Sophia talks or a command runs | `app.py` (_listen_loop) | End to end with fake microphone and fake speech engine | Checked |
| Requests answered with no window open | `app.py` + `assistant.py` | End to end test: request spoken, answered, goodbye stops | Checked |
| Stop by voice | `app.py` (STOP_PATTERN) | "goodbye", "end", "stop", "exit", "that's all"; ordinary sentences not caught | Checked |
| End button and closing the window | `assistant.py` | Window stand-in: End runs end(), close only minimises, quit closes | Checked |
| Time and date | `skills.py`, `app.py` | Real run here; "times" not treated as time; time in another city answered honestly | Checked |
| Calculator | `skills.py` (calculate) | Real run here; sentences, decimals, unsafe `**` refused, divide by zero refused | Checked |
| Small talk (hello, how are you, name, thanks) | `app.py` (_small_talk) | Routing tests | Checked |
| Weather | `skills.py` (get_weather, extract_city) | City extraction with fillers; API replies mocked (found, not found, offline, no key) | Needs your API key |
| Wikipedia summary | `skills.py` (search_info) | Falls back to Google when package missing | Needs your PC (package not installed here) |
| Jokes | `skills.py` (tell_joke) | Routing only | Needs your PC (pyjokes not installed here) |
| System status (CPU, RAM) | `skills.py` (system_status) | Real run with psutil here | Checked |
| YouTube | `skills.py` (play_youtube) | Routing and query extraction | Needs your PC and browser (pywhatkit not installed here) |
| WhatsApp | `skills.py`, `app.py` (_whatsapp) | Number parsing (real run), voice question flow with fake answers, bad time refused | Needs your PC and WhatsApp Web login |
| Email | `skills.py` (send_email), `app.py` (_email) | Address validation, missing setup, login failure message, dialog flow; SMTP mocked | Needs your Gmail App Password |
| Reminders | `app.py` (_remind) | Seconds and minutes parsed, speech and pop-up when fired | Checked |
| Screenshot | `skills.py` (take_screenshot) | Not run (pyautogui not installed here) | Needs your PC |
| Open websites | `skills.py` (open_website) | Known names, full addresses, unknown names | Checked (browser itself not opened) |
| Open programs | `skills.py` (find_program, open_program) | Lookup with mocked PATH | Needs your PC (Windows paths) |
| Mood from voice | `skills.py` (dominant_pitch) | Real run on a synthetic 200 Hz tone | Checked for the maths; real voice needs your PC |
| Help | `app.py` (_help) | Spoken summary; full list written to sophia.log | Checked |
| Pop-up alerts and email dialogs | `assistant.py` | Window stand-in: alert and ask handled on the window thread | Checked |
| Log file | `bus.py` | Lines written in order | Checked |
| Feature check (check.bat) | `sophia/check.py` | Output read here | Checked |
| Microphone test (mic.bat) | `sophia/check.py --mic` | Needs a microphone | Needs your PC |

## Known limits

- Two requests in one sentence ("what is 2 plus 2 and tell me the time") only get the first matching answer.
- Very noisy rooms or a TV can trigger listening.
- Email still uses pop-up boxes, because typing an address by voice is unreliable.
- Recognition needs internet access (Google's speech service).
