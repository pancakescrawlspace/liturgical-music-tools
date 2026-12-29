"""Videos of scores: MuseScore's video export from the command line, and finding
where a video's audio starts, so that other audio can be put in at that moment.

The command line exports in "page layout" view mode, whole pages scaled into the
frame, so a score for video is first laid out on a page of the video's size
(score-reflow.py). MuseScore renders a video at CANVAS_DPI, so the page is the
video's size divided by that.

The audio functions need numpy (imported where used, so the rest doesn't).
"""
import json, os, re, shutil, subprocess, sys, tempfile, zipfile
from mscz import mscore

HEIGHTS = {"2160p": 2160, "1440p": 1440, "1080p": 1080, "720p": 720, "480p": 480, "360p": 360}
CANVAS_DPI = 300.0  # VideoWriter::Config::canvasDpi
RATE = 44100        # MuseScore's WAV export
MATCH = 0.9         # normalised cross-correlation of a rendering with itself, after AAC


def frame_size(resolution):
    """(width, height) in pixels of a video at a resolution such as "1080p" (16:9)."""
    height = HEIGHTS[resolution]
    return height * 16 // 9, height


def page_inches(resolution):
    """The page size (width, height) in inches that fills a video's frame."""
    width, height = frame_size(resolution)
    return width / CANVAS_DPI, height / CANVAS_DPI


def page_size(score):
    """(width, height) of a score's page in inches, None if not in its style."""
    with zipfile.ZipFile(score) as z:
        if "score_style.mss" not in z.namelist():
            return None
        mss = z.read("score_style.mss").decode("utf-8")
    size = [re.search(rf"<{k}>([^<]*)</{k}>", mss) for k in ("pageWidth", "pageHeight")]
    return tuple(float(m.group(1)) for m in size) if all(size) else None


def export_video(score, mp4, resolution="1080p", fps="24"):
    """MuseScore's video of a score, as it is (page layout). Returns None when done,
    else what went wrong."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp_mp4 = os.path.join(tmp, "video.mp4")
        r = mscore("--score-video", "--resolution", resolution, "--fps", str(fps), "-o", tmp_mp4, score)
        if not os.path.exists(tmp_mp4) or os.path.getsize(tmp_mp4) == 0:
            return f"export FAILED (exit {r.returncode})\n{r.stderr[-2000:]}"
        shutil.move(tmp_mp4, mp4)
    return None


def export_wav(score, wav):
    """MuseScore's WAV export of a score."""
    mscore("-o", wav, score)
    if not os.path.exists(wav) or os.path.getsize(wav) == 0:
        sys.exit(f"{score}: WAV export FAILED")


def samples(path, seconds=None):
    """Mono float samples of a file's audio at RATE."""
    import numpy as np
    cmd = ["ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", str(RATE)]
    cmd += (["-t", str(seconds)] if seconds else []) + ["-f", "f32le", "-"]
    return np.frombuffer(subprocess.run(cmd, capture_output=True, check=True).stdout, np.float32)


def audio_start(video, wav, window=40):
    """(seconds into video where wav's audio starts, how well it matches there: 1 is
    the same signal), by cross-correlating the first window seconds of wav."""
    import numpy as np
    v, a = samples(video, window + 10), samples(wav, window)
    n = 1 << (len(v) + len(a)).bit_length()
    corr = np.fft.irfft(np.fft.rfft(v, n) * np.conj(np.fft.rfft(a, n)), n)[:len(v)]
    k = int(np.argmax(corr))
    seg = v[k:k + len(a)]
    norm = np.linalg.norm(seg) * np.linalg.norm(a[:len(seg)])
    return k / RATE, float(corr[k] / norm) if norm else 0.0


def recorded_start(mp4):
    """The start video-audio.py wrote into mp4's metadata earlier, or None."""
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags=comment",
                        "-of", "json", mp4], capture_output=True, text=True, check=True)
    comment = json.loads(r.stdout).get("format", {}).get("tags", {}).get("comment", "")
    m = re.fullmatch(r"video-audio\.py start=([0-9.]+)", comment)
    return float(m.group(1)) if m else None


def put_audio(mp4, wav, start, kbps, out):
    """mp4's picture with wav's audio from start (seconds), as AAC at kbps, into out:
    Apple's encoder up to 320 kbps (its maximum), ffmpeg's above."""
    codec = ["-c:a", "aac_at"] if kbps <= 320 else ["-c:a", "aac"]
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", mp4, "-i", wav, "-filter_complex",
                        f"[1:a]adelay=delays={round(start * RATE)}S:all=1,"
                        "aresample=48000:resampler=soxr[a]",
                        "-map", "0:v", "-map", "[a]", "-c:v", "copy", *codec, "-b:a", f"{kbps}k",
                        "-metadata", f"comment=video-audio.py start={start:.6f}",
                        "-movflags", "+faststart", out], capture_output=True, text=True)
    if r.returncode:
        print(r.stderr[-2000:])
    return r.returncode == 0
