#!/usr/bin/env python3
"""Set the sound and mixer volume of every part of a MuseScore score, without
changing its staves (the unison Znamenny scores, whose videos play piano).

usage: tools/mscz-set-sound.py --instrument PRESET [--volume-db DB] IN.mscz [OUT.mscz]

PRESET is a preset of the soundfont in the mixer, MuseScore's MS Basic
("Grand Piano", "Flute", ...), or of another soundfont in
~/Documents/MuseScore4/SoundFonts named before it, as in
"Arachno-SoundFont-1.0:Grand Piano" (see mixer.py). Without OUT the score
is changed in place.
"""
import argparse
from mixer import audio_settings
from mscz import Mscz


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--instrument", required=True, metavar="PRESET",
                    help='sound of every part, e.g. "Arachno-SoundFont-1.0:Grand Piano"')
    ap.add_argument("--volume-db", type=float, help="mixer volume of every part (default: unchanged)")
    ap.add_argument("input")
    ap.add_argument("output", nargs="?")
    args = ap.parse_args()

    score = Mscz(args.input)
    parts = score.xml().find("Score").findall("Part")
    ids = {p.get("id"): p.get("id") for p in parts}
    text = score.files.get("audiosettings.json", b'{"tracks": []}').decode()
    score.files["audiosettings.json"] = audio_settings(
        text, parts, ids, sounds=(args.instrument, args.instrument),
        volume_db=args.volume_db).encode()
    score.write(args.output or args.input)
    print(f"{args.input} -> {args.output or args.input}: {args.instrument}"
          + (f", {args.volume_db:+g} dB" if args.volume_db is not None else ""))


if __name__ == "__main__":
    main()
