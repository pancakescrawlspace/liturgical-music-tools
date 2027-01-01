#!/usr/bin/env python3
"""Rebuild the MusicXML, LilyPond source and PDF of church scores from their
.mscz, carrying the hand edits over from the current .ly (see README.md).

usage: tools/rebuild-score.py NAME [NAME ...]

NAME is a score name like cheruvimskaya_kastorskij (or with .mscz), relative
to the repository root; it may be in a subdirectory (znamenny/svete_tihij_znamennyj).
The outputs are NAME.musicxml, NAME.ly and NAME.pdf, next to the score. Scores need time
signatures, hidden ones for free meter: a score without any is refused
(add them with tools/mscz-add-hidden-timesig.py).

Hand edits taken from the current .ly: the \\include of church_style.ily,
the hand-edit comment, the \\header title/subsubtitle, and the line-break
spacer (`{ s4*N \\bar "" }`). Any other "% hand edit:" line makes the
script stop before the .ly is replaced, so redo those by hand. A score
without a .ly yet gets its title and subsubtitle from the score's title
frame: the title text's first line, and its second line if any (like
"toon 1"), which church_style.ily prints to the right of the title. With
title_centered = true under [score] in the score's NAME.toml (written to the
\\header as titlecentered), the title stays centered and the subsubtitle goes
flush right on the same line.

A Subtitle text in the title frame (MuseScore's Subtitle style, centered
below the title) becomes the \\header subtitle, read from the .mscz on
every rebuild; church_style.ily centers it below the title, in bold at 12pt, or at
the size (pt) given by subtitle_size under [score] in the score's NAME.toml
(written to the \\header as subtitlesize). MuseScore doesn't
export it to MusicXML. Its lines (line breaks in the text) stay lines. A Composer text in the title frame becomes the
\\header composer the same way, which church_style.ily prints flush right
below the title (musicxml2ly's own composer, MuseScore's "Composer /
arranger" metadata, is dropped).

With lyrics_size = N under [score] in NAME.toml, the lyrics are N pt instead of the
house style's 14pt (still Helvetica). Likewise title_size = N for the title (written
to the \\header as titlesize), instead of about 17.5pt.

With lyrics_min_distance = N under [score] in NAME.toml, words and hyphens keep at least
N staff spaces between them instead of church_style.ily's 1.6, for large lyrics on a
full line.

With frame_size = N under [score] in NAME.toml, the score's text frames (words that are
not set to music) are N pt instead of 16pt.

With brace = true under [score] in NAME.toml, the staves are joined by a curly brace
instead of musicxml2ly's square bracket, whose tips stick out above and below the
system.

With page_count = N under [score] in NAME.toml, LilyPond fits the score on N pages
(page-count in \\paper), squeezing the space between systems if it must
(as when an indented section start would leave a last line on a page of its own).

With breves_like_halves = true under [score] in NAME.toml, every breve is spaced like a
half note (\\breve*1/4), and so is the note right before it in the same measure (a
quarter as 4*2), with the measure's hidden \\time changed to match: LilyPond spaces by
duration, so a breve otherwise gets room for its full length after it and sits close to
the note before it, and a recitation text under it drifts away from the next words.
All voices must keep
their measures the same length; for free-meter scores, whose time signatures are hidden.

With score_fonts = true under [score] in NAME.toml, the PDF takes the fonts and sizes
of the title, subtitle, composer and lyrics from the .mscz (the title frame's texts, the
score's lyric style) instead of church_style.ily's house style; the font must be one
LilyPond can find (Arial is; MuseScore's own Edwin isn't).

With line_breaks_inside = ["M:K", ...] under [score] in NAME.toml, a line breaks inside
measure M, before its K-th soprano note (mscz-split-measures.py's notation), where a long
free-meter measure doesn't fit a line; the .mscz isn't split.
page_breaks_inside = ["M:K", ...] likewise, for a page break.

System breaks and page breaks in the score (MuseScore's layout breaks) become
\\break / \\pageBreak at the same measures. They are read from the .mscz
itself: MuseScore exports them to MusicXML only with a matching preference.

Section breaks look as in MuseScore: each section after
the first starts on a new line, after a larger gap, with its first system
indented and the measure numbers starting again at 1. As with text frames
(below), the score is repeated once per section, each copy typesetting only its
own measures; LilyPond indents only the first system of a score. Each section
ends with its barline (LilyPond left it out where a copy stops).
With section_indent = false under [score] in NAME.toml, the sections' first
systems aren't indented, like the score's own first system.

A repeat played three or more times without volta brackets gets its count
("3×") above the end repeat, as MuseScore prints it: MuseScore doesn't export
that text to MusicXML, and LilyPond doesn't print repeat counts. Not when
the count equals the number of verses (a strophic song: the numbered verses
already say how often it is sung), nor when the score's NAME.toml has
repeat_count = false under [score].

Lyric syllables underlined in the score mark the stressed syllables; musicxml2ly
writes them as \\markup \\underline, which becomes \\markup \\stressed (a red
underline, see church_style.ily).

Staff text of several lines (an arrow below "l. st.") stays several lines:
musicxml2ly would run them together on one.

A score of several staves whose bottom staff has lyrics gets more room
between systems (system-system-spacing padding 4 instead of LilyPond's 1):
otherwise those lyrics almost touch the next system.

Text frames between the measures (MuseScore's Frame text style, as
transcribe-scan/satb_scan.py writes them for words not set to music) are
printed between the systems at the lyrics' size, line for line: the score is
repeated once per frame, each copy typesetting only its own measures. A frame
in MuseScore's Title style after a measure (a section's own title)
is printed likewise, centered, in the title's font.

After LilyPond, tools/check-pdf-notes.py compares the PDF with the .mscz
(scores it can't read are skipped). A set of scores joined into one PDF (the
eight tones of a melody, say, one per page) is declared in rebuild.toml in the
repository's root, one [[join]] table per set:

    [[join]]
    scores = "FOLDER/NAME_t{}"        # {} stands for each of the numbers
    numbers = [1, 2, 3, 4, 5, 6, 7, 8]  # optional; 1 to 8 if left out
    pdf = "FOLDER/NAME_all.pdf"

When any score of a set is rebuilt, its PDF is joined again (with qpdf), in the
order of the numbers.

A score that has a NAME_analysis.pdf (the harmony under every chord, see
tools/analyse-harmony.py) gets a new one.

Exit status: 0 done, 1 a note check found differences, 2 a step failed.
"""
import html, math, os, re, subprocess, sys, tempfile, tomllib
import xml.etree.ElementTree as ET
from fractions import Fraction
from mscz import DURATIONS, MSCORE, Mscz, dotted

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
COMMENT = ("% hand edits after conversion: the \\include above and the \\header title/subtitle "
           "(replacing musicxml2ly's title and composer)")
SPACER = re.compile(r'( *% hand edit: allow a line break[^\n]*\n *\{ s4\*\d+ \\bar "" \}\n)')
FIRST_MUSIC = re.compile(r"^(\w+) =\s*\\relative [^{]*\{", re.M)



def join_sets():
    """The sets of scores joined into one PDF, from rebuild.toml's [[join]] tables (see the
    docstring): [(pattern, numbers, pdf)]."""
    path = os.path.join(ROOT, "rebuild.toml")
    if not os.path.exists(path):
        return []
    with open(path, "rb") as f:
        cfg = tomllib.load(f)
    return [(j["scores"], j.get("numbers", list(range(1, 9))), j["pdf"]) for j in cfg.get("join", [])]


class Failed(Exception):
    pass


def run(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def problems(stderr, tool, harmless=None):
    """Print the warnings and errors in a tool's output, but those matching harmless."""
    for line in stderr.splitlines():
        if re.search(r"warn|error", line, re.I) and not (harmless and re.search(harmless, line)):
            print(f"  {tool}: {line}")


# ---------------------------------------------------------------- the .mscz
def frame_lines(root, style):
    """The lines of the title frame's text in a style ("title", "subtitle",
    "composer"), without formatting, or None."""
    for t in root.iter("Text"):
        if t.findtext("style") == style:
            raw = ET.tostring(t.find("text"), encoding="unicode")
            raw = re.sub(r"^<text>|</text>\s*$", "", raw.strip())
            lines = [" ".join(html.unescape(re.sub(r"<[^>]+>", "", p)).split())
                     for p in re.split(r"<br\s*/>", raw)]
            lines = [line for line in lines if line]
            if lines:
                return lines
    return None


# the style names of the title frame's texts, for their fonts in score_style.mss
FRAME_STYLES = {"title": "title", "subtitle": "subTitle", "composer": "composer"}


def score_style(name):
    """{style name: value} from the score's score_style.mss."""
    mss = Mscz(name + ".mscz").files.get("score_style.mss")
    if mss is None:
        raise Failed(f"{name}.mscz has no score_style.mss")
    return {el.tag: el.text for el in ET.fromstring(mss).find("Style")}


def font_name(face, bold, italic):
    """A font name for LilyPond (Pango): "Arial", "Arial Bold", "Arial Bold Italic"."""
    return face + (" Bold" if bold else "") + (" Italic" if italic else "")


def frame_font(root, style, field):
    """(font name, size in pt) of the title frame's text in a style ("title", ...), as
    MuseScore draws it: the text's own font tags first, then the text element's
    properties, then the score's style. None if the score has no such text."""
    for t in root.iter("Text"):
        if t.findtext("style") != field:
            continue
        raw = ET.tostring(t.find("text"), encoding="unicode")
        face = re.search(r'<font face="([^"]+)"', raw)
        size = re.search(r'<font size="([^"]+)"', raw)
        flags = int(style.get(FRAME_STYLES[field] + "FontStyle") or 0)
        bold = "<b>" in raw or t.findtext("bold") == "1" or bool(flags & 1)
        italic = "<i>" in raw or t.findtext("italic") == "1" or bool(flags & 2)
        face = face.group(1) if face else t.findtext("family") or style[FRAME_STYLES[field] + "FontFace"]
        size = size.group(1) if size else t.findtext("size") or style[FRAME_STYLES[field] + "FontSize"]
        return font_name(face, bold, italic), float(size)
    return None


def first_staff(root):
    return root.find("Score").find("Staff")


def layout_breaks(root):
    """{measure index (0-based): "\\break" or "\\pageBreak"} from the score's first staff;
    a section break is a \\break (see section_ends)."""
    out = {}
    for i, m in enumerate(first_staff(root).findall("Measure")):
        for b in m.findall("LayoutBreak"):
            kind = b.findtext("subtype")
            if kind in ("line", "section"):
                out.setdefault(i, "\\break")
            elif kind == "page":
                out[i] = "\\pageBreak"
    return out


def section_ends(root):
    """Indices (0-based) of the measures with a section break, but the last measure."""
    measures = first_staff(root).findall("Measure")
    return [i for i, m in enumerate(measures[:-1])
            if any(b.findtext("subtype") == "section" for b in m.findall("LayoutBreak"))]


def irregular(root):
    """Indices (0-based) of the measures excluded from the measure count: the second halves
    of measures split by tools/mscz-split-measures.py (or by hand in MuseScore)."""
    return {i for i, m in enumerate(first_staff(root).findall("Measure"))
            if m.findtext("irregular") == "1"}


class TitleLines(list):
    """The lines of a title frame after a measure (a section's title), not a text frame's."""


def text_frames(root):
    """[(k, lines)]: the text frames (MuseScore's "Frame" text style) of the first staff,
    each after its k-th measure, and the titles there (MuseScore's "Title" style, as
    TitleLines); not the title frame before the first measure."""
    out, k = [], 0
    for el in first_staff(root):
        if el.tag == "Measure":
            k += 1
        elif el.tag == "VBox" and k:
            for t in el.findall("Text"):
                if t.findtext("style") in ("frame", "title"):
                    text = "".join(t.find("text").itertext())
                    lines = text.split("\n")
                    out.append((k, TitleLines(lines) if t.findtext("style") == "title" else lines))
    return out


# ---------------------------------------------------------------- the .ly
def block_end(text, start):
    """The index just past the "}" that closes a block whose "{" is right before start."""
    depth, i = 1, start
    while depth:
        depth += text[i] == "{"
        depth -= text[i] == "}"
        i += 1
    return i


def header_value(lines, column):
    """A \\header value: a string for one line, else a markup column of the lines."""
    quoted = ['"' + line.replace('"', '\\"') + '"' for line in lines]
    return quoted[0] if len(quoted) == 1 else f"\\markup \\{column} {{ {' '.join(quoted)} }}"


def splice(new, old, root, name):
    """Apply the hand edits to fresh musicxml2ly output: copied from the old .ly, or made
    from the title frame."""
    if old is not None:
        inc = re.search(r'\\include "church_style.ily"\n', old)
        com = re.search(r"% hand edits after conversion:.*\n", old)
        if not inc or not com:
            raise Failed(f"{name}.ly doesn't use church_style.ily: not made by this script, "
                         "so it is left as it is")
        inc, com = inc.group(0), com.group(0)
        fields = dict(re.findall(r'^\s*(title|subsubtitle)\s*=\s*("[^"]*")', old, re.M))
    else:
        lines = frame_lines(root, "title")
        if not lines:
            raise Failed(f"no title frame in {name}.mscz")
        title, subsub = lines[0], (lines[1] if len(lines) > 1 else None)
        print(f"  no .ly yet: title {title!r}" + (f", subsubtitle {subsub!r}" if subsub else ""))
        inc, com = '\\include "church_style.ily"\n', COMMENT + "\n"
        fields = {"title": f'"{title}"', **({"subsubtitle": f'"{subsub}"'} if subsub else {})}
    for field, column in (("subtitle", "center-column"), ("composer", "right-column")):
        lines = frame_lines(root, field)
        if lines:
            fields[field] = header_value(lines, column)
    if score_config(name).get("score_fonts"):
        style = score_style(name)
        for field in FRAME_STYLES:
            font = frame_font(root, style, field)
            if font and field in fields:
                fields[field + "font"] = f'"{font[0]}"'
                fields[field + "size"] = f"{font[1]:g}"
    size = score_config(name).get("subtitle_size")
    if size is not None and "subtitle" in fields:
        fields["subtitlesize"] = str(size)
    size = score_config(name).get("title_size")
    if size is not None:
        if score_config(name).get("score_fonts"):
            print("  title_size is ignored with score_fonts = true (the score's own size is used)")
        else:
            fields["titlesize"] = str(size)
    if score_config(name).get("title_centered") and "subsubtitle" in fields:
        fields["titlecentered"] = "##t"
    version = re.search(r'\\version "[^"]*"\n', new).group(0)
    new = new.replace(version, version + inc, 1)
    conv = re.search(r"% automatically converted by musicxml2ly from .*\n", new).group(0)
    new = new.replace(conv, conv + com, 1)
    # musicxml2ly's title ("Untitled score"), subtitle and composer lines, in 2.24 or 2.26
    # layout (a one-word title is written without quotes); its subtitle is the score's
    # movement title (metadata, in a score that was once imported from MusicXML:
    # alleluia_begrafenis), not the title frame's Subtitle text
    generated = re.search(r'^([ \t]*)title\s*=\s*(?:"[^"]*"|\S+)\n(?:[ \t]*(?:subtitle|composer)\s*=\s*(?:"[^"]*"|\S+)\n)*', new, re.M)
    if not generated:
        raise Failed("musicxml2ly output has no title/composer to replace")
    ind = generated.group(1)
    head = "".join(f"{ind}{k} = {v}\n" for k, v in fields.items())
    new = new.replace(generated.group(0), head, 1)
    if old is not None:
        m = SPACER.search(old)
        if m:  # line-break spacer just before the first voice
            anchor = '\\context Voice = "PartPOneVoiceOne"'
            i = new.rindex("\n", 0, new.index(anchor)) + 1
            new = new[:i] + m.group(1) + new[i:]
        missing = set(re.findall(r"% hand edit:[^\n]*", old)) - set(re.findall(r"% hand edit:[^\n]*", new))
        if missing:
            raise Failed("hand edits this script can't carry over; redo them by hand:\n    "
                         + "\n    ".join(sorted(missing)))
    return new


def repeat_counts(ly, show=True):
    """Add \\textEndMark "N×" at the end of each `\\repeat volta N { ... }` with N >= 3
    and no \\alternative, in the first music variable only (a mark is score-wide).
    Skipped when N is the number of verses of that voice, or when the score's
    NAME.toml says repeat_count = false under [score]."""
    if not show:
        return ly
    first = FIRST_MUSIC.search(ly)
    if not first:
        return ly
    verses = len(re.findall(rf"^{first.group(1)}Lyrics\w+ =", ly, re.M))
    start, i = first.end(), block_end(ly, first.end())
    body = ly[start:i]
    out, pos = [], 0
    for m in re.finditer(r"\\repeat volta (\d+) \{", body):
        if int(m.group(1)) < 3 or int(m.group(1)) == verses:
            continue
        j = block_end(body, m.end())
        close = j - 1  # the repeat's closing brace
        if "\\alternative" in body[m.end():close] or re.match(r"\s*\\alternative", body[j:]):
            continue  # volta brackets show the count
        out += [body[pos:close], f'\\textEndMark "{m.group(1)}×" ']
        pos = close
    out.append(body[pos:])
    return ly[:start] + "".join(out) + ly[i:]


def script(ly, var):
    """The script most letters of a lyric variable are in: Latin, Cyrillic or Greek."""
    body = re.search(rf"^{var} = \\lyricmode \{{\n(.*?)\n\}}", ly, re.M | re.S).group(1)
    # without the \set lines: their property names would outweigh a short Greek or
    # Cyrillic text (a four-measure score was counted as Latin)
    body = re.sub(r"\\set\s+\S+\s*=\s*\S+", "", body)
    letters = re.findall(r"[^\W\d_]", re.sub(r"\\[A-Za-z]+|#\S*", "", body))
    count = lambda lo, hi: sum(lo <= c <= hi for c in letters)
    cyrillic, greek = count("\u0400", "\u04ff"), count("\u0370", "\u03ff") + count("\u1f00", "\u1fff")
    return max((len(letters) - cyrillic - greek, "Latin"), (cyrillic, "Cyrillic"), (greek, "Greek"))[1]


def stanza_numbers(ly):
    """Number the verses ("1.", "2.", ...) of each voice that has more than one;
    musicxml2ly 2.26 no longer writes \\set stanza (2.24 did, for every verse).
    Lyric lines in different scripts (Slavonic and its translation, a
    transliteration and the Greek) are one text in two languages, not verses: no numbers."""
    if "\\set stanza" in ly:
        return ly
    lyrics = re.findall(r'\\new Lyrics \\lyricsto "(\w+)" \{\s*\\(\w+)', ly)
    per_voice = {}
    for voice, var in lyrics:
        per_voice.setdefault(voice, []).append(var)
    for voice, vars_ in per_voice.items():
        if len(vars_) < 2 or len({script(ly, var) for var in vars_}) > 1:
            continue
        for n, var in enumerate(vars_, 1):
            ly = re.sub(rf'(\\new Lyrics \\lyricsto "{voice}" \{{\s*)\\{var}\b',
                        rf'\g<1>\\set stanza = "{n}." \\{var}', ly, count=1)
    return ly


def lyric_fonts(ly, root, name):
    """With score_fonts = true under [score] in the score's NAME.toml: each lyric line in
    the score's lyric font and size (MuseScore's odd and even lines: verses 1, 3, ... and
    2, 4, ... of a voice), instead of church_style.ily's Helvetica 14pt. A size that
    follows the staff size in MuseScore ("spatium dependent", the default) keeps its size
    relative to the staff here; a fixed one is corrected for the difference in staff
    space (MuseScore's spatium, LilyPond's 5pt)."""
    if not score_config(name).get("score_fonts"):
        return ly
    style = score_style(name)
    for el in root.iter("Lyrics"):
        if any(el.find(tag) is not None for tag in ("family", "size", "bold", "italic")) \
                or "<font " in ET.tostring(el, encoding="unicode"):
            print("  score_fonts: a lyric syllable has a font of its own; "
                  "the PDF uses the style's lyric font")
            break
    spatium_pt = float(style["spatium"]) * 72 / 25.4
    def setting(parity):
        flags = int(style.get(f"lyrics{parity}FontStyle") or 0)
        font = font_name(style[f"lyrics{parity}FontFace"], flags & 1, flags & 2)
        pt = float(style[f"lyrics{parity}FontSize"])
        if style.get(f"lyrics{parity}FontSpatiumDependent") == "0":
            pt *= 5 / spatium_pt
        steps = 6 * math.log2(pt / 11)   # font-size 0 is 11pt; a step is 2^(1/6)
        return (f'\\with {{ \\override LyricText.font-name = "{font}" '
                f"\\override LyricText.font-size = #{steps:.3f} }} ")
    count = {}
    def fix(m):
        n = count[m.group(1)] = count.get(m.group(1), 0) + 1
        return "\\new Lyrics " + setting("Odd" if n % 2 else "Even") + m.group(0)[len("\\new Lyrics "):]
    return re.sub(r'\\new Lyrics \\lyricsto "(\w+)"', fix, ly)


def lyrics_size(ly, name):
    """With lyrics_size = N under [score] in the score's NAME.toml: all lyrics at N pt
    instead of church_style.ily's 14pt, in the house font; with lyrics_min_distance = N,
    at least N staff spaces between words instead of its 1.6. Not with score_fonts, which
    takes the size from the score itself."""
    config = score_config(name)
    pt, distance = config.get("lyrics_size"), config.get("lyrics_min_distance")
    if pt is None and distance is None:
        return ly
    if config.get("score_fonts"):
        print("  lyrics_size and lyrics_min_distance are ignored with score_fonts = true "
              "(the score's own size is used)")
        return ly
    overrides = []
    if pt is not None:   # font-size 0 is 11pt; a step is 2^(1/6)
        overrides.append(f"\\override LyricText.font-size = #{6 * math.log2(pt / 11):.3f}")
    if distance is not None:
        overrides += [f"\\override {grob}.minimum-distance = #{distance}"
                      for grob in ("LyricSpace", "LyricHyphen")]
    return ly.replace('\\new Lyrics \\lyricsto "',
                      f'\\new Lyrics \\with {{ {" ".join(overrides)} }} \\lyricsto "')


def line_breaks(ly, root):
    """Put the score's layout breaks into the first music variable, and keep the measure
    numbers of split measures. musicxml2ly ends every measure but the last with a "% N"
    comment, except the first half of a split measure (before an excluded one), which ends
    with an invisible barline (\\bar "") without a comment; the k-th end ends measure k.
    LilyPond counts the second half as a measure of its own, so its number is set back to
    that of the first half (\\set Score.currentBarNumber). After a section break the
    numbers start again at 1, as in MuseScore. A pickup (a first measure out of the count)
    has no end comment after its \\partial, so there the k-th
    end ends measure k + 1."""
    breaks, skip, sections = layout_breaks(root), irregular(root), set(section_ends(root))
    pickup = int(0 in skip)
    skip.discard(0)   # a first measure out of the count is a pickup, not a second half
    if not breaks and not skip:
        return ly
    first = FIRST_MUSIC.search(ly)
    start, i = first.end(), block_end(ly, first.end())
    body = ly[start:i]
    end = r'% \d+[ \t]*\n' + (r'|\\bar\s+""(?![ \t]*%)' if skip else "")
    ends = list(re.finditer(end, body))
    number, numbers = -pickup, []   # the measure number shown, per measure index
    for k in range(len(ends) + 1 + pickup):
        number += k not in skip
        numbers.append(number)
        if k in sections:
            number = 0
    for k in sorted(set(breaks) | {k - 1 for k in skip}, reverse=True):
        if not 0 <= k - pickup < len(ends):
            continue  # a break after the last measure changes nothing (nor one after a pickup)
        end = ends[k - pickup]
        text = ""
        if k in breaks:
            text += breaks[k] + " "
        if k + 1 in skip:
            text += f"\\set Score.currentBarNumber = #{numbers[k]} "
        elif k in sections:
            text += "\\set Score.currentBarNumber = #1 "
        if end.group(0).startswith("%"):
            body = body[:end.start()] + text + body[end.start():]
        else:   # after the invisible barline
            body = body[:end.end()] + " " + text.rstrip() + body[end.end():]
    rest = ly[i:]
    if sections:   # musicxml2ly's checks (every tenth measure) count on through the sections,
        # in every voice's variable (the breaks go only into the first)
        renumber = lambda text: re.sub(r"\\barNumberCheck #(\d+)",
                                       lambda m: f"\\barNumberCheck #{numbers[int(m.group(1)) - 1]}", text)
        body, rest = renumber(body), renumber(rest)
    return ly[:start] + body + rest


def breaks_inside(ly, root, name):
    """Line breaks inside measures, from line_breaks_inside = ["M:K", ...] under [score] in
    NAME.toml: a break in measure M before its K-th note in the soprano (voice 1 of the
    top staff), both counted from 1 as tools/mscz-split-measures.py counts them (rests
    count as notes). They go into a spacer before the first voice, as \\bar "" \\break,
    so a long free-meter measure that doesn't fit a line breaks there while the .mscz
    keeps it one measure (a 24/4 measure, say).
    Those of page_breaks_inside, in the same notation, become \\pageBreak
    (pages that turn within a phrase, as in a source).

    LilyPond would carry an accidental on past the break to the end of the measure, so a
    new line would start with G#s printed as plain Gs. So
    at the break every staff's accidentals that differ from its key signature are
    invalidated (a spacer before the first voice of each staff), as LilyPond does at a
    clef change: the next note on such a line or space shows its accidental whatever it
    is, the G# again, or the natural that cancels it, which the measure still needs
    (an alto's F#s before the break, F after it). Earlier these
    accidentals went back to the key signature, as after a barline, and that natural
    was left out."""
    kinds = [(spec, key, command) for key, command in (("line_breaks_inside", "\\break"),
                                                       ("page_breaks_inside", "\\pageBreak"))
             for spec in score_config(name).get(key, [])]
    if not kinds:
        return ly
    def length(el):
        if el.findtext("durationType") == "measure":
            return Fraction(el.findtext("duration"))
        return dotted(DURATIONS[el.findtext("durationType")], int(el.findtext("dots") or 0))
    starts, sig, pos, n = {}, None, Fraction(0), 0   # measure number -> (start, measure)
    for meas in first_staff(root).findall("Measure"):
        ts = meas.find("voice/TimeSig")
        if ts is not None:
            sig = Fraction(int(ts.findtext("sigN")), int(ts.findtext("sigD")))
        if meas.findtext("irregular") != "1":
            n += 1
            starts.setdefault(n, (pos, meas))
        pos += Fraction(meas.get("len")) if meas.get("len") else sig
    moments = []
    for spec, key, command in kinds:
        m = re.fullmatch(r"(\d+):(\d+)", spec)
        if not m or int(m.group(1)) not in starts:
            raise Failed(f"{key}: {spec!r} isn't M:K with M a measure of the score")
        number, k = int(m.group(1)), int(m.group(2))
        start, meas = starts[number]
        notes = [c for c in meas.find("voice") if c.tag in ("Chord", "Rest")]
        if not 1 < k <= len(notes):
            raise Failed(f"{key}: m{number} has {len(notes)} notes in the soprano, "
                         f"no break before note {k}")
        moments.append((start + sum(length(c) for c in notes[:k - 1]), command))
    restate = "\\restateAccidentals"
    definition = ("% line_breaks_inside: a staff's accidentals that differ from its key signature\n"
                  "% invalidated, as at a clef change, so that after a line break inside a\n"
                  "% measure the next note there shows its accidental again, or the natural\n"
                  "restateAccidentals = \\applyContext #(lambda (c)\n"
                  "  (invalidate-alterations (ly:context-find c 'Staff)))\n\n")
    skips, prev = [], Fraction(0)
    for at, command in sorted(moments):
        q = (at - prev) * 4   # in quarters
        skips.append((f"s4*{q.numerator}" + (f"/{q.denominator}" if q.denominator != 1 else ""), command))
        prev = at
    top = '\\context Voice = "PartPOneVoiceOne"'
    firsts = [m.start() for m in re.finditer(r'\\context Voice = "PartP\w+?VoiceOne"', ly)]
    for at in reversed(firsts):   # every staff's first voice, from the end so offsets hold
        i = ly.rindex("\n", 0, at) + 1
        if ly.startswith(top, at):
            line = ("".join(f"                    % {key} in {os.path.basename(name)}.toml: "
                            + ", ".join(spec for spec, k, _ in kinds if k == key) + "\n"
                            for key in dict.fromkeys(k for _, k, _ in kinds)) + "                    { "
                    + " ".join(f'{s} \\bar "" {command} {restate}' for s, command in skips) + " }\n")
        else:
            line = ("                    % line_breaks_inside: this staff's accidentals again after the breaks\n"
                    "                    { " + " ".join(f"{s} {restate}" for s, _ in skips) + " }\n")
        ly = ly[:i] + line + ly[i:]
    i = ly.index("% The score definition") if "% The score definition" in ly else ly.index("\\score {")
    return ly[:i] + definition + ly[i:]


def stressed_syllables(ly):
    """Lyric syllables underlined in the score (stressed syllables) come out of
    musicxml2ly as \\markup \\underline; make them \\markup \\stressed, the red
    underline from church_style.ily."""
    def fix(m):
        return re.sub(r"\\markup(\s+)\\underline\b", r"\\markup\1\\stressed", m.group(0))
    return re.sub(r"^\w+ = \\lyricmode \{\n.*?\n\}", fix, ly, flags=re.M | re.S)


def text_lines(ly, musicxml):
    """Staff text with line breaks ("l. st." with an arrow below, in
    melody outlines): MuseScore exports each line as its own <words>,
    the earlier ones ending in a newline, and musicxml2ly runs them together as
    \\markup \\concat { "l. st. " "↓" }. Make that a left-aligned column of the
    lines again, as in MuseScore."""
    texts = set()
    for dt in ET.parse(musicxml).iter("direction-type"):
        words = [w.text or "" for w in dt.findall("words")]
        if len(words) > 1 and any(w.endswith("\n") for w in words[:-1]):
            texts.add(tuple(w.strip() for w in words))
    def fix(m):
        parts = tuple(s.strip() for s in re.findall(r'"([^"]*)"', m.group(1)))
        if parts not in texts:
            return m.group(0)
        return "\\markup \\left-column { " + " ".join(f'"{p}"' for p in parts) + " }"
    # musicxml2ly wraps long lines, also inside the markup
    return re.sub(r'\\markup\s+\\concat\s*\{\s*((?:"[^"]*"\s*)+)\}', fix, ly)


def repeat_after_double_bar(ly):
    """A double bar right before a repeat (MusicXML gives both) hides the repeat's
    start sign; LilyPond's ".|:-||" is both: "||" at the end of a line and ".|:"
    at the start of the next, "||.|:" within a line."""
    return re.sub(r'\\bar "\|\|"(?=(?:\s|\\break|%[^\n]*)*\\repeat volta)', r'\\bar ".|:-||"', ly)


def measure_lengths(musicxml):
    """The length of each measure of the first part in quarters (Fractions)."""
    part = ET.parse(musicxml).getroot().find("part")
    div, out = 1, []
    for m in part.findall("measure"):
        pos = end = 0
        for el in m:
            if el.tag == "attributes" and el.findtext("divisions"):
                div = int(el.findtext("divisions"))
            elif el.tag == "backup":
                pos -= int(el.findtext("duration"))
            elif el.tag == "forward":
                pos += int(el.findtext("duration"))
            elif el.tag == "note" and el.find("chord") is None and el.findtext("duration"):
                pos += int(el.findtext("duration"))
            end = max(end, pos)
        out.append(Fraction(end, div))
    return out


def numbered_through(musicxml, path):
    """A copy of the MusicXML at path with each part's measures numbered 1, 2, 3, ...:
    after a section break MuseScore starts the numbers again at 1, and musicxml2ly then
    leaves out the "% N" comments that line_breaks needs."""
    text = open(musicxml).read()
    def part(m):
        n = iter(range(1, 100000))
        return re.sub(r'<measure number="[^"]*"', lambda _: f'<measure number="{next(n)}"', m.group(0))
    with open(path, "w") as f:
        f.write(re.sub(r"<part id=.*?</part>", part, text, flags=re.S))
    return path


def split_scores(ly, musicxml, frames, sections, section_indent=True, frame_size=16):
    """Text frames between the systems, and section breaks: LilyPond prints a markup only
    between scores, and indents only a score's first system, so the score is repeated once
    for every frame and section, each copy typesetting only its own measures
    (Score.skipTypesetting from a spacer in the first staff).

    A frame's lines go as a markup between the copies, at 16pt (frame_size, from
    NAME.toml): at the lyrics' 14pt a block of text reads smaller than the syllables
    spread under the notes. The space
    around the markup doesn't stretch, so the text stays with the music when LilyPond
    fills the page.

    A copy that starts a new section has its first system indented by 5 staff spaces
    and a larger gap above it (padding 4 instead of the 1 between systems), as MuseScore
    shows a section break (not with section_indent=False, from NAME.toml);
    the gap stretches like the others when LilyPond fills the page.

    LilyPond prints no barline where typesetting stops, so a copy that ends a section
    would end without the barline MuseScore shows there (and check-pdf-notes.py would
    count one measure too few). A grace spacer at the section's end, taking no room,
    makes the barline: it comes before the grace, which is still typeset.

    In a score whose time signatures are all hidden (free meter), a copy that starts where the
    time signature doesn't change would show the one in force there, which LilyPond prints
    where typesetting resumes (6/1 at a third section, as long as the measure before):
    each staff hides it there.

    After a frame that follows the last measure there is no further copy, and the copy
    before it runs to the end, so that it keeps the final barline. (A copy without a
    measure of its own made LilyPond 2.26 stop now and then on an assertion in
    page-breaking.cc, line_divisions_rec: 4 runs out of 12 for one score.)"""
    # (measures before the split, the frame's lines or None for a section break)
    splits = dict((k + 1, None) for k in sections)
    splits.update(frames)
    if not splits:
        return ly
    splits = sorted(splits.items())
    starts = {k + 1 for k in sections}   # measure counts before a section
    lengths = measure_lengths(musicxml)
    at = [sum(lengths[:k]) for k, _ in splits]
    start = ly.index("\\score {")
    i = block_end(ly, ly.index("{", start) + 1)
    score = ly[start:i]
    anchor = re.search(r"\\context Staff <<\n", score)
    free_meter = ly.count("\\time ") == ly.count("\\omit Staff.TimeSignature \\time ")
    skip = lambda q: f"s4*{q.numerator}/{q.denominator}"
    end_bar = ("\\grace { \\once \\override Score.BarLine.space-alist.next-note = #'(fixed-space . 0) "
               "\\once \\override Score.GraceSpacing.spacing-increment = #0 "
               "\\once \\override Score.GraceSpacing.shortest-duration-space = #0 s16 }")
    def copy(a, b, section=False, ends_section=False):
        sp = ["\\omit Score.StaffEllipsis"]   # LilyPond's "..." where typesetting is cut
        if a:
            sp += ["\\set Score.skipTypesetting = ##t", skip(a), "\\set Score.skipTypesetting = ##f"]
        if b is not None:
            sp += [skip(b - (a or 0))] + ([end_bar] if ends_section else []) + ["\\set Score.skipTypesetting = ##t"]
        line = "        { " + " ".join(sp) + " }   % the measures of this copy\n"
        out = score[:anchor.end()] + line + score[anchor.end():]
        if a and free_meter:   # no time signature where this copy starts
            hide = f"        {{ {skip(a)} \\once \\omit Staff.TimeSignature }}   % free meter: no time signature where this copy starts\n"
            out = re.sub(r"\\context Staff <<\n", lambda m: m.group(0) + hide, out)
        if section and section_indent:   # a new section: its first system indented, as in MuseScore
            indent = "  \\layout { indent = 8.75\\mm }   % a new section (5 staff spaces)\n"
            if "\n  \\layout {}\n" in out:
                out = out.replace("\n  \\layout {}\n", "\n" + indent, 1)
            else:
                out = out[:-1] + indent + "}"
        return out
    def markup(lines):
        if isinstance(lines, TitleLines):   # a section's title: centered, as the score's own
            return "\\markup \\column {\n" + "".join(
                '  \\fill-line { \\title-font "' + line.replace("\\", "\\\\").replace('"', '\\"') + '" }\n'
                for line in lines if line.strip()) + "}\n"
        rows = [("\\vspace #0.4" if not line.strip() else
                 '\\line { "' + line.replace("\\", "\\\\").replace('"', '\\"') + '" }') for line in lines]
        # baseline-skip in staff spaces, not scaled by \abs-fontsize (set inside it): 3.6 at
        # 16pt is about 1.1 times the font size; \abs-fontsize's own (about 1.4 times) let a
        # frame push one system onto a page of its own
        return (f"\\markup \\abs-fontsize #{frame_size:g} "
                f"\\override #'(baseline-skip . {3.6 * frame_size / 16:.3g}) \\column {{\n  "
                + "\n  ".join(rows) + "\n}\n")
    # score-markup: last system to the text; markup-system: the text (or the title) to the
    # next system; score-system: the end of a section to the next; in staff spaces
    paper = ["\\paper {"]
    if frames:
        paper += ["  score-markup-spacing = #'((basic-distance . 4) (padding . 1) (stretchability . 0))",
                  "  markup-system-spacing = #'((basic-distance . 4) (padding . 1) (stretchability . 0))"]
    if sections:
        paper += ["  score-system-spacing = #'((basic-distance . 12) (minimum-distance . 8) (padding . 4) (stretchability . 60))"]
    parts, prev, prev_k = ["\n".join(paper) + "\n}\n"], None, 0
    for (k, lines), b in zip(splits, at):
        parts.append(copy(prev, b if k < len(lengths) else None, prev_k in starts, k in starts))
        if lines is not None:
            parts.append(markup(lines))
        prev, prev_k = b, k
    if prev_k < len(lengths):
        parts.append(copy(prev, None, prev_k in starts))
    return ly[:start] + "\n".join(parts) + ly[i:]


def bottom_lyrics_spacing(ly, root):
    """More room between systems when the bottom staff of a score of several staves has
    lyrics (every staff has its verses): LilyPond's default padding, one
    staff space, then leaves the lyrics almost touching the next system. Not in
    church_style.ily, where it gave many PDFs a page more."""
    staves = root.find("Score").findall("Staff")
    if len(staves) < 2 or staves[-1].find(".//Lyrics") is None:
        return ly
    paper = ("% added by tools/rebuild-score.py: lyrics under the bottom staff\n"
             "\\paper { system-system-spacing.padding = #4 }\n\n")
    i = ly.index("\\header {")
    return ly[:i] + paper + ly[i:]


DURATION = re.compile(r"(?<=[a-zA-Z',>])(\\breve|\\longa|128|64|32|16|8|4|2|1)(\.*)(?![\d*])")
MUSIC_VAR = re.compile(r"^(\w+) = \\relative [^{]*\{\n(.*?)^\}", re.M | re.S)
TIME = re.compile(r"(\\once \\omit Staff\.TimeSignature )?\\time (\d+)/(\d+)")


def length(token, dots):
    """A duration token's length in quarter notes."""
    base = {"\\longa": Fraction(16), "\\breve": Fraction(8)}.get(token) or Fraction(4, int(token))
    return base * (2 - Fraction(1, 2 ** len(dots)))


def time_of(q):
    """A hidden \\time for a measure of q quarter notes."""
    d = 4 * q.denominator
    return f"\\once \\omit Staff.TimeSignature \\time {q.numerator}/{d}"


def breves_like_halves(ly, musicxml, name):
    """breves_like_halves = true under [score] in NAME.toml (see above)."""
    if not score_config(name).get("breves_like_halves"):
        return ly
    lengths = measure_lengths(musicxml)
    half = Fraction(2)
    new_lengths = {}   # measure index: its new length, the same in every voice
    out, pos = [], 0
    for var in MUSIC_VAR.finditer(ly):
        body = var.group(2)
        # measures: musicxml2ly ends each but the last with "| % N"
        parts = re.split(r"(\|[ \t]*%[ \t]*\d+[ \t]*\n)", body)
        measures, seps = parts[0::2], parts[1::2]
        if len(measures) != len(lengths):
            raise Failed(f"breves_like_halves: {var.group(1)} has {len(measures)} measures, "
                         f"the MusicXML {len(lengths)}")
        for k, m in enumerate(measures):
            durs = list(DURATION.finditer(m))
            if not any(d.group(1) == "\\breve" for d in durs):
                continue
            edits, new = {}, lengths[k]
            for j, d in enumerate(durs):
                if d.group(1) != "\\breve" or d.group(2):
                    continue
                edits[j] = "\\breve*1/4"
                new -= length("\\breve", "") - half
                if j and durs[j - 1].group(1) != "\\breve" and j - 1 not in edits:
                    q = length(durs[j - 1].group(1), durs[j - 1].group(2))
                    if q != half:
                        f = half / q
                        edits[j - 1] = durs[j - 1].group(0) + f"*{f.numerator}" + (f"/{f.denominator}" if f.denominator > 1 else "")
                        new += half - q
            if new_lengths.setdefault(k, new) != new:
                raise Failed(f"breves_like_halves: the voices' breves don't line up in measure {k + 1}")
            for j in sorted(edits, reverse=True):
                m = m[:durs[j].start()] + edits[j] + m[durs[j].end():]
            t = TIME.search(m)
            if t and not m[:t.start()].strip().replace("\\clef", "").strip(' "abcdefghijklmnopqrstuvwxyz'):
                m = m[:t.start()] + time_of(new) + m[t.end():]
            else:   # the time signature comes from an earlier measure
                lead = re.match(r"\s*", m).end()
                m = m[:lead] + time_of(new) + " " + m[lead:]
            if k + 1 < len(measures) and not TIME.search(measures[k + 1]):
                lead = re.match(r"\s*", measures[k + 1]).end()
                measures[k + 1] = measures[k + 1][:lead] + time_of(lengths[k + 1]) + " " + measures[k + 1][lead:]
            measures[k] = m
        body = "".join(x for pair in zip(measures, seps + [""]) for x in pair)
        out += [ly[pos:var.start(2)], body]
        pos = var.end(2)
    return "".join(out) + ly[pos:]


def brace(ly, name):
    """brace = true under [score] in NAME.toml: the staff group's brace instead of its
    bracket (musicxml2ly writes \\new StaffGroup, which LilyPond brackets)."""
    if not score_config(name).get("brace"):
        return ly
    new, n = re.subn(r"\\new StaffGroup <<",
                     lambda m: "\\new StaffGroup \\with { systemStartDelimiter = #'SystemStartBrace } <<", ly)
    if not n:
        raise Failed("brace = true, but the .ly has no \\new StaffGroup")
    return new


def page_count(ly, name):
    """page_count = N under [score] in NAME.toml: the score on N pages."""
    n = score_config(name).get("page_count")
    if not n:
        return ly
    paper = ("% added by tools/rebuild-score.py: page_count in the score's .toml\n"
             f"\\paper {{ page-count = {int(n)} }}\n\n")
    i = ly.index("\\header {")
    return ly[:i] + paper + ly[i:]


def score_config(name):
    """The [score] table of the score's NAME.toml (the file also holds its video
    config), or {}."""
    path = name + ".toml"
    if not os.path.exists(path):
        return {}
    with open(path, "rb") as f:
        return tomllib.load(f).get("score", {})


def hand_edits(ly, old, root, name, musicxml):
    """musicxml2ly's output with everything it leaves out, as described above."""
    ly = splice(ly, old, root, name)
    ly = repeat_counts(ly, score_config(name).get("repeat_count", True))
    ly = stanza_numbers(ly)
    ly = breves_like_halves(ly, musicxml, name)
    ly = lyric_fonts(ly, root, name)
    ly = lyrics_size(ly, name)
    ly = line_breaks(ly, root)
    ly = breaks_inside(ly, root, name)
    ly = stressed_syllables(ly)
    ly = text_lines(ly, musicxml)
    ly = repeat_after_double_bar(ly)
    ly = brace(ly, name)
    ly = split_scores(ly, musicxml, text_frames(root), section_ends(root),
                      score_config(name).get("section_indent", True),
                      score_config(name).get("frame_size", 16))
    ly = page_count(ly, name)
    return bottom_lyrics_spacing(ly, root)


# ---------------------------------------------------------------- the steps
def rebuild(name):
    """Rebuild one score; True if its note check found nothing wrong (or was skipped)."""
    name = re.sub(r"\.mscz$", "", name)
    mscz = name + ".mscz"
    if not os.path.exists(mscz):
        raise Failed(f"{mscz} not found")
    print(f"== {mscz} -> {name}.*")
    root = Mscz(mscz).xml()
    # 1. time signatures: without them musicxml2ly rebars everything as 4/4
    if root.find(".//TimeSig") is None:
        raise Failed(f"{mscz} has no time signatures; for free meter add hidden ones with "
                     f"tools/mscz-add-hidden-timesig.py {mscz}")
    old = open(name + ".ly").read() if os.path.exists(name + ".ly") else None
    # 2. MusicXML; mscore may exit 134 after writing a complete file, so check the file
    musicxml = name + ".musicxml"
    run(MSCORE, "-o", musicxml, mscz)
    with open(musicxml) as f:
        if not f.read().rstrip().endswith("</score-partwise>"):
            raise Failed(f"{musicxml} is incomplete")
    # 3. musicxml2ly into a scratch directory, so a failure leaves the .ly alone
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, os.path.basename(name) + ".ly")
        src = musicxml
        if section_ends(root):
            src = numbered_through(musicxml, os.path.join(tmp, os.path.basename(musicxml)))
        r = run("musicxml2ly", "-o", out, src)
        # a split measure (see line_breaks) confuses musicxml2ly's measure lengths; harmless
        # (the notes come out right, check-pdf-notes.py checks them)
        problems(r.stderr, "musicxml2ly", r"Overfull measure\?|Negative skip" if irregular(root) else None)
        if r.returncode or not os.path.exists(out):
            raise Failed("musicxml2ly failed")
        # 4. hand edits
        ly = open(out).read()
        if src != musicxml:   # musicxml2ly names its input in its first comment
            ly = ly.replace(src, musicxml, 1)
        ly = hand_edits(ly, old, root, name, musicxml)
    with open(name + ".ly", "w") as f:
        f.write(ly)
    # 5. PDF; -I: church_style.ily is in the root; -o: the PDF goes next to the score
    r = run("lilypond", "-I", ROOT, "-o", name, name + ".ly")
    # the copies of a score split at text frames or sections make LilyPond complain about
    # "insane springs" where typesetting is cut; harmless
    problems(r.stderr, "lilypond", "insane spring" if text_frames(root) or section_ends(root) else None)
    if r.returncode:
        raise Failed("lilypond failed")
    # 6. note check
    r = run(sys.executable, os.path.join(TOOLS, "check-pdf-notes.py"), mscz, name + ".pdf")
    if r.returncode == 2:
        print("  note check skipped: " + r.stdout.strip().splitlines()[-1].strip())
        return True
    if r.returncode and "problem(s)" not in r.stdout:
        print("  note check crashed: " + (r.stderr.strip().splitlines() or ["?"])[-1])
        return False
    print("\n".join("  " + l.strip() for l in r.stdout.strip().splitlines()[1:] if "PROBLEM" in l or l.strip() == "OK"
                    or "problem(s)" in l))
    return r.returncode == 0


def join_set(pattern, numbers, joined):
    pdfs = [pattern.format(n) + ".pdf" for n in numbers]
    r = run("qpdf", "--empty", "--pages", *pdfs, "--", joined)
    print(f"== {joined} " + ("joined again" if r.returncode == 0 else "FAILED: " + r.stderr.strip()))
    return r.returncode == 0


def main(args):
    if not args:
        sys.exit(__doc__.split("\n\n")[1])
    os.chdir(ROOT)
    status, sets, joins = 0, set(), join_sets()
    for name in args:
        try:
            if not rebuild(name):
                status = max(status, 1)
            plain_name = re.sub(r"\.mscz$", "", name)
            if os.path.exists(plain_name + "_analysis.pdf"):
                r = run(sys.executable, os.path.join(TOOLS, "analyse-harmony.py"), plain_name)
                print("\n".join("  analysis: " + l.strip() for l in r.stdout.splitlines()[1:]))
                if r.returncode:
                    raise Failed("analyse-harmony.py failed " + (r.stderr.strip().splitlines() or [""])[-1])
            for i, (pattern, numbers, _) in enumerate(joins):
                alts = "|".join(re.escape(str(n)) for n in numbers)
                if re.fullmatch(r"(\./)?" + re.escape(pattern).replace(r"\{\}", f"(?:{alts})") + r"(\.mscz)?", name):
                    sets.add(i)
        except Failed as e:
            print(f"  FAILED: {e}")
            status = 2
    for i in sorted(sets):
        if not join_set(*joins[i]):
            status = 2
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
