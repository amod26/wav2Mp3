#!/usr/bin/env python3
"""WAV to MP3 — a small macOS app.

Pick a folder, and every .wav inside it (including subfolders) is converted
to MP3. When it finishes, the window shows the stats.

BUILD THE APP (once, on your Mac):
    python3 wav2mp3_app.py --build

That creates "WAV to MP3.app" (and a .zip of it for sharing) in a "dist"
folder next to this file. ffmpeg is packed inside the app, so people who
use it don't need to install anything.
"""

import os
import sys
import queue
import shutil
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

try:
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox
    from tkinter.scrolledtext import ScrolledText
except ImportError:                                   # checked in build_app()
    tk = None

# ---------------------------------------------------------------- settings ---
APP_NAME = "WAV to MP3"
BITRATE = "192k"
MAX_WORKERS = min(8, os.cpu_count() or 4)
# Files whose names contain any of these (lowercase) words are skipped.
# Example: SKIP_PATTERNS = ["test", "draft"]
SKIP_PATTERNS = []

# Set when the window closes: files not yet started are left alone.
STOP = threading.Event()


# ------------------------------------------------------------ conversion -----
def find_ffmpeg():
    """Find ffmpeg. Apps opened from Finder don't see Homebrew's PATH,
    so the usual install locations are checked as well."""
    candidates = []
    bundled = getattr(sys, "_MEIPASS", None)          # ffmpeg packed inside the .app
    if bundled:
        candidates.append(Path(bundled) / "ffmpeg")
    candidates.append(Path(__file__).resolve().parent / "ffmpeg")
    on_path = shutil.which("ffmpeg")
    if on_path:
        candidates.append(Path(on_path))
    candidates += [
        Path("/opt/homebrew/bin/ffmpeg"),             # Homebrew, Apple Silicon
        Path("/usr/local/bin/ffmpeg"),                # Homebrew, Intel
        Path("/opt/local/bin/ffmpeg"),                # MacPorts
    ]
    for c in candidates:
        if c.is_file() and os.access(c, os.X_OK):
            return str(c)
    return None


def get_folder_size_mb(path):
    total = 0
    for dirpath, _dirnames, filenames in os.walk(path):
        for f in filenames:
            try:
                total += os.path.getsize(os.path.join(dirpath, f))
            except OSError:
                pass                                   # broken link, vanished file
    return total / (1024 * 1024)


def find_wav_files(root):
    """All .wav/.WAV files, ignoring the hidden '._' files macOS
    leaves on USB drives (they aren't real audio)."""
    return sorted(
        p for p in Path(root).rglob("*")
        if p.suffix.lower() == ".wav"
        and not p.name.startswith("._")
        and p.is_file()
    )


def convert_single_wav(wav_path, ffmpeg, delete_original):
    """Returns (status, message); status is 'done', 'skipped' or 'error'."""
    if STOP.is_set():
        return "skipped", f"Cancelled: {wav_path.name}"
    name_lower = wav_path.name.lower()
    if any(pat.lower() in name_lower for pat in SKIP_PATTERNS):
        return "skipped", f"Skipping: {wav_path.name}"

    mp3_path = wav_path.with_suffix(".mp3")
    if mp3_path.exists():
        return "skipped", f"Skipping (MP3 exists): {wav_path.name}"

    # Write to a temporary name first, so a failed or interrupted
    # conversion never leaves a half-finished .mp3 behind.
    tmp_path = mp3_path.with_name(mp3_path.name + ".part")
    cmd = [
        ffmpeg, "-hide_banner", "-loglevel", "error",
        "-i", str(wav_path),
        "-codec:a", "libmp3lame", "-b:a", BITRATE,
        "-f", "mp3", "-y", str(tmp_path),
    ]
    start = time.perf_counter()
    try:
        subprocess.run(cmd, check=True, capture_output=True,
                       stdin=subprocess.DEVNULL, text=True)
        tmp_path.replace(mp3_path)
        if delete_original:
            wav_path.unlink()
    except subprocess.CalledProcessError as e:
        tmp_path.unlink(missing_ok=True)
        detail = (e.stderr or "").strip().splitlines()
        return "error", f"ERROR {wav_path.name}: {detail[-1] if detail else e}"
    except Exception as e:
        tmp_path.unlink(missing_ok=True)
        return "error", f"ERROR {wav_path.name}: {e}"

    elapsed = time.perf_counter() - start
    return "done", f"Done: {wav_path.name} → {mp3_path.name} ({elapsed:.1f}s)"


def run_conversion(root_folder, ffmpeg, delete_original, post):
    """Does the work in a background thread. `post(kind, data)` sends
    updates to the window."""
    start_total = time.perf_counter()
    initial_mb = get_folder_size_mb(root_folder)
    post("log", f"📁 Initial folder size: {initial_mb:.1f} MB")

    wav_files = find_wav_files(root_folder)
    if not wav_files:
        post("finished", ["❌ No WAV files found in this folder."])
        return

    post("start", len(wav_files))
    post("log", f"Found {len(wav_files)} WAV files. Using {MAX_WORKERS} workers…")

    results = []
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = [pool.submit(convert_single_wav, f, ffmpeg, delete_original)
                   for f in wav_files]
        for fut in as_completed(futures):
            status, msg = fut.result()
            results.append((status, msg))
            post("progress", msg)

    total_time = time.perf_counter() - start_total
    final_mb = get_folder_size_mb(root_folder)
    change_mb = initial_mb - final_mb
    done = sum(1 for s, _ in results if s == "done")
    skipped = sum(1 for s, _ in results if s == "skipped")
    errors = sum(1 for s, _ in results if s == "error")

    summary = [
        "",
        "🚀 SUMMARY",
        f"✅ {done}/{len(wav_files)} files converted"
        + (f"   ⏭️ {skipped} skipped" if skipped else "")
        + (f"   ⚠️ {errors} failed" if errors else ""),
        f"⏱️  Total time: {total_time:.1f}s ({total_time / len(wav_files):.2f}s/file avg)",
        f"💾 Before: {initial_mb:.1f} MB → After: {final_mb:.1f} MB",
    ]
    if change_mb > 0 and initial_mb > 0:
        summary.append(f"📉 Saved: {change_mb:.1f} MB ({change_mb / initial_mb * 100:.1f}% smaller!)")
    elif not delete_original:
        summary.append(f"📈 Added {-change_mb:.1f} MB of MP3s (original WAVs kept)")
    post("finished", summary)


# ------------------------------------------------------------------ window ---
class App:
    def __init__(self, root):
        self.root = root
        self.queue = queue.Queue()
        self.folder = tk.StringVar()
        self.delete_var = tk.BooleanVar(value=True)
        self.status = tk.StringVar(value="Choose a folder to begin.")
        self.total = 0
        self.count = 0

        root.title("WAV to MP3")
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.createcommand("tk::mac::Quit", self.close)   # Cmd-Q skips WM_DELETE_WINDOW
        root.geometry("680x520")
        root.minsize(520, 400)

        frame = ttk.Frame(root, padding=16)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(5, weight=1)

        ttk.Label(frame, text="Folder to convert:").grid(row=0, column=0, sticky="w")
        row = ttk.Frame(frame)
        row.grid(row=1, column=0, sticky="ew", pady=(4, 10))
        row.columnconfigure(0, weight=1)
        ttk.Entry(row, textvariable=self.folder, state="readonly").grid(row=0, column=0, sticky="ew")
        self.choose_btn = ttk.Button(row, text="Choose Folder…", command=self.choose_folder)
        self.choose_btn.grid(row=0, column=1, padx=(8, 0))

        opts = ttk.Frame(frame)
        opts.grid(row=2, column=0, sticky="ew")
        self.delete_chk = ttk.Checkbutton(opts, text="Delete original WAV files after converting",
                                          variable=self.delete_var)
        self.delete_chk.pack(side="left")
        self.convert_btn = ttk.Button(opts, text="Convert", command=self.start)
        self.convert_btn.pack(side="right")

        self.progress = ttk.Progressbar(frame, mode="determinate")
        self.progress.grid(row=3, column=0, sticky="ew", pady=(12, 4))
        ttk.Label(frame, textvariable=self.status).grid(row=4, column=0, sticky="w")

        self.output = ScrolledText(frame, height=14, wrap="word",
                                   font=("Menlo", 12), state="disabled")
        self.output.grid(row=5, column=0, sticky="nsew", pady=(8, 0))

    # -- helpers
    def write(self, text):
        self.output.configure(state="normal")
        self.output.insert("end", text + "\n")
        self.output.see("end")
        self.output.configure(state="disabled")

    def close(self):
        # Files already converting finish safely (.part + rename); the rest are skipped.
        STOP.set()
        self.root.destroy()

    def set_busy(self, busy):
        state = "disabled" if busy else "normal"
        self.choose_btn.configure(state=state)
        self.convert_btn.configure(state=state)
        self.delete_chk.configure(state=state)

    # -- actions
    def choose_folder(self):
        start_dir = "/Volumes" if os.path.isdir("/Volumes") else str(Path.home())
        path = filedialog.askdirectory(title="Choose a folder of WAV files",
                                       initialdir=self.folder.get() or start_dir)
        if path:
            self.folder.set(path)
            self.status.set("Ready. Click Convert.")

    def start(self):
        folder = self.folder.get()
        if not folder or not os.path.isdir(folder):
            messagebox.showwarning("No folder", "Please choose a folder first.")
            return

        ffmpeg = find_ffmpeg()
        if not ffmpeg:
            messagebox.showerror(
                "ffmpeg not found",
                "This app needs ffmpeg to convert audio.\n\n"
                "Install it with Homebrew:\n    brew install ffmpeg\n\n"
                "then open the app again.")
            return

        delete = self.delete_var.get()     # read once: Tk variables aren't thread-safe
        if delete and not messagebox.askyesno(
                "Delete originals?",
                "Each WAV file will be permanently deleted after its MP3 is "
                "created. This can't be undone.\n\nContinue?",
                icon="warning"):
            return

        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.configure(state="disabled")
        self.progress["value"] = 0
        self.total = self.count = 0
        self.status.set("Scanning folder…")
        self.set_busy(True)

        def post(kind, data):
            self.queue.put((kind, data))

        def worker():
            try:
                run_conversion(folder, ffmpeg, delete, post)
            except Exception as e:
                post("finished", [f"❌ Something went wrong: {e}"])

        threading.Thread(target=worker, daemon=True).start()
        self.root.after(100, self.poll)

    def poll(self):
        """Apply updates from the background thread (Tk isn't thread-safe)."""
        try:
            while True:
                kind, data = self.queue.get_nowait()
                if kind == "log":
                    self.write(data)
                elif kind == "start":
                    self.total = data
                    self.progress["maximum"] = data
                    self.status.set(f"Converting 0 of {data}…")
                elif kind == "progress":
                    self.count += 1
                    self.progress["value"] = self.count
                    self.status.set(f"Converting {self.count} of {self.total}…")
                    self.write(data)
                elif kind == "finished":
                    for line in data:
                        self.write(line)
                    self.status.set("Finished.")
                    self.set_busy(False)
                    return
        except queue.Empty:
            pass
        self.root.after(100, self.poll)


# ------------------------------------------------------------------- build ---
def build_app():
    """Turn this script into a standalone .app with ffmpeg inside it."""
    if sys.platform != "darwin":
        sys.exit("The app has to be built on a Mac.")
    if tk is None:
        sys.exit("This Python has no Tkinter. If you use Homebrew Python, run:\n"
                 "    brew install python-tk\nthen try again.")

    here = Path(__file__).resolve().parent
    env, work, dist = here / ".build-env", here / "build", here / "dist"

    def run(cmd):
        print("→", " ".join(str(c) for c in cmd[:4]), "…", flush=True)
        subprocess.run([str(c) for c in cmd], check=True)

    # 1. Private environment with the build tools (nothing installed system-wide).
    run([sys.executable, "-m", "venv", env])
    py = env / "bin" / "python"
    run([py, "-m", "pip", "install", "--quiet", "--upgrade",
         "pip", "pyinstaller", "imageio-ffmpeg"])

    # 2. A self-contained ffmpeg for this Mac (only uses macOS's own libraries).
    src = subprocess.check_output([str(py), "-c", (
        "import imageio_ffmpeg, pathlib\n"
        "b = pathlib.Path(imageio_ffmpeg.__file__).parent / 'binaries'\n"
        "print(next((p for p in b.glob('ffmpeg-*') if p.is_file()), ''))")],
        text=True).strip()
    if not src:
        sys.exit("Couldn't get a standalone ffmpeg for this Mac. "
                 "Check your internet connection and try again.")
    work.mkdir(exist_ok=True)
    ffmpeg = work / "ffmpeg"
    shutil.copy2(src, ffmpeg)
    ffmpeg.chmod(0o755)

    # 3. Package Python, the window and ffmpeg into one .app.
    run([py, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed",
         "--name", APP_NAME, "--osx-bundle-identifier", "com.local.wav2mp3",
         "--add-binary", f"{ffmpeg}:.",
         "--distpath", dist, "--workpath", work, "--specpath", work,
         Path(__file__).resolve()])

    # 4. Zip it for sharing (ditto keeps the app intact).
    app = dist / f"{APP_NAME}.app"
    zipped = dist / f"{APP_NAME}.zip"
    zipped.unlink(missing_ok=True)
    run(["ditto", "-c", "-k", "--keepParent", app, zipped])

    print(f"\n✅ Done!\n   App:            {app}\n   Zip to share:   {zipped}")
    subprocess.run(["open", "-R", str(app)])          # show it in Finder


def main():
    if "--build" in sys.argv:
        build_app()
        return
    if tk is None:
        sys.exit("This Python has no Tkinter (brew install python-tk).")
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
