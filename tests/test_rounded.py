"""gui/rounded.py: the images behind rounded buttons, scrollbars and the slider."""
import random
import struct
import sys
import time
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
from condense.gui import rounded  # noqa: E402


def _pixels(data: bytes):
    w, h = struct.unpack(">II", data[16:24])
    raw = zlib.decompress(data[data.index(b"IDAT") + 4:data.index(b"IEND") - 8])
    return w, h, raw


def test_fast_coverage_is_the_same_as_sampling():
    random.seed(1)
    boxes = [(0, 0, 14, 14), (2, 0, 8, 240), (0, 4.5, 240, 7.5), (0, 0, 96, 40), (0.5, 1.25, 30.75, 20)]
    for box in boxes:
        for r in (1.5, 3, 5, 6):
            for _ in range(400):
                x, y = random.randrange(-2, int(box[2]) + 2), random.randrange(-2, int(box[3]) + 2)
                assert rounded._coverage(x, y, box, r) == rounded._coverage_sampled(x, y, box, r), (box, r, x, y)


def test_button_images_are_large_and_quick():
    t = time.perf_counter()
    data = rounded.png("#2a3040", side=rounded.BTN_W, height=rounded.BTN_H)
    took = time.perf_counter() - t
    w, h, raw = _pixels(data)
    assert (w, h) == (96, 40) and took < 0.2, took
    row = raw[1 + 0:1 + w * 4]  # first row: transparent corners, opaque middle
    assert row[3] == 0 and row[(w // 2) * 4 + 3] == 255
    # the middle ttk repeats is most of the image: a button up to ~80 px wide is drawn in one go
    assert rounded.BTN_W - 2 * (rounded.RADIUS + 1) >= 80 and rounded.SB_LEN >= 200
