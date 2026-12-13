"""The one frame reader (gui/video_decoder.py): the big picture's settings, one grab at a time, errors kept apart."""
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
import stub_tk2  # noqa: E402,F401  (GUI modules import tkinter)

from condense.gui.video_decoder import Decoder, ffmpeg_cmd  # noqa: E402


def test_big_picture_settings():
    assert "flags=lanczos" in " ".join(ffmpeg_cmd(Path("a.mp4"), 1.0, (640, 360), 15, sharp=True))
    assert "flags=bilinear" in " ".join(ffmpeg_cmd(Path("a.mp4"), 1.0, (640, 360), 8))
    big = Decoder(15, qsize=6, sharp=True)
    assert big.q.maxsize == 6
    grabs = []
    big._grab = lambda req, pos, cmd: (grabs.append(cmd), setattr(big, "still_busy", True))
    big.still(Path("a.mp4"), 2.0, 2.0, (640, 360))
    assert "flags=lanczos" in " ".join(grabs[0])


def test_one_grab_at_a_time_newest_waits():
    dec = Decoder()
    grabs = []
    dec._grab = lambda req, pos, cmd: (grabs.append(pos), setattr(dec, "still_busy", True))
    for k in range(10):
        dec.still(Path("a.mp4"), float(k), float(k), (160, 90))
    assert grabs == [0.0] and dec.still_pending[1] == 9.0
    dec.still_q.put((dec.still_req - 9, 0.0, None, "old"))  # the first finishes (failed, but it was asked before)
    assert dec.poll(0.0, False) is None and dec.still_error == ""  # an old request's error isn't the newest one's
    assert grabs == [0.0, 9.0]
    dec.still_q.put((dec.still_req, 9.0, None, "no such frame"))
    dec.poll(0.0, False)
    assert dec.still_error == "no such frame" and dec.error == ""
    dec.cancel_still()
    dec.still_q.put((dec.still_req - 1, 9.0, (2, 2, b"\0" * 12), ""))
    assert dec.poll(0.0, False) is None  # cancelled: not shown


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_a_real_still(tmp_path):
    src = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25:duration=2", "-pix_fmt",
                    "yuv420p", str(src)], check=True)
    dec = Decoder(sharp=True)
    dec.still(src, 1.0, 1.0, (160, 120))
    got = None
    t_end = time.time() + 20
    while got is None and time.time() < t_end:
        got = dec.poll(0.0, False)
        time.sleep(0.05)
    assert got is not None and got[0] == 1.0 and got[1][:2] == (160, 120)
