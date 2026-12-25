"""A small example network with coordinates."""

import numpy as np
import pandas as pd
import pypsa

from pypsa_gui.core import groups

BUSES = {
    "Hamburg": (9.99, 53.55),
    "Berlin": (13.40, 52.52),
    "Hannover": (9.73, 52.37),
    "Cologne": (6.96, 50.94),
    "Frankfurt": (8.68, 50.11),
    "Munich": (11.58, 48.14),
}
LINES = [
    ("Hamburg", "Hannover", 150, 2200),
    ("Hamburg", "Berlin", 290, 1500),
    ("Hannover", "Berlin", 280, 1500),
    ("Hannover", "Cologne", 290, 1800),
    ("Hannover", "Frankfurt", 350, 1500),
    ("Cologne", "Frankfurt", 190, 1800),
    ("Frankfurt", "Munich", 390, 1600),
    ("Berlin", "Munich", 590, 900),
]
PEAK_LOAD = {
    "Hamburg": 1500,
    "Berlin": 2000,
    "Hannover": 900,
    "Cologne": 2200,
    "Frankfurt": 1800,
    "Munich": 1900,
}
CARRIERS = {
    "AC": "#64748b",
    "wind": "#2a78d6",
    "solar": "#eda100",
    "lignite": "#8a5a3c",
    "gas": "#eb6834",
    "battery": "#1baf7a",
    "hydrogen": "#c2569b",
}
HYDROGEN_STORAGE = """
name: hydrogen_storage
description: Makes hydrogen from cheap power, stores it and turns it back into power
parameters:
  bus: null
  min_hours: 20
  cost_electrolyser: 20
  cost_fuel_cell: 20
  cost_tank: 0.3
components:
  Bus:
    h2: {carrier: hydrogen}
  Link:
    electrolyser: {bus0: $bus, bus1: "@h2", carrier: hydrogen, efficiency: 0.7,
                   p_nom_extendable: true, capital_cost: $cost_electrolyser}
    fuel_cell: {bus0: "@h2", bus1: $bus, carrier: hydrogen, efficiency: 0.55,
                p_nom_extendable: true, capital_cost: $cost_fuel_cell}
  Store:
    tank: {bus: "@h2", carrier: hydrogen, e_nom_extendable: true, e_cyclic: true,
           capital_cost: $cost_tank}
math:
  constraints:
    hydrogen_storage_duration:
      description: The full tank feeds the fuel cell for at least min_hours
      dims: [scenario, hydrogen_storage]
      expression: >-
        at(stores_e_nom_effective, by=hydrogen_storage[tank])
        >= hydrogen_storage_min_hours
        * at(links_p_nom_effective, by=hydrogen_storage[fuel_cell])
"""


def build_example() -> pypsa.Network:
    hours = np.arange(24)
    n = pypsa.Network(
        name="Six German cities",
        snapshots=pd.date_range("2030-06-01", periods=24, freq="h"),
    )
    n.add("Carrier", list(CARRIERS), color=list(CARRIERS.values()))
    for bus, (x, y) in BUSES.items():
        n.add("Bus", bus, x=x, y=y, v_nom=380, carrier="AC")
    for bus0, bus1, length, s_nom in LINES:
        n.add(
            "Line",
            f"{bus0}-{bus1}",
            bus0=bus0,
            bus1=bus1,
            length=length,
            x=0.3 * length,
            r=0.03 * length,
            s_nom=s_nom,
            carrier="AC",
        )

    daily = 0.75 + 0.2 * np.sin((hours - 8) / 24 * 2 * np.pi)
    daily += 0.05 * np.sin((hours - 17) / 12 * 2 * np.pi)
    for bus, peak in PEAK_LOAD.items():
        n.add("Load", f"{bus} load", bus=bus, p_set=(peak * daily).round(1))

    wind = (0.55 + 0.25 * np.cos(hours / 24 * 2 * np.pi)).round(3)
    sun = np.clip(np.sin((hours - 5) / 15 * np.pi), 0, None).round(3)
    sun[(hours < 5) | (hours > 20)] = 0
    n.add(
        "Generator",
        "Hamburg wind",
        bus="Hamburg",
        carrier="wind",
        p_nom=6000,
        p_max_pu=wind,
        marginal_cost=0.5,
    )
    n.add(
        "Generator",
        "Munich solar",
        bus="Munich",
        carrier="solar",
        p_nom=4500,
        p_max_pu=sun,
        marginal_cost=0.2,
    )
    for name, bus, carrier, p_nom, cost in [
        ("Berlin lignite", "Berlin", "lignite", 2500, 45),
        ("Cologne lignite", "Cologne", "lignite", 3000, 42),
        ("Frankfurt gas", "Frankfurt", "gas", 2500, 80),
        ("Munich gas", "Munich", "gas", 2500, 85),
    ]:
        n.add(
            "Generator",
            name,
            bus=bus,
            carrier=carrier,
            p_nom=p_nom,
            marginal_cost=cost,
        )
    n.add(
        "Store",
        "Munich battery",
        bus="Munich",
        carrier="battery",
        e_nom=4000,
        max_hours=4,
        e_cyclic=True,
        efficiency_store=0.95,
        efficiency_dispatch=0.95,
    )
    n.composites.register(HYDROGEN_STORAGE)
    n.add("hydrogen_storage", "Hamburg storage", bus="Hamburg")
    groups.place_composite(n, "Hamburg storage")
    return n
