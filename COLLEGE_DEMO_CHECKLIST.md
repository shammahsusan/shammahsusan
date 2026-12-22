# Sophia — College Demo Checklist

This project is intended for a supervised college demonstration, not production deployment.

## Before the presentation

1. On the Windows laptop that will be used, run `setup.bat` once.
2. Connect the microphone and speakers/headphones. In Windows, allow desktop apps to access the microphone.
3. Run `mic.bat`, speak normally for three seconds, and confirm that the average and peak levels are not near zero.
4. Run `check.bat` and confirm that **Voice input** and **Voice output** are ready. Optional services such as weather and email do not need to be configured if they will not be demonstrated.
5. Run `run.bat`. Wait until the greeting finishes, then pause briefly before each command.
6. Keep the laptop reasonably quiet and place the microphone close to the speaker. Use a headset if the assistant hears its own spoken reply.
7. Keep internet access available because speech recognition uses Google's online speech service.

## Suggested live sequence

- “Hello Sophia” (greeting / voice response)
- “What time is it?”
- “What is the date?”
- “What is 245 multiplied by 18?”
- “Remind me to check my project in 10 seconds.”
- “Open Notepad.”
- “Goodbye.”

## If something goes wrong

- If the microphone level is almost zero, check the Windows input device, mute switch, input volume, and microphone privacy permission.
- If the assistant does not understand speech, speak clearly, use a short sentence, and pause after the sentence. Speech recognition needs internet access.
- If it does not speak, check the Windows output device and run `check.bat` again.
- Avoid demonstrating email or WhatsApp unless they have already been tested with your own test recipient/account.
- Keep screenshots or a short screen recording as a backup.

## Scope and known limits

The microphone diagnostic confirms that audio is being captured; it does not guarantee that online speech recognition will understand every accent or noisy-room recording. The automated tests use simulated audio and do not replace a live test on the presentation laptop.
