"""Read-only local video QA. Requires ffmpeg and ffprobe on PATH."""
import argparse
from fractions import Fraction
import json
from pathlib import Path
import re
import subprocess
import sys


def positive(value):
    try:
        number = Fraction(value)
    except (ValueError, ZeroDivisionError):
        raise argparse.ArgumentTypeError("expected a number or rational rate") from None
    if number <= 0:
        raise argparse.ArgumentTypeError("expected a positive value")
    return number


def read_number(value):
    try:
        number = Fraction(str(value))
    except (ValueError, ZeroDivisionError):
        return None
    return number if number > 0 else None


def inspect(args):
    path = args.file.expanduser()
    if not path.is_file():
        raise ValueError("expected an existing local file")
    source = ["-protocol_whitelist", "file,pipe", "-i", str(path.resolve())]
    probe = subprocess.run([
        "ffprobe", "-v", "error", "-of", "json", "-show_entries",
        "stream=index,codec_type,codec_name,width,height,avg_frame_rate,duration:"
        "stream_disposition=attached_pic:format=duration", *source,
    ], capture_output=True)
    if probe.returncode:
        raise ValueError("ffprobe could not inspect this file or its format")
    metadata = json.loads(probe.stdout)
    streams = metadata.get("streams", [])
    videos = [s for s in streams if s.get("codec_type") == "video"
              and not s.get("disposition", {}).get("attached_pic")]
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    if not videos:
        return {"status": "FAIL", "issues": ["no non-cover video stream"], "decoded": False}
    video = videos[0]
    size = f"{video.get('width', 0)}x{video.get('height', 0)}"
    rate = read_number(video.get("avg_frame_rate"))
    duration = read_number(video.get("duration"))
    origin = "video" if duration else "container"
    duration = duration or read_number(metadata.get("format", {}).get("duration"))
    issues = []
    if not video.get("width") or not video.get("height") or (args.size and size != args.size):
        issues.append("coded dimensions missing or mismatched")
    if rate is None or (args.fps and rate != args.fps):
        issues.append("average frame rate missing or mismatched")
    if duration is None:
        issues.append("duration unavailable")
    elif args.seconds is not None:
        tolerance = 1 / rate if rate else 0
        if abs(duration - args.seconds) > tolerance:
            issues.append("duration differs by more than one frame")
    if args.audio_tracks is not None and len(audio) != args.audio_tracks:
        issues.append("audio track count mismatch")

    maps = [arg for stream in videos + audio for arg in ("-map", "0:" + str(stream["index"]))]
    decode = subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-abort_on", "empty_output_stream",
        *source, *maps, "-f", "null", "-",
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if decode.returncode:
        issues.append("full A/V decode failed or an output stream was empty; check FFmpeg support")
    return {
        "status": "FAIL" if issues else "PASS", "issues": issues,
        "coded_size": size, "video_streams": len(videos), "audio_tracks": len(audio),
        "avg_fps": str(rate) if rate else None,
        "seconds": float(duration) if duration else None,
        "duration_source": origin if duration else None, "decoded": decode.returncode == 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--size", help="coded width x height, e.g. 1920x1080")
    parser.add_argument("--fps", type=positive, help="exact average, e.g. 30000/1001")
    parser.add_argument("--seconds", type=positive, help="expected duration, +/- one frame")
    parser.add_argument("--audio-tracks", type=int)
    args = parser.parse_args()
    if args.size is not None and not re.fullmatch(r"[1-9][0-9]*x[1-9][0-9]*", args.size):
        parser.error("use WIDTHxHEIGHT")
    if args.audio_tracks is not None and args.audio_tracks < 0:
        parser.error("audio track count cannot be negative")
    try:
        report = inspect(args)
    except (OSError, ValueError, KeyError) as exc:
        print(f"Cannot inspect export: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return int(report["status"] != "PASS")


if __name__ == "__main__":
    sys.exit(main())
