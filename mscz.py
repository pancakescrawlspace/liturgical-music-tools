"""Reading and writing MuseScore 4 .mscz files, and running MuseScore itself.

A .mscz is a zip of the score (one .mscx, XML), its style (score_style.mss), the
mixer (audiosettings.json), a thumbnail and a few small files. Mscz keeps every entry
as it was and writes them back in the same order with the same zip details, so a
tool changes only what it means to change.

The scores are edited in two ways. As XML (Mscz.xml / Mscz.set_xml), written back
by ElementTree, which MuseScore reads fine but formats differently; or as text
(Mscz.text / Mscz.set_text), with regular expressions, where the file should stay
as MuseScore wrote it apart from the change.
"""
import os, subprocess, sys, zipfile
import xml.etree.ElementTree as ET
from fractions import Fraction

MSCORE = "/Applications/MuseScore 4.app/Contents/MacOS/mscore"
XML_HEAD = b'<?xml version="1.0" encoding="UTF-8"?>\n'

# a <durationType> as a fraction of a whole note
DURATIONS = {"long": Fraction(4), "breve": Fraction(2), "whole": Fraction(1),
             "half": Fraction(1, 2), "quarter": Fraction(1, 4), "eighth": Fraction(1, 8),
             "16th": Fraction(1, 16), "32nd": Fraction(1, 32), "64th": Fraction(1, 64),
             "128th": Fraction(1, 128)}


def dotted(length, dots):
    """A note length with that many augmentation dots."""
    return length * (2 - Fraction(1, 2 ** dots))


def mscore(*args):
    """Run MuseScore's command line. It sometimes exits with status 134 after writing a
    complete file, so callers check the file they asked for, not the exit status."""
    return subprocess.run([MSCORE, *args], capture_output=True, text=True)


class Mscz:
    """The entries of a .mscz, read into memory."""

    def __init__(self, path):
        self.path = path
        with zipfile.ZipFile(path) as z:
            self.infos = z.infolist()
            self.files = {i.filename: z.read(i) for i in self.infos}
        names = [n for n in self.files if n.endswith(".mscx")]
        if len(names) != 1:
            sys.exit(f"{path}: expected one .mscx inside, found {len(names)}")
        self.mscx_name = names[0]

    @property
    def mscx(self):
        return self.files[self.mscx_name]

    @mscx.setter
    def mscx(self, data):
        self.files[self.mscx_name] = data

    def text(self):
        return self.mscx.decode("utf-8")

    def set_text(self, text):
        self.mscx = text.encode("utf-8")

    def xml(self):
        """The score as a fresh ElementTree root (the <museScore> element)."""
        return ET.fromstring(self.mscx)

    def set_xml(self, root):
        self.mscx = XML_HEAD + ET.tostring(root, encoding="utf-8", xml_declaration=False)

    def write(self, path):
        """Write the entries to path, through a temporary file next to it, so that
        writing over the score itself is safe. A file added to self.files (no
        zip entry yet) goes at the end, compressed."""
        tmp = path + ".tmp"
        known = {i.filename for i in self.infos}
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for info in self.infos:
                z.writestr(info, self.files[info.filename])
            for name, data in self.files.items():
                if name not in known:
                    z.writestr(name, data)
        os.replace(tmp, path)
