# PyInstaller recipe for the app folder. installer/build.py runs it.
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

ROOT = Path(SPECPATH).parent
sys.path.insert(0, str(ROOT))

import ui

ICON = Path(workpath) / "voicetexts.ico"
ui.icon_image("ready").resize((256, 256)).save(ICON)

analysis = Analysis(
    [str(ROOT / "dictate.py")],
    pathex=[str(ROOT)],
    binaries=collect_dynamic_libs("ctranslate2"),
    datas=collect_data_files("faster_whisper"),
    runtime_hooks=[str(Path(SPECPATH) / "packaged.py")],
    # av, hf_xet: see packaged.py. nvidia: the installer downloads what is needed.
    excludes=["av", "hf_xet", "nvidia", "setuptools", "tkinter"],
    # As plain files, so that anyone can replace these two LGPL libraries.
    module_collection_mode={"pystray": "py", "pynput": "py"},
)
program = EXE(
    PYZ(analysis.pure), analysis.scripts, exclude_binaries=True, name="voicetexts",
    icon=str(ICON), console=False, upx=False,
)
COLLECT(program, analysis.binaries, analysis.datas, name="voicetexts", upx=False)
