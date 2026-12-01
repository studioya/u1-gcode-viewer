"""Starting values and test ranges per material, used until a filament has its own calibrated values.

These are deliberately conservative middles; the calibration history replaces them as soon as
a filament (or another filament of the same material) has been measured.
"""

MATERIALS = {
    "PLA": {
        "nozzle_temp": 210, "first_layer_temp": 215, "bed_temp": 60, "standby_temp": 170,
        "fan": 100, "flow_ratio": 0.98, "pressure_advance": 0.03,
        "retraction_length": 0.8, "retraction_speed": 30, "max_volumetric": 15,
        "density": 1.24, "chamber": "cool", "hood": "open",
        "ranges": {
            "temp": (230, 190, 5), "flow": (0.90, 1.06, 0.02), "pa": (0.0, 0.08, 0.005),
            "retraction": (0.2, 2.0, 0.2), "mvs": (6, 26, 2), "fan": [40, 60, 80, 100],
        },
    },
    "PETG": {
        "nozzle_temp": 240, "first_layer_temp": 245, "bed_temp": 75, "standby_temp": 200,
        "fan": 40, "flow_ratio": 0.95, "pressure_advance": 0.04,
        "retraction_length": 0.8, "retraction_speed": 30, "max_volumetric": 10,
        "density": 1.27, "chamber": "cool", "hood": "open",
        "ranges": {
            "temp": (260, 220, 5), "flow": (0.88, 1.04, 0.02), "pa": (0.0, 0.10, 0.005),
            "retraction": (0.2, 2.0, 0.2), "mvs": (4, 18, 1.5), "fan": [10, 30, 50, 70],
        },
    },
    "ABS": {
        "nozzle_temp": 250, "first_layer_temp": 255, "bed_temp": 100, "standby_temp": 210,
        "fan": 15, "flow_ratio": 0.95, "pressure_advance": 0.03,
        "retraction_length": 0.6, "retraction_speed": 30, "max_volumetric": 14,
        "density": 1.04, "chamber": "warm", "hood": "closed",
        "ranges": {
            "temp": (275, 235, 5), "flow": (0.88, 1.04, 0.02), "pa": (0.0, 0.08, 0.005),
            "retraction": (0.2, 1.6, 0.2), "mvs": (6, 24, 2), "fan": [0, 10, 20, 40],
        },
    },
    "ASA": {
        "nozzle_temp": 255, "first_layer_temp": 260, "bed_temp": 100, "standby_temp": 215,
        "fan": 15, "flow_ratio": 0.95, "pressure_advance": 0.03,
        "retraction_length": 0.6, "retraction_speed": 30, "max_volumetric": 13,
        "density": 1.07, "chamber": "warm", "hood": "closed",
        "ranges": {
            "temp": (270, 240, 5), "flow": (0.88, 1.04, 0.02), "pa": (0.0, 0.08, 0.005),
            "retraction": (0.2, 1.6, 0.2), "mvs": (6, 22, 2), "fan": [0, 10, 20, 40],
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
