"""Small files in place of the published data, so that no test needs the internet."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from gridduet.features.data.catalogue import DATASETS

PLANTS = """\
Name,Country,Fueltype,Technology,Capacity,DateIn,DateOut,lat,lon,StorageCapacity_MWh
Old nuclear,Germany,Nuclear,Steam Turbine,1400,1988,2023,53.5,10.0,
Port coal,Germany,Hard Coal,Steam Turbine,800,2000,,53.6,9.9,
Harbour coal,Germany,Hard Coal,,200,,,53.4,10.1,
South gas,Germany,Natural Gas,CCGT,500,2010,,48.2,11.5,
South engine,Germany,Natural Gas,Combustion Engine,20,2010,,48.2,11.5,
Future gas,Germany,Natural Gas,CCGT,900,2031,,48.2,11.5,
North wind,Germany,Wind,Onshore,300,2015,,53.7,9.8,
South sun,Germany,Solar,PV,100,2015,,48.0,11.6,
Alpine pump,Germany,Hydro,Pumped Storage,250,1980,,47.9,11.4,2000
Odd pump,Germany,Hydro,Pumped Storage,100,1980,,47.9,11.4,900000
Alpine lake,Germany,Hydro,Reservoir,50,1960,,47.9,11.4,
Warm tank,Germany,Heat Storage,,10,2015,,47.9,11.4,
Border coal,Austria,Hard Coal,Steam Turbine,400,1990,,48.2,11.7,
"""
COSTS = """\
technology,parameter,value,unit,source,further description,currency_year
coal,investment,2000,EUR/kW_e,A book,,2025
coal,FOM,2,%/year,A book,,2025
coal,VOM,3,EUR/MWh_e,A book,,2025
coal,fuel,8,EUR/MWh_th,A book,,2025
coal,efficiency,0.4,p.u.,A book,,2025
coal,lifetime,40,years,A book,,2025
coal,CO2 intensity,0.34,tCO2/MWh_th,A book,,
CCGT,investment,1000,EUR/kW,A book,,2025
CCGT,VOM,4,EUR/MWh,A book,,2025
CCGT,efficiency,0.5,per unit,A book,,2025
CCGT,lifetime,25,years,A book,,2025
gas,fuel,30,EUR/MWh_th,A book,,2025
gas,CO2 intensity,0.2,tCO2/MWh_th,A book,,
battery inverter,investment,200,EUR/kW,A book,,2025
battery inverter,efficiency,0.81,per unit,A book,,2025
battery inverter,lifetime,10,years,A book,,2025
battery storage,investment,100,EUR/kWh,A book,,2025
battery storage,lifetime,20,years,A book,,2025
PHS,investment,3000,EUR/kWel,A book,,2025
PHS,efficiency,0.64,per unit,A book,,2025
PHS,lifetime,80,years,A book,,2025
"""


def demand_file() -> str:
    """Germany has the number of the hour in the year + 20,000. Austria has gaps."""
    hours = pd.date_range("2019-01-01", "2020-12-31 23:00", freq="h", tz="UTC")
    number = np.arange(len(hours))
    number[8760:] -= 8760
    table = pd.DataFrame({"DE": 20000.0 + number, "AT": 6000.0}, index=hours)
    # One short gap, one long one and an error.
    table.loc["2019-06-01 03:00":"2019-06-01 04:00", "DE"] = np.nan
    table.loc["2019-06-01 06:00", "DE"] = 1.0
    table.loc["2019-06-01 03:00":"2019-06-01 09:00", "AT"] = np.nan
    return table.to_csv()


@pytest.fixture
def published(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """All datasets, as if they had been downloaded."""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    texts = {"demand": demand_file(), "power_plants": PLANTS, "costs": COSTS}
    for name, text in texts.items():
        for path in DATASETS[name].paths:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
    return tmp_path / "cache"
