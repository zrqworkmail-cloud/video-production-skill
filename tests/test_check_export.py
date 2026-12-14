"""Generate short synthetic media locally; no external footage, APIs or downloads."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "skills/video-production/scripts/check_export.py"


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs FFmpeg and ffprobe")
class ExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.root = Path(directory.name)
        cls.mute = cls.root / "silent clip.mkv"
        cls.with_audio = cls.root / "clip.mkv"
        cls.audio = cls.root / "tone.wav"
        cmd = ["ffmpeg", "-nostdin", "-v", "error"]
        subprocess.run(cmd + ["-f", "lavfi", "-i", "color=blue:s=96x64:r=24000/1001:d=1",
                              "-c:v", "ffv1", str(cls.mute)], check=True)
        subprocess.run(cmd + ["-f", "lavfi", "-i", "sine=d=1:r=48000", str(cls.audio)], check=True)
        subprocess.run(cmd + ["-i", str(cls.mute), "-i", str(cls.audio), "-map", "0:v", "-map", "1:a",
                              "-c", "copy", str(cls.with_audio)], check=True)

    def run_cli(self, path, flags="", code=0):
        result = subprocess.run([sys.executable, "-B", str(CLI), str(path), *flags.split()],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, code, result.stderr + result.stdout)
        self.assertNotIn("Traceback", result.stderr)
        return json.loads(result.stdout) if result.stdout else None

    def test_full_decode_and_input_unchanged(self):
        before = hashlib.sha256(self.with_audio.read_bytes()).digest()
        report = self.run_cli(self.with_audio, "--size 96x64 --fps 24000/1001 --seconds 1 --audio-tracks 1")
        self.assertTrue(report["decoded"])
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(before, hashlib.sha256(self.with_audio.read_bytes()).digest())

    def test_silent_and_mismatch(self):
        self.assertEqual(self.run_cli(self.mute, "--audio-tracks 0")["audio_tracks"], 0)
        report = self.run_cli(self.mute, "--size 64x96 --fps 24 --seconds 2 --audio-tracks 1", 1)
        self.assertEqual(len(report["issues"]), 4)
        self.assertTrue(report["decoded"])

    def test_audio_only_is_not_video(self):
        self.assertFalse(self.run_cli(self.audio, code=1)["decoded"])

    def test_invalid_inputs(self):
        bad = self.root / "not media.mp4"
        bad.write_bytes(b"not a video")
        self.run_cli(bad, code=2)
        self.run_cli(self.root / "absent.mp4", code=2)
        for flags in ("--fps 1/0", "--audio-tracks -1", "--size invalid", "--seconds nan"):
            self.run_cli(self.with_audio, flags, code=2)


if __name__ == "__main__":
    unittest.main()
