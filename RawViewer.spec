# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for RawViewer (onedir Windows build).

Build:  uv run pyinstaller RawViewer.spec
Output: dist/RawViewer/RawViewer.exe (+ bundled Qt/LibRaw/Pillow binaries)
"""

import os

from PyInstaller.utils.hooks import collect_all, collect_dynamic_libs

block_cipher = None

datas, binaries_rawpy, hiddenimports = collect_all("rawpy")
binaries = list(binaries_rawpy) + collect_dynamic_libs("rawpy")

# rawpy loads raw_r.dll (LibRaw) at runtime; make sure it is in the bundle.
import rawpy  # noqa: E402

_rawpy_dir = os.path.dirname(rawpy.__file__)
for _dll in ("raw_r.dll", "vcomp140.dll"):
    _p = os.path.join(_rawpy_dir, _dll)
    if os.path.isfile(_p) and not any(src == _p for src, _ in binaries):
        binaries.append((_p, "rawpy"))

a = Analysis(
    ["main.py"],
    pathex=["src"],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports + ["exifread", "PIL.Image", "PIL.JpegImagePlugin"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "scipy", "test", "tests"],
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="RawViewer",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="RawViewer",
)
