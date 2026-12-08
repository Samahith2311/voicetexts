"""Unit tests for dictate.py. No GPU, microphone or real clipboard needed."""

import unittest
from types import SimpleNamespace
from unittest import mock

import numpy as np

import dictate


def audio(seconds):
    return np.zeros(int(seconds * dictate.SAMPLE_RATE), dtype=np.float32)


class FakeModel:
    def __init__(self, *texts):
        self.texts = texts
        self.calls = []

    def transcribe(self, samples, **options):
        self.calls.append(options)
        return (SimpleNamespace(text=t) for t in self.texts), None


class FakeClipboard:
    def __init__(self, text):
        self.text = text

    def copy(self, text):
        self.text = text

    def paste(self):
        return self.text


class FakeRecorder:
    def __init__(self):
        self.recording = False
        self.starts = 0

    def start(self):
        self.recording = True
        self.starts += 1

    def stop(self):
        self.recording = False
        return "audio"


class TranscribeTests(unittest.TestCase):
    def test_short_recording_is_ignored_without_running_the_model(self):
        model = FakeModel("hello")
        self.assertEqual(dictate.transcribe(model, audio(0.1)), "")
        self.assertEqual(model.calls, [])

    def test_segments_are_joined_and_trimmed(self):
        model = FakeModel(" Hello there.", " How are you?")
        self.assertEqual(dictate.transcribe(model, audio(1)), "Hello there. How are you?")

    def test_voice_activity_filter_is_on_so_silence_is_dropped(self):
        model = FakeModel()
        self.assertEqual(dictate.transcribe(model, audio(1)), "")
        self.assertTrue(model.calls[0]["vad_filter"])


class PasteTests(unittest.TestCase):
    def test_pastes_the_new_text_then_restores_the_old_clipboard(self):
        clipboard = FakeClipboard("old")
        seen = []
        with mock.patch.object(dictate, "pyperclip", clipboard), \
             mock.patch.object(dictate, "send_ctrl_v", lambda: seen.append(clipboard.text)), \
             mock.patch.object(dictate.time, "sleep"):
            dictate.paste_text("dictated")
        self.assertEqual(seen, ["dictated"])
        self.assertEqual(clipboard.text, "old")

    def test_restores_the_clipboard_even_if_pasting_fails(self):
        clipboard = FakeClipboard("old")
        with mock.patch.object(dictate, "pyperclip", clipboard), \
             mock.patch.object(dictate, "send_ctrl_v", side_effect=OSError("blocked")):
            with self.assertRaises(OSError):
                dictate.paste_text("dictated")
        self.assertEqual(clipboard.text, "old")


class KeyTests(unittest.TestCase):
    def test_key_repeat_does_not_restart_and_release_delivers_audio_once(self):
        recorder, delivered = FakeRecorder(), []
        for pressed in (True, True, True, False, False):
            dictate.handle_key(pressed, recorder, delivered.append)
        self.assertEqual(recorder.starts, 1)
        self.assertEqual(delivered, ["audio"])


class RecorderTests(unittest.TestCase):
    def test_returns_captured_chunks_as_one_mono_array(self):
        with mock.patch.object(dictate.sd, "InputStream") as stream:
            recorder = dictate.Recorder()
            recorder.start()
            callback = stream.call_args.kwargs["callback"]
            callback(np.full((3, 1), 0.5, dtype=np.float32), 3, None, None)
            callback(np.full((2, 1), 0.25, dtype=np.float32), 2, None, None)
            result = recorder.stop()
        self.assertEqual(result.tolist(), [0.5, 0.5, 0.5, 0.25, 0.25])
        self.assertFalse(recorder.recording)

    def test_returns_empty_audio_when_nothing_was_captured(self):
        with mock.patch.object(dictate.sd, "InputStream"):
            recorder = dictate.Recorder()
            recorder.start()
            self.assertEqual(len(recorder.stop()), 0)


if __name__ == "__main__":
    unittest.main()
