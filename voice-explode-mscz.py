#!/usr/bin/env python3
"""Split a MuseScore score's two-voice staves into one staff per voice, as
voice-explode-ly.py does for LilyPond: Women (soprano + alto) and Men
(tenor + bass) become four staves, Soprano, Alto, Tenor, Bass, each its own
part (instrument), so each has its own mixer channel.

usage: tools/voice-explode-mscz.py [--single-lyrics] [--names A,B,...] [--tenor-bass]
                                   [--spotlight VOICE [--background-db DB] [--spotlight-db DB]
                                    [--spotlight-color COLOR]] [--mute VOICE]
                                   [--voicing SPEC ...] IN.mscz OUT.mscz

Each staff with several voices becomes one staff per voice, each in a part of
its own, copied from the original part with only that voice's channel.
Voice 1 keeps the staff's frames, line breaks, voltas and repeat counts; the
other voices get the clefs, key and time signatures and barlines, and rests
where they had nothing (a voice-2 gap, or a measure without voice 2).
Forced stem directions go; a fermata below (voice 2) turns to above, and a
voice without a fermata where another voice of its staff had one, on a note
or rest that starts at the same moment, gets a copy. Dynamics are copied the
same way, since MuseScore plays a dynamic for every voice of its staff
(unless it is set to apply to its own voice only); a dynamic at a moment
where the voice starts nothing is reported, not copied. Single-voice
staves stay as they are but for the lyrics (below), so a score for three
voices (Women: soprano + alto, Men: one voice) becomes three staves.
A score with a staff per voice already (Alto, Tenor, Baritone, say)
keeps its staves; only the lyrics and the mixer (--spotlight etc.) change.

Names: a part name that splits on "/" or "," into one name per voice
("Alto, Tenor") is split. Otherwise two staves of two voices become Soprano,
Alto, Tenor, Bass; in a score for three voices on two staves (Women and
Men), the staff of two voices becomes Soprano and Alto in the treble clef,
Tenor and Bass in the bass clef (or the octave treble clef); anything else
(a melody with its ison on one staff) becomes "Women 1", "Women 2". --names
sets the names of the exploded staves, top to bottom. The mixer
name is always set; the long and short staff names (S., A., ...) only when
the staff had them. A single-voice staff keeps its part (mixer) name, e.g.
Men, also for --spotlight.

Lyrics: a note without lyrics, in an exploded voice or on a single-voice
staff, gets copies of the lyrics of the first voice
in the score that has lyrics at the same moment (same measure, same
position), as voice-explode.py does for MusicXML. A syllable on a moment
where the voice holds an earlier note is lost. --single-lyrics leaves the
lyrics where they are. A copied syllable's melisma line is that voice's own:
it runs over the voice's following notes up to its next syllable of the same
verse (not past a rest; without a next syllable, only over notes with no
lyrics at all), and a syllable on a single note gets none. A new line on a
word-internal syllable splits the word there ("sme-king" becomes
"sme ___ king"), since MuseScore draws the line only at a word's end; the
other way round, a word split for a melisma the voice doesn't have is joined
again ("of ___ fer" sung on one note becomes "of-fer"), if the split is in
split-words.txt (the score can't tell "sme ___ king" from
"U ___ roep").

The tenor (a voice named Tenor, or the upper voice of a bass-clef staff with
several voices) gets the octave treble clef; --tenor-bass keeps its clef.

--spotlight sets the mixer: every part except the named voice (e.g.
"soprano") is set to --background-db (default -12 dB; the mixer's slider
goes up to +12, but a file may hold more), and --spotlight-db sets the
named voice (default: as it was), so both can be lowered together.
Without --spotlight, --volume-db sets every part.
--spotlight-color also colours that voice's notes (heads, dots,
accidentals, stems, flags, beams), rests, slurs, ties, fermatas and lyrics.

--instrument sets the sound of every part, and --spotlight-instrument and
--background-instrument those of the spotlighted voice and the others
(both default to --instrument; without any, the sounds stay as they were).
The names are presets of the soundfont the mixer uses, MuseScore's MS Basic
("Flute", "Grand Piano", "Choir Aahs", ...), in any case. A soundfont in
~/Documents/MuseScore4/SoundFonts can be named before the preset, by its
file name without extension: "GeneralUser-GS:Grand Piano". (MuseScore
plays some other sound, without a warning, for a soundfont name it doesn't
know, so the name is checked here.)

--voicing M:VOICE=S.V[:top|:lower] (repeated): in measure M (every measure
in the file counted from 1), VOICE's staff gets the notes and rests of staff
S, voice V instead of its own voice's: with :top the highest note of each
chord, with :lower the others, a single note going to both (a unison). The
staff keeps its own clefs, signatures and barlines. For a measure 5 where
the women's staff holds three voices and the men rest:
5:soprano=1.1:top, 5:alto=1.1:lower, 5:tenor=1.2, 5:bass=2.1. Only voices of
staves that are split (two voices or more) can be moved.
"""
import argparse, copy, os, sys
import xml.etree.ElementTree as ET
from fractions import Fraction
from colors import paint, rgb
from lyrics import add_lyrics, copy_lyrics, lyrics_by_moment, melismas, set_child, strip_eids
from mixer import audio_settings
from mscz import DURATIONS, Mscz
from voices import (CHORD_REST, STAFF_WIDE, TREBLE8, chord_notes, clef, duration,
                    instrument_names, parse_voicing, part_name, staff_names, timeline,
                    voice_count, voicing_source)

def rests(start, length, whole):
    """(tick, Rest) filling [start, start + length); whole is the measure length as
    written ("4/4", not "1"), for a measure rest."""
    def rest(kind, dur=None):
        r = ET.Element("Rest")
        ET.SubElement(r, "durationType").text = kind
        if dur is not None:
            ET.SubElement(r, "duration").text = str(dur)
        return r
    if whole:
        return [(start, rest("measure", whole))]
    out = []
    for kind, d in DURATIONS.items():
        while length >= d and kind not in ("long", "breve"):
            out.append((start, rest(kind)))
            start, length = start + d, length - d
    if length:
        sys.exit(f"can't fill a gap of {length} with rests")
    return out


def tidy(el, tenor):
    """Remove the two-voice layout from a copied voice."""
    for parent in el.iter():
        for c in parent.findall("StemDirection"):
            parent.remove(c)
    for f in el.iter("Fermata"):
        sub = f.find("subtype")
        if sub is not None and sub.text and sub.text.endswith("Below"):
            sub.text = sub.text[:-len("Below")] + "Above"
    if tenor:
        for clef in el.iter("Clef"):
            for c in clef:
                if c.tag in ("concertClefType", "transposingClefType"):
                    c.text = TREBLE8


def moved_notes(measure, v, part):
    """Copies of the chords (only their part's notes, see chord_notes) and rests of
    voice v of a measure, as (position, element), for a voice the voicing moves there;
    without eids, slurs and ties, which belong to the original."""
    out = []
    for t, el in timeline(measure.findall("voice")[v])[0]:
        if el.tag not in CHORD_REST:
            continue
        el = copy.deepcopy(el)
        if el.tag == "Chord":
            keep = {id(n) for n in chord_notes(el, part)}
            for n in el.findall("Note"):
                if id(n) not in keep:
                    el.remove(n)
        for parent in el.iter():
            for sp in parent.findall("Spanner"):
                parent.remove(sp)
        strip_eids(el)
        out.append((t, el))
    return out


def explode_staff(staff, j, nvoices, lyric_at, tenor, moved=None):
    """The staff for voice j of a score-level <Staff>. moved(mi): where the voicing
    puts this voice's notes in measure mi, (measure, voice index, part), or None."""
    new = ET.Element("Staff", staff.attrib)
    new.text, new.tail = staff.text, staff.tail
    mi, sig, copied = -1, None, set()
    for child in staff:
        if child.tag != "Measure":
            if j == 0:
                new.append(copy.deepcopy(child))  # the title frame
            continue
        mi += 1
        voices = child.findall("voice")
        measure = ET.Element("Measure", child.attrib)
        measure.text, measure.tail = child.text, child.tail
        for c in child:
            if c.tag != "voice" and (j == 0 or c.tag != "LayoutBreak"):
                measure.append(copy.deepcopy(c))
        first, end = timeline(voices[0] if voices else None)
        for _, el in first:
            if el.tag == "TimeSig":
                sig = f'{el.findtext("sigN")}/{el.findtext("sigD")}'
        written = child.get("len") or sig
        if written is None or Fraction(written) != end:
            written = f"{end.numerator}/{end.denominator}"
        src = moved(mi) if moved else None
        if src is None:
            mine, _ = timeline(voices[j] if j < len(voices) else None)
            items = [(t, 0, copy.deepcopy(el)) for t, el in first if j > 0 and el.tag in STAFF_WIDE]
            items += [(t, 1, copy.deepcopy(el)) for t, el in mine
                      if j == 0 or el.tag not in STAFF_WIDE]
        else:
            # the notes from elsewhere; the staff's own signatures, clefs and barlines
            # (and in voice 1's staff its tempo, voltas, ...)
            mine = moved_notes(*src)
            items = [(t, 0, copy.deepcopy(el)) for t, el in first
                     if el.tag not in CHORD_REST and el.tag != "Beam" and (j == 0 or el.tag in STAFF_WIDE)]
            items += [(t, 1, el) for t, el in mine]
        # rests in the gaps
        tick, starts = Fraction(0), set()
        for t, el in mine:
            if el.tag in CHORD_REST:
                if t < tick:
                    sys.exit(f"measure {mi + 1}, voice {j + 1}: notes overlap")
                if t > tick:
                    items += [(s, 1, r) for s, r in rests(tick, t - tick, None)]
                starts.add(t)
                tick = t + duration(el)
        if tick < end:
            items += [(s, 1, r) for s, r in rests(tick, end - tick, None if starts else written)]
        # fermatas of the other voices, at moments where this voice starts something
        have = {t for t, el in mine if el.tag == "Fermata"}
        for k, v in enumerate(voices):
            if k == j:
                continue
            for t, el in timeline(v)[0]:
                if el.tag == "Fermata" and t in starts and t not in have:
                    items.append((t, 0.5, copy.deepcopy(el)))  # before its note
                    have.add(t)
        # dynamics of the other voices: MuseScore plays them for the whole staff
        have = {t for t, el in mine if el.tag == "Dynamic"}
        for k, v in enumerate(voices):
            if k == j:
                continue
            for t, el in timeline(v)[0]:
                if el.tag != "Dynamic" or t in have or el.findtext("voiceAssignment") == "currentVoiceOnly":
                    continue
                if t in starts:
                    items.append((t, 0.5, copy.deepcopy(el)))
                    have.add(t)
                else:
                    print(f"measure {mi + 1}: voice {j + 1} starts nothing at the {el.findtext('subtype')} "
                          f"of voice {k + 1}; not copied", file=sys.stderr)
        items.sort(key=lambda i: (i[0], i[1]))
        voice = ET.SubElement(measure, "voice")
        for t, _, el in items:
            if el.tag == "Chord" and el.find("Lyrics") is None and lyric_at:
                copied.update(id(ly) for ly in add_lyrics(el, lyric_at.get((mi, t), [])))
            voice.append(el)
        tidy(voice, tenor)
        new.append(measure)
    melismas(new, copied)
    if j > 0:
        strip_eids(new)
    return new


def explode(root, single_lyrics, override, tenor_treble8, voicing=None):
    """Split each staff of several voices in the score (root, changed in place)
    into a staff and part per voice; the rest stay. voicing: parse_voicing's, voices
    whose notes are elsewhere in some measures. Returns the new parts and
    {new part id: old part id}, for the mixer."""
    score = root.find("Score")
    parts, staves = score.findall("Part"), score.findall("Staff")
    if any(len(p.findall("Staff")) != 1 for p in parts):
        sys.exit("only parts with a single staff are supported")
    if len(parts) != len(staves):
        sys.exit(f"{len(parts)} parts but {len(staves)} staves")
    nvoices = [voice_count(s) for s in staves]

    lyric_at = lyrics_by_moment(staves) if not single_lyrics else {}

    exploded = [(p, s, n) for p, s, n in zip(parts, staves, nvoices) if n > 1]
    singles = [part_name(p) for p, n in zip(parts, nvoices) if n == 1]
    all_names = staff_names(exploded, override, singles)
    names = iter(all_names)
    voicing = voicing or {}
    split = {n.lower() for ns in all_names for n in ns}
    wrong = sorted({n for _, n in voicing} - split)
    if wrong:
        sys.exit(f"--voicing: {', '.join(wrong)} isn't the voice of a split staff; "
                 f"those are {', '.join(sorted(split))}")
    new_parts, new_staves, part_map, first_new = [], [], {}, []
    for part, staff, n in zip(parts, staves, nvoices):
        first_new.append(len(new_staves))
        old_id = part.get("id")
        if n == 1:
            if lyric_at:
                copy_lyrics(staff, lyric_at)
            new_parts.append(part)
            new_staves.append(staff)
            part_map[old_id] = [part]
            continue
        voice_names = next(names)
        _, has_long, has_short = instrument_names(part)
        bass = clef(part, staff).startswith("F")
        part_map[old_id] = []
        for j in range(n):
            name = voice_names[j]
            tenor = tenor_treble8 and (name.lower() == "tenor" or (j == 0 and bass))
            p = copy.deepcopy(part)
            if j > 0:
                strip_eids(p)
                for b in p.find("Staff").findall("bracket"):
                    p.find("Staff").remove(b)
            p.find("trackName").text = name
            inst = p.find("Instrument")
            set_child(inst, "trackName", name)
            if has_long:
                set_child(inst, "longName", name)
            if has_short:
                set_child(inst, "shortName", f"{name[0]}." if name else "")
            channels = inst.findall("Channel")
            if len(channels) == n:
                for k, c in enumerate(channels):
                    if k != j:
                        inst.remove(c)
            if tenor:
                set_child(p.find("Staff"), "defaultClef", TREBLE8)
                set_child(inst, "clef", TREBLE8, before="Channel")
            new_parts.append(p)
            moved = (lambda mi, name=name: voicing_source(staves, voicing, mi, name)) if voicing else None
            new_staves.append(explode_staff(staff, j, n, lyric_at, tenor, moved))
            part_map[old_id].append(p)
    first_new.append(len(new_staves))

    # brackets span the copies of the staves they spanned
    for i in range(len(parts)):
        for b in new_parts[first_new[i]].find("Staff").findall("bracket"):
            span = int(b.get("span", "1"))
            b.set("span", str(first_new[min(i + span, len(parts))] - first_new[i]))

    # replace parts and staves in place, renumbered
    at = list(score).index(parts[0])
    for el in parts + staves:
        score.remove(el)
    for k, el in enumerate(new_parts + new_staves):
        score.insert(at + k, el)
    old_ids = {}
    for k, p in enumerate(new_parts):
        old_ids[str(k + 1)] = next(o for o, ps in part_map.items() if p in ps)
        p.set("id", str(k + 1))
    for k, s in enumerate(new_staves):
        s.set("id", str(k + 1))
    return new_parts, old_ids


def main():
    ap = argparse.ArgumentParser(description="Split two-voice staves into one staff per voice.")
    ap.add_argument("input")
    ap.add_argument("output")
    ap.add_argument("--single-lyrics", action="store_true",
                    help="leave the lyrics under the voices that have them")
    ap.add_argument("--names", help="comma-separated names for the new staves, top to bottom")
    ap.add_argument("--tenor-bass", action="store_true",
                    help="keep the tenor's clef instead of the octave treble clef")
    ap.add_argument("--spotlight", metavar="VOICE",
                    help="turn every other part down in the mixer, e.g. soprano")
    ap.add_argument("--background-db", type=float, default=-12.0,
                    help="mixer volume of the other parts with --spotlight (default -12)")
    ap.add_argument("--spotlight-db", type=float,
                    help="mixer volume of the spotlighted part (default: unchanged)")
    ap.add_argument("--mute", metavar="VOICE",
                    help="silence this part in the mixer, e.g. alto: the others without it, "
                         "for practising that voice")
    ap.add_argument("--volume-db", type=float,
                    help="mixer volume of every part, without --spotlight (default: unchanged)")
    ap.add_argument("--spotlight-color", metavar="COLOR",
                    help="colour of the spotlighted voice's notes and lyrics: red, blue, "
                         "green, orange or #rrggbb")
    ap.add_argument("--instrument", metavar="PRESET",
                    help='sound of every part, a soundfont preset such as "Grand Piano" '
                         '(another soundfont: "GeneralUser-GS:Grand Piano")')
    ap.add_argument("--spotlight-instrument", metavar="PRESET",
                    help="sound of the spotlighted part (default: --instrument)")
    ap.add_argument("--background-instrument", metavar="PRESET",
                    help="sound of the other parts with --spotlight (default: --instrument)")
    ap.add_argument("--voicing", action="append", metavar="M:VOICE=S.V[:top|:lower]",
                    help="in measure M, VOICE's notes are staff S voice V's (top or lower "
                         "notes of its chords); repeat for more")
    args = ap.parse_args()
    sounds = (args.spotlight_instrument or args.instrument,
              args.background_instrument or args.instrument)
    if not args.spotlight and (args.spotlight_instrument or args.background_instrument
                               or args.spotlight_color or args.spotlight_db is not None):
        sys.exit("--spotlight-instrument, --background-instrument, --spotlight-color and "
                 "--spotlight-db need --spotlight")
    if args.spotlight and args.volume_db is not None:
        sys.exit("--volume-db is for scores without --spotlight; use --background-db and "
                 "--spotlight-db")
    override = [n.strip() for n in args.names.split(",")] if args.names else None

    try:
        color = rgb(args.spotlight_color) if args.spotlight_color else None
    except ValueError as e:
        sys.exit(f"--spotlight-color: {e}")

    score = Mscz(args.input)
    root = score.xml()
    new_parts, old_ids = explode(root, args.single_lyrics, override, not args.tenor_bass,
                                 parse_voicing(args.voicing))
    names = [p.findtext("trackName").lower() for p in new_parts]
    if args.spotlight and args.spotlight.lower() not in names:
        sys.exit(f"--spotlight: no part {args.spotlight!r}; the parts are {', '.join(names)}")
    if args.mute and args.mute.lower() not in names:
        sys.exit(f"--mute: no part {args.mute!r}; the parts are {', '.join(names)}")
    if color:
        staves = root.find("Score").findall("Staff")
        paint(staves[names.index(args.spotlight.lower())], color)
    score.set_xml(root)
    if "audiosettings.json" in score.files:
        score.files["audiosettings.json"] = audio_settings(
            score.files["audiosettings.json"].decode("utf-8"), new_parts, old_ids,
            args.spotlight, args.background_db, sounds, args.spotlight_db,
            args.volume_db, args.mute).encode("utf-8")
    elif args.spotlight or any(sounds) or args.volume_db is not None or args.mute:
        sys.exit("--spotlight, --instrument, --volume-db, --mute: the score has no audiosettings.json")
    score.write(args.output)


if __name__ == "__main__":
    main()
