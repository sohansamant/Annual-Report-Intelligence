"""Generate a hand-drawn ("doodle") architecture diagram on notebook paper."""
import sys
from xml.sax.saxutils import escape

W, H = 1520, 1060
FONT = "'Comic Sans MS','Chalkboard SE','Comic Neue','Marker Felt','Segoe Print',cursive"
INK = "#2b2d42"
PEN = "#2f5aa8"
RED = "#d1495b"

out: list[str] = []
add = out.append


def text(x, y, lines, size=17, weight="normal", color=INK, anchor="middle", rotate=0, gap=None):
    if isinstance(lines, str):
        lines = [lines]
    gap = gap or size * 1.25
    rot = f' transform="rotate({rotate} {x} {y})"' if rotate else ""
    add(
        f'<text x="{x}" y="{y}" font-family="{FONT}" font-size="{size}" font-weight="{weight}" '
        f'fill="{color}" text-anchor="{anchor}"{rot}>'
    )
    for i, line in enumerate(lines):
        add(f'<tspan x="{x}" dy="{0 if i == 0 else gap}">{escape(line)}</tspan>')
    add("</text>")


def box(x, y, w, h, fill, title, sub=(), tsize=19, ssize=14.5):
    # Two slightly different sketchy outlines read as "drawn twice by hand".
    add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="{fill}" filter="url(#rough)"/>')
    add(
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="none" stroke="{INK}" '
        f'stroke-width="2.2" filter="url(#rough)"/>'
    )
    add(
        f'<rect x="{x + 2}" y="{y - 1}" width="{w - 3}" height="{h + 2}" rx="12" fill="none" '
        f'stroke="{INK}" stroke-width="1" opacity=".55" filter="url(#rough2)"/>'
    )
    cx = x + w / 2
    total = tsize * 1.2 + len(sub) * ssize * 1.25
    top = y + (h - total) / 2 + tsize * 0.95
    text(cx, top, title, size=tsize, weight="bold")
    if sub:
        text(cx, top + tsize * 1.2, list(sub), size=ssize, color="#444")


def arrow(d, color=INK, dashed=False, width=2.2, label=None, lx=0, ly=0, lsize=14, lcolor=None):
    dash = ' stroke-dasharray="7 6"' if dashed else ""
    add(
        f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width}" stroke-linecap="round"'
        f'{dash} marker-end="url(#head-{"pen" if color == PEN else "ink"})" filter="url(#rough2)"/>'
    )
    if label:
        text(lx, ly, label, size=lsize, color=lcolor or color)


def sticky(x, y, w, h, color, lines, rotate, size=15):
    add(f'<g transform="rotate({rotate} {x + w / 2} {y + h / 2})">')
    add(f'<rect x="{x + 4}" y="{y + 5}" width="{w}" height="{h}" fill="#000" opacity=".08"/>')
    add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{color}" filter="url(#rough2)"/>')
    add(
        f'<rect x="{x + w / 2 - 28}" y="{y - 9}" width="56" height="18" fill="#f5efd9" '
        f'opacity=".85" transform="rotate(-4 {x + w / 2} {y})"/>'
    )
    text(x + w / 2, y + 30, lines, size=size)
    add("</g>")


def cylinder(x, y, w, h, fill, title, sub):
    ry = 14
    add(
        f'<path d="M{x},{y + ry} v{h - 2 * ry} a{w / 2},{ry} 0 0 0 {w},0 v-{h - 2 * ry}" '
        f'fill="{fill}" stroke="{INK}" stroke-width="2.2" filter="url(#rough)"/>'
    )
    add(
        f'<ellipse cx="{x + w / 2}" cy="{y + ry}" rx="{w / 2}" ry="{ry}" fill="{fill}" '
        f'stroke="{INK}" stroke-width="2.2" filter="url(#rough)"/>'
    )
    text(x + w / 2, y + h / 2 + 10, title, size=19, weight="bold")
    text(x + w / 2, y + h / 2 + 32, list(sub), size=14, color="#444")


# --- paper -----------------------------------------------------------------
add(
    f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
    'role="img" aria-label="Architecture of the Annual Report RAG app: upload pipeline, '
    'question-answering pipeline, storage, model servers and evaluation">'
)
add(
    """<defs>
  <filter id="rough" x="-5%" y="-5%" width="110%" height="110%">
    <feTurbulence type="fractalNoise" baseFrequency="0.025" numOctaves="2" seed="4"/>
    <feDisplacementMap in="SourceGraphic" scale="4.5"/>
  </filter>
  <filter id="rough2" x="-5%" y="-5%" width="110%" height="110%">
    <feTurbulence type="fractalNoise" baseFrequency="0.04" numOctaves="2" seed="11"/>
    <feDisplacementMap in="SourceGraphic" scale="3"/>
  </filter>
  <marker id="head-ink" viewBox="0 0 12 12" refX="10" refY="6" markerWidth="11" markerHeight="11" orient="auto-start-reverse">
    <path d="M1,1 L10,6 L1,11" fill="none" stroke="#2b2d42" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
  </marker>
  <marker id="head-pen" viewBox="0 0 12 12" refX="10" refY="6" markerWidth="11" markerHeight="11" orient="auto-start-reverse">
    <path d="M1,1 L10,6 L1,11" fill="none" stroke="#2f5aa8" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
  </marker>
</defs>"""
)
add(f'<rect width="{W}" height="{H}" fill="#fdfaf0"/>')
for yy in range(104, H, 32):
    add(f'<line x1="0" y1="{yy}" x2="{W}" y2="{yy}" stroke="#bcd3ea" stroke-width="1"/>')
add(f'<line x1="86" y1="0" x2="86" y2="{H}" stroke="#ef9a9a" stroke-width="2"/>')
add(f'<line x1="91" y1="0" x2="91" y2="{H}" stroke="#ef9a9a" stroke-width="1"/>')
for hy in (180, H / 2, H - 180):
    add(f'<circle cx="40" cy="{hy}" r="15" fill="#e9e3d0" stroke="#d4ccb4" stroke-width="1.5"/>')

# --- title -------------------------------------------------------------------
text(118, 62, "Annual Report RAG — how it works", size=36, weight="bold", anchor="start")
add(f'<path d="M120,76 C 340,84 560,70 760,78" stroke="{RED}" stroke-width="3" fill="none" '
    'stroke-linecap="round" filter="url(#rough2)"/>')
text(1490, 60, ["ask a question about any annual report,", "get answers with a page number behind every figure"],
     size=16, color="#555", anchor="end")

# --- docker compose boundary ------------------------------------------------
add(
    f'<rect x="300" y="108" width="1200" height="640" rx="24" fill="none" stroke="{PEN}" '
    'stroke-width="2" stroke-dasharray="10 8" filter="url(#rough2)"/>'
)
text(1488, 742, "docker compose up  🐳", size=17, color=PEN, anchor="end", weight="bold")

# --- you + browser -----------------------------------------------------------
sx, sy = 190, 205  # stick figure
add(f'<g stroke="{INK}" stroke-width="2.4" fill="none" stroke-linecap="round" filter="url(#rough2)">')
add(f'<circle cx="{sx}" cy="{sy}" r="20" fill="#fff3a3"/>')
add(f'<path d="M{sx},{sy + 20} v58 M{sx},{sy + 40} l-30,18 M{sx},{sy + 40} l30,-14 '
    f'M{sx},{sy + 78} l-24,40 M{sx},{sy + 78} l24,40"/>')
add("</g>")
add(f'<path d="M{sx - 7},{sy + 2} h0.1 M{sx + 7},{sy + 2} h0.1" stroke="{INK}" stroke-width="4" stroke-linecap="round"/>')
add(f'<path d="M{sx - 8},{sy + 9} q8,7 16,0" stroke="{INK}" stroke-width="2" fill="none"/>')
text(sx, sy + 150, "you", size=18, weight="bold")

# Browser window
bx, by, bw, bh = 110, 400, 170, 160
add(f'<rect x="{bx}" y="{by}" width="{bw}" height="{bh}" rx="10" fill="#ffffff" stroke="{INK}" '
    'stroke-width="2.2" filter="url(#rough)"/>')
add(f'<line x1="{bx}" y1="{by + 26}" x2="{bx + bw}" y2="{by + 26}" stroke="{INK}" stroke-width="2" filter="url(#rough2)"/>')
for i, c in enumerate(("#f28b82", "#fdd663", "#81c995")):
    add(f'<circle cx="{bx + 16 + i * 16}" cy="{by + 13}" r="5" fill="{c}" stroke="{INK}" stroke-width="1"/>')
text(bx + bw / 2, by + 56, "Web UI", size=20, weight="bold")
text(bx + bw / 2, by + 80, ["React + Vite", "Chat · Documents ·", "Extracted Data"], size=14, color="#444")
text(bx + bw / 2, by + 150, "nginx :8080", size=13, color=PEN)

arrow(f"M{sx},{sy + 170} C {sx + 4},{sy + 180} {sx - 2},{by - 20} {sx},{by - 6}")

# --- FastAPI gateway ------------------------------------------------------------
gx, gy, gw, gh = 330, 150, 120, 520
box(gx, gy, gw, gh, "#e7f0ff", "FastAPI", ("routes →", "services →", "repositories"), tsize=21)
sticky(322, 560, 136, 92, "#ffd6e0", ["🛡 size guard", "1 TB upload?", "refused before", "a byte is read"], -4, size=13.5)

arrow(f"M{bx + bw},{by + 60} C {bx + bw + 20},{by + 40} {gx - 30},{gy + 120} {gx - 4},{gy + 110}",
      label="upload PDF", lx=262, ly=372, lsize=14, lcolor=INK)
arrow(f"M{bx + bw},{by + 110} L{gx - 4},{by + 110}", label="ask", lx=305, ly=by + 100, lsize=14)

# --- lane labels -----------------------------------------------------------------
text(485, 140, "① ingest a report", size=21, weight="bold", color=RED, anchor="start")
text(485, 430, "② ask a question", size=21, weight="bold", color=RED, anchor="start")

# --- ingest lane ----------------------------------------------------------------
Y1, H1 = 160, 104
ingest = [
    (480, 185, "#fff6c9", "Stream to disk", ("1 MB chunks", "SHA-256 on the fly", "dedupe by hash")),
    (705, 150, "#e8f7e4", "Docling", ("parse layout", "+ tables")),
    (895, 175, "#e8f7e4", "Chunker", ("tables kept whole", "section headings")),
    (1110, 150, "#e8f7e4", "Embed", ("batch → vectors",)),
    (1300, 185, "#fde4d0", "LLM extraction", ("FTEs + climate targets,", "quote must match PDF", "→ saved to Postgres")),
]
for x, w, fill, t, sub in ingest:
    box(x, Y1, w, H1, fill, t, sub)
arrow(f"M{gx + gw + 2},{Y1 + 50} L{ingest[0][0] - 6},{Y1 + 50}")
for (x1, w1, *_), (x2, *_r) in zip(ingest, ingest[1:]):
    arrow(f"M{x1 + w1 + 4},{Y1 + H1 / 2} L{x2 - 6},{Y1 + H1 / 2}")

# --- ask lane --------------------------------------------------------------------
Y2, H2 = 450, 112
ask = [
    (480, 185, "#e7f0ff", "Planner", ("which company?", "which year?")),
    (690, 175, "#e7f0ff", "Retriever", ("vector search", "+ scope filters")),
    (890, 175, "#e7f0ff", "Reranker", ("cross-encoder", "keeps the best 8")),
    (1090, 185, "#e7f0ff", "Generator", ("LLM answers only", "from passages,", "cites [^c1] [^c2]")),
    (1300, 185, "#d9f5d3", "Number verifier ✓", ("every figure vs", "the passage it cites", "EN + NL formats")),
]
for x, w, fill, t, sub in ask:
    box(x, Y2, w, H2, fill, t, sub, tsize=18)
arrow(f"M{gx + gw + 2},{Y2 + 56} L{ask[0][0] - 6},{Y2 + 56}")
for (x1, w1, *_), (x2, *_r) in zip(ask, ask[1:]):
    arrow(f"M{x1 + w1 + 4},{Y2 + H2 / 2} L{x2 - 6},{Y2 + H2 / 2}")

# SSE stream back to the browser
arrow(
    f"M{1392},{Y2 + H2 + 6} C 1380,700 900,690 600,676 C 420,668 300,640 {bx + bw / 2 + 30},{by + bh + 8}",
    color=PEN, width=2.6,
)
text(905, 668, "SSE stream back to the UI:  tokens → citations → unverified figures", size=16, color=PEN)
sticky(1296, 306, 200, 96, "#fff3a3", ["a figure the source", "doesn't print?", "flagged in amber ⚠"], 3, size=14)

# --- storage, models, eval -----------------------------------------------------------
cylinder(500, 790, 210, 150, "#f3ecff", "Postgres", ("docs · chunks · chats", "extracted datapoints"))
cylinder(760, 790, 170, 150, "#f3ecff", "Qdrant", ("vectors +", "payload filters"))

# chunker / extraction -> postgres ; embed -> qdrant ; retriever -> qdrant
arrow(f"M{972},{Y1 + H1 + 4} C 972,380 877,360 877,436 L877,600 C 877,700 700,730 660,784", dashed=True, width=1.6)
arrow(f"M{1185},{Y1 + H1 + 4} C 1185,380 1077,360 1077,436 L1077,600 C 1077,700 920,740 900,786", dashed=True, width=1.6)
arrow(f"M{777},{Y2 + H2 + 4} C 790,640 830,700 845,780", dashed=True, width=1.6)
text(800, 640, "search", size=13, color="#555")
text(925, 320, "chunks", size=13, color="#555", anchor="start")
text(1135, 320, "vectors", size=13, color="#555", anchor="start")

# model servers cloud (outside docker)
cx, cy = 1105, 860
add(
    f'<path d="M{cx - 130},{cy + 40} C {cx - 190},{cy + 40} {cx - 190},{cy - 30} {cx - 125},{cy - 30} '
    f'C {cx - 120},{cy - 85} {cx - 30},{cy - 95} {cx},{cy - 60} C {cx + 30},{cy - 105} {cx + 120},{cy - 90} '
    f'{cx + 125},{cy - 35} C {cx + 195},{cy - 35} {cx + 195},{cy + 40} {cx + 130},{cy + 40} Z" '
    f'fill="#eef6ff" stroke="{INK}" stroke-width="2.2" filter="url(#rough)"/>'
)
text(cx, cy - 22, "Model servers", size=20, weight="bold")
text(cx, cy + 2, ["LLM · embeddings · reranker", "OpenAI / Azure / own vLLM box"], size=14, color="#444")
arrow(f"M{1182},{Y2 + H2 + 4} C 1190,700 1140,740 1120,786", dashed=True, color=PEN, width=1.6)

# evaluation note
sticky(1300, 800, 190, 150, "#d7f2ff",
       ["📊 offline eval", "RAGAS judge +", "14 golden questions", "checked by hand", "against the PDFs"], -3, size=14.5)

# langfuse note
sticky(110, 800, 190, 120, "#e9e0ff",
       ["🔍 Langfuse", "traces every step", "(optional profile)"], 2, size=14.5)

# tiny doodles
add(f'<path d="M790,34 l6,14 l15,1 l-12,9 l4,15 l-13,-8 l-13,8 l4,-15 l-12,-9 l15,-1 z" '
    f'fill="#fdd663" stroke="{INK}" stroke-width="1.5" filter="url(#rough2)"/>')
text(118, 1040, "drawn with ♥ for the repo — FastAPI · Docling · Qdrant · Postgres · React · RAGAS",
     size=14, color="#777", anchor="start")

add("</svg>")
open(sys.argv[1], "w").write("\n".join(out))
print("wrote", sys.argv[1])
