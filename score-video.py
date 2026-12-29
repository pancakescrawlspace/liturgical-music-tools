#!/usr/bin/env python3
"""Export scores to MP4 with MuseScore's command line, as they are.

The command line always uses the "page layout" view mode, so a score made
for video first goes through score-reflow.py, which sizes its page to the
video. Give both the same --resolution: a score whose page doesn't match the
video's size gets a warning (it is exported anyway).

MuseScore's video carries AAC audio at about 125 kbps, of the score itself;
video-audio.py replaces it, by the same audio at a higher bitrate or by that
of another score of the same music.

usage: tools/score-video.py score.mscz [...]   writes score.mp4 next to each
       options: --out-dir DIR, --resolution 1080p (2160p 1440p 1080p 720p 480p 360p),
                --fps 24
"""
import argparse, os, sys
from video import HEIGHTS, export_video, page_inches, page_size


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("scores", nargs="+")
    ap.add_argument("--out-dir", metavar="DIR", help="folder for the videos (default: each score's)")
    ap.add_argument("--resolution", default="1080p", choices=HEIGHTS)
    ap.add_argument("--fps", default="24", choices=["24", "30", "60"])
    args = ap.parse_args()
    video = page_inches(args.resolution)
    if args.out_dir:
        os.makedirs(args.out_dir, exist_ok=True)
    status = 0
    for src in args.scores:
        page = page_size(src)
        if page is None or any(abs(p - v) > 0.01 for p, v in zip(page, video)):
            print(f"{src}: warning: the page isn't {video[0]:g} x {video[1]:g} in, the "
                  f"{args.resolution} video's; run score-reflow.py --resolution "
                  f"{args.resolution} first")
        name = os.path.splitext(os.path.basename(src))[0] + ".mp4"
        dst = os.path.join(args.out_dir or os.path.dirname(src), name)
        problem = export_video(src, dst, args.resolution, args.fps)
        if problem:
            print(f"{src}: {problem}")
            status = 1
            continue
        print(f"{src} -> {dst}")
    return status


if __name__ == "__main__":
    sys.exit(main())
