# Third-Party Licenses

RawViewer's own source code is released under the MIT License (see `LICENSE`).
The application uses and/or bundles the following third-party components; each
remains under its own license.

## Runtime components

The Windows distribution (`RawViewer-1.0.0-win64.zip` / `dist\RawViewer\`)
bundles these components unmodified inside the `_internal\` folder.

| Component | Version | License | Copyright / source |
|---|---|---|---|
| **Qt 6** (Core, Gui, Widgets, Network, etc.) | 6.12.1 | LGPL-3.0-only (also available under GPL-3.0-only or commercial) | The Qt Company Ltd. — <https://www.qt.io/qt-6>, source: <https://code.qt.io/cgit/> |
| **PySide6-Essentials** / **Shiboken6** | 6.12.1 | LGPL-3.0-only (or GPL-3.0-only / commercial) | The Qt Company Ltd. — <https://doc.qt.io/qtforpython-6/> |
| **LibRaw** (via rawpy, bundled as `raw_r.dll`) | bundled with rawpy 0.28.0 | LGPL-2.1-only or CDDL-1.0 (dual-licensed) | LibRaw LLC and contributors — <https://www.libraw.org/>, source: <https://github.com/LibRaw/LibRaw> |
| **rawpy** | 0.28.0 | MIT | Maik Riechert and contributors — <https://github.com/letmaik/rawpy> |
| **Pillow** (including bundled codecs such as libjpeg-turbo, zlib, libtiff) | 13.0.0 | MIT-CMU (bundled helper libraries under their respective licenses, see Pillow's `LICENSE`) | Jeffrey A. Clark and contributors — <https://python-pillow.org/>, source: <https://github.com/python-pillow/Pillow> |
| **NumPy** | 2.5.5 | BSD-3-Clause (bundled parts also under 0BSD, MIT, Zlib and CC0-1.0) | NumPy developers — <https://numpy.org/>, source: <https://github.com/numpy/numpy> |
| **ExifRead** | 3.5.1 | BSD-3-Clause | Gene Cash, Ianaré Sévi and contributors — <https://github.com/ianare/exif-py> |

License texts for the permissive components above are available in the
corresponding PyPI packages (`*.dist-info/licenses/`). The GNU LGPL texts are
available at:

- LGPL-3.0: <https://www.gnu.org/licenses/lgpl-3.0.html>
- LGPL-2.1: <https://www.gnu.org/licenses/old-licenses/lgpl-2.1.html>
- CDDL-1.0: <https://opensource.org/licenses/CDDL-1.0>

### LGPL compliance notes

- Qt/PySide6/Shiboken and LibRaw are used as separate, dynamically loaded
  libraries in `_internal\`; they are not statically linked into
  `RawViewer.exe` and have not been modified by RawViewer.
- You may replace or patch those DLLs in your extracted copy for debugging or
  your own builds; the distribution does not prevent this.
- Corresponding source code is available from the upstream projects linked
  above.

## Build-time tools (not bundled with the app)

| Tool | Version | License | Notes |
|---|---|---|---|
| **PyInstaller** | 6.22.3 | GPL-2.0-or-later with a special exception | Used only to build the standalone Windows distribution. The bootloader exception permits distributing built applications under any license. — <https://pyinstaller.org/> |
| **pytest** | dev dependency | MIT | Used only for running tests. — <https://pytest.org/> |
| **uv** | dev tool | Apache-2.0 / MIT | Environment and build runner. — <https://docs.astral.sh/uv/> |

If you redistribute RawViewer or a modified build, keep this notice (and the
`LICENSE` file) with the distribution.
