# MNC Livestock Report

![Livestock predation from made-up events](resources/thumbnail.png)

*Livestock predation from made-up events. Every image in this repository is made from synthetic
data, not from Mara North Conservancy's events.*

Mobile boma movements, cattle counts, livestock predation and illegal grazing in Mara North
Conservancy, from the events recorded in EarthRanger: maps over the conservancy's grazing zones
and parcels, and daily counts, on one dashboard.

Documentation: **[wildlife-dynamics.github.io/mnc-livestock-report](https://wildlife-dynamics.github.io/mnc-livestock-report/)**
(User Guide and Troubleshooting).

## What it produces

| Widget | What it shows |
|---|---|
| **Mobile Boma Movements Map** | Each boma move as an orange point |
| **Mobile Boma Movements per Day** | Boma moves per day |
| **Cattle Counts** | Each cattle count: the cattle in the Zone 1 and Zone 2/3 mobile bomas and in Zone 4, and their total |
| **Livestock Predation Map** | Each attack, coloured by livestock species |
| **Livestock Predation per Day** | Attacks and livestock affected per day |
| **Livestock Predation Events** | One row per attack: date, livestock species, suspected predator, livestock affected |
| **Illegal Grazing Map** | Each illegal grazing report as a red point |
| **Illegal Grazing per Day** | Illegal grazing reports per day |

Every map shows the conservancy boundaries, the grazing zones and the parcels across the river on
satellite imagery with place names, and opens on Mara North. Dates are counted in the time zone
chosen on the form (Africa/Nairobi for Mara North). Events without a location count in the tables
and are left off the maps.

**Downloads.** Each table has a download button in its widget, and the dashboard's Files list
offers every table as a CSV and every map as a PNG:

| File | Contents |
|---|---|
| `mobile_boma_map.png` | Mobile Boma Movements Map |
| `mobile_boma_movements_per_day.csv` | `Date`, `Boma Movements` |
| `cattle_counts.csv` | `Date`, `Zone 1`, `Zone 2/3`, `Zone 4`, `Total` |
| `livestock_predation_map.png` | Livestock Predation Map |
| `livestock_predation_per_day.csv` | `Date`, `Predation Events`, `Livestock Affected` |
| `livestock_predation_events.csv` | `Date`, `Livestock Species`, `Suspected Predator`, `Livestock Affected` |
| `illegal_grazing_map.png` | Illegal Grazing Map |
| `illegal_grazing_per_day.csv` | `Date`, `Illegal Grazing Events` |

The results folder (`ECOSCOPE_WORKFLOWS_RESULTS`) also holds each map and table as HTML. An event
type with nothing recorded in the period leaves its widgets empty; the rest of the report still
runs.

![Illegal grazing from made-up events](resources/preview-illegal-grazing.png)

![Livestock predation tables from the mock test case](resources/preview-tables.png)

## Requirements

- An EarthRanger data source for Mara North Conservancy, with read access to these event types:
  `mobile_boma_rep`, `cattle_count`, `livestock_predation_rep` and `illegal_grazing_rep`.

The conservancy boundaries, grazing zones and parcels ship with the workflow, so nothing is
downloaded besides the events and the map tiles.

## Quick start

1. In Ecoscope, add this repository as a workflow template:
   `https://github.com/wildlife-dynamics/mnc-livestock-report.git`
2. Open **MNC Livestock Report** and fill in the form:

   | Card | Field | What to enter |
   |---|---|---|
   | Workflow Details | Workflow Name *(required)* | A name for this run, e.g. `Livestock report, October 2026` |
   | | Workflow Description | Optional notes |
   | Time Range | Since, Until *(required)* | The first and last day to report on |
   | | Timezone | Africa/Nairobi. Dates are counted in this time zone; left empty, in UTC |
   | Connect to EarthRanger | Data Source *(required)* | Your Mara North EarthRanger data source |

3. Click **Submit**.

The [User Guide](https://wildlife-dynamics.github.io/mnc-livestock-report/user-guide.html) has
each step in detail and explains every map and table.

## How the numbers are worked out

1. Load the Mara North conservancies, their grazing zones and the parcels across the river, which
   ship with `ecoscope-workflows-ext-mnc`.
2. Fetch the four event types in the time range, in every state (new, active, resolved),
   including events without a location. Form fields are named by their titles on the EarthRanger
   form and choices by their names (`process_events_details`).
3. **Mobile boma:** boma moves per day, each event counted once.
4. **Cattle counts:** one row per count. `Zone 1` and `Zone 2/3` are the cattle in that zone's
   mobile bomas, `Zone 4` the cattle in Zone 4; the form's "outside mobile boma" counts are not
   read. A zone left empty, or with text that isn't a number, stays blank, and so does that row's
   `Total`. A count sent twice shows twice.
5. **Livestock predation:** a species or predator left empty is *Unknown*, and so is a predator
   recorded as "Other (specify in comments)". Species are capitalised (`cattle` and `Cattle` are
   one species). "Total livestock affected" is typed by hand on the form: anything that isn't a
   number ("none", "O", empty) counts as 0. Colours go to the species in alphabetical order, with
   Unknown always grey.
6. **Illegal grazing:** reports per day, each event counted once.

## Development

The workflow package (`ecoscope-workflows-livestock-monitoring-workflow/`) is generated from
[`spec.yaml`](spec.yaml). After editing the spec, recompile and commit the result:

```bash
pixi run --manifest-path pixi.toml --locked bash -c "./dev/recompile.sh --update"
```

It runs on `ecoscope-platform` 2.52.0, `ecoscope-workflows-ext-custom` 0.4.2 (the whole numbers,
the colours and the PNG export) and `ecoscope-workflows-ext-mnc` 2.0.0 (the map layers and the
grazing zone legend). `pydeck` is listed in the spec only so that ext-custom's copy comes from
conda-forge.

### Test cases

[`test-cases.yaml`](test-cases.yaml) has three:

- **`mock`**: offline, no EarthRanger. It replays made-up boma moves, cattle counts, attacks and
  illegal grazing from `dev/mock-io/`, written by
  [`dev/fixtures/build_mock_fixtures.py`](dev/fixtures/build_mock_fixtures.py) (seeded; July to
  September 2026). It includes the awkward cases of the real forms: a count sent twice, an empty
  zone, "none" typed as a number, and events without a location.
- **`mock-utc`**: the same data with no time zone (UTC dates).
- **`mnc-live`**: the real events, through a data source named `mnc`. For checks on your own
  machine only.

CI runs the two mock cases on Linux, macOS and Windows.

```bash
bash dev/pytest-cli.sh livestock_monitoring --all --mock-only
# rebuild the made-up events
pixi run --manifest-path ecoscope-workflows-livestock-monitoring-workflow/pixi.toml \
    python dev/fixtures/build_mock_fixtures.py
```

The thumbnail (`resources/thumbnail.png`), the catalog preview images (`resources/preview-*.png`)
and the images in `docs/assets/` are drawn by
[`dev/thumbnail/make_thumbnail.py`](dev/thumbnail/make_thumbnail.py). The maps run the spec's own
steps on the made-up events, moved onto the Mara census blocks of the MEP-DEV test EarthRanger,
with four made-up grazing zones; no image shows Mara North's boundaries, zones, parcels or events.
The tables come from the `mock` case, so run that first:

```bash
bash dev/pytest-cli.sh livestock_monitoring --case mock --mock-only
pixi run --manifest-path ecoscope-workflows-livestock-monitoring-workflow/pixi.toml \
    python dev/thumbnail/make_thumbnail.py
```

## License

[BSD 3-Clause](LICENSE)
