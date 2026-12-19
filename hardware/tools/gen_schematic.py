#!/usr/bin/env python3
"""Generate the first revision of the Glia KiCad schematic.

This script wrote the initial hardware/kicad/*.kicad_sch files and the
glia.kicad_sym symbol library. Once the schematic is edited by hand in KiCad,
treat the KiCad files as the source of truth and stop re-running this.

Every part pin gets a short wire stub ending in a net label (or a power
symbol), so connectivity is defined entirely by net names in PARTS below.
"""
import math
import os
import sys
import uuid

PROJECT = "glia-r04"
DATE, REV = "2026-12-17", "0.4"
COMMENT1 = "4HP BLE MIDI to CV eurorack module, pairs with M-VAVE FM-1"
ROOT_TITLE = "Glia: BLE MIDI to CV"
ROOT_NOTES = None
NS = uuid.UUID("6f1c2b0e-8a52-4c1e-9d0a-7e7a1c0e2b11")
G = 2.54


def uid(*parts):
    return str(uuid.uuid5(NS, "/".join(str(p) for p in parts)))


def q(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def fnt(size=1.27, hide=False, justify=None):
    j = f" (justify {justify})" if justify else ""
    h = " hide" if hide else ""
    return f"(effects (font (size {size} {size})){j}{h})"


# ---------------------------------------------------------------------------
# Symbol library
# ---------------------------------------------------------------------------

class Sym:
    def __init__(self, name, ref, graphics, pins, power=False,
                 hide_pin_names=False, hide_pin_numbers=False,
                 ref_at=(0, 3.81), val_at=(0, -3.81), desc=""):
        self.name = name
        self.ref = ref
        self.graphics = graphics
        self.pins = pins  # list of dict(num,name,type,x,y,angle,length,hide)
        self.power = power
        self.hide_pin_names = hide_pin_names
        self.hide_pin_numbers = hide_pin_numbers
        self.ref_at = ref_at
        self.val_at = val_at
        self.desc = desc

    def pin(self, num):
        for p in self.pins:
            if p["num"] == num:
                return p
        raise KeyError(f"{self.name} has no pin {num}")

    def sexpr(self, lib_prefix=True):
        nm = f"glia:{self.name}" if lib_prefix else self.name
        out = [f"(symbol {q(nm)}"]
        if self.power:
            out.append(" (power)")
        if self.hide_pin_numbers:
            out.append(" (pin_numbers hide)")
        if self.hide_pin_names:
            out.append(" (pin_names (offset 0) hide)")
        else:
            out.append(" (pin_names (offset 0.762))")
        out.append(" (in_bom {}) (on_board {})\n".format(
            "no" if self.power else "yes", "no" if self.power else "yes"))
        rx, ry = self.ref_at
        vx, vy = self.val_at
        out.append(f'  (property "Reference" {q(self.ref)} (at {rx} {ry} 0) {fnt(hide=self.power)})\n')
        out.append(f'  (property "Value" {q(self.name)} (at {vx} {vy} 0) {fnt()})\n')
        out.append(f'  (property "Footprint" "" (at 0 0 0) {fnt(hide=True)})\n')
        out.append(f'  (property "Datasheet" "" (at 0 0 0) {fnt(hide=True)})\n')
        if self.desc:
            out.append(f'  (property "ki_description" {q(self.desc)} (at 0 0 0) {fnt(hide=True)})\n')
        out.append(f'  (symbol {q(self.name + "_0_1")}\n')
        for g in self.graphics:
            out.append("   " + g + "\n")
        out.append("  )\n")
        out.append(f'  (symbol {q(self.name + "_1_1")}\n')
        for p in self.pins:
            hide = " hide" if p.get("hide") else ""
            out.append(
                f'   (pin {p["type"]} line (at {p["x"]} {p["y"]} {p["angle"]}) (length {p["length"]}){hide}'
                f' (name {q(p["name"])} {fnt()}) (number {q(p["num"])} {fnt()}))\n')
        out.append("  )\n")
        out.append(" )")
        return "".join(out)


STROKE = "(stroke (width 0.254) (type default))"
THIN = "(stroke (width 0) (type default))"
NOFILL = "(fill (type none))"
BGFILL = "(fill (type background))"
OUTFILL = "(fill (type outline))"


def rect(x1, y1, x2, y2, fill=BGFILL):
    return f"(rectangle (start {x1} {y1}) (end {x2} {y2}) {STROKE} {fill})"


def poly(pts, fill=NOFILL):
    p = " ".join(f"(xy {x} {y})" for x, y in pts)
    return f"(polyline (pts {p}) {STROKE} {fill})"


def circle(x, y, r, fill=NOFILL):
    return f"(circle (center {x} {y}) (radius {r}) {STROKE} {fill})"


def arc(s, m, e):
    return f"(arc (start {s[0]} {s[1]}) (mid {m[0]} {m[1]}) (end {e[0]} {e[1]}) {STROKE} {NOFILL})"


def text(t, x, y):
    return f"(text {q(t)} (at {x} {y} 0) {fnt()})"


def P(num, name, typ, x, y, angle, length=G, hide=False):
    return dict(num=str(num), name=name, type=typ, x=x, y=y, angle=angle, length=length, hide=hide)


def two_pin(name, ref, graphics, t1="passive", t2="passive", n1="1", n2="2", desc=""):
    """Horizontal two-pin part, pin n1 on the left, n2 on the right."""
    return Sym(name, ref, graphics,
               [P(n1, "~", t1, -5.08, 0, 0), P(n2, "~", t2, 5.08, 0, 180)],
               hide_pin_names=True, hide_pin_numbers=True,
               ref_at=(0, 2.54), val_at=(0, -2.54), desc=desc)


def box(name, ref, left, right, min_w=15.24, desc=""):
    """Generic IC box. left/right: list of (num, name, type) or None for a gap."""
    def maxlen(side):
        return max([len(p[1]) for p in side if p] + [0])
    w = max(min_w, (maxlen(left) + maxlen(right)) * 1.27 + 6)
    w = math.ceil(w / 5.08) * 5.08
    hw = round(w / 2, 2)
    n = max(len(left), len(right))
    top = math.ceil((n - 1) / 2) * G
    pins = []
    for i, p in enumerate(left):
        if p:
            pins.append(P(p[0], p[1], p[2], -hw - G, round(top - i * G, 2), 0))
    for i, p in enumerate(right):
        if p:
            pins.append(P(p[0], p[1], p[2], hw + G, round(top - i * G, 2), 180))
    bottom = round(top - (n - 1) * G, 2)
    gfx = [rect(-hw, top + G, hw, bottom - G)]
    return Sym(name, ref, gfx, pins, ref_at=(hw, round(top + G + 1.27, 2)),
               val_at=(hw, round(bottom - G - 1.27, 2)), desc=desc)


def power_sym(name, ground=False):
    if ground:
        gfx = [poly([(0, 0), (0, -1.27), (1.27, -1.27), (0, -2.54), (-1.27, -1.27), (0, -1.27)])]
        val_at = (0, -3.81)
    else:
        gfx = [poly([(-0.762, 1.27), (0, 2.54)]), poly([(0, 0), (0, 2.54)]), poly([(0, 2.54), (0.762, 1.27)])]
        val_at = (0, 3.556)
    return Sym(name, "#PWR", gfx, [P("1", name, "power_in", 0, 0, 90, length=0, hide=True)],
               power=True, ref_at=(0, -6.35), val_at=val_at)


def build_library():
    L = {}
    L["R"] = two_pin("R", "R", [rect(-2.54, -1.016, 2.54, 1.016, NOFILL)], desc="Resistor")
    L["C"] = two_pin("C", "C", [poly([(-0.508, -2.032), (-0.508, 2.032)]),
                                poly([(0.508, -2.032), (0.508, 2.032)]),
                                poly([(-2.54, 0), (-0.508, 0)]), poly([(0.508, 0), (2.54, 0)])],
                     desc="Capacitor")
    L["C_Pol"] = two_pin("C_Pol", "C", [rect(-0.762, -2.032, -0.254, 2.032, NOFILL),
                                        rect(0.254, -2.032, 0.762, 2.032, OUTFILL),
                                        poly([(-2.54, 0), (-0.762, 0)]), poly([(0.762, 0), (2.54, 0)]),
                                        text("+", -1.778, 1.778)],
                         desc="Polarised capacitor, pin 1 = +")
    L["L"] = two_pin("L", "L", [arc((-2.54, 0), (-1.905, 0.635), (-1.27, 0)),
                                arc((-1.27, 0), (-0.635, 0.635), (0, 0)),
                                arc((0, 0), (0.635, 0.635), (1.27, 0)),
                                arc((1.27, 0), (1.905, 0.635), (2.54, 0))], desc="Inductor")
    tri = poly([(-1.27, 1.27), (-1.27, -1.27), (1.27, 0), (-1.27, 1.27)])
    # KiCad convention: pin 1 = cathode (right), pin 2 = anode (left)
    L["D"] = two_pin("D", "D", [tri, poly([(1.27, 1.27), (1.27, -1.27)]),
                                poly([(-2.54, 0), (-1.27, 0)]), poly([(1.27, 0), (2.54, 0)])],
                     n1="2", n2="1", desc="Diode, pin 1 = K, pin 2 = A")
    L["D_Schottky"] = two_pin("D_Schottky", "D",
                              [tri, poly([(0.635, 0.635), (0.635, 1.27), (1.27, 1.27), (1.27, -1.27),
                                          (1.905, -1.27), (1.905, -0.635)]),
                               poly([(-2.54, 0), (-1.27, 0)]), poly([(1.27, 0), (2.54, 0)])],
                              n1="2", n2="1", desc="Schottky diode, pin 1 = K, pin 2 = A")
    L["SW_Push"] = two_pin("SW_Push", "SW", [circle(-2.032, 0, 0.508), circle(2.032, 0, 0.508),
                                             poly([(-2.54, 1.27), (2.54, 1.27)]),
                                             poly([(0, 1.27), (0, 2.54)])],
                           desc="Momentary push button")
    L["Q_NMOS_GSD"] = Sym("Q_NMOS_GSD", "Q",
                          [poly([(-2.54, 0), (-0.762, 0)]), poly([(-0.762, 1.905), (-0.762, -1.905)]),
                           poly([(0, 2.54), (0, 1.27)]), poly([(0, 0.635), (0, -0.635)]),
                           poly([(0, -1.27), (0, -2.54)]),
                           poly([(0, 1.905), (2.54, 1.905), (2.54, 2.54)]),
                           poly([(0, -1.905), (2.54, -1.905), (2.54, -2.54)]),
                           poly([(0, 0), (2.54, 0), (2.54, -1.905)]),
                           circle(1.27, 0, 3.302)],
                          [P("1", "G", "input", -5.08, 0, 0), P("3", "D", "passive", 2.54, 5.08, 270),
                           P("2", "S", "passive", 2.54, -5.08, 90)],
                          hide_pin_names=True, ref_at=(5.08, 1.27), val_at=(5.08, -1.27),
                          desc="N-channel MOSFET, SOT-23 G=1 S=2 D=3")
    L["LED_RGB_CA"] = box("LED_RGB_CA", "D",
                          [("2", "A", "passive")],
                          [("1", "R", "passive"), ("3", "G", "passive"), ("4", "B", "passive")],
                          min_w=10.16, desc="RGB LED, common anode (check pinout of chosen part)")
    for n in ("GND", "+12V", "-12V", "+5VA", "+3V3", "VBUS", "+3V3A"):
        L[n] = power_sym(n, ground=(n == "GND"))
    L["PWR_FLAG"] = Sym("PWR_FLAG", "#FLG",
                        [poly([(0, 0), (0, 1.27), (-1.016, 1.905), (0, 2.54), (1.016, 1.905), (0, 1.27)])],
                        [P("1", "pwr", "power_out", 0, 0, 90, length=0)], power=True,
                        hide_pin_names=True, hide_pin_numbers=True, ref_at=(0, 1.905), val_at=(0, 3.81))

    L["Eurorack_Power_2x5"] = box("Eurorack_Power_2x5", "J",
                                  [("1", "-12V", "passive"), ("3", "GND", "passive"), ("5", "GND", "passive"),
                                   ("7", "GND", "passive"), ("9", "+12V", "passive")],
                                  [("2", "-12V", "passive"), ("4", "GND", "passive"), ("6", "GND", "passive"),
                                   ("8", "GND", "passive"), ("10", "+12V", "passive")],
                                  desc="Eurorack 10-pin power header, red stripe = pin 1 = -12V")
    L["AP6320x"] = box("AP6320x", "U",
                       [("3", "VIN", "power_in"), ("2", "EN", "input"), ("4", "GND", "power_in")],
                       [("6", "BST", "passive"), ("5", "SW", "power_out"), ("1", "FB", "input")],
                       desc="Diodes AP6320x 2 A sync buck, fixed output (AP63203 = 3.3 V), TSOT-26")
    L["AP2112K-3.3"] = box("AP2112K-3.3", "U",
                           [("1", "VIN", "power_in"), ("3", "EN", "input"), ("2", "GND", "power_in")],
                           [("5", "VOUT", "power_out"), ("4", "NC", "no_connect"), None],
                           desc="Diodes AP2112K-3.3 600 mA LDO, SOT-23-5")
    L["L78L05"] = box("L78L05", "U",
                      [("3", "VIN", "power_in"), ("2", "GND", "power_in")],
                      [("1", "VOUT", "power_out"), None],
                      desc="100 mA 5 V linear regulator, SOT-89 (1=OUT 2=GND 3=IN)")
    esp_left = [("2", "3V3", "power_in"), ("3", "EN", "input"), None,
                ("27", "IO0", "bidirectional"), ("39", "IO1", "bidirectional"), ("38", "IO2", "bidirectional"),
                ("15", "IO3", "bidirectional"), ("4", "IO4", "bidirectional"), ("5", "IO5", "bidirectional"),
                ("6", "IO6", "bidirectional"), ("7", "IO7", "bidirectional"), ("12", "IO8", "bidirectional"),
                ("17", "IO9", "bidirectional"), ("18", "IO10", "bidirectional"), ("19", "IO11", "bidirectional"),
                ("20", "IO12", "bidirectional"), ("21", "IO13", "bidirectional"), ("22", "IO14", "bidirectional"),
                ("8", "IO15", "bidirectional"), ("9", "IO16", "bidirectional"), None,
                ("1", "GND", "power_in"), ("40", "GND", "power_in"), ("41", "EPAD", "power_in")]
    esp_right = [("10", "IO17", "bidirectional"), ("11", "IO18", "bidirectional"),
                 ("13", "IO19/USB_D-", "bidirectional"), ("14", "IO20/USB_D+", "bidirectional"),
                 ("23", "IO21", "bidirectional"), ("28", "IO35", "bidirectional"),
                 ("29", "IO36", "bidirectional"), ("30", "IO37", "bidirectional"),
                 ("31", "IO38", "bidirectional"), ("32", "IO39", "bidirectional"),
                 ("33", "IO40", "bidirectional"), ("34", "IO41", "bidirectional"),
                 ("35", "IO42", "bidirectional"), ("26", "IO45", "bidirectional"),
                 ("16", "IO46", "bidirectional"), ("24", "IO47", "bidirectional"),
                 ("25", "IO48", "bidirectional"), ("36", "RXD0", "bidirectional"),
                 ("37", "TXD0", "bidirectional")]
    L["ESP32-S3-WROOM-1"] = box("ESP32-S3-WROOM-1", "U", esp_left, esp_right,
                                desc="Espressif ESP32-S3-WROOM-1 Wi-Fi + BLE 5 module")
    mini = {"1": "GND", "2": "GND", "3": "3V3", "4": "IO0", "5": "IO1", "6": "IO2", "7": "IO3", "8": "IO4",
            "9": "IO5", "10": "IO6", "11": "IO7", "12": "IO8", "13": "IO9", "14": "IO10", "15": "IO11",
            "16": "IO12", "17": "IO13", "18": "IO14", "19": "IO15", "20": "IO16", "21": "IO17", "22": "IO18",
            "23": "IO19/USB_D-", "24": "IO20/USB_D+", "25": "IO21", "26": "IO26", "27": "IO47", "28": "IO33",
            "29": "IO34", "30": "IO48", "31": "IO35", "32": "IO36", "33": "IO37", "34": "IO38", "35": "IO39",
            "36": "IO40", "37": "IO41", "38": "IO42", "39": "TXD0", "40": "RXD0", "41": "IO45", "44": "IO46",
            "45": "EN"}
    mini_pins = [(n, nm, "power_in" if nm in ("3V3",) else "input" if nm == "EN" else "bidirectional")
                 for n, nm in mini.items() if nm != "GND"]
    gnd_pins = [(str(n), "GND", "power_in") for n in [1, 2, 42, 43] + list(range(46, 66))]
    half = (len(mini_pins) + 1) // 2
    L["ESP32-S3-MINI-1"] = box("ESP32-S3-MINI-1", "U", mini_pins[:half] + [None] + gnd_pins[:12],
                               mini_pins[half:] + [None] + gnd_pins[12:],
                               desc="Espressif ESP32-S3-MINI-1 Wi-Fi + BLE 5 module, 15.4 x 20.5 mm")
    L["Encoder_SW"] = box("Encoder_SW", "SW",
                          [("A", "A", "passive"), ("C", "C", "passive"), ("B", "B", "passive")],
                          [("S1", "S1", "passive"), ("S2", "S2", "passive"), ("MP", "MP", "passive")],
                          min_w=10.16, desc="Rotary encoder with push switch (Alps EC11E style)")
    L["ADS131M04"] = box("ADS131M04", "U",
                         [("3", "AIN0P", "input"), ("4", "AIN0N", "input"), ("6", "AIN1P", "input"),
                          ("5", "AIN1N", "input"), ("7", "AIN2P", "input"), ("8", "AIN2N", "input"),
                          ("10", "AIN3P", "input"), ("9", "AIN3N", "input"), None,
                          ("1", "AVDD", "power_in"), ("2", "AGND", "power_in")],
                         [("12", "~{CS}", "input"), ("14", "SCLK", "input"), ("16", "DIN", "input"),
                          ("15", "DOUT", "output"), ("13", "~{DRDY}", "output"), ("11", "~{SYNC}/~{RESET}", "input"),
                          ("17", "CLKIN", "input"), None, ("18", "CAP", "passive"),
                          ("20", "DVDD", "power_in"), ("19", "DGND", "power_in")],
                         desc="TI ADS131M04 4-channel simultaneous 24-bit delta-sigma ADC, TSSOP-20")
    L["XC6206"] = box("XC6206", "U",
                      [("3", "VIN", "power_in"), ("1", "GND", "power_in")],
                      [("2", "VOUT", "power_out"), None],
                      desc="Torex XC6206 200 mA LDO, SOT-23 (1=GND 2=OUT 3=IN)")
    for n in (14, 16):
        L[f"Conn_01x{n:02d}"] = box(f"Conn_01x{n:02d}", "J",
                                    [(str(i), f"Pin_{i}", "passive") for i in range(1, n + 1)], [], min_w=10.16,
                                    desc=f"1x{n} board-to-board connector, 2.54 mm")
    L["WS2812B-2020"] = box("WS2812B-2020", "D",
                            [("3", "DIN", "input"), ("4", "VDD", "power_in"), ("2", "VSS", "power_in")],
                            [("1", "DOUT", "output")],
                            desc="Worldsemi WS2812B-2020 addressable RGB LED, 2.0 x 2.0 mm (1 DOUT, 2 VSS, 3 DIN, 4 VDD)")
    L["TCA9534"] = box("TCA9534", "U",
                       [("16", "VCC", "power_in"), ("15", "SDA", "bidirectional"), ("14", "SCL", "input"),
                        ("13", "~{INT}", "open_collector"), None, ("1", "A0", "input"), ("2", "A1", "input"),
                        ("3", "A2", "input"), ("8", "GND", "power_in")],
                       [("4", "P0", "bidirectional"), ("5", "P1", "bidirectional"), ("6", "P2", "bidirectional"),
                        ("7", "P3", "bidirectional"), ("9", "P4", "bidirectional"), ("10", "P5", "bidirectional"),
                        ("11", "P6", "bidirectional"), ("12", "P7", "bidirectional")],
                       desc="TI TCA9534 8-bit I2C GPIO expander with interrupt, TSSOP-16 (same pinout as NXP PCA9554)")
    L["Conn_02x09"] = box("Conn_02x09", "J",
                          [(str(i), f"Pin_{i}", "passive") for i in range(1, 19, 2)],
                          [(str(i), f"Pin_{i}", "passive") for i in range(2, 19, 2)], min_w=10.16,
                          desc="2x9 pin header, 2.54 mm")
    L["USBLC6-2SC6"] = box("USBLC6-2SC6", "U",
                           [("1", "I/O1", "passive"), ("3", "I/O2", "passive"), ("2", "GND", "passive")],
                           [("6", "I/O1", "passive"), ("4", "I/O2", "passive"), ("5", "VBUS", "passive")],
                           desc="ST USBLC6-2SC6 USB ESD protection, SOT-23-6")
    L["USB_C_Receptacle_USB2"] = box("USB_C_Receptacle_USB2", "J",
                                     [("A4", "VBUS", "passive"), ("B4", "VBUS", "passive"),
                                      ("A9", "VBUS", "passive"), ("B9", "VBUS", "passive"), None,
                                      ("A1", "GND", "passive"), ("B1", "GND", "passive"),
                                      ("A12", "GND", "passive"), ("B12", "GND", "passive"),
                                      ("S1", "SHIELD", "passive")],
                                     [("A5", "CC1", "passive"), ("B5", "CC2", "passive"), None,
                                      ("A6", "D+", "passive"), ("B6", "D+", "passive"),
                                      ("A7", "D-", "passive"), ("B7", "D-", "passive"), None,
                                      ("A8", "SBU1", "passive"), ("B8", "SBU2", "passive")],
                                     desc="USB 2.0 Type-C receptacle (16 pin)")
    L["DAC8568"] = box("DAC8568", "U",
                       [("3", "AVDD", "power_in"), None,
                        ("2", "~{SYNC}", "input"), ("16", "SCLK", "input"), ("15", "DIN", "input"),
                        ("1", "~{LDAC}", "input"), ("9", "~{CLR}", "input"), None, ("14", "GND", "power_in")],
                       [("4", "VOUTA", "output"), ("13", "VOUTB", "output"), ("5", "VOUTC", "output"),
                        ("12", "VOUTD", "output"), ("6", "VOUTE", "output"), ("11", "VOUTF", "output"),
                        ("7", "VOUTG", "output"), ("10", "VOUTH", "output"), None,
                        ("8", "VREFIN/VREFOUT", "bidirectional")],
                       desc="TI DAC8568 octal 16-bit SPI DAC with 2.5 V reference, TSSOP-16")
    L["74HCT125"] = box("74HCT125", "U",
                        [("2", "1A", "input"), ("5", "2A", "input"), ("9", "3A", "input"), ("12", "4A", "input"),
                         None, ("1", "~{1OE}", "input"), ("4", "~{2OE}", "input"), ("10", "~{3OE}", "input"),
                         ("13", "~{4OE}", "input"), None, ("14", "VCC", "power_in"), ("7", "GND", "power_in")],
                        [("3", "1Y", "output"), ("6", "2Y", "output"), ("8", "3Y", "output"), ("11", "4Y", "output")],
                        desc="Quad buffer, TTL-level inputs (3.3 V logic in, 5 V out), TSSOP-14")
    L["OPA4172"] = box("OPA4172", "U",
                       [("3", "+INA", "input"), ("2", "-INA", "input"), ("5", "+INB", "input"),
                        ("6", "-INB", "input"), ("10", "+INC", "input"), ("9", "-INC", "input"),
                        ("12", "+IND", "input"), ("13", "-IND", "input"), None,
                        ("4", "V+", "power_in"), ("11", "V-", "power_in")],
                       [("1", "OUTA", "output"), None, ("7", "OUTB", "output"), None,
                        ("8", "OUTC", "output"), None, ("14", "OUTD", "output")],
                       desc="TI OPA4172 quad 36 V rail-to-rail-output op-amp, SOIC-14")
    L["H11L1"] = box("H11L1", "U",
                     [("1", "A", "passive"), ("2", "K", "passive"), ("3", "NC", "no_connect")],
                     [("6", "VCC", "power_in"), ("4", "VO", "open_collector"), ("5", "GND", "power_in")],
                     desc="Schmitt-trigger optocoupler, open-collector, VCC 3-15 V")
    L["74LVC1G17"] = box("74LVC1G17", "U",
                         [("2", "A", "input"), ("1", "NC", "no_connect"), ("3", "GND", "power_in")],
                         [("4", "Y", "output"), None, ("5", "VCC", "power_in")],
                         desc="Single Schmitt-trigger buffer, SOT-23-5")
    L["74AHCT1G125"] = box("74AHCT1G125", "U",
                           [("2", "A", "input"), ("1", "~{OE}", "input"), ("3", "GND", "power_in")],
                           [("4", "Y", "output"), None, ("5", "VCC", "power_in")],
                           desc="Single buffer, TTL inputs, 3-state, SOT-353")
    L["Jack_Mono_Switched"] = box("Jack_Mono_Switched", "J",
                                  [("T", "T", "passive"), ("TN", "TN", "passive"), ("S", "S", "passive")], [],
                                  min_w=10.16, desc="3.5 mm mono jack (Thonkiconn PJ398SM)")
    L["Jack_TRS"] = box("Jack_TRS", "J",
                        [("T", "T", "passive"), ("R", "R", "passive"), ("S", "S", "passive")], [],
                        min_w=10.16, desc="3.5 mm stereo jack (Thonkiconn PJ366ST)")
    L["Conn_01x06"] = box("Conn_01x06", "J",
                          [(str(i), f"Pin_{i}", "passive") for i in range(1, 7)], [], min_w=10.16,
                          desc="1x6 pin header")
    for n in (10, 20):
        L[f"Conn_02x{n:02d}"] = box(f"Conn_02x{n:02d}", "J",
                                    [(str(i), f"Pin_{i}", "passive") for i in range(1, 2 * n + 1, 2)],
                                    [(str(i), f"Pin_{i}", "passive") for i in range(2, 2 * n + 1, 2)], min_w=10.16,
                                    desc=f"2x{n} connector")
    L["MUN5211DW1"] = box("MUN5211DW1", "Q",
                          [("5", "IN1", "input"), ("4", "E1", "passive"), None, ("2", "IN2", "input"), ("1", "E2", "passive")],
                          [("3", "C1", "open_collector"), None, None, ("6", "C2", "open_collector")],
                          desc="onsemi MUN5211DW1 dual NPN with 10k/10k bias resistors, SOT-363 (Q1: IN 5, E 4, C 3; Q2: IN 2, E 1, C 6)")
    L["FSUSB42"] = box("FSUSB42", "U",
                       [("7", "HSD1+", "passive"), ("6", "HSD1-", "passive"), ("9", "HSD2+", "passive"),
                        ("8", "HSD2-", "passive"), None, ("2", "SEL", "input"), ("10", "~{OE}", "input")],
                       [("3", "D+", "passive"), ("4", "D-", "passive"), None, ("1", "VCC", "power_in"),
                        ("5", "GND", "power_in")],
                       desc="onsemi FSUSB42MUX USB 2.0 2:1 switch, MSOP-10 (SEL low = HSD1, high = HSD2)")
    L["OPA2172"] = box("OPA2172", "U",
                       [("3", "+INA", "input"), ("2", "-INA", "input"), ("5", "+INB", "input"),
                        ("6", "-INB", "input"), None, ("8", "V+", "power_in"), ("4", "V-", "power_in")],
                       [("1", "OUTA", "output"), None, ("7", "OUTB", "output")],
                       desc="TI OPA2172 dual 36 V rail-to-rail-output op-amp, SOIC-8")
    L["MountingHole_Pad"] = box("MountingHole_Pad", "H", [("1", "1", "passive")], [], min_w=5.08,
                                desc="Mounting hole with plated pad")
    L["VBUS_R"] = power_sym("VBUS_R")
    return L


LIB = build_library()

# ---------------------------------------------------------------------------
# Parts and nets.  pins: {pin_number: net or None (no-connect)}
# ---------------------------------------------------------------------------

FP = {
    "R0603": "Resistor_SMD:R_0603_1608Metric",
    "R0805": "Resistor_SMD:R_0805_2012Metric",
    "C0603": "Capacitor_SMD:C_0603_1608Metric",
    "C0805": "Capacitor_SMD:C_0805_2012Metric",
    "C1206": "Capacitor_SMD:C_1206_3216Metric",
}


def part(ref, sym, value, at, pins, fp="", mpn="", note=""):
    return dict(ref=ref, sym=sym, value=value, at=at, pins=pins, fp=fp, mpn=mpn, note=note)


def R(ref, value, at, a, b, note="", fp="R0603"):
    return part(ref, "R", value, at, {"1": a, "2": b}, FP[fp], note=note)


def C(ref, value, at, a, b, fp="C0603", note=""):
    return part(ref, "C", value, at, {"1": a, "2": b}, FP[fp], note=note)


SHEETS = {}

# ---- Power -----------------------------------------------------------------
SHEETS["power"] = dict(title="Power: either-way-round eurorack input, 3.3 V buck, analog 5 V", parts=[
    part("J1", "Eurorack_Power_2x5", "Eurorack 10-pin", (50.8, 76.2),
         {"1": "BUS_P1", "2": "BUS_P1", "3": "GND", "4": "GND", "5": "GND", "6": "GND",
          "7": "GND", "8": "GND", "9": "BUS_P10", "10": "BUS_P10"},
         "Connector_PinHeader_2.54mm:PinHeader_2x05_P2.54mm_Vertical", "2x5 2.54 mm pin header (unshrouded)",
         "Ribbon works either way round: GND pins 3-8 are symmetric, D1/D2 steer the rails"),
    # Four-diode steering: whichever outer pin is positive feeds +12V, the other feeds -12V.
    part("D1", "D_Schottky", "B5819W", (106.68, 50.8), {"2": "BUS_P10", "1": "+12V"},
         "Diode_SMD:D_SOD-123", "B5819W", "Normal orientation +12 V path"),
    part("D2", "D_Schottky", "B5819W", (106.68, 58.42), {"2": "BUS_P1", "1": "+12V"},
         "Diode_SMD:D_SOD-123", "B5819W", "Reversed-ribbon +12 V path"),
    part("D3", "D_Schottky", "B5819W", (106.68, 83.82), {"2": "-12V", "1": "BUS_P1"},
         "Diode_SMD:D_SOD-123", "B5819W", "Normal orientation -12 V path"),
    part("D4", "D_Schottky", "B5819W", (106.68, 91.44), {"2": "-12V", "1": "BUS_P10"},
         "Diode_SMD:D_SOD-123", "B5819W", "Reversed-ribbon -12 V path"),
    part("C1", "C_Pol", "10uF 25V", (106.68, 68.58), {"1": "+12V", "2": "GND"},
         "Capacitor_SMD:C_1206_3216Metric", note="Bulk +12 V (ceramic, fits the 6HP layout)"),
    part("C2", "C_Pol", "10uF 25V", (106.68, 101.6), {"1": "GND", "2": "-12V"},
         "Capacitor_SMD:C_1206_3216Metric", note="Bulk -12 V (ceramic, fits the 6HP layout)"),
    C("C3", "100nF", (106.68, 76.2), "+12V", "GND"),
    C("C4", "100nF", (106.68, 111.76), "GND", "-12V"),
    part("FLG1", "PWR_FLAG", "PWR_FLAG", (137.16, 50.8), {"1": "+12V"}),
    part("FLG2", "PWR_FLAG", "PWR_FLAG", (137.16, 91.44), {"1": "-12V"}),
    part("FLG3", "PWR_FLAG", "PWR_FLAG", (25.4, 116.84), {"1": "GND"}),

    # Buck input: rack +12 V or USB VBUS (bench flashing), diode-OR'd
    part("D5", "D_Schottky", "B5819W", (147.32, 147.32), {"2": "+12V", "1": "VIN_BUCK"},
         "Diode_SMD:D_SOD-123", "B5819W", "Keeps VBUS off the analog +12 V rail"),
    part("D6", "D_Schottky", "B5819W", (147.32, 157.48), {"2": "VBUS", "1": "VIN_BUCK"},
         "Diode_SMD:D_SOD-123", "B5819W", "USB bench power, blocks back-feed into the host"),
    C("C5", "10uF 25V", (147.32, 175.26), "VIN_BUCK", "GND", "C1206"),
    part("U1", "AP6320x", "AP63203WU", (205.74, 157.48),
         {"3": "VIN_BUCK", "2": "VIN_BUCK", "4": "GND", "6": "BUCK_BST", "5": "BUCK_SW", "1": "+3V3"},
         "Package_TO_SOT_SMD:TSOT-23-6", "AP63203WU-7",
         "12 V (or USB 4.7 V) -> 3.3 V, 2 A sync buck; same pinout as AP63205"),
    C("C6", "100nF", (254, 142.24), "BUCK_BST", "BUCK_SW"),
    part("L1", "L", "3.9uH", (254, 157.48), {"1": "BUCK_SW", "2": "+3V3"},
         "Inductor_SMD:L_Bourns-SRN4018", "Bourns SRN4018-3R9M", "Isat > 1.5 A"),
    C("C7", "22uF", (254, 172.72), "+3V3", "GND", "C1206"),
    C("C8", "22uF", (254, 182.88), "+3V3", "GND", "C1206"),
    part("FLG4", "PWR_FLAG", "PWR_FLAG", (299.72, 157.48), {"1": "+3V3"}),

    # Clean 5 V for the DAC
    part("U3", "L78L05", "L78L05", (205.74, 223.52), {"3": "+12V", "2": "GND", "1": "+5VA"},
         "Package_TO_SOT_SMD:SOT-89-3", "L78L05ACUTR", "Analog 5 V, DAC only"),
    C("C12", "330nF", (147.32, 233.68), "+12V", "GND"),
    C("C13", "10uF", (254, 223.52), "+5VA", "GND", "C0805"),
    C("C14", "100nF", (254, 233.68), "+5VA", "GND"),
])

# ---- MCU + USB -----------------------------------------------------------------
esp_pins = {
    "3": "+3V3", "45": "EN",
    "4": "BOOT", "5": None, "6": None,
    "8": "LED_DATA", "9": "EXP_CS2", "10": "EXP_GPIO",
    "13": "DAC_LDAC", "14": "DAC_SYNC", "15": "SPI_MOSI", "16": "SPI_SCLK", "17": "SPI_MISO",
    "18": "ADC_CS", "19": "ADC_DRDY", "20": "ADC_SYNC", "25": "ADC_CLKIN",
    "21": "EXP_CS", "22": "MIDI_RX", "7": "EXP_IRQ", "11": "I2C_SDA", "12": "I2C_SCL",
    "23": "USB_D-", "24": "USB_D+",
}
for n in [1, 2, 42, 43] + list(range(46, 66)):
    esp_pins[str(n)] = "GND"
for n in ("26", "27", "28", "29", "30", "31", "32", "33", "34", "35", "36", "37", "38",
          "39", "40", "41", "44"):
    esp_pins[n] = None

SHEETS["mcu"] = dict(title="MCU: ESP32-S3 module and USB-C", parts=[
    part("U4", "ESP32-S3-MINI-1", "ESP32-S3-MINI-1-N8", (152.4, 101.6), esp_pins,
         "RF_Module:ESP32-S2-MINI-1", "ESP32-S3-MINI-1-N8",
         "Same land pattern as the S2-MINI-1. Antenna must overhang the PCB edge, away from the panel"),
    # Boot button: IO0 strap for ROM download mode (the encoder now lives on the CTRL board's I2C expander)
    R("R95", "10k", (63.5, 116.84), "+3V3", "BOOT"),
    part("SW2", "SW_Push", "BOOT", (63.5, 127), {"1": "BOOT", "2": "GND"},
         "Button_Switch_SMD:SW_SPST_PTS810", "C&K PTS810 SJM 250 SMTR LFS",
         "Core board: hold while powering up for ROM download mode (fallback if USB flashing breaks)"),
    C("C15", "22uF", (63.5, 50.8), "+3V3", "GND", "C1206"),
    C("C16", "100nF", (63.5, 60.96), "+3V3", "GND"),
    R("R1", "10k", (63.5, 76.2), "+3V3", "EN"),
    C("C17", "1uF", (63.5, 86.36), "EN", "GND"),

    part("J3", "USB_C_Receptacle_USB2", "USB-C", (68.58, 172.72),
         {"A4": "VBUS", "B4": "VBUS", "A9": "VBUS", "B9": "VBUS",
          "A1": "GND", "B1": "GND", "A12": "GND", "B12": "GND", "S1": "GND",
          "A5": "USB_CC1", "B5": "USB_CC2", "A6": "USB_D+", "B6": "USB_D+",
          "A7": "USB_D-", "B7": "USB_D-", "A8": None, "B8": None},
         "glia:USB_C_Receptacle_ShouHan_TYPE-C-16PLC-H10.0_Vertical", "SHOU HAN TYPE-C 16PLC-H10.0 (C3151747)",
         "UI board, vertical, opens through the panel next to MIDI IN. D+/D-/VBUS cross on the board-to-board header"),
    R("R2", "5.1k", (124.46, 157.48), "USB_CC1", "GND", note="UFP Rd, UI board"),
    R("R3", "5.1k", (124.46, 165.1), "USB_CC2", "GND", note="UFP Rd, UI board"),
    part("U13", "USBLC6-2SC6", "USBLC6-2SC6", (124.46, 185.42),
         {"1": "USB_D-", "6": "USB_D-", "3": "USB_D+", "4": "USB_D+", "2": "GND", "5": "VBUS"},
         "Package_TO_SOT_SMD:SOT-23-6", "ST USBLC6-2SC6",
         "UI board, next to J3: the USB-C is on the front panel now, so it gets ESD protection"),
    part("FLG5", "PWR_FLAG", "PWR_FLAG", (124.46, 205.74), {"1": "VBUS"}),
])

# ---- DAC + outputs -----------------------------------------------------------------
dac_parts = [
    part("U6", "DAC8568", "DAC8568ICPW", (73.66, 88.9),
         {"3": "+5VA", "2": "DAC5_SYNC", "16": "DAC5_SCLK", "15": "DAC5_DIN", "1": "DAC5_LDAC",
          "9": "+5VA", "14": "GND",
          "4": "DAC_A", "13": "DAC_B", "5": "DAC_C", "12": "DAC_D", "6": "DAC_E", "11": "DAC_F",
          "7": "DAC_G", "10": "DAC_H", "8": "VREF"},
         "Package_SO:TSSOP-16_4.4x5mm_P0.65mm", "DAC8568ICPWR",
         "C grade: 0..5 V out (gain 2) from the internal 2.5 V reference, powers up at zero scale. "
         "Firmware must switch the internal reference on (0x08000001). CLR tied high. G/H (0..5 V, unbuffered) go to the expander header"),
    C("C18", "100nF", (30.48, 50.8), "+5VA", "GND"),
    C("C19", "1uF", (30.48, 60.96), "+5VA", "GND"),

    part("U10", "74HCT125", "74HCT125PW", (124.46, 50.8),
         {"2": "DAC_SYNC", "5": "SPI_SCLK", "9": "SPI_MOSI", "12": "DAC_LDAC",
          "3": "DAC5_SYNC", "6": "DAC5_SCLK", "8": "DAC5_DIN", "11": "DAC5_LDAC",
          "1": "GND", "4": "GND", "10": "GND", "13": "GND", "14": "+5VA", "7": "GND"},
         "Package_SO:TSSOP-14_4.4x5mm_P0.65mm", "74HCT125PW,118",
         "Level shift: the DAC8568 runs its logic from AVDD = 5 V (VIH 0.625 x AVDD), the ESP32 drives 3.3 V"),
    C("C20", "100nF", (30.48, 71.12), "+5VA", "GND"),

    part("U7", "OPA4172", "OPA4172", (73.66, 172.72),
         {"3": "VREF", "2": "VREF_BUF", "1": "VREF_BUF",
          "5": "DAC_E", "6": "INV_5", "7": "OP_5", "10": "DAC_F", "9": "INV_6", "8": "OP_6",
          "12": "GND", "13": "OPD_SPARE", "14": "OPD_SPARE", "4": "+12V", "11": "-12V"},
         "Package_SO:SOIC-14_3.9x8.7mm_P1.27mm", "OPA4172IDR",
         "A: 2.5 V reference buffer for the output offset. B/C: CV5/CV6. D: spare, grounded follower"),
    C("C21", "100nF", (30.48, 152.4), "+12V", "GND"),
    C("C22", "100nF", (30.48, 162.56), "GND", "-12V"),
    C("C23", "1uF", (124.46, 205.74), "VREF_BUF", "GND", note="Optional, check stability; fit 0R+1uF"),

    part("U8", "OPA4172", "OPA4172", (205.74, 88.9),
         {"3": "DAC_A", "2": "INV_1", "1": "OP_1", "5": "DAC_B", "6": "INV_2", "7": "OP_2",
          "10": "DAC_C", "9": "INV_3", "8": "OP_3", "12": "DAC_D", "13": "INV_4", "14": "OP_4",
          "4": "+12V", "11": "-12V"},
         "Package_SO:SOIC-14_3.9x8.7mm_P1.27mm", "OPA4172IDR",
         "Gain 3, offset -5 V: Vout = 3*Vdac - 5 V, range -5 V .. +10 V"),
    C("C24", "100nF", (160.02, 160.02), "+12V", "GND"),
    C("C25", "100nF", (160.02, 170.18), "GND", "-12V"),
    C("C26", "10uF 25V", (160.02, 180.34), "+12V", "GND", "C1206"),
    C("C27", "10uF 25V", (160.02, 190.5), "GND", "-12V", "C1206"),
]
# per-channel output stage: Vout = Vdac * (1 + Rf/Ro) - VREF * Rf/Ro = 3 * Vdac - 5 V
CH_R = {1: 10, 2: 20, 3: 30, 4: 40, 5: 60, 6: 70}
CH_J = {1: "J4", 2: "J5", 3: "J6", 4: "J7", 5: "J10", 6: "J11"}
for ch in range(1, 7):
    y = 25.4 + (ch - 1) * 43.18
    r = CH_R[ch]
    dac_parts += [
        part(f"R{r + 1}", "R", "15k 0.1%", (284.48, y), {"1": f"INV_{ch}", "2": "VREF_BUF"},
             FP["R0603"], note="Ro, sets -5 V offset"),
        part(f"R{r + 2}", "R", "30k 0.1%", (284.48, y + 7.62), {"1": f"INV_{ch}", "2": f"CV{ch}"},
             FP["R0603"], note="Rf, sensed after Riso so the jack voltage is load independent"),
        part(f"C{29 + ch}", "C", "220pF C0G", (284.48, y + 15.24), {"1": f"INV_{ch}", "2": f"OP_{ch}"},
             FP["C0603"], note="Cf, inner feedback for stability with Riso"),
        part(f"R{r + 3}", "R", "1k", (284.48, y + 22.86), {"1": f"OP_{ch}", "2": f"CV{ch}"},
             FP["R0603"], note="Riso, short-circuit / cable capacitance isolation"),
        part(CH_J[ch], "Jack_Mono_Switched", f"OUT{ch}", (355.6, y + 11.43),
             {"T": f"CV{ch}", "TN": None, "S": "GND"},
             "glia:Thonkiconn_PJ398SM", "Thonkiconn PJ398SM"),
    ]
SHEETS["dac"] = dict(title="CV outputs: 16-bit DAC, reference buffer, -5..+10 V scaling, jacks",
                     parts=dac_parts)

# ---- CV inputs -----------------------------------------------------------------
in_parts = [
    part("U11", "ADS131M04", "ADS131M04IPW", (152.4, 101.6),
         {"3": "AIN_1", "4": "GND", "6": "AIN_2", "5": "GND", "7": "AIN_3", "8": "GND", "10": "AIN_4", "9": "GND",
          "1": "+3V3A", "2": "GND", "12": "ADC_CS", "14": "SPI_SCLK", "16": "SPI_MOSI", "15": "SPI_MISO",
          "13": "ADC_DRDY", "11": "ADC_SYNC", "17": "ADC_CLKIN", "18": "ADC_CAP", "20": "+3V3", "19": "GND"},
         "Package_SO:TSSOP-20_4.4x6.5mm_P0.65mm", "ADS131M04IPWR",
         "4 simultaneous channels, +-1.2 V input range, up to 32 kSPS each at CLKIN 8.192 MHz (or 48 kSPS at 6.144 MHz, OSR 64). CLKIN from the ESP32"),
    C("C43", "1uF", (101.6, 63.5), "+3V3A", "GND"),
    C("C44", "100nF", (101.6, 73.66), "+3V3A", "GND"),
    C("C45", "1uF", (101.6, 86.36), "+3V3", "GND"),
    C("C46", "220nF", (101.6, 96.52), "ADC_CAP", "GND"),
    part("U12", "XC6206", "XC6206P332MR", (101.6, 40.64), {"3": "+5VA", "1": "GND", "2": "+3V3A"},
         "Package_TO_SOT_SMD:SOT-23", "XC6206P332MR", "Quiet 3.3 V for the ADC, from the analog 5 V"),
    C("C47", "1uF", (63.5, 40.64), "+5VA", "GND"),
]
for k in range(1, 5):
    y = 25.4 + (k - 1) * 50.8
    if k > 2:   # channels 3/4: termination only, the 2HP expander adds the 100k and the jack
        in_parts += [
            R(f"R{80 + 2 * k}", "10k", (271.78, y + 10.16), f"AIN_{k}", "GND", note="Expander header; expander fits the 100k"),
            C(f"C{49 + k}", "1nF C0G", (271.78, y + 20.32), f"AIN_{k}", "GND"),
        ]
        continue
    in_parts += [
        part(f"J{11 + k}", "Jack_Mono_Switched", f"IN{k}", (231.14, y + 7.62), {"T": f"IN{k}", "TN": None, "S": "GND"},
             "glia:Thonkiconn_PJ398SM", "Thonkiconn PJ398SM"),
        R(f"R{79 + 2 * k}", "100k", (271.78, y), f"IN{k}", f"AIN_{k}", note="+-10 V in -> +-0.91 V at the ADC; 110k input impedance"),
        R(f"R{80 + 2 * k}", "10k", (271.78, y + 10.16), f"AIN_{k}", "GND"),
        C(f"C{49 + k}", "1nF C0G", (271.78, y + 20.32), f"AIN_{k}", "GND", note="Anti-alias, about 17 kHz with the divider"),
    ]
in_parts += [
    part("J22", "Conn_02x09", "Expander", (152.4, 190.5),
         {"1": "+3V3", "2": "GND", "3": "SPI_SCLK", "4": "SPI_MOSI", "5": "SPI_MISO", "6": "GND",
          "7": "EXP_CS", "8": "EXP_CS2", "9": "I2C_SDA", "10": "I2C_SCL", "11": "EXP_IRQ", "12": "EXP_GPIO",
          "13": "LED_DOUT", "14": "DAC_G", "15": "DAC_H", "16": "GND", "17": "AIN_3", "18": "AIN_4"},
         "Connector_PinHeader_2.54mm:PinHeader_2x09_P2.54mm_Vertical", "2x9 2.54 mm pin header",
         "Expander bus: I2C (UI expanders: knobs, sliders, encoders, LEDs; many on one bus), SPI with two "
         "chip selects (screen, DAC, ADC), IRQ, a spare GPIO, the LED chain continued, DAC channels G/H "
         "(CV7/CV8) and ADC channels 3/4 (CV3/CV4 in). Expanders take +-12 V from their own bus cable"),
    R("R90", "4.7k", (101.6, 175.26), "+3V3", "I2C_SDA"),
    R("R91", "4.7k", (101.6, 185.42), "+3V3", "I2C_SCL"),
    R("R92", "10k", (101.6, 195.58), "+3V3", "EXP_CS", note="Keeps the expander deselected at boot"),
    R("R93", "10k", (101.6, 205.74), "+3V3", "EXP_CS2", note="Keeps the expander deselected at boot"),
    R("R94", "10k", (101.6, 215.9), "+3V3", "EXP_IRQ", note="Shared open-drain interrupt: any expander in the chain pulls it low"),
]
SHEETS["inputs"] = dict(title="CV inputs: 2 x +-10 V into a 24-bit simultaneous ADC, ch 3/4 + expander header", parts=in_parts)

# ---- MIDI + UI -----------------------------------------------------------------
SHEETS["midi_ui"] = dict(title="MIDI in (TRS Type A), encoder, 4 addressable RGB LEDs", parts=[
    # MIDI IN
    part("J8", "Jack_TRS", "MIDI IN", (38.1, 60.96), {"T": "MIDIIN_5", "R": "MIDIIN_4", "S": None},
         "glia:Thonkiconn_PJ366ST", "Thonkiconn PJ366ST",
         "TRS Type A: Tip = MIDI pin 5, Ring = pin 4, Sleeve = shield (not connected on input)"),
    R("R50", "220", (86.36, 45.72), "MIDIIN_4", "OPTO_A"),
    part("D7", "D", "1N4148W", (86.36, 60.96), {"2": "MIDIIN_5", "1": "OPTO_A"},
         "Diode_SMD:D_SOD-123", "1N4148W", "Reverse protection for opto LED"),
    part("U9", "H11L1", "H11L1M", (152.4, 55.88),
         {"1": "OPTO_A", "2": "MIDIIN_5", "3": None, "6": "+3V3", "4": "MIDI_RX", "5": "GND"},
         "Package_DIP:SMDIP-6_W9.53mm", "H11L1SM"),
    R("R51", "1k", (205.74, 45.72), "+3V3", "MIDI_RX", note="Opto output pull-up"),
    C("C40", "100nF", (205.74, 76.2), "+3V3", "GND"),

    # Button
    part("SW1", "Encoder_SW", "ENCODER", (86.36, 195.58),
         {"A": "ENC_A", "B": "ENC_B", "C": "GND", "S1": "BTN", "S2": "GND", "MP": "GND"},
         "Rotary_Encoder:RotaryEncoder_Alps_EC11E-Switch_Vertical_H20mm", "Alps EC11E with push switch",
         "Panel encoder, read through U15 on the CTRL board"),
    # The CTRL board is an expander like any other: the encoder sits on an I2C GPIO expander (0x20)
    # that pulls the shared EXP_IRQ line on every change.
    part("U15", "TCA9534", "TCA9534PWR", (152.4, 195.58),
         {"16": "+3V3", "15": "I2C_SDA", "14": "I2C_SCL", "13": "EXP_IRQ", "1": "GND", "2": "GND", "3": "GND",
          "8": "GND", "4": "ENC_A", "5": "ENC_B", "6": "BTN", "7": None, "9": None, "10": None, "11": None, "12": None},
         "Package_SO:TSSOP-16_4.4x5mm_P0.65mm", "TI TCA9534PWR",
         "CTRL board, address 0x20 (A2..A0 = 0). P3..P7 free for more panel controls"),
    C("C60", "100nF", (190.5, 195.58), "+3V3", "GND"),
    R("R54", "10k", (86.36, 185.42), "+3V3", "BTN"),
    R("R58", "10k", (63.5, 175.26), "+3V3", "ENC_A"),
    R("R59", "10k", (63.5, 185.42), "+3V3", "ENC_B"),
    C("C41", "10nF", (63.5, 195.58), "ENC_A", "GND"),
    C("C42", "10nF", (63.5, 205.74), "ENC_B", "GND"),

    # Four addressable RGB LEDs on the encoder's corners (UI board), one data line from IO4.
    # They run from their own 5 V regulator minus a diode drop (~4.3 V), which keeps the
    # 3.3 V data line above VIH = 0.7 x VDD without a level shifter.
    R("R55", "33", (218.44, 162.56), "LED_DATA", "LED_DIN", note="Core board, at the ESP32: series termination"),
    part("U14", "L78L05", "L78L05", (205.74, 220.98), {"3": "+12V", "2": "GND", "1": "LED_5V"},
         "Package_TO_SOT_SMD:SOT-89-3", "L78L05ACUTR",
         "UI board. 100 mA max: firmware caps total LED brightness (4 LEDs, ~30 % white)"),
    C("C58", "330nF", (175.26, 231.14), "+12V", "GND"),
    part("D12", "D", "1N4148W", (241.3, 220.98), {"2": "LED_5V", "1": "VLED"},
         "Diode_SMD:D_SOD-123", "1N4148W", "UI board: drops the LED supply to ~4.3 V so 3.3 V data is a valid high"),
    C("C59", "1uF", (264.16, 231.14), "VLED", "GND"),
]
    + [x for k in range(4) for x in (
        part(f"D{8 + k}", "WS2812B-2020", "WS2812B-2020", (304.8, 160.02 + k * 22.86),
             {"3": "LED_DIN" if k == 0 else f"LED_D{k}", "1": f"LED_D{k + 1}" if k < 3 else None,
              "4": "VLED", "2": "GND"} if k < 3 else
             {"3": "LED_D3", "1": "LED_DOUT", "4": "VLED", "2": "GND"},
             "LED_SMD:LED_WS2812B-2020_PLCC4_2.0x2.0mm", "Worldsemi WS2812B-2020",
             ["Top left", "Top right", "Bottom left", "Bottom right"][k] + " of the encoder, UI board front, under a 3 mm light pipe"),
        C(f"C{54 + k}", "100nF", (332.74, 160.02 + k * 22.86), "VLED", "GND"),
    )])

# ---- Board-to-board ------------------------------------------------------------------
# The UI board (jacks, encoder, LED) plugs into the core board through two 1x14 headers:
# SMD pin headers on the back of the UI board, through-hole sockets on the front of the core board.
B2B_A = ["+12V", "GND", "+3V3", "I2C_SDA", "I2C_SCL", "EXP_IRQ", "LED_DIN", "LED_DOUT", "GND",
         "MIDIIN_4", "MIDIIN_5", "USB_D-", "USB_D+", "GND"]
B2B_B = ["GND", "IN1", "IN2", "GND", "VBUS", "GND", "CV1", "CV2", "CV3", "CV4", "CV5", "CV6", "GND", "GND"]
b2b_parts = []
for k, (ui, logic, pins) in enumerate((("P1", "J20", B2B_A), ("P2", "J21", B2B_B))):
    m = {str(i + 1): n for i, n in enumerate(pins)}
    b2b_parts += [
        part(ui, "Conn_01x14", "UI header", (101.6 + k * 101.6, 76.2), m,
             "Connector_PinHeader_2.54mm:PinHeader_1x14_P2.54mm_Vertical_SMD_Pin1Left", "1x14 2.54 mm SMD pin header",
             "UI board, back side"),
        part(logic, "Conn_01x14", "Core socket", (101.6 + k * 101.6, 152.4), m,
             "Connector_PinSocket_2.54mm:PinSocket_1x14_P2.54mm_Vertical", "1x14 2.54 mm socket, 8.5 mm",
             "Core board, front side"),
    ]
SHEETS["b2b"] = dict(title="Board-to-board: UI board <-> core board", parts=b2b_parts)

ORDER = ["power", "mcu", "dac", "inputs", "midi_ui", "b2b"]
SHEET_NAMES = {"power": "Power", "mcu": "MCU & USB", "dac": "CV outputs", "inputs": "CV inputs", "midi_ui": "MIDI & UI", "b2b": "Board to board"}
POWER_NETS = {"GND", "+12V", "-12V", "+5VA", "+3V3", "VBUS", "+3V3A"}

# ---------------------------------------------------------------------------
# Writer
# ---------------------------------------------------------------------------

ROOT_UUID = uid("root")


def net_sheets():
    m = {}
    for s, d in SHEETS.items():
        for p in d["parts"]:
            for n in p["pins"].values():
                if n:
                    m.setdefault(n, set()).add(s)
    return m


def r2(v):
    return round(v, 2)


def write_sheet(key, out_dir, page):
    d = SHEETS[key]
    nets = net_sheets()
    sheet_uuid = uid("sheet", key)
    inst_path = f"/{ROOT_UUID}/{sheet_uuid}"
    items = []
    used_syms = set()
    pwr_n = [0]

    def pwr_ref():
        pwr_n[0] += 1
        return f"#PWR{page:01d}{pwr_n[0]:02d}"

    def place_symbol(symname, ref, value, x, y, fp="", mpn="", note="", hide_ref=False):
        sym = LIB[symname]
        used_syms.add(symname)
        u = uid(key, "sym", ref)
        rx, ry = sym.ref_at
        vx, vy = sym.val_at
        s = [f'(symbol (lib_id {q("glia:" + symname)}) (at {x} {y} 0) (unit 1)'
             f' (in_bom {"no" if sym.power else "yes"}) (on_board {"no" if sym.power else "yes"}) (dnp no)'
             f' (uuid {u})\n']
        just = None if sym.power or symname in TWO_PIN else "right"
        s.append(f'  (property "Reference" {q(ref)} (at {r2(x + rx)} {r2(y - ry)} 0) '
                 f'{fnt(hide=hide_ref or sym.power, justify=just)})\n')
        s.append(f'  (property "Value" {q(value)} (at {r2(x + vx)} {r2(y - vy)} 0) {fnt(justify=just)})\n')
        s.append(f'  (property "Footprint" {q(fp)} (at {x} {y} 0) {fnt(hide=True)})\n')
        s.append(f'  (property "Datasheet" "" (at {x} {y} 0) {fnt(hide=True)})\n')
        if mpn:
            s.append(f'  (property "MPN" {q(mpn)} (at {x} {y} 0) {fnt(hide=True)})\n')
        if note:
            s.append(f'  (property "Note" {q(note)} (at {x} {y} 0) {fnt(hide=True)})\n')
        for p in sym.pins:
            s.append(f'  (pin {q(p["num"])} (uuid {uid(key, "pin", ref, p["num"])}))\n')
        s.append(f'  (instances (project {q(PROJECT)} (path {q(inst_path)} (reference {q(ref)}) (unit 1))))\n')
        s.append(")")
        items.append("".join(s))

    for p in d["parts"]:
        sym = LIB[p["sym"]]
        x, y = p["at"]
        if sym.power:  # PWR_FLAG
            place_symbol(p["sym"], f"#FLG{page}{p['ref'][3:]:0>2}", "PWR_FLAG", x, y)
            net = p["pins"]["1"]
            pr = pwr_ref()
            # power symbol of the same net right on top so the flag joins the net
            place_symbol(net, pr, net, x, y) if net in POWER_NETS else None
            if net not in POWER_NETS:
                raise SystemExit(f"PWR_FLAG on non power net {net}")
            continue
        place_symbol(p["sym"], p["ref"], p["value"], x, y, p["fp"], p["mpn"], p["note"])
        for num, net in p["pins"].items():
            pin = sym.pin(num)
            px, py = r2(x + pin["x"]), r2(y - pin["y"])
            if net is None:
                items.append(f"(no_connect (at {px} {py}) (uuid {uid(key, 'nc', p['ref'], num)}))")
                continue
            a = pin["angle"]
            # outward direction in schematic coordinates (y down)
            dx = -round(math.cos(math.radians(a)))
            dy = round(math.sin(math.radians(a)))
            stub = G
            as_label = p.get("labels", False)
            if net in POWER_NETS and dx != 0 and p["sym"] not in TWO_PIN and not as_label:
                # stagger power symbols on adjacent rows so they do not overlap
                stub = G if round(pin["y"] / G) % 2 == 0 else 4 * G
            ex, ey = r2(px + dx * stub), r2(py + dy * stub)
            items.append(f"(wire (pts (xy {px} {py}) (xy {ex} {ey})) {THIN} (uuid {uid(key, 'w', p['ref'], num)}))")
            if net in POWER_NETS and not as_label:
                place_symbol(net, pwr_ref(), net, ex, ey)
                continue
            if dx < 0:
                ang, just = 180, "right"
            elif dx > 0:
                ang, just = 0, "left"
            elif dy < 0:
                ang, just = 90, "left"
            else:
                ang, just = 270, "right"
            lu = uid(key, "lbl", p["ref"], num)
            if len(nets[net]) > 1 or net in POWER_NETS:
                items.append(f"(global_label {q(net)} (shape bidirectional) (at {ex} {ey} {ang}) "
                             f"(fields_autoplaced) {fnt(justify=just)} (uuid {lu})\n"
                             f'  (property "Intersheetrefs" "${{INTERSHEET_REFS}}" (at {ex} {ey} 0) '
                             f"{fnt(hide=True)}))")
            else:
                items.append(f"(label {q(net)} (at {ex} {ey} {ang}) (fields_autoplaced) "
                             f"{fnt(justify=just + ' bottom')} (uuid {lu}))")

    for k, (t, tx, ty, size) in enumerate(d.get("texts", [])):
        items.append(f'(text {q(t).replace(chr(10), chr(92) + "n")} (at {tx} {ty} 0) {fnt(size=size, justify="left top")} (uuid {uid(key, "txt", k)}))')
    return finish(out_dir, f"{key}.kicad_sch", uid("file", key), d["title"], used_syms, items, page)


TWO_PIN = {"R", "C", "C_Pol", "L", "D", "D_Schottky", "SW_Push"}


def finish(out_dir, fname, file_uuid, title, used_syms, items, page, root_extra=""):
    lib = "\n".join("  " + LIB[s].sexpr() for s in sorted(used_syms))
    body = "\n".join("  " + it for it in items)
    txt = (f'(kicad_sch (version 20230121) (generator eeschema)\n'
           f'  (uuid {file_uuid})\n'
           f'  (paper "A3")\n'
           f'  (title_block (title {q(title)}) (date {q(DATE)}) (rev {q(REV)}) (company "Glia")\n'
           f'    (comment 1 {q(COMMENT1)})\n'
           f'    (comment 2 "Generated draft, not yet built or tested"))\n'
           f'  (lib_symbols\n{lib}\n  )\n{body}\n{root_extra})\n')
    with open(os.path.join(out_dir, fname), "w") as f:
        f.write(txt)


def write_root(out_dir):
    items = []
    x, y = 30.48, 40.64
    for i, key in enumerate(ORDER):
        su = uid("sheet", key)
        sx, sy = x + (i % 2) * 120, y + (i // 2) * 60
        items.append(
            f'(sheet (at {sx} {sy}) (size 81.28 33.02) (fields_autoplaced)\n'
            f'    (stroke (width 0.1524) (type solid)) (fill (color 0 0 0 0.0000)) (uuid {su})\n'
            f'    (property "Sheetname" {q(SHEET_NAMES[key])} (at {sx} {r2(sy - 0.71)} 0) {fnt(justify="left bottom")})\n'
            f'    (property "Sheetfile" {q(key + ".kicad_sch")} (at {sx} {r2(sy + 33.61)} 0) {fnt(justify="left top")})\n'
            f'    (instances (project {q(PROJECT)} (path {q("/" + ROOT_UUID)} (page {q(str(i + 2))}))))\n'
            f'  )')
        items.append(f'(text {q(SHEETS[key]["title"])} (at {sx + 2.54} {sy + 15.24} 0) {fnt(justify="left bottom")} '
                     f'(uuid {uid("roottext", key)}))')
    notes = ROOT_NOTES or ["Glia rev 0.4 (4HP, UI + core board): BLE MIDI (M-VAVE FM-1, iPhone) -> 6 CV outs, 2 CV ins, TRS MIDI in, front USB-C",
             "Expander header J22 (2x9): I2C, SPI + 2 CS, IRQ, GPIO, LED chain, DAC G/H (CV7/8), ADC ch 3/4 for expanders.",
             "See hardware/README.md for the block diagram, part choices and design notes.",
             "Rails: +12V/-12V from the bus (4-diode steering, ribbon works either way), +3V3 buck (rack or USB), +5VA analog LDO.",
             "CV outputs: Vout = 3 x Vdac - 5 V (DAC8568C, 0..5 V)  ->  -5 V .. +10 V, 16-bit, ~0.23 mV/LSB (1V/oct ~ 0.28 cent/LSB)."]
    for k, t in enumerate(notes):
        items.append(f'(text {q(t).replace(chr(10), chr(92) + "n")} (at 30.48 {225 + k * 7.62} 0) {fnt(size=1.778, justify="left bottom")} '
                     f'(uuid {uid("note", k)}))')
    pages = "\n".join(f'    (path {q("/" + uid("sheet", k))} (page {q(str(i + 2))}))' for i, k in enumerate(ORDER))
    extra = f'  (sheet_instances\n    (path "/" (page "1"))\n{pages}\n  )\n'
    finish(out_dir, f"{PROJECT}.kicad_sch", ROOT_UUID, ROOT_TITLE, set(), items, 1, extra)


def write_library(out_dir):
    """Every symbol of the shared library (used by both projects)."""
    with open(os.path.join(out_dir, "glia.kicad_sym"), "w") as f:
        f.write("(kicad_symbol_lib (version 20220914) (generator gen_schematic)\n")
        for s in sorted(LIB):
            f.write("  " + LIB[s].sexpr(lib_prefix=False) + "\n")
        f.write(")\n")
    with open(os.path.join(out_dir, "sym-lib-table"), "w") as f:
        f.write('(sym_lib_table\n  (lib (name "glia")(type "KiCad")(uri "${KIPRJMOD}/glia.kicad_sym")'
                '(options "")(descr "Glia symbols"))\n)\n')


def write_bom(out_dir):
    rows = []
    for key in ORDER:
        for p in SHEETS[key]["parts"]:
            if LIB[p["sym"]].power:
                continue
            rows.append((p["ref"], p["value"], p["mpn"], p["fp"], SHEET_NAMES[key], p["note"]))
    import csv
    with open(os.path.join(out_dir, "bom.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Reference", "Value", "MPN", "Footprint", "Sheet", "Note"])
        w.writerows(rows)


def main():
    out_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", "kicad")
    os.makedirs(out_dir, exist_ok=True)
    for i, key in enumerate(ORDER):
        write_sheet(key, out_dir, i + 2)
    write_root(out_dir)
    write_library(out_dir)
    write_bom(out_dir)


if __name__ == "__main__":
    main()
