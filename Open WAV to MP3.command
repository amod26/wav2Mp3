#!/bin/bash
# Double-click this file to open WAV to MP3. If this Mac has no suitable
# Python yet, it downloads and installs the latest one from python.org first.
cd "$(dirname "$0")"

# shortcut: pinned version, bump it when python.org releases a newer one
PY_VERSION="3.15.3"
PKG_URL="https://www.python.org/ftp/python/$PY_VERSION/python-$PY_VERSION-macos11.pkg"

stop() { echo "$1"; read -r -p "Press Return to close this window."; exit 1; }

# A Python 3.9+. Apple's /usr/bin/python3 is skipped: on some Macs it pops up
# a "developer tools" install instead.
find_python() {
  for py in /Library/Frameworks/Python.framework/Versions/3.*/bin/python3 \
            /opt/homebrew/bin/python3 /usr/local/bin/python3; do
    if [ -x "$py" ] && "$py" -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null; then
      echo "$py"; return 0
    fi
  done
  return 1
}

PY=$(find_python)
if [ -z "$PY" ]; then
  echo "This app needs Python. Downloading Python $PY_VERSION from python.org…"
  pkg="${TMPDIR:-/tmp}/python-$PY_VERSION.pkg"
  curl -fL --progress-bar -o "$pkg" "$PKG_URL" || stop "Download failed. Check the internet connection and try again."
  echo "Click through the installer that just opened. This window carries on when it closes."
  open -W "$pkg"
  PY=$(find_python) || stop "Python still isn't installed, so the app can't open."
fi

# The window uses macOS's own toolkit through PyObjC, and imageio-ffmpeg brings a
# standalone ffmpeg. Both go once into a private folder, so nothing changes in
# the rest of your Python setup.
VENV="$HOME/Library/Application Support/WAV to MP3/venv"
if ! "$VENV/bin/python" -c "import AppKit, imageio_ffmpeg" 2>/dev/null; then
  echo "Setting up (first time only, needs internet)…"
  "$PY" -m venv --clear "$VENV" \
    && "$VENV/bin/python" -m pip install --quiet --upgrade --only-binary imageio-ffmpeg pip pyobjc-framework-Cocoa imageio-ffmpeg \
    || stop "Setup failed. Check the internet connection and try again."
fi

echo "Opening WAV to MP3… (this window closes by itself when you quit the app)"
"$VENV/bin/python" wav2mp3_app.py || stop "The app stopped with an error (shown above)."

# The app closed normally: close this Terminal window too. Matching by tty
# closes only this window, never other Terminal windows you have open.
me=$(tty)
osascript -e "tell application \"Terminal\"
  repeat with w in windows
    if tty of selected tab of w is \"$me\" then close w
  end repeat
end tell" >/dev/null 2>&1 &
exit 0
