"""MuseScore's mixer: the sound and volume of each part, in a score's audiosettings.json.

A track there plays a part (partId) with a soundfont preset. Presets are named as in
MuseScore's mixer ("Grand Piano", "Flute", ...), in any case; another soundfont in
~/Documents/MuseScore4/SoundFonts goes before the preset, by its file name without
extension: "GeneralUser-GS:Grand Piano". MuseScore plays some other sound, without a
warning, for a soundfont name it doesn't know, so names are checked against the files.
"""
import copy, difflib, json, os, struct, sys

SOUNDFONT_DIRS = ["/Applications/MuseScore 4.app/Contents/Resources/sound",
                  os.path.expanduser("~/Documents/MuseScore4/SoundFonts")]


def presets(name):
    """{lower-case preset name: (bank, program, name)} of the soundfont the mixer calls name."""
    path = next((p for d in SOUNDFONT_DIRS for ext in (".sf3", ".sf2")
                 if os.path.exists(p := os.path.join(d, name + ext))), None)
    if path is None:
        sys.exit(f"soundfont {name!r} not found in {', '.join(SOUNDFONT_DIRS)}")
    data = open(path, "rb").read()

    def chunks(start, end):  # RIFF chunks: (id, start of data, size)
        while start + 8 <= end:
            cid, size = data[start:start + 4], struct.unpack("<I", data[start + 4:start + 8])[0]
            yield cid, start + 8, size
            start += 8 + size + size % 2
    found = {}
    for cid, at, size in chunks(12, len(data)):
        if cid == b"LIST" and data[at:at + 4] == b"pdta":
            for sub, sat, ssize in chunks(at + 4, at + size):
                if sub == b"phdr":
                    for k in range(sat, sat + ssize - 38, 38):  # the last record is EOP
                        pname = data[k:k + 20].split(b"\0")[0].decode("latin-1").strip()
                        program, bank = struct.unpack("<HH", data[k + 20:k + 24])
                        found.setdefault(pname.lower(), (bank, program, pname))
    return found


def set_sound(track, preset):
    """Point a mixer track at a preset of its soundfont, or of the one named
    before the preset as in "GeneralUser-GS:Grand Piano"."""
    meta = track.get("in", {}).get("resourceMeta", {})
    attrs = meta.get("attributes", {})
    if meta.get("type") != "fluid_soundfont" or "soundFontName" not in attrs:
        sys.exit(f"part {track.get('partId')}: its sound isn't a soundfont, can't set {preset!r}")
    font, _, preset = preset.rpartition(":")
    font = font or attrs["soundFontName"]
    known = presets(font)
    if preset.lower() not in known:
        close = difflib.get_close_matches(preset.lower(), known, n=5, cutoff=0.4)
        sys.exit(f"{font} has no preset {preset!r}"
                 + (f"; did you mean {', '.join(known[c][2] for c in close)}?" if close else ""))
    bank, program, name = known[preset.lower()]
    attrs.update(soundFontName=font, presetBank=str(bank), presetProgram=str(program),
                 presetName=name)
    meta["id"] = f"{font}\\{bank}\\{program}"


def default_track(part):
    """MuseScore's default track for a part: a score saved by the command line has none."""
    return {"in": {"resourceMeta": {"attributes": {"playbackSetupData": "last.last.last",
                                                   "soundFontName": "MS Basic"},
                                    "hasNativeEditorSupport": False, "id": "MS Basic",
                                    "type": "fluid_soundfont", "vendor": "Fluid"},
                   "unitConfiguration": {}},
            "instrumentId": part.find("Instrument").get("id"),
            "out": {"balance": 0, "fxChain": {}, "volumeDb": 0}}


MUTE_DB = -100  # a muted part: MuseScore's mute flag alone leaves its reverb send audible


def audio_settings(text, new_parts, old_ids, spotlight=None, background_db=0,
                   sounds=(None, None), spotlight_db=None, volume_db=None, mute=None):
    """audiosettings.json (text) with a track per part of new_parts, copied from the
    track of its old part (old_ids: new part id -> old part id).

    With spotlight (a part's mixer name) every other part goes to background_db and
    the spotlighted one to spotlight_db (None: unchanged); without, volume_db sets
    every part (None: unchanged). sounds: the presets for the spotlighted (or every)
    part and for the others, None for unchanged. mute (a part's mixer name): that part
    silent, at MUTE_DB and muted (MuseScore's mute flag alone keeps its reverb send
    playing, at about -12 dB)."""
    settings = json.loads(text)
    tracks = {t.get("partId"): t for t in settings.get("tracks", [])}
    out = []
    for p in new_parts:
        track = tracks.get(old_ids[p.get("id")])
        if track is None:
            if not (spotlight or any(sounds) or volume_db is not None):
                continue
            track = default_track(p)
        track = copy.deepcopy(track)
        track["partId"] = p.get("id")
        background = spotlight and p.findtext("trackName").lower() != spotlight.lower()
        if background:
            track.setdefault("out", {})["volumeDb"] = background_db
        elif spotlight and spotlight_db is not None:
            track.setdefault("out", {})["volumeDb"] = spotlight_db
        elif not spotlight and volume_db is not None:
            track.setdefault("out", {})["volumeDb"] = volume_db
        if sounds[bool(background)]:
            set_sound(track, sounds[bool(background)])
        if mute and p.findtext("trackName").lower() == mute.lower():
            track.setdefault("out", {})["volumeDb"] = MUTE_DB
            track.setdefault("soloMuteState", {"mute": False, "solo": False})["mute"] = True
        out.append(track)
    out += [t for t in settings.get("tracks", []) if t.get("partId") not in old_ids.values()]
    settings["tracks"] = out
    return json.dumps(settings, indent=4)
