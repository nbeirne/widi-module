#!/usr/bin/env python3
"""Build the two Glia boards (CTRL + core) (4HP, rev 0.4) from the schematic netlist.

    ctrl   kicad/glia-ctrl.kicad_pcb   2 layers. Jacks, encoder, LED and USB-C on the front (F,
                                       facing the panel); the two 1x14 SMD board-to-board headers
                                       and the USB CC resistors on the back.
    core   kicad/glia-core.kicad_pcb  4 layers (In1 = ground plane), parts on both sides. The
                                       1x14 sockets and the analog parts on the front (facing the
                                       UI board); ESP32-S3-MINI, power, MIDI and the two ribbon
                                       headers (bus power, expander) on the back.

Coordinates are panel coordinates in mm seen from the front (tools/layout.py); back-side parts
are mirrored, so a board always reads as seen through the panel.

Usage (KiCad 7+ Python):
    kicad-cli sch export netlist -o /tmp/glia.net kicad/glia-r04.kicad_sch
    python3 tools/gen_pcb.py core /tmp/glia.net            # place + export DSN for Freerouting
    python3 tools/gen_pcb.py core /tmp/glia.net routed.ses # place + import the routed session
"""
import math
import os
import re
import sys
import pcbnew

sys.path.insert(0, os.path.dirname(__file__))
from pcb_common import MM, vec, parse_netlist, load_fp, rect_outline, zone, fill_zones  # noqa: E402
from ses_import import import_ses  # noqa: E402
import layout as L  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
KDIR = os.path.join(HERE, '..', 'kicad')
LIBS = {'glia': os.path.join(KDIR, 'glia.pretty')}
F, B = 'F', 'B'

POWER_NETS = ['GND', '+12V', '-12V', '+3V3', '+5VA', '+3V3A', 'VBUS', '/Power/BUS_P1', '/Power/BUS_P10',
              '/Power/VIN_BUCK', '/Power/BUCK_SW', '/Power/LED_SW', 'VLED', 'VBUS_R', 'LED_5V']


# ---- anchors: where a footprint's "centre" is, relative to its origin --------------------------
def anchor_pad_mid(*names):
    def f(fp):
        ps = [p.GetPosition() for p in fp.Pads() if p.GetNumber() in names]
        return pcbnew.VECTOR2I(sum(p.x for p in ps) // len(ps), sum(p.y for p in ps) // len(ps))
    return f


def anchor_bbox(fp):
    ps = [p.GetPosition() for p in fp.Pads()]
    return pcbnew.VECTOR2I((min(p.x for p in ps) + max(p.x for p in ps)) // 2,
                           (min(p.y for p in ps) + max(p.y for p in ps)) // 2)


ANCHORS = {
    'SW1': anchor_pad_mid('MP'),           # encoder shaft
    'P1': lambda fp: pcbnew.VECTOR2I(0, anchor_pad_mid('1')(fp).y),   # pin column, pin 1
    'P2': lambda fp: pcbnew.VECTOR2I(0, anchor_pad_mid('1')(fp).y),
    'J22': lambda fp: anchor_bbox(fp),     # centre of the pin field
    'J21': lambda fp: anchor_bbox(fp),
    'J1': lambda fp: anchor_bbox(fp),
}

def col_rows(refs, x, y0, pitch=1.6, rot=0, side=F):
    return {r: (x, y0 + k * pitch, rot, side) for k, r in enumerate(refs)}


# ---- CTRL board ------------------------------------------------------------------------------------
CTRL_PLACE = {
    **{r: (x, y, 0, F) for r, (x, y) in L.JACKS.items()},
    'J3': (L.USB[0], L.USB[1], 90, F),
    'SW1': (L.ENCODER[0], L.ENCODER[1], 90, F),
    # addressable LEDs on the encoder corners (front), each with its 100 nF right behind it (back)
    **{f'D{8 + k}': (x, y, 0, F) for k, (x, y) in enumerate(L.LEDS)},
    **{f'C{54 + k}': (x, y + (2.5 if y < L.ENCODER[1] else -2.5), 0, B) for k, (x, y) in enumerate(L.LEDS)},
    # LED supply: L78L05 + diode, back side below the encoder
    'U14': (4.5, 39.0, 0, B), 'C58': (8.2, 38.6, 90, B), 'D12': (15.0, 37.6, 0, B), 'C59': (1.6, 34.0, 90, B),
    # encoder on an I2C GPIO expander (the CTRL board is an expander on the bus), behind the encoder
    'U15': (10.0, 26.0, 0, B), 'C60': (10.0, 30.6, 0, B),
    **col_rows(['R58', 'R59', 'C41', 'C42', 'R54'], 18.2, 44.5, pitch=3.0, rot=90, side=B),
    'P1': (L.B2B_X, L.B2B_Y[0], 0, B),
    'P2': (L.B2B_X, L.B2B_Y[1], 0, B),
    # USB-C CC pull-downs next to the receptacle, back side
    'R2': (2.1, L.USB[1] + 4.8, 90, B), 'R3': (2.1, L.USB[1] + 7.8, 90, B),
    'U13': (7.6, L.USB[1] + 7.6, 90, B),   # USB ESD, between the header legs
}

# ---- core board (rev 0.5, 2 layers) --------------------------------------------------------------
# Front (F, faces the UI board): DAC/ADC block at the top, exp-bus socket J20 and exl-conn J21 in
# the centre column with the output stages in the strips either side, power-entry parts at the
# bottom between the through-hole headers.
# Back (B): ESP32-S3-MINI at the top (antenna over the top edge), MIDI opto, MCU/USB support, the
# two bucks and the 5 V analog LDO, then the expander box header J22 (left), rear USB-C J2 on the
# right edge, the M3 standoff H1 and the eurorack power header J1.
def vcol(refs, x, y0, pitch=3.0, side=F):
    """0603s standing vertically (rot 90) in a column."""
    return {r: (x, y0 + k * pitch, 90, side) for k, r in enumerate(refs)}


SL = (1.55, 3.35, 5.15)          # left strip columns (vertical 0603s)
SR = (14.85, 16.65, 18.45)       # right strip columns
CORE_PLACE = {
    'U4': (L.ESP[0], L.ESP[1], 0, B),
    'J21': (L.CORE_J21[0], L.CORE_J21[1], 0, F),

    # ---- front, top block: DAC + level shifter, ADC + LDO, input dividers
    'U6': (4.9, 19.6, 0, F), 'C19': (10.0, 18.0, 90, F), 'C18': (4.9, 23.2, 0, F),
    'U10': (15.1, 19.6, 0, F), 'C20': (15.1, 23.2, 0, F),
    'U11': (4.9, 29.0, 0, F),
    'C43': (10.4, 26.0, 90, F), 'C44': (10.4, 29.0, 90, F), 'C45': (10.4, 32.0, 90, F),
    'U12': (14.6, 27.2, 0, F), 'C47': (18.3, 27.2, 90, F), 'C46': (14.6, 31.0, 0, F),
}
# input dividers: four channels, 3 vertical 0603s each (100k, 10k, 1 nF)
INPUT_COLS = {'R81': (1.55, 36.6), 'R82': (3.35, 36.6), 'C50': (5.15, 36.6),
              'R83': (1.55, 40.2), 'R84': (3.35, 40.2), 'C51': (5.15, 40.2),
              'R85': (14.85, 36.6), 'R86': (16.65, 36.6), 'C52': (18.45, 36.6),
              'R87': (14.85, 40.2), 'R88': (16.65, 40.2), 'C53': (18.45, 40.2)}
CORE_PLACE.update({r: (x, y, 90, F) for r, (x, y) in INPUT_COLS.items()})

CORE_PLACE.update({
    # ---- front, left strip: U7 (VREF buffer, CV5-7), U17 (CV8) and their resistors
    'U7': (3.35, 47.6, 90, F), 'C21': (1.55, 53.2, 90, F), 'C22': (3.35, 53.2, 90, F), 'C23': (5.15, 53.2, 90, F),
    # two loose columns per strip (3 mm apart) so tracks and vias fit between them
    **vcol(['R61', 'R62', 'C34', 'R63', 'R101', 'R102', 'C36', 'R103'], 2.0, 56.6),
    **vcol(['R71', 'R72', 'C35', 'R73'], 5.0, 56.6),
    # CV8 stage (U17) in the middle, in the space below the exl-conn
    'U17': (10.0, 74.0, 90, F), 'C62': (6.6, 73.0, 90, F), 'C63': (13.4, 73.0, 90, F),
    'R111': (7.4, 79.0, 90, F), 'R112': (9.2, 79.0, 90, F), 'C37': (11.0, 79.0, 90, F), 'R113': (12.8, 79.0, 90, F),
    # ---- front, right strip: U8 (CV1-4) and its resistors, bulk rail caps
    'U8': (16.65, 47.6, 90, F), 'C24': (SR[0], 53.2, 90, F), 'C25': (SR[1], 53.2, 90, F),
    **vcol(['R11', 'R12', 'C30', 'R13', 'R31', 'R32', 'C32', 'R33'], 15.0, 56.6),
    **vcol(['R21', 'R22', 'C31', 'R23', 'R41', 'R42', 'C33', 'R43'], 18.0, 56.6),
    'C26': (16.3, 82.4, 0, F), 'C27': (16.3, 85.0, 0, F),
    # ---- front, bottom: rear-USB ESD + CC, rail decoupling and steering diodes between J22's pins and H1/J1
    'R6': (8.9, 86.6, 90, F), 'R7': (10.7, 86.6, 90, F),
    'U16': (10.0, 92.0, 90, F),
    'C3': (8.9, 96.4, 90, F), 'C4': (11.1, 96.4, 90, F),
    'C1': (8.4, 100.8, 90, F), 'C2': (10.75, 100.8, 90, F),
    'D1': (8.9, 106.6, 90, F), 'D2': (11.2, 106.6, 90, F), 'D3': (8.9, 112.6, 90, F), 'D4': (11.2, 112.6, 90, F),

    # ---- back, under the module: ESP32 support (MIDI IN opto moved to the UI board)
    'C15': (3.0, 37.0, 90, B), 'C17': (6.0, 41.0, 90, B),
    'C16': (16.6, 36.0, 0, B), 'R1': (16.6, 39.0, 0, B), 'R95': (15.0, 42.6, 0, B),
    # ---- back, MCU/USB band
    **col_rows(['R90', 'R91', 'R94'], 17.6, 46.0, pitch=1.8, side=B),
    'SW2': (16.4, 57.4, 90, B),
    # ---- back, power: 3.3 V buck (left), LED 5 V buck + analog 5 V LDO (right)
    'D5': (3.4, 65.4, 0, B), 'D13': (3.4, 68.4, 0, B),
    'C5': (3.4, 73.0, 0, B), 'U1': (3.4, 76.0, 0, B), 'C6': (7.2, 76.0, 90, B),
    'L1': (3.4, 80.2, 0, B), 'C7': (7.9, 80.6, 90, B), 'C8': (7.9, 69.6, 90, B),
    'C58': (11.8, 65.4, 0, B), 'U14': (11.8, 68.6, 0, B), 'C60': (15.0, 68.6, 90, B),
    'L2': (11.8, 73.0, 0, B), 'C59': (15.6, 73.4, 90, B), 'C70': (18.2, 73.4, 90, B),
    'U3': (12.6, 79.4, 0, B), 'C12': (17.0, 66.0, 90, B), 'C13': (16.6, 79.8, 90, B), 'C14': (18.6, 79.8, 90, B),
    # ---- back, bottom: connectors and the standoff
    'J22': (L.CORE_J22[0], L.CORE_J22[1], 0, B),
    'J2': (L.CORE_USB[0], L.CORE_USB[1], L.CORE_USB[2], B),
    'H1': (L.CORE_H1[0], L.CORE_H1[1], 0, B),
    'J1': (L.CORE_J1[0], L.CORE_J1[1], 0, B),
})

BOARDS = {
    'ctrl': dict(out='glia-ctrl', place=CTRL_PLACE, copper=2, outline=(L.BX0, L.CTRL_Y0, L.BX1, L.CTRL_Y1)),
    'core': dict(out='glia-core', place=CORE_PLACE, copper=4, pour_gnd=True, in1_signal=True, outline=(L.BX0, L.CORE_Y0, L.BX1, L.CORE_Y1)),
}


def cu_layers(n):
    return [pcbnew.F_Cu, pcbnew.B_Cu] if n == 2 else [pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu]


def dsn_edge_band(path, outline, copper, band=0.3):
    """Keep copper out of a thin band along the left, right and top board edges. Freerouting
    only keeps its default clearance (0.15 mm) to the outline and lets copper touch a keepout;
    the board rule asks for 0.25 mm."""
    x0, y0, x1, y1 = outline
    u = lambda v: '%g' % (v * 1000)
    lay = ['F.Cu', 'B.Cu'] if copper == 2 else ['F.Cu', 'In1.Cu', 'In2.Cu', 'B.Cu']
    ko = ''
    for L in lay:
        for a, c, b, d in ((x0, y0, x0 + band, y1), (x1 - band, y0, x1, y1), (x0, y0, x1, y0 + band)):
            ko += '    (keepout "" (polygon %s 0  %s -%s  %s -%s  %s -%s  %s -%s  %s -%s))\n' % (
                L, u(a), u(c), u(b), u(c), u(b), u(d), u(a), u(d), u(a), u(c))
    s = open(path).read()
    i = s.index('    (via "')
    open(path, 'w').write(s[:i] + ko + s[i:])


def dsn_power_class(path, copper, pour_gnd=False):
    """Move the power nets into the DSN 'Power' class so Freerouting routes them wider."""
    s = open(path).read()
    present = set(re.findall(r'\(net\s+("[^"]*"|\S+)', s))
    q = lambda n: '"%s"' % n if re.search(r'[\s&()"]', n) or n[0] in '+-/' and ' ' in n else n
    nets = [n for n in POWER_NETS if q(n) in present]
    m = re.search(r'\(class kicad_default ""(.*?)\(circuit', s, re.S)
    names = m.group(1)
    for n in nets:
        names = re.sub(r'(?<=[\s])' + re.escape(q(n)) + r'(?=[\s])', '', names, count=1)
    s = s[:m.start(1)] + names + s[m.end(1):]
    # 4 layers: ground is not routed (fan-out vias reach the In1 plane): keep only one GND pin in
    # the netlist so Freerouting has nothing to connect, and fix the fan-out wires and vias in place.
    pour_gnd = pour_gnd or copper == 4
    pw = [n for n in nets if not (pour_gnd and n == 'GND')]
    if pour_gnd:
        m = re.search(r'\(net GND\s*\(pins\s+(\S+)[^)]*\)', s)
        if m:
            s = s[:m.start()] + '(net GND\n      (pins ' + m.group(1) + ')' + s[m.end():]
        s = re.sub(r'(\(net GND\)\s*\(type) route\)', r'\1 fix)', s)
        s = re.sub(r'(\(via [^()]*\(net GND\)\s*\(type) route\)', r'\1 fix)', s)
    s = s.replace('(class Power\n', '(class Power ' + ' '.join(q(n) for n in pw) + '\n', 1)
    open(path, 'w').write(s)


def set_project_netclasses(pro):
    import json
    src = os.path.join(KDIR, 'glia-r04.kicad_pro')
    d = json.load(open(pro if os.path.exists(pro) else src))
    d['net_settings']['netclass_patterns'] = [{'netclass': 'Power', 'pattern': n} for n in POWER_NETS]
    for c in d['net_settings']['classes']:
        c['clearance'] = 0.13
        if c['name'] == 'Power':
            c['track_width'] = 0.3
    json.dump(d, open(pro, 'w'), indent=2)


def fanout_gnd(board, gnd, outline):
    """Give every SMD ground pad a short track and a via to the ground plane (In1 on 4 layers,
    the pours on 2 layers)."""
    bx0, by0, bx1, by1 = outline
    pads = [p for fp in board.GetFootprints() for p in fp.Pads()]
    vias = [v for v in board.GetTracks() if v.Type() == pcbnew.PCB_VIA_T]
    holes = [p for p in pads if p.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH)]
    VR, CL = MM(0.3), MM(0.2)
    keepouts = [z for z in board.Zones() if z.GetIsRuleArea() and z.GetDoNotAllowVias()] + \
               [z for fp in board.GetFootprints() for z in fp.Zones() if z.GetIsRuleArea() and z.GetDoNotAllowVias()]

    def ok_point(pt, rad, layers, own):
        for p in pads:
            if p is own or p.GetNetCode() == gnd.GetNetCode() and p.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH:
                continue
            for l in layers:
                if p.IsOnLayer(l) and p.GetEffectiveShape(l).Collide(pt, rad + CL):
                    return False
        return True

    added = 0
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if pad.GetNetCode() != gnd.GetNetCode() or pad.GetAttribute() != pcbnew.PAD_ATTRIB_SMD:
                continue
            layer = pcbnew.B_Cu if pad.IsOnLayer(pcbnew.B_Cu) else pcbnew.F_Cu
            c = pad.GetPosition()
            if fp.GetReference() == 'U4' and (pad.GetNumber() == '61' or
                                              46 <= int(pad.GetNumber()) <= 60 and pad.GetNumber() not in ('47', '53', '59')):
                continue  # module ground grid and top row: stitched/joined separately
            half = max(pad.GetSize().x, pad.GetSize().y) / 2
            best = None
            for dist in [half + MM(0.5) + MM(0.2) * k for k in range(10)]:
                for ang in range(0, 360, 30):
                    a = math.radians(ang)
                    v = pcbnew.VECTOR2I(int(c.x + dist * math.cos(a)), int(c.y + dist * math.sin(a)))
                    if not (MM(bx0 + 0.7) < v.x < MM(bx1 - 0.7) and MM(by0 + 0.9) < v.y < MM(by1 - 0.7)):
                        continue
                    if not ok_point(v, VR, (pcbnew.F_Cu, pcbnew.B_Cu), pad):
                        continue
                    if any(z.Outline().Collide(v, VR + MM(0.1)) for z in keepouts):
                        continue
                    if any((v - o.GetPosition()).EuclideanNorm() < VR * 2 + CL for o in vias):
                        continue
                    if any((v - h.GetPosition()).EuclideanNorm() < VR + h.GetDrillSize().x / 2 + MM(0.25) for h in holes):
                        continue
                    steps = 6
                    if not all(ok_point(pcbnew.VECTOR2I(int(c.x + (v.x - c.x) * k / steps), int(c.y + (v.y - c.y) * k / steps)),
                                        MM(0.2), (layer,), pad) for k in range(1, steps)):
                        continue
                    best = v
                    break
                if best:
                    break
            if not best:
                # join a neighbouring ground pad of the same part instead
                mate = min((q for q in fp.Pads() if q.GetPosition() != c and q.GetNetCode() == gnd.GetNetCode()
                            and q.IsOnLayer(layer)), key=lambda q: (q.GetPosition() - c).EuclideanNorm(), default=None)
                if mate is not None and (mate.GetPosition() - c).EuclideanNorm() < MM(1.5):
                    t = pcbnew.PCB_TRACK(board)
                    t.SetStart(c); t.SetEnd(mate.GetPosition()); t.SetWidth(MM(0.2)); t.SetLayer(layer); t.SetNet(gnd)
                    board.Add(t)
                    continue
                print('no fanout for', fp.GetReference(), pad.GetNumber())
                continue
            t = pcbnew.PCB_TRACK(board)
            t.SetStart(c); t.SetEnd(best); t.SetWidth(MM(0.3)); t.SetLayer(layer); t.SetNet(gnd)
            board.Add(t)
            v = pcbnew.PCB_VIA(board)
            v.SetPosition(best); v.SetWidth(MM(0.6)); v.SetDrill(MM(0.3)); v.SetNet(gnd)
            board.Add(v); vias.append(v); added += 1
    print('ground fanout vias:', added)


def place(fp, ref, x, y, rot, side):
    fp.SetPosition(vec(0, 0))
    if side == B:
        fp.Flip(fp.GetPosition(), True)
    fp.SetOrientationDegrees(rot if side == F else (rot + 180) % 360)
    a = ANCHORS[ref](fp) if ref in ANCHORS else pcbnew.VECTOR2I(0, 0)
    fp.SetPosition(vec(x, y) - a)


def build(name, netfile, ses=None):
    cfg = BOARDS[name]
    PLACE, copper = cfg['place'], cfg['copper']
    bx0, by0, bx1, by1 = cfg['outline']
    comps, nets = parse_netlist(netfile)
    board = pcbnew.CreateEmptyBoard()
    board.SetCopperLayerCount(copper)
    ds = board.GetDesignSettings()
    ds.SetBoardThickness(MM(1.6))
    ds.m_MinClearance = MM(0.13)
    ds.m_TrackMinWidth = MM(0.15)
    ds.m_ViasMinSize = MM(0.6)
    ds.m_MinThroughDrill = MM(0.3)
    ds.m_ViasMinAnnularWidth = MM(0.13)
    ds.m_CopperEdgeClearance = MM(0.25)
    ds.m_HoleClearance = MM(0.18)
    ns = ds.m_NetSettings
    dflt = ns.m_DefaultNetClass
    dflt.SetClearance(MM(0.15)); dflt.SetTrackWidth(MM(0.15))
    dflt.SetViaDiameter(MM(0.6)); dflt.SetViaDrill(MM(0.3))
    pwr = pcbnew.NETCLASS('Power')
    pwr.SetClearance(MM(0.15)); pwr.SetTrackWidth(MM(0.3))
    pwr.SetViaDiameter(MM(0.7)); pwr.SetViaDrill(MM(0.35))
    ns.m_NetClasses['Power'] = pwr

    refs = [r for r in comps if r in PLACE]
    used = {n for n, nodes in nets.items() if any(r in PLACE for r, _ in nodes)}
    netinfo = {}
    for n in sorted(used):
        ni = pcbnew.NETINFO_ITEM(board, n)
        board.Add(ni)
        netinfo[n] = ni
    pinnet = {(r, p): n for n, nodes in nets.items() for r, p in nodes}

    for ref in sorted(refs):
        value, fpid = comps[ref]
        fp = load_fp(LIBS, fpid)
        fp.SetReference(ref)
        fp.SetValue(value)
        if ref == 'U4':
            # Drop the module's 0.2 mm thermal vias (stitching vias are added below) and its
            # library keep-out; our own antenna keep-out is the overhang itself.
            for pad in list(fp.Pads()):
                if pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH:
                    fp.Remove(pad)
            for z in list(fp.Zones()):
                fp.Remove(z)
        if 'LED_D3.0mm' in fpid:
            for pad in fp.Pads():
                pad.SetDrillSize(pcbnew.VECTOR2I(MM(0.8), MM(0.8)))
        board.Add(fp)
        place(fp, ref, *PLACE[ref])
        for pad in fp.Pads():
            n = pinnet.get((ref, pad.GetNumber()))
            if n:
                pad.SetNet(netinfo[n])
    missing = [r for r in PLACE if r not in comps]
    if missing:
        print('placed but not in netlist:', missing)

    rect_outline(board, bx0, by0, bx1, by1, r=1.0)
    CU = cu_layers(copper)
    gnd = netinfo['GND']
    outline = [(bx0, by0), (bx1, by0), (bx1, by1), (bx0, by1)]
    if 'U4' in PLACE:
        # Module ground: four vias in the corners between the 3 x 3 ground pads, and a track
        # joining the row of ground pads along the module's top edge (fanned out at 47/53/59).
        u4 = board.FindFootprintByReference('U4')
        grid = [p.GetPosition() for p in u4.Pads() if p.GetNumber() == '61']
        cx = sorted({p.x for p in grid}); cy = sorted({p.y for p in grid})
        for x in ((cx[0] + cx[1]) // 2, (cx[1] + cx[2]) // 2):
            for y in ((cy[0] + cy[1]) // 2, (cy[1] + cy[2]) // 2):
                v = pcbnew.PCB_VIA(board)
                v.SetPosition(pcbnew.VECTOR2I(x, y))
                v.SetWidth(MM(0.6)); v.SetDrill(MM(0.3)); v.SetNet(gnd)
                board.Add(v)
        row = {p.GetNumber(): p.GetPosition() for p in u4.Pads()}
        t = pcbnew.PCB_TRACK(board)
        t.SetStart(row['46']); t.SetEnd(row['60']); t.SetWidth(MM(0.4)); t.SetLayer(pcbnew.B_Cu); t.SetNet(gnd)
        board.Add(t)
    # Thin keep-out ring along the edges so Freerouting keeps tracks 0.35 mm off the edge.
    k = 0.12
    for pts in ([(bx0, by0), (bx1, by0), (bx1, by0 + k), (bx0, by0 + k)],
                [(bx0, by1 - k), (bx1, by1 - k), (bx1, by1), (bx0, by1)],
                [(bx0, by0), (bx0 + k, by0), (bx0 + k, by1), (bx0, by1)],
                [(bx1 - k, by0), (bx1, by0), (bx1, by1), (bx1 - k, by1)]):
        zone(board, None, None, pts, keepout=True, ko_pour=False, layers=CU)
    if copper == 4 and not cfg.get('in1_signal'):
        board.SetLayerType(pcbnew.In1_Cu, pcbnew.LT_POWER)
        zone(board, gnd, pcbnew.In1_Cu, outline, name='GND_In1')
    fanout_gnd(board, gnd, cfg['outline'])
    if ses:
        import_ses(board, ses, netinfo, skip_nets=('GND',) if copper == 4 or cfg.get('pour_gnd') else ())
    return board


def add_ground_pours(board, outline, copper, in1_signal=False):
    gnd = board.FindNet('GND')
    bx0, by0, bx1, by1 = outline
    pts = [(bx0, by0), (bx1, by0), (bx1, by1), (bx0, by1)]
    for layer in cu_layers(copper):
        if layer != pcbnew.In1_Cu or in1_signal:
            zone(board, gnd, layer, pts, name='GND_' + board.GetLayerName(layer).split('.')[0])
    for fp in board.GetFootprints():
        if fp.GetReference() in ('J1', 'J22', 'SW1', 'J20', 'J21', 'J3'):
            for pad in fp.Pads():
                if pad.GetNetname() == 'GND':
                    pad.SetZoneConnection(pcbnew.ZONE_CONNECTION_FULL)


def main(name, netfile, ses=None):
    from finish_routes import finish
    cfg = BOARDS[name]
    out = os.path.join(KDIR, cfg['out'] + '.kicad_pcb')
    b = build(name, netfile, ses)
    b.Save(out)
    b = pcbnew.LoadBoard(out)  # the pcbnew API is only reliable on a board loaded from disk
    if ses:
        # the session repeats fan-out vias that were already in the DSN: drop exact duplicates
        kept = []
        for v in [t for t in b.GetTracks() if t.Type() == pcbnew.PCB_VIA_T]:
            if any(o.GetNetCode() == v.GetNetCode() and (o.GetPosition() - v.GetPosition()).EuclideanNorm() < 10000
                   for o in kept):
                b.Remove(v)
            else:
                kept.append(v)
        finish(b, skip=('GND',) if cfg['copper'] == 4 or cfg.get('pour_gnd') else ())
    dsn = os.path.splitext(out)[0] + '.dsn'
    pcbnew.ExportSpecctraDSN(b, dsn)
    dsn_power_class(dsn, cfg['copper'], cfg.get('pour_gnd', False))
    dsn_edge_band(dsn, cfg['outline'], cfg['copper'])
    print('exported', dsn)
    if ses:
        add_ground_pours(b, cfg['outline'], cfg['copper'], cfg.get('in1_signal', False))
        fill_zones(b)
    b.Save(out)
    print('saved', out)
    set_project_netclasses(os.path.splitext(out)[0] + '.kicad_pro')


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
