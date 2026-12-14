"""A small G-code writer for the Snapmaker U1, for procedurally drawn calibration prints.

It writes the same start and end sequence Snapmaker Orca's U1 0.4 profile does (auto feed,
dynamic flow calibration, nozzle cleaning, bed mesh, purge line), an Orca-style header so the
printer's screen reads the file, and a config block the U1 viewer uses for colours and checks.
Heads are numbered 1-4 like the printer's screen; in G-code they are T0-T3.
"""
import math
import re
from datetime import datetime

FIL_AREA = math.pi * 0.875 ** 2  # 1.75mm filament
BED = (0.5, 1.0, 270.5, 271.0)
MESH_LIMITS = (30.0, 65.0, 240.0, 246.0)
TRAVEL_F = 18000
Z_F = 1200

# How Snapmaker Orca's U1 profile (0.20mm Standard, 0.4 nozzle, stock hot end) prints each feature: speeds in mm/s and
# accelerations in mm/s². The calibration prints use them, so a test behaves like a real print; every move is also
# held under the filament's max volumetric flow.
SPEED = {"Outer wall": 200, "Inner wall": 300, "Solid infill": 250, "Top surface": 200, "Sparse infill": 270,
         "Overhang": 30, "Bridge": 50}
FIRST_LAYER_SPEED = 50
ACCEL = {"Outer wall": 5000, "Top surface": 2000}
DEFAULT_ACCEL = 10000
FIRST_LAYER_ACCEL = 500
MIN_SPEED = 20  # the slowest a layer is slowed to for its minimum layer time (Orca's slow_down_min_speed)

PURIFIER = {
    "cool": "SET_PURIFIER_MODE MODE=1 DESIRE_TEMP=42 ALARM_TEMP=48 FAN_SPEED=0.6 DELAY_OFF=0 ; strong cooling",
    "warm": "SET_PURIFIER_MODE MODE=3 DESIRE_TEMP=45 FAN_SPEED=0.6 DELAY_OFF=600 ; keep warm",
}


def f(v, n=3):
    s = f"{v:.{n}f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


class Gcode:
    def __init__(self, job, heads, notes=(), bed_temp=60, chamber="cool", defect_detection=True):
        """heads: {head number (1-4): filament dict with the values to print with}."""
        self.job, self.notes = job, list(notes)
        self.heads = dict(sorted(heads.items()))
        self.bed_temp, self.chamber, self.defect = bed_temp, chamber, defect_detection
        self.body = []
        self.x = self.y = None
        self.z = 0.0
        self.head = next(iter(self.heads))
        self.head_start = self.head
        self.retracted = True  # the start sequence ends retracted-ish; first move primes
        self.flow = None  # None: each head's calibrated flow ratio; a number overrides it (the flow test)
        self.min_layer_time = None  # None: the filament's; 0 turns the slow-down off (the pressure advance test)
        self.accel = None
        self.trail = []  # the extrusion path since the last travel, for wiping
        self._layer_at = None  # where the current layer starts in the body, and its clock
        self._layer_t0 = 0.0
        self.layers = 0
        self.e_used = {h: 0.0 for h in self.heads}
        self.seconds = 0.0
        self.bbox = [1e9, 1e9, -1e9, -1e9]
        self.max_z = 0.0
        self.swaps = 0
        self.need_z = False
        self.first_head = None  # the head the print starts with (default: the lowest numbered)
        self.objects = []  # (name, bbox) for EXCLUDE_OBJECT_DEFINE, so one object can be cancelled

    def label(self, name):
        """Mark everything drawn so far as one named object (Klipper's exclude_object)."""
        name = "".join(c if c.isalnum() or c in "-_" else "_" for c in name)
        self.body = [f"EXCLUDE_OBJECT_START NAME={name}"] + self.body + [f"EXCLUDE_OBJECT_END NAME={name}"]
        self.objects.append((name, list(self.bbox)))

    # ----- low level -----
    def p(self, line):
        self.body.append(line)

    def comment(self, text):
        self.p("; " + text)

    def fil(self, head=None):
        return self.heads[head or self.head]

    def retract(self, wipe=True):
        """Retract, wiping back over the line just printed while it does (Orca's U1 profile: a 2mm wipe, all of
        the retraction during it)."""
        if self.retracted:
            return
        v = self.fil()
        r, rs = v["retraction_length"], v["retraction_speed"]
        self.retracted = True
        if r <= 0:
            return
        path = self._wipe_path(v.get("wipe", 0)) if wipe else []
        total = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip([(self.x, self.y)] + path, path))
        if total < 0.2:
            self.p(f"G1 E-{f(r)} F{int(rs * 60)}")
            self.seconds += r / rs
            return
        feed = min(TRAVEL_F / 60 * 0.8, total / (r / rs))  # the retraction ends with the wipe, at no more than its speed
        prev = (self.x, self.y)
        for q in path:
            d = math.hypot(q[0] - prev[0], q[1] - prev[1])
            self.p(f"G1 X{f(q[0])} Y{f(q[1])} E-{f(r * d / total, 5)} F{int(feed * 60)}")
            prev = q
        self.x, self.y = prev
        self.seconds += total / feed
        self.trail = []

    def _wipe_path(self, dist):
        """Points back along the extrusion just printed, `dist` mm in all."""
        if dist <= 0 or self.x is None or len(self.trail) < 2:
            return []
        out, left = [], dist
        cur = (self.x, self.y)
        for q in reversed(self.trail[:-1]):
            d = math.hypot(q[0] - cur[0], q[1] - cur[1])
            if d < 1e-9:
                continue
            if d >= left:
                t = left / d
                out.append((cur[0] + (q[0] - cur[0]) * t, cur[1] + (q[1] - cur[1]) * t))
                return out
            out.append(q)
            left -= d
            cur = q
        return out

    def unretract(self):
        if self.retracted:
            v = self.fil()
            if v["retraction_length"] > 0:
                self.p(f"G1 E{f(v['retraction_length'])} F{int(v['retraction_speed'] * 60)}")
                self.seconds += v["retraction_length"] / v["retraction_speed"]
            self.retracted = False

    def travel(self, x, y, lift=0.4):
        if self.x is not None and math.hypot(x - self.x, y - self.y) < 1.0:
            self.p(f"G1 X{f(x)} Y{f(y)} F{TRAVEL_F}")
        else:
            self.retract()
            if lift and self.x is not None:
                self.p(f"G1 Z{f(self.z + lift)} F{Z_F}")
            self.p(f"G1 X{f(x)} Y{f(y)} F{TRAVEL_F}")
            if lift and self.x is not None:
                self.p(f"G1 Z{f(self.z)} F{Z_F}")
        if self.need_z:  # after a swap the head is still lifted
            self.p(f"G1 Z{f(self.z)} F{Z_F}")
            self.need_z = False
        if self.x is not None:
            self.seconds += math.hypot(x - self.x, y - self.y) / (TRAVEL_F / 60) + 0.1
        self.x, self.y = x, y
        self.trail = [(x, y)]

    def extrude(self, x, y, w, h, speed):
        """Extrude a line to (x, y): w line width, h layer height (mm), speed in mm/s."""
        self.unretract()
        d = math.hypot(x - self.x, y - self.y)
        v = self.fil()
        flow = self.flow if self.flow is not None else v.get("flow_ratio", 1.0)
        speed = min(speed, v.get("max_volumetric", 1e9) / (w * h * flow))  # never past what the hot end melts
        e = d * w * h / FIL_AREA * flow
        self.p(f"G1 X{f(x)} Y{f(y)} E{f(e, 5)} F{int(speed * 60)}")
        if not self.trail or self.trail[-1] != (self.x, self.y):
            self.trail = [(self.x, self.y)]
        self.trail.append((x, y))
        self.e_used[self.head] += e
        self.seconds += d / speed
        self.x, self.y = x, y
        b = self.bbox
        b[0], b[1], b[2], b[3] = min(b[0], x), min(b[1], y), max(b[2], x), max(b[3], y)

    def path(self, pts, w, h, speed, closed=False):
        pts = list(pts) + ([pts[0]] if closed else [])
        self.travel(*pts[0])
        for q in pts[1:]:
            self.extrude(q[0], q[1], w, h, speed)

    def kind(self, name, w):
        self.p(f";TYPE:{name}")
        self.p(f";WIDTH:{f(w)}")
        self.set_accel(FIRST_LAYER_ACCEL if self.layers <= 1 else ACCEL.get(name, DEFAULT_ACCEL))

    def set_accel(self, a):
        if a != self.accel:
            self.p(f"M204 S{int(a)}")
            self.accel = a

    def speed(self, name):
        """The U1 profile's speed for this feature (the first layer's on layer 1); extrude() caps it by flow."""
        return FIRST_LAYER_SPEED if self.layers <= 1 else SPEED.get(name, SPEED["Inner wall"])

    def _end_layer(self):
        """Slow the layer just drawn to the filament's minimum layer time, as a slicer does, so small tests cool
        like real parts."""
        if self._layer_at is None:
            return
        mlt = self.min_layer_time if self.min_layer_time is not None else self.fil().get("min_layer_time", 0)
        took = self.seconds - self._layer_t0
        if mlt and 0 < took < mlt:
            k = took / mlt
            for i in range(self._layer_at, len(self.body)):
                ln = self.body[i]
                if ln.startswith("G1 X") and " E" in ln and " E-" not in ln:
                    m = re.search(r" F(\d+)$", ln)
                    if m:
                        self.body[i] = ln[:m.start()] + f" F{max(MIN_SPEED * 60, int(int(m.group(1)) * k))}"
            self.seconds = self._layer_t0 + mlt
        self._layer_at = None

    def finish(self):
        """Close the last layer (text() does this; call it before reading body directly)."""
        self._end_layer()

    def layer(self, z, h):
        self.retract()
        self._end_layer()
        self.layers += 1
        self.p(";LAYER_CHANGE")
        self.p(f";Z:{f(z)}")
        self.p(f";HEIGHT:{f(h)}")
        self.p(f"G1 Z{f(z)} F{Z_F}")
        self.p(";AFTER_LAYER_CHANGE")
        self.p(f"SET_PRINT_STATS_INFO CURRENT_LAYER={self.layers}")
        self.z = z
        self.max_z = max(self.max_z, z)
        self._layer_at, self._layer_t0 = len(self.body), self.seconds
        self.trail = []

    def fan(self, pct):
        self.p(f"M106 S{int(round(max(0, min(100, pct)) * 2.55))}")

    def temp(self, t, wait=True):
        self.p(f"M{109 if wait else 104} S{int(t)}")
        if wait:
            self.seconds += 15

    def pressure_advance(self, v):
        self.p(f"SET_PRESSURE_ADVANCE ADVANCE={f(v, 4)}")

    def tool(self, head, park_off=False):
        """Swap to another head, the way Orca's U1 profile does."""
        if head == self.head:
            return
        old, new = self.fil(), self.fil(head)
        self.retract()
        self.p(f"G1 E-{f(max(0, 10 - old['retraction_length']))} F1800")
        if park_off:  # this head isn't used again
            self.p(f"M104 T{self.head - 1} S0 ; T{self.head - 1} done")
        else:
            self.p(f"M104 T{self.head - 1} S{int(old['standby_temp'])} ; T{self.head - 1} standby")
        self.p(f"; Change Tool{self.head - 1} -> Tool{head - 1} (layer {max(0, self.layers - 1)})")
        self.p("G91")
        self.p("G1 Z1.5 F600")
        self.p("G90")
        self.p(f"G1 F{TRAVEL_F}")
        self.p(f"M109 S{int(new['nozzle_temp'])} T{head - 1}")
        self.p("M400")
        self.p(f"T{head - 1}")
        self.p(f"SM_PRINT_PREEXTRUDE_FILAMENT INDEX={head - 1}")
        self.p("G90")
        self.pressure_advance(new["pressure_advance"])
        self.fan(new["fan"])
        self.p(f"G1 E-{f(new['retraction_length'])} F1800")
        self.head = head
        self.retracted = True
        self.trail = []
        self.x = self.y = None
        self.need_z = True
        self.swaps += 1
        self.seconds += 25

    # ----- whole file -----
    def _start(self):
        fh = self.first_head or next(iter(self.heads))
        first = self.heads[fh]
        h0 = fh - 1
        used = [h - 1 for h in self.heads]
        L = ["; ===== U1 start (Snapmaker Orca U1 0.4 start G-code, 20260128) =====",
             "SET_PRINT_AUTO_BED_LEVELING ENABLE=1", "PRINT_START"]
        if self.defect:
            L.append("DEFECT_DETECTION_START")
        L += [f"SET_PRINT_STATS_INFO TOTAL_LAYER={self.layers} CURRENT_LAYER=0",
              f"M140 S{int(self.bed_temp)}", f"M104 T{h0} S140", "M204 S10000",
              PURIFIER[self.chamber], "G28 X Y"]
        if self.defect:
            L.append("DEFECT_DETECT_NOODLE_FIRST")
        L += [f"T{h0}", "G90"]
        if self.defect:
            L.append("DEFECT_DETECTION_DETECT_BED")
        L += ["SM_PRINT_CHECK_SWITCH_EXTRUDER",
              "; auto feed per used head. The U1's own pressure advance measurement (SM_PRINT_FLOW_CALIBRATE) is",
              "; left out: each head prints with its calibrated value, set below and at every tool change."]
        for i, t in enumerate(used):
            if i + 1 < len(used):
                L.append(f"SM_PRINT_EXTRUDER_PREHEAT EXTRUDER={used[i + 1]} TEMP=140")
            L += [f"SM_PRINT_AUTO_FEED EXTRUDER={t}"]
        L += [f"M104 S0 T{t} A0" for t in range(4)]
        ft = int(first["first_layer_temp"])
        L += [f"M104 T{h0} S{ft}", f"T{h0}", f"M109 T{h0} S{ft}", f"SM_PRINT_PREEXTRUDE_FILAMENT INDEX={h0}",
              f"M104 T{h0} S120", f"T{h0}", "M106 S255", "M106 P2 S0", "MOVE_TO_DISCARD_FILAMENT_POSITION",
              f"M109 T{h0} S120", "ROUGHLY_CLEAN_NOZZLE_WITH_DISCARD", "MOVE_TO_XY_IDLE_POSITION_EXTRUDER",
              "M107", "G28 Z I140 J140", "M107", "DETECT_BED_PLATE", "M106 S255", "G90", "G0 Z5 F10000",
              "MOVE_TO_DISCARD_FILAMENT_POSITION", "M109 S160", "ROUGHLY_CLEAN_NOZZLE",
              "MOVE_TO_XY_IDLE_POSITION_EXTRUDER", "FINELY_CLEAN_NOZZLE_STAGE_1", "M104 S120", "G0 Z5 F10000",
              "MOVE_TO_DISCARD_FILAMENT_POSITION", "ROUGHLY_CLEAN_NOZZLE", "MOVE_TO_XY_IDLE_POSITION_EXTRUDER",
              "FINELY_CLEAN_NOZZLE_STAGE_2", "M106 S255", "M109 S120", f"M190 S{int(self.bed_temp)}", "M107 P2",
              "G90", "G0 Z5 F10000", "WAIT_CHAMBER_TEMP TIMEOUT=180", "M107", "G28 Z", "M107"]
        b = self.bbox
        mx0, my0 = max(MESH_LIMITS[0], b[0] - 15), max(MESH_LIMITS[1], b[1] - 15)
        mx1, my1 = min(MESH_LIMITS[2], b[2] + 15), min(MESH_LIMITS[3], b[3] + 15)
        if mx1 - mx0 < 40:
            mx0, mx1 = max(MESH_LIMITS[0], (mx0 + mx1) / 2 - 20), min(MESH_LIMITS[2], (mx0 + mx1) / 2 + 20)
        if my1 - my0 < 40:
            my0, my1 = max(MESH_LIMITS[1], (my0 + my1) / 2 - 20), min(MESH_LIMITS[3], (my0 + my1) / 2 + 20)
        px = max(3, min(11, round((mx1 - mx0) / 20) + 1))
        py = max(3, min(11, round((my1 - my0) / 20) + 1))
        L.append(f"BED_MESH_CALIBRATE mesh_min={mx0:.3f},{my0:.3f} mesh_max={mx1:.3f},{my1:.3f} "
                 f"ALGORITHM=bicubic PROBE_COUNT={px},{py} ADAPTIVE=0 ADAPTIVE_MARGIN=0")
        for name, (x0, y0, x1, y1) in self.objects:
            L.append(f"EXCLUDE_OBJECT_DEFINE NAME={name} CENTER={f((x0 + x1) / 2)},{f((y0 + y1) / 2)} "
                     f"POLYGON=[[{f(x0)},{f(y0)}],[{f(x1)},{f(y0)}],[{f(x1)},{f(y1)}],[{f(x0)},{f(y1)}],[{f(x0)},{f(y0)}]]")
        L += ["; start line", "G90", "G1 Z1.5", "G0 X85.0 Y1.0 Z2 F18000", f"M109 S{ft}", "G1 Z0.2", "M83",
              "G1 X185.0 E15.0 F360", "G1 Z1.5", "G90", "M106 S0",
              "G90", "M83", "G92 E0",
              f"SET_PRESSURE_ADVANCE ADVANCE={f(first['pressure_advance'], 4)} ; {first['name']}",
              "; ===== end of start ====="]
        return L

    def text(self):
        self._end_layer()
        now = datetime.now()
        heads = list(self.heads)
        fils = [self.heads.get(h) for h in range(1, 5)]
        g = lambda key, d: ",".join(str(fl[key]) if fl else str(d) for fl in fils)
        grams = {h: self.e_used[h] * FIL_AREA / 1000 * self.heads[h].get("density", 1.24) for h in heads}
        mm = [self.e_used.get(h, 0) for h in range(1, 5)]
        cm3 = [m * FIL_AREA / 1000 for m in mm]
        dens = [fl.get("density", 1.24) if fl else 1.24 for fl in fils]
        secs = int(self.seconds + 420)  # + the start sequence (feed, flow calibration, cleaning, mesh)
        hms = f"{secs // 3600}h {secs % 3600 // 60}m {secs % 60}s" if secs >= 3600 else f"{secs // 60}m {secs % 60}s"
        L = [f"; generated by u1cal 0.2 (Claude calibration suite) - metadata written in OrcaSlicer 2.3.1 on "
             f"{now:%Y-%m-%d} at {now:%H:%M:%S} format so the U1 reads it",
             f"; job: {self.job}"]
        L += [f"; note: {n}" for n in self.notes]
        L += ["; note: Keep the screen's filament-to-head mapping 1:1 (T0=head 1 ...).",
              "; note: Leave Dynamic Flow Calibration off if you start this from the printer's screen: the file sets "
              "each head's calibrated pressure advance itself.",
              "; HEADER_BLOCK_START", f"; total layer number: {self.layers}",
              f"; max_z_height: {self.max_z:.2f}", "; HEADER_BLOCK_END", ""]
        L += self._start()
        L += self.body
        L += ["; ===== U1 end (Snapmaker Orca U1 0.4 end G-code, 20260605) =====",
              "G91", "G1 Z2 F600", "G90", "M106 S0", "PRINT_END", ""]
        L += [f"; filament used [mm] = {', '.join(f'{m:.2f}' for m in mm)}",
              f"; filament used [cm3] = {', '.join(f'{c:.2f}' for c in cm3)}",
              f"; filament used [g] = {', '.join(f'{c * d:.2f}' for c, d in zip(cm3, dens))}",
              f"; total filament used [g] = {sum(grams.values()):.2f}",
              f"; estimated printing time (normal mode) = {hms}",
              f"; total layers count = {self.layers}",
              "; CONFIG_BLOCK_START",
              "; printer_model = Snapmaker U1",
              '; printer_settings_id = "Snapmaker U1 (0.4 nozzle)"',
              "; machine_tool_change_time = 5",
              "; printable_area = 0.5x1.0,270.5x1.0,270.5x271.0,0.5x271.0",
              "; printable_height = 270.05",
              "; filament_type = " + ";".join(fl["material"] if fl else "PLA" for fl in fils),
              "; filament_colour = " + ";".join(fl.get("colour", "#888888") if fl else "#888888" for fl in fils),
              "; filament_settings_id = " + ";".join(f'"{fl["name"]}"' if fl else '"unused"' for fl in fils),
              "; filament_diameter = 1.75,1.75,1.75,1.75",
              "; filament_density = " + ",".join(str(d) for d in dens),
              "; filament_flow_ratio = " + g("flow_ratio", 0.98),
              "; filament_max_volumetric_speed = " + g("max_volumetric", 12),
              "; nozzle_temperature = " + g("nozzle_temp", 210),
              "; first_layer_temperature = " + g("first_layer_temp", 215),
              f"; first_layer_bed_temperature = {int(self.bed_temp)}",
              f"; textured_plate_temp_initial_layer = {','.join(str(int(self.bed_temp)) for _ in range(4))}",
              "; nozzle_diameter = 0.4,0.4,0.4,0.4",
              "; filament_retract_length_toolchange = 10,10,10,10",
              "; print_sequence = by layer",
              "; curr_bed_type = Textured PEI Plate",
              "; CONFIG_BLOCK_END", ""]
        return "\n".join(L)


# ----- geometry helpers -----
def rect(cx, cy, w, h):
    x0, y0, x1, y1 = cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def walls(g, cx, cy, w, h, n, lw, lh, speed, outer_speed=None, kind=True):
    """n perimeters of a w x h rectangle, inside out (outer wall last)."""
    for i in reversed(range(n)):
        inset = lw / 2 + i * lw
        if kind:
            g.kind("Outer wall" if i == 0 else "Inner wall", lw)
        g.path(rect(cx, cy, w - 2 * inset, h - 2 * inset), lw, lh,
               (outer_speed or speed) if i == 0 else speed, closed=True)


def solid_fill(g, cx, cy, w, h, lw, lh, speed, along_x=True, inset=0.0):
    """Zig-zag solid infill over a rectangle (inset from its edge)."""
    g.kind("Solid infill", lw)
    x0, y0 = cx - w / 2 + inset + lw / 2, cy - h / 2 + inset + lw / 2
    x1, y1 = cx + w / 2 - inset - lw / 2, cy + h / 2 - inset - lw / 2
    if x1 <= x0 or y1 <= y0:
        return
    if along_x:
        n = int((y1 - y0) / lw) + 1
        for k in range(n):
            y = y0 + k * (y1 - y0) / max(1, n - 1)
            a, b = (x0, x1) if k % 2 == 0 else (x1, x0)
            if k == 0:
                g.travel(a, y)
            else:
                g.extrude(a, y, lw, lh, speed)
            g.extrude(b, y, lw, lh, speed)
    else:
        n = int((x1 - x0) / lw) + 1
        for k in range(n):
            x = x0 + k * (x1 - x0) / max(1, n - 1)
            a, b = (y0, y1) if k % 2 == 0 else (y1, y0)
            if k == 0:
                g.travel(x, a)
            else:
                g.extrude(x, a, lw, lh, speed)
            g.extrude(x, b, lw, lh, speed)
