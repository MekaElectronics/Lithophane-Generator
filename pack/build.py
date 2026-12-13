#!/usr/bin/env python3
# Copyright (C) 2026 MekaElectronics
# SPDX-License-Identifier: GPL-3.0-or-later
# This program is free software under the GNU General Public License v3 or later; see LICENSE.
r"""
Build LithoGen as a standalone app that runs without Python.

    pip install -r requirements.txt pyinstaller
    python pack/build.py

Output, all inside pack/:
    dist/LithoGen/                      the app folder: LithoGen(.exe), lithogen-cli(.exe)
    dist/LithoGen-<version>-<os>.zip    the same folder zipped, ready to upload to a release
    build/                              PyInstaller's scratch files, safe to delete

Build on each system you want to ship: a Windows build runs on Windows only.
"""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys

PACK = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(PACK)
DIST = os.path.join(PACK, "dist")
WORK = os.path.join(PACK, "build")
APP = os.path.join(DIST, "LithoGen")
EXTRAS = ("LICENSE", "ReleaseNotes.html")


def version() -> str:
    sys.path.insert(0, ROOT)
    from lithogen import __version__

    return __version__


def os_name() -> str:
    names = {"win32": "Windows", "darwin": "macOS"}
    name = names.get(sys.platform, "Linux")
    machine = platform.machine().lower()
    return f"{name}-arm64" if machine in ("arm64", "aarch64") else name


def run_pyinstaller() -> None:
    import PyInstaller.__main__

    PyInstaller.__main__.run([
        os.path.join(PACK, "LithoGen.spec"),
        "--distpath", DIST,
        "--workpath", WORK,
        "--noconfirm",
        "--clean",
    ])


def add_extras() -> None:
    for name in EXTRAS:
        shutil.copy2(os.path.join(ROOT, name), os.path.join(APP, name))


def smoke_test() -> None:
    r"""
    Run the bundled command line tool on the sample image, without writing anything.
    """
    cli = os.path.join(APP, "lithogen-cli" + (".exe" if sys.platform == "win32" else ""))
    sample = os.path.join(ROOT, "lithogen_tutorial", "Sticker.jpeg")
    out = subprocess.run([cli, sample, "--dry-run", "-s", "40"], capture_output=True, text=True)
    if out.returncode != 0 or "watertight" not in out.stdout:
        sys.exit(f"smoke test failed:\n{out.stdout}\n{out.stderr}")
    print("smoke test: the bundled CLI built a watertight plate")


def make_zip() -> str:
    base = os.path.join(DIST, f"LithoGen-{version()}-{os_name()}")
    return shutil.make_archive(base, "zip", root_dir=DIST, base_dir="LithoGen")


def size_mb(path: str) -> float:
    total = 0
    for folder, _dirs, files in os.walk(path):
        total += sum(os.path.getsize(os.path.join(folder, f)) for f in files)
    return total / 1e6


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--no-zip", action="store_true", help="leave the folder unzipped")
    parser.add_argument("--no-test", action="store_true", help="skip the smoke test")
    args = parser.parse_args()

    run_pyinstaller()
    add_extras()
    if not args.no_test:
        smoke_test()
    print(f"app folder: {APP} ({size_mb(APP):.0f} MB)")
    if not args.no_zip:
        archive = make_zip()
        print(f"zip:        {archive} ({os.path.getsize(archive) / 1e6:.0f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
