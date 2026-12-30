"""Build the app folder and the installer: .venv\\Scripts\\python installer\\build.py

Needs PyInstaller in the virtual environment and Inno Setup 6.7. Results go to dist.
"""

import importlib.metadata as metadata
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DIST = ROOT / "dist"
LICENSES = DIST / "licenses"
NOT_SHIPPED = {"av", "hf-xet", "nvidia-cudnn-cu12", "nvidia-cuda-nvrtc-cu12"}
APACHE = "huggingface_hub"  # its license file is the plain Apache 2.0 text


def canonical(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def shipped_packages():
    """The packages in requirements.txt and everything they need, without duplicates."""
    lines = (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    waiting = [line.split("==")[0] for line in lines if "==" in line]
    found = {}
    while waiting:
        name = canonical(waiting.pop())
        if name in found or name in NOT_SHIPPED:
            continue
        try:
            found[name] = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            continue  # needed on another system only
        for requirement in found[name].requires or []:
            if "extra ==" not in requirement:
                waiting.append(re.match(r"[\w.-]+", requirement)[0])
    return dict(sorted(found.items()))


def license_name(package):
    data = package.metadata
    text = data.get("License-Expression") or (data.get("License") or "").split("\n")[0]
    classifiers = data.get_all("Classifier") or []
    return text or next(c.split(" :: ")[-1] for c in classifiers if "License" in c)


def license_files(name, package):
    files = [
        Path(package.locate_file(file)) for file in package.files or []
        if re.search(r"licen[sc]e|copying|notice", file.name, re.IGNORECASE)
        and file.suffix not in (".py", ".pyc")
    ]
    if files:
        return files
    if (HERE / "licenses" / f"{name}.txt").is_file():
        return [HERE / "licenses" / f"{name}.txt"]
    if "Apache" in license_name(package):
        return license_files("", metadata.distribution(APACHE))
    raise SystemExit(f"No license text for {name}. Add installer/licenses/{name}.txt")


def collect_licenses():
    shutil.rmtree(LICENSES, ignore_errors=True)
    LICENSES.mkdir(parents=True)
    index = ["voicetexts contains or downloads these components.", ""]
    for name, package in shipped_packages().items():
        text = "\n\n".join(
            file.read_text(encoding="utf-8", errors="replace")
            for file in license_files(name, package)
        )
        (LICENSES / f"{name}.txt").write_text(text, encoding="utf-8")
        index.append(f"{name} {package.version}: {license_name(package)}")
    shutil.copy(Path(sys.base_prefix) / "LICENSE.txt", LICENSES / "python.txt")
    shutil.copy(HERE / "licenses" / "portaudio.txt", LICENSES / "portaudio.txt")
    index += [
        f"python {sys.version.split()[0]}: PSF-2.0",
        "portaudio, part of sounddevice: MIT",
        "Intel OpenMP and an NVIDIA cuDNN file, part of ctranslate2: their makers' licenses",
        "PyInstaller, the program starter: GPL-2.0 with an exception for packaged programs",
        "",
        "pystray and pynput are under the LGPL, version 3. They are the plain files in",
        "_internal\\pystray and _internal\\pynput, and you may replace them.",
        "The CUDA library is downloaded from pypi.org during the installation, on PCs with",
        "an NVIDIA driver only, and is under the license in nvidia-cublas-cu12.txt.",
    ]
    (LICENSES / "INDEX.txt").write_text("\n".join(index) + "\n", encoding="utf-8")


def inno_setup():
    folders = (os.environ["LOCALAPPDATA"] + r"\Programs", os.environ["ProgramFiles(x86)"])
    for folder in folders:
        compiler = Path(folder) / "Inno Setup 6" / "ISCC.exe"
        if compiler.is_file():
            return compiler
    raise SystemExit("Inno Setup is missing: winget install JRSoftware.InnoSetup")


def main():
    subprocess.run(
        [sys.executable, "-m", "PyInstaller", "--noconfirm", "--log-level", "WARN",
         "--distpath", DIST, "--workpath", ROOT / "build", HERE / "voicetexts.spec"],
        check=True,
    )
    collect_licenses()
    subprocess.run([inno_setup(), "/Qp", HERE / "voicetexts.iss"], check=True)


if __name__ == "__main__":
    main()
