# wav2Mp3 🚀

**A one-click Mac app that converts every WAV in a folder to MP3**, multi-threaded, keeping your folder structure and showing how much space you saved.

[![Python](https://img.shields.io/badge/Python-3.8%2B-blue.svg)](https://www.python.org/)
[![macOS](https://img.shields.io/badge/macOS-app-lightgrey.svg)](#-build-the-app)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

📖 Full guide: see the [wiki](../../wiki).

## ✨ Features

- 🖱️ **Mac app**: choose a folder, click **Convert**, read the stats. No Terminal.
- 📦 **Nothing to install** for people you share it with: ffmpeg is built into the app.
- 🔥 **Multi-threaded**: up to 8 files at once
- 📁 **Preserves folder structure**: `Music/Sub/song.wav` → `Music/Sub/song.mp3`
- ⚡ **192 kbps MP3** output
- 🗑️ **Optional delete** of the original WAVs (asks to confirm first)
- 📊 **Progress bar and summary**: files converted, skipped and failed, time, before/after size
- 🔒 **Safe**: a failed conversion keeps its WAV and never leaves a half-written MP3

## 🖥️ Use the app

1. Open **WAV to MP3**.
2. Click **Choose Folder…** and pick the folder (USB drives are under `/Volumes`).
3. Tick or untick **Delete original WAV files after converting**.
4. Click **Convert**.

```
📁 Initial folder size: 1245.3 MB
Found 247 WAV files. Using 8 workers…
Done: song1.wav → song1.mp3 (1.2s)

🚀 SUMMARY
✅ 245/247 files converted   ⚠️ 2 failed
⏱️  Total time: 45.2s (0.18s/file avg)
💾 Before: 1245.3 MB → After: 623.1 MB
📉 Saved: 622.2 MB (50.0% smaller!)
```

## 🔨 Build the app

Once, on a Mac with Python 3:

```bash
python3 wav2mp3_app.py --build
```

This downloads the build tools into a private `.build-env` folder, bundles a standalone ffmpeg, and puts these in `dist/`:

- `WAV to MP3.app`: drag it into Applications
- `WAV to MP3.zip`: send this to other people

If it says Tkinter is missing (Homebrew Python): `brew install python-tk`.

### Sharing notes

- The app runs on the same kind of Mac it was built on (Apple Silicon or Intel).
- It isn't signed with an Apple Developer ID, so the first time it's opened macOS says it can't verify it. Click **Done**, then **System Settings → Privacy & Security → Open Anyway**. Only needed once.

## ▶️ Run without building

```bash
brew install ffmpeg
python3 wav2mp3_app.py
```

## ⚙️ Settings

At the top of `wav2mp3_app.py`:

| Setting         | Default         | Description                                        |
| --------------- | --------------- | -------------------------------------------------- |
| `BITRATE`       | `192k`          | MP3 quality (128k, 256k, 320k)                     |
| `MAX_WORKERS`   | min(8, CPUs)    | Files converted at once                            |
| `SKIP_PATTERNS` | `[]`            | Skip files whose names contain these words, e.g. `["prefinal", "backup"]` |

## 🧪 Tests

```bash
python3 -m unittest test_wav2mp3
```

## 🔍 Troubleshooting

| Problem | Fix |
| ------- | --- |
| "ffmpeg not found" | Only when running the script directly: `brew install ffmpeg`. The built app has its own. |
| "No WAV files found" | Check the folder. Subfolders are scanned; hidden `._` files from USB drives are ignored on purpose. |
| A file shows `ERROR` | The file isn't valid audio. Its WAV is kept; the error says why. |
| A WAV is skipped | An MP3 with the same name already exists, or the name matches `SKIP_PATTERNS`. |

## 💾 License

MIT License - see LICENSE © 2026
