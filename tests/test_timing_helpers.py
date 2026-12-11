"""Small pure helpers that used to live inside dialogs (and in three copies): typed times, precise times, the lines
listed around a moment, finding words in a transcript."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
from condense.core import captions as caplib  # noqa: E402
from condense.core import episodes as eplib  # noqa: E402
from condense.core.util import parse_time, precise_ts  # noqa: E402


def test_parse_time():
    assert parse_time("3:47:37.250") == 3 * 3600 + 47 * 60 + 37.25
    assert parse_time("47:37") == 47 * 60 + 37 and parse_time("227.5") == 227.5 and parse_time(" 1:23,5 ") == 83.5
    for bad in ("", None, "1:2:3:4", "-5", "1:x", "abc"):
        assert parse_time(bad) is None, bad
    assert eplib.parse_time is parse_time  # (one parser)


def test_precise_ts():
    assert precise_ts(0) == "0:00:00.00" and precise_ts(-3) == "0:00:00.00"
    assert precise_ts(3723.456) == "1:02:03.46" and precise_ts(83.5) == "0:01:23.50"
    assert precise_ts(59.999) == "0:01:00.00"  # (it showed 0:00:60.00)


def test_around():
    starts = [float(k * 10) for k in range(20)]
    assert caplib.around(starts, 0.0) == (0, [0, 1, 2, 3, 4, 5, 6])
    assert caplib.around(starts, 99.97) == (10, [7, 8, 9, 10, 11, 12, 13])   # a few hundredths early still counts
    assert caplib.around(starts, 1000.0) == (19, [13, 14, 15, 16, 17, 18, 19])  # at the end: as many before as fit
    assert caplib.around(starts[:3], 15.0) == (1, [0, 1, 2]) and caplib.around([], 5.0) == (0, [])


def test_find_after():
    texts = ["we start", "the raft floats", "no it sinks", "the RAFT again", "done"]
    starts = [0.0, 10.0, 20.0, 30.0, 40.0]
    assert caplib.find_after(texts, starts, 0.0, "raft") == 1
    assert caplib.find_after(texts, starts, 10.0, "raft") == 3       # after the one now chosen
    assert caplib.find_after(texts, starts, 35.0, "Raft") == 1       # round to the start
    assert caplib.find_after(texts, starts, 0.0, "boat") is None and caplib.find_after(texts, starts, 0.0, "  ") is None
