"""Shared helpers for building the Glia boards with the KiCad 7+ pcbnew API."""
import re
import pcbnew

MM = pcbnew.FromMM
KICAD_FP = '/usr/share/kicad/footprints/'


def vec(x, y):
    return pcbnew.VECTOR2I(MM(x), MM(y))


def parse_netlist(path):
    """Return ({ref: (value, footprint)}, {net_name: [(ref, pin), ...]}) from a KiCad netlist."""
    s = open(path).read()
    comps = {}
    for m in re.finditer(r'\(comp \(ref "([^"]+)"\)\s*\(value "([^"]*)"\)(.*?)\(libsource', s, re.S):
        fp = re.search(r'\(footprint "([^"]*)"', m.group(3))
        comps[m.group(1)] = (m.group(2), fp.group(1) if fp else '')
    nets = {}
    for m in re.finditer(r'\(net \(code "\d+"\) \(name "([^"]*)"\)(.*?)(?=\(net \(code|\Z)', s, re.S):
        nets[m.group(1)] = re.findall(r'\(node \(ref "([^"]+)"\) \(pin "([^"]+)"\)', m.group(2))
    return comps, nets


def load_fp(libdirs, fpid):
    lib, name = fpid.split(':')
    path = libdirs.get(lib, KICAD_FP + lib + '.pretty')
    fp = pcbnew.FootprintLoad(path, name)
    if fp is None:
        raise RuntimeError('footprint not found: ' + fpid)
    fp.SetFPID(pcbnew.LIB_ID(lib, name))
    return fp


def rect_outline(board, x0, y0, x1, y1, r=0.0, layer=pcbnew.Edge_Cuts, width=0.1):
    """Rectangle (optionally rounded corners) on a graphic layer."""
    def seg(a, b):
        s = pcbnew.PCB_SHAPE(board)
        s.SetShape(pcbnew.SHAPE_T_SEGMENT)
        s.SetStart(vec(*a)); s.SetEnd(vec(*b))
        s.SetLayer(layer); s.SetWidth(MM(width))
        board.Add(s)

    def arc(c, start, mid, end):
        s = pcbnew.PCB_SHAPE(board)
        s.SetShape(pcbnew.SHAPE_T_ARC)
        s.SetArcGeometry(vec(*start), vec(*mid), vec(*end))
        s.SetLayer(layer); s.SetWidth(MM(width))
        board.Add(s)
    if r <= 0:
        pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
        for a, b in zip(pts, pts[1:]):
            seg(a, b)
        return
    k = r * (1 - 0.70710678)
    seg((x0 + r, y0), (x1 - r, y0)); seg((x1, y0 + r), (x1, y1 - r))
    seg((x1 - r, y1), (x0 + r, y1)); seg((x0, y1 - r), (x0, y0 + r))
    arc(None, (x1 - r, y0), (x1 - k, y0 + k), (x1, y0 + r))
    arc(None, (x1, y1 - r), (x1 - k, y1 - k), (x1 - r, y1))
    arc(None, (x0 + r, y1), (x0 + k, y1 - k), (x0, y1 - r))
    arc(None, (x0, y0 + r), (x0 + k, y0 + k), (x0 + r, y0))


def circle(board, x, y, d, layer, width=0.1, fill=False):
    s = pcbnew.PCB_SHAPE(board)
    s.SetShape(pcbnew.SHAPE_T_CIRCLE)
    s.SetCenter(vec(x, y)); s.SetEnd(vec(x + d / 2, y))
    s.SetLayer(layer); s.SetWidth(MM(width))
    if fill:
        s.SetFilled(True)
    board.Add(s)
    return s


def text(board, txt, x, y, size, layer=pcbnew.F_SilkS, thick=None, bold=False, mirror=False, justify=0, angle=0):
    t = pcbnew.PCB_TEXT(board)
    t.SetText(txt)
    t.SetPosition(vec(x, y))
    t.SetLayer(layer)
    t.SetTextSize(pcbnew.VECTOR2I(MM(size), MM(size)))
    t.SetTextThickness(MM(thick if thick else size * 0.15))
    t.SetBold(bold)
    t.SetMirrored(mirror)
    if angle:
        t.SetTextAngleDegrees(angle)
    if justify < 0:
        t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_LEFT)
    elif justify > 0:
        t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_RIGHT)
    board.Add(t)
    return t


def zone(board, net, layer, pts, priority=0, clearance=0.25, min_w=0.2, name='',
         keepout=False, ko_tracks=True, ko_vias=True, ko_pads=False, ko_pour=True, ko_fp=False, layers=None):
    z = pcbnew.ZONE(board)
    if layers:
        ls = pcbnew.LSET()
        for l in layers:
            ls.AddLayer(l)
        z.SetLayerSet(ls)
    else:
        z.SetLayer(layer)
    if keepout:
        z.SetIsRuleArea(True)
        z.SetDoNotAllowTracks(ko_tracks); z.SetDoNotAllowVias(ko_vias)
        z.SetDoNotAllowPads(ko_pads); z.SetDoNotAllowCopperPour(ko_pour)
        z.SetDoNotAllowFootprints(ko_fp)
    else:
        z.SetNet(net)
        z.SetLocalClearance(MM(clearance))
        z.SetMinThickness(MM(min_w))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
        z.SetThermalReliefGap(MM(0.3))
        z.SetThermalReliefSpokeWidth(MM(0.4))
    z.SetAssignedPriority(priority)
    if name:
        z.SetZoneName(name)
    o = z.Outline()
    o.NewOutline()
    for p in pts:
        o.Append(MM(p[0]), MM(p[1]))
    board.Add(z)
    return z


def fill_zones(board):
    filler = pcbnew.ZONE_FILLER(board)
    filler.Fill(board.Zones())
