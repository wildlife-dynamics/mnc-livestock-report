"""Build the synthetic livestock events that mock-IO test runs use.

With ``mock_io: true``, ``dev/pytest-cli.sh`` serves the parquet file written here in place of both
EarthRanger steps, ``get_events`` and ``process_events_details``, so a run never calls EarthRanger.
The events are written as ``process_events_details`` returns them: ``event_details`` keyed by the
field titles on the EarthRanger forms and choice fields as their names, the way Mara North's forms
send them (checked in December 2026). Numbers typed into text fields stay text, as on the forms.

Everything in it is made up (seeded, so a rebuild writes the same data), from 1 July to
30 September 2026 in Nairobi time. Locations fall in Mara North's grazing zones; the map layers
themselves ship with ext-mnc.

- ``mobile_boma_rep``: ten boma moves in Zones 1 and 2&3.
- ``cattle_count``: a count every two weeks or so. One is sent twice on the same day with the same
  numbers, one has Zone 4 left empty (so its total is blank), and one has no location, as happens
  on the real forms.
- ``livestock_predation_rep``: about forty attacks, mostly cattle and mostly lions and hyenas.
  "Total livestock affected" is typed in by hand: a few say "O" or "none", which the workflow
  counts as 0. One has no species and two have no location.
- ``illegal_grazing_rep``: about two a day from August, with made-up landowner names.

The thumbnail, the preview images and the screenshots in ``docs/assets`` are drawn over a MEP-DEV
feature group, not the Mara North layers. The test cases in ``test-cases.yaml`` cover these dates;
change both together.

From the repo root, after compiling:

    pixi run --manifest-path ecoscope-workflows-livestock-monitoring-workflow/pixi.toml \\
        python dev/fixtures/build_mock_fixtures.py
"""

from __future__ import annotations

import uuid
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

SEED = 20260702
MOCK_IO = Path(__file__).resolve().parent.parent / "mock-io"
EVENTS = MOCK_IO / "livestock-events.example-return.parquet"

TZ = "Africa/Nairobi"
FIRST_DAY = pd.Timestamp("2026-07-01")
LAST_DAY = pd.Timestamp("2026-09-30")

# Rough extents (lon/lat) of Mara North's grazing zones.
ZONES = {
    "Zone 1": (35.05, -1.25, 35.12, -1.16),
    "Zone 2&3": (35.09, -1.29, 35.22, -1.20),
    "settlements herd": (35.12, -1.18, 35.16, -1.14),
}
SPECIES = {"Cattle": 14, "Sheep": 2, "Goat": 1}
PREDATORS = {"Lion": 8, "Hyena": 4, "Leopard": 1, "Other (specify in comments)": 1}
AFFECTED = {"1": 16, "2": 5, "3": 2, "4": 1, "O": 1, "none": 1}
ACTIONS = {"Fine": 13, "Other (specify in comments)": 6, "warning": 1}
BOMA_REASONS = {"Block regeneration": 3, "Access to waterpoint": 1, "Muddy boma": 1}
LANDOWNERS = [f"Landowner {chr(65 + i)}" for i in range(26)]


def _pick(rng: np.random.Generator, weights: dict[str, int]) -> str:
    names = list(weights)
    p = np.array(list(weights.values()), dtype=float)
    return str(rng.choice(names, p=p / p.sum()))


def _point(rng: np.random.Generator, zone: str) -> tuple[float, float]:
    x0, y0, x1, y1 = ZONES[zone]
    return float(rng.uniform(x0, x1)), float(rng.uniform(y0, y1))


def _event(rng, event_type, local_time, details, where):
    when = pd.Timestamp(local_time).tz_localize(TZ).tz_convert("UTC")
    return {
        "id": str(uuid.UUID(int=int(rng.integers(0, 2**63)))),
        "time": when,
        "event_type": event_type,
        "event_category": "livestock",
        "reported_by": {"name": "Grazing Team"},
        "serial_number": 0,
        "created_at": when + pd.Timedelta(int(rng.integers(1, 90)), unit="min"),
        "event_details": details,
        "patrols": [],
        "lon": where[0] if where else None,
        "lat": where[1] if where else None,
    }


def _daytime(rng: np.random.Generator, day: pd.Timestamp) -> pd.Timestamp:
    return day + pd.Timedelta(int(rng.integers(8 * 60, 17 * 60)), unit="min")


def _bomas(rng: np.random.Generator) -> list[dict]:
    rows = []
    days = pd.date_range(FIRST_DAY, LAST_DAY, periods=10).normalize()
    for i, day in enumerate(days):
        zone = "Zone 1" if i % 2 else "Zone 2&3"
        details = {
            "Mobile Boma Zone": zone,
            "Reason for relocation": _pick(rng, BOMA_REASONS),
            "Nature of the Site": "Degraded" if i == 6 else "Not degraded",
            "Electric Boma Status": "Well set up and working",
        }
        if i % 3 == 0:
            details["Date of Relocation"] = day.date().isoformat()
        rows.append(
            _event(
                rng, "mobile_boma_rep", _daytime(rng, day), details, _point(rng, zone)
            )
        )
    return rows


def _cattle(rng: np.random.Generator) -> list[dict]:
    rows = []
    for i, day in enumerate(pd.date_range(FIRST_DAY, LAST_DAY, freq="14D")):
        details = {
            "# cattle in Zone 1 mobile boma": str(int(rng.integers(7000, 12000))),
            "# cattle in Zone 2/3 mobile boma": str(int(rng.integers(6500, 12500))),
            "# cattle in Zone 4": str(int(rng.choice([0, 0, 2200, 2400, 2800]))),
            "# cattle in Zone 1 outside mobile boma": "0",
            "# cattle in Zone 2/3 outside mobile boma": "0",
        }
        if i == 3:
            del details["# cattle in Zone 4"]
        where = None if i == 5 else _point(rng, "Zone 1")
        rows.append(_event(rng, "cattle_count", _daytime(rng, day), details, where))
    # The same count sent twice, an hour apart.
    again = dict(rows[2])
    again["id"] = str(uuid.UUID(int=int(rng.integers(0, 2**63))))
    again["time"] = rows[2]["time"] + pd.Timedelta(hours=1)
    again["created_at"] = again["time"] + pd.Timedelta(minutes=5)
    rows.append(again)
    return rows


def _predation(rng: np.random.Generator) -> list[dict]:
    rows = []
    for i in range(40):
        day = FIRST_DAY + pd.Timedelta(days=int(rng.integers(0, 92)))
        # Attacks mostly at night or at dusk.
        when = day + pd.Timedelta(
            int(rng.choice([1, 3, 4, 5, 18, 19, 20, 22])) * 60
            + int(rng.integers(0, 60)),
            unit="min",
        )
        details = {
            "Livestock Species": _pick(rng, SPECIES),
            "Suspected Predator": _pick(rng, PREDATORS),
            "Total livestock affected": _pick(rng, AFFECTED),
            "Livestock killed: adult female": int(rng.choice([0, 0, 1, 1, 2])),
            "Livestock killed: juvenile": int(rng.choice([0, 0, 1])),
            "Boma Context": str(rng.choice(["Inside", "Outside"])),
            "Supervised?": "Herder",
        }
        if i == 7:
            del details["Livestock Species"]
        where = None if i in (11, 29) else _point(rng, str(rng.choice(list(ZONES))))
        rows.append(_event(rng, "livestock_predation_rep", when, details, where))
    return rows


def _grazing(rng: np.random.Generator) -> list[dict]:
    rows = []
    for day in pd.date_range(pd.Timestamp("2026-08-01"), LAST_DAY, freq="D"):
        for _ in range(rng.poisson(2)):
            zone = str(rng.choice(list(ZONES), p=[0.3, 0.4, 0.3]))
            details = {
                "Herd Zone": zone,
                "Landowner name": str(rng.choice(LANDOWNERS)),
                "action taken": _pick(rng, ACTIONS),
            }
            rows.append(
                _event(
                    rng,
                    "illegal_grazing_rep",
                    _daytime(rng, day),
                    details,
                    _point(rng, zone),
                )
            )
    return rows


def main() -> None:
    rng = np.random.default_rng(SEED)
    rows = _bomas(rng) + _cattle(rng) + _predation(rng) + _grazing(rng)
    frame = pd.DataFrame(rows).sort_values("time", ignore_index=True)
    located = frame["lon"].notna()
    geometry = gpd.GeoSeries([None] * len(frame), crs="EPSG:4326")
    geometry[located] = gpd.points_from_xy(
        frame.loc[located, "lon"], frame.loc[located, "lat"]
    )
    events = gpd.GeoDataFrame(
        frame.drop(columns=["lon", "lat"]), geometry=geometry, crs="EPSG:4326"
    )
    MOCK_IO.mkdir(parents=True, exist_ok=True)
    events.to_parquet(EVENTS)

    counts = events.groupby("event_type").size().to_dict()
    print(
        f"Wrote {len(events)} events {counts}, {int((~located).sum())} without a location, "
        f"to {EVENTS} ({EVENTS.stat().st_size / 1e3:.0f} kB)"
    )


if __name__ == "__main__":
    main()
