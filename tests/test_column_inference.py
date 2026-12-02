from PIL import Image, ImageDraw

from experiments.columns import infer


def test_paired_lines_are_grouped_without_cutting_spanning_total():
    page = Image.new("L", (600, 300), 255)
    ink = ImageDraw.Draw(page)
    # Stand-ins for text with a genuine central gutter in two consecutive rows.
    for y in (45, 85):
        for x in (40, 360):
            for offset in range(0, 100, 16):
                ink.rectangle((x + offset, y, x + offset + 10, y + 16), fill=20)
    for x in range(120, 500, 16):
        ink.rectangle((x, 150, x + 10, 170), fill=20)
    blocks = infer.column_blocks(page)
    assert len(blocks) == 1
    left, right = blocks[0]
    assert left[2] < right[0] and left[1] <= 45 and left[3] > 101
    assert right[3] < 150


def test_discovery_crop_recovers_both_metadata_cells_in_source_coordinates():
    from doclab.model import ROOT
    with Image.open(ROOT / "experiments/unseen_forms/images/new-settlement-01-clean.png") as page:
        regions = infer.column_regions(page)
    by_text = {r["text"].replace(" ", ""): r["box"] for r in regions}
    issuer = next(box for text, box in by_text.items() if "정원지도물류" in text)
    day = next(box for text, box in by_text.items() if "2027/02/16" in text)
    assert issuer[2] < day[0] and abs(issuer[1] - day[1]) <= 5
    assert any("46,315" in text for text in by_text)
