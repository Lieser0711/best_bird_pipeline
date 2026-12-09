"""Configuration of available analytical map metrics."""

FIND_BIRD_METRICS = {
    "detection_frequency": {
        "label": "Detection frequency",
        "vmin": 0,
        "vmax": None,
        "percentage": True,
        "description": (
            "Proportion of active observation days on which "
            "the selected species was reported."
        ),
    },
    "relative_observation_share": {
        "label": "Relative observation share",
        "vmin": 0,
        "vmax": None,
        "percentage": True,
        "description": (
            "Proportion of observation records belonging "
            "to the selected species among all selected species."
        ),
    },
    "mean_individual_count": {
        "label": "Mean individual count",
        "vmin": 0,
        "vmax": None,
        "percentage": False,
        "description": (
            "Average number of individuals per observation "
            "record with a valid individual count."
        ),
    },
    "observation_count": {
        "label": "Observation count",
        "vmin": 0,
        "vmax": None,
        "percentage": False,
        "description": ("Number of reported observations of the selected species."),
    },
    "active_observation_days": {
        "label": "Active observation days",
        "vmin": 0,
        "vmax": None,
        "percentage": False,
        "description": (
            "Number of distinct days with at least one "
            "reported observation of any selected species."
        ),
    },
}


HOTSPOT_METRICS = {
    "avg_daily_species_richness": {
        "label": "Average daily species richness",
        "description": (
            "Average number of distinct bird species "
            "reported per active observation day."
        ),
        "percentage": False,
        "vmin": 1.0,
        "vmax": None,
    },
    "species_evenness": {
        "label": "Species evenness",
        "description": (
            "How evenly observation reports are distributed "
            "across the reported species. Values range from "
            "0 to 1. Undefined for single-species grids."
        ),
        "percentage": False,
        "vmin": 0.0,
        "vmax": 1.0,
    },
    "unique_species": {
        "label": "Total species richness",
        "description": (
            "Number of distinct bird species reported "
            "during the selected historical period."
        ),
        "percentage": False,
        "vmin": 1.0,
        "vmax": 12.0,
    },
    "max_daily_species_richness": {
        "label": "Maximum daily species richness",
        "description": (
            "Highest number of distinct bird species reported on a single day."
        ),
        "percentage": False,
        "vmin": 1.0,
        "vmax": 12.0,
    },
    "active_observation_days": {
        "label": "Active observation days",
        "description": (
            "Number of days with at least one observation "
            "report of any selected bird species."
        ),
        "percentage": False,
        "vmin": 0.0,
        "vmax": None,
    },
}
