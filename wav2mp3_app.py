#!/usr/bin/env python3
"""WAV to MP3 — a small macOS app.

Pick (or drop) a folder or some WAV files, click Convert, and every .wav is
converted to MP3. When it finishes, the window shows the stats.

RUN IT: double-click "Open WAV to MP3.command" (sets everything up the first time).

BUILD THE APP (once, on your Mac):
    python3 wav2mp3_app.py --build

That creates "WAV to MP3.app" (and a .zip of it for sharing) in a "dist"
folder next to this file. ffmpeg is packed inside the app, so people who
use it don't need to install anything.
"""

import os
import sys
import shutil
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

try:                                                  # macOS's own window toolkit (PyObjC)
    import objc
    import AppKit
    import Foundation
    from PyObjCTools import AppHelper
except ImportError:                                   # not needed for --build or the tests
    AppKit = None

# ---------------------------------------------------------------- settings ---
APP_NAME = "WAV to MP3"
BITRATE = "192k"
MAX_WORKERS = os.cpu_count() or 4
# Folders macOS shows as single files (apps, music projects). WAVs inside
# them belong to that app or project, so they are never touched.
PACKAGE_SUFFIXES = (".app", ".logicx", ".band", ".fcpbundle", ".imovielibrary")
STOP = threading.Event()                              # set when the window closes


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
    try:                                              # installed by "Open WAV to MP3.command"
        import imageio_ffmpeg
        candidates.append(Path(imageio_ffmpeg.get_ffmpeg_exe()))
    except Exception:
        pass
    for c in candidates:
        if c.is_file() and os.access(c, os.X_OK):
            return str(c)
    return None


def find_wav_files(root):
    """All .wav/.WAV files, ignoring the hidden '._' files macOS
    leaves on USB drives (they aren't real audio), anything inside an
    app or project package, and the subfolders of a Logic project saved
    as a folder (Song/Song.logicx next to Song/Audio Files)."""
    # The dropped folder itself may be a package, sit inside one, or sit inside
    # a folder-saved Logic project (a parent folder that holds a .logicx).
    root = Path(root).resolve()
    if (any(part.endswith(PACKAGE_SUFFIXES) for part in root.parts)
            or any(next(q.glob("*.logicx"), None) for q in root.parents)):
        return []
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        if any(d.endswith(".logicx") for d in dirnames):
            dirnames[:] = []
        else:
            dirnames[:] = [d for d in dirnames if not d.endswith(PACKAGE_SUFFIXES)]
        found += [Path(dirpath, f) for f in filenames
                  if f.lower().endswith(".wav") and not f.startswith("._")]
    return sorted(found)


def convert_single_wav(wav_path, ffmpeg, delete_original):
    """Returns (status, message, (wav_bytes, mp3_bytes)); status is 'done',
    'skipped' or 'error'. Sizes are 0 unless the file was converted."""
    if STOP.is_set():
        return "skipped", f"Stopped: {wav_path.name}", (0, 0)

    mp3_path = wav_path.with_suffix(".mp3")
    # With "delete" on, re-make the MP3 rather than trust an old one, so the
    # WAV is only ever deleted next to an MP3 this run has just written.
    if mp3_path.exists() and not delete_original:
        return "skipped", f"Skipping (MP3 exists): {wav_path.name}", (0, 0)

    # Write to a temporary name first, so a failed or interrupted
    # conversion never leaves a half-finished .mp3 behind.
    tmp_path = mp3_path.with_name(mp3_path.name + ".part")
    cmd = [
        "nice", "-n", "10",                           # keeps the window responsive
        ffmpeg, "-hide_banner", "-loglevel", "error",
        "-i", str(wav_path),
        "-codec:a", "libmp3lame", "-b:a", BITRATE,
        "-f", "mp3", "-y", str(tmp_path),
    ]
    start = time.perf_counter()
    try:
        wav_bytes = wav_path.stat().st_size
        subprocess.run(cmd, check=True, capture_output=True,
                       stdin=subprocess.DEVNULL, text=True)
        tmp_path.replace(mp3_path)
        sizes = (wav_bytes, mp3_path.stat().st_size)
        if delete_original:
            wav_path.unlink()
    except subprocess.CalledProcessError as e:
        tmp_path.unlink(missing_ok=True)
        detail = (e.stderr or "").strip().splitlines()
        return "error", f"ERROR {wav_path.name}: {detail[-1] if detail else e}", (0, 0)
    except Exception as e:
        tmp_path.unlink(missing_ok=True)
        return "error", f"ERROR {wav_path.name}: {e}", (0, 0)

    elapsed = time.perf_counter() - start
    return "done", f"Done: {wav_path.name} → {mp3_path.name} ({elapsed:.1f}s)", sizes


def run_conversion(target, ffmpeg, delete_original, post):
    """Does the work in a background thread. `target` is a folder, or a list
    of WAV files the user picked. `post(kind, data)` sends updates to the window."""
    start_total = time.perf_counter()
    wav_files = sorted(target) if isinstance(target, list) else find_wav_files(target)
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
            status, msg, sizes = fut.result()
            results.append((status, sizes))
            post("progress", msg)

    total_time = time.perf_counter() - start_total
    wav_mb = sum(w for _, (w, _m) in results) / (1024 * 1024)
    mp3_mb = sum(m for _, (_w, m) in results) / (1024 * 1024)
    done = sum(1 for s, _ in results if s == "done")
    skipped = sum(1 for s, _ in results if s == "skipped")
    errors = sum(1 for s, _ in results if s == "error")

    summary = [
        "",
        "★ SUMMARY",
        f"✅ {done}/{len(wav_files)} files converted"
        + (f"   ⏭️ {skipped} skipped" if skipped else "")
        + (f"   ⚠️ {errors} failed" if errors else ""),
        f"⏱️  Total time: {total_time:.1f}s ({total_time / len(wav_files):.2f}s/file avg)",
    ]
    if done:
        smaller = (1 - mp3_mb / wav_mb) * 100 if wav_mb else 0
        summary.append(f"♪ Original WAVs: {wav_mb:.1f} MB → New MP3s: {mp3_mb:.1f} MB "
                       f"({smaller:.0f}% smaller)")
        if delete_original:
            summary.append(f"▼ Freed {wav_mb - mp3_mb:.1f} MB (WAVs deleted)")
        else:
            summary.append(f"▲ Added {mp3_mb:.1f} MB of MP3s (original WAVs kept)")
    post("finished", summary)


# ------------------------------------------------------------------ window ---
def run_ui():
    """The window, built with macOS's own toolkit (AppKit via PyObjC): native
    controls, light/dark mode and drag-and-drop, and no lag."""
    A = AppKit
    W, H, M = 660, 440, 20
    BOTTOM = A.NSViewMaxYMargin                       # stays pinned to the bottom edge
    RIGHT = A.NSViewMinXMargin | A.NSViewMaxYMargin   # bottom-right
    FILL = A.NSViewWidthSizable | A.NSViewHeightSizable
    MIDDLE = A.NSViewMinYMargin | A.NSViewMaxYMargin  # keeps its place as the window grows

    def label(text, size, weight=A.NSFontWeightRegular, color=None,
              align=A.NSTextAlignmentCenter):
        f = A.NSTextField.labelWithString_(text)
        f.setFont_(A.NSFont.systemFontOfSize_weight_(size, weight))
        f.setAlignment_(align)
        f.setLineBreakMode_(A.NSLineBreakByTruncatingMiddle)
        if color is not None:
            f.setTextColor_(color)
        return f

    def place(view, parent, x, y, w, h, mask):
        view.setFrame_(((x, y), (w, h)))
        view.setAutoresizingMask_(mask)
        parent.addSubview_(view)
        return view

    def dropped_paths(info):
        urls = info.draggingPasteboard().readObjectsForClasses_options_(
            [Foundation.NSURL], {A.NSPasteboardURLReadingFileURLsOnlyKey: True}) or []
        return [u.path() for u in urls]

    class DropView(A.NSView):
        """The whole window accepts a dropped folder or WAV files."""
        def draggingEntered_(self, info):
            if self.ctl.busy or not dropped_paths(info):
                return A.NSDragOperationNone
            self.ctl.highlight(True)
            return A.NSDragOperationCopy

        def draggingExited_(self, info):
            self.ctl.highlight(False)

        def performDragOperation_(self, info):
            self.ctl.highlight(False)
            return self.ctl.use_paths(dropped_paths(info))

    class Controller(Foundation.NSObject):
        @objc.python_method
        def build(self):
            self.target = None                        # folder (str) or picked WAV files (list)
            self.busy = False
            self.total = self.count = 0
            self.make_menu()

            style = (A.NSWindowStyleMaskTitled | A.NSWindowStyleMaskClosable
                     | A.NSWindowStyleMaskMiniaturizable | A.NSWindowStyleMaskResizable)
            win = A.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
                ((0, 0), (W, H)), style, A.NSBackingStoreBuffered, False)
            win.setReleasedWhenClosed_(False)         # Python keeps the reference
            win.setTitle_(APP_NAME)
            win.setTitlebarAppearsTransparent_(True)
            win.setContentMinSize_((640, 380))
            win.setDelegate_(self)
            root = DropView.alloc().initWithFrame_(((0, 0), (W, H)))
            root.ctl = self
            root.registerForDraggedTypes_([A.NSPasteboardTypeFileURL])
            win.setContentView_(root)
            self.window = win

            # Main area: a drop zone while choosing, the log while converting.
            zone = A.NSBox.alloc().init()
            zone.setBoxType_(A.NSBoxCustom)
            zone.setTitlePosition_(A.NSNoTitle)
            zone.setCornerRadius_(12)
            zone.setBorderWidth_(1.5)
            zone.setContentViewMargins_((0, 0))
            zw, zh = W - 2 * M, H - 110 - M
            self.zone = place(zone, root, M, 110, zw, zh, FILL)
            self.highlight(False)
            inner = zone.contentView()
            icon = A.NSImage.imageWithSystemSymbolName_accessibilityDescription_("waveform", None)
            if icon is not None:                      # SF Symbols: macOS 11 and newer
                iv = A.NSImageView.imageViewWithImage_(icon)
                iv.setSymbolConfiguration_(A.NSImageSymbolConfiguration
                                           .configurationWithPointSize_weight_(44, A.NSFontWeightLight))
                iv.setContentTintColor_(A.NSColor.secondaryLabelColor())
                place(iv, inner, (zw - 64) / 2, 180, 64, 64,
                      MIDDLE | A.NSViewMinXMargin | A.NSViewMaxXMargin)
            self.title = place(label("", 18, A.NSFontWeightSemibold), inner,
                               16, 140, zw - 32, 26, MIDDLE | A.NSViewWidthSizable)
            self.subtitle = place(label("", 13, color=A.NSColor.secondaryLabelColor()), inner,
                                  16, 114, zw - 32, 20, MIDDLE | A.NSViewWidthSizable)
            place(label("⌘O  Choose Folder        ⇧⌘O  Choose Files        ↩  Convert", 12,
                        color=A.NSColor.tertiaryLabelColor()), inner,
                  16, 22, zw - 32, 18, A.NSViewMaxYMargin | A.NSViewWidthSizable)

            self.scroll = place(A.NSTextView.scrollableTextView(), root, M, 110, zw, zh, FILL)
            self.scroll.setHidden_(True)
            self.log = self.scroll.documentView()
            self.log.setEditable_(False)
            self.log.setTextContainerInset_((8, 10))

            bar = A.NSProgressIndicator.alloc().init()
            bar.setStyle_(A.NSProgressIndicatorStyleBar)
            bar.setIndeterminate_(False)
            self.bar = place(bar, root, M, 84, zw, 16, A.NSViewWidthSizable | BOTTOM)
            self.status = place(label("", 12, color=A.NSColor.secondaryLabelColor(),
                                      align=A.NSTextAlignmentLeft),
                                root, M, 62, zw, 18, A.NSViewWidthSizable | BOTTOM)

            button = A.NSButton.buttonWithTitle_target_action_
            self.folder_btn = place(button("Choose Folder…", self, "chooseFolder:"),
                                    root, M, 18, 132, 32, BOTTOM)
            self.files_btn = place(button("Choose Files…", self, "chooseFiles:"),
                                   root, M + 138, 18, 124, 32, BOTTOM)
            self.delete_box = place(A.NSButton.checkboxWithTitle_target_action_(
                "Delete WAVs after converting", None, None),
                root, W - M - 110 - 218, 24, 210, 20, RIGHT)
            self.convert_btn = place(button("Convert", self, "convert:"),
                                     root, W - M - 110, 18, 110, 32, RIGHT)
            self.convert_btn.setKeyEquivalent_("\r")  # Return converts; also makes it the blue button

            self.show_choice(None, "Drop a folder or WAV files here",
                             "or use Choose Folder… / Choose Files… below")
            win.center()
            win.makeKeyAndOrderFront_(None)

        @objc.python_method
        def make_menu(self):
            menubar = A.NSMenu.alloc().init()

            def submenu(title, items):
                menu = A.NSMenu.alloc().initWithTitle_(title)
                for text, action, key, target in items:
                    if text is None:
                        menu.addItem_(A.NSMenuItem.separatorItem())
                        continue
                    item = menu.addItemWithTitle_action_keyEquivalent_(text, action, key)
                    if target is not None:
                        item.setTarget_(target)
                holder = A.NSMenuItem.alloc().init()
                holder.setSubmenu_(menu)
                menubar.addItem_(holder)

            gap = (None, None, None, None)
            submenu(APP_NAME, [(f"Quit {APP_NAME}", "terminate:", "q", None)])
            submenu("File", [("Choose Folder…", "chooseFolder:", "o", self),
                             ("Choose Files…", "chooseFiles:", "O", self),   # capital O = ⇧⌘O
                             gap,
                             ("Convert", "convert:", "\r", self),
                             gap,
                             ("Close Window", "performClose:", "w", None)])
            submenu("Edit", [("Copy", "copy:", "c", None),
                             ("Select All", "selectAll:", "a", None)])
            A.NSApplication.sharedApplication().setMainMenu_(menubar)

        # -- state
        @objc.python_method
        def show_choice(self, target, title, subtitle):
            self.target = target
            self.title.setStringValue_(title)
            self.subtitle.setStringValue_(subtitle)
            self.zone.setHidden_(False)
            self.scroll.setHidden_(True)
            self.bar.setHidden_(True)
            self.status.setStringValue_("")
            self.update_buttons()

        @objc.python_method
        def update_buttons(self):
            for control in (self.folder_btn, self.files_btn, self.delete_box):
                control.setEnabled_(not self.busy)
            self.convert_btn.setEnabled_(not self.busy and self.target is not None)

        def validateMenuItem_(self, item):
            if self.busy:
                return False
            return self.target is not None or item.title() != "Convert"

        @objc.python_method
        def highlight(self, on):
            accent = A.NSColor.controlAccentColor()
            self.zone.setBorderColor_(accent if on else A.NSColor.separatorColor())
            self.zone.setFillColor_(accent.colorWithAlphaComponent_(0.08) if on
                                    else A.NSColor.clearColor())

        @objc.python_method
        def use_paths(self, paths):
            """A folder, or one or more WAV files, from a picker or a drop."""
            if self.busy or not paths:
                return False
            if len(paths) == 1 and os.path.isdir(paths[0]):
                folder = paths[0]
                self.show_choice(folder, Path(folder).name or folder,
                                 f"{folder}  ·  every WAV inside, including subfolders")
                return True
            wavs = [Path(p) for p in paths if p.lower().endswith(".wav") and os.path.isfile(p)]
            if not wavs:
                A.NSBeep()
                return False
            self.show_choice(wavs, wavs[0].name if len(wavs) == 1 else f"{len(wavs)} WAV files",
                             str(wavs[0].parent))
            return True

        @objc.python_method
        def alert(self, title, text, ok=None, warning=False):
            """Shows a message; with `ok`, asks and returns True if confirmed."""
            box = A.NSAlert.alloc().init()
            box.setMessageText_(title)
            box.setInformativeText_(text)
            if warning:
                box.setAlertStyle_(A.NSAlertStyleWarning)
            if ok:
                box.addButtonWithTitle_(ok)
                box.addButtonWithTitle_("Cancel")
            return box.runModal() == A.NSAlertFirstButtonReturn

        # -- actions (buttons and menu)
        def chooseFolder_(self, sender):
            if self.busy:
                return
            panel = A.NSOpenPanel.openPanel()
            panel.setCanChooseFiles_(False)
            panel.setCanChooseDirectories_(True)
            panel.setPrompt_("Choose")
            if panel.runModal() == A.NSModalResponseOK:
                self.use_paths([panel.URL().path()])

        def chooseFiles_(self, sender):
            if self.busy:
                return
            panel = A.NSOpenPanel.openPanel()
            panel.setCanChooseFiles_(True)
            panel.setCanChooseDirectories_(False)
            panel.setAllowsMultipleSelection_(True)
            panel.setAllowedFileTypes_(["wav"])
            panel.setPrompt_("Choose")
            if panel.runModal() == A.NSModalResponseOK:
                self.use_paths([u.path() for u in panel.URLs()])

        def convert_(self, sender):
            if self.busy or self.target is None:
                return
            target = self.target
            if isinstance(target, str) and not os.path.isdir(target):
                self.alert("Folder not found",
                           "That folder isn't there any more. Please choose it again.")
                return
            ffmpeg = find_ffmpeg()
            if not ffmpeg:
                self.alert("ffmpeg not found",
                           "This app needs ffmpeg to convert audio.\n\n"
                           "Install it with Homebrew (brew install ffmpeg), "
                           "then open the app again.")
                return
            delete = self.delete_box.state() == A.NSControlStateValueOn
            if delete and not self.alert(
                    "Delete the original WAV files?",
                    "Each WAV is permanently deleted right after its MP3 is made. "
                    "This can't be undone.", ok="Convert and Delete", warning=True):
                return

            self.log.setString_("")
            self.zone.setHidden_(True)
            self.scroll.setHidden_(False)
            self.bar.setHidden_(False)
            self.bar.setDoubleValue_(0)
            self.total = self.count = 0
            self.status.setStringValue_("Looking for WAV files…")
            self.busy = True
            self.update_buttons()

            def post(kind, data):                     # worker thread -> main thread
                AppHelper.callAfter(self.handle, kind, data)

            def worker():
                try:
                    run_conversion(target, ffmpeg, delete, post)
                except Exception as e:
                    post("finished", [f"❌ Something went wrong: {e}"])

            self.worker = threading.Thread(target=worker, daemon=True)
            self.worker.start()

        @objc.python_method
        def handle(self, kind, data):
            if kind == "log":
                self.write(data)
            elif kind == "start":
                self.total = data
                self.bar.setMaxValue_(data)
                self.status.setStringValue_(f"Converting 0 of {data}…")
            elif kind == "progress":
                self.count += 1
                self.bar.setDoubleValue_(self.count)
                self.status.setStringValue_(f"Converting {self.count} of {self.total}…")
                self.write(data, error=data.startswith("ERROR"))
            elif kind == "finished":
                for line in data:
                    self.write(line, bold=True)
                self.status.setStringValue_("Finished.")
                self.busy = False
                self.update_buttons()
                # Bounce the Dock icon once if the app is in the background.
                A.NSApplication.sharedApplication().requestUserAttention_(A.NSInformationalRequest)

        @objc.python_method
        def write(self, text, bold=False, error=False):
            weight = A.NSFontWeightSemibold if bold else A.NSFontWeightRegular
            attrs = {A.NSFontAttributeName: A.NSFont.systemFontOfSize_weight_(12, weight),
                     A.NSForegroundColorAttributeName:
                         A.NSColor.systemRedColor() if error else A.NSColor.labelColor()}
            line = A.NSAttributedString.alloc().initWithString_attributes_(text + "\n", attrs)
            self.log.textStorage().appendAttributedString_(line)
            self.log.scrollToEndOfDocument_(None)

        # -- quitting
        @objc.python_method
        def ok_to_stop(self):
            if not self.busy:
                return True
            if not self.alert("Stop converting?",
                              "Files that are being converted right now are left unfinished. "
                              "Their WAVs are kept.", ok="Stop", warning=True):
                return False
            STOP.set()
            subprocess.run(["pkill", "-P", str(os.getpid())])   # stop running ffmpegs
            self.worker.join(timeout=10)              # let them remove their .part files
            self.busy = False
            return True

        def windowShouldClose_(self, window):
            return self.ok_to_stop()

        def applicationShouldTerminate_(self, app):
            return A.NSTerminateNow if self.ok_to_stop() else A.NSTerminateCancel

        def applicationShouldTerminateAfterLastWindowClosed_(self, app):
            return True

    try:  # name in the menu bar when run as a plain script, not the built .app
        Foundation.NSBundle.mainBundle().infoDictionary()["CFBundleName"] = APP_NAME
    except Exception:
        pass
    app = A.NSApplication.sharedApplication()
    app.setActivationPolicy_(A.NSApplicationActivationPolicyRegular)
    controller = Controller.alloc().init()
    app.setDelegate_(controller)
    controller.build()
    app.activateIgnoringOtherApps_(True)
    AppHelper.runEventLoop()


# ------------------------------------------------------------------- build ---
def build_app():
    """Turn this script into a standalone .app with ffmpeg inside it."""
    if sys.platform != "darwin":
        sys.exit("The app has to be built on a Mac.")

    here = Path(__file__).resolve().parent
    env, work, dist = here / ".build-env", here / "build", here / "dist"

    def run(cmd):
        print("→", " ".join(str(c) for c in cmd[:4]), "…", flush=True)
        subprocess.run([str(c) for c in cmd], check=True)

    # 1. Private environment with the build tools (nothing installed system-wide).
    run([sys.executable, "-m", "venv", env])
    py = env / "bin" / "python"
    # --only-binary: imageio-ffmpeg's source package has no ffmpeg in it, and pip
    # falls back to it on Macs too old for the newest ready-built one.
    run([py, "-m", "pip", "install", "--quiet", "--upgrade", "--only-binary", "imageio-ffmpeg",
         "pip", "pyinstaller", "imageio-ffmpeg", "pyobjc-framework-Cocoa"])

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
         "--exclude-module", "imageio_ffmpeg",       # its ffmpeg would be a second copy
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
    if sys.version_info < (3, 9):
        sys.exit(f"This needs Python 3.9 or newer (you have {sys.version.split()[0]}). "
                 "Install the latest from python.org, then use python3.12 (or newer).")
    if "--build" in sys.argv:
        build_app()
        return
    if AppKit is None:
        sys.exit("The window needs PyObjC. Open the app with \"Open WAV to MP3.command\", "
                 "which sets it up, or run: python3 -m pip install pyobjc-framework-Cocoa")
    run_ui()


if __name__ == "__main__":
    main()
