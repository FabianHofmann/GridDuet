"""What a global constraint counts."""

import re
from typing import Any


def is_carbon(limit: Any) -> bool:
    """Other tools have their own kinds, such as `co2_atmosphere`."""
    text = f"{limit.type} {limit.carrier_attribute} {limit.name}"
    return re.search(r"co2|carbon", text, re.IGNORECASE) is not None


def counts_energy(limit: Any) -> bool:
    """Whether it adds up over time, and so over the years of a period."""
    kinds = {"primary_energy", "operational_limit"}
    return limit.type in kinds or is_carbon(limit)
