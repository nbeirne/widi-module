"""Panel geometry shared by the CTRL panel, the CTRL board and the core board (4HP, two-board build, rev 0.4).

Coordinates are panel coordinates in mm, seen from the front: x = 0..20 from the left edge,
y = 0..128.5 from the top edge.

Front panel, top to bottom: centred encoder with an LED on each corner, then three sections:
    USB-C | MIDI IN  (hatched band), IN1 | IN2, OUT1 | OUT2, OUT3 | OUT4, OUT5 | OUT6
"""

W, H = 20.0, 128.5                 # 4HP Eurorack panel (Doepfer A-100: 20.0 x 128.5 mm)
MOUNT_X = 7.5                      # single mounting slot top and bottom (Doepfer 4HP)

# Both boards sit parallel to the panel, between the rails.
BX0, BX1 = 0.6, 19.4
CTRL_Y0, CTRL_Y1 = 17.0, 118.3         # CTRL board: jacks, encoder, LED, USB-C
CORE_Y0, CORE_Y1 = 15.25, 118.3  # core board: ESP32-S3-MINI antenna hangs over its top edge

# ESP32-S3-MINI-1 footprint origin (module on the back of the core board). Its 4.5 mm antenna
# section overhangs the top edge, below the top rail and beside the UI board's top edge.
ESP = (10.0, 20.5)

COL_X = (5.0, 15.0)                # two jack columns, 10 mm apart
ENCODER = (10.0, 26.0)             # shaft centre, panel centre line
LED_OFF = 7.0                      # status LEDs on the encoder's corners: clear of the EC11 body (11.7 x 12.4) and knob
LEDS = [(ENCODER[0] + sx * LED_OFF, ENCODER[1] + sy * LED_OFF) for sy in (-1, 1) for sx in (-1, 1)]
LED = LEDS[1]                      # board placement still has one LED until the LED circuit is chosen
P = 16.0                           # jack row pitch
ROW_Y = [112.0 - P * (4 - k) for k in range(5)]   # 48, 64, 80, 96, 112 (bottom rail limit)
IO_GAP = 3.0                       # striped band: equal space above the labels and below the USB-C slot
ROW_Y[0] = ROW_Y[1] - 9.5 - 4.7 - IO_GAP   # 46.8: band bottom stays 9.5 above IN1/IN2
USB = (COL_X[0], ROW_Y[0])         # vertical USB-C receptacle, long axis vertical
JACKS = {
    'J8': (COL_X[1], ROW_Y[0]),                                # MIDI IN (USB-C to its left)
    'J12': (COL_X[0], ROW_Y[1]), 'J13': (COL_X[1], ROW_Y[1]),  # IN1 / IN2
    'J4': (COL_X[0], ROW_Y[2]), 'J5': (COL_X[1], ROW_Y[2]),    # OUT1 / OUT2
    'J6': (COL_X[0], ROW_Y[3]), 'J7': (COL_X[1], ROW_Y[3]),    # OUT3 / OUT4
    'J10': (COL_X[0], ROW_Y[4]), 'J11': (COL_X[1], ROW_Y[4]),  # OUT5 / OUT6
}
# Panel sections (y ranges): MIDI/USB band (hatched), inputs, outputs
# io band: the same IO_GAP above the labels' top (label centre 6.2 above the row, 0.7 half-height)
# as below the USB-C slot's bottom (4.7 below the row)
SECTIONS = {'io': (ROW_Y[0] - 6.9 - IO_GAP, ROW_Y[0] + 4.7 + IO_GAP),
             'in': (ROW_Y[1] - 9.5, ROW_Y[1] + 6.5),
            'out': (ROW_Y[2] - 8.0, ROW_Y[4] + 8.0)}
# Panel labels (Nick: inputs CV1/CV2 in the IN section, outputs CV1..CV6 in the OUT section).
LABELS = {'J8': 'MIDI', 'J3': 'USB', 'J12': 'CV1', 'J13': 'CV2',
          'J4': 'CV1', 'J5': 'CV2', 'J6': 'CV3', 'J7': 'CV4', 'J10': 'CV5', 'J11': 'CV6'}
SECTION_TITLES = {'IN': 'io', 'OUT': 'out'}   # title tab sits on the top rule of that section

# Board-to-board headers: one column at x = 10 between the jack columns, pin 1 at the top,
# 2.54 mm pitch running on from the upper header into the lower one. Pin 1 is chosen so that a
# left-hand SMD leg (even pins) of the UI-board header sits level with the USB-C receptacle
# centre, which keeps the legs clear of the receptacle's shell slots.
B2B_X = 10.0
B2B_P1 = USB[1] - 2.54             # 45.46
B2B_Y = (B2B_P1, B2B_P1 + 2.54 * 14)


# ---- core rev 0.5 (2 layers): connector positions every UI board and expander must match --------
CORE_J21 = (10.0, 44.5)            # exl-conn socket (front, through-hole), 2x16 1.27 mm, centre of the pin field; pin 1 at the top, just below the ESP32
CORE_J22 = (5.03, 101.2)           # exp-bus box header (back, 2x6), centre of the pin field
CORE_USB = (15.75, 92.5, 90)       # rear USB-C (back) on the right edge, mouth facing out
CORE_H1 = (15.5, 101.8)            # M3 standoff (UI board bolts here)
CORE_J1 = (15.5, 111.6)            # eurorack power header (back), centre of the pin field
