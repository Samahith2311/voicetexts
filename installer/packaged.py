"""Runs first in the packaged app, before any other import."""

import os
import sys
import types

# PyAV brings FFmpeg along. faster_whisper imports it only to read audio files, and
# this app gives it samples.
sys.modules["av"] = types.ModuleType("av")
# The faster download library is not included. Without this, that is logged as a problem.
os.environ["HF_HUB_DISABLE_XET"] = "1"
