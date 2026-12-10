"""Compose an expansion's sprite sheet: an overview of all its rendered
cards, fitted to the grid — over the expansion's background (dimmed
so the grid reads against it).

The sheet composites the finished first frames
(``output/<set>/<sprite>.png``, the bundle's ``Sprite`` names
under the set folder ``generate`` writes) into a grid: the
expansion's logo at the top, one row per character (a label column
with the card's number and name) and one column per presentation
(the bundle's ``Rarities``, in its order; a column only when the
roster carries it). The animated cards (an ``.mp4`` next to their
first frame) are marked with a white ▶ in a black circle, and the
cards' copyright line sits at the bottom left.

The roster — every card's number, name and sprite — comes straight
from the expansion's bundle (``output/<set>.json``, what
``generate`` writes), so the sheet is composed after ``generate``;
a missing first frame renders as a named placeholder instead of
failing the whole sheet.

The grid is windowed into images of at most :data:`SHEET_ROWS` rows
each — ``<set>_{n}.png``, 1-based (``draft/<set>_{n}.png`` for
``--draft``, which reads the first frames from ``draft/<set>/``
instead) — each self-contained (its own header and copyright) and
carrying the same geometry: the label column is sized from the full
roster's labels, so the images are equally wide and the grid keeps
its column positions across them.

Besides the pages, the run writes the summary grid — ``<set>.png``,
:data:`SHEET_TARGET`: every first frame tiled across the whole canvas
in a randomized order (a deterministic shuffle seeded by the
expansion's name, so the same roster always lays out the same way),
each card's corners rounded, the tiling's
empty cells past the last card split between the first and the last row
(both centered, so they carry the same empty space), and the
expansion's logo at the sheet's center — no labels, no footer.

Like the finished cards, every sheet image embeds the SHA-256 of its
inputs under the source-hash key, and an image whose stored hash
matches the current inputs is skipped instead of re-composed. The
rows' first frames are decoded and resized in parallel threads; the
canvas is assembled on the main thread. ``--force`` skips the
up-to-date check.
"""

from __future__ import annotations

import argparse
import colorsys
import hashlib
import itertools
import json
import os
import random
import re
import sys
import tomllib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

from nikke_reborn.config import (
    CARD_REFERENCE_WIDTH,
    CARD_VIEWPORT,
    CARDS_DIR,
    DRAFT_DIR,
    FONT,
    IMAGES_DIR,
    MAX_STAGE_THREADS,
    OUTPUT_DIR,
    REPO_ROOT,
    SOURCE_HASH_KEY,
)
from nikke_reborn.error import GenerationError
from nikke_reborn.file import _save_atomic, hash_term

#: The expansion's backgrounds (``assets/images/backgrounds/<key>.png``)
#: and logos (``assets/images/logos/<name>.png``).
BACKGROUNDS_DIR = IMAGES_DIR / "backgrounds"
LOGOS_DIR = IMAGES_DIR / "logos"

# --- the finished sheet's geometry ----------------------------------------
#: The sheet's margin around the header and the grid (on every side); the
#: sheet is fitted to its content on both axes.
MARGIN = 48
#: The header's logo is scaled to fit a box of 60% of the sheet's width by
#: LOGO_MAX_HEIGHT, aspect preserved (the height cap is in pixels, since
#: the sheet's height is derived from its content).
HEADER_LOGO_FRACTION_W = 0.6
LOGO_MAX_HEIGHT = 324
#: The padding above the logo inside the header band.
HEADER_PADDING = 48
#: The gap between the logo's bottom and the grid: more air than the
#: sheet's margin, so the header reads as its own band.
HEADER_GRID_GAP = 96
#: The label column's inset from the longest label's ink (left and right).
LABEL_PAD = 16
#: The label column's cap, as a fraction of the grid's card width
#: (capping against the sheet's width would be circular): the label
#: font shrinks until the longest prefix fits it.
LABEL_MAX_FRACTION = 0.30
#: The label font's weight (Oswald's variable axis).
LABEL_WEIGHT = 500
#: The label font sizes tried, largest first: the first whose longest
#: prefix fits the label column's cap is used.
LABEL_FONT_SIZES = (48, 44, 40, 36, 32, 28, 24, 20, 18, 16, 14, 12)
#: The height of every grid row (px): the cell's width is derived from
#: it, by the card's aspect.
ROW_HEIGHT = 160
#: The rows per sheet image (the last one shorter): the grid is
#: windowed into ``<set>_{n}.png`` (1-based) images, each self-
#: contained (its own header and copyright) and equally wide (the
#: label column is sized from the full roster's labels).
SHEET_ROWS = 20
#: The summary grid's canvas (px): every first frame tiled
#: across it, in a randomized order, the dimmed background
#: showing between the cards.
SHEET_TARGET = (3840, 2160)
#: The spacing between the summary grid's cards (px): each card is
#: inset by half of it on every side, so adjacent cards are this far
#: apart — the dimmed background shows through the gaps.
SUMMARY_CELL_GAP = 12
#: The summary grid's cards' corner rounding: the radius is this
#: fraction of the card's smaller side, so the rounding scales with
#: the cards (the dimmed background shows through the corners).
SUMMARY_CORNER_RADIUS_FRACTION = 0.05
#: The summary grid's logo's height, as a fraction of the sheet's:
#: the logo is composited over the grid, at the sheet's center, with
#: the pack's and box's fronts' treatment (see :func:`_draw_logo`).
SUMMARY_LOGO_FRACTION = 1 / 5
#: The summary grid's logo's drop shadow — a darkened, blurred copy of
#: the mark, offset down-right, behind it: its blur radius and offset
#: (sheet-height fractions) and its peak opacity.
SUMMARY_LOGO_SHADOW_RADIUS = 0.01
SUMMARY_LOGO_SHADOW_OFFSET = 0.005
SUMMARY_LOGO_SHADOW_ALPHA = 0.9
#: The gutter between the label column and the grid.
LABEL_GAP = 32
#: The gutter between the grid's cells.
CELL_GAP = 8
#: The fraction of the background kept through the dim (the rest
#: fading toward the dim's target — the background's own dominant
#: color; see :data:`DOMINANT_TARGET_FRACTION`) so the grid and the
#: labels read against it.
BACKGROUND_DIM = 0.5
#: The dim's target's brightness, as a fraction of the dominant
#: color's own: the fade settles into the scene's own color instead
#: of black — black muddies the dimmed colors toward brown and gray.
DOMINANT_TARGET_FRACTION = 1.0
#: The downsample's width (the height follows the aspect) and the
#: palette size the dominant color is computed from: the downsample
#: keeps the quantize cheap on the sheet's canvases, the small
#: palette keeps the winning cluster the scene's dominant tone rather
#: than a detail.
DOMINANT_SAMPLE_WIDTH = 160
DOMINANT_PALETTE_SIZE = 12
#: The row-label color.
LABEL_COLOR = (235, 238, 245)
#: The labels' black trail's offset, as a fraction of the label font's
#: size: each label draws a black copy offset down-right behind it —
#: the header logo's tight trail (:data:`LOGO_TRAIL`) at label scale.
LABEL_TRAIL_FRACTION = 0.08
#: The column-label font sizes tried, largest first: the first whose
#: longest label fits the cell's width is used.
COLUMN_LABEL_SIZES = (24, 22, 20, 18, 16, 14, 12, 10)
#: The column-labels' weight (Oswald's variable axis).
COLUMN_LABEL_WEIGHT = 700
#: The gap between the column-label row and the grid's first row.
COLUMN_LABEL_GAP = 16
#: The marker's height (px): the ▶ symbol, a filled white triangle.
ANIMATED_MARKER_SIZE = 13
#: The black circle's clearance around the glyph (px, on each side).
ANIMATED_MARKER_PAD = 4
#: The black circle's alpha: a bit translucent, so the card's art shows
#: through softly.
ANIMATED_MARKER_CIRCLE_ALPHA = 180
#: The legend's text (beside the ▶ badge, in the sheet's top-right
#: corner).
LEGEND_TEXT = "= Animated"
#: The legend's font size (px, Oswald).
LEGEND_FONT_SIZE = 20
#: The gap between the legend's badge and its text (px).
LEGEND_GAP = 10
#: The copyright line's size relative to the cards' width-proportional
#: size (a bit smaller on the sheet).
COPYRIGHT_FRACTION = 0.75
#: The text drawn in a cell whose card is missing: a missing first frame
#: renders as a black placeholder box with this text, instead of failing
#: the whole sheet.
MISSING_TEXT = "MISSING!"
#: The font sizes tried for the missing placeholder, largest first: the first
#: whose text fits the cell's width is used.
MISSING_FONT_SIZES = (28, 24, 20, 18, 16, 14, 12, 10)


_Part = tuple[Path, int, int, tuple[int, int] | None, bool]


def run() -> None:
    """Compose the selected expansion's sprite sheet (the ``spritesheet``
    command)."""
    args = _parse_args()
    try:
        parts = _build(args.expansion, args.draft, args.force)
    except GenerationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(1)
    for out_path, rows, columns, size, skipped in parts:
        if skipped:
            print(
                f"{out_path.relative_to(REPO_ROOT)}: up to date; "
                f"skipping (use --force to rebuild)"
            )
        else:
            print(
                f"Done. Wrote {out_path.relative_to(REPO_ROOT)} "
                f"({size[0]}x{size[1]}, {rows} row(s) x {columns} column(s))"
            )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Compose an expansion's sprite sheet from its bundle "
            "(output/<set>.json) and its rendered first frames "
            "(output/<set>/): the summary grid "
            "(every first frame tiled across one "
            f"{SHEET_TARGET[0]}x{SHEET_TARGET[1]} image) and the grid's "
            "pages (the expansion's logo on top, one row per character, "
            f"one column per presentation, windowed into {SHEET_ROWS}-row "
            "images)"
        )
    )
    parser.add_argument(
        "expansion",
        help=(
            "the expansion's name (its bundle at output/<set>.json, its "
            "first frames at output/<set>/)"
        ),
    )
    parser.add_argument(
        "--draft",
        action="store_true",
        help=(
            "read the first frames from draft/<set>/ and write the sheets "
            "to draft/<set>.png and draft/<set>_{n}.png"
        ),
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="rebuild the sheet images even when the ones on disk are up to date",
    )
    return parser.parse_args()


def _build(name: str, draft: bool, force: bool) -> list[_Part]:
    """Compose the expansion *name*'s sheet images: the summary grid
    (``<name>.png``, every first frame tiled across
    :data:`SHEET_TARGET`) and its pages (``<name>_{n}.png`` in the
    output root — ``draft/`` for ``--draft`` — one per
    :data:`SHEET_ROWS` rows of the grid, 1-based).

    Returns one entry per image: its path, its grid's row and column
    counts, its canvas size (None when the image was skipped) and
    whether it was skipped (up to date)."""
    bundle_path = OUTPUT_DIR / f"{name}.json"
    if not bundle_path.is_file():
        available = (
            ", ".join(sorted(path.stem for path in OUTPUT_DIR.glob("*.json"))) or "none"
        )
        raise GenerationError(
            f"no bundle for expansion {name!r}: "
            f"{bundle_path.relative_to(REPO_ROOT)} is not a file "
            f"(the available bundles: {available}); run 'generate' first"
        )
    bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    expansions = bundle.get("CardExpansions") or []
    if not expansions:
        raise GenerationError(
            f"{bundle_path.name}: the bundle carries no card expansion"
        )
    cards = expansions[0].get("Cards") or []
    if not cards:
        raise GenerationError(f"{bundle_path.name}: the bundle carries no cards")
    grid = _card_grid(cards, expansions[0].get("Rarities") or [])
    if not grid.rows:
        raise GenerationError(f"{name}: the expansion's roster is empty")
    # Every presentation's first frame (the still card's PNG or the
    # video card's PNG sidecar) at the pipeline's own output path:
    # the expansion's set folder under the output root (where
    # ``generate`` writes), or ``draft/<set>/`` for ``--draft``.
    frame_dir = DRAFT_DIR / name if draft else OUTPUT_DIR / f"{name}"
    paths = {key: frame_dir / f"{sprite}.png" for key, sprite in grid.cells.items()}
    # A cell whose first frame is not on disk renders as a placeholder
    # (below) instead of failing the whole sheet.
    missing = {key for key, path in paths.items() if not path.is_file()}
    if missing:
        shown = ", ".join(
            str(paths[key].relative_to(REPO_ROOT)) for key in sorted(missing)[:10]
        )
        more = f" (+{len(missing) - 10} more)" if len(missing) > 10 else ""
        print(
            f"warning: {len(missing)} rendered card(s) missing for "
            f"{name} (run 'generate' first); rendering them as a "
            f"'{MISSING_TEXT}' placeholder: {shown}{more}",
            file=sys.stderr,
        )
    toml = _expansion_toml(name)
    background, background_path = _expansion_background(name, toml)
    logo, logo_path, scale = _expansion_logo(name, toml)
    aspect = _card_aspect()
    # The label column is sized from the full roster's labels, so every
    # image carries the same geometry (the same width, the same font)
    # and the grid keeps its positions across the images.
    labels = _row_labels(grid.rows, grid.names)
    cell_w = round(ROW_HEIGHT * aspect)
    font, label_w = _label_font(
        labels, len(grid.columns) * cell_w + (len(grid.columns) - 1) * CELL_GAP
    )
    base = DRAFT_DIR if draft else OUTPUT_DIR
    parts: list[_Part] = []
    # The summary grid: the first frames tiled across SHEET_TARGET
    # in a randomized order, the cards flowing around the logo's
    # keep-out at the sheet's center — no labels or footer.
    ordered = _ordered_cells(grid)
    logo_box = _summary_logo_box(
        SHEET_TARGET[0],
        SHEET_TARGET[1],
        logo.width / logo.height,
        SUMMARY_LOGO_FRACTION,
    )
    keep_out = _summary_keep_out(SHEET_TARGET[1])
    summary_rows, summary_cols = _summary_dimensions(len(ordered), logo_box, keep_out)
    summary_path = base / f"{name}.png"
    summary_hash = _summary_source_hash(
        bundle_path.read_bytes(), logo_path, scale, background_path, ordered, paths
    )
    if not force and _stored_hash(summary_path) == summary_hash:
        parts.append((summary_path, summary_rows, summary_cols, None, True))
    else:
        # The cards' display order: a deterministic shuffle of the roster's
        # order (seeded by the expansion's name), so the same roster lays out
        # the same way on every rebuild — the sheet's byte protocol.
        display = _shuffled_cells(ordered, name)
        size = _summary_grid(
            display,
            paths,
            missing,
            background,
            logo,
            scale,
            summary_path,
            summary_hash,
            summary_rows,
            summary_cols,
            logo_box,
            keep_out,
        )
        parts.append((summary_path, summary_rows, summary_cols, size, False))
    rows = grid.rows
    columns = grid.columns
    for n, start in enumerate(range(0, len(rows), SHEET_ROWS), 1):
        part_rows = rows[start : start + SHEET_ROWS]
        part_paths = {key: paths[key] for key in grid.cells if key[0] in part_rows}
        out_path = base / f"{name}_{n}.png"
        source_hash = _source_hash(
            bundle_path.read_bytes(), logo_path, scale, background_path, part_paths
        )
        if not force and _stored_hash(out_path) == source_hash:
            parts.append((out_path, len(part_rows), len(columns), None, True))
            continue
        size = _compose(
            part_rows,
            columns,
            part_paths,
            logo,
            scale,
            background,
            out_path,
            source_hash,
            missing & part_paths.keys(),
            aspect,
            labels[start : start + SHEET_ROWS],
            font,
            label_w,
        )
        parts.append((out_path, len(part_rows), len(columns), size, False))
    return parts


# --- the bundle and the grid ------------------------------------------------


@dataclass(frozen=True)
class Grid:
    """The sheet's grid from the bundle's cards (see :func:`_card_grid`):
    its rows (the cards' numbers, in the roster's order), its columns
    (every rarity the roster carries, in the bundle's ``Rarities``
    order), its cells (the row/rarity pairs the roster actually has,
    with the bundle's ``Sprite`` name of the card) and the rows' names
    (the bundle's ``Name``)."""

    rows: list[str]
    columns: list[str]
    cells: dict[tuple[str, str], str]
    names: dict[str, str]


def _card_grid(cards: list[dict], rarities: list[str]) -> Grid:
    """The sheet's grid from the bundle's cards: one row per character
    (the card's number — the ``Sprite``'s zero-padded prefix — in the
    roster's order) and one column per rarity the roster carries (the
    bundle's ``Rarities``, in its order), the cells the row/rarity pairs
    the roster actually has. The bundle's cards mirror the pipeline's
    eligibility exactly, so a sheet composed after ``generate`` never
    asks for a card the pipeline does not render."""
    rows: list[str] = []
    row_seen: set[str] = set()
    present: set[str] = set()
    cells: dict[tuple[str, str], str] = {}
    names: dict[str, str] = {}
    for card in cards:
        sprite = card["Sprite"]
        row = sprite.split("_", 1)[0]
        if row not in row_seen:
            row_seen.add(row)
            rows.append(row)
            names[row] = card["Name"]
        rarity = card["Rarity"]
        cells[(row, rarity)] = sprite
        present.add(rarity)
    columns = [rarity for rarity in rarities if rarity in present]
    return Grid(rows=rows, columns=columns, cells=cells, names=names)


def _ordered_cells(grid: Grid) -> list[tuple[str, str]]:
    """The grid's cells as a flat sequence in the roster's order (each
    character's presentations in the expansion's rarity order) — the
    canonical order the summary's source hash is taken over."""
    return [
        (row, column)
        for row in grid.rows
        for column in grid.columns
        if (row, column) in grid.cells
    ]


def _shuffled_cells(cells: list[tuple[str, str]], seed: str) -> list[tuple[str, str]]:
    """A deterministic shuffle of *cells*, seeded by *seed* (the expansion's
    name): the summary grid's display order. Seeded (not fresh randomness) so
    the same roster lays out identically on every rebuild — a fresh seed would
    re-shuffle the sheet and break its byte-for-byte determinism. A string seed
    is hashed with SHA-512 by ``random.Random``, so it is stable across runs
    and platforms (unlike the built-in ``hash``)."""
    rng = random.Random(seed)
    out = list(cells)
    rng.shuffle(out)
    return out


def _card_aspect() -> float:
    """The cards' width/height ratio: the pipeline's card viewport
    (every half-body card in a set shares it — the goddess presentation
    renders the card's full body on the square viewport, and its cells
    read at the same ratio). Not read from the rendered PNGs: a first
    frame might be missing."""
    return CARD_VIEWPORT[0] / CARD_VIEWPORT[1]


def _expansion_toml(name: str) -> dict:
    """The expansion's file (``cards/<set>.toml``) parsed: the sheet
    reads its ``background`` and ``logo`` from it (the bundle carries
    neither — the roster and the tuning only)."""
    path = CARDS_DIR / f"{name}.toml"
    if not path.is_file():
        raise GenerationError(
            f"no expansion file for {name!r}: "
            f"{path.relative_to(REPO_ROOT)} is not a file"
        )
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise GenerationError(
            f"cannot read {path.relative_to(REPO_ROOT)}: {exc}"
        ) from exc


def _expansion_background(name: str, toml: dict) -> tuple[Image.Image, Path]:
    """The expansion's background (RGBA) and its file: its
    ``background`` (a key of ``assets/images/backgrounds/`` — the same
    one its items' materials use)."""
    key = toml.get("background")

    if isinstance(key, dict):
        key = key.get("id")

    if not isinstance(key, str):
        raise GenerationError(
            f"{name}: the expansion's 'background' must name a background "
            f"({BACKGROUNDS_DIR.relative_to(REPO_ROOT)}/<key>.png)"
        )
    path = BACKGROUNDS_DIR / f"{key}.png"
    if not path.is_file():
        raise GenerationError(
            f"{name}: background not found: {path.relative_to(REPO_ROOT)}"
        )
    return Image.open(path).convert("RGBA"), path


def _expansion_logo(name: str, toml: dict) -> tuple[Image.Image, Path, float]:
    """The expansion's logo (RGBA), its file and its ``scale``: its
    ``logo`` — a name of ``assets/images/logos/``, or the ``id`` of the
    table form the pack's and box's materials read, whose ``scale`` is
    the same multiplier the pack's and box's fronts apply — when the
    file exists, else the NIKKE mark (the white one — the way the box's
    and pack's materials draw the logo-less sets). The sheet scales the
    mark by ``scale`` and draws it where the box puts it; the box — and
    the layout derived from it — does not move."""
    logo = toml.get("logo")
    scale = 1.0

    if logo is None:
        path = IMAGES_DIR / "Logo_White.png"
    else:
        if isinstance(logo, dict):
            scale = _logo_scale(name, logo)
            logo = logo.get("id")
        if not isinstance(logo, str):
            raise GenerationError(
                f"{name}: the expansion's 'logo' must name a logo "
                f"({LOGOS_DIR.relative_to(REPO_ROOT)}/<name>.png)"
            )
        path = LOGOS_DIR / f"{logo}.png"

    if not path.is_file():
        raise GenerationError(
            f"no logo for expansion {name!r}: {path.relative_to(REPO_ROOT)} "
            "is not a file"
        )
    return Image.open(path).convert("RGBA"), path, scale


def _logo_scale(name: str, logo: dict) -> float:
    """The logo table's ``scale`` (1.0 when it carries none): the
    multiplier the pack's and box's fronts apply to the mark's size in
    their slot, applied here inside the sheet's box — the mark scales,
    the box does not."""
    scale = logo.get("scale", 1.0)

    if isinstance(scale, bool) or not isinstance(scale, int | float) or scale <= 0:
        raise GenerationError(
            f"{name}: the expansion's logo 'scale' must be a positive "
            f"number (got {scale!r})"
        )
    return float(scale)


# --- the source hash --------------------------------------------------------


def _source_hash(
    bundle: bytes,
    logo_path: Path,
    logo_scale: float,
    background_path: Path,
    paths: dict[tuple[str, str], Path],
) -> str:
    """SHA-256 of the sheet image's inputs: the expansion's bundle (the
    roster — the image's label column is sized from the full roster's
    labels, so a roster change re-composes every image), its logo and
    its scale, its background and the image's own first frames (a
    missing card hashes a sentinel, so the image re-composes when it
    appears) and each cell's animated state (an ``.mp4`` next to the
    first frame; it drives the ▶ markers) — embedded under
    :data:`SOURCE_HASH_KEY` so an unchanged image is skipped instead of
    re-composed."""
    digest = hashlib.sha256()
    hash_term(digest, bundle)
    hash_term(digest, logo_path.read_bytes())
    hash_term(digest, str(logo_scale).encode())
    hash_term(digest, background_path.read_bytes())
    for key in sorted(paths):
        path = paths[key]
        hash_term(digest, path.name.encode())
        if path.is_file():
            hash_term(digest, path.read_bytes())
        else:
            hash_term(digest, b"missing")
        hash_term(digest, b"1" if path.with_suffix(".mp4").is_file() else b"0")
    return digest.hexdigest()


def _summary_source_hash(
    bundle: bytes,
    logo_path: Path,
    logo_scale: float,
    background_path: Path,
    ordered: list[tuple[str, str]],
    paths: dict[tuple[str, str], Path],
) -> str:
    """SHA-256 of the summary grid's inputs — everything it draws: the
    expansion's bundle, its logo and its scale, its background and the
    ordered cells' first frames (a missing card hashes a sentinel, so
    the grid re-composes when the card appears; the labels and the
    animated state do not enter it — the grid draws neither). Embedded
    under :data:`SOURCE_HASH_KEY` so an unchanged grid is skipped
    instead of re-composed."""
    digest = hashlib.sha256()
    hash_term(digest, bundle)
    hash_term(digest, logo_path.read_bytes())
    hash_term(digest, str(logo_scale).encode())
    hash_term(digest, background_path.read_bytes())
    for stem, column in ordered:
        hash_term(digest, stem.encode())
        hash_term(digest, column.encode())
        path = paths[(stem, column)]
        hash_term(digest, path.read_bytes() if path.is_file() else b"missing")
    return digest.hexdigest()


def _stored_hash(out_path: Path) -> str | None:
    """The source-hash key embedded in an existing sheet, or None when the
    file is absent or carries no readable tag."""
    if not out_path.is_file():
        return None
    try:
        with Image.open(out_path) as image:
            return image.info.get(SOURCE_HASH_KEY)
    except Exception:  # noqa: BLE001 — older/corrupt sheets simply
        # carry no readable tag: treat the file as stale (None)
        return None


# --- the labels' fonts ------------------------------------------------------


def _split_camel(text: str) -> str:
    """Whitespace between each capital letter of *text*'s CamelCase
    (``BlackSunday`` reads as ``Black Sunday``; single words unchanged)."""
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text)


def _column_label(column: str) -> str:
    """The column's header label: the rarity's name with whitespace
    between each capital letter."""
    return _split_camel(column)


def _row_labels(rows: list[str], names: dict[str, str]) -> list[str]:
    """The row labels: the card's number (the bundle's, zero-padded —
    the row's identity, so the labels' numbers align) and its name
    (the bundle's ``Name``, the character's name and its subtitle after
    a colon when it has one)."""
    return [f"#{row} {names[row]}" for row in rows]


def _column_label_font(labels: list[str], max_w: int) -> ImageFont.FreeTypeFont:
    """The column-label font: the largest of :data:`COLUMN_LABEL_SIZES`
    whose longest label fits *max_w* px (the cell's width)."""
    for size in COLUMN_LABEL_SIZES:
        font = ImageFont.truetype(str(FONT), size)
        _set_weight(font, COLUMN_LABEL_WEIGHT)
        if max(font.getlength(label) for label in labels) <= max_w:
            return font
    raise GenerationError(
        f"column labels do not fit the cells at the smallest label font "
        f"({COLUMN_LABEL_SIZES[-1]} px); the longest is {max(labels, key=len)!r}"
    )


def _missing_font(cell_w: int) -> ImageFont.FreeTypeFont:
    """The font for the *MISSING_TEXT* placeholder: the largest of
    :data:`MISSING_FONT_SIZES` whose text fits the cell's width (*cell_w*,
    with a little side padding); the smallest is used as a last resort."""
    for size in MISSING_FONT_SIZES:
        font = ImageFont.truetype(str(FONT), size)
        _set_weight(font, COLUMN_LABEL_WEIGHT)
        if font.getlength(MISSING_TEXT) <= cell_w - 8:
            return font
    return ImageFont.truetype(str(FONT), MISSING_FONT_SIZES[-1])


def _label_font(labels: list[str], card_w: int) -> tuple[ImageFont.FreeTypeFont, int]:
    """The row-label font and the label column's width: the largest of
    :data:`LABEL_FONT_SIZES` whose longest label fits the column's cap
    (LABEL_MAX_FRACTION of the grid's card width *card_w*, including the
    padding)."""
    cap = round(LABEL_MAX_FRACTION * card_w) - 2 * LABEL_PAD
    for size in LABEL_FONT_SIZES:
        font = ImageFont.truetype(str(FONT), size)
        _set_weight(font, LABEL_WEIGHT)
        longest = max(round(font.getlength(label)) for label in labels)
        if longest <= cap:
            return font, longest + 2 * LABEL_PAD
    raise GenerationError(
        f"row labels do not fit the sheet at the smallest label font "
        f"({LABEL_FONT_SIZES[-1]} px); the longest is {max(labels, key=len)!r}"
    )


# --- the canvas ---------------------------------------------------------------


def _row_cards(
    prefix: str,
    paths: dict[tuple[str, str], Path],
    columns: list[str],
    size: tuple[int, int],
    missing: set[tuple[str, str]],
) -> tuple[str, dict[str, Image.Image]]:
    """The row's first frames, each converted and resized to the cell's
    *size*: one image per column the row has (the *missing* cells are not
    loaded here — the placeholder box is drawn by :func:`_compose`). Runs in
    a worker thread — Pillow releases the GIL in the decode and the LANCZOS
    resize — and only ever produces its own images, never touching the shared
    canvas (Pillow images are not thread-safe)."""
    cell_w, cell_h = size
    cards = {}
    for column in columns:
        key = (prefix, column)
        if key not in paths or key in missing:
            continue
        with Image.open(paths[key]) as card:
            cards[column] = card.convert("RGBA").resize(
                (cell_w, cell_h), Image.Resampling.LANCZOS
            )
    return prefix, cards


def _dominant_color(image: Image.Image) -> tuple[int, int, int]:
    """The image's dominant color: the largest cluster of its
    :data:`DOMINANT_PALETTE_SIZE`-color quantized palette, computed on
    a :data:`DOMINANT_SAMPLE_WIDTH` downsample. Taken from the image
    itself (not a fitted crop) so every sheet image of a set — each a
    different crop — fades toward the same target."""
    height = max(1, round(image.height * DOMINANT_SAMPLE_WIDTH / image.width))
    sample = image.convert("RGB").resize(
        (DOMINANT_SAMPLE_WIDTH, height), Image.Resampling.LANCZOS
    )
    counts = sample.quantize(DOMINANT_PALETTE_SIZE).convert("RGB").getcolors()
    return max(counts, key=lambda entry: entry[0])[1]


def _fade_target(image: Image.Image) -> tuple[int, int, int]:
    """The dim's fade target: the image's dominant color scaled to
    :data:`DOMINANT_TARGET_FRACTION` of its own brightness (the color
    the fade settles into — an all-black image fades to black)."""
    return tuple(round(c * DOMINANT_TARGET_FRACTION) for c in _dominant_color(image))


def _dimmed_background(background: Image.Image, size: tuple[int, int]) -> Image.Image:
    """The expansion's *background* fitted to *size*, autocontrasted
    (the dim would otherwise crush its range), and faded toward its
    own dominant color (see :func:`_fade_target`) with
    :data:`BACKGROUND_DIM` of it kept — the sheets' canvas, so the
    grid and the labels read against it."""
    canvas = _fit_cover(background, size)
    # autocontrast takes no alpha — stretch the RGB, then restore the
    # channel.
    alpha = canvas.getchannel("A")
    canvas = ImageOps.autocontrast(
        canvas.convert("RGB"), cutoff=(10, 0), preserve_tone=True
    )
    canvas.putalpha(alpha)
    # The fade blends in linear light (see the linear-light section).
    target = _fade_target(background)
    canvas = _from_linear(
        _to_linear(canvas) * BACKGROUND_DIM
        + DECODE[list(target)] * (1.0 - BACKGROUND_DIM)
    )
    canvas.putalpha(alpha)
    return canvas


def _compose(
    rows: list[str],
    columns: list[str],
    paths: dict[tuple[str, str], Path],
    logo: Image.Image,
    logo_scale: float,
    background: Image.Image,
    out_path: Path,
    source_hash: str,
    missing: set[tuple[str, str]],
    aspect: float,
    labels: list[str],
    font: ImageFont.FreeTypeFont,
    label_w: int,
) -> tuple[int, int]:
    """Draw one sheet image — the logo header (the logo with the pack's
    and box's glow and trail treatment, see :func:`_draw_logo`, scaled
    by *logo_scale* — the header band is sized from the unscaled fit, so
    the page's geometry does not move — the column labels and the label
    column (each
    label with a black trail —
    see :data:`LABEL_TRAIL_FRACTION`) and the rows of first frames (the
    animated cards' cells marked with a white ▶ in a black circle, a
    black *MISSING_TEXT* placeholder box for the cells in *missing*,
    and a legend — the badge and ``= Animated`` — in the top-right
    corner) — over the expansion's *background* (resized to cover the
    canvas without deformation, bottom edges aligned, and dimmed), on
    a
    canvas fitted to its content, the cards' copyright line (a bit
    smaller) in white at the bottom left, and write it to *out_path*
    (atomically, the *source_hash* embedded). *rows* is the image's
    rows (a window of the expansion's roster, in the roster's order)
    and *labels* their labels, in the same order (*font* and *label_w*
    being the label font and column width sized from the full roster,
    so the images align); the rows' first frames are decoded and
    resized in parallel threads; the finished canvas is assembled on
    the main thread. Returns the canvas's size."""
    row_count = len(rows)
    col_count = len(columns)
    gutter_total = (col_count - 1) * CELL_GAP

    # --- the grid's geometry --------------------------------------------
    cell_w = round(ROW_HEIGHT * aspect)
    cell_h = ROW_HEIGHT
    grid_h = row_count * cell_h + (row_count - 1) * CELL_GAP
    card_w = col_count * cell_w + gutter_total
    width = label_w + LABEL_GAP + card_w + 2 * MARGIN

    # --- the header: the expansion's logo, centered ---------------------
    box_w = round(HEADER_LOGO_FRACTION_W * width)
    fit = min(box_w / logo.width, LOGO_MAX_HEIGHT / logo.height)
    header = max(1, round(logo.height * fit)) + HEADER_PADDING + HEADER_GRID_GAP
    scale = fit * logo_scale
    logo = logo.resize(
        (max(1, round(logo.width * scale)), max(1, round(logo.height * scale))),
        Image.Resampling.LANCZOS,
    )

    # --- the column labels (above the grid) -----------------------------
    col_labels = [_column_label(column) for column in columns]
    col_font = _column_label_font(col_labels, cell_w)
    label_h = sum(col_font.getmetrics())

    missing_font = _missing_font(cell_w)

    # The ▶ markers: the cells whose card is animated (an .mp4 next to
    # its first frame) get one centered in the cell. The symbol is a
    # filled white triangle drawn at 4x and downscaled, so the LANCZOS
    # downscale stays crisp.
    marker_draw = ANIMATED_MARKER_SIZE * 4
    scratch = Image.new("RGBA", (marker_draw, marker_draw))
    tri_w = round(marker_draw * 0.866)  # an equilateral triangle's width
    left = (marker_draw - tri_w) // 2
    ImageDraw.Draw(scratch).polygon(
        (
            (left, 0),
            (left + tri_w, marker_draw // 2),
            (left, marker_draw),
        ),
        fill=(255, 255, 255, 255),
    )
    marker = scratch.resize(
        (round(ANIMATED_MARKER_SIZE * 0.866), ANIMATED_MARKER_SIZE),
        Image.Resampling.LANCZOS,
    )
    # The badge: a translucent black circle enclosing the glyph, drawn
    # at 4x and downscaled — Pillow's ellipse is not anti-aliased.
    badge_d = marker.height + 2 * ANIMATED_MARKER_PAD
    badge_draw = badge_d * 4
    badge = Image.new("RGBA", (badge_draw, badge_draw))
    ImageDraw.Draw(badge).ellipse(
        (0, 0, badge_draw - 1, badge_draw - 1),
        fill=(0, 0, 0, ANIMATED_MARKER_CIRCLE_ALPHA),
    )
    badge = badge.resize((badge_d, badge_d), Image.Resampling.LANCZOS)
    # The triangle's mass sits on its base (the left edge), so its ink is
    # nipped 1 px right of the geometric center — shifting it 1 px right
    # reads as optically centered in the circle.
    _linear_over(
        badge,
        marker,
        ((badge_d - marker.width) // 2 + 1, (badge_d - marker.height) // 2),
    )
    animated = {
        key for key, path in paths.items() if path.with_suffix(".mp4").is_file()
    }

    height = header + label_h + COLUMN_LABEL_GAP + grid_h + MARGIN
    canvas = _dimmed_background(background, (width, height))
    draw = ImageDraw.Draw(canvas)

    # --- the header's logo, the way the pack's and box's fronts render --
    # it (see :func:`_draw_logo` for the treatment).
    glow_color = _background_glow_color(_image_average(canvas))
    _draw_logo(canvas, logo, ((width - logo.width) // 2, HEADER_PADDING), glow_color)
    x0 = MARGIN
    grid_x = x0 + label_w + LABEL_GAP
    grid_y = header + label_h + COLUMN_LABEL_GAP

    # --- the column labels: each rarity centered over its column ---------
    col_trail = max(1, round(col_font.size * LABEL_TRAIL_FRACTION))
    for j, label in enumerate(col_labels):
        x = grid_x + j * (cell_w + CELL_GAP) + cell_w // 2
        y = header + label_h // 2
        draw.text(
            (x + col_trail, y + col_trail),
            label,
            font=col_font,
            fill=(0, 0, 0),
            anchor="mm",
        )
        draw.text(
            (x, y),
            label,
            font=col_font,
            fill=LABEL_COLOR,
            anchor="mm",
        )

    # --- the legend: the ▶ badge and its meaning, top right --------------
    legend_font = ImageFont.truetype(str(FONT), LEGEND_FONT_SIZE)
    _set_weight(legend_font, LABEL_WEIGHT)
    legend_w = round(legend_font.getlength(LEGEND_TEXT))
    legend_x = width - MARGIN - legend_w
    draw.text(
        (legend_x, MARGIN + badge.height // 2),
        LEGEND_TEXT,
        font=legend_font,
        fill=LABEL_COLOR,
        anchor="lm",
    )
    _linear_over(canvas, badge, (legend_x - LEGEND_GAP - badge.width, MARGIN))

    # --- the rows: rendered in worker threads, assembled on the main ----
    workers = min(len(rows), os.cpu_count() or 1, MAX_STAGE_THREADS)
    row_trail = max(1, round(font.size * LABEL_TRAIL_FRACTION))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        rendered = pool.map(
            _row_cards,
            rows,
            itertools.repeat(paths),
            itertools.repeat(columns),
            itertools.repeat((cell_w, cell_h)),
            itertools.repeat(missing),
        )
        for i, (prefix, cards) in enumerate(rendered):
            y = grid_y + i * (cell_h + CELL_GAP)
            draw.text(
                (x0 + row_trail, y + cell_h // 2 + row_trail),
                labels[i],
                font=font,
                fill=(0, 0, 0),
                anchor="lm",
            )
            draw.text(
                (x0, y + cell_h // 2),
                labels[i],
                font=font,
                fill=LABEL_COLOR,
                anchor="lm",
            )
            for j, column in enumerate(columns):
                x = grid_x + j * (cell_w + CELL_GAP)
                key = (prefix, column)
                if key in missing:
                    draw.rectangle(
                        (x, y, x + cell_w - 1, y + cell_h - 1), fill=(0, 0, 0, 255)
                    )
                    draw.text(
                        (x + cell_w // 2, y + cell_h // 2),
                        MISSING_TEXT,
                        font=missing_font,
                        fill=(255, 255, 255, 255),
                        anchor="mm",
                    )
                    continue
                card = cards.get(column)
                if card is None:
                    continue
                if key in animated:
                    _linear_over(
                        card,
                        badge,
                        (
                            (card.width - badge.width) // 2,
                            (card.height - badge.height) // 2,
                        ),
                    )
                _linear_over(canvas, card, (x, y))

    # --- the copyright line: the cards' notice, bottom left, white -----
    font_size = round(
        COPYRIGHT_NOMINAL_SIZE * width / CARD_REFERENCE_WIDTH * COPYRIGHT_FRACTION
    )
    ss = COPYRIGHT_SUPERSAMPLE
    big = ImageFont.truetype(str(FONT), font_size * ss)
    _set_weight(big, COPYRIGHT_WEIGHT)
    left, top, bottom = _text_ink_offsets(COPYRIGHT_TEXT, big)
    region = Image.new(
        "L", (round(big.getlength(COPYRIGHT_TEXT)) + 1, bottom - top + 1), 0
    )
    ImageDraw.Draw(region).text((-left, -top), COPYRIGHT_TEXT, font=big, fill=255)
    small = region.resize(
        (round(region.width / ss), round(region.height / ss)),
        Image.Resampling.LANCZOS,
    )
    stamp = Image.new("RGBA", small.size, (255, 255, 255, 255))
    stamp.putalpha(small)
    canvas.alpha_composite(
        stamp,
        (
            MARGIN,
            height - MARGIN // 2 - round((bottom - top) / (2 * ss)),
        ),
    )

    _save_atomic(canvas, out_path, source_hash)
    return canvas.size


# --- the summary grid ---------------------------------------------------------


def _summary_logo_box(
    W: int, H: int, logo_aspect: float, f: float
) -> tuple[int, int, int, int]:
    """The logo's box (x0, y0, x1, y1): *f* of the sheet's height tall, its
    width proportional, centered — the box :func:`_draw_logo` draws the
    mark at for *f* (centered at the sheet's), so the void lines up with
    the mark that gets drawn."""
    logo_h = round(f * H)
    logo_w = round(logo_h * logo_aspect)
    x0 = W // 2 - logo_w // 2
    y0 = H // 2 - logo_h // 2
    return x0, y0, x0 + logo_w, y0 + logo_h


def _summary_keep_out(H: int) -> int:
    """The keep-out margin (px) around the logo's box: how far the mark's
    screen-blended glow and its drop shadow reach past the box, so the void
    leaves the mark and its bloom and shadow card-free. The shadow is offset
    down-right, so its far (down-right) reach is the offset plus its blur's
    three sigma; the glow is symmetric. The larger of the two bounds both."""
    glow = 3 * round(LOGO_GLOW_RADIUS * H)
    shadow = round(SUMMARY_LOGO_SHADOW_OFFSET * H) + 3 * round(
        SUMMARY_LOGO_SHADOW_RADIUS * H
    )
    return max(glow, shadow)


def _summary_void(
    rows: int, cols: int, logo_box: tuple[int, int, int, int], keep_out: int
) -> tuple[int, int, int, int] | None:
    """The void's (row0, row1, col0, col1) inclusive range: the cells that
    intersect the logo's box grown by *keep_out* px on every side. The grown
    box is a rectangle and the cells tile the canvas, so the intersecting
    cells form a rectangle too. None when the region touches no cell (a logo
    smaller than a cell — not the case at the sheet's scale)."""
    W, H = SHEET_TARGET
    x0, y0, x1, y1 = logo_box
    x0 -= keep_out
    x1 += keep_out
    y0 -= keep_out
    y1 += keep_out
    cell_w = W / cols
    cell_h = H / rows
    c0 = max(0, int(x0 // cell_w))
    c1 = min(cols - 1, int((x1 - 1e-9) // cell_w))
    r0 = max(0, int(y0 // cell_h))
    r1 = min(rows - 1, int((y1 - 1e-9) // cell_h))
    if r0 > r1 or c0 > c1:
        return None
    return r0, r1, c0, c1


def _summary_available(
    rows: int, cols: int, void: tuple[int, int, int, int] | None
) -> int:
    """The tiling's card-holding cells: every cell but the void's."""
    if void is None:
        return rows * cols
    r0, r1, c0, c1 = void
    return rows * cols - (r1 - r0 + 1) * (c1 - c0 + 1)


def _summary_dimensions(
    n: int, logo_box: tuple[int, int, int, int], keep_out: int
) -> tuple[int, int]:
    """The summary grid's tiling (rows, columns) for *n* cards flowing
    around the logo: the smallest rows*cols (largest cells) whose
    card-holding cells — the tiling minus the void the logo's keep-out carves
    out of its center — hold all *n*, with each cell's aspect matching the
    cards' (so the cover fit crops only a sliver off each card)."""
    W, H = SHEET_TARGET
    card_aspect = CARD_VIEWPORT[0] / CARD_VIEWPORT[1]
    best: tuple[int, int] | None = None
    for cols in range(15, 70):
        base = cols * H * card_aspect / W
        for rows in (
            max(1, round(base) - 1),
            max(1, round(base)),
            max(1, round(base) + 1),
        ):
            if abs((W / cols) / (H / rows) - card_aspect) / card_aspect > 0.06:
                continue
            void = _summary_void(rows, cols, logo_box, keep_out)
            if _summary_available(rows, cols, void) < n:
                continue
            if best is None or rows * cols < best[0] * best[1]:
                best = (rows, cols)
    if best is None:
        raise GenerationError(f"no summary tiling fits {n} cards around the logo")
    return best


def _summary_positions(
    rows: int, cols: int, n: int, void: tuple[int, int, int, int] | None
) -> list[tuple[int, int]]:
    """The (row, col) of each of the *n* cards, in reading order: row by row,
    left to right, skipping the void's cells, so the cards flow around the
    logo. The leftover empty cells (the card-holding cells past the last
    card) are split between the first and the last row, both centered — the
    two rows sit outside the void, so they stay full-width and center the way
    the full grid did. Returns exactly *n* positions."""
    if rows < 2:
        cols0 = _row_cols(0, cols, void)
        k = min(n, len(cols0))
        start = (len(cols0) - k) // 2
        return [(0, cols0[i]) for i in range(start, start + k)]

    def card_cols(r: int) -> list[int]:
        return _row_cols(r, cols, void)

    avail = sum(len(card_cols(r)) for r in range(rows))
    leftover = avail - n
    first_empty = leftover // 2
    last_empty = leftover - first_empty
    positions: list[tuple[int, int]] = []
    for r in range(rows):
        cc = card_cols(r)
        if r == 0:
            k = len(cc) - first_empty
            start = (len(cc) - k) // 2
            positions.extend((r, cc[i]) for i in range(start, start + k))
        elif r == rows - 1:
            k = len(cc) - last_empty
            start = (len(cc) - k) // 2
            positions.extend((r, cc[i]) for i in range(start, start + k))
        else:
            positions.extend((r, c) for c in cc)
    return positions[:n]


def _row_cols(r: int, cols: int, void: tuple[int, int, int, int] | None) -> list[int]:
    """The card-holding columns of row *r*: every column but the void's, when
    the row crosses the void."""
    if void is not None:
        r0, r1, c0, c1 = void
        if r0 <= r <= r1:
            return [c for c in range(cols) if c < c0 or c > c1]
    return list(range(cols))


def _cell_box(row: int, col: int, rows: int, cols: int) -> tuple[int, int, int, int]:
    """The box (left, top, right, bottom) of the cell (row, col) of the
    rows x cols tiling of :data:`SHEET_TARGET`: the cells split the canvas by
    exact integer division (they tile it without gaps or overlaps)."""
    W, H = SHEET_TARGET
    top, bottom = row * H // rows, (row + 1) * H // rows
    left, right = col * W // cols, (col + 1) * W // cols
    return left, top, right, bottom


def _cover_fit(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    """*image* scaled to cover *size* and center-cropped to it (no
    letterboxing: the cell is filled edge-to-edge)."""
    w, h = size
    scale = max(w / image.width, h / image.height)
    if scale != 1.0:
        image = image.resize(
            (round(image.width * scale), round(image.height * scale)),
            Image.Resampling.LANCZOS,
        )
    left = (image.width - w) // 2
    top = (image.height - h) // 2
    return image.crop((left, top, left + w, top + h))


def _rounded_mask(size: tuple[int, int], radius: int) -> Image.Image:
    """A rounded-rectangle alpha mask for *size* (255 inside, 0 at the
    corners) with corner *radius*: the hard-edged
    ``ImageDraw.rounded_rectangle`` is aliased at 1x, so it is drawn
    supersampled and downscaled (the LANCZOS downscale anti-aliases the
    corners, the way the pages' ▶ badge is drawn)."""
    w, h = size
    ss = 4
    big = Image.new("L", (w * ss, h * ss), 0)
    ImageDraw.Draw(big).rounded_rectangle(
        (0, 0, w * ss - 1, h * ss - 1), radius=radius * ss, fill=255
    )
    return big.resize((w, h), Image.Resampling.LANCZOS)


def _summary_frame(
    pos: tuple[int, int],
    key: tuple[str, str],
    paths: dict[tuple[str, str], Path],
    missing: set[tuple[str, str]],
    rows: int,
    cols: int,
) -> tuple[Image.Image | None, int, int]:
    """One cell of the summary grid: the first frame of *key* (at the
    tiling's cell *pos*, see :func:`_summary_positions`) cover-cropped to
    its box and inset by half of :data:`SUMMARY_CELL_GAP` on every side, so
    the dimmed background shows as the spacing between the cards, and rounded
    at the corners by :data:`SUMMARY_CORNER_RADIUS_FRACTION` — with its
    top-left corner, or (None, 0, 0) for a card in *missing*. Runs in a worker
    thread — Pillow releases the GIL in the decode, the LANCZOS resize and the
    crop — and only ever produces its own image, never touching the shared
    canvas (Pillow images are not thread-safe)."""
    if key in missing:
        return None, 0, 0
    left, top, right, bottom = _cell_box(pos[0], pos[1], rows, cols)
    # Inset the card within its cell: the inset is clamped to a quarter
    # of the cell so tiny cells still leave a positive card box.
    g = min(SUMMARY_CELL_GAP // 2, (right - left) // 4, (bottom - top) // 4)
    left += g
    top += g
    right -= g
    bottom -= g
    w, h = right - left, bottom - top
    radius = round(SUMMARY_CORNER_RADIUS_FRACTION * min(w, h))
    with Image.open(paths[key]) as card:
        frame = _cover_fit(card.convert("RGBA"), (w, h))
    # The cards' alpha is opaque: the rounded mask replaces it (the
    # multiply keeps it if a card ever carries transparency).
    frame.putalpha(
        ImageChops.multiply(frame.getchannel("A"), _rounded_mask((w, h), radius))
    )
    return frame, left, top


def _summary_grid(
    display: list[tuple[str, str]],
    paths: dict[tuple[str, str], Path],
    missing: set[tuple[str, str]],
    background: Image.Image,
    logo: Image.Image,
    logo_scale: float,
    out_path: Path,
    source_hash: str,
    rows: int,
    cols: int,
    logo_box: tuple[int, int, int, int],
    keep_out: int,
) -> tuple[int, int]:
    """Draw the summary grid: the expansion's first frames tiled
    across :data:`SHEET_TARGET` — *display* (the cards' randomized
    display order, see :func:`_shuffled_cells`), each cover-cropped to
    its cell (the cells'
    aspect matching the cards', so the crop is a sliver) and inset
    within it with its corners rounded, the cards flowing around the
    logo's keep-out (the void at the sheet's center) and the leftover
    empty cells split between the first and the last row (both
    centered) — over the dimmed *background* (fitted to the canvas and
    dimmed toward black, showing between the cards, at the corners,
    in the void and in the cells of *missing*), with *logo* over the
    void, at the sheet's center (scaled by *logo_scale* from the box
    :func:`_summary_logo_box` gives it; the void and the tiling do not
    move — the pack's and box's fronts' treatment — see
    :func:`_draw_logo` — plus a soft drop
    shadow behind the mark) — and write it to *out_path*
    (atomically, the *source_hash* embedded). The cells' frames are
    decoded and cropped in parallel threads; the finished canvas is
    assembled on the main thread. Returns the canvas's size."""
    void = _summary_void(rows, cols, logo_box, keep_out)
    positions = _summary_positions(rows, cols, len(display), void)
    canvas = _dimmed_background(background, SHEET_TARGET)
    # The logo's glow color, derived from the dimmed canvas (before the
    # cards), the way the pack's and box's fronts derive it.
    glow_color = _background_glow_color(_image_average(canvas))
    if display:
        workers = min(len(display), os.cpu_count() or 1, MAX_STAGE_THREADS)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            rendered = pool.map(
                _summary_frame,
                positions,
                display,
                itertools.repeat(paths),
                itertools.repeat(missing),
                itertools.repeat(rows),
                itertools.repeat(cols),
            )
            for frame, left, top in rendered:
                if frame is not None:
                    _linear_over(canvas, frame, (left, top))
    # The logo's drop shadow, behind the mark: a darkened, blurred
    # copy offset down-right, drawn before the mark so the glow and the
    # mark composite over it. The shadow uses the mark's box (the one
    # :func:`_draw_logo` draws at), so the mark is pre-scaled to it:
    # the box's height times the logo's own scale. The box itself — and
    # the void and the tiling derived from it — stay as they are.
    box_h = logo_box[3] - logo_box[1]
    logo_h = round(box_h * logo_scale)
    mark = logo.resize(
        (round(logo_h * logo.width / logo.height), logo_h),
        Image.Resampling.LANCZOS,
    )
    shadow, pad = _logo_glow_layer(
        mark,
        round(SUMMARY_LOGO_SHADOW_RADIUS * SHEET_TARGET[1]),
        (0, 0, 0),
        SUMMARY_LOGO_SHADOW_ALPHA,
    )
    offset = round(SUMMARY_LOGO_SHADOW_OFFSET * SHEET_TARGET[1])
    x = SHEET_TARGET[0] // 2 - mark.width // 2
    y = SHEET_TARGET[1] // 2 - mark.height // 2
    canvas.alpha_composite(shadow, (x + offset - pad, y + offset - pad))
    _draw_logo(canvas, mark, (x, y), glow_color)
    _save_atomic(canvas, out_path, source_hash)
    return canvas.size


# --- linear-light (sRGB-decoded) compositing ---------------------------------
# Pillow composites on the stored sRGB values, and a partially
# transparent colour mix on that scale lands darker and hue-shifted
# than the same mix of light (mid-alpha blends sag toward the dark
# side, and the channels' ratios drift). The functions here decode
# both operands to linear light (the IEC 61966-2-1 sRGB curve),
# composite there, and re-encode. The 8-bit decode/encode round-trip
# is exact, so where a layer's alpha is 0 or 255 the result is
# byte-identical to Pillow's sRGB composite: the difference is
# confined to the partially transparent pixels, which are exactly
# the pixels Pillow gets wrong.
#
# Linear values are carried on the 0..65535 scale: f32 holds every
# integer of it exactly, and the tables index it directly. The
# element-wise numpy work releases the GIL, so the frames' decode
# thread pool still runs in parallel.
_LIN_MAX = 65535.0


def _decode_table() -> np.ndarray:
    out = np.empty(256, dtype=np.float32)
    for v in range(256):
        x = v / 255
        linear = x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4
        out[v] = linear * _LIN_MAX
    return out


def _encode_table() -> np.ndarray:
    out = np.empty(65536, dtype=np.uint8)
    for q in range(65536):
        x = q / _LIN_MAX
        encoded = x * 12.92 if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055
        out[q] = round(encoded * 255)
    return out


#: sRGB value -> linear light on the 0..65535 scale.
DECODE = _decode_table()

#: Linear light on the 0..65535 scale -> sRGB value.
ENCODE = _encode_table()


def _alpha(image: Image.Image) -> np.ndarray:
    """The image's alpha channel as a 0..1 f32 array."""
    return np.asarray(image.getchannel("A"), dtype=np.float32) / 255.0


def _to_linear(image: Image.Image) -> np.ndarray:
    """The image's RGB, sRGB-decoded, as an (h, w, 3) f32 array on the
    0..65535 scale (see the section's header)."""
    flat = np.frombuffer(image.convert("RGB").tobytes(), dtype=np.uint8)
    return DECODE[flat].reshape(image.size[1], image.size[0], 3)


def _from_linear(array: np.ndarray) -> Image.Image:
    """An (h, w, 3) f32 array on the 0..65535 scale back to an 8-bit
    sRGB RGB image (clipped)."""
    index = np.clip(array, 0.0, _LIN_MAX).astype(np.uint16)
    return Image.frombytes(
        "RGB", (array.shape[1], array.shape[0]), ENCODE[index].tobytes()
    )


def _clip_box(
    base_size: tuple[int, int], layer_size: tuple[int, int], pos: tuple[int, int]
) -> tuple[int, int, int, int] | None:
    """The overlap of a *layer* at *pos* on a canvas of *base_size*
    (both (width, height)), as (x, y, w, h) in canvas coordinates, or
    None when there is none."""
    x, y = pos
    left, top = max(0, x), max(0, y)
    right = min(base_size[0], x + layer_size[0])
    bottom = min(base_size[1], y + layer_size[1])
    if right <= left or bottom <= top:
        return None
    return (left, top, right - left, bottom - top)


def _encode_alpha(alpha: np.ndarray, size: tuple[int, int]) -> Image.Image:
    """A 0..1 f32 alpha as an 8-bit L channel."""
    return Image.frombytes(
        "L",
        (size[0], size[1]),
        np.rint(np.clip(alpha, 0.0, 1.0) * 255).astype(np.uint8).tobytes(),
    )


def _linear_over(
    base: Image.Image, layer: Image.Image, pos: tuple[int, int] = (0, 0)
) -> None:
    """Composite *layer* over *base* in linear light (Porter-Duff
    'over', the layer's straight alpha as the coverage; the alpha
    channels composite the same way) at *pos*, clipped to *base*'s
    bounds; modifies *base* in place. Valid for any base alpha: the
    destination contributes premultiplied and the result is
    renormalised to straight colour, so a transparent base receives the
    layer's straight colour exactly as ``alpha_composite`` does.
    Where the base is opaque the blend is ``l*a + base*(1 - a)`` —
    byte-identical to ``base.alpha_composite(layer, pos)`` wherever the
    layer's alpha is 0 or 255 (see the section's header)."""
    box = _clip_box(base.size, layer.size, pos)
    if box is None:
        return
    x, y, w, h = box
    src = (x - pos[0], y - pos[1], x - pos[0] + w, y - pos[1] + h)
    dst = base.crop((x, y, x + w, y + h))
    region = _to_linear(dst)
    dst_alpha = _alpha(dst)
    coverage = _alpha(layer.crop(src))
    out_alpha = coverage + dst_alpha * (1.0 - coverage)
    straight = _to_linear(layer.crop(src))
    # The general blend divides by the output alpha; the degenerate
    # pixels take their exact, un-divided values instead (a clear layer
    # leaves the base untouched, a transparent base receives the layer
    # straight) so no pixel ever pays a second rounding.
    denom = np.where(out_alpha > 0.0, out_alpha, 1.0)
    general = (
        straight * coverage[..., None]
        + region * dst_alpha[..., None] * (1.0 - coverage[..., None])
    ) / denom[..., None]
    out = np.where(
        coverage[..., None] == 0.0,
        region,
        np.where(dst_alpha[..., None] == 0.0, straight, general),
    )
    image = _from_linear(out)
    image.putalpha(_encode_alpha(out_alpha, dst.size))
    base.paste(image, (x, y))


# --- the copyright line ------------------------------------------------------
#: The copyright text's nominal size (px at the reference card width).
COPYRIGHT_NOMINAL_SIZE = 20
#: The copyright's weight (a light weight reads quieter at its small
#: size).
COPYRIGHT_WEIGHT = 300
#: The copyright's supersampling factor: at the final size FreeType
#: quantizes glyph advances unevenly (the word spaces come out
#: different widths), and the LANCZOS downscale re-smooths them.
COPYRIGHT_SUPERSAMPLE = 4

COPYRIGHT_TEXT = "©PROXIMA BETA PTE. LTD. ©SHIFT UP CORP."


def _set_weight(font: ImageFont.FreeTypeFont, weight: int) -> None:
    """Set *font*'s weight via its variation axes (variable fonts only:
    FreeType raises OSError for static fonts)."""
    try:
        font.set_variation_by_axes([weight])
    except OSError:
        pass


def _text_ink_offsets(text: str, font: ImageFont.FreeTypeFont) -> tuple[int, int, int]:
    """The ink offsets (left, top, bottom) of *text* from its draw
    origin — measured on a probe render, since the rasterized ink can
    differ from the font metrics."""
    origin = 8
    probe = Image.new(
        "L",
        (
            round(font.getlength(text)) + 2 * origin,
            font.getmetrics()[0] + font.getmetrics()[1] + 2 * origin,
        ),
        0,
    )
    ImageDraw.Draw(probe).text((origin, origin), text, font=font, fill=255)
    bbox = probe.getbbox()
    assert bbox is not None  # the ink is drawn (fill 255 on a black probe)
    left, top, _, bottom = bbox
    return left - origin, top - origin, bottom - origin


# --- the expansion logo's treatment ------------------------------------------
# The sheet's header and the summary's center draw the mark the way the
# box's and pack's materials do: a soft halo (the mark's alpha blurred,
# tinted by the scene and screen-blended for a light bloom), a tight
# trail (the mark's own silhouette in a darkened glow tint, offset
# down-right) and the sharp mark on top.
LOGO_GLOW_RADIUS = 0.012  # glow blur radius (canvas-height fraction)
LOGO_GLOW_INTENSITY = 1.0  # glow strength (alpha multiplier of the halo)
LOGO_GLOW_VALUE = 0.9  # target brightness of the glow tint (0-1)
LOGO_TRAIL = 0.008  # the solid trail's offset (mark-height fraction)
LOGO_TRAIL_DARKEN = 0.7  # the trail's tint darkened relative to the glow's


def _image_average(image: Image.Image) -> tuple[int, int, int]:
    """The area-averaged RGB of *image* (a single box-filtered pixel) — the
    image's representative color, cheap to compute at any size."""
    pixel = image.convert("RGB").resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))
    assert isinstance(pixel, tuple)
    return (pixel[0], pixel[1], pixel[2])


def _background_glow_color(
    background: tuple[int, int, int], value: float = LOGO_GLOW_VALUE
) -> tuple[int, int, int]:
    """The glow tint from the *background* color: its hue and
    saturation, brightened to *value*. Keeping the background's hue lets the
    bloom match the scene's ambient color instead of a fixed white; a fixed
    target brightness keeps it visible no matter how dark the background is.
    A near-gray background yields a near-neutral glow."""
    hue, sat, _ = colorsys.rgb_to_hsv(*(c / 255 for c in background))
    r, g, b = colorsys.hsv_to_rgb(hue, sat, value)
    return round(r * 255), round(g * 255), round(b * 255)


def _logo_glow_layer(
    logo: Image.Image, radius: int, color: tuple[int, int, int], intensity: float
) -> tuple[Image.Image, int]:
    """A soft halo around *logo*: its alpha blurred by *radius* px,
    tinted *color*, scaled by *intensity*, on a transparent canvas
    padded by the blur's full visible extent (three sigma) on every
    side, so the halo is not clipped at the mark's edges. Returns the
    RGBA halo and the pad, so the caller can re-align it with the sharp
    mark."""
    pad = max(1, 3 * radius)
    halo = Image.new("L", (logo.width + 2 * pad, logo.height + 2 * pad), 0)
    halo.paste(logo.getchannel("A"), (pad, pad))
    halo = halo.filter(ImageFilter.GaussianBlur(radius))
    halo = halo.point(lambda v: min(255, round(v * intensity)))
    layer = Image.new("RGBA", halo.size, color + (0,))
    layer.putalpha(halo)
    return layer, pad


def _screen_composite(
    base: Image.Image, overlay: Image.Image, pos: tuple[int, int]
) -> None:
    """Screen-blend *overlay*'s color onto *base* at *pos*, masked by the
    overlay's alpha: the mark's bloom brightens the canvas without
    painting over it (unlike an opaque alpha paste). Clipped to *base*'s
    bounds; *base* is modified in place."""
    base_w, base_h = base.size
    over_w, over_h = overlay.size
    x, y = pos
    sx, sy = max(0, -x), max(0, -y)
    ex, ey = min(over_w, base_w - x), min(over_h, base_h - y)
    if ex <= sx or ey <= sy:
        return
    box = (x + sx, y + sy, x + ex, y + ey)
    region = base.crop(box)
    halo = overlay.crop((sx, sy, ex, ey))
    mask = halo.getchannel("A")
    blended = ImageChops.screen(region.convert("RGB"), halo.convert("RGB"))
    base.paste(Image.composite(blended, region.convert("RGB"), mask), box)


def _fit_cover(background: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Fit *background* to *size*: scaled just enough to cover the whole
    region, then cropped horizontally and vertically centered — the sheet's
    canvas (the bottom edges aligned, no deformation)."""
    width, height = size
    scale = max(width / background.width, height / background.height)
    if scale != 1.0:
        background = background.resize(
            (round(background.width * scale), round(background.height * scale)),
            Image.Resampling.LANCZOS,
        )
    left = (background.width - width) // 2
    top = (background.height - height) // 2
    return background.crop((left, top, left + width, top + height)).convert("RGBA")


def _draw_logo(
    canvas: Image.Image,
    logo: Image.Image,
    pos: tuple[int, int],
    glow_color: tuple[int, int, int],
) -> None:
    """The mark's treatment — the sheet's header and the summary's
    center share it (the way the box's and pack's materials draw it):
    the soft halo screen-blended for a light bloom, the tight trail
    (the mark's own silhouette in a darkened glow tint, offset
    down-right) and the sharp mark on top, at *pos* (the mark's top
    left corner), the halo tinted *glow_color* (see
    :func:`_background_glow_color`). Modifies *canvas* in place."""
    x, y = pos
    halo, pad = _logo_glow_layer(
        logo,
        round(LOGO_GLOW_RADIUS * canvas.height),
        glow_color,
        LOGO_GLOW_INTENSITY,
    )
    _screen_composite(canvas, halo, (x - pad, y - pad))
    trail_offset = round(LOGO_TRAIL * logo.height)
    if trail_offset > 0:
        trail_tint = tuple(int(c * LOGO_TRAIL_DARKEN) for c in glow_color)
        trail = Image.new("RGBA", logo.size, trail_tint + (255,))
        trail.putalpha(logo.getchannel("A"))
        canvas.alpha_composite(trail, (x + trail_offset, y + trail_offset))
    canvas.alpha_composite(logo, (x, y))
