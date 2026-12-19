# RawViewer

An original, fully offline RAW photo culling viewer for Windows.

RawViewer gives you the fast review workflow of a dedicated culling tool —
instant previews, keyboard-driven star ratings and pick/reject flags, a loupe
with fit/1:1 zoom, and one-click JPEG export of the preview — with **no
activation, no trial timer, no accounts and no network code at all**. The
software runs entirely on your PC. Ratings are stored in a plain
`.rawviewer.json` sidecar next to your photos, so they stay portable and
inspectable.

## Engine

| Job | Technology |
|---|---|
| RAW decoding | **LibRaw** (via [rawpy](https://github.com/letmaik/rawpy)) — the same open-source engine family used by darktable/RawTherapee |
| Fast preview | The JPEG preview embedded in your RAW file (or a half-size LibRaw render when no preview exists) |
| UI | Qt 6 via PySide6 |
| JPEG encode | libjpeg via Pillow |
| EXIF metadata | ExifRead (RAW) / Pillow (images) |

Nothing in the decoding path runs in Python: LibRaw, libjpeg and Qt are native
C/C++ libraries. The Python layer only orchestrates files, keys and widgets,
so culling throughput is disk- and decode-bound, not interpreter-bound.
Preview latency matches a native app: embedded previews are DCT-scaled during
decode; files *without* an embedded preview (e.g. MotionCam DNGs) fall back to
a half-size LibRaw render.

## Features

- **Grid + Loupe modes** with a bottom filmstrip, direct folder drop, and
  remembered last folder / window geometry / filter / sort
- **Culling**: `1`–`5` stars, `0` clear, `P` pick, `X` reject, `U` unflag —
  saved instantly to `.rawviewer.json` in the folder
- **Filters & sort**: star thresholds, picked/rejected/unflagged, All RAW
  (sensor RAW + TIFF only); name, date, size or rating
- **Loupe**: fit / actual-pixels zoom (`Z`, double-click, wheel at cursor),
  drag-pan, camera HUD (body, dimensions, exposure line, position), `H` hides HUD
- **RAW analysis** (`B`, `C`): real RAW histogram computed from the sensor data
  (not the JPEG preview), over/under-exposure clipping warnings (red = blown
  highlights, blue = crushed shadows) and clipped-pixel percentages
- **Adjustments** (`E`): non-destructive exposure (±2 EV), highlights
  (soft-knee control: positive brightens highlights, negative compresses and
  recovers their detail), temperature, tint and shadow-boost sliders applied
  live to the preview and to single-file export; adjustments are remembered
  per photo for the session, and adjusted previews are cached so revisiting a
  photo is instant
- **Preview source** (`Y`): switch between RAW-based preview (LibRaw render,
  default) and the embedded JPEG preview for maximum speed. Files without an
  embedded preview fall back to the half-size render; toggling source while a
  full-resolution render is displayed leaves full-render mode so the selected
  source becomes visible.
- **Full render on demand** (`R`): upgrades the current preview to a
  full-resolution LibRaw render; remembered per photo for the session
- **Export JPG** (`Ctrl+S`): save the preview (embedded JPEG or half-size
  render) or a full LibRaw render as JPEG, with quality (60–100), max long
  edge (preset or custom), output folder, filename suffix and overwrite/auto-
  rename rules. `Ctrl+Shift+S` exports everything currently visible. Batch
  export shows a cancellable progress dialog. JPEG originals can be copied
  losslessly at quality 100.
- **Offline by construction**: there is no networking code in the app
  (enforced by a test), no telemetry, nothing to activate and nothing that expires.

## Download (Windows x64)

Grab the latest `RawViewer-1.0.0-win64.zip` from the
[Releases](https://github.com/YOUR-USER/RawViewer/releases) page. You do **not**
need Python — the archive contains the full app:

1. Right-click the downloaded `.zip` → **Extract All…**
2. Run **`RawViewer.exe`** from inside the extracted `RawViewer\` folder.

> **Keep the whole folder.** `RawViewer.exe` is only a small launcher; the Qt,
> LibRaw and Pillow libraries live in the `_internal\` subfolder next to it.
> Copying the exe out on its own will not work. The folder also contains
> `LICENSE` and `THIRD_PARTY_LICENSES.md`.

### "Windows protected your PC" / SmartScreen

The build is **not code-signed** (signing certificates cost money and this is a
free project), so Windows SmartScreen may show a blue *"Windows protected your
PC"* dialog on first launch. That is expected for unsigned apps. To run it:

1. Click **More info**.
2. Click **Run anyway**.

If your antivirus quarantines a freshly downloaded exe, that's also a common
false positive for unsigned/new binaries. You can always build from source
(see below) if you'd rather compile it yourself.

### Verify the download (optional)

Every release publishes `SHA256SUMS.txt` alongside the zip. To confirm the zip
you downloaded is the one we built, in PowerShell:

```powershell
Get-FileHash .\RawViewer-1.0.0-win64.zip -Algorithm SHA256
```

Compare the printed hash to the matching line in `SHA256SUMS.txt`.

## Supported formats

RAW: CR2, CR3, NEF, ARW, DNG, RAF, ORF, RW2, PEF, SRW, 3FR, ERF, KDC, MRW,
X3F, IIQ, RWL, SR2, SRF, NRW, CRW, MEF, MOS, MDC, PXN, BAY, FFF, GPR, BRAW and
more (everything LibRaw reads). Images: JPG, PNG, TIFF, WebP, BMP.

## Run from source

Requires [uv](https://docs.astral.sh/uv/) (or any Python ≥ 3.12).

```powershell
uv sync --all-groups
uv run rawviewer [path-to-folder]      # or: uv run python main.py [folder]
uv run pytest -q                       # test suite (uses testdata/raws if present)
```

## Build the standalone Windows app

```powershell
uv run pyinstaller RawViewer.spec
# output: dist\RawViewer\RawViewer.exe  (+ supporting files in dist\RawViewer\)
```

The build is a self-contained folder (Qt, LibRaw and Pillow binaries included);
copy `dist\RawViewer\` anywhere and run `RawViewer.exe`. No Python install is
required on the target machine.

## Keyboard shortcuts

`F1` / `?` opens the in-app reference. Summary: arrows/`A`/`D` navigate,
`Enter` toggles Grid ⇄ Loupe, `G`/`Tab`/`Esc` back to grid, `Z` fit/1:1,
`+`/`−` zoom, `F` fullscreen, `1`–`5`/`0` rating, `P`/`X`/`U` flags,
`R` full render, `H` HUD, `B` histogram, `C` clipping warnings,
`E` adjustments panel, `Y` preview source, `Ctrl+S` export,
`Ctrl+Shift+S` export all visible, `Ctrl+O` open folder, `Ctrl+Q` quit.

## License

RawViewer itself is released under the [MIT License](LICENSE).

Third-party components retain their own licenses: Qt/PySide6 and LibRaw
(LGPL/CDDL), rawpy and Pillow (MIT-style), NumPy (BSD-3-Clause) and ExifRead
(BSD-3-Clause). See [`THIRD_PARTY_LICENSES.md`](THIRD_PARTY_LICENSES.md) for the
full component list, license links and LGPL compliance notes for the bundled
Windows distribution.
