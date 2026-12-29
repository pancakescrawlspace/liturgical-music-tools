#!/usr/bin/env python3
"""Make a MuseScore score from scanned square notation and a score file.

usage: tools/transcribe-scan/make-score.py [--musicxml FILE] NAME

NAME is a module in transcription/scan/ (see irmosy_voskresnye_glas_8.py): the
PDF and pages, the first and last staff (or several passages, RANGES), corrections to the
reading (DROP, EIGHTH, DUR, STEP), and the text, one token per group of notes (notes set close
together share a syllable; SPLIT starts a group at a note; a token "+" continues the previous
syllable). The pages are read
with sqomr.py; the notes are written in the house style (one measure per printed line,
melisma lines, a word split after a melisma, a final bar where the book has an end sign,
bold "Песнь N" and other headings from ODES), imported by MuseScore with the Znamenny style file, given
a title frame and hidden time signatures, as OUT.mscz. Then: tools/rebuild-score.py OUT.
"""
import argparse, importlib.util, json, os, re, subprocess, sys, tempfile, zipfile
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
DATA = os.path.join(ROOT, 'transcription', 'scan')   # the note texts: NAME.py
sys.path.insert(0, HERE)
import sqomr

MSCORE = "/Applications/MuseScore 4.app/Contents/MacOS/mscore"
STEPS = 'CDEFGAB'
TYPE = {0.5: 'eighth', 1: 'quarter', 2: 'half', 3: 'half', 4: 'whole', 1.5: 'quarter'}


def read(sc):
    """[(key, events, sp)] per staff from FIRST to LAST, key = "page/staff"; with RANGES (a list
    of (first, last) pairs) those passages in that order."""
    pdf = os.path.join(ROOT, sc.PDF)
    out = []
    for page in range(sc.PAGES[0], sc.PAGES[1] + 1):
        a = sqomr.page_bitmap(pdf, page)
        st = sqomr.staves(a)
        b = sqomr.remove_lines(a, st)
        for k, s in enumerate(st):
            out.append((f'{page}/{k}', sqomr.read_staff(a, b, s), s['sp']))
    keys = [k for k, _, _ in out]
    ranges = getattr(sc, 'RANGES', None) or [(sc.FIRST, sc.LAST)]
    return [st for first, last in ranges for st in out[keys.index(first):keys.index(last) + 1]]


def measures(sc, staves):
    meas = []
    for key, events, sp in staves:
        p, k = key.split('/'); k = int(k)
        ns = [e for e in events if e['kind'] == 'note' and (p, k, round(e['x'])) not in sc.DROP]
        # STEP {(page, staff, x): diatonic step, C4 = 28}: a corrected pitch; where the reading
        # made several notes at that x (a whole note's two diamonds read apart) only one is kept
        fix = getattr(sc, 'STEP', {})
        kept, seen = [], set()
        for e in ns:
            kx = (p, k, round(e['x']))
            if kx in fix:
                if kx in seen:
                    continue
                seen.add(kx); e = dict(e, step=fix[kx])
            kept.append(e)
        ns = kept
        # SPLIT {(page, staff, x)}: a new note group (syllable) starts at this note, though close
        split = getattr(sc, 'SPLIT', set())
        groups = []
        for e in ns:
            if groups and e['x'] - groups[-1][-1]['x'] < 2.0 * sp and (p, k, round(e['x'])) not in split:
                groups[-1].append(e)
            else: groups.append([e])
        toks = sc.T[key].split()
        if len(toks) != len(groups):
            sys.exit(f'{key}: {len(toks)} text tokens for {len(groups)} note groups')
        # a token "+" adds no syllable: the group continues the previous syllable's melisma
        firsts = {id(g[0]): t for g, t in zip(groups, toks) if t != '+'}
        notes = []
        for e in ns:
            dur = 0.5 if (p, k, round(e['x'])) in sc.EIGHTH else (4 if e['shape'] in ('final', 'whole') else e['dur'])
            dur = getattr(sc, 'DUR', {}).get((p, k, round(e['x'])), dur)
            t = firsts.get(id(e))
            notes.append(dict(step=int(e['step']) + sc.SHIFT, dur=dur, dot=e.get('dot', False), x=e['x'],
                              syl=(t.rstrip('-').replace('_', ' '), t.endswith('-')) if t else None))
        if getattr(sc, 'SPLIT_AT_END', False):
            # a measure per piece, each on its own line: each end sign closes one (a double bar; the
            # final bar only at the very end); a piece that runs on past a printed line stays one measure
            ends = sorted(e['x'] for e in events if e['kind'] == 'end' and (p, k, round(e['x'])) not in sc.DROP)
            ode = sc.ODES.get(key)
            part = meas.pop()['notes'] if meas and not meas[-1]['end'] else []
            for n in notes:
                while ends and ends[0] < n['x']:
                    if part:
                        meas.append(dict(notes=part, ode=ode, end=True, newline=True))
                        part, ode = [], None
                    ends.pop(0)
                part.append(n)
            if part:
                meas.append(dict(notes=part, ode=ode, end=bool(ends), newline=True))
            continue
        meas.append(dict(notes=notes, ode=sc.ODES.get(key), end=any(e['kind'] == 'end' for e in events)))
    return meas


def musicxml(sc, meas):
    flat = [n for m in meas for n in m['notes']]
    sy = [(i, n) for i, n in enumerate(flat) if n['syl']]
    for j, (i, n) in enumerate(sy):
        nxt = sy[j + 1][0] if j + 1 < len(sy) else len(flat)
        n['mel'], n['last'] = nxt - i > 1, nxt - 1
    for j, (i, n) in enumerate(sy):
        n['conn'] = n['syl'][1] and not n['mel'] and j + 1 < len(sy)
    for j, (i, n) in enumerate(sy):
        before = j > 0 and sy[j - 1][1]['conn']
        n['syllabic'] = {(False, False): 'single', (False, True): 'begin', (True, True): 'middle',
                         (True, False): 'end'}[(before, n['conn'])]
    ends = {n['last'] for _, n in sy if n['mel']}
    X = ['<?xml version="1.0" encoding="UTF-8"?>',
         '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" "http://www.musicxml.org/dtds/partwise.dtd">',
         f'<score-partwise version="4.0"><work><work-title>{sc.TITLE}</work-title></work>',
         f'<identification><creator type="composer">{sc.COMPOSER}</creator></identification>',
         '<part-list><score-part id="P1"><part-name print-object="no">Voice</part-name></score-part></part-list><part id="P1">']
    idx = 0
    for mi, m in enumerate(meas):
        X.append(f'<measure number="{mi + 1}">' + ('<print new-system="yes"/>' if mi and m.get('newline', True) else ''))
        if mi == 0:
            X.append('<attributes><divisions>4</divisions><key><fifths>-1</fifths></key>'
                     '<clef><sign>G</sign><line>2</line></clef></attributes>')
        if m['ode']:
            X.append(f'<direction placement="above"><direction-type><words font-weight="bold">{m["ode"]}'
                     '</words></direction-type></direction>')
        for n in m['notes']:
            d = n['step']; step = STEPS[d % 7]
            x = (f'<note><pitch><step>{step}</step>' + ('<alter>-1</alter>' if step == 'B' else '')
                 + f'<octave>{d // 7}</octave></pitch><duration>{int(n["dur"] * 4)}</duration><voice>1</voice>'
                 f'<type>{TYPE[n["dur"]]}</type>' + ('<dot/>' if n['dot'] else ''))
            if n['syl']:
                x += (f'<lyric number="1"><syllabic>{n["syllabic"]}</syllabic><text>{n["syl"][0]}</text>'
                      + ('<extend type="start"/>' if n['mel'] else '') + '</lyric>')
            elif idx in ends:
                x += '<lyric number="1"><extend type="stop"/></lyric>'
            X.append(x + '</note>'); idx += 1
        if m['end']:
            style = 'light-light' if 'newline' in m and mi < len(meas) - 1 else 'light-heavy'
            X.append(f'<barline location="right"><bar-style>{style}</bar-style></barline>')
        X.append('</measure>')
    X.append('</part></score-partwise>')
    print(f'{len(meas)} measures, {len(flat)} notes, {len(sy)} syllables', file=sys.stderr)
    return '\n'.join(X)


def make_mscz(sc, xml):
    out = os.path.join(ROOT, sc.OUT + '.mscz')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        src, m = os.path.join(tmp, 'score.musicxml'), os.path.join(tmp, 'score.mscz')
        open(src, 'w', encoding='utf-8').write(xml)
        # mscore may exit 134 after writing a complete file, so check the file
        subprocess.run([MSCORE, '-S', os.path.join(ROOT, 'tools', 'transcribe-pdf', 'score_style.mss'), '-o', m, src],
                       capture_output=True)
        if not os.path.exists(m) or not os.path.getsize(m):
            sys.exit('MuseScore wrote no score')
        with zipfile.ZipFile(m) as z:
            items = [(i, z.read(i.filename)) for i in z.infolist()]
    title = sc.TITLE + (f'<br/><font size="14"/>{sc.SUB}' if getattr(sc, 'SUB', None) else '')
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for info, data in items:
            if info.filename.endswith('.mscx'):
                s = data.decode('utf-8').replace('<longName>Voice</longName>', '<longName></longName>', 1)
                s = re.sub(r'(<style>title</style>\s*<text>)[^<]*(</text>)', lambda g: g.group(1) + title + g.group(2), s, count=1)
                s = re.sub(r'(<style>composer</style>\s*<text>)[^<]*(</text>)', lambda g: g.group(1) + sc.COMPOSER_FRAME + g.group(2), s, count=1)
                data = s.encode('utf-8')
            z.writestr(info, data)
    subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'mscz-add-hidden-timesig.py'), out], check=True)
    print(f'-> {os.path.relpath(out, ROOT)}')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--musicxml', metavar='FILE', help='write only the MusicXML')
    ap.add_argument('name')
    args = ap.parse_args()
    spec = importlib.util.spec_from_file_location(args.name, os.path.join(DATA, args.name + '.py'))
    sc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sc)
    xml = musicxml(sc, measures(sc, read(sc)))
    if args.musicxml:
        open(args.musicxml, 'w', encoding='utf-8').write(xml)
    else:
        make_mscz(sc, xml)


if __name__ == '__main__':
    main()
