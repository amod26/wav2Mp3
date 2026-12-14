"""Safety checks for the conversion. Run:  python3 test_convert.py
Uses a fake ffmpeg, so it needs no real audio and no ffmpeg install."""
import tempfile, unittest
from pathlib import Path

import wav2mp3_app as app

FAKE_OK = '#!/bin/sh\nfor a; do last="$a"; done\nhead -c 300 /dev/zero > "$last"\n'
FAKE_FAIL = '#!/bin/sh\nfor a; do last="$a"; done\necho half > "$last"\necho "bad input" >&2\nexit 1\n'


class ConvertTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.wav = self.dir / "song.wav"
        self.wav.write_bytes(b"\0" * 1000)
        app.STOP.clear()

    def ffmpeg(self, script):
        f = self.dir / "ffmpeg"
        f.write_text(script)
        f.chmod(0o755)
        return str(f)

    def test_failed_conversion_keeps_wav_and_leaves_no_part_file(self):
        status, _, _ = app.convert_single_wav(self.wav, self.ffmpeg(FAKE_FAIL), True)
        self.assertEqual(status, "error")
        self.assertTrue(self.wav.exists())
        self.assertEqual(list(self.dir.glob("*.mp3*")), [])

    def test_success_deletes_wav_only_after_mp3_exists(self):
        status, _, sizes = app.convert_single_wav(self.wav, self.ffmpeg(FAKE_OK), True)
        self.assertEqual((status, sizes), ("done", (1000, 300)))
        self.assertFalse(self.wav.exists())
        self.assertTrue((self.dir / "song.mp3").exists())

    def test_wavs_inside_packages_are_ignored(self):
        inside = self.dir / "Mix.logicx" / "Audio Files"
        inside.mkdir(parents=True)
        (inside / "take1.wav").write_bytes(b"\0")
        self.assertEqual(app.find_wav_files(self.dir), [self.wav])

    def test_folder_saved_logic_project_and_media_libraries_are_ignored(self):
        song = self.dir / "Song"
        (song / "Song.logicx").mkdir(parents=True)
        (song / "Audio Files").mkdir()
        (song / "Audio Files" / "take1.wav").write_bytes(b"\0")
        media = self.dir / "Film.fcpbundle" / "Original Media"
        media.mkdir(parents=True)
        (media / "vo.wav").write_bytes(b"\0")
        self.assertEqual(app.find_wav_files(self.dir), [self.wav])
        self.assertEqual(app.find_wav_files(song / "Audio Files"), [])   # dropped directly

    def test_dropped_package_is_not_converted(self):
        inside = self.dir / "Mix.logicx" / "Media" / "Audio Files"
        inside.mkdir(parents=True)
        (inside / "take1.wav").write_bytes(b"\0")
        self.assertEqual(app.find_wav_files(self.dir / "Mix.logicx"), [])
        self.assertEqual(app.find_wav_files(inside), [])

    def test_mac_dot_underscore_files_are_ignored(self):
        (self.dir / "._song.wav").write_bytes(b"mac metadata")
        self.assertEqual(app.find_wav_files(self.dir), [self.wav])

    def test_stop_skips_remaining_files(self):
        app.STOP.set()
        status, _, _ = app.convert_single_wav(self.wav, self.ffmpeg(FAKE_OK), True)
        self.assertEqual(status, "skipped")
        self.assertTrue(self.wav.exists())


    def test_summary_shows_wav_vs_mp3_size(self):
        (self.dir / "b.wav").write_bytes(b"\0" * 1000)
        out = []
        app.run_conversion(self.dir, self.ffmpeg(FAKE_OK), False, lambda k, d: out.append(d))
        summary = "\n".join(out[-1])
        self.assertIn("Original WAVs: 0.0 MB → New MP3s: 0.0 MB (70% smaller)", summary)
        self.assertIn("original WAVs kept", summary)

    def test_picked_files_convert_only_those(self):
        other = self.dir / "other.wav"
        other.write_bytes(b"\0" * 1000)
        out = []
        app.run_conversion([self.wav], self.ffmpeg(FAKE_OK), False, lambda k, d: out.append(d))
        self.assertTrue((self.dir / "song.mp3").exists())
        self.assertFalse((self.dir / "other.mp3").exists())

    def test_existing_mp3_kept_wav_unless_delete_is_on(self):
        mp3 = self.dir / "song.mp3"
        mp3.write_bytes(b"old")
        self.assertEqual(app.convert_single_wav(self.wav, self.ffmpeg(FAKE_OK), False)[0], "skipped")
        self.assertTrue(self.wav.exists())
        status, _, _ = app.convert_single_wav(self.wav, self.ffmpeg(FAKE_OK), True)
        self.assertEqual(status, "done")
        self.assertFalse(self.wav.exists())
        self.assertEqual(mp3.stat().st_size, 300)          # freshly re-made, not the old one


if __name__ == "__main__":
    unittest.main()
