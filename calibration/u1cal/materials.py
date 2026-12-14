"""Starting values and test ranges per material, used until a filament has its own calibrated values.

The starting values follow Snapmaker Orca's own U1 profiles (Generic PLA, PETG, ABS and ASA for the 0.4 nozzle, and
the U1 machine: 1.5mm retraction at 30mm/s with a 2mm wipe), so an uncalibrated filament prints the way Snapmaker
tuned it. The calibration history replaces them as soon as a filament (or another filament of the same material) has
been measured. Ranges are what each test sweeps the first time.
"""

MATERIALS = {
    "PLA": {
        "nozzle_temp": 220, "first_layer_temp": 225, "bed_temp": 60, "standby_temp": 180,
        "fan": 100, "flow_ratio": 0.98, "pressure_advance": 0.02,
        "retraction_length": 1.5, "retraction_speed": 30, "wipe": 2, "max_volumetric": 15, "min_layer_time": 8,
        "density": 1.24, "chamber": "cool", "hood": "open",
        "ranges": {
            "temp": (230, 190, 5), "flow": (0.90, 1.06, 0.02), "pa": (0.0, 0.08, 0.005),
            "retraction": (0.0, 1.0, 0.1), "mvs": (10, 36, 2), "fan": [40, 60, 80, 100],
        },
    },
    "PETG": {
        "nozzle_temp": 250, "first_layer_temp": 255, "bed_temp": 75, "standby_temp": 210,
        "fan": 40, "flow_ratio": 0.95, "pressure_advance": 0.04,
        "retraction_length": 1.5, "retraction_speed": 30, "wipe": 2, "max_volumetric": 12, "min_layer_time": 12,
        "density": 1.27, "chamber": "cool", "hood": "open",
        "ranges": {
            "temp": (260, 220, 5), "flow": (0.88, 1.04, 0.02), "pa": (0.0, 0.10, 0.005),
            "retraction": (0.0, 1.0, 0.1), "mvs": (6, 24, 1.5), "fan": [20, 40, 60, 90],
        },
    },
    "ABS": {
        "nozzle_temp": 260, "first_layer_temp": 265, "bed_temp": 100, "standby_temp": 220,
        "fan": 15, "flow_ratio": 0.95, "pressure_advance": 0.02,
        "retraction_length": 1.5, "retraction_speed": 30, "wipe": 2, "max_volumetric": 14, "min_layer_time": 10,
        "density": 1.04, "chamber": "warm", "hood": "closed",
        "ranges": {
            "temp": (280, 240, 5), "flow": (0.88, 1.04, 0.02), "pa": (0.0, 0.08, 0.005),
            "retraction": (0.0, 1.0, 0.1), "mvs": (8, 28, 2), "fan": [0, 10, 20, 40],
        },
    },
    "ASA": {
        "nozzle_temp": 260, "first_layer_temp": 265, "bed_temp": 100, "standby_temp": 220,
        "fan": 15, "flow_ratio": 0.95, "pressure_advance": 0.02,
        "retraction_length": 1.5, "retraction_speed": 30, "wipe": 2, "max_volumetric": 12, "min_layer_time": 10,
        "density": 1.07, "chamber": "warm", "hood": "closed",
        "ranges": {
            "temp": (275, 240, 5), "flow": (0.88, 1.04, 0.02), "pa": (0.0, 0.08, 0.005),
            "retraction": (0.0, 1.0, 0.1), "mvs": (8, 26, 2), "fan": [0, 10, 20, 40],
        },
    },
}

# The filament values a calibration can set, with how they are shown.
VALUE_LABELS = {
    "nozzle_temp": ("Nozzle temperature", "°C"),
    "flow_ratio": ("Flow ratio", ""),
    "pressure_advance": ("Pressure advance", ""),
    "retraction_length": ("Retraction", "mm"),
    "max_volumetric": ("Max volumetric flow", "mm³/s"),
    "fan": ("Part fan", "%"),
    "shrink_xy": ("XY shrink compensation", "%"),
}


def material(name):
    return MATERIALS.get((name or "").upper(), MATERIALS["PLA"])


# Common filament colours for the colour picker. The name goes into the filament's id
# (snapmaker-pla-red), so two colours of one brand and material are two filaments.
COLOURS = [
    ("White", "#F4F4F1"), ("Black", "#1E1E1E"), ("Grey", "#8C8C8C"), ("Silver", "#C0C0C0"),
    ("Red", "#C8102E"), ("Orange", "#FF7F1F"), ("Yellow", "#F5D90A"), ("Gold", "#C9A227"),
    ("Green", "#2E8B57"), ("Blue", "#1F5FBF"), ("Light blue", "#6CB4EE"), ("Purple", "#6A3FA0"),
    ("Pink", "#F28CB1"), ("Brown", "#7B4A2D"), ("Beige", "#E8D9B5"), ("Natural", "#EDE6D6"),
]
