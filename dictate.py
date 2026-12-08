"""Hold Right Ctrl to record, release to transcribe and paste. Runs offline."""

import os
import sys
import sysconfig
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from queue import Empty, Queue

os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

import numpy as np
import pyperclip
import sounddevice as sd
from faster_whisper import WhisperModel
from faster_whisper.utils import download_model
from pynput import keyboard

MODEL_NAME = "large-v3-turbo"
LANGUAGE = None  # None auto-detects; set "en" etc. to force one language
HOTKEY = keyboard.Key.ctrl_r
SAMPLE_RATE = 16000  # what Whisper expects
MIN_SECONDS = 0.3  # shorter recordings are treated as accidental taps
PASTE_SETTLE_SECONDS = 0.3  # time for the target app to read the clipboard
VK_V = 0x56


def add_cuda_dlls():
    """Put the pip-installed NVIDIA DLLs on PATH so CTranslate2 can load them."""
    for bin_dir in Path(sysconfig.get_paths()["purelib"]).glob("nvidia/*/bin"):
        os.environ["PATH"] = f"{bin_dir}{os.pathsep}{os.environ['PATH']}"


def model_path():
    """Return the cached model folder; use the network only if it is missing."""
    try:
        path = download_model(MODEL_NAME, local_files_only=True)
        if os.path.isfile(os.path.join(path, "model.bin")):
            return path
    except Exception:  # huggingface_hub raises several types when not cached
        pass
    print("Downloading the model (first run only, about 1.6 GB)...")
    return download_model(MODEL_NAME)


def load_model():
    add_cuda_dlls()
    model = WhisperModel(model_path(), device="cuda", compute_type="float16")
    # Warm up: surfaces missing CUDA libraries now instead of on first dictation.
    segments, _ = model.transcribe(np.zeros(SAMPLE_RATE, np.float32), language="en")
    list(segments)
    return model


def transcribe(model, audio):
    """Return the spoken text, or "" if the audio is too short or has no speech."""
    if len(audio) < MIN_SECONDS * SAMPLE_RATE:
        return ""
    segments, _ = model.transcribe(
        audio,
        language=LANGUAGE,
        vad_filter=True,  # drops silence, which Whisper would otherwise invent text for
        condition_on_previous_text=False,
    )
    return "".join(segment.text for segment in segments).strip()


def send_ctrl_v():
    controller = keyboard.Controller()
    v = keyboard.KeyCode.from_vk(VK_V)  # virtual key, so it works on any layout
    with controller.pressed(keyboard.Key.ctrl_l):
        controller.press(v)
        controller.release(v)


def paste_text(text):
    """Paste into the focused app, then put the previous text clipboard back."""
    previous = pyperclip.paste()
    pyperclip.copy(text)
    try:
        send_ctrl_v()
        time.sleep(PASTE_SETTLE_SECONDS)
    finally:
        pyperclip.copy(previous)


class Recorder:
    """Records mono audio from the default microphone between start() and stop()."""

    def __init__(self):
        self._stream = None
        self._chunks = []

    @property
    def recording(self):
        return self._stream is not None

    def start(self):
        self._chunks = []
        stream = sd.InputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="float32", callback=self._collect
        )
        stream.start()
        self._stream = stream

    def _collect(self, indata, frames, time_info, status):
        self._chunks.append(indata[:, 0].copy())

    def stop(self):
        stream, self._stream = self._stream, None
        try:
            stream.stop()
        finally:
            stream.close()
        if not self._chunks:
            return np.empty(0, np.float32)
        return np.concatenate(self._chunks)


def handle_key(pressed, recorder, on_audio):
    """Start on the first press (ignoring key repeat); hand over audio on release."""
    if pressed and not recorder.recording:
        recorder.start()
        print("Recording...")
    elif not pressed and recorder.recording:
        on_audio(recorder.stop())


def process(model, audio):
    try:
        seconds = len(audio) / SAMPLE_RATE
        print(f"Transcribing {seconds:.1f}s of audio...")
        started = time.perf_counter()
        text = transcribe(model, audio)
        took = time.perf_counter() - started
        if not text:
            print(f"Ignored: too short or silent ({took:.2f}s).")
            return
        paste_text(text)
        print(f"Pasted {len(text)} characters. Transcribed in {took:.2f}s.")
    except Exception:  # a worker thread would otherwise swallow the error
        traceback.print_exc()


def main():
    print(f"Loading {MODEL_NAME} on the GPU...")
    started = time.perf_counter()
    model = load_model()
    print(f"Model loaded in {time.perf_counter() - started:.1f}s.")

    # The keyboard hook must return fast, so it only queues events.
    events = Queue()
    listener = keyboard.Listener(
        on_press=lambda key: events.put(True) if key == HOTKEY else None,
        on_release=lambda key: events.put(False) if key == HOTKEY else None,
    )
    recorder = Recorder()
    # One worker keeps pastes in order and lets you record while it transcribes.
    with listener, ThreadPoolExecutor(max_workers=1) as worker:
        print("Ready. Hold Right Ctrl to dictate. Press Ctrl+C here to quit.")
        while True:
            try:
                pressed = events.get(timeout=0.5)  # timeout lets Ctrl+C through
            except Empty:
                continue
            try:
                handle_key(
                    pressed, recorder, lambda audio: worker.submit(process, model, audio)
                )
            except Exception as error:  # e.g. no microphone: report and carry on
                print(f"Microphone error: {error}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped.")
        sys.exit(0)
