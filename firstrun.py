"""What a first run needs: the speech model, a check of the GPU and one of Ollama."""

import ctypes
import json
import os
import shutil
import urllib.request
from pathlib import Path

import ctranslate2
from faster_whisper.utils import _MODELS, disabled_tqdm
from huggingface_hub import snapshot_download

MODEL_FILES = [
    "config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*",
]
OLLAMA_PAGE = "https://ollama.com/download"
READY, NO_MODEL, STOPPED, MISSING = "ready", "no model", "stopped", "missing"
# No proxies: this only ever asks this computer.
LOCAL_HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class DownloadFailed(Exception):
    pass


def download(name, report):
    """Download a speech model and return its folder. Calls report(bytes done, total)."""

    class Bar(disabled_tqdm):
        """Hugging Face makes several of these. One counts the bytes written to disk."""

        def __init__(self, *args, **options):
            super().__init__(*args, **options)
            self.total = options.get("total")  # raised later, as files are found
            self._counts = str(options.get("desc")).startswith("Reconstructing")
            self._done = 0

        def update(self, count=1):
            if self._counts:
                self._done += count
                report(self._done, self.total or 0)

    try:
        return snapshot_download(_MODELS[name], allow_patterns=MODEL_FILES, tqdm_class=Bar)
    except Exception as error:  # of many types: no network, server down, disk full
        raise DownloadFailed(f"{type(error).__name__}: {error}") from error


def progress_text(done, total):
    if not total:
        return "Connecting…"
    return f"{done / 1e6:.0f} MB of {total / 1e6:.0f} MB ({100 * done // total}%)"


def gpu_problem():
    """Why the GPU cannot be used, or "". Checked before the large model is downloaded."""
    try:
        if not ctranslate2.get_cuda_device_count():
            return "No NVIDIA GPU was found."
        if "float16" not in ctranslate2.get_supported_compute_types("cuda"):
            return "The NVIDIA GPU is too old."
        for name in ("cublas64_12.dll", "cublasLt64_12.dll"):
            try:
                ctypes.WinDLL(name, winmode=0)  # 0: also look on PATH
            except OSError:
                return f"The NVIDIA library {name} is missing."
    except Exception as error:
        return f"The NVIDIA GPU cannot be used ({error})."
    return ""


def ollama_is_installed():
    folder = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama"
    return bool(shutil.which("ollama")) or (folder / "ollama.exe").is_file()


def ollama_state(chat_url, models):
    """READY if Ollama runs and has all the models, or what is missing."""
    try:
        url = chat_url.replace("/api/chat", "/api/tags")
        with LOCAL_HTTP.open(url, timeout=5) as response:
            have = {model["name"] for model in json.load(response)["models"]}
    except (OSError, ValueError, KeyError, TypeError):
        return STOPPED if ollama_is_installed() else MISSING
    wanted = {name if ":" in name else f"{name}:latest" for name in models}
    return READY if wanted <= have else NO_MODEL


def pull_command(model):
    return f"ollama pull {model}"


def setup_steps(state, model):
    """What to do about Ollama, for someone who has never heard of it."""
    steps = {
        MISSING: [f"Download Ollama from {OLLAMA_PAGE} and install it."],
        STOPPED: ["Start Ollama from the Start menu."],
        NO_MODEL: [],
    }[state]
    only_if = " If you have not done so before, open" if state == STOPPED else " Open"
    steps.append(
        f"{only_if.strip()} PowerShell and run this command (a download of about 1.9 GB):\n"
        f"     {pull_command(model)}"
    )
    numbered = "\n".join(f"{number}. {step}" for number, step in enumerate(steps, 1))
    return (
        "Dictation works, but the text is pasted as it was heard. Cleanup and Command mode "
        "need Ollama, a free program that runs a language model on this computer.\n\n"
        f"{numbered}\n\nvoicetexts notices by itself when this is done."
    )
