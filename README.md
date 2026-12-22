# Sophia – Personal Virtual Assistant (Windows)

Sophia is a desktop voice assistant. Start her with run.bat and just talk to her. She listens all the time, answers out loud with a female voice, and has one **End** button to stop her.

## 1. Requirements

- Windows 10 or 11
- Python 3.10 or newer from https://www.python.org/downloads/ (tick **Add python.exe to PATH** during installation)
- A microphone and speakers (for voice)
- Internet access (speech recognition, weather, Wikipedia, YouTube, WhatsApp, email)

## 2. Setup (once)

Double-click **setup.bat**. It creates a virtual environment, installs the packages and creates `.env` from the template.

Then open **.env** in Notepad and fill in what you need (all optional):

| Setting | Needed for | Where to get it |
| --- | --- | --- |
| `WEATHER_API_KEY` | weather | Free key at https://openweathermap.org/api |
| `ASSISTANT_EMAIL` | email | Your Gmail address |
| `ASSISTANT_EMAIL_PASS` | email | A Gmail **App Password** (Google Account → Security → App passwords) |
| `ASSISTANT_NAME` | greeting | Any name, default `Sophia` |
| `VOICE_NAME` | voice | Optional. The exact Windows voice to use, for example `Microsoft Zira Desktop`. Empty = a female voice is chosen automatically. |

Every step of setup is written to **setup.log**. If setup stops, that file says why.

Run **check.bat** at any time to see the Python version, which features are ready and what is missing.

## 3. Start Sophia

Double-click **run.bat**. Sophia greets you out loud and starts listening straight away. There is nothing to press to talk to her.

- Speak normally. The microphone is open the whole time. Sophia records your sentence until you pause, then answers out loud.
- The window shows only her latest words and a single **End** button. **Closing the window only minimises it**; Sophia keeps listening. Only **End** or "goodbye" stops her.
- Stop her with the **End** button, or say **"goodbye"**, **"end"**, **"stop"** or **"exit"**. She says goodbye and closes.

Sophia does not listen while she is speaking, so she will not answer her own voice.

## 4. Using Sophia

Just say what you want. Examples:

| Say | What happens |
| --- | --- |
| "What time is it?" / "What is the date?" | Tells you the time or date |
| "Play despacito on YouTube" | Plays the first YouTube result |
| "Weather in London" | Current weather (needs WEATHER_API_KEY). Or just say "weather" and she asks for the city. |
| "Who is Albert Einstein?" / "What is Python?" | Short Wikipedia summary, or a Google search if none is found |
| "Tell me a joke" | A random joke |
| "What is 5 plus 3?" / "10 times 4" / "9 divided by 3" | Calculator |
| "System status" | CPU and memory use |
| "Remind me to drink water in 30 seconds" (or "in 5 minutes") | Speaks and shows a reminder |
| "Take a screenshot" | Saves a screenshot to the `screenshots` folder |
| "WhatsApp" | She asks for the number (with country code, for example 91 9876543210), the message, then whether to send now or at a set time. Needs WhatsApp Web logged in in your browser. |
| "Email" | Asks for the recipient, subject and message in small pop-up boxes, then sends through Gmail |
| "Open Amazon" / "Open Notion" | Opens a website |
| "Open Notepad" / "Calculator" / "Paint" / "Chrome" / "Edge" / "Spotify" | Opens a Windows program |
| "What is my mood?" | Listens to 3 seconds of your voice and guesses your mood from pitch (a rough guess only) |
| "Help" | Says what she can do. The full command list is in sophia.log. |
| "Goodbye" | Closes Sophia |

Commands that need an answer (WhatsApp, weather without a city) wait for you to speak. Answer after she finishes talking.

## 5. Files

```
PersonalVirtualAssistant/
├── setup.bat          one-time setup
├── run.bat            start Sophia
├── check.bat          show which features are ready
├── mic.bat            record 3 seconds and show the microphone level
├── assistant.py       the window (the only file that uses Tkinter)
├── sophia/
│   ├── app.py         command routing and the command worker
│   ├── skills.py      what each command does
│   ├── speech.py      text to speech and microphone input
│   ├── bus.py         safe messages between background threads and the window
│   ├── config.py      settings and the feature check
│   └── check.py       the command-line version of check.bat
├── tests/             automated tests (see section 7)
├── requirements.txt   Python packages
├── .env.example       settings template (setup.bat copies it to .env)
└── README.md
```

Created when you use Sophia: `.env` (your settings), `sophia.log` (everything Sophia logged), `screenshots/`.

## 6. How it works

1. **Listening** (`sophia/speech.py`): the microphone is read in short blocks. When sound rises above the room's background level, Sophia records until there is a short pause, then converts your sentence to text with Google's speech recognition.
2. **Commands** (`sophia/app.py`): the text is checked against the routes in order and the first match runs. Specific commands (WhatsApp, email, opening programs, reminders) come before the calculator, so a phone number containing "plus" is not treated as arithmetic.
3. **Features** (`sophia/skills.py`): each feature does one job. A missing package or setting only turns off that one feature.
4. **Speaking** (`sophia/speech.py`): replies are spoken one at a time on a dedicated thread, with a fresh speech engine for each reply and a female voice where one is installed.
5. **The window** (`assistant.py`) only shows status and the End button. Background threads never touch the window directly. They post events to the **bus** (`sophia/bus.py`), and the window applies them on its own thread.
6. **Log**: everything Sophia hears and says is written to `sophia.log`.

## 6b. Feature audit

See **FEATURE_AUDIT.md** for every feature, what it does, how it was checked, and what still needs a test on your PC.

## 7. Tests

The tests need no microphone, speakers, display or internet. Every hardware and network call is replaced with a fake.

```bat
.venv\Scripts\activate
python -m unittest discover -s tests -v
```

They cover command routing, every feature's logic, settings, the message bus, the speech and microphone threads, the command worker, and the window wiring.

## 8. Troubleshooting

| Problem | What to do |
| --- | --- |
| `Python 3.10 or newer was NOT found` | Install Python from python.org, tick **Add python.exe to PATH**, and do not use the Microsoft Store version. Then run setup.bat again. |
| `Installing packages failed` | Open setup.log and read the last lines. No internet, or a firewall/proxy blocking pip, is the usual cause. |
| The window never appears and run.bat shows an error | Read the message in the console. The same text is saved in sophia.log. Run check.bat to see what is missing. |
| `pip install` fails for pywin32 or sounddevice | Make sure you use Python 3.10 to 3.12 (64-bit). Run setup.bat again. |
| Sophia says nothing aloud | Check the log for "Voice output". If the speech engine failed, install a Windows voice (Settings → Time & language → Speech). |
| She does not hear you | Double-click **mic.bat**. It records 3 seconds and shows the microphone name and level. If the level is near zero, pick the right microphone in Windows Sound settings, or check it is not muted. |
| She misses words or answers late | Speak clearly at normal volume, close to the microphone, and pause briefly after each sentence. Requests spoken while she is talking are ignored on purpose. Internet speed also affects recognition. |
| She sounds male | Set `VOICE_NAME` in `.env` to an installed female voice, such as `Microsoft Zira Desktop`. Run check.bat to see which voice was used. |
| `No microphone was found` | Plug in the microphone, allow microphone access (Settings → Privacy → Microphone), then restart Sophia. |
| `The speech service is not reachable` | Check the internet connection. Voice input uses Google's speech service. |
| Weather says it is not set up | Add `WEATHER_API_KEY` to `.env`, then restart Sophia. |
| Email login failed | Use a Gmail **App Password** in `ASSISTANT_EMAIL_PASS`, not your normal Gmail password. |
| WhatsApp failed | Open WhatsApp Web in your browser and log in. Keep the browser open and do not use the computer until the message is sent. |
| Anything else | Run check.bat, then read `sophia.log` in the project folder. |

## 9. Known limits (read before relying on it)

- Windows only. Program names are found through PATH and the default install folders.
- Sophia listens for one sentence at a time and picks up what you say using a volume threshold, so a very noisy room can trigger false listening.
- The calculator handles plain arithmetic only. It does not understand words such as "squared".
- Mood detection uses voice pitch only and is a rough guess, not real emotion recognition.
- WhatsApp and YouTube work by opening your browser, so they depend on the browser's login state.
- The automated tests run without Windows, but the window, microphone, speakers and online features were not run on a real Windows machine during this build. Run check.bat and try each feature you need before you depend on it.
