#!/usr/bin/env python3
"""Lay a score out for video as with "Reflow to fit video resolution" in
MuseScore's export dialog, so that score-video.py can export it.

MuseScore's command line (--score-video) has no option for reflow: it always
uses the "page layout" view mode. This script writes a copy of the score with
the style changes MuseScore applies for reflow (the Flexible view mode in
src/importexport/videoexport/internal/videowriter.cpp, MuseScore 4.7.5). Its
page has the video's aspect ratio, so page layout then fills the frame
exactly as reflow does:

  page = video size / 300 dpi (6.4 x 3.6 in for 1080p), no top/bottom
  margins, one-sided, no header/footer, system distance 10 sp, staff
  borders 7/5 sp, no title frame and no instrument names.

Reflow renders a score with more than three staves at a lower dpi, so that
the original page's height fits the video (about 91 dpi for A4 at 1080p);
that makes a short four-staff score one tiny line, so it isn't copied.
Instead --staff-scale (e.g. 0.75) makes the staves smaller where a system
is taller than the frame (four staves with two lines of text), or larger
where it fills only part of it. --top-margin and --side-margin (inches)
replace reflow's margins (none at the top, the score's own at the sides):
two staves with lyrics at --staff-scale 1.4 --side-margin 0.2 --top-margin
0.18 fill the frame, centred, and the longest lines still fit.
--system-per-page turns the score's line breaks into page breaks, so that
each of its lines gets a page of its own, if the staves are small enough
for a line to fit the width (three measures a page, say).
--measures-per-page N replaces the score's own line breaks by a page break
after every N measures, the last page holding what is left (two measures
a page, an 11th alone); the staves must be small enough for N
measures to fit the width.
--no-indent drops the first system's indent, which leaves its measures
more room. --lyrics-min-distance sets the least room between two
syllables (staff spaces): MuseScore's default 0.25 lets them almost touch.

Reflow only hides the title frame; the video's title card still reads the
title from it. The command line ignores showVerticalFrames in
viewsettings.json, so the frame is removed instead, and its title text goes
into the workTitle metadata, which the title card falls back to.
Checked against a video exported from the dialog: every frame identical.

The copy keeps the score's name, in another folder (--out-dir), so its video
gets the same name too, also when exported from MuseScore's dialog (with
reflow off: the copy is reflowed already).

usage: tools/score-reflow.py --out-dir DIR score.mscz [...]   writes DIR/score.mscz
       options: --resolution 1080p (2160p 1440p 1080p 720p 480p 360p),
                --staff-scale 1.0, --top-margin 0, --side-margin IN, --system-per-page,
                --measures-per-page N, --no-indent, --lyrics-min-distance SP
"""
import argparse, html, os, re, sys
from mscz import Mscz
from video import HEIGHTS, page_inches


def set_style(mss, key, value):
    tag = re.compile(rf"<{key}>[^<]*</{key}>")
    new = f"<{key}>{value}</{key}>"
    if tag.search(mss):
        return tag.sub(new, mss, count=1)
    return mss.replace("</Style>", f"    {new}\n  </Style>", 1)


def get_style(mss, key, default):
    m = re.search(rf"<{key}>([^<]*)</{key}>", mss)
    return float(m.group(1)) if m else default


def title_text(mscx):
    """Plain text of the title frame's title, as MuseScore's Text::plainText() gives it."""
    m = re.search(rb"<VBox>.*?<style>title</style>.*?<text>(.*?)</text>", mscx, flags=re.S)
    if not m:
        return None
    t = re.sub(r"<br\s*/>", "\n", m.group(1).decode("utf-8"))
    t = html.unescape(re.sub(r"<[^>]+>", "", t))
    return t


def card_title(title):
    """The title on one line: the title card shows only the first ("Heer ik roep",
    without "toon 1")."""
    return " – ".join(line.strip() for line in title.splitlines() if line.strip())


BREAK = re.compile(rb"[ \t]*<LayoutBreak>\s*(?:<eid>[^<]*</eid>\s*)?<subtype>(?:line|page)</subtype>\s*</LayoutBreak>\n?")
MEASURE = re.compile(rb"<Measure[ >][^\n]*\n(?:[ \t]*<eid>[^<]*</eid>\n)?")


def measures_per_page(mscx, n):
    """The first staff's line and page breaks (MuseScore keeps them there) replaced by a
    page break after every n-th measure, but not after the last."""
    start = mscx.index(b"<Measure", mscx.index(b"<Staff id=\"1\">", mscx.index(b"</Part>")))
    end = mscx.index(b"</Staff>", start)
    staff = BREAK.sub(b"", mscx[start:end])
    heads = list(MEASURE.finditer(staff))
    out, pos = [], 0
    for k, m in enumerate(heads, 1):
        if k % n == 0 and k < len(heads):
            indent = re.match(rb"[ \t]*", staff[m.end():]).group(0)
            out += [staff[pos:m.end()], indent + b"<LayoutBreak>\n" + indent + b"  <subtype>page</subtype>\n"
                    + indent + b"  </LayoutBreak>\n"]
            pos = m.end()
    out.append(staff[pos:])
    return mscx[:start] + b"".join(out) + mscx[end:]


def reflow_style(mss, page, opts):
    """score_style.mss with reflow's page of the video's size, and the options'
    changes, which reflow doesn't make."""
    pw, ph = page
    if opts.staff_scale != 1.0:  # smaller staves, so that a tall system fits the frame
        mss = set_style(mss, "spatium", round(get_style(mss, "spatium", 1.75) * opts.staff_scale, 4))
    if opts.no_indent:  # the first line as wide as the others
        mss = set_style(mss, "enableIndentationOnFirstSystem", 0)
    if opts.lyrics_min_distance is not None:  # more room between syllables
        mss = set_style(mss, "lyricsMinDistance", opts.lyrics_min_distance)
    if opts.side_margin is not None:
        for key in ("pageOddLeftMargin", "pageEvenLeftMargin"):
            mss = set_style(mss, key, opts.side_margin)
    left = get_style(mss, "pageOddLeftMargin", 0.590551) + get_style(mss, "pageEvenLeftMargin", 0.590551)
    for key, value in (("pageWidth", pw), ("pageHeight", ph), ("pagePrintableWidth", round(pw - left, 6)),
                       ("pageEvenTopMargin", opts.top_margin), ("pageEvenBottomMargin", 0),
                       ("pageOddTopMargin", opts.top_margin), ("pageOddBottomMargin", 0),
                       ("pageTwosided", 0), ("showHeader", 0), ("showFooter", 0),
                       ("minSystemDistance", 10), ("maxSystemDistance", 10),
                       ("staffLowerBorder", 5), ("staffUpperBorder", 7)):
        mss = set_style(mss, key, value)
    return mss


def reflow_mscx(data, opts):
    """The score (.mscx bytes) without its title frame and instrument names, as reflow
    shows it, with the options' page breaks."""
    # Reflow hides vertical frames from the layout. The command line can't (it ignores
    # showVerticalFrames in viewsettings.json), so the title frame is removed. The
    # video's title card falls back to the workTitle metadata, so that gets the title
    # frame's text, on one line.
    title = title_text(data)
    data = re.sub(rb"[ \t]*<VBox>.*?</VBox>\n?", b"", data, flags=re.S)
    # reflow also hides instrument names ("Women", "W.")
    data = re.sub(rb"<(longName|shortName)>.*?</\1>", rb"<\1></\1>", data, flags=re.S)
    if opts.system_per_page:  # each of the score's lines on a page of its own
        data = re.sub(rb"(<LayoutBreak>\s*(?:<eid>[^<]*</eid>\s*)?<subtype>)line(</subtype>)",
                      rb"\1page\2", data)
    if opts.measures_per_page:  # N measures a page, whatever the score's own lines
        data = measures_per_page(data, opts.measures_per_page)
    if title is not None:
        data = re.sub(rb'<metaTag name="workTitle">[^<]*</metaTag>',
                      b'<metaTag name="workTitle">' + html.escape(card_title(title), quote=False).encode("utf-8") + b"</metaTag>",
                      data, count=1)
    return data


def reflow_copy(src, dst, page, opts):
    """Write the reflowed copy of the score src to dst."""
    score = Mscz(src)
    if "score_style.mss" not in score.files:
        sys.exit(f"{src}: no score_style.mss in the .mscz")
    style = score.files["score_style.mss"].decode("utf-8")
    score.files["score_style.mss"] = reflow_style(style, page, opts).encode("utf-8")
    score.mscx = reflow_mscx(score.mscx, opts)
    score.write(dst)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("scores", nargs="+")
    ap.add_argument("--out-dir", metavar="DIR", required=True,
                    help="folder for the reflowed copies, which keep the scores' names")
    ap.add_argument("--resolution", default="1080p", choices=HEIGHTS,
                    help="the video's size; give score-video.py the same")
    ap.add_argument("--staff-scale", type=float, default=1.0,
                    help="staff size factor, e.g. 0.75 when a system is taller than the frame")
    ap.add_argument("--top-margin", type=float, default=0.0, metavar="IN",
                    help="page top margin in inches (default 0, as reflow), e.g. 0.18")
    ap.add_argument("--side-margin", type=float, metavar="IN",
                    help="left and right page margins in inches (default: the score's), e.g. 0.2")
    ap.add_argument("--system-per-page", action="store_true",
                    help="turn the score's line breaks into page breaks: each line a page")
    ap.add_argument("--measures-per-page", type=int, metavar="N",
                    help="a page break after every N measures instead of the score's own "
                         "line breaks")
    ap.add_argument("--no-indent", action="store_true",
                    help="no indent before the first system")
    ap.add_argument("--lyrics-min-distance", type=float, metavar="SP",
                    help="least room between two syllables in staff spaces (MuseScore's "
                         "default 0.25), e.g. 1.3")
    args = ap.parse_args()
    page = page_inches(args.resolution)
    os.makedirs(args.out_dir, exist_ok=True)
    for src in args.scores:
        dst = os.path.join(args.out_dir, os.path.basename(src))
        if os.path.exists(dst) and os.path.samefile(dst, src):
            sys.exit(f"{src}: --out-dir is the score's own folder; it would be overwritten")
        reflow_copy(src, dst, page, args)
        print(f"{src} -> {dst}")


if __name__ == "__main__":
    main()
