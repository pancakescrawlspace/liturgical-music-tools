"""From a reading (pdf_notes.read) to MusicXML in the house style: one
measure per printed system, the source's slurs, a melisma line on every
syllable of more than one note, a word split after a melisma, lyrics in
modern civil script."""
import re
import sys

# Church Slavonic in the UCS fonts (Irmologion, Staro Uspenskaya): Latin
# letters and some Cyrillic ones stand for letters with accents or old
# letters; digits are accents and titlos.
UCS = {"ў": "у", "Ў": "У", "t": "от", "њ": "о", "H": "о", "ѓ": "а", "ћ": "я", "±": "я", "$": "",
       "Z": "я", "A": "а", "E": "е", "S": "я", "a": "а", "e": "е", "h": "ы", "i": "и", "j": "и",
       "n": "о", "s": "я", "w": "о", "y": "у", "z": "я", "ё": "е", "э": "е", "є": "е", "ѕ": "з",
       "і": "и", "ї": "и", "0": "о", "‰": "я", "c": "с", "Ё": "е", "ќ": "у", "Y": "у", "k": "я",
       "Ћ": "Я", "Ѓ": "А", "T": "От", "#": "", "Ґ": "А", "Њ": "О", "†": "а", "l": "л", "u": "у", "Ѕ": "З", "џ": "о"}
NUM = dict(zip("авгдєѕзиѳ", "123456789"))   # Slavonic numerals
# words written with a titlo, after civil()
TITLO = {"гDи": "Господи", "гDа": "Господа", "гDь": "Господь", "млсть": "милость", "Блгословен": "Благословен"}
VOWELS = set("аеёиоуыэюяѣѡѧіїєꙋ") | set("AESZaehijnswyzё0‰эєіtњHѓћ±ўЎ")
STEP = "CDEFGAB"


def civil(t):
    out = "".join(UCS.get(ch, ch) for ch in t if ch not in "123456789")
    return re.sub(r"ъ(?=[,.:;!?/]*(\s|$))", "", out)   # a word-final hard sign


def prose(t, caps):
    """A line of text (a psalm verse) in civil script, with the words in caps
    written with a capital."""
    out = []
    for w in civil(t.rstrip("/")).split() + ["/"] * t.rstrip().endswith("/"):
        core = w.rstrip(",.:;!?/")
        core = TITLO.get(core, core)
        if core.lower() in caps:
            core = core[0].upper() + core[1:]
        out.append(core + w[len(w.rstrip(",.:;!?/")):])
    return " ".join(out).replace(";", "?").replace(" /", "/")


def has_vowel(t):
    return any(ch in VOWELS or ch.lower() in VOWELS for ch in t)


def lyrics(systems, cfg, log=sys.stderr):
    """(notes, syllables) over the whole piece, with the score's editorial
    choices (cfg: fix, insert, pin, caps, caps_next) applied."""
    notes, syls, slurs, open_slur = [], [], [], None
    for k, sy in enumerate(systems):
        base = len(notes)
        for n in sy["notes"]:
            notes.append(dict(n, sys=k, slur=""))
        for a, b in sy["slurs"]:
            notes[base + a]["slur"] += "("; notes[base + b]["slur"] += ")"
            slurs.append((base + a, base + b))
        if sy.get("slur_in") is not None and open_slur is not None:   # a slur across the line break
            notes[open_slur]["slur"] += "("; notes[base + sy["slur_in"]]["slur"] += ")"
            slurs.append((open_slur, base + sy["slur_in"]))
        open_slur = base + sy["slur_out"] if sy.get("slur_out") is not None else None
        syls += [dict(t=t["t"], hyph=t["hyph"], n=base + t["note"], cont=bool(sy.get("above")) and i == 0)
                 for i, t in enumerate(sy["syl"])]
    # a syllable on an inner note of a slur whose first note has none moves to that first note
    at = {s["n"] for s in syls}
    for s in syls:
        if s["t"] in cfg.get("pin", []): continue
        for a, b in slurs:
            if a < s["n"] <= b and a not in at and not any(a < o["n"] < s["n"] for o in syls if o is not s):
                print(f"«{s['t']}» moved to the first note of its slur", file=log)
                at.discard(s["n"]); s["n"] = a; at.add(a)
                break
    # "fix": [source text, occurrence, new text]; "insert": [system, note (1-based), text, hyphen after]
    for s in [s for s in syls if s["t"] in cfg.get("as_cue", [])]:   # black text that is a cue («Припев:»)
        systems[notes[s["n"]]["sys"]]["cue"] = s["t"]; syls.remove(s)
    for s in syls:   # "fix_all": {text as printed: new text}, every occurrence
        s["t"] = cfg.get("fix_all", {}).get(s["t"], s["t"])
    for orig, occ, txt, *hy in cfg.get("fix", []):
        s = [s for s in syls if s["t"] == orig][occ - 1]
        if txt is None:   # not a syllable («[Трижды]»)
            syls.remove(s); continue
        s["t"] = txt
        if hy: s["hyph"] = hy[0]
    for k, j, txt, hy in cfg.get("insert", []):
        n = sum(len(sy["notes"]) for sy in systems[:k - 1]) + j - 1
        assert n not in {s["n"] for s in syls}, f"insert {txt!r}: note {n} has a syllable"
        syls.append(dict(t=txt, hyph=hy, n=n))
    syls.sort(key=lambda s: s["n"])
    # a closing consonant printed under the end of a melisma («свѣ́ — тъ») joins its syllable
    merged = []
    for s in syls:
        if merged and merged[-1]["hyph"] and not has_vowel(s["t"]):
            merged[-1]["t"] += s["t"]; merged[-1]["hyph"] = s["hyph"]
        else:
            merged.append(s)
    syls = merged
    for s in syls:
        s["t"] = civil(s["t"])
    # capitals: sentence starts, the words in caps, and a word in caps_next before the given word
    words, cur = [], []
    for s in syls:
        cur.append(s)
        if not s["hyph"]: words.append(cur); cur = []
    if cur: words.append(cur)
    caps = set(cfg.get("caps", []))
    at_n = [x["n"] for x in syls] + [len(notes)]
    idx = {id(x): k for k, x in enumerate(syls)}
    mel = lambda x: at_n[idx[id(x)] + 1] - 1 > x["n"]   # more than one note
    plain = ["".join(re.sub(r"[,.:;!?/]", "", s["t"]) for s in w).lower() for w in words]
    sentence, seen = True, {}
    lower = {tuple(x) for x in cfg.get("keep_lower", [])}
    for i, w in enumerate(words):
        seen[plain[i]] = seen.get(plain[i], 0) + 1
        if (plain[i], seen[plain[i]]) in lower:   # a word in caps that here is not divine
            sentence = w[-1]["t"].rstrip("/ ")[-1:] == "."; continue
        if w[0].get("cont"):   # the second half of a verse printed above the staff
            sentence = False
        nxt = plain[i + 1] if i + 1 < len(words) else ""
        last = plain[i].split()[-1] if plain[i].split() else ""   # «к те-бе»: a preposition on the first note
        if sentence or plain[i] in caps or last in caps or cfg.get("caps_next", {}).get(plain[i]) == nxt:
            t = w[0]["t"]
            at = t.rfind(" ") + 1 if last in caps and plain[i] not in caps else 0
            w[0]["t"] = t[:at] + t[at].upper() + t[at + 1:]
        elif len(w) > 1:   # a melisma's dashes running on into the next word («е-си — Го-спо-ди»)
            # a run of syllables from the word's start or a melisma's end to a melisma's end or the word's end
            parts = [re.sub(r"[,.:;!?/]", "", x["t"]).lower() for x in w]
            for j in range(len(w)):
                if j and not mel(w[j - 1]):
                    continue
                for k in range(j + 1, len(w) + 1):
                    if (k == len(w) or mel(w[k - 1])) and (j, k) != (0, len(w)) and "".join(parts[j:k]) in caps:
                        w[j]["t"] = w[j]["t"][0].upper() + w[j]["t"][1:]
        sentence = w[-1]["t"].rstrip("/ ")[-1:] == "."
    # melismas, and syllabic with the word split after a melisma
    for i, s in enumerate(syls):
        s["last"] = (syls[i + 1]["n"] if i + 1 < len(syls) else len(notes)) - 1
        s["mel"] = s["last"] > s["n"]
    for i, s in enumerate(syls):
        s["conn"] = s["hyph"] and not s["mel"] and i + 1 < len(syls)
    for i, s in enumerate(syls):
        before = i > 0 and syls[i - 1]["conn"]
        s["syllabic"] = {(False, False): "single", (False, True): "begin",
                         (True, True): "middle", (True, False): "end"}[(before, s["conn"])]
    return notes, syls


def text_view(syls):
    return "".join(s["t"] + (" ___" if s["mel"] else "") + ("-" if s["conn"] else " ") for s in syls)


def above_texts(systems, cfg):
    """{system index: the verse printed above it}, with the labels of cfg
    ("labels": {verse number: label}, the verses counted from 1)."""
    out, caps, n = {}, set(cfg.get("caps", []) + cfg.get("above_caps", [])), 0
    for k, sy in enumerate(systems):
        if sy.get("above"):
            n += 1
            label = cfg.get("labels", {}).get(str(n))
            out[k] = (label + " " if label else "") + prose(sy["above"], caps)
        if sy.get("label"):   # «Лик а:» → «Лик 1:»
            # a numeral is a letter with a titlo (7), read before civil() makes ѕ (6) a з
            t = re.sub(r"(?<![^\s,7])[авгдєѕзиѳ](?=[,:]?7)", lambda m: chr(0xE000 + int(NUM[m.group()])), sy["label"])
            t = re.sub("[\ue000-\ue009]", lambda m: str(ord(m.group()) - 0xE000), civil(t))   # civil() drops digits
            t = re.sub(r",(?=\S)", ", ", t)   # «Лик 1,2:» → «Лик 1, 2:»
            out[k] = t + (" " + out[k] if k in out else "")
    return out


def musicxml(systems, notes, syls, title, composer, above=None, cfg=None):
    cfg = cfg or {}
    by = {s["n"]: s for s in syls}
    ends = {s["last"] for s in syls if s["mel"]}
    typ = {.5: "eighth", .75: "eighth", 1: "quarter", 1.5: "quarter", 2: "half", 3: "half", 4: "whole", 6: "whole", 8: "breve", 12: "breve"}
    X = ['<?xml version="1.0" encoding="UTF-8"?>',
         '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
         '"http://www.musicxml.org/dtds/partwise.dtd">',
         '<score-partwise version="4.0">', f"<work><work-title>{title}</work-title></work>",
         f'<identification><creator type="composer">{composer}</creator></identification>',
         '<part-list><score-part id="P1"><part-name print-object="no">Voice</part-name></score-part></part-list>',
         '<part id="P1">']
    for k, sy in enumerate(systems):
        X.append(f'<measure number="{k + 1}">')
        if k:
            X.append('<print new-system="yes"/>')
            if sy["key"] != systems[k - 1]["key"]:
                X.append(f'<attributes><key><fifths>{sy["key"]}</fifths></key></attributes>')
        else:
            X.append(f'<attributes><divisions>4</divisions><key><fifths>{sy["key"]}</fifths></key>'
                     '<clef><sign>G</sign><line>2</line></clef></attributes>')
        if sy.get("repeat", {}).get("start"):
            X.append('<barline location="left"><bar-style>heavy-light</bar-style><repeat direction="forward"/></barline>')
        if above and k in above:
            X.append('<direction placement="above"><direction-type><words>'
                     f'{above[k]}</words></direction-type></direction>')
        idx = [i for i, n in enumerate(notes) if n["sys"] == k]
        altered = {}   # an accidental holds to the end of the measure (the system)
        for i in idx:
            n = notes[i]
            step, octave = STEP[n["d"] % 7], n["d"] // 7
            alter = -1 if (step == "B" and sy["key"] <= -1) or (step == "E" and sy["key"] <= -2) else 0
            acc = "flat" if n.get("acc") else "natural" if n.get("nat") else None
            if acc:
                altered[n["d"]] = -1 if acc == "flat" else 0
            alter = altered.get(n["d"], alter)
            last_note_pos = len(X)
            X.append("<note>")
            X.append(f"<pitch><step>{step}</step>" + (f"<alter>{alter}</alter>" if alter else "")
                     + f"<octave>{octave}</octave></pitch>")
            X.append(f'<duration>{int(n["dur"] * 4)}</duration><voice>1</voice><type>{typ[n["dur"]]}</type>'
                     + ("<dot/>" if n["dot"] else "") + (f"<accidental>{acc}</accidental>" if acc else ""))
            if n["dur"] < 1:   # beamed eighths: a run of them within the system
                prev8 = i > idx[0] and notes[i - 1]["dur"] < 1
                next8 = i < idx[-1] and notes[i + 1]["dur"] < 1
                if prev8 or next8:
                    X.append('<beam number="1">' + ("continue" if prev8 and next8 else "end" if prev8 else "begin")
                             + "</beam>")
            slur = "".join('<slur type="start" number="1"/>' if c == "(" else '<slur type="stop" number="1"/>'
                           for c in n["slur"])
            if n.get("ferm"):
                slur += '<fermata type="upright"/>'
            if slur:
                X.append(f"<notations>{slur}</notations>")
            if i in by:
                s = by[i]
                X.append(f'<lyric number="1"><syllabic>{s["syllabic"]}</syllabic><text>{s["t"]}</text>'
                         + ('<extend type="start"/>' if s["mel"] else "") + "</lyric>")
            elif i in ends:
                X.append('<lyric number="1"><extend type="stop"/></lyric>')
            X.append("</note>")
        bar = "light-heavy" if k == len(systems) - 1 else sy.get("bar")
        if sy.get("repeat", {}).get("end"):
            X.append('<barline location="right"><bar-style>light-heavy</bar-style><repeat direction="backward"/></barline>')
        elif bar:
            X.append(f'<barline location="right"><bar-style>{bar}</bar-style></barline>')
        if sy.get("cue") and idx:   # a refrain cue, above the line's last note
            cue = prose(sy["cue"], set(cfg.get("caps", []) + cfg.get("above_caps", [])))
            X.insert(last_note_pos, '<direction placement="above"><direction-type><words font-style="italic">'
                     f'{cue}</words></direction-type></direction>')
        X.append("</measure>")
    X += ["</part>", "</score-partwise>"]
    return "\n".join(X)
