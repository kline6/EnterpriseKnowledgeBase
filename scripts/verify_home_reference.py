"""Check a real default 1513 x 1040 Home screenshot, never generate or rewrite one.

Reference: fixed pre-implementation landmark measurements, not a bundled asset.
Only the original locale, theme and viewport have reference pixels. Dialogs and
alternate widths are checked separately by ui/tests/home-visual-qa.mjs.
"""

import hashlib
import json
import sys
from collections import Counter

from PIL import Image


REFERENCE = json.loads('{"brand":[123,15,228,50],"active":[298,20,356,58],"headerLine":[5,73,1507,75],"title":[66,150,618,189],"sun":[1039,92,1209,197],"mountains":[527,198,1466,271],"quick":[113,300,261,334],"quickMark":[50,313,91,319],"createIcon":[62,363,125,417],"resource":[114,476,186,509],"resourceMark":[50,489,91,494],"resourceNumber":[70,584,105,629],"monitor":[115,807,252,841],"monitorMark":[50,820,91,826],"monitorLabels":[70,888,174,911],"monitorNumber":[69,932,103,976],"monitorSelect":[992,802,1466,846],"palette":{"red":18351,"black":46706,"light":1420152},"sample":{"55,315":[244,21,9],"55,491":[244,21,11],"55,822":[248,25,8],"1120,132":[252,77,25],"1130,148":[251,77,23],"1080,136":[251,76,23],"1100,116":[250,76,23],"326,56":[237,22,13],"350,56":[239,29,15],"1150,73":[208,208,210],"1118,620":[218,219,218],"1118,714":[218,219,219],"757,650":[231,231,231],"394,633":[219,219,220],"1412,903":[254,254,254],"850,600":[252,251,252],"650,315":[254,254,254],"1000,300":[254,254,254],"344,750":[254,254,254],"40,849":[254,254,254]},"sha256":"611762f2e95bac4609b8c3573385cb0e9e96dfb295156bc88c8de8f62da213ac"}')


def measure(path):
    with Image.open(path) as source:
        if source.size != (1513, 1040):
            raise ValueError("Real default desktop capture at 1513 x 1040 required")
        im = source.convert("RGB")
    pixels = im.load()

    def span(region, rule, minimum):
        left, top, right, bottom = region
        ys = [y for y in range(top, bottom) if
              sum(int(rule(*pixels[x, y])) for x in range(left, right)) >= minimum]
        xs = [x for x in range(left, right) if
              sum(int(rule(*pixels[x, y])) for y in range(top, bottom)) >= minimum]
        if xs and ys:
            return [min(xs), min(ys), max(xs) + 1, max(ys) + 1]

    def black(r, g, b):
        return max(r, g, b) < 95

    def red(r, g, b):
        return r >= 168 and g < 92 and b < 85 and r > g * 2

    def gray(r, g, b):
        return 125 <= g <= 240 and abs(r - g) < 15 and abs(b - g) < 15

    regions = {
        'brand': ((10, 2, 264, 70), black, 4),
        'active': ((264, 3, 393, 70), red, 3),
        'headerLine': ((5, 64, 1507, 82), gray, 1),
        'title': ((10, 98, 732, 212), black, 6),
        'sun': ((715, 78, 1400, 270), red, 8),
        'mountains': ((506, 198, 1479, 288), gray, 3),
        'quick': ((10, 275, 371, 355), black, 6),
        'quickMark': ((14, 280, 110, 350), red, 2),
        'createIcon': ((14, 350, 136, 447), red, 3),
        'resource': ((10, 450, 368, 519), black, 6),
        'resourceMark': ((14, 458, 110, 519), red, 2),
        'resourceNumber': ((10, 576, 220, 643), black, 6),
        'monitor': ((10, 785, 401, 868), black, 5),
        'monitorMark': ((14, 787, 110, 863), red, 2),
        'monitorLabels': ((13, 866, 265, 923), black, 4),
        'monitorNumber': ((10, 923, 265, 1027), black, 5),
        'monitorSelect': ((958, 783, 1500, 869), gray, 4),
    }
    result = {k: span(*v) for k, v in regions.items()}
    counts = Counter(im.get_flattened_data() if hasattr(im, "get_flattened_data") else im.getdata())
    result["palette"] = {k: sum(v for rgb, v in counts.items() if fn(*rgb)) for k, fn in (
        ("red", red), ("black", black), ("light", lambda r, g, b: min(r, g, b) > 243)
    )}
    result["sample"] = {xy: list(pixels[tuple(map(int, xy.split(",")))]) for xy in REFERENCE["sample"]}
    with open(path, "rb") as file:
        result["sha256"] = hashlib.file_digest(file, "sha256").hexdigest()
    return result


def compare(measured):
    # Compare edges, not raw text: font shaping can legitimately move an edge.
    tolerances = {"headerLine": 4, "brand": 14, "title": 22, "mountains": 60,
                  "quickMark": 10, "resourceMark": 10, "monitorMark": 10}
    boxes = {}
    for key, target in REFERENCE.items():
        if isinstance(target, list):
            rect = measured[key]
            delta = [v - t for v, t in zip(rect, target)] if rect else None
            limit = tolerances.get(key, 15)
            passed = bool(delta and max(map(abs, delta)) <= limit)
            boxes[key] = {"px": rect, "delta": delta, "limit": limit, "ok": passed}
    differences = {key: max(abs(v - t) for v, t in zip(rgb, REFERENCE["sample"][key]))
                   for key, rgb in measured["sample"].items()}
    return {
        "sha256": measured["sha256"],
        "boxes": boxes, "within_geometry": sum(b["ok"] for b in boxes.values()),
        "sample_max_channel_error": differences, "exact": sum(v == 0 for v in differences.values()),
        "within_20_rgb": sum(v <= 20 for v in differences.values()),
        "palette": measured["palette"], "reference_palette": REFERENCE["palette"],
    }


if __name__ == "__main__":
    score = compare(measure(sys.argv[1]))
    print(json.dumps(score))
    if score["within_geometry"] != len(score["boxes"]) or score["within_20_rgb"] < 16:
        raise SystemExit(1)  # report meaningful drift instead of silently relaxing a reference
