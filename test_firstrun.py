"""Tests for what a first run needs."""

import http.server
import json
import threading
import unittest
from unittest import mock

import firstrun
from test_dictate import closed_port_url

MODEL = "qwen2.5:3b"


class OllamaStateTests(unittest.TestCase):
    def state(self, names, status=200):
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(status)
                self.end_headers()
                self.wfile.write(json.dumps({"models": [{"name": n} for n in names]}).encode())

            def log_message(self, *args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_port}/api/chat"
        return firstrun.ollama_state(url, {MODEL})

    def test_ready_when_the_model_is_there(self):
        self.assertEqual(self.state(["llama3:8b", MODEL]), firstrun.READY)

    def test_the_model_is_missing(self):
        self.assertEqual(self.state(["llama3:8b"]), firstrun.NO_MODEL)
        self.assertEqual(self.state([]), firstrun.NO_MODEL)

    def test_a_model_named_without_a_tag_is_the_latest_one(self):
        with mock.patch(f"{__name__}.MODEL", "mistral"):
            self.assertEqual(self.state(["mistral:latest"]), firstrun.READY)

    def test_not_running_or_not_installed(self):
        for installed, expected in ((True, firstrun.STOPPED), (False, firstrun.MISSING)):
            with mock.patch.object(firstrun, "ollama_is_installed", return_value=installed):
                self.assertEqual(firstrun.ollama_state(closed_port_url(), {MODEL}), expected)

    def test_another_answer_counts_as_not_running(self):
        with mock.patch.object(firstrun, "ollama_is_installed", return_value=True):
            self.assertEqual(self.state([], status=500), firstrun.STOPPED)


class SetupTextTests(unittest.TestCase):
    def test_each_state_gives_only_the_steps_that_are_left(self):
        pull = f"ollama pull {MODEL}"
        missing = firstrun.setup_steps(firstrun.MISSING, MODEL)
        self.assertIn("ollama.com/download", missing)
        self.assertIn(pull, missing)
        stopped = firstrun.setup_steps(firstrun.STOPPED, MODEL)
        self.assertIn("Start menu", stopped)
        self.assertIn(pull, stopped)
        self.assertNotIn("ollama.com", stopped)
        no_model = firstrun.setup_steps(firstrun.NO_MODEL, MODEL)
        self.assertIn(pull, no_model)
        self.assertNotIn("Start menu", no_model)

    def test_says_what_works_until_then(self):
        for state in (firstrun.MISSING, firstrun.STOPPED, firstrun.NO_MODEL):
            text = firstrun.setup_steps(state, MODEL)
            self.assertIn("Dictation works", text)
            self.assertIn("Command mode", text)


class GpuTests(unittest.TestCase):
    def problem(self, gpus=1, types=("float16",), missing=()):
        def load(name, winmode):
            if name in missing:
                raise OSError("not found")

        with mock.patch.object(firstrun.ctranslate2, "get_cuda_device_count", return_value=gpus), \
             mock.patch.object(
                 firstrun.ctranslate2, "get_supported_compute_types", return_value=set(types)), \
             mock.patch.object(firstrun.ctypes, "WinDLL", load):
            return firstrun.gpu_problem()

    def test_a_usable_gpu(self):
        self.assertEqual(self.problem(), "")

    def test_what_is_wrong_is_found_before_the_large_model_is_downloaded(self):
        self.assertIn("No NVIDIA GPU", self.problem(gpus=0))
        self.assertIn("too old", self.problem(types=("float32", "int8")))
        self.assertIn("cublas64_12.dll", self.problem(missing=["cublas64_12.dll"]))

    def test_a_broken_driver_is_a_problem_and_not_a_crash(self):
        with mock.patch.object(
            firstrun.ctranslate2, "get_cuda_device_count", side_effect=RuntimeError("driver")
        ):
            self.assertIn("driver", firstrun.gpu_problem())


class DownloadTests(unittest.TestCase):
    def test_reports_the_bytes_on_disk_and_not_the_other_bars(self):
        def snapshot_download(repo, tqdm_class, allow_patterns):
            self.assertEqual(repo, "Systran/faster-whisper-small")
            self.assertIn("model.bin", allow_patterns)
            network = tqdm_class(desc="Downloading bytes", total=0, initial=0, unit="B")
            disk = tqdm_class(desc="Reconstructing (incomplete total...)", total=0, unit="B")
            disk.total += 200
            for bar, count in ((network, 77), (disk, 50), (disk, 150)):
                bar.update(count)
            return "folder"

        seen = []
        with mock.patch.object(firstrun, "snapshot_download", snapshot_download):
            path = firstrun.download("small", lambda done, total: seen.append((done, total)))
        self.assertEqual(path, "folder")
        self.assertEqual(seen, [(50, 200), (200, 200)])

    def test_any_failure_is_a_failed_download(self):
        for error in (OSError("disk full"), ValueError("odd")):
            with mock.patch.object(firstrun, "snapshot_download", side_effect=error), \
                 self.assertRaises(firstrun.DownloadFailed):
                firstrun.download("small", lambda done, total: None)

    def test_progress_text(self):
        self.assertEqual(firstrun.progress_text(0, 0), "Connecting…")
        self.assertEqual(
            firstrun.progress_text(405_000_000, 1_620_000_000), "405 MB of 1620 MB (25%)")


if __name__ == "__main__":
    unittest.main()
