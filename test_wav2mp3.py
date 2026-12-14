"""Run with:  python3 -m unittest test_wav2mp3  (needs ffmpeg on PATH)"""
import shutil
import tempfile
import unittest
from unittest import mock
import wave
from pathlib import Path

import wav2mp3_app as app

FFMPEG = app.find_ffmpeg()


def make_wav(path, seconds=1):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(44100)
        w.writeframes(b"\x00\x10" * 44100 * seconds)


@unittest.skipUnless(FFMPEG, "ffmpeg not installed")
class ConvertTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        make_wav(self.root / "a.wav")
        make_wav(self.root / "sub" / "B.WAV")
        (self.root / "._a.wav").write_bytes(b"mac metadata")   # must be ignored
        (self.root / "bad.wav").write_bytes(b"not audio")      # must fail safely

    def run_job(self, delete):
        events = []
        app.run_conversion(self.root, FFMPEG, delete, lambda k, d: events.append((k, d)))
        return events

    def test_converts_deletes_and_keeps_failures(self):
        events = self.run_job(delete=True)
        self.assertTrue((self.root / "a.mp3").exists())
        self.assertTrue((self.root / "sub" / "B.mp3").exists())
        self.assertFalse((self.root / "a.wav").exists())
        self.assertTrue((self.root / "bad.wav").exists())        # failed file kept
        self.assertFalse(list(self.root.rglob("*.part")))       # no half-written MP3s
        self.assertIn(("start", 3), events)                     # ._ file not counted
        summary = "\n".join(events[-1][1])
        self.assertIn("2/3 files converted", summary)
        self.assertIn("1 failed", summary)

    def test_keep_originals_and_skip_existing(self):
        self.run_job(delete=False)
        self.assertTrue((self.root / "a.wav").exists())
        events = self.run_job(delete=False)                     # second run
        skipped = [d for k, d in events if k == "progress" and d.startswith("Skipping")]
        self.assertEqual(len(skipped), 2)

    def test_skip_patterns_ignore_case(self):
        make_wav(self.root / "Song PREFINAL.wav")
        with mock.patch.object(app, "SKIP_PATTERNS", ["Prefinal"]):
            events = self.run_job(delete=False)
        self.assertIn(("progress", "Skipping: Song PREFINAL.wav"), events)
        self.assertFalse((self.root / "Song PREFINAL.mp3").exists())

    def test_stop_skips_remaining_files(self):
        app.STOP.set()
        self.addCleanup(app.STOP.clear)
        self.run_job(delete=True)
        self.assertTrue((self.root / "a.wav").exists())
        self.assertFalse(list(self.root.rglob("*.mp3")))


if __name__ == "__main__":
    unittest.main()
