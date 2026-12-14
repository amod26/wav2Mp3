# wav2Mp3 🚀

**A native Mac app that converts WAV files to MP3**: drop in a folder or some files, click Convert, and see how much space you saved.

[![Python](https://img.shields.io/badge/Python-3.9%2B-blue.svg)](https://www.python.org/)
[![macOS](https://img.shields.io/badge/macOS-12%2B-lightgrey.svg)](#-build-the-app)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

📖 Full guide: see the [wiki](../../wiki).

![The WAV to MP3 window](docs/images/main-window.png)

## ✨ Features

- 🖱️ **Native Mac window** with light and dark mode: drag and drop a folder or WAV files, or use **Choose Folder…** / **Choose Files…**
- ⌨️ **Keyboard shortcuts**: ⌘O folder, ⇧⌘O files, ↩ Convert
- 📦 **Nothing to install** for people you share the built app with: ffmpeg is inside it
- 🔥 **Parallel**: one file per CPU core at a time
- 📁 **Keeps your folder structure**: `Music/Sub/song.wav` → `Music/Sub/song.mp3`
- 🗑️ **Optional delete** of the original WAVs, off by default and confirmed before it starts
- 🔒 **Safe**: a failed conversion keeps its WAV and never leaves a half-written MP3; WAVs belonging to apps, Logic or GarageBand projects, and Final Cut Pro or iMovie libraries are never touched
- 📊 **Summary**: files converted, skipped and failed, time, and WAV vs MP3 size

## 🖥️ Use the app

1. Open **WAV to MP3**.
2. Drop a folder or WAV files onto the window, or use **Choose Folder…** / **Choose Files…**.
3. Tick **Delete WAVs after converting** if you want the originals removed.
4. Click **Convert** (or press Return).

![The delete confirmation](docs/images/delete-confirmation.png)

```
Found 247 WAV files. Using 8 workers…
Done: song1.wav → song1.mp3 (1.2s)

★ SUMMARY
✅ 245/247 files converted   ⚠️ 2 failed
⏱️  Total time: 45.2s (0.18s/file avg)
♪ Original WAVs: 1245.3 MB → New MP3s: 140.6 MB (89% smaller)
▼ Freed 1104.7 MB (WAVs deleted)
```

To stop early, close the window or press ⌘Q and confirm. Files not yet started are left alone.

## ▶️ Run it without building

Double-click **`Open WAV to MP3.command`**. The first time, it installs Python from python.org if the Mac has none, and sets up the window toolkit (PyObjC) and a standalone ffmpeg in a private folder. After that it opens straight away.

## 🔨 Build the app

Once, on a Mac with Python 3.9 or newer:

```bash
python3 wav2mp3_app.py --build
```

This puts the build tools in a private `.build-env` folder, bundles a standalone ffmpeg, and creates in `dist/`:

- `WAV to MP3.app`: drag it into Applications
- `WAV to MP3.zip`: send this to other people

### Sharing notes

- The app runs on the same kind of Mac it was built on (Apple Silicon or Intel). Built on Apple Silicon, it needs macOS 12 Monterey or newer, because the bundled ffmpeg does.
- It isn't signed with an Apple Developer ID, so the first time it's opened macOS says it can't verify it. Click **Done**, then **System Settings → Privacy & Security → Open Anyway**. Only needed once.

## ⚙️ Settings

At the top of `wav2mp3_app.py`:

| Setting            | Default                         | Description                                  |
| ------------------ | ------------------------------- | -------------------------------------------- |
| `BITRATE`          | `192k`                          | MP3 quality (128k, 256k, 320k)               |
| `MAX_WORKERS`      | number of CPU cores             | Files converted at once                      |
| `PACKAGE_SUFFIXES` | `.app`, `.logicx`, `.band`, `.fcpbundle`, `.imovielibrary` | Packages whose WAVs are never touched |

## 🧪 Tests

```bash
python3 test_convert.py
```

They use a fake ffmpeg, so no audio files or ffmpeg install are needed.

## 🔍 Troubleshooting

| Problem | Fix |
| ------- | --- |
| "Apple could not verify…" on first open | **System Settings → Privacy & Security → Open Anyway** |
| "The window needs PyObjC" | Open it with `Open WAV to MP3.command`, or run `python3 -m pip install pyobjc-framework-Cocoa` |
| "ffmpeg not found" | Only when running `wav2mp3_app.py` by hand: `brew install ffmpeg`. The built app and the launcher bring their own. |
| "No WAV files found" | Check the folder. Subfolders are included; hidden `._` files and WAVs belonging to apps, Logic/GarageBand projects and Final Cut/iMovie libraries are skipped on purpose. |
| A file shows `ERROR` (in red) | The file isn't valid audio. Its WAV is kept. |
| A WAV was skipped | Its MP3 already exists and delete is off. With delete on, the MP3 is re-made first. |

## 💾 License

MIT License - see LICENSE © 2026
