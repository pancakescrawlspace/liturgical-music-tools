"""Read square notation (the Synodal/Kievan notation of the chant books) from a clean scan.

Developed on the «Круг церковных песнопений», part I (1911), tone 8 irmoi. Per page:
staves() finds the five-line staves (each line fitted as a slightly sloped line, since
the scans are skewed), remove_lines() takes the lines out, and read_staff() returns
the staff's notes, bar lines and end signs, left to right, with pitch (C4 = the
middle line) and value (quarters):

- quarter: a square with one stem down (or up); half: a stem on both sides (the
  book's two forms, on a line and in a space); whole: two diamonds; final note: two
  bars before the end-of-piece sign; a dot after the head: dotted;
- the clef (at the staff's start) is skipped; a head the erosion lost (a thin one,
  cut by a staff line) is recovered from the shape's widest rows.

Not handled: ledger-line-specific checks, the flat sign, beamed eighths (none on the
pages read). Always compare the result with the scan (read-pages.py draws it).
"""
import os, sys, subprocess, tempfile, numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as nd

def page_bitmap(pdf, page, dpi=300):
    """The page as a boolean array, True = ink."""
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, 'page.png')
        subprocess.run(['mutool', 'draw', '-q', '-r', str(dpi), '-o', out, pdf, str(page)], check=True)
        return np.array(Image.open(out).convert('L')) < 128

def _staves_from(rows, thick_rows=None):
    lines = []
    for r in rows:
        if lines and r - lines[-1][-1] <= 1: lines[-1].append(r)
        else: lines.append([r])
    centers = [(l[0] + l[-1]) / 2 for l in lines]
    thick = [len(l) for l in lines]
    st = []
    i = 0
    while i + 4 < len(centers):
        g = centers[i:i+5]; d = np.diff(g)
        if d.max() - d.min() < 0.25 * d.mean() and d.mean() > 10:
            st.append(dict(lines=g, sp=d.mean(), thick=max(thick[i:i+5])))
            i += 5
        else:
            i += 1
    return st

def staves(a):
    h, w = a.shape
    # the scans are skewed, and the last staff of a piece is short: take the staves found on a
    # narrow left band (every staff starts at the margin) and on the full width
    left = a[:, int(0.11 * w):int(0.22 * w)].mean(axis=1)
    full = a.mean(axis=1)
    st = _staves_from(np.where(left > 0.5)[0])
    # a staff after a heading («Песнь 3») starts further right, and on a page with a border its
    # lines do not reach the full-width threshold: also take the staves found on a band on the right
    right = a[:, int(0.45 * w):int(0.8 * w)].mean(axis=1)
    for rows in (np.where(full > 0.35)[0], np.where(right > 0.5)[0]):
        for s2 in _staves_from(rows):
            if not any(abs(s2['lines'][0] - s1['lines'][0]) < 20 for s1 in st): st.append(s2)
    st.sort(key=lambda s: s['lines'][0])
    for s in st:   # each line as y = y0 + slope * x (the scans are slightly skewed), and the extent
        fits, x0s, x1s = [], [], []
        for y in s['lines']:
            xs, ys = [], []
            for cx in range(0, w - 40, 40):
                band = a[int(y) - 6:int(y) + 7, cx:cx + 40]
                prof = band.sum(axis=1)
                if prof.max() > 20:
                    xs.append(cx + 20); ys.append(int(y) - 6 + prof.argmax())
            k, c = np.polyfit(xs, ys, 1)
            fits.append((c, k)); x0s.append(min(xs) - 20); x1s.append(max(xs) + 20)
        s['fits'] = fits
        s['slope'] = float(np.mean([k for c, k in fits]))
        s['x0'], s['x1'] = int(min(x0s)), int(min(max(x1s), w - 1))
        # the left end: the first column from which the lines run on (a label such as «Песнь 1»
        # may stand in front of the staff, at the height of the lines); four of the five lines
        # suffice, since the «Спутник» prints its lines with small gaps
        def all_lines(x):
            return sum(a[int(c + k * x) - 2:int(c + k * x) + 3, x].any() for c, k in fits) >= 4
        xs = range(max(0, s['x0'] - 40), s['x1'])     # x0 so far is on a 40-pixel grid
        ok = np.array([all_lines(x) for x in xs])
        win = int(1.2 * s['sp'])
        run = np.convolve(ok.astype(float), np.ones(win) / win, mode='valid')
        start = int(np.argmax(run > 0.8))
        s['x0'] = int(xs[0] + start)   # the right end stays at the last chunk with line ink
    return st

def line_y(s, i, x):
    c, k = s['fits'][i]
    return c + k * x

def remove_lines(a, st):
    b = _remove_lines(a, st)
    # close the gaps the line removal cut through heads (a head centred on a line), but
    # don't let the closing join neighbouring symbols: keep it inside each raw component
    t = max(s['thick'] for s in st) + 4
    closed = nd.binary_closing(b, structure=np.ones((t, 1))) | b
    lab, n = nd.label(b, structure=np.ones((3, 3)))
    # a closed pixel counts only if the raw pixels above and below it in its column belong to one component
    up = np.zeros_like(lab); dn = np.zeros_like(lab)
    for y in range(1, lab.shape[0]):
        up[y] = np.where(lab[y - 1] > 0, lab[y - 1], up[y - 1])
    for y in range(lab.shape[0] - 2, -1, -1):
        dn[y] = np.where(lab[y + 1] > 0, lab[y + 1], dn[y + 1])
    added = closed & ~b & (up == dn) & (up > 0)
    return b | added

def _remove_lines(a, st):
    b = a.copy()
    for s in st:
        t = int(np.ceil(s['thick'] / 2)) + 1
        for i in range(5):
            for x in range(s['x0'], min(b.shape[1], s['x1'] + 40)):   # x1 is on a 40-pixel grid
                y = int(round(line_y(s, i, x)))
                if b[y - t:y + t + 1, x].any():
                    above = a[y - t - 2, x]; below = a[y + t + 2, x]
                    if not (above and below):
                        b[y - t:y + t + 1, x] = False
    return b

def heads(b, s):
    """Head blobs of one staff: eroded components, with centroid and size."""
    sp = s['sp']; top, bot = s['lines'][0], s['lines'][4]
    y0, y1 = int(top - 3.5 * sp), int(bot + 3.5 * sp)
    zone = b[y0:y1, s['x0']:min(b.shape[1], int(s['x1'] + 2.5 * sp))]
    k = max(3, int(round(0.45 * sp)))
    er = nd.binary_erosion(zone, structure=np.ones((k, k)))
    lab, n = nd.label(er)
    out = []
    for i, sl in enumerate(nd.find_objects(lab), 1):
        ys, xs = np.where(lab[sl] == i)
        cy = sl[0].start + ys.mean() + y0; cx = sl[1].start + xs.mean() + s['x0']
        out.append(dict(x=cx, y=cy, w=(sl[1].stop - sl[1].start + k) / sp, h=(sl[0].stop - sl[0].start + k) / sp,
                        area=len(ys) / (sp * sp)))
    comp, nc = nd.label(zone)
    for hd in out:
        hd['comp'] = comp[int(hd['y'] - y0), int(hd['x'] - s['x0'])]
    return sorted(out, key=lambda h: h['x']), comp, (y0, s['x0'])

def step_of(y, s, x=None):
    mid = s['lines'][2] if x is None else line_y(s, 2, x)   # middle line = C4 (step 28)
    return 28 + round((mid - y) / (s['sp'] / 2))

NAMES = 'CDEFGAB'
def pname(d):
    return NAMES[d % 7] + str(d // 7)



def components(a, b, s):
    """Every symbol of a staff: connected components after line removal, with head blobs inside."""
    sp = s['sp']; top, bot = s['lines'][0], s['lines'][4]
    y0, y1 = int(top - 3.5 * sp), int(bot + 3.5 * sp)
    xr = min(b.shape[1], int(s['x1'] + 2.5 * sp))       # the end sign stands past the lines
    zone = b[y0:y1, s['x0']:xr]
    comp, nc = nd.label(zone, structure=np.ones((3, 3)))
    hs, _, _ = heads(b, s)
    out = []
    for i, sl in enumerate(nd.find_objects(comp), 1):
        ys, xs = np.where(comp[sl] == i)
        if len(ys) < 0.05 * sp * sp: continue
        cy0, cy1 = sl[0].start + y0, sl[0].stop + y0; cx0, cx1 = sl[1].start + s['x0'], sl[1].stop + s['x0']
        if cy0 > bot + 1.2 * sp or cy1 < top - 1.5 * sp: continue   # text above/below
        inside = [h for h in hs if cx0 - 2 <= h['x'] <= cx1 + 2 and cy0 - 2 <= h['y'] <= cy1 + 2]
        out.append(dict(x0=cx0, x1=cx1, y0=cy0, y1=cy1, w=(cx1 - cx0) / sp, h=(cy1 - cy0) / sp,
                        heads=inside, ink=len(ys) / (sp * sp)))
    return sorted(out, key=lambda c: c['x0'])

def _runs(row):
    return int(np.sum(row[1:] & ~row[:-1]) + (1 if len(row) and row[0] else 0))


def read_staff(a, b, s):
    """[{x, kind, step, dur, dot, shape}] for one staff; kind: note, bar, end; dur in quarters."""
    sp = s['sp']; top, bot = s['lines'][0], s['lines'][4]
    events = []
    b = b.copy()
    # the end-of-piece sign: tall, wide, and with a curve beside its bar (many rows with two
    # separate runs of ink); a bracket closing a staff has a bar with serifs only
    ends = []
    for c in components(a, b, s):
        if c['h'] > 4.0 and c['w'] >= 0.8 and c['x0'] > s['x0'] + 2 * sp:   # not the opening bracket
            sub = a[c['y0']:c['y1'], c['x0'] - 2:c['x1'] + int(1.5 * sp)]
            if np.mean([_runs(r) >= 2 for r in sub]) >= 0.4:
                ends.append(c); events.append(dict(x=c['x0'], kind='end'))
                b[c['y0']:c['y1'] + 1, c['x0']:c['x1'] + 1] = False
    # bar lines (and brackets): thin columns inked over the whole height of the staff
    y0, y1 = int(round(top)), int(round(bot))
    # (0.85: the line removal takes the bar's ink off the outer lines, where it doesn't go on)
    full = b[y0:y1 + 1].mean(axis=0) >= 0.85
    xs = np.where(full)[0]
    groups = []
    for x in xs:
        if groups and x - groups[-1][-1] <= 1: groups[-1].append(x)
        else: groups.append([x])
    for g in groups:
        if len(g) <= 0.6 * sp:
            if g[0] > s['x0'] + 1.6 * sp:
                events.append(dict(x=float(g[0]), kind='bar'))
            b[int(top - 0.6 * sp):int(bot + 0.6 * sp), g[0] - 1:g[-1] + 2] = False
    comps = components(a, b, s)
    # the clef: the first sizeable symbol (after an opening bracket), about 1.2 staff spaces wide
    clef = next((c['x0'] for c in comps if c['x0'] < s['x0'] + 3 * sp and c['ink'] > 0.5 and c['h'] > 1.5), s['x0'])
    clef_end = max(s['x0'] + 1.6 * sp, clef + 1.4 * sp)
    first = True
    smalls = [c for c in comps if not c['heads'] and 0.04 < c['ink'] < 0.35 and c['w'] < 0.6 and c['h'] < 0.6]
    for ci, c in enumerate(comps):
        if c['x0'] < clef_end:                         # the clef, and maybe a note joined to it
            c['heads'] = [h for h in c['heads'] if h['x'] > clef_end]
            if not c['heads']: continue
        if not c['heads']:
            if c['ink'] < 0.5 or c['h'] < 1.5 or c['w'] < 0.6: continue
            if c['y1'] < top + 0.5 * sp or c['y0'] < top - 1.6 * sp or c['y0'] > bot: continue   # lyrics above, not a note
            # a thin head the erosion removed: the rows where the shape is widest
            sub = b[c['y0']:c['y1'], c['x0']:c['x1']]
            widths = sub.sum(axis=1)
            rows = np.where(widths >= 0.6 * sp)[0]
            if not len(rows): continue
            hy = c['y0'] + rows.mean()
            if not (top - 1.1 * sp < hy < bot + 1.1 * sp): continue
            cols = np.where(sub[rows].any(axis=0))[0]
            c['heads'] = [dict(x=c['x0'] + cols.mean(), y=hy, w=1, h=1, area=0.05, comp=0)]
            c['fallback'] = True
        hs = sorted(c['heads'], key=lambda h: (h['x'], h['y']))
        # one head eroded into two blobs: merge
        merged = []
        for h in hs:
            m = next((g for g in merged if abs(g['x'] - h['x']) < 0.5 * sp and abs(g['y'] - h['y']) < 0.45 * sp), None)
            if m:
                tot = m['area'] + h['area']
                m['x'] = (m['x'] * m['area'] + h['x'] * h['area']) / tot; m['y'] = (m['y'] * m['area'] + h['y'] * h['area']) / tot
                m['area'] = tot
            else:
                merged.append(dict(h))
        hs = merged
        nxt_end = any(0 <= e['x0'] - c['x1'] < 1.5 * sp for e in ends)
        cy = (c['y0'] + c['y1']) / 2
        if nxt_end:            # the final note: two bars around its pitch
            y = sum(h['y'] for h in hs) / len(hs) if len(hs) >= 2 else cy
            events.append(dict(x=hs[0]['x'], kind='note', step=step_of(y, s, hs[0]['x']), dur=4, dot=False, shape='final'))
            continue
        sub = b[c['y0']:c['y1'], c['x0']:c['x1']]
        narrow = ((sub.sum(axis=1) / sp) < 0.35).mean()      # stems make many narrow rows, diamonds few
        if c['h'] < 2.05 and c['w'] < 1.3 and narrow < 0.4 and not c.get('fallback'):
            # the whole note: two diamonds around its pitch, no stem (they erode to small blobs)
            events.append(dict(x=(c['x0'] + c['x1']) / 2, kind='note', step=step_of(cy, s, c['x0']), dur=4, dot=False, shape='whole'))
            continue
        # a stem's thick end read as a head: a much smaller blob in the column of a bigger one
        flagged = set()
        hs = [h for h in hs if not any(g is not h and abs(g['x'] - h['x']) < 0.5 * sp and abs(g['y'] - h['y']) >= 0.8 * sp
                                       and g['area'] > 2 * h['area'] for g in hs)]
        used = set()
        for i, h in enumerate(hs):
            if i in used: continue
            pair = []
            if pair:
                j = pair[0]; used |= {i, j}
                y = (h['y'] + hs[j]['y']) / 2
                kind = 'final' if nxt_end else 'whole'
                events.append(dict(x=h['x'], kind='note', step=step_of(y, s, h['x']), dur=4, dot=False, shape=kind))
                continue
            used.add(i)
            # stems in the head's column, within this component
            hx, hy = h['x'], h['y']
            colx0, colx1 = int(hx - 0.65 * sp), int(hx + 0.65 * sp)
            col = b[c['y0']:c['y1'], max(colx0, c['x0']):min(colx1, c['x1'])]
            rows = np.where(col.any(axis=1))[0] + c['y0']
            ht, hb = hy - 0.42 * sp, hy + 0.42 * sp
            up = max(0, (ht - rows.min()) / sp) if len(rows) else 0
            dn = max(0, (rows.max() - hb) / sp) if len(rows) else 0
            # clusters measured on these pages (staff spaces): quarter down dn 1.7-2.4; half on a
            # line up 0.2-0.6 / dn 0.9-1.1; half in a space up 0.7-1.0 / dn 0.4-0.6; quarter up up 2.3
            # («Спутник»: a quarter's stem may be as short as 1.35, but then nothing goes up)
            if dn >= 1.5 or (dn >= 1.3 and up < 0.2): dur, shape = 1, 'q-down'
            elif 0.8 <= dn < 1.5: dur, shape = 2, 'half'
            elif 0.3 <= dn < 0.8 and up >= 0.45: dur, shape = 2, 'half'   # «Спутник»: up from 0.5
            elif dn < 0.3 and up >= 1.5: dur, shape = 1, 'q-up'
            else: dur, shape = 1, 'q?'
            if id(h) in flagged and shape == 'q-up': dur, shape = 0.5, 'e-up'
            dot = any(0 < sm['x0'] - (hx + 0.4 * sp) < 1.3 * sp and abs((sm['y0'] + sm['y1']) / 2 - hy) < 0.8 * sp for sm in smalls)
            events.append(dict(x=hx, kind='note', step=step_of(hy, s, hx), dur=dur * (1.5 if dot else 1), dot=dot,
                               shape=shape, up=round(up, 2), dn=round(dn, 2), multi=len(hs) > 1, ch=round(c['h'], 2),
                               fallback=bool(c.get('fallback'))))
    return sorted(events, key=lambda e: e['x'])


def label_staves(a, st, all_events, out, scale=0.6, page=None):
    """Each staff with a strip of labels above it (pitch, value; orange: doubtful), stacked."""
    from PIL import ImageFont
    font = ImageFont.truetype('/System/Library/Fonts/Helvetica.ttc', 28)
    im = Image.fromarray(np.where(a, 0, 255).astype('uint8')).convert('RGB')
    parts = []
    for k, (s, evs) in enumerate(zip(st, all_events)):
        sp = s['sp']; top, bot = s['lines'][0], s['lines'][4]
        crop = im.crop((int(s['x0'] - 20), int(top - 1.5 * sp), int(s['x1'] + 10), int(bot + 4.2 * sp)))
        strip = Image.new('RGB', (crop.width, 80), 'white'); d = ImageDraw.Draw(strip)
        d.text((2, 2), f'{page}/{k}', fill=(0, 128, 0), font=font)
        for i, e in enumerate(evs):
            x = e['x'] - s['x0'] + 20
            if e['kind'] != 'note':
                d.text((x - 10, 40), e['kind'].upper(), fill=(0, 0, 255), font=font); continue
            dur = {0.5: '8', 0.75: '8.', 1: '4', 1.5: '4.', 2: '2', 3: '2.', 4: '1'}.get(e['dur'], str(e['dur']))
            if e.get('shape') == 'final': dur = 'F'
            bad = e.get('multi') or e.get('shape') in ('q?',) or e.get('fallback')
            col = (230, 120, 0) if bad else (220, 0, 0)
            d.text((x - 18, 4 + 36 * (i % 2 if False else 0)), pname(e['step']), fill=col, font=font)
            d.text((x - 8, 42), dur, fill=col, font=font)
        both = Image.new('RGB', (crop.width, crop.height + 80), 'white')
        both.paste(strip, (0, 0)); both.paste(crop, (0, 80))
        parts.append(both)
    W = max(p.width for p in parts); H = sum(p.height for p in parts)
    sheet = Image.new('RGB', (W, H), 'white'); y = 0
    for p in parts: sheet.paste(p, (0, y)); y += p.height
    sheet = sheet.resize((int(W * scale), int(H * scale)))
    sheet.save(out)
    return sheet.size

