[Tiếng Việt](README.md) · **English** · [简体中文](README.zh-CN.md)

<p align="center"><img src="docs/images/icon.png" width="96" alt="icon"></p>

# Family Tree Builder (Phần mềm tạo lập gia phả)

[![CI](https://github.com/chuancheu/giapha/actions/workflows/ci.yml/badge.svg)](https://github.com/chuancheu/giapha/actions/workflows/ci.yml)
[![License: PolyForm NC](https://img.shields.io/badge/license-PolyForm%20Noncommercial-orange.svg)](LICENSE)

> **DISTRIBUTED COMPLETELY FREE OF CHARGE**: not sold, no fees, no ads.
> If someone charged you for this software, please tell the author.

A desktop app for building family trees. Your data lives on your own computer (**local-first**) and is
**end-to-end encrypted**. **Unlimited editors per tree through one key**; no account, phone number or Zalo needed.
The interface is available in **Vietnamese, English and Chinese**.

![Screenshot](docs/images/screenshot-en.png)

## Features

- **Tree view** with zoom/pan, three modes (whole tree, descendants, ancestors), export to **PNG / vector PDF**.
- **One key per family tree**: anyone holding the key can edit; a separate view-only key is available. AES-256-GCM.
- **Relationship notes on connecting lines**: first wife, second wife, divorced, adopted child, heir...
- **Missing-parent reminders**: an ↑ button on people without parents; confirm "this is the topmost generation".
- **Undo / redo** (Ctrl+Z / Ctrl+Y) for every edit; it syncs like any other edit.
- **Safe key request/grant**: send a (non-secret) request code, get back a grant code encrypted just for your computer; no raw keys over chat. [Details](docs/KEY-SHARING.md)
- **Portrait photos** per person (auto-resized, encrypted together with the data).
- **Optional sync** through a relay server (off by default), or share with `.gpsync` bundles.
- **Merge duplicates**, **data checks** (child born before parent, parent–child loops...), accent-insensitive search.
- SQLite storage; edits made on several computers converge to the same result without losing data.

## Install and run

**Easiest (Windows):** download `giapha-<version>-windows.zip` from [Releases](../../releases), unzip, run `giapha.exe`.

**From source** (Python >= 3.10):

```bash
pip install -e ".[gui]"
python run.py                 # start the app (or: python run.py sample.gpa)
python examples/make_sample.py sample.gpa   # create a 21-person sample tree
```

On Windows use `py -m pip ...` and `py run.py` if `python` is not recognised.
Change the language in *Help → Language* (restart required), or set the environment variable `GIAPHA_LANG=en`.

**Build the .exe yourself:** run `scripts\build_exe.bat` on Windows. Output is in `dist\giapha\`.
Or push a `v0.8.0` tag to GitHub: the `release.yml` workflow builds it and attaches a zip to the Release.

## Sharing a tree

1. **Create a tree**: the app generates a **key**; keep it safe. Without the key you cannot sync with others.
   The `.gpa` file contains the key too, so protect it like the data itself.
2. Safest way to invite a relative: they choose **Request a key to join…** and send you the request code; you choose *Tree → Grant a key to someone…* and send back the grant code ([details](docs/KEY-SHARING.md)). Or view the keys under *Tree → Key…* and send them yourself.
3. Others choose **Join with a key**, then exchange data with **`.gpsync` bundles** (File → Export / Import sync bundle)
   by email, USB or chat, or turn on **Sync** through a server ([server guide](docs/SERVER.md)).

## Tests

```bash
pip install -e ".[dev]"
python -m pytest -q          # ~243 tests; the GUI runs offscreen (QT_QPA_PLATFORM=offscreen)
```

## Documentation

- [Architecture and design decisions](docs/ARCHITECTURE.md) (Vietnamese) · [Relay server](docs/SERVER.md) · [Translating](docs/TRANSLATING.md)
- [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

## Not done yet

Duplicate-tree suggestion screen (needs a server-side index), multiple photos per
person, GEDCOM/Excel import/export. Automatically tested on Linux; Windows/macOS run in CI but have not been fully
tested by hand.

## Author

**Phan Huỳnh Long** · TikTok / YouTube / Telegram: **kudenkudo** · Facebook: **chuancheu**

Licensed under [PolyForm Noncommercial 1.0.0](LICENSE): **free to use, copy, modify and share for noncommercial purposes** (family, clan, personal, research, schools, charities). **You may not sell it, charge for it or use it commercially** without the author's permission. Keep the `LICENSE` file when redistributing. This is source-available, not OSI "open source".
