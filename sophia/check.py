"""Prints the Python version, the required packages and which features are ready.
Run:  python -m sophia.check   (or double-click check.bat)"""

import sys

from .config import feature_report, load_settings, has_module


def mic_test(seconds: float = 3.0) -> int:
    """Records a few seconds and reports the microphone level, to diagnose listening problems."""
    import numpy as np
    import sounddevice as sd

    try:
        device = sd.query_devices(kind="input")
        print(f"Microphone: {device['name']}")
        print(f"Speak normally for {seconds:.0f} seconds...")
        # Use the device's default rate for this diagnostic so the test itself does not fail
        # merely because a particular microphone does not support 16 kHz capture.
        rate = int(device.get("default_samplerate") or 44100)
        audio = sd.rec(int(seconds * rate), samplerate=rate, channels=1, dtype="float32")
        sd.wait()
    except Exception as exc:
        print(f"Microphone test failed: {exc}")
        print("Check Windows Settings > Privacy & security > Microphone and select the correct input device.")
        return 1
    level = float(np.sqrt(np.mean(np.square(audio))))
    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    print(f"Sample rate: {rate} Hz")
    print(f"Average level: {level:.4f} | Peak level: {peak:.4f}")
    if level < 0.003 or peak < 0.01:
        print("The microphone signal is very quiet. Check the selected input, mute switch, and input volume.")
        return 1
    print("Microphone signal detected. Next, run run.bat and test a spoken command.")
    return 0


def main() -> int:
    if "--mic" in sys.argv:
        return mic_test()
    print(f"Python {sys.version.split()[0]} at {sys.executable}")
    if sys.version_info < (3, 10):
        print("  [--] Python 3.10 or newer is required.")
    print(f"  [{'OK' if has_module('tkinter') else '--'}] tkinter (needed for the window)")
    if not has_module("tkinter"):
        print("       Reinstall Python from python.org and keep the 'tcl/tk' option ticked.")
    print()
    settings = load_settings()
    print(f"Assistant name: {settings.assistant_name}")
    print(f"Voice name:     {settings.voice_name or '(automatic: female voice if installed)'}")
    print(f"Log file:       {settings.log_file}")
    print()
    all_ok = True
    for name, ok, note in feature_report(settings):
        all_ok &= ok
        print(f"  [{'OK' if ok else '--'}] {name:<26} {note}")
    print()
    print("Everything is ready." if all_ok else "Some features need setup (see above). Sophia still runs without them.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
