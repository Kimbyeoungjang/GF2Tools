# Third-party software notices

This file summarizes the principal third-party software used by GFL2 Tools 2.0. It is an engineering checklist, not legal advice. Always review the exact license texts for the versions you distribute.

## Distribution model

The official GFL2 Tools **source Release ZIP does not bundle** Python, Qt/PySide6, Pillow, or Tesseract binaries. `bootstrap.py` creates a project-local Python environment and installs Python packages, while OCR setup locates or installs Tesseract separately. If a future release bundles those binaries, include the corresponding license texts/notices with that binary distribution and re-check all obligations.

## PySide6-Essentials / Qt for Python / Qt

- Project: Qt for Python / PySide6
- Upstream: https://doc.qt.io/qtforpython-6/
- Licensing: LGPLv3 / GPLv3 / Qt commercial license, depending on the chosen distribution terms and Qt components.
- GFL2 Tools uses `PySide6-Essentials` rather than Qt WebEngine or PySide6-Addons.
- If redistributing Qt/PySide binaries, review the LGPLv3/GPLv3 obligations and the license files shipped with the exact wheel/version.

## Pillow

- Project: Pillow
- Upstream: https://github.com/python-pillow/Pillow
- Current project metadata/license text: MIT-CMU
- License file: https://github.com/python-pillow/Pillow/blob/main/LICENSE

## Python

- Project: CPython
- Upstream: https://www.python.org/
- License: Python Software Foundation License Version 2, with additional notices for incorporated software.
- GFL2 Tools supports Python 3.11~3.13.

## Tesseract OCR

- Project: Tesseract OCR
- Upstream: https://github.com/tesseract-ocr/tesseract
- License: Apache License 2.0
- Korean/English OCR language data may be downloaded separately; review the license/notice files from the exact tessdata source used by the release.

## Pretendard

- Project: Pretendard
- Upstream: https://github.com/orioncactus/pretendard
- Font resource used by this source tree: `PretendardVariable.ttf` (Pretendard Variable font (verify actual font version in its metadata))
- License: SIL Open Font License 1.1 (OFL-1.1)
- The source Release ZIP does not redistribute font files. The build automatically reuses a valid local font or obtains the official v1.3.9 release archive with a pinned SHA-256 (`tools/install_pretendard.py --ensure`). Its variable weight axis replaces redundant Regular/Medium/SemiBold/Bold/ExtraBold static TTF copies. PyInstaller embeds the same resource directory into the Windows executable bundle so tactic-sheet rendering is independent of fonts installed on the user's PC.
- License copy: `licenses/Pretendard-OFL-1.1.txt` in source releases and `THIRD_PARTY_LICENSES/Pretendard-OFL-1.1.txt` in executable releases.

## Python packaging tools

The project-local runtime may use `pip`, `setuptools`, and `wheel` while preparing dependencies. They are not included in the GF2 Tools source Release ZIP as project code. Their own licenses apply to copies installed into the local runtime.

## Game data and images

Game names, characters, artwork, images, text, and original game data are not third-party software dependencies. Rights remain with their respective owners. GF2 Tools' program-data packages should only redistribute assets/data when the distributor has the necessary rights or permission. This project notice does not grant any license to game content.

## OR-Tools (optional exact allocation)

- Project: Google OR-Tools, https://github.com/google/or-tools
- License: Apache License 2.0.
- CP-SAT is optional in source installations. The installer tries once per release; absence does not disable existing allocation.
- The executable build installs the optimization extra and must preserve the actual OR-Tools wheel license and notices.

## GF2 Account Import 1.6.0

- Companion project: GFL2 Packet CSV Exporter, CSV-only `gf2_account_import` distribution.
- Vendored Python source and its reference CSV resources from the supplied 1.6.0 Wheel; no capture executable, driver, or personal account backup is bundled.
- License: `licenses/GF2_ACCOUNT_IMPORT_LICENSE.txt`.

Binary builds collect installed distribution license files where available, including optimizer transitive dependencies, and the vendored CSV importer license. This is not a certification of all wheel, Qt, OCR engine, or game-content redistribution obligations; verify the exact built binary and corresponding source before release.
