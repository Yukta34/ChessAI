"""A very small PDF writer: text, rectangles and circles on A4 pages.

Written so the report needs no extra library. Coordinates are in points,
measured from the top-left corner of the page.
"""
import zlib

WIDTH, HEIGHT = 595, 842


def _rgb(color):
    return b"%.3f %.3f %.3f" % color


def fit(text, width, size):
    """Shorten text so that it fits roughly within `width` points."""
    text = str(text)
    limit = max(1, int(width / (size * 0.52)))
    return text if len(text) <= limit else text[:limit - 1] + "\u2026"


class PDF:
    def __init__(self):
        self.pages = []

    def new_page(self):
        self.pages.append([])

    def text(self, x, y, value, size=10, bold=False, color=(0, 0, 0)):
        raw = " ".join(str(value).split()).encode("cp1252", "replace")
        raw = raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
        self.pages[-1].append(b"BT /%s %.1f Tf %s rg %.2f %.2f Td (%s) Tj ET"
                              % (b"F2" if bold else b"F1", size, _rgb(color), x, HEIGHT - y, raw))

    def rect(self, x, y, w, h, fill):
        self.pages[-1].append(b"%s rg %.2f %.2f %.2f %.2f re f" % (_rgb(fill), x, HEIGHT - y - h, w, h))

    def circle(self, x, y, r, fill, stroke):
        y, k = HEIGHT - y, r * 0.5523  # four Bezier curves
        curves = ((x + r, y + k, x + k, y + r, x, y + r), (x - k, y + r, x - r, y + k, x - r, y),
                  (x - r, y - k, x - k, y - r, x, y - r), (x + k, y - r, x + r, y - k, x + r, y))
        path = b"%.2f %.2f m " % (x + r, y) + b" ".join(b"%.2f %.2f %.2f %.2f %.2f %.2f c" % c for c in curves)
        self.pages[-1].append(b"%s rg %s RG 0.6 w %s b" % (_rgb(fill), _rgb(stroke), path))

    def build(self):
        count = len(self.pages)
        kids = b" ".join(b"%d 0 R" % (5 + 2 * i) for i in range(count))
        objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
                   b"<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, count)]
        for font in (b"Helvetica", b"Helvetica-Bold"):
            objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /%s /Encoding /WinAnsiEncoding >>" % font)
        for i, page in enumerate(self.pages):
            stream = zlib.compress(b"\n".join(page))
            objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Resources << /Font "
                           b"<< /F1 3 0 R /F2 4 0 R >> >> /Contents %d 0 R >>" % (WIDTH, HEIGHT, 6 + 2 * i))
            objects.append(b"<< /Length %d /Filter /FlateDecode >>\nstream\n%s\nendstream" % (len(stream), stream))
        out, offsets = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"), []
        for number, body in enumerate(objects, 1):
            offsets.append(len(out))
            out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
        table = len(out)
        out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
        out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
        out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, table)
        return bytes(out)
