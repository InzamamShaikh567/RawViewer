# RawViewer 1.0.0

First public release — an original, fully offline RAW photo culling viewer for
Windows. **No activation, no trial timer, no accounts, no network code.**

## Downloads

- `RawViewer-1.0.0-win64.zip` (~57 MB) — self-contained Windows x64 build.
  Extract it and run `RawViewer.exe` from inside the folder. Python is **not**
  required. Keep the whole folder (the `_internal\` subfolder holds Qt/LibRaw).
- `SHA256SUMS.txt` — checksum for verifying the downloaded zip.

## Highlights

- **Grid + Loupe** with bottom filmstrip, folder drag-and-drop, and remembered
  last folder, window geometry, filter and sort.
- **Culling**: `1`–`5` stars, `0` clear, `P` pick, `X` reject, `U` unflag —
  saved instantly to a portable `.rawviewer.json` sidecar next to your photos.
- **Filters & sort**: All photos, All RAW (sensor RAW + TIFF), star
  thresholds, picked/rejected/unflagged; sort by name, date, size or rating.
- **Loupe**: fit / actual-pixel zoom (`Z`, double-click, wheel at cursor),
  drag-pan, camera HUD, `H` to hide. Zoom/pan and slider settings are
  remembered per photo for the session, and adjusted previews are cached so
  revisiting a photo is instant.
- **RAW analysis**: real sensor-RAW histogram (`B`) and over/under-exposure
  clipping warnings (`C`) with clipped-pixel percentages.
- **Adjustments** (`E`): exposure, highlights, temperature, tint, shadows —
  applied live and to single-file export, with per-photo session memory.
- **Preview source** (`Y`): RAW render ⇄ embedded JPEG preview. Files
  without an embedded preview fall back to the half-size render; toggling
  source while a full render is shown leaves full-render mode so the switch
  is visible.
- **Full render on demand** (`R`): upgrade the current preview to a
  full-resolution LibRaw render (remembered per photo for the session).
- **Export JPG** (`Ctrl+S` / `Ctrl+Shift+S`): quality, max long edge, suffix,
  overwrite/auto-rename, cancellable batch progress.
- **Fixed**: opening a DNG in a folder with cached thumbnails (especially with
  the embedded preview source) could freeze the window with a white screen.
  Concurrent Qt image-reader calls from worker threads are now serialized to
  avoid a GIL/Qt mutex deadlock.

## Supported formats

RAW: CR2, CR3, NEF, ARW, DNG, RAF, ORF, RW2, PEF, SRW, 3FR, ERF, KDC, MRW,
X3F, IIQ, RWL, SR2, SRF, NRW, CRW, MEF, MOS, MDC, PXN, BAY, FFF, GPR, BRAW and
more (everything LibRaw reads). Images: JPG, PNG, TIFF, WebP, BMP.

## ⚠️ Note for Windows users (SmartScreen)

The binary is **not code-signed**, so SmartScreen may show *"Windows protected
your PC"* on first run. Click **More info → Run anyway**. This is normal for
unsigned/free apps. See the README for details and how to build from source.

## Verify your download

A `SHA256SUMS.txt` is attached to this release.

```powershell
Get-FileHash .\RawViewer-1.0.0-win64.zip -Algorithm SHA256
```

Expected (`SHA256SUMS.txt`):

```
831f0ce3c7737dd4e321999e07c124d5d192bd303977bae0b23a70afdec7365e  RawViewer-1.0.0-win64.zip
```

## Requirements

- Windows 10 / 11, x64
- No Python, no installer, no admin rights needed

## License

RawViewer is released under the MIT License. Bundled third-party components
keep their own licenses: LibRaw (LGPLv2.1/CDDL), Qt/PySide6 (LGPL-3.0),
rawpy and Pillow (MIT-style), NumPy and ExifRead (BSD-3-Clause). `LICENSE` and
`THIRD_PARTY_LICENSES.md` are included in the zip and in the repository.
