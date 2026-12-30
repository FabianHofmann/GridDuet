"""A small example network with coordinates."""

import numpy as np
import pandas as pd
import pypsa
import shapely

from gridduet.core import groups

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
BORDER = """
9.97 47.5, 8.57 47.78, 8.43 47.59, 7.57 47.61, 7.62 48.16, 8.13 48.97, 6.73 49.16,
6.35 49.45, 6.49 49.8, 6.11 50.09, 6.34 50.45, 5.86 51.03, 6.13 51.15, 6.19 51.41,
5.95 51.8, 6.74 51.91, 6.72 52.08, 6.98 52.21, 7.04 52.38, 6.69 52.53, 7.01 52.63,
7.18 52.97, 7.2 53.28, 7.05 53.38, 7.21 53.66, 8.01 53.69, 8.11 53.47, 8.33 53.61,
8.49 53.39, 8.62 53.88, 9.21 53.86, 9.59 53.6, 9.78 53.55, 9.31 53.86, 8.98 53.93,
8.91 54.26, 8.65 54.29, 8.96 54.54, 8.67 54.9, 9.62 54.85, 10.02 54.67, 9.87 54.47,
11.01 54.38, 11.01 54.18, 10.81 54.08, 10.92 54, 11.4 53.95, 12.58 54.47, 13.73
54.15, 13.87 53.85, 14.26 53.73, 14.41 53.22, 14.13 52.88, 14.62 52.53, 14.55 52.36,
14.75 52.08, 14.6 51.83, 14.73 51.52, 14.93 51.43, 14.96 51.09, 14.77 50.82, 14.32
51.04, 14.37 50.9, 12.55 50.39, 12.28 50.18, 12.09 50.27, 12.51 49.9, 12.39 49.74,
12.63 49.46, 13.77 48.82, 13.79 48.59, 13.49 48.58, 13.38 48.36, 12.76 48.11, 13.06
47.66, 13.02 47.48, 12.21 47.72, 11.04 47.39, 10.44 47.55, 10.18 47.28, 9.97 47.5
"""
"""Germany, roughly, in degrees. From Natural Earth, which is in the public domain."""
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


def add_zones(n: pypsa.Network) -> None:
    """An area for each bus, up to halfway to its neighbours. They are made up."""
    border = shapely.from_wkt(f"POLYGON (({BORDER}))")
    places = shapely.points(list(BUSES.values()))
    cells = shapely.voronoi_polygons(
        shapely.multipoints(places), extend_to=border, ordered=True
    )
    n.add(
        "Shape",
        [f"{bus} zone" for bus in BUSES],
        geometry=shapely.intersection(shapely.get_parts(cells), border),
        component="Bus",
        idx=list(BUSES),
        type="zone",
    )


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
            # Two circuits. One could not carry `s_nom` that far in the AC power flow.
            x=0.15 * length,
            r=0.015 * length,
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
    with groups.following_buses(n):
        n.add("hydrogen_storage", "Hamburg storage", bus="Hamburg")
    add_zones(n)
    return n
