#!/usr/bin/env python3
"""Export fabrication files for JLCPCB (Gerbers, drills, BOM and CPL).

    python3 tools/export_fab.py

Writes fab/core/ (2-layer core board rev 0.5, JLCPCB assembly on both sides, two BOM variants:
'lite' = TL07xH op-amps + 1% resistors, 'hq' = OPA4172/OPA2172 + 0.1% resistors, same PCB), fab/ctrl/ (2-layer CTRL
board, bare PCB, hand-assembled) and fab/panel/ (front panel, bare PCB).
Needs kicad-cli (KiCad 7 or newer) on the PATH.
"""
import csv
import os
import re
import shutil
import subprocess
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
HW = os.path.join(HERE, '..')
FAB = os.path.join(HW, 'fab')

# LCSC part numbers. JLCPCB "basic" parts have no extra loading fee; the rest are "extended".
# Blank = source by MPN in JLCPCB's BOM tool (or global sourcing) before ordering.
LCSC = {
    ('100nF', 'C_0603'): 'C14663',     # basic
    ('1uF', 'C_0603'): 'C15849',       # basic
    ('330nF', 'C_0603'): 'C1615',      # 0603B334K250NT
    ('220nF', 'C_0603'): 'C21120',     # CL10B224KA8NNNC
    ('10nF', 'C_0603'): 'C57112',
    ('220pF C0G', 'C_0603'): '',       # source by MPN: Samsung CL10C221JB8NNNC
    ('1nF C0G', 'C_0603'): '',         # source by MPN: Samsung CL10C102JB8NNNC
    ('10uF', 'C_0805'): 'C15850',      # basic
    ('10uF 25V', 'C_1206'): 'C13585',  # basic
    ('22uF', 'C_1206'): 'C12891',      # basic
    ('10k', 'R_0603'): 'C25804',       # basic
    ('100k', 'R_0603'): 'C25803',      # basic
    ('4.7k', 'R_0603'): 'C23162',      # basic
    ('33', 'R_0603'): 'C23140',        # basic
    ('BOOT', 'SW_SPST_PTS810'): '',    # source by MPN: C&K PTS810 SJM 250 SMTR LFS
    ('1k', 'R_0603'): 'C21190',        # basic
    ('5.1k', 'R_0603'): 'C23186',      # basic
    ('220', 'R_0603'): 'C22962',       # basic
    ('1.2k', 'R_0805'): 'C17379',      # basic
    ('15k 0.1%', 'R_0603'): '',        # e.g. RESI PTFR0603B15K0P9
    ('30k 0.1%', 'R_0603'): '',        # e.g. RESI PTFR0603B30K0P9
    ('B5819W', 'D_SOD-123'): 'C8598',  # basic
    ('1N4148W', 'D_SOD-123'): 'C81598',  # basic
    ('2N7002', 'SOT-23'): 'C8545',     # basic
    ('L78L05', 'SOT-89-3'): 'C43116',
    ('AP63203WU', 'TSOT-23-6'): 'C780769',
    ('3.9uH', 'L_Bourns-SRN4018'): '',  # SRN4018-3R9M; SRN4018-4R7M is C780206 if 3.9 uH is short
    ('ESP32-S3-MINI-1-N8', 'ESP32-S2-MINI-1'): 'C2913206',
    ('ADS131M04IPW', 'TSSOP-20'): 'C2862562',
    ('XC6206P332MR', 'SOT-23'): 'C5446',
    ('DAC8568ICPW', 'TSSOP-16'): 'C524819',
    ('74HCT125PW', 'TSSOP-14'): 'C131316',
    ('OPA4172', 'SOIC-14'): 'C2057383',
    ('H11L1M', 'SMDIP-6'): 'C899473',  # onsemi H11L1SM
    ('15k 1%', 'R_0603'): 'C22809',    # basic
    ('30k 1%', 'R_0603'): 'C22984',    # basic
    ('22k', 'R_0603'): 'C31850',       # basic
    ('22uF', 'C_1206'): 'C12891',      # basic
    ('4.7uH', 'L_Bourns-SRN4018'): 'C780206',
    ('MUN5211DW1T1G', 'SOT-363'): 'C152507',
    ('USBLC6-2SC6', 'SOT-23-6'): 'C7519',
    ('FSUSB42MUX', 'MSOP-10'): 'C11355',
    ('USB-C', 'USB_C_Receptacle_HRO_TYPE-C-31-M-12'): 'C165948',
    ('exp-bus UI', 'PinSocket_2x10_P1.27mm'): 'C3975136',
    ('exl-conn', 'PinSocket_2x20_P1.27mm'): 'C3975146',
    ('AP63205WU', 'TSOT-23-6'): '',
    ('74AHCT1G125', 'SOT-353'): '',
    ('TL074H', 'TSSOP-14'): '', ('TL072H', 'VSSOP-8'): '',
    ('OPA4172', 'TSSOP-14'): '', ('OPA2172', 'VSSOP-8'): '',
}
# Same PCB, two parts lists. 'lite' is what the schematic says; 'hq' swaps these values.
VARIANTS = {
    'lite': {},
    'hq': {'15k 1%': '15k 0.1%', '30k 1%': '30k 0.1%', 'TL074H': 'OPA4172', 'TL072H': 'OPA2172'},
}
DNP = {'H1'}
MPN = {
    '15k 0.1%': 'PTFR0603B15K0P9', '30k 0.1%': 'PTFR0603B30K0P9',
    '3.9uH': 'Bourns SRN4018-3R9M', 'H11L1M': 'onsemi H11L1SM', 'L78L05': 'ST L78L05ACUTR',
    'AP63203WU': 'Diodes AP63203WU-7', 'OPA4172': 'TI OPA4172IDR',
    'DAC8568ICPW': 'TI DAC8568ICPWR', '74HCT125PW': 'Nexperia 74HCT125PW,118',
    'ADS131M04IPW': 'TI ADS131M04IPWR', 'ESP32-S3-MINI-1-N8': 'Espressif ESP32-S3-MINI-1-N8',
    '220pF C0G': 'Samsung CL10C221JB8NNNC', '1nF C0G': 'Samsung CL10C102JB8NNNC',
    'BOOT': 'C&K PTS810 SJM 250 SMTR LFS',
    'AP63205WU': 'Diodes AP63205WU-7', '74AHCT1G125': 'Nexperia 74AHCT1G125GW',
    'TL074H': 'TI TL074HIPWR', 'TL072H': 'TI TL072HIDGKR',
    'OPA2172': 'TI OPA2172IDGKR',
}
MPN_HQ = {'OPA4172': 'TI OPA4172IPWR'}
# Core board: through-hole parts soldered by hand after assembly.
HAND_CORE = {
    'J1': '2x5 pin header, 2.54 mm, unshrouded (power is reverse-safe)',
    'J22': '2x6 IDC box header, 2.54 mm, keyed (exp-bus to expanders; fit only when needed)',
    'J21': '2x16 socket, 1.27 mm, through-hole, vertical (exl-conn to the UI board)',
}
# UI board: no assembly service, everything is hand-soldered.
CTRL_PARTS = {
    'J8': 'Thonkiconn PJ366ST (stereo), MIDI IN',
    'J12': 'Thonkiconn PJ398SM', 'J13': 'Thonkiconn PJ398SM',
    'J4': 'Thonkiconn PJ398SM', 'J5': 'Thonkiconn PJ398SM', 'J6': 'Thonkiconn PJ398SM',
    'J7': 'Thonkiconn PJ398SM', 'J10': 'Thonkiconn PJ398SM', 'J11': 'Thonkiconn PJ398SM',
    'J3': 'USB-C vertical receptacle, SHOU HAN TYPE-C 16PLC-H10.0 (LCSC C3151747)',
    'SW1': 'Alps EC11E push-switch encoder, 20 mm shaft (EC11E15244G1 or similar)',
    'D8-D11': 'WS2812B-2020 addressable RGB LED (LCSC C965555), plus a 3 mm light pipe to the panel each',
    'U14': 'L78L05 SOT-89 (LCSC C43116)', 'D12': '1N4148W (LCSC C81598)', 'C54-C57': '100nF 0603', 'C58': '330nF 0603', 'C59': '1uF 0603',
    'U13': 'USBLC6-2SC6 (LCSC C7519)',
    'U15': 'TI TCA9534PWR I2C GPIO expander, TSSOP-16 (encoder; address 0x20)', 'C60': '100nF 0603',
    'R54': '10k 0603', 'R58': '10k 0603', 'R59': '10k 0603', 'C41': '10nF 0603', 'C42': '10nF 0603',
    'P1': '1x14 SMD pin header, 2.54 mm, pin 1 left (back side)',
    'P2': '1x14 SMD pin header, 2.54 mm, pin 1 left (back side)',
    'R2': '5.1k 0603 (LCSC C23186)', 'R3': '5.1k 0603 (LCSC C23186)',
}


def run(*args):
    subprocess.run(args, check=True, stdout=subprocess.DEVNULL)


def gerbers(pcb, out, layers, name):
    tmp = os.path.join(out, 'gerber')
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    run('kicad-cli', 'pcb', 'export', 'gerbers', '--ev', '--subtract-soldermask', '-l', ','.join(layers), '-o', tmp + '/', pcb)
    run('kicad-cli', 'pcb', 'export', 'drill', '--format', 'excellon', '--excellon-separate-th',
        '--generate-map', '--map-format', 'gerberx2', '-o', tmp + '/', pcb)
    z = os.path.join(out, name + '-gerbers.zip')
    with zipfile.ZipFile(z, 'w', zipfile.ZIP_DEFLATED) as f:
        for fn in sorted(os.listdir(tmp)):
            f.write(os.path.join(tmp, fn), fn)
    shutil.rmtree(tmp)
    return z


def fpkey(fp):
    return fp.split(':')[-1]


def lcsc_for(value, fp):
    for (v, f), c in LCSC.items():
        if v == value and fpkey(fp).startswith(f):
            return c
    return None


def core_board():
    out = os.path.join(FAB, 'core')
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    pcb = os.path.join(HW, 'kicad', 'glia-core.kicad_pcb')
    gerbers(pcb, out, ['F.Cu', 'In1.Cu', 'In2.Cu', 'B.Cu', 'F.Mask', 'B.Mask', 'F.Paste', 'B.Paste',
                       'F.Silkscreen', 'B.Silkscreen', 'Edge.Cuts'], 'glia-core')
    # parts list from the core schematic netlist
    net = os.path.join(out, 'core.net')
    run('kicad-cli', 'sch', 'export', 'netlist', '-o', net, os.path.join(HW, 'kicad', 'core', 'core.kicad_sch'))
    s = open(net).read()
    os.remove(net)
    comps = []
    for m in re.finditer(r'\(comp \(ref "([^"]+)"\)\s*\(value "([^"]*)"\)(.*?)\(libsource', s, re.S):
        fp = re.search(r'\(footprint "([^"]*)"', m.group(3))
        if fp:
            comps.append((m.group(1), m.group(2), fp.group(1)))
    import pcbnew
    on_board = {f.GetReference() for f in pcbnew.LoadBoard(pcb).GetFootprints()}
    nat = lambda r: (re.sub(r'\d', '', r), int(re.sub(r'\D', '', r) or 0))
    for variant, swap in VARIANTS.items():
        groups, missing = {}, []
        for ref, value, fp in comps:
            if ref in HAND_CORE or ref in DNP or ref not in on_board:
                continue
            value = swap.get(value, value)
            c = lcsc_for(value, fp)
            if c is None and value not in MPN and value not in MPN_HQ:
                missing.append(ref)
            groups.setdefault((value, fpkey(fp), c or ''), []).append(ref)
        if missing:
            raise SystemExit('no LCSC mapping for ' + ', '.join(missing))
        with open(os.path.join(out, f'glia-core-bom-jlcpcb-{variant}.csv'), 'w', newline='') as f:
            w = csv.writer(f)
            w.writerow(['Comment', 'Designator', 'Footprint', 'LCSC Part #', 'MPN'])
            for (value, fp, c), refs in sorted(groups.items(), key=lambda kv: nat(sorted(kv[1], key=nat)[0])):
                mpn = MPN_HQ.get(value) if variant == 'hq' and value in MPN_HQ else MPN.get(value, '')
                w.writerow([value, ','.join(sorted(refs, key=nat)), fp, c, mpn])
    with open(os.path.join(out, 'glia-core-hand-solder.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['Designator', 'Part'])
        for ref in sorted(HAND_CORE, key=nat):
            w.writerow([ref, HAND_CORE[ref]])
    # placement (CPL) in JLCPCB's column format
    pos = os.path.join(out, 'pos.csv')
    run('kicad-cli', 'pcb', 'export', 'pos', '--format', 'csv', '--units', 'mm', '--side', 'both', '-o', pos, pcb)
    rows = list(csv.DictReader(open(pos)))
    os.remove(pos)
    with open(os.path.join(out, 'glia-core-cpl-jlcpcb.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['Designator', 'Mid X', 'Mid Y', 'Layer', 'Rotation'])
        for r in sorted(rows, key=lambda r: nat(r['Ref'])):
            if r['Ref'] in HAND_CORE or r['Ref'] in DNP:
                continue
            w.writerow([r['Ref'], r['PosX'] + 'mm', r['PosY'] + 'mm',
                        'Top' if r['Side'] == 'top' else 'Bottom', r['Rot']])


def ctrl_board():
    out = os.path.join(FAB, 'ctrl')
    os.makedirs(out, exist_ok=True)
    gerbers(os.path.join(HW, 'kicad', 'glia-ctrl.kicad_pcb'), out,
            ['F.Cu', 'B.Cu', 'F.Mask', 'B.Mask', 'F.Silkscreen', 'B.Silkscreen', 'Edge.Cuts'], 'glia-ctrl')
    nat = lambda r: (re.sub(r'\d', '', r), int(re.sub(r'\D', '', r) or 0))
    with open(os.path.join(out, 'glia-ctrl-parts.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['Designator', 'Part'])
        for ref in sorted(CTRL_PARTS, key=nat):
            w.writerow([ref, CTRL_PARTS[ref]])


def panel():
    out = os.path.join(FAB, 'panel')
    os.makedirs(out, exist_ok=True)
    gerbers(os.path.join(HW, 'panel', 'glia-ctrl-panel.kicad_pcb'), out,
            ['F.Cu', 'B.Cu', 'F.Mask', 'B.Mask', 'F.Silkscreen', 'Edge.Cuts'], 'glia-ctrl-panel')


if __name__ == '__main__':
    core_board()
    ctrl_board()
    panel()
    print('fab files in', os.path.abspath(FAB))
