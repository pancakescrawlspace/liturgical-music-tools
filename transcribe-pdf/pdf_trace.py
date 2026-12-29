"""The drawn shapes and the text glyphs of a PDF page, from `mutool trace`,
in page coordinates (points, y down)."""
import re
import subprocess
import xml.etree.ElementTree as ET


def _apply(m, x, y):
    a, b, c, d, e, f = m
    return a * x + c * y + e, b * x + d * y + f


def _color(c):
    """Black as "0", whether gray, RGB or CMYK."""
    return "0" if c in ("0 0 0", "0 0 0 1") else c


def pages(pdf):
    out = subprocess.run(["mutool", "info", pdf], capture_output=True, text=True, check=True).stdout
    return int(next(l for l in out.splitlines() if l.startswith("Pages")).split()[1])


def trace(pdf, page):
    """(shapes, glyphs, page height). A shape is a path's bounding box with its
    number of subpaths and curves and the mean height of its curve points (cy); a glyph has its position, font, size,
    advance width, colour and (LilyPond) glyph name."""
    raw = subprocess.run(["mutool", "trace", pdf, str(page)], capture_output=True, check=True).stdout
    xml = raw.decode("utf-8", errors="replace")
    # mutool writes some names as they are: a bare «&» (font «Brokgauz&Efron») and control characters
    xml = re.sub(r"&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)", "&amp;", xml)
    xml = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "\ufffd", xml)
    root = ET.fromstring(xml)
    pg = root.find("page")
    height = float(pg.get("mediabox").split()[3])
    shapes, glyphs = [], []
    for el in pg.iter():
        if el.tag in ("fill_path", "stroke_path"):
            m = [float(v) for v in el.get("transform").split()]
            pts, cpts, nsub, ncurve = [], [], 0, 0
            for p in el:
                if p.tag == "moveto":
                    nsub += 1
                if p.tag == "curveto":
                    ncurve += 1
                    pts += [_apply(m, float(p.get("x" + k)), float(p.get("y" + k))) for k in "312"]
                    cpts += pts[-3:]
                elif p.get("x") is not None:
                    pts.append(_apply(m, float(p.get("x")), float(p.get("y"))))
            if pts:
                xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                # a stroked path is as wide as its line (Sibelius draws stems and bar lines so)
                lw = float(el.get("linewidth", 0)) * abs(m[0]) / 2 if el.tag == "stroke_path" else 0
                xs, ys = xs + [min(xs) - lw, max(xs) + lw], ys + [min(ys) - lw, max(ys) + lw]
                shapes.append(dict(kind=el.tag[:4], x0=min(xs), x1=max(xs), y0=min(ys), y1=max(ys),
                                   nsub=nsub, ncurve=ncurve, color=_color(el.get("color")), npts=len(pts),
                                   cy=sum(p[1] for p in cpts) / len(cpts) if cpts else None))
        elif el.tag == "fill_text":
            m = [float(v) for v in el.get("transform").split()]
            # the matrix may scale the text as well (newer Sibelius: trm 128, matrix 0.1): apply it to the size
            k = abs(m[0] * m[3] - m[1] * m[2]) ** 0.5
            for span in el:
                size = float(span.get("trm").split()[0]) * k
                for g in span:
                    x, y = _apply(m, float(g.get("x")), float(g.get("y")))
                    glyphs.append(dict(name=g.get("glyph"), u=g.get("unicode"), x=x, y=y, size=size,
                                       font=span.get("font"), color=_color(el.get("color")),
                                       adv=float(g.get("adv")) * size))
    return shapes, glyphs, height
