"""Draw the catalog thumbnail and previews from made-up livestock events on MEP-DEV regions.

The mock test case maps the Mara North conservancies, grazing zones and parcels that ship with
ext-mnc, and those stay out of published images. So the images are drawn here instead:

- the regions are the eight 2005-2010 "Mara Census Blocks" of the MEP-DEV test EarthRanger
  (recorded by subject-occupancy-roi's ``dev/fixtures/record_mep_dev_regions.py`` into
  ``mara-census-blocks.parquet``);
- the four grazing zones are made up: the "Mara North" block cut into four strips from west to
  east;
- the events are the mock case's made-up events (``dev/mock-io``), moved to seeded spots inside
  the "Mara North" block.

The maps are drawn by the workflow's own steps, read from ``spec.yaml`` (unpacking, colours,
layers, base maps, map), so the images follow the spec's styling. There is no parcels layer: the
parcels are Mara North's own shapes. Writes:

- ``resources/thumbnail.png`` and ``docs/assets/predation-map.png``: the livestock predation map;
- ``resources/preview-illegal-grazing.png``: the illegal grazing map;
- ``resources/preview-tables.png`` and ``docs/assets/summary-tables.png``: two tables of the ``mock`` case, which has to have been run
  first (``bash dev/pytest-cli.sh livestock_monitoring --case mock --mock-only``).

From the repo root, after compiling:

    pixi run --manifest-path ecoscope-workflows-livestock-monitoring-workflow/pixi.toml \\
        python dev/thumbnail/make_thumbnail.py
"""

from __future__ import annotations

import importlib
import pkgutil
import re
import tempfile
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import yaml
from shapely.geometry import Point, box

SEED = 20261227
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
BLOCKS = HERE / "mara-census-blocks.parquet"
EVENTS = ROOT / "dev" / "mock-io" / "livestock-events.example-return.parquet"
MOCK_RESULTS = Path("/tmp/workflow-test-results") / "livestock_monitoring" / "mock"
BLOCK = "Mara North"
ZONES = ["Grazing Zone 1", "Grazing Zone 2", "Grazing Zone 3", "Grazing Zone 4"]
# Spots (lon, lat) inside the Mara North block where the made-up events gather.
SPOTS = [
    (35.080, -1.330),
    (35.130, -1.250),
    (35.190, -1.180),
    (35.110, -1.140),
    (35.220, -1.290),
]
MAX_PNG_BYTES = 1_000_000
REF = re.compile(r"^\$\{\{\s*workflow\.(\w+)\.return\s*\}\}$")


# --- made-up regions and events --------------------------------------------------------------


def made_up_zones(blocks: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """The census blocks as conservancies, plus the Mara North block cut into four zones."""
    area = blocks.loc[blocks["name"] == BLOCK].union_all()
    x0, y0, x1, y1 = area.bounds
    step = (x1 - x0) / len(ZONES)
    zones = [
        {
            "name": BLOCK,
            "grazing_zone": zone,
            "geometry": area.intersection(
                box(x0 + i * step, y0, x0 + (i + 1) * step, y1)
            ),
        }
        for i, zone in enumerate(ZONES)
    ]
    conservancies = blocks.assign(grazing_zone="Conservancy")[
        ["name", "grazing_zone", "geometry"]
    ]
    return gpd.GeoDataFrame(
        pd.concat([conservancies, gpd.GeoDataFrame(zones, crs=blocks.crs)]),
        crs=blocks.crs,
    )


def made_up_events(area) -> gpd.GeoDataFrame:
    """The mock events, moved to spots inside ``area``, with their date in Nairobi time."""
    rng = np.random.default_rng(SEED)
    events = gpd.read_parquet(EVENTS)
    points = []
    while len(points) < len(events):
        spot = np.array(SPOTS[int(rng.integers(0, len(SPOTS)))])
        p = Point(spot + rng.normal(0, 0.018, size=2))
        if area.contains(p):
            points.append(p)
    events = events.set_geometry(gpd.GeoSeries(points, crs=4326, index=events.index))
    events["time"] = pd.to_datetime(events["time"], utc=True).dt.tz_convert(
        "Africa/Nairobi"
    )
    events["time_date"] = events["time"].dt.date
    return events


# --- the workflow's own steps ----------------------------------------------------------------


def _task_index() -> dict:
    index: dict = {}
    for package in (
        "ecoscope.platform.tasks",
        "ecoscope_workflows_ext_custom.tasks",
        "ecoscope_workflows_ext_mnc.tasks",
    ):
        root = importlib.import_module(package)
        for info in pkgutil.walk_packages(root.__path__, package + "."):
            try:
                module = importlib.import_module(info.name)
            except Exception:
                continue
            for name, value in vars(module).items():
                if callable(value) and getattr(value, "__module__", "").startswith(
                    package
                ):
                    index.setdefault(name, value)
    return index


class Steps:
    def __init__(self) -> None:
        from wt_task import task

        spec = yaml.safe_load((ROOT / "spec.yaml").read_text())
        self.steps = {s["id"]: s for s in spec["workflow"] if "id" in s}
        self.tasks = _task_index()
        self.task = task
        self.results: dict = {}

    def _func(self, name: str):
        if "." in name:
            module, _, attr = name.rpartition(".")
            return getattr(importlib.import_module(module), attr)
        return self.tasks[name]

    def _resolve(self, value):
        if isinstance(value, str) and (m := REF.match(value)):
            return self.results[m.group(1)]
        if isinstance(value, list):
            return [self._resolve(v) for v in value]
        if isinstance(value, dict):
            return {k: self._resolve(v) for k, v in value.items()}
        return value

    def run(self, step_id: str, **override):
        step = self.steps[step_id]
        partial = {
            k: v for k, v in (step.get("partial") or {}).items() if k not in override
        }
        kwargs = {k: self._resolve(v) for k, v in partial.items()} | override
        out = self.task(self._func(step["task"])).validate().call(**kwargs)
        self.results[step_id] = out
        return out

    def chain(self, *step_ids: str, static=None) -> str:
        for step_id in step_ids:
            if step_id.startswith("combine_"):
                self.run(step_id, static_layers=static)
            else:
                self.run(step_id)
        return self.results[step_ids[-1]]


# --- screenshots -----------------------------------------------------------------------------


def shrink(path: Path) -> None:
    """Keep a large map picture at 2560 x 1440 but on 256 colours: about a quarter of the bytes.

    Satellite imagery makes a full-colour PNG 3-4 MB. Small pictures (tables) are left as they are.
    """
    from PIL import Image

    if path.stat().st_size <= MAX_PNG_BYTES:
        return
    with Image.open(path) as src:
        im = src.convert("RGB")
    im.quantize(colors=256, method=Image.Quantize.FASTOCTREE).save(path, optimize=True)


def screenshot(
    html: str, out: Path, width: int = 1600, height: int = 900, wait_ms: int = 20000
) -> None:
    """2560 x 1440 at a scale of 1.6; a page at 1280 x 720 leaves an unloaded strip of tiles."""
    from playwright.sync_api import sync_playwright

    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        page_path = Path(tmp) / "page.html"
        page_path.write_text(html)
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(
                viewport={"width": width, "height": height}, device_scale_factor=1.6
            )
            page.goto(page_path.as_uri())
            page.wait_for_timeout(wait_ms)
            page.screenshot(path=str(out))
            browser.close()
    shrink(out)
    print(f"wrote {out.relative_to(ROOT)}")


def tables_page() -> str:
    """Two of the mock case's tables side by side, ten rows each."""
    parts = []
    for name, title in [
        ("livestock_predation_events", "Livestock Predation Events"),
        # Not the cattle counts: the mock case's duplicate day and blank total are there to test
        # the workflow, and look like faults in a preview.
        ("livestock_predation_per_day", "Livestock Predation per Day"),
    ]:
        df = pd.read_csv(MOCK_RESULTS / f"{name}.csv", dtype=str).head(10)
        parts.append(
            f"<section><h2>{title}</h2>{df.to_html(index=False, border=0, na_rep='')}</section>"
        )
    style = """
      body { font: 15px/1.4 -apple-system, 'Segoe UI', Roboto, sans-serif; color: #1f2933;
             background: #f4f6f3; margin: 0; padding: 40px; display: flex; gap: 40px; }
      section { background: #fff; border-radius: 8px; padding: 20px 24px; flex: 1;
                box-shadow: 0 1px 3px rgba(0,0,0,.08); }
      h2 { font-size: 18px; margin: 0 0 12px; }
      table { border-collapse: collapse; width: 100%; }
      th { text-align: left; font-weight: 600; border-bottom: 2px solid #d9dee3; padding: 8px 10px; }
      td { border-bottom: 1px solid #eceff1; padding: 7px 10px; font-variant-numeric: tabular-nums; }
    """
    return f"<html><head><meta charset='utf-8'><style>{style}</style></head><body>{''.join(parts)}</body></html>"


def main() -> None:
    blocks = gpd.read_parquet(BLOCKS)
    block = blocks[blocks["name"] == BLOCK]
    events = made_up_events(block.union_all())
    print(
        f"{len(events)} made-up events: {events['event_type'].value_counts().to_dict()}"
    )

    steps = Steps()
    steps.run("configure_base_maps")
    steps.results["name_conservancy_boundary"] = blocks.rename(
        columns={"name": "Conservancy"}
    )
    boundary = steps.run("create_conservancy_layer")
    steps.results["fix_conservancies"] = made_up_zones(blocks)
    zones = steps.chain(
        "filter_grazing_zones",
        "color_grazing_zones",
        "grazing_zone_legend_values",
        "name_grazing_zones",
        "create_grazing_zones_layer",
    )
    static = [zones, boundary]
    steps.results["filter_mara_north"] = block
    steps.run("zoom_to_envelope", expansion_factor=1.15)
    view = steps.run("gdf_image_extent")
    # The view suits a half-width dashboard widget; a full-size picture is one level closer.
    steps.results["gdf_image_extent"] = view.model_copy(update={"zoom": view.zoom + 1})
    steps.results["extract_event_date"] = events

    predation = steps.chain(
        "filter_livestock_predation",
        "normalize_livestock_preds",
        "drop_predation_prefix",
        "map_livestock_predation",
        "predation_unknowns",
        "predation_other_predators",
        "predation_affected_int",
        "predation_clean",
        "sort_livestock_species",
        "apply_livestock_colormap",
        "drop_null_livestock",
        "generate_livestock_layers",
        "combine_livestock",
        "draw_livestock_map",
        static=static,
    )
    screenshot(predation, ROOT / "resources" / "thumbnail.png")
    screenshot(predation, ROOT / "docs" / "assets" / "predation-map.png")

    grazing = steps.chain(
        "filter_illegal_grazing",
        "normalize_illegal_grazing",
        "drop_illegal_prefix",
        "map_illegal_grazing",
        "drop_null_grazing",
        "generate_illegal_layers",
        "combine_illegal",
        "draw_illegal_grazing",
        static=static,
    )
    screenshot(grazing, ROOT / "resources" / "preview-illegal-grazing.png")

    if (MOCK_RESULTS / "livestock_predation_events.csv").exists():
        tables = tables_page()
        for out in (
            ROOT / "resources" / "preview-tables.png",
            ROOT / "docs" / "assets" / "summary-tables.png",
        ):
            screenshot(tables, out, height=520, wait_ms=500)
    else:
        print(
            f"no mock results in {MOCK_RESULTS}: run the mock case first for the table image"
        )


if __name__ == "__main__":
    main()
