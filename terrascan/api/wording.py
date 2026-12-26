"""Words for results. Buildings and land are never called destroyed or damaged (spec §15.5)."""

DISCLAIMER = "Likely affected, from 10 m satellite data. Not a damage assessment."

# For buildings and roads (spec §8.2). Unburned ones are not listed at all.
LIKELIHOOD = {
    2: "possibly affected",
    3: "likely affected",
    4: "likely affected",
    5: "likely affected",
}

# ESA WorldCover classes without water, which is never mapped (ADR 0031).
LAND_LABELS = {
    10: "Forest",
    20: "Shrubs",
    30: "Grass",
    40: "Farmland",
    50: "Built-up land",
    60: "Bare ground",
    70: "Snow and ice",
    90: "Wetland",
    95: "Mangroves",
    100: "Moss and lichen",
}

CLASS_LABELS = {
    1: "Unburned",
    2: "Low severity",
    3: "Moderate severity",
    4: "High severity",
    5: "Burned, severity unknown",
}
