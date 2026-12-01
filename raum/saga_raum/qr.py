"""QR-Code des Kopplungs-Links als SVG (Fedora: python3-qrcode; segno, falls vorhanden, als Ersatz).
Das SVG zeichnet dieser Dienst selbst aus der Modulmatrix (keine fremden Attribute, keine Skripte)."""
from xml.sax.saxutils import escape

RAND = 4


def _matrix(text):
    try:
        import qrcode
        q = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=0)
        q.add_data(text)
        q.make(fit=True)
        return [[bool(x) for x in row] for row in q.get_matrix()]
    except ImportError:
        import segno
        return [[bool(x) for x in row] for row in segno.make(text, error="m", micro=False).matrix]


def svg(text, titel="QR-Code"):
    m = _matrix(text)
    n = len(m)
    g = n + 2 * RAND
    teile = []
    for y, row in enumerate(m):
        x = 0
        while x < n:
            if row[x]:
                s = x
                while x < n and row[x]:
                    x += 1
                teile.append(f"M{s + RAND} {y + RAND}h{x - s}v1h{s - x}z")
            else:
                x += 1
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {g} {g}" shape-rendering="crispEdges" role="img">'
            f"<title>{escape(titel)}</title>"
            f'<rect width="{g}" height="{g}" fill="#ffffff"/><path fill="#000000" d="{"".join(teile)}"/></svg>')
