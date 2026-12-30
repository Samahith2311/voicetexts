"""Tests for the tray app: settings, log, single copy, tray, indicator, wiring.

The indicator tests create a real window, so they need a Windows desktop session.
"""

import ctypes
import io
import json
import logging
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid
from contextlib import redirect_stderr, redirect_stdout
from ctypes import wintypes
from pathlib import Path
from queue import Queue
from unittest import mock

import dictate
import runtime
import ui
from test_dictate import (
    FakeModel, FakeOllama, FakeRecorder, audio, temp_dictionary, temp_snippets, temp_tones,
)

HERE = Path(__file__).parent


class TempFolder(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)


class SettingsTests(TempFolder):
    def test_a_choice_is_remembered(self):
        path = self.folder / "new" / "settings.json"
        for choice in (False, True):
            runtime.save_setting("cleanup", choice, path)
            self.assertIs(runtime.load_setting("cleanup", not choice, path), choice)

    def test_saving_one_choice_keeps_the_others(self):
        path = self.folder / "settings.json"
        runtime.save_setting("cleanup", False, path)
        runtime.save_setting("command_mode", False, path)
        self.assertIs(runtime.load_setting("cleanup", True, path), False)
        self.assertIs(runtime.load_setting("command_mode", True, path), False)

    def test_a_file_from_before_a_setting_existed_gives_its_default_quietly(self):
        path = self.folder / "settings.json"
        path.write_text('{"cleanup": false}', encoding="utf-8")
        with self.assertNoLogs("voicetexts"):
            self.assertIs(runtime.load_setting("command_mode", True, path), True)

    def test_a_damaged_file_can_be_saved_over(self):
        path = self.folder / "settings.json"
        for content in ("{not json", "[]"):
            path.write_text(content, encoding="utf-8")
            runtime.save_setting("cleanup", False, path)
            self.assertIs(runtime.load_setting("cleanup", True, path), False, content)

    def test_missing_file_gives_the_default(self):
        self.assertIs(runtime.load_setting("cleanup", True, self.folder / "none.json"), True)

    def test_damaged_file_gives_the_default(self):
        path = self.folder / "settings.json"
        for content in ("{not json", "[]", '{"cleanup": "no"}', "{}"):
            path.write_text(content, encoding="utf-8")
            self.assertIs(runtime.load_setting("cleanup", True, path), True, content)


class SingleCopyTests(unittest.TestCase):
    def setUp(self):
        self.name = f"Local\\voicetexts-test-{uuid.uuid4()}"

    def other_process_can_claim(self):
        code = f"import runtime; print(runtime.claim_single_instance({self.name!r}) is not None)"
        result = subprocess.run(
            [sys.executable, "-c", code], cwd=HERE, capture_output=True, text=True, check=True
        )
        return result.stdout.strip() == "True"

    def test_a_second_copy_is_refused_until_the_first_ends(self):
        first = runtime.claim_single_instance(self.name)
        self.assertIsNotNone(first)
        self.assertIsNone(runtime.claim_single_instance(self.name))
        self.assertFalse(self.other_process_can_claim())
        runtime.release_single_instance(first)
        self.assertTrue(self.other_process_can_claim())


class LogFileTests(TempFolder):
    def test_warnings_and_unhandled_errors_reach_the_file(self):
        path = self.folder / "voicetexts.log"
        code = (
            "import logging, runtime, sys, threading\n"
            "from pathlib import Path\n"
            "runtime.setup_logging(Path(sys.argv[1]))\n"
            "logging.getLogger('voicetexts').warning('a warning')\n"
            "t = threading.Thread(target=lambda: 1 / 0); t.start(); t.join()\n"
            "raise RuntimeError('crashed at the top')\n"
        )
        subprocess.run([sys.executable, "-c", code, str(path)], cwd=HERE, capture_output=True)
        text = path.read_text(encoding="utf-8")
        for expected in ("a warning", "ZeroDivisionError", "crashed at the top"):
            self.assertIn(expected, text)

    def test_runs_without_a_console(self):
        with mock.patch.object(sys, "stdout", None), mock.patch.object(sys, "stderr", None):
            runtime.ensure_streams()
            with sys.stdout, sys.stderr:  # close what ensure_streams opened
                sys.stdout.reconfigure(errors="replace")
                print("goes nowhere")
                sys.stderr.write("also nowhere")


class PrivacyTests(unittest.TestCase):
    """Whatever goes wrong, the log must not contain what was dictated."""

    SECRET = "zebra pineapple confidential"
    TERM = "Quetzalcoatl"
    PROGRAM = "papayachat.exe"

    def setUp(self):
        temp_dictionary(self, f"mango sorbet -> {self.TERM}\n")
        temp_snippets(self, "walnut trigger -> hazelnut snippet\n")
        temp_tones(self, f"{self.PROGRAM} -> casual\n")

    def logged(self, model, paste=None, **server):
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        root = logging.getLogger()
        root.addHandler(handler)
        level = root.level
        root.setLevel(logging.DEBUG)
        try:
            with FakeOllama(**server), \
                 mock.patch.object(dictate, "paste_text", paste or (lambda text: None)), \
                 redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                ok = dictate.process(model, audio(1), self.PROGRAM)
        finally:
            root.removeHandler(handler)
            root.setLevel(level)
        return ok, stream.getvalue()

    def assert_private(self, log):
        for word in [*self.SECRET.split(), self.TERM, "mango", "sorbet", "walnut", "hazelnut",
                     "papayachat", "casual"]:
            self.assertNotIn(word, log)

    def test_successful_dictation(self):
        ok, log = self.logged(FakeModel(self.SECRET), reply=self.SECRET)
        self.assertTrue(ok)
        self.assert_private(log)

    def test_pasted_snippet(self):
        pasted = []
        ok, log = self.logged(FakeModel("Walnut trigger."), paste=pasted.append)
        self.assertTrue(ok)
        self.assertEqual(pasted, ["hazelnut snippet"])
        self.assert_private(log)

    def test_paste_error_that_quotes_a_snippet_is_logged_without_it(self):
        def paste(text):
            raise OSError(f"cannot paste {text!r}")

        ok, log = self.logged(FakeModel("Walnut trigger."), paste=paste)
        self.assertFalse(ok)
        self.assertIn("OSError", log)
        self.assert_private(log)

    def test_refused_reply(self):
        ok, log = self.logged(FakeModel(self.SECRET), reply=f"{self.SECRET} and more")
        self.assertTrue(ok)
        self.assert_private(log)

    def test_ollama_error_is_logged_without_the_text(self):
        ok, log = self.logged(FakeModel(self.SECRET), status=500, body=b"{}")
        self.assertTrue(ok)
        self.assertIn("500", log)
        self.assert_private(log)

    def test_paste_error_that_quotes_the_text_is_logged_without_it(self):
        def paste(text):
            raise OSError(f"cannot paste {text!r}")

        ok, log = self.logged(FakeModel(self.SECRET), paste=paste, reply=self.SECRET)
        self.assertFalse(ok)
        self.assertIn("OSError", log)
        self.assert_private(log)

    def test_transcription_error_that_quotes_a_term_is_logged_without_it(self):
        model = mock.Mock()
        model.transcribe.side_effect = ValueError(f"bad hint {self.TERM!r}")
        ok, log = self.logged(model)
        self.assertFalse(ok)
        self.assertIn("ValueError", log)
        self.assert_private(log)

    def test_tone_error_is_logged_without_the_program_or_the_tone(self):
        error = ValueError(f"cannot use casual for {self.PROGRAM}")
        with mock.patch.object(dictate.tones, "load", side_effect=error):
            ok, log = self.logged(FakeModel(self.SECRET))
        self.assertFalse(ok)
        self.assertIn("ValueError", log)
        self.assert_private(log)

    def test_transcription_error_keeps_its_message(self):
        model = mock.Mock()
        model.transcribe.side_effect = RuntimeError("CUDA out of memory")
        ok, log = self.logged(model)
        self.assertFalse(ok)
        self.assertIn("CUDA out of memory", log)


class StatusTests(unittest.TestCase):
    def setUp(self):
        self.shown = []
        self.status = ui.Status(self.shown.append)

    def test_loading_then_ready(self):
        self.assertEqual(self.status.state, "loading")
        self.status.loaded()
        self.assertEqual(self.shown, ["ready"])

    def test_one_dictation(self):
        self.status.loaded()
        self.status.set_recording(True)
        self.status.set_recording(True)  # key repeat
        self.status.processing_started()
        self.status.set_recording(False)
        self.status.processing_done(ok=True)
        self.assertEqual(self.shown, ["ready", "recording", "processing", "ready"])

    def test_recording_while_still_processing(self):
        self.status.loaded()
        self.status.processing_started()
        self.status.set_recording(True)
        self.assertEqual(self.status.state, "recording")
        self.status.processing_started()
        self.status.set_recording(False)
        self.status.processing_done(ok=True)
        self.assertEqual(self.status.state, "processing")
        self.status.processing_done(ok=True)
        self.assertEqual(self.status.state, "ready")

    def test_error_stays_until_the_next_recording(self):
        self.status.loaded()
        self.status.processing_started()
        self.status.processing_done(ok=False)
        self.status.set_recording(False)
        self.assertEqual(self.status.state, "error")
        self.status.set_recording(True)
        self.status.set_recording(False)
        self.assertEqual(self.status.state, "ready")

    def test_a_command_recording_has_its_own_state(self):
        self.status.loaded()
        self.status.set_recording(True, command=True)
        self.status.processing_started()
        self.status.set_recording(False)
        self.status.processing_done(ok=True)
        self.status.set_recording(True)
        self.assertEqual(self.shown, ["ready", "command", "processing", "ready", "recording"])

    def test_the_reason_of_an_error_is_known_until_the_next_recording(self):
        self.status.loaded()
        self.status.processing_started()
        self.status.processing_done(ok=False, reason="no text is selected")
        self.status.set_recording(False)  # the main thread may report this afterwards
        self.assertEqual((self.status.state, self.status.reason), ("error", "no text is selected"))
        self.status.set_recording(True)
        self.assertEqual(self.status.reason, "")

    def test_a_later_error_without_a_reason_does_not_keep_the_old_one(self):
        self.status.loaded()
        self.status.processing_started()
        self.status.processing_done(ok=False, reason="no text is selected")
        self.status.error()  # e.g. no microphone
        self.assertEqual(self.status.reason, "")
        self.assertEqual(self.shown[-2:], ["error", "error"])  # shown again, without it

    def test_a_note_is_shown_while_ready_and_not_with_an_error(self):
        self.status.set_note("no cleanup")
        self.assertEqual(self.shown, [])
        self.status.loaded()
        self.assertEqual(self.status.detail, "no cleanup")
        self.status.set_note("")
        self.assertEqual((self.shown, self.status.detail), (["ready", "ready"], ""))
        self.status.set_note("on the CPU")
        self.status.error("no download")
        self.assertEqual((self.status.state, self.status.detail), ("error", "no download"))

    def test_load_failure(self):
        self.status.error()
        self.assertEqual(self.status.state, "error")


user32 = ctypes.WinDLL("user32")
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int)
user32.IsWindowVisible.argtypes = (wintypes.HWND,)
user32.IsWindow.argtypes = (wintypes.HWND,)
user32.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))


def wait_for(condition, seconds=2.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.01)
    return False


class IndicatorTests(unittest.TestCase):
    def setUp(self):
        self.indicator = ui.Indicator()
        self.addCleanup(self.indicator.close)

    def visible(self):
        return bool(user32.IsWindowVisible(self.indicator.hwnd))

    def test_shown_only_while_recording_and_processing(self):
        self.assertFalse(self.visible())
        for state, expected in (
            ("recording", True), ("processing", True), ("ready", False), ("command", True),
            ("recording", True), ("error", False), ("loading", False),
        ):
            self.indicator.show(state)
            self.assertTrue(wait_for(lambda: self.visible() == expected), state)

    def test_a_command_is_labelled_differently_from_a_dictation(self):
        self.assertEqual(ui.LABELS["command"], "● Command")
        self.assertEqual(ui.LABELS["recording"], "● Recording")
        self.indicator.show("command")
        self.assertTrue(wait_for(lambda: self.indicator._state == "command"))

    def test_never_takes_focus(self):
        before = user32.GetForegroundWindow()
        for state in ("recording", "processing", "ready", "recording"):
            self.indicator.show(state)
            time.sleep(0.1)
            self.assertNotEqual(user32.GetForegroundWindow(), self.indicator.hwnd)
        self.assertEqual(user32.GetForegroundWindow(), before)

    def test_is_on_top_unclickable_and_not_in_the_taskbar(self):
        style = user32.GetWindowLongW(self.indicator.hwnd, -20)  # GWL_EXSTYLE
        for name, flag in (
            ("topmost", 0x8), ("click-through", 0x20), ("tool window", 0x80),
            ("layered", 0x80000), ("no activate", 0x08000000),
        ):
            self.assertTrue(style & flag, name)

    def test_sits_near_the_bottom_centre_of_the_screen(self):
        self.indicator.show("recording")
        self.assertTrue(wait_for(self.visible))
        window, area = wintypes.RECT(), wintypes.RECT()
        user32.GetWindowRect(self.indicator.hwnd, ctypes.byref(window))
        user32.SystemParametersInfoW(0x30, 0, ctypes.byref(area), 0)  # SPI_GETWORKAREA
        self.assertLessEqual(window.bottom, area.bottom)
        self.assertGreater(window.top, area.top + (area.bottom - area.top) * 0.75)
        centre = (window.left + window.right) / 2
        self.assertAlmostEqual(centre, (area.left + area.right) / 2, delta=3)

    def test_close_destroys_the_window(self):
        hwnd = self.indicator.hwnd
        self.indicator.close()
        self.assertFalse(user32.IsWindow(hwnd))


class TrayTests(unittest.TestCase):
    def setUp(self):
        self.needs_setup = False
        self.cleanup, self.command, self.edits, self.quits = True, True, [], 0

        def toggle():
            self.cleanup = not self.cleanup

        def toggle_command():
            self.command = not self.command

        def quit_app():
            self.quits += 1

        self.tray = ui.Tray(
            lambda: self.cleanup, toggle, lambda: self.command, toggle_command,
            lambda: self.needs_setup, lambda: self.edits.append("setup"),
            lambda: self.edits.append("dictionary"),
            lambda: self.edits.append("snippets"), lambda: self.edits.append("tones"), quit_app,
        )

    def test_each_state_looks_different_and_is_named(self):
        seen = set()
        for state in ("loading", "ready", "recording", "command", "processing", "error"):
            self.tray.show(state)
            self.assertIn(state, self.tray.icon.title)
            seen.add(self.tray.icon.icon.tobytes())
        self.assertEqual(len(seen), 6)

    def test_the_ollama_steps_are_in_the_menu_only_while_they_are_needed(self):
        self.needs_setup = True
        items = {item.text: item for item in self.tray.icon.menu}
        self.assertEqual(len(items), 7)
        items["Set up Ollama"](self.tray.icon)
        self.assertEqual(self.edits, ["setup"])
        with mock.patch.object(self.tray.icon, "update_menu") as update:
            self.tray.show("ready")
            self.tray.show("recording")
            update.assert_called_once()  # not each time: the menu may be open
            self.needs_setup = False
            self.tray.show("ready")
            self.assertEqual(update.call_count, 2)

    def test_the_reason_of_an_error_is_in_the_tooltip(self):
        self.tray.show("error", "more than 2000 words are selected")
        self.assertEqual(
            self.tray.icon.title, "voicetexts: error, more than 2000 words are selected"
        )
        self.tray.show("ready")
        self.assertEqual(self.tray.icon.title, "voicetexts: ready")

    def test_menu_has_the_switches_the_files_and_quit(self):
        items = list(self.tray.icon.menu)
        self.assertEqual(
            [item.text for item in items],
            ["Cleanup", "Command mode", "Edit dictionary", "Edit snippets", "Edit tones", "Quit"],
        )
        cleanup, command, edit_dictionary, edit_snippets, edit_tones, quit_item = items
        edit_dictionary(self.tray.icon)
        self.assertEqual(self.edits, ["dictionary"])
        edit_snippets(self.tray.icon)
        self.assertEqual(self.edits, ["dictionary", "snippets"])
        edit_tones(self.tray.icon)
        self.assertEqual(self.edits, ["dictionary", "snippets", "tones"])
        self.assertTrue(cleanup.checked)
        cleanup(self.tray.icon)
        self.assertFalse(self.cleanup)
        self.assertFalse(cleanup.checked)
        self.assertTrue(command.checked)
        command(self.tray.icon)
        self.assertFalse(self.command)
        self.assertFalse(command.checked)
        quit_item(self.tray.icon)
        self.assertEqual(self.quits, 1)


class LaterWorker:
    """Holds submitted jobs until the test runs them."""

    def __init__(self):
        self.jobs = []

    def submit(self, job, *args):
        self.jobs.append((job, args))

    def run_all(self):
        jobs, self.jobs = self.jobs, []
        for job, args in jobs:
            job(*args)


class AppTests(unittest.TestCase):
    def setUp(self):
        self.shown, self.worker, self.recorder = [], LaterWorker(), FakeRecorder()
        self.app = dictate.App(self.recorder, ui.Status(self.shown.append), self.worker)
        self.enterContext(redirect_stdout(io.StringIO()))
        self.focus = "chat.exe"
        self.enterContext(
            mock.patch.object(dictate.tones, "focused_program", lambda: self.focus)
        )

    def dictate_once(self):
        self.app.handle("key", True)
        self.app.handle("key", True)
        self.app.handle("key", False)

    def test_states_through_one_dictation(self):
        self.app.handle("ready", "model")
        with mock.patch.object(dictate, "process", return_value=True) as process:
            self.dictate_once()
            self.worker.run_all()
        process.assert_called_once_with("model", "audio", "chat.exe")
        self.assertEqual(self.shown, ["ready", "recording", "processing", "ready"])

    def test_each_dictation_keeps_the_program_that_had_focus_at_the_key_release(self):
        self.app.handle("ready", "model")
        self.focus = "before.exe"
        self.app.handle("key", True)
        self.focus = "first.exe"

        def stop():  # stopping takes a moment: the user may already be elsewhere
            self.recorder.recording, self.focus = False, "second.exe"
            return "audio"

        with mock.patch.object(self.recorder, "stop", stop), \
             mock.patch.object(dictate, "process", return_value=True) as process:
            self.app.handle("key", False)
            self.dictate_once()
            self.focus = "later.exe"
            self.worker.run_all()
        self.assertEqual(
            [call.args[2] for call in process.call_args_list], ["first.exe", "second.exe"]
        )

    def test_keys_do_nothing_until_the_model_is_ready(self):
        self.dictate_once()
        self.assertEqual((self.recorder.starts, self.shown), (0, []))

    def test_load_failure_shows_error_and_ignores_keys(self):
        self.app.handle("failed")
        self.dictate_once()
        self.assertEqual((self.recorder.starts, self.shown), (0, ["error"]))

    def test_microphone_error_shows_error_and_carries_on(self):
        self.app.handle("ready", "model")
        with mock.patch.object(self.recorder, "start", side_effect=OSError("no microphone")), \
             self.assertLogs("voicetexts", "ERROR"):
            self.assertTrue(self.app.handle("key", True))
        self.assertEqual(self.shown, ["ready", "error"])
        self.app.handle("key", True)
        self.assertEqual(self.shown[-1], "recording")

    def test_failed_dictation_shows_error(self):
        self.app.handle("ready", "model")
        with mock.patch.object(dictate, "process", return_value=False):
            self.dictate_once()
            self.worker.run_all()
        self.assertEqual(self.shown[-1], "error")

    def test_a_command_gets_the_window_that_had_focus_at_the_key_release(self):
        self.app.handle("ready", "model")
        with mock.patch.object(dictate.tones, "GetForegroundWindow", return_value=77), \
             mock.patch.object(dictate, "process") as process, \
             mock.patch.object(dictate, "process_command", return_value="") as process_command:
            self.app.handle("command", True)
            self.app.handle("command", True)
            self.app.handle("command", False)
            self.worker.run_all()
        process_command.assert_called_once_with("model", "audio", 77)
        process.assert_not_called()
        self.assertEqual(self.shown, ["ready", "command", "processing", "ready"])

    def test_a_command_that_is_not_carried_out_shows_an_error_and_why(self):
        self.app.handle("ready", "model")
        with mock.patch.object(dictate, "process_command", return_value="no text is selected"):
            self.app.handle("command", True)
            self.app.handle("command", False)
            self.worker.run_all()
        self.assertEqual(self.shown[-1], "error")
        self.assertEqual(self.app.status.reason, "no text is selected")

    def test_the_missing_ollama_error_goes_away_once_ollama_is_set_up(self):
        self.app.handle("ready", "model")
        for reason, state in ((dictate.NO_OLLAMA, "ready"), ("no text is selected", "error")):
            with mock.patch.object(dictate, "process_command", return_value=reason):
                self.app.handle("command", True)
                self.app.handle("command", False)
                self.worker.run_all()
            self.app.handle("note", f"no cleanup: {dictate.NO_OLLAMA}")
            self.assertEqual(self.app.status.state, "error")
            self.app.handle("note", "")
            self.assertEqual(self.app.status.state, state)

    def test_the_other_hotkey_does_nothing_during_a_recording(self):
        self.app.handle("ready", "model")
        for first, other, state in (("key", "command", "recording"), ("command", "key", "command")):
            self.app.handle(first, True)
            self.app.handle(other, True)
            self.app.handle(other, False)
            self.assertTrue(self.recorder.recording)
            self.assertEqual(self.shown[-1], state)
            self.app.handle(first, False)
            self.assertFalse(self.recorder.recording)
        self.assertEqual(self.recorder.starts, 2)

    def test_quit_stops_a_recording_in_progress(self):
        self.app.handle("ready", "model")
        self.app.handle("key", True)
        self.assertFalse(self.app.handle("quit"))
        self.assertFalse(self.recorder.recording)
        self.assertEqual(self.worker.jobs, [])


class CommandKeyTests(unittest.TestCase):
    DOWN, UP = 0x0100, 0x0101
    F9 = dictate.COMMAND_HOTKEY.value.vk

    def setUp(self):
        self.events, self.modifier = Queue(), False
        self.key = dictate.CommandKey(self.events)
        self.enterContext(
            mock.patch.object(dictate, "modifier_is_down", lambda: self.modifier)
        )

    def queued(self):
        return [self.events.get_nowait() for _ in range(self.events.qsize())]

    def test_the_key_is_queued_and_kept_from_the_app(self):
        self.assertTrue(self.key.takes(self.DOWN, self.F9))
        self.assertTrue(self.key.takes(self.DOWN, self.F9))  # key repeat
        self.assertTrue(self.key.takes(self.UP, self.F9))
        self.assertEqual(
            self.queued(), [("command", True), ("command", True), ("command", False)]
        )

    def test_other_keys_and_shortcuts_with_the_key_reach_the_app(self):
        self.assertFalse(self.key.takes(self.DOWN, 0x41))
        self.modifier = True
        self.assertFalse(self.key.takes(self.DOWN, self.F9))
        self.assertFalse(self.key.takes(self.UP, self.F9))
        self.assertEqual(self.queued(), [])

    def test_the_key_reaches_the_app_while_command_mode_is_off(self):
        with mock.patch.object(dictate, "COMMAND_MODE", False):
            self.assertFalse(self.key.takes(self.DOWN, self.F9))
            self.assertFalse(self.key.takes(self.UP, self.F9))
        self.assertEqual(self.queued(), [])

    def test_a_release_is_seen_even_if_the_mode_was_switched_off_meanwhile(self):
        self.key.takes(self.DOWN, self.F9)
        self.modifier = True
        with mock.patch.object(dictate, "COMMAND_MODE", False):
            self.assertTrue(self.key.takes(self.UP, self.F9))
        self.assertEqual(self.queued()[-1], ("command", False))


class FirstRunTests(TempFolder):
    """load_in_background() on PCs where something is missing."""

    def setUp(self):
        super().setUp()
        self.events, self.states = Queue(), ["ready"]
        self.warm_up, self.dialog = mock.Mock(), mock.Mock()
        for name, value in {
            "SETTINGS_FILE": self.folder / "settings.json",
            "DICTIONARY_FILE": self.folder / "dictionary.txt",
            "SNIPPETS_FILE": self.folder / "snippets.txt",
            "TONES_FILE": self.folder / "tones.txt",
            "OLLAMA_STATE": "ready", "OLLAMA_CHECK_SECONDS": 0.01, "GPU_PROBLEM": "",
            "warm_up_cleanup": self.warm_up,
        }.items():
            self.enterContext(mock.patch.object(dictate, name, value))
        self.enterContext(mock.patch.object(dictate.dialog, "Dialog", self.dialog))
        self.enterContext(mock.patch.object(
            dictate.firstrun, "ollama_state",
            lambda *args: self.states.pop(0) if len(self.states) > 1 else self.states[0],
        ))
        self.enterContext(redirect_stdout(io.StringIO()))

    def load(self, problem="", **options):
        options = options or {"return_value": ("model", problem)}
        with mock.patch.object(dictate, "load_model", **options):
            dictate.load_in_background(self.events)

    def queued(self):
        return [self.events.get_nowait() for _ in range(self.events.qsize())]

    def text(self):
        return " ".join(str(part) for part in self.dialog.call_args.args)

    def test_no_message_when_everything_is_there(self):
        self.load()
        self.dialog.assert_not_called()
        self.warm_up.assert_called_once()
        self.assertEqual(self.queued(), [("note", ""), ("ready", "model")])

    def test_a_missing_ollama_is_explained_once_and_dictation_is_ready(self):
        self.states = ["missing"]
        with mock.patch.object(dictate.threading, "Thread"):
            self.load()
            self.assertIn("ollama pull qwen2.5:3b", self.text())
            labels = [label for label, _ in self.dialog.call_args.kwargs["buttons"]]
            self.assertEqual(labels, ["Open the download page", "Copy the command"])
            self.assertEqual(self.queued()[-1], ("ready", "model"))
            self.warm_up.assert_not_called()
            self.load()
        self.dialog.assert_called_once()

    def test_cleanup_starts_by_itself_once_ollama_is_set_up(self):
        self.states = ["missing", "missing", "no model", "ready"]
        self.load()
        self.assertTrue(wait_for(lambda: self.warm_up.called))
        self.assertTrue(wait_for(lambda: dictate.OLLAMA_STATE == "ready"))
        self.assertTrue(wait_for(lambda: self.events.qsize() >= 3))
        self.assertEqual(self.queued()[-1], ("note", ""))

    def test_the_cpu_is_explained_once_and_stays_in_the_tooltip(self):
        for _ in range(2):
            self.load("No NVIDIA GPU was found.")
            note = dict(self.queued())["note"]
            self.assertIn("CPU", note)
        self.dialog.assert_called_once()
        self.assertIn("No NVIDIA GPU was found.", self.text())
        self.assertIn("small", self.text())

    def test_no_ollama_message_if_nothing_uses_it(self):
        self.states = ["missing"]
        with mock.patch.object(dictate, "CLEANUP", False), \
             mock.patch.object(dictate, "COMMAND_MODE", False), \
             mock.patch.object(dictate.threading, "Thread"):
            self.load()
        self.dialog.assert_not_called()

    def test_a_failed_download_says_what_to_do(self):
        with self.assertLogs("voicetexts", "ERROR"):
            self.load(side_effect=dictate.firstrun.DownloadFailed("offline"))
        self.assertIn("internet", self.text())
        self.assertEqual(self.queued(), [("failed", "the speech model was not downloaded")])

    def test_the_tooltip_fits_in_what_windows_allows(self):
        with mock.patch.object(dictate, "GPU_PROBLEM", "x"), \
             mock.patch.object(dictate, "OLLAMA_STATE", "missing"):
            self.assertLess(len(f"voicetexts: ready, {dictate.note()}"), 128)


class MenuActionTests(TempFolder):
    def test_edit_dictionary_opens_the_file_creating_it_if_needed(self):
        path = self.folder / "dictionary.txt"
        with mock.patch.object(dictate, "DICTIONARY_FILE", path), \
             mock.patch.object(dictate.os, "startfile") as opened:
            dictate.edit_dictionary()
        opened.assert_called_once_with(path)
        self.assertTrue(path.is_file())

    def test_edit_snippets_opens_the_file_creating_it_if_needed(self):
        path = self.folder / "snippets.txt"
        with mock.patch.object(dictate, "SNIPPETS_FILE", path), \
             mock.patch.object(dictate.os, "startfile") as opened:
            dictate.edit_snippets()
        opened.assert_called_once_with(path)
        self.assertTrue(path.is_file())

    def test_edit_tones_opens_the_file_creating_it_if_needed(self):
        path = self.folder / "tones.txt"
        with mock.patch.object(dictate, "TONES_FILE", path), \
             mock.patch.object(dictate.os, "startfile") as opened:
            dictate.edit_tones()
        opened.assert_called_once_with(path)
        self.assertTrue(path.is_file())

    def test_a_file_that_cannot_be_opened_is_logged(self):
        with mock.patch.object(dictate, "DICTIONARY_FILE", self.folder / "dictionary.txt"), \
             mock.patch.object(dictate.os, "startfile", side_effect=OSError("no editor")), \
             redirect_stdout(io.StringIO()), self.assertLogs("voicetexts", "ERROR"):
            dictate.edit_dictionary()

    def test_loading_creates_the_files_the_user_edits(self):
        path, snippets_path = self.folder / "dictionary.txt", self.folder / "snippets.txt"
        tones_path = self.folder / "tones.txt"
        with mock.patch.object(dictate, "DICTIONARY_FILE", path), \
             mock.patch.object(dictate, "SNIPPETS_FILE", snippets_path), \
             mock.patch.object(dictate, "TONES_FILE", tones_path), \
             mock.patch.object(dictate, "load_model", return_value=("model", "")), \
             mock.patch.object(dictate.firstrun, "ollama_state", return_value="ready"), \
             mock.patch.object(dictate, "warm_up_cleanup"), \
             redirect_stdout(io.StringIO()):
            dictate.load_in_background(Queue())
        self.assertIn("Supabase", path.read_text(encoding="utf-8"))
        self.assertIn("my github", snippets_path.read_text(encoding="utf-8"))
        self.assertIn("whatsapp.exe", tones_path.read_text(encoding="utf-8"))

    def test_switching_cleanup_saves_it_and_loads_the_model_when_turned_on(self):
        path = self.folder / "settings.json"
        loaded = threading.Event()
        with mock.patch.object(dictate, "CLEANUP", True), \
             mock.patch.object(dictate, "SETTINGS_FILE", path), \
             mock.patch.object(dictate, "warm_up_cleanup", loaded.set), \
             redirect_stdout(io.StringIO()):
            dictate.toggle_cleanup()
            self.assertFalse(dictate.CLEANUP)
            self.assertEqual(json.loads(path.read_text()), {"cleanup": False})
            self.assertFalse(loaded.is_set())
            dictate.toggle_cleanup()
            self.assertTrue(dictate.CLEANUP)
            self.assertEqual(json.loads(path.read_text()), {"cleanup": True})
            self.assertTrue(loaded.wait(2))

    def test_command_mode_is_on_at_first_and_switching_it_saves_the_choice(self):
        self.assertIs(dictate.COMMAND_MODE, True)
        path = self.folder / "settings.json"
        path.write_text('{"cleanup": false}', encoding="utf-8")
        with mock.patch.object(dictate, "COMMAND_MODE", True), \
             mock.patch.object(dictate, "SETTINGS_FILE", path), redirect_stdout(io.StringIO()):
            dictate.toggle_command_mode()
            self.assertFalse(dictate.COMMAND_MODE)
            dictate_settings = json.loads(path.read_text())
            self.assertEqual(dictate_settings, {"cleanup": False, "command_mode": False})
            dictate.toggle_command_mode()
            self.assertTrue(dictate.COMMAND_MODE)

    def test_second_copy_leaves_without_loading_anything(self):
        output = io.StringIO()
        with mock.patch.object(dictate.runtime, "claim_single_instance", return_value=None), \
             mock.patch.object(dictate, "load_model") as load_model, \
             mock.patch.object(dictate.ui, "Tray") as tray, \
             redirect_stdout(output):
            dictate.main()
        load_model.assert_not_called()
        tray.assert_not_called()
        self.assertIn("already running", output.getvalue())


if __name__ == "__main__":
    unittest.main()
