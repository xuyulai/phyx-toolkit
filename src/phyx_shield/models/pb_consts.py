"""
Physical constants for the lead-equivalent model: NIST/XCOM mass attenuation
coefficients for pure lead, the JJG 393-2003 Annex B tube-voltage -> average
energy table, and radionuclide gamma-line data (energy keV, emission
probability %). Ported 1:1 from the original tool's JavaScript constants.
"""

PB_RHO = 11.34  # g/cm^3

# (E_keV, mass attenuation coefficient cm^2/g). Split at the Pb K-edge
# (88.0 keV) into two monotonic tables to avoid interpolating across it.
PB_LOW = [(20, 86.36), (30, 30.32), (40, 14.36), (50, 8.041), (60, 5.021), (80, 2.419), (88, 1.910)]
PB_HIGH = [
    (88, 7.683), (100, 5.549), (150, 2.014), (200, 0.9985), (300, 0.4031),
    (400, 0.2323), (500, 0.1614), (600, 0.1248), (800, 0.0887), (1000, 0.0710),
    (1250, 0.05876), (1500, 0.05222), (2000, 0.04606),
]

# JJG 393-2003 Annex B Table B1: tube voltage (kV) -> average energy (keV).
# 160/180 kV rows are conventions used by the measurement datasets (not in
# the original standard table) and are flagged accordingly.
JJG393 = [
    (15, 12, ""), (20, 16, ""), (25, 20, ""), (30, 24, ""), (40, 33, ""),
    (60, 48, ""), (80, 65, ""), (100, 83, ""), (120, 100, ""), (150, 118, ""),
    (160, 130, "convention"), (180, 150, "convention"), (200, 164, ""), (250, 208, ""), (300, 250, ""),
]

# Radionuclide gamma lines: {name: [(E_keV, intensity_%), ...]}
NUCLIDES = {
    "241Am": [(59.54, 35.9)],
    "109Cd": [(88.03, 3.64)],
    "137Cs": [(661.66, 85.1)],
    "60Co": [(1173.23, 99.85), (1332.49, 99.98)],
    "131I": [(364.49, 81.5), (636.99, 7.16), (284.31, 6.12), (80.19, 2.62), (722.91, 1.77)],
}


def nuclide_effective_energy(name: str) -> float:
    lines = NUCLIDES[name]
    w = sum(i for _, i in lines)
    return sum(e * i for e, i in lines) / w
