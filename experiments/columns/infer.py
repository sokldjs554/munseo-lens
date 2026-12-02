"""Pixel-driven regional OCR with the original form layout and KIE pipeline."""
from pathlib import Path

import numpy as np

from doclab.forms import FormsReader, scaled_regions
from doclab.learned_kie import LearnedKIE
from doclab.pipeline import _prepare_image, _tesseract

HERE = Path(__file__).resolve().parent
ARMS = ("baseline", "data", "columns", "both")


def _runs(mask):
    """Half-open intervals of nonzero projection values."""
    edges = np.flatnonzero(np.diff(np.r_[False, mask, False]))
    return list(zip(edges[::2].tolist(), edges[1::2].tolist()))


def _ink_bands(image):
    ink = np.asarray(image.convert("L")) < 125
    height, width = ink.shape
    # Rulings that are darker than the threshold can bridge a whitespace gutter.
    # Remove long continuous strokes from the detection mask only.
    for y in np.flatnonzero(ink.sum(axis=1) >= width * .4):
        for lo, hi in _runs(ink[y]):
            if hi - lo >= width * .4:
                ink[y, lo:hi] = False
    min_rule = max(45, height // 11)
    for x in np.flatnonzero(ink.sum(axis=0) >= min_rule):
        for lo, hi in _runs(ink[:, x]):
            if hi - lo >= min_rule:
                ink[lo:hi, x] = False
    bands = []
    for top, bottom in _runs(ink.sum(axis=1) >= max(2, width // 320)):
        if bands and top - bands[-1][1] <= 3:
            bands[-1] = (bands[-1][0], bottom)
        else:
            bands.append((top, bottom))
    return ink, [(t, b) for t, b in bands if b-t >= 5]


def column_blocks(image):
    """Detect local paired regions; each returned crop uses source-page xyxy pixels."""
    ink, bands = _ink_bands(image)
    height, width = ink.shape
    anchors = []
    for index, (top, bottom) in enumerate(bands):
        xs = np.flatnonzero(ink[top:bottom].any(axis=0))
        if not len(xs):
            continue
        gaps = [(lo, hi) for lo, hi in _runs(~ink[top:bottom].any(axis=0))
                if lo-xs[0] >= width*.055 and xs[-1]-hi >= width*.055
                and hi-lo >= max(width*.08, 1.8*(bottom-top))
                and width*.26 <= (hi+lo)/2 <= width*.74]
        if gaps:
            lo, hi = max(gaps, key=lambda pair: pair[1]-pair[0])
            anchors.append((index, lo, hi))

    # Only join gap-supported rows; an intervening line through the gutter
    # (a spanning title or total) is a hard block boundary.
    groups = []
    for index, lo, hi in anchors:
        if groups:
            start, last, old_lo, old_hi = groups[-1]
            common_lo, common_hi = max(lo, old_lo), min(hi, old_hi)
            cut = (common_lo+common_hi)//2
            near = bands[index][0]-bands[last][1] <= max(height*.12, 76)
            crosses = ink[bands[last][1]:bands[index][0], cut:cut+1].any()
            if near and common_hi-common_lo >= width*.035 and not crosses:
                groups[-1] = (start, index, common_lo, common_hi)
                continue
        groups.append((index, index, lo, hi))

    blocks = []
    for start, end, lo, hi in groups:
        top, bottom = bands[start][0], bands[end][1]
        cut = (lo + hi)//2
        pair = []
        for left, right in ((0, cut), (cut, width)):
            ys, xs = np.nonzero(ink[top:bottom, left:right])
            pad = max(4, min(10, width//100))
            pair.append((max(left, left+int(xs.min())-pad),
                         max(0, top+int(ys.min())-pad),
                         min(right, left+int(xs.max())+pad+1),
                         min(height, top+int(ys.max())+pad+1)))
        blocks.append(tuple(pair))
    return blocks


def column_regions(source, *, native=None):
    """Retain full-page OCR outside detected panels; independently read each panel."""
    image = _prepare_image(source)
    if native is None:
        native = scaled_regions(image, 1.0)
    blocks = column_blocks(image)
    if not blocks:
        return native
    groups = []
    replaced = set()
    for left, right in blocks:
        columns = []
        for box in (left, right):
            x, y, _, _ = box
            lines = _tesseract(image.crop(box))
            columns.append([{**line, "box": [a+x, b+y, c+x, d+y]}
                            for line in lines for a,b,c,d in [line["box"]]])
        if not all(columns):
            continue
        # A whole-page OCR row may span both panels. Replace any native row
        # whose vertical center falls within the re-read band.
        top, bottom = min(left[1], right[1]), max(left[3], right[3])
        replaced.update(i for i, r in enumerate(native)
                        if top <= (r["box"][1] + r["box"][3])/2 < bottom)
        groups.append((top, columns[0]+columns[1]))
    if not groups:
        return native
    groups.extend((r["box"][1], [r]) for i,r in enumerate(native) if i not in replaced)
    return [r for _, rows in sorted(groups, key=lambda g:g[0]) for r in rows]


class ColumnReader:
    """Preload one factorial arm. Its only runtime input is the page image."""
    def __init__(self, arm):
        if arm not in ARMS:
            raise ValueError(f"Unknown arm {arm!r}")
        self.arm = arm
        expanded = arm in ("data", "both")
        self.reader = FormsReader(learned=not expanded)
        if expanded:
            self.reader.kie = LearnedKIE(HERE / "weights/augmented")

    def predict(self, image):
        if self.arm in ("columns", "both"):
            return self.reader.predict(image, lines=column_regions(image))
        return self.reader.predict(image)
