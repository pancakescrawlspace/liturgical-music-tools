#!/usr/bin/env python3
"""Make a score's videos as its config says: NAME.toml next to NAME.mscz, on top of
the folder's defaults.toml (if any) and the house sounds in tools/video-defaults.toml.

usage: tools/make-videos.py [--only single|set] [--voice VOICE] [--no-export] [--dry-run] NAME [...]

NAME is a score like bogoroditse_dievo_arkhangelsky (or with .mscz), from the
repository root. Two kinds of video, each made when the config has its section:

  [video.single]  NAME.mp4 next to the score (or its out): the whole score, with its own sound
  [video.set]     video/NAME.mp4, the whole score in piano, and video/NAME_VOICE.mp4
                  per voice, that voice on a solo instrument and in red; with
                  minus = true also video/NAME_VOICE_minus.mp4, that voice in grey,
                  the others in piano and that voice silent; their
                  video scores in video/, their audio scores in video/audio/

The keys are described in tools/README.md ("Videos from a config"). Every step is
one of the scripts in tools/, printed as it runs (--dry-run only prints them).
--voice makes only that voice's video of a set (and not the whole score's);
--no-export makes the video and audio scores but no MP4s.
"""
import argparse, os, shlex, shutil, subprocess, sys, tempfile, tomllib
from mscz import Mscz
from voices import voice_staves

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = "tools"
REFLOW_FLAGS = {"staff_scale": "--staff-scale", "top_margin": "--top-margin",
                "side_margin": "--side-margin", "system_per_page": "--system-per-page",
                "measures_per_page": "--measures-per-page", "no_indent": "--no-indent",
                "lyrics_min_distance": "--lyrics-min-distance"}


def merged(base, over):
    """base with over's keys on top, tables merged key by key."""
    out = dict(base)
    for k, v in over.items():
        out[k] = merged(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def load_config(name):
    """The [video] table for a score: its folder's defaults.toml with NAME.toml on top."""
    config, found = {}, False
    for path in (os.path.join(os.path.dirname(name) or ".", "defaults.toml"), name + ".toml"):
        if os.path.exists(path):
            with open(path, "rb") as f:
                config = merged(config, tomllib.load(f))
            found = True
    if not found or "video" not in config:
        sys.exit(f"{name}: no video config ({name}.toml or defaults.toml with a [video] table)")
    return config["video"]


class Runner:
    def __init__(self, dry_run):
        self.dry_run = dry_run

    def __call__(self, script, *args, temporary=False):
        """Run a script; temporary: it only writes into the temporary folder, so it
        runs in a dry run too (what follows may need its output)."""
        cmd = [sys.executable, os.path.join(TOOLS, script), *map(str, args)]
        print("  " + shlex.join([os.path.join(TOOLS, script), *map(str, args)]))
        if self.dry_run and not temporary:
            return
        r = subprocess.run(cmd, capture_output=True, text=True)
        out = (r.stdout + r.stderr).strip()
        if r.returncode:
            sys.exit(f"  FAILED ({script}):\n{out}")

    def move(self, src, dst):
        print(f"  mv {shlex.quote(src)} {shlex.quote(dst)}")
        if not self.dry_run:
            shutil.move(src, dst)

    def copy(self, src, dst, temporary=False):
        print(f"  cp {shlex.quote(src)} {shlex.quote(dst)}")
        if not self.dry_run or temporary:
            shutil.copy(src, dst)


def reflow_args(video, options):
    """score-reflow.py's options for a reflow table, e.g. {staff_scale = 0.8}, and the
    video's resolution."""
    out = ["--resolution", video["resolution"]] if "resolution" in video else []
    for key, value in options.items():
        if key not in REFLOW_FLAGS:
            sys.exit(f"reflow: unknown key {key!r}; known: {', '.join(REFLOW_FLAGS)}")
        if value is True:
            out.append(REFLOW_FLAGS[key])
        elif value is not False:
            out += [REFLOW_FLAGS[key], value]
    return out


def prepare(run, name, video, tmp):
    """The score the videos are made from: a copy with the [video] preparation
    steps (made in a dry run too), or the score itself."""
    src = name + ".mscz"
    if "keep_measures" in video:
        run("mscz-keep-measures.py", src, f"{tmp}/{os.path.basename(src)}", video["keep_measures"],
            temporary=True)
        src = f"{tmp}/{os.path.basename(src)}"
    if "split" in video:
        dst = f"{tmp}/split/{os.path.basename(name)}.mscz"
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        run.copy(src, dst, temporary=True)
        split = video["split"]
        run("mscz-split-measures.py", dst, *split.get("at", []),
            *(["--line-breaks", split["line_breaks"]] if "line_breaks" in split else []),
            temporary=True)
        src = dst
    # last, so that the measure numbers above are the score's own
    if "leave_out_sections" in video:
        dst = f"{tmp}/sections/{os.path.basename(name)}.mscz"
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        run("mscz-leave-out-sections.py", src, dst,
            ",".join(map(str, video["leave_out_sections"])), temporary=True)
        src = dst
    return src


def smaller_lyrics(run, video, scores):
    """The [video] lyrics_size step, on the reflowed copies."""
    if "lyrics_size" in video:
        ls = video["lyrics_size"]
        for s in scores:
            run("mscz-lyrics-size.py", s, ",".join(map(str, ls["measures"])), ls["size"])


MINUS_COLOR = "#a0a0a0"  # a voice not heard (minus videos): grey, as verse-video.py's verses not sung


def export(run, video, scores, audio_dir=None, minus=()):
    """The MP4s of the video scores; minus: those of them whose voice is silent, whose
    lyrics verse-video.py leaves black."""
    if not scores:
        return
    size = [*(["--resolution", video["resolution"]] if "resolution" in video else []),
            *(["--fps", video["fps"]] if "fps" in video else [])]
    rest = [s for s in scores if s not in minus]
    if not video.get("verses"):
        run("score-video.py", *size, *scores)
    else:
        for group, extra in ((rest, []), ([s for s in scores if s in minus], ["--plain-voice-lyrics"])):
            if group:
                run("verse-video.py", *extra, *size, *group)
    run("video-audio.py", *(["--audio-dir", audio_dir] if audio_dir else []), *scores)


def make_single(run, name, video, args):
    single = video["single"]
    dst = single.get("out", name + ".mp4")
    print(f"== {name}: {dst}")
    with tempfile.TemporaryDirectory() as tmp:
        src = prepare(run, name, video, tmp)
        out = f"{tmp}/reflowed"
        run("score-reflow.py", "--out-dir", out, *reflow_args(video, single.get("reflow", video.get("reflow", {}))), src)
        copy = f"{out}/{os.path.basename(src)}"
        if "instrument" in single:  # the copy is its own audio score, with this sound
            run("mscz-set-sound.py", "--instrument", single["instrument"],
                *(["--volume-db", single["volume_db"]] if "volume_db" in single else []), copy)
        smaller_lyrics(run, video, [copy])
        if args.no_export:
            return
        export(run, video, [copy], audio_dir=out)
        run.move(copy[:-len(".mscz")] + ".mp4", dst)


def voice_settings(house, set_, voice):
    """A voice's instrument, db and piano_db: the house's for its name (or for its
    like), with the score's changes."""
    own = set_.get("voices", {}).get(voice, {})
    base = house["voices"].get(own.get("like", voice))
    if base is None and not {"instrument", "db", "piano_db"} <= own.keys():
        sys.exit(f"voice {voice!r}: no house sound for it; give like = \"bass\" (or the "
                 f"instrument, db and piano_db) in [video.set.voices.{voice}]")
    return merged(base or {}, {k: v for k, v in own.items() if k != "like"})


def voicing_args(set_):
    """voice-explode-mscz.py's and voice-color-mscz.py's --voicing options for a
    [video.set.voicing] table: measures = { voice = "staff.voice[:top|:lower]", ... }."""
    out = []
    for measures, voices in set_.get("voicing", {}).items():
        for voice, src in voices.items():
            out += ["--voicing", f"{measures}:{voice}={src}"]
    return out


def make_set(run, name, video, args, house):
    set_ = video["set"]
    voicing = voicing_args(set_)
    base = os.path.basename(name)
    whole = set_.get("whole", True) and not args.voice
    piano = set_.get("piano", house["piano"])
    print(f"== {name}: video/{base}*.mp4")
    os.makedirs("video/audio", exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        src = prepare(run, name, video, tmp)
        # the voices as voice-explode-mscz.py and voice-color-mscz.py name them
        found = list(voice_staves(Mscz(src).xml().find("Score")))
        voices = [v.lower() for v in set_.get("spotlights", found)]
        unknown = [v for v in voices if v not in found]
        if unknown:
            sys.exit(f"{name}: no voice {', '.join(unknown)}; the voices are {', '.join(found)}")
        if args.voice:
            if args.voice.lower() not in voices:
                sys.exit(f"--voice: {args.voice!r} isn't one of {', '.join(voices)}")
            voices = [args.voice.lower()]
        colored, minus = [], []
        whole_db = set_.get("whole_db", house["whole_db"])
        if whole:
            run("voice-explode-mscz.py", "--instrument", piano,
                "--volume-db", whole_db, *voicing, src, f"video/audio/{base}.mscz")
        for voice in voices:
            s = voice_settings(house, set_, voice)
            run("voice-explode-mscz.py", "--spotlight", voice,
                "--spotlight-instrument", s["instrument"], "--background-instrument", piano,
                "--background-db", s["piano_db"], "--spotlight-db", s["db"], *voicing,
                src, f"video/audio/{base}_{voice}.mscz")
            painted = f"{tmp}/{base}_{voice}.mscz"
            run("voice-color-mscz.py", "--voice", voice, "--color", "red",
                *(["--lyrics-under-voice"] if set_.get("lyrics_under_voice") else []), *voicing,
                src, painted)
            colored.append(painted)
            # another background than the piano, as video/NAME_VOICE_SUFFIX.mp4: the
            # same picture, another audio score
            for suffix, var in set_.get("variants", {}).items():
                run("voice-explode-mscz.py", "--spotlight", voice,
                    "--spotlight-instrument", s["instrument"], "--background-instrument", var["instrument"],
                    "--background-db", var["db"][voice], "--spotlight-db", s["db"], *voicing,
                    src, f"video/audio/{base}_{voice}_{suffix}.mscz")
                colored.append(f"{tmp}/{base}_{voice}_{suffix}.mscz")
                run.copy(painted, colored[-1])
            # for practising: the others as in the whole-score video, the voice silent
            # and in grey, as video/NAME_VOICE_minus.mp4
            if set_.get("minus"):
                run("voice-explode-mscz.py", "--instrument", piano, "--volume-db", whole_db,
                    "--mute", voice, *voicing, src, f"video/audio/{base}_{voice}_minus.mscz")
                colored.append(f"{tmp}/{base}_{voice}_minus.mscz")
                minus.append(f"video/{base}_{voice}_minus.mscz")
                run("voice-color-mscz.py", "--voice", voice, "--color", MINUS_COLOR,
                    *(["--lyrics-under-voice"] if set_.get("lyrics_under_voice") else []), *voicing,
                    src, colored[-1])
        run("score-reflow.py", "--out-dir", "video",
            *reflow_args(video, set_.get("reflow", video.get("reflow", {}))),
            *([src] if whole else []), *colored)
        scores = ([f"video/{base}.mscz"] if whole else []) + [f"video/{os.path.basename(c)}" for c in colored]
        smaller_lyrics(run, video, scores)
        if not args.no_export:
            export(run, video, scores, minus=minus)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("names", nargs="+", metavar="NAME")
    ap.add_argument("--only", choices=["single", "set"], help="make only that kind of video")
    ap.add_argument("--voice", help="of a set, only this voice's video")
    ap.add_argument("--no-export", action="store_true", help="the scores, but no MP4s")
    ap.add_argument("--dry-run", action="store_true", help="print the steps without running them")
    args = ap.parse_args()
    os.chdir(ROOT)
    with open(os.path.join(TOOLS, "video-defaults.toml"), "rb") as f:
        house = tomllib.load(f)
    run = Runner(args.dry_run)
    for name in args.names:
        name = name.removesuffix(".mscz")
        if not os.path.exists(name + ".mscz"):
            sys.exit(f"{name}.mscz not found")
        video = load_config(name)
        kinds = [k for k in ("single", "set") if k in video and args.only in (None, k)]
        if not kinds:
            print(f"== {name}: nothing to make" + (f" (no [video.{args.only}])" if args.only else ""))
        if "single" in kinds and not args.voice:
            make_single(run, name, video, args)
        if "set" in kinds:
            make_set(run, name, video, args, house)


if __name__ == "__main__":
    main()
