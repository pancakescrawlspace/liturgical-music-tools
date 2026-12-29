#!/usr/bin/env python3
"""Export a video score whose whole piece is played once per verse (the
verses sung one after the other), with red for the verse
being sung, and in a spotlighted video for the voice's own lyrics.

usage: tools/verse-video.py [--color red] [--grey #a0a0a0] [--plain-voice-lyrics]
                            [--resolution 1080p] [--fps 24] video.mscz [...]
       writes video.mp4 next to each score, in place of score-video.py;
       video-audio.py then puts in the audio as usual

What is coloured in pass k:
- in the whole-score video, the lyrics of verse k are red: the line moves on
  when the next pass starts. A note with only the first line has a refrain,
  written once and sung in every pass, so it stays black: there is no verse to
  tell apart. A lone syllable on a later line is that verse's own (where
  verse 2 has a syllable more) and is red in its pass;
- in a spotlighted video (from voice-color-mscz.py, which gives every chord of
  that voice a coloured stem), red is kept for that voice's own lyrics: verse
  k's line, and its refrains. A voice without lyrics has none in red. The verse
  being sung is told apart by greying out the other verses, under every voice:
  verse k and the refrains stay black (red under the spotlighted voice).
  With --plain-voice-lyrics the spotlighted voice's lyrics stay black too (a
  video without that voice, its notes in grey: make-videos.py's minus videos).

MuseScore can't change a colour during a video, so the score is exported
once per verse, each copy with that verse in red, and the video is put
together from them: pass k from copy k. The number of passes is the number of
verses in the score. The passes are found in the score's MIDI export, which has the
repeats and jumps played out: its length divided by the number of verses,
and each pass must play the same notes as the first, or the script stops.
Each cut is put on the frame where the page turns (from the end of the piece
back to its start), found within a few frames of the computed moment, so the
cut doesn't show. The picture is encoded again (H.264, CRF 14); the audio is
the first copy's, the video score's own, which video-audio.py replaces.
"""
import argparse, math, os, shutil, struct, subprocess, sys, tempfile
import numpy as np
from colors import rgb, set_color
from mscz import Mscz, mscore
from video import HEIGHTS, MATCH, audio_start, export_video, export_wav

SEARCH = 4  # frames either side of the computed cut in which to look for the page turn


def verse_count(score):
    """The number of verses: the highest lyric line number, counted from 1."""
    nos = [int(l.findtext("no") or 0) for l in score.iter("Lyrics")]
    return max(nos) + 1 if nos else 0


def spotlight(score):
    """The chords of the spotlighted voice, whose stems are coloured
    (voice-color-mscz.py), or None (the whole-score video)."""
    found = {}
    for staff in score.findall("Staff"):
        for m in staff.findall("Measure"):
            for j, v in enumerate(m.findall("voice")):
                if any(st.find("color") is not None for c in v.findall("Chord") for st in c.findall("Stem")):
                    found.setdefault((id(staff), j), (staff, j))
    if len(found) > 1:
        sys.exit(f"{len(found)} voices have coloured stems; a spotlighted video has one")
    if not found:
        return None
    staff, j = next(iter(found.values()))
    return [c for m in staff.findall("Measure") for v in m.findall("voice")[j:j + 1]
            for c in v.findall("Chord")]


def verse_lyric(chord, verse):
    """The chord's lyric of verse (0-based), or None."""
    return next((l for l in chord.findall("Lyrics") if int(l.findtext("no") or 0) == verse), None)


def refrain(chord):
    """The chord's refrain: its only lyric, on the first line, or None."""
    lyrics = chord.findall("Lyrics")
    return lyrics[0] if len(lyrics) == 1 and int(lyrics[0].findtext("no") or 0) == 0 else None


def write_verse_copy(src, verse, color, grey, out, plain_voice=False):
    """The score coloured as described above, for verse (0-based)."""
    score = Mscz(src)
    root = score.xml()
    voice = spotlight(root.find("Score"))
    mine = {id(c) for c in voice or []}
    for chord in root.find("Score").iter("Chord"):
        for lyr in chord.findall("Lyrics"):
            sung = lyr is refrain(chord) or int(lyr.findtext("no") or 0) == verse
            if voice is None:
                if sung and lyr is not refrain(chord):
                    set_color(lyr, color)
            elif not sung:
                set_color(lyr, grey)
            elif id(chord) in mine and not plain_voice:
                set_color(lyr, color)
    score.set_xml(root)
    score.write(out)


def read_midi(path):
    """(ticks per quarter, [(tick, tempo µs/quarter)], [(tick, pitch)] note-ons, last tick)."""
    data = open(path, "rb").read()
    if data[:4] != b"MThd":
        sys.exit(f"{path}: not a MIDI file")
    _, ntracks, division = struct.unpack(">HHH", data[8:14])
    if division & 0x8000:
        sys.exit(f"{path}: SMPTE time division isn't supported")
    pos, tempos, notes, last = 14, [], [], 0
    for _ in range(ntracks):
        if data[pos:pos + 4] != b"MTrk":
            sys.exit(f"{path}: bad track")
        size = struct.unpack(">I", data[pos + 4:pos + 8])[0]
        p, end, tick, status = pos + 8, pos + 8 + size, 0, 0

        def varlen():
            nonlocal p
            v = 0
            while True:
                b = data[p]; p += 1
                v = (v << 7) | (b & 0x7F)
                if not b & 0x80:
                    return v
        while p < end:
            tick += varlen()
            if data[p] & 0x80:
                status = data[p]; p += 1
            if status == 0xFF:
                kind = data[p]; p += 1
                n = varlen()
                if kind == 0x51:
                    tempos.append((tick, int.from_bytes(data[p:p + 3], "big")))
                p += n
            elif status in (0xF0, 0xF7):
                p += varlen()
            else:
                hi = status & 0xF0
                n = 1 if hi in (0xC0, 0xD0) else 2
                if hi == 0x90 and data[p + 1] > 0:
                    notes.append((tick, data[p]))
                p += n
        last = max(last, tick)
        pos = end
    return division, sorted(tempos) or [(0, 500000)], sorted(notes), last


def seconds(tick, division, tempos):
    """The time in seconds of a MIDI tick, by the tempo changes before it."""
    t, prev_tick, prev_tempo = 0.0, 0, 500000
    for at, tempo in tempos:
        if at >= tick:
            break
        t += (at - prev_tick) * prev_tempo / division / 1e6
        prev_tick, prev_tempo = at, tempo
    return t + (tick - prev_tick) * prev_tempo / division / 1e6


def pass_starts(score, passes, tmp):
    """Seconds into the audio at which passes 2, 3, ... start."""
    mid = os.path.join(tmp, "score.mid")
    mscore("-o", mid, score)
    if not os.path.exists(mid):
        sys.exit(f"{score}: MIDI export FAILED")
    division, tempos, notes, last = read_midi(mid)
    if last % passes:
        sys.exit(f"{score}: its playback ({last} ticks) doesn't split into {passes} passes")
    length = last // passes
    first = [(t, p) for t, p in notes if t < length]
    for k in range(1, passes):
        mine = [(t - k * length, p) for t, p in notes if k * length <= t < (k + 1) * length]
        if mine != first:
            sys.exit(f"{score}: pass {k + 1} doesn't play the notes of pass 1; is the whole "
                     f"piece played once per verse ({passes} verses)?")
    return [seconds(k * length, division, tempos) for k in range(1, passes)]


def gray_frames(mp4, first, count):
    """count frames from frame first, as small grey images (float arrays)."""
    w, h = 192, 108
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", mp4, "-vf",
                        f"select=between(n\\,{first}\\,{first + count - 1}),scale={w}:{h},format=gray",
                        "-fps_mode", "passthrough", "-f", "rawvideo", "-"],
                       capture_output=True, check=True)
    a = np.frombuffer(r.stdout, np.uint8).astype(float)
    return a.reshape(-1, h, w)


def page_turn(mp4, around):
    """The frame near around at which the picture changes most (the page turn)."""
    first = max(1, around - SEARCH)
    frames = gray_frames(mp4, first - 1, 2 * SEARCH + 2)
    diffs = [np.abs(frames[i + 1] - frames[i]).mean() for i in range(len(frames) - 1)]
    k = int(np.argmax(diffs))
    if diffs[k] < 1.0:
        sys.exit(f"{mp4}: no page turn near frame {around}")
    return first + k


def splice(videos, cuts, fps, out):
    """Pass k of videos[k], cut at the frames in cuts, as one video (picture encoded
    again, audio the first video's); None when done, else ffmpeg's complaint."""
    bounds = [0] + cuts + [None]
    parts = []
    for k in range(len(videos)):
        end = f":end_frame={bounds[k + 1]}" if bounds[k + 1] is not None else ""
        parts.append(f"[{k}:v]trim=start_frame={bounds[k]}{end},setpts=PTS-STARTPTS[p{k}]")
    graph = ";".join(parts) + ";" + "".join(f"[p{k}]" for k in range(len(videos))) \
        + f"concat=n={len(videos)}:v=1:a=0[v]"
    cmd = ["ffmpeg", "-v", "error", "-y"]
    for v in videos:
        cmd += ["-i", v]
    cmd += ["-filter_complex", graph, "-map", "[v]", "-map", "0:a", "-c:a", "copy",
            "-c:v", "libx264", "-preset", "slow", "-crf", "14", "-tune", "stillimage",
            "-pix_fmt", "yuv420p", "-profile:v", "main", "-r", str(fps),
            "-movflags", "+faststart", out]
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.stderr[-2000:] if r.returncode else None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("scores", nargs="+", metavar="video.mscz")
    ap.add_argument("--color", default="red", help="red (default), blue, green, orange or #rrggbb")
    ap.add_argument("--grey", default="#a0a0a0",
                    help="the verses not being sung, in a spotlighted video (default #a0a0a0)")
    ap.add_argument("--plain-voice-lyrics", action="store_true",
                    help="in a spotlighted video, the voice's own lyrics black like the others'")
    ap.add_argument("--resolution", default="1080p", choices=HEIGHTS)
    ap.add_argument("--fps", default="24", choices=["24", "30", "60"])
    args = ap.parse_args()
    try:
        color = rgb(args.color)
    except ValueError as e:
        sys.exit(f"--color: {e}")
    try:
        grey = rgb(args.grey)
    except ValueError as e:
        sys.exit(f"--grey: {e}")
    fps = int(args.fps)
    for score in args.scores:
        passes = verse_count(Mscz(score).xml().find("Score"))
        if passes < 2:
            sys.exit(f"{score}: fewer than two verses")
        with tempfile.TemporaryDirectory() as tmp:
            starts = pass_starts(score, passes, tmp)
            name = os.path.splitext(os.path.basename(score))[0]
            videos = []
            for k in range(passes):
                d = os.path.join(tmp, f"v{k + 1}")
                os.makedirs(d)
                copy = os.path.join(d, name + ".mscz")
                write_verse_copy(score, k, color, grey, copy, args.plain_voice_lyrics)
                videos.append(os.path.join(d, name + ".mp4"))
                problem = export_video(copy, videos[-1], args.resolution, args.fps)
                if problem:
                    sys.exit(f"{score}, verse {k + 1}: {problem}")
            wav = os.path.join(tmp, "score.wav")
            export_wav(score, wav)
            offset, match = audio_start(videos[0], wav)
            if match < MATCH:
                sys.exit(f"{score}: can't find the audio's start in the video (match {match:.2f})")
            cuts = [page_turn(videos[k], math.ceil((offset + s) * fps - 1e-6))
                    for k, s in enumerate(starts)]
            out = os.path.join(tmp, "out.mp4")
            problem = splice(videos, cuts, fps, out)
            if problem:
                sys.exit(f"{score}: splicing FAILED\n{problem}")
            dst = os.path.splitext(score)[0] + ".mp4"
            shutil.move(out, dst)
        print(f"{score} -> {dst} ({passes} verses, cuts at frames "
              f"{', '.join(map(str, cuts))}; audio from {offset:.4f} s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
