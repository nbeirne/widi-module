#!/usr/bin/env python3
"""Build the 4HP front panel as a PCB (panel/glia-ctrl-panel.kicad_pcb).

FR4 1.6 mm, white solder mask, black silkscreen, ENIG. Coordinates come from tools/layout.py:
x = 0..20 mm from the left edge, y = 0..128.5 mm from the top. The only copper is the exposed
rings around the jacks and the LED, well below the ESP32 antenna, so the panel does not shield it.
"""
import os
import sys
import pcbnew

sys.path.insert(0, os.path.dirname(__file__))
from pcb_common import MM, vec, rect_outline, circle, text  # noqa: E402
import layout as L  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, '..', 'panel', 'glia-ctrl-panel.kicad_pcb')

W, H = L.W, L.H
HOLE_X = (L.MOUNT_X,)         # 4HP: one rail screw top and bottom
HOLE_Y = (3.0, H - 3.0)
JACK_HOLE = 6.2               # Thonkiconn PJ398SM / PJ366ST bushing is 6 mm
ENC_HOLE = 7.2                # Alps EC11E M7 bushing
LED_HOLE = 3.2                # 3 mm LED
USB_SLOT = (3.8, 9.4)         # USB-C plug overmould clearance (w x h), long axis vertical


def npth(board, x, y, d, slot=0.0, vertical=False):
    """Non-plated hole (or slot) via a one-pad footprint."""
    fp = pcbnew.FOOTPRINT(board)
    fp.SetReference('H')
    fp.Reference().SetVisible(False)
    fp.Value().SetVisible(False)
    fp.SetAttributes(pcbnew.FP_EXCLUDE_FROM_BOM | pcbnew.FP_EXCLUDE_FROM_POS_FILES | pcbnew.FP_BOARD_ONLY)
    pad = pcbnew.PAD(fp)
    pad.SetAttribute(pcbnew.PAD_ATTRIB_NPTH)
    ls = pcbnew.LSET(); ls.AddLayer(pcbnew.F_Mask); ls.AddLayer(pcbnew.B_Mask)
    pad.SetLayerSet(ls)
    if slot:
        pad.SetShape(pcbnew.PAD_SHAPE_OVAL)
        pad.SetDrillShape(pcbnew.PAD_DRILL_SHAPE_OBLONG)
        pad.SetSize(pcbnew.VECTOR2I(MM(d + slot), MM(d)))
        pad.SetDrillSize(pcbnew.VECTOR2I(MM(d + slot), MM(d)))
    else:
        pad.SetShape(pcbnew.PAD_SHAPE_CIRCLE)
        pad.SetSize(pcbnew.VECTOR2I(MM(d), MM(d)))
        pad.SetDrillSize(pcbnew.VECTOR2I(MM(d), MM(d)))
    fp.Add(pad)
    board.Add(fp)
    fp.SetPosition(vec(x, y))
    if vertical:
        fp.SetOrientationDegrees(90)
    return fp


def ring(board, x, y, d_in, d_out):
    """Exposed (ENIG) copper ring around a hole on the front, drawn as a thick circle."""
    w = (d_out - d_in) / 2
    for layer in (pcbnew.F_Cu, pcbnew.F_Mask):
        circle(board, x, y, (d_in + d_out) / 2, layer, width=w)


def seg(board, a, b, w=0.15, layer=pcbnew.F_SilkS):
    sh = pcbnew.PCB_SHAPE(board)
    sh.SetShape(pcbnew.SHAPE_T_SEGMENT)
    sh.SetStart(vec(*a)); sh.SetEnd(vec(*b))
    sh.SetLayer(layer); sh.SetWidth(MM(w))
    board.Add(sh)


def hatch(board, x0, y0, x1, y1, holes, boxes, pitch=0.7, w=0.15, angle=45):
    """Thin diagonal silkscreen stripes filling a rectangle, stopping short of the circles
    (x, y, r) and rectangles (x0, y0, x1, y1) given, so rings and labels stay clear."""
    import math
    dx, dy = math.cos(math.radians(angle)), -math.sin(math.radians(angle))
    nx, ny = -dy, dx                       # stripe normal
    corners = [(x0, y0), (x1, y0), (x0, y1), (x1, y1)]
    ds = [cx * nx + cy * ny for cx, cy in corners]
    d = min(ds) + pitch / 2
    while d < max(ds):
        # line: p(t) = (nx*d, ny*d) + t*(dx, dy); clip to the rectangle
        px, py = nx * d, ny * d
        lo, hi = -1e9, 1e9
        for p0, dd, a, b in ((px, dx, x0, x1), (py, dy, y0, y1)):
            if abs(dd) < 1e-12:
                if not (a <= p0 <= b):
                    lo, hi = 1, 0
                continue
            t0, t1 = sorted(((a - p0) / dd, (b - p0) / dd))
            lo, hi = max(lo, t0), min(hi, t1)
        cuts = []
        for cx, cy, r in holes:
            fx, fy = px - cx, py - cy
            bq = fx * dx + fy * dy
            disc = bq * bq - (fx * fx + fy * fy - r * r)
            if disc > 0:
                cuts.append((-bq - math.sqrt(disc), -bq + math.sqrt(disc)))
        for bx0, by0, bx1, by1 in boxes:
            l2, h2 = -1e9, 1e9
            for p0, dd, a, b in ((px, dx, bx0, bx1), (py, dy, by0, by1)):
                if abs(dd) < 1e-12:
                    if not (a <= p0 <= b):
                        l2, h2 = 1, 0
                    continue
                t0, t1 = sorted(((a - p0) / dd, (b - p0) / dd))
                l2, h2 = max(l2, t0), min(h2, t1)
            if l2 < h2:
                cuts.append((l2, h2))
        t = lo
        for c0, c1 in sorted(cuts) + [(hi, hi)]:
            e = min(c0, hi)
            if e - t > 0.3:
                seg(board, (px + t * dx, py + t * dy), (px + e * dx, py + e * dy), w)
            t = max(t, c1)
            if t >= hi:
                break
        d += pitch


def label(board, txt, x, y, size=1.4):
    text(board, txt, x, y, size, thick=0.25)
    return (x - len(txt) * size * 0.45 - 0.5, y - size / 2 - 0.5, x + len(txt) * size * 0.45 + 0.5, y + size / 2 + 0.5)


def build():
    board = pcbnew.CreateEmptyBoard()
    board.SetCopperLayerCount(2)
    rect_outline(board, 0, 0, W, H, r=0.5)
    for x in HOLE_X:
        for y in HOLE_Y:
            npth(board, x, y, 3.2, slot=2.0)

    text(board, 'CTRL', W / 2, 12.5, 3.6, thick=0.7, bold=True)

    # Encoder (the knob covers the hole edge) with a status LED on each corner, gold-ringed like the jacks.
    npth(board, *L.ENCODER, ENC_HOLE)
    for x, y in L.LEDS:
        npth(board, x, y, LED_HOLE)
        ring(board, x, y, LED_HOLE + 0.4, LED_HOLE + 1.6)

    jack_ring = JACK_HOLE + 2.4
    boxes = []
    for ref, (x, y) in L.JACKS.items():
        npth(board, x, y, JACK_HOLE)
        ring(board, x, y, JACK_HOLE + 0.4, jack_ring)
        boxes.append(label(board, L.LABELS[ref], x, y - 6.2))
    # USB-C: rounded vertical slot left of MIDI IN
    w, h = USB_SLOT
    npth(board, *L.USB, w, slot=h - w, vertical=True)
    boxes.append(label(board, L.LABELS['J3'], L.USB[0], L.USB[1] - 6.2))

    # Two sections, IN (USB, MIDI IN, CV1/CV2) and OUT (CV1..CV6): a solid rule on top of each,
    # with the section name knocked out of a black tab in the middle of the rule.
    for title, key in L.SECTION_TITLES.items():
        y = L.SECTIONS[key][0] if key == 'io' else L.SECTIONS['in'][1]
        t = text(board, title, W / 2, y, 1.5, thick=0.3, bold=True)
        t.SetIsKnockout(True)
        half = pcbnew.ToMM(t.GetBoundingBox().GetWidth()) / 2 + 0.4   # rule stops at the tab
        seg(board, (0.6, y), (W / 2 - half, y), w=0.3)
        seg(board, (W / 2 + half, y), (W - 0.6, y), w=0.3)
        boxes.append((W / 2 - half, y - 1.5, W / 2 + half, y + 1.5))   # keep the stripes off the tab
    # The MIDI/USB band is darkened with thin stripes.
    y0, y1 = L.SECTIONS['io']
    ux, uy = L.USB
    holes = [(x, y, jack_ring / 2 + 0.5) for (x, y) in L.JACKS.values() if y0 < y < y1]
    usb_box = [(ux - w / 2 - 0.9, uy - h / 2 - 0.9, ux + w / 2 + 0.9, uy + h / 2 + 0.9)]
    hatch(board, 0.6, y0, W - 0.6, y1, holes, boxes + usb_box)
    return board


if __name__ == '__main__':
    b = build()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    b.Save(OUT)
    print('saved', OUT)
