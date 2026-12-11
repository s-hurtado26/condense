"""media/ff.py: the one place ffmpeg and ffprobe are built and run."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
from condense.media import ff  # noqa: E402

HAS_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
needs_ffmpeg = pytest.mark.skipif(not HAS_FFMPEG, reason="no ffmpeg")


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    out = tmp_path_factory.mktemp("ff") / "clip.mp4"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    "testsrc2=size=640x360:rate=25:duration=4", "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(out)], check=True, timeout=60)
    return out


def test_commands():
    assert ff.ffmpeg("-i", Path("a b.mp4"), 3) == ["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-i", "a b.mp4", "3"]
    assert ff.ffmpeg("-i", "x", overwrite=True, quiet=False) == ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-i", "x"]
    assert ff.ffprobe("-show_entries", "format=duration") == ["ffprobe", "-v", "error", "-show_entries", "format=duration"]
    cmd = ff.frame_cmd("v.mp4", -1.0, ff.fit_pad(320, 180), "jpeg", quality=5)
    assert cmd[cmd.index("-ss") + 1] == "0.000" and cmd.index("-ss") < cmd.index("-i")  # fast seek, never before 0
    assert cmd[cmd.index("-q:v") + 1] == "5" and cmd[-3:] == ["-vcodec", "mjpeg", "-"]
    assert "-q:v" not in ff.frame_cmd("v.mp4", 2, None, "ppm", quality=5)


def test_never_raises():
    r = ff.run(["condense-no-such-tool", "-x"], timeout=5)
    assert not r.ok and r.code is None and "not found" in r.error
    r = ff.run([sys.executable, "-c", "import time; time.sleep(5)"], timeout=0.3)
    assert not r.ok and "longer than" in r.error
    r = ff.run([sys.executable, "-c", "import sys; sys.stderr.write('first\\n\\nthe real error\\n'); sys.exit(3)"], text=True)
    assert not r.ok and r.code == 3 and r.error == "the real error"


@needs_ffmpeg
def test_frames(clip):
    jpeg = ff.frame(clip, 1.5, ff.fit_pad(320, 180), quality=5)
    assert jpeg and jpeg[:2] == b"\xff\xd8"
    ppm = ff.frame(clip, 1.5, ff.height(90), "ppm")
    assert ppm.startswith(b"P6") and ppm.split()[1:3] == [b"160", b"90"]
    ppm = ff.frame(clip, 0.5, ff.fit(200, 200), "ppm")
    assert ppm.split()[1:3] == [b"200", b"112"]  # fitted, even sizes
    assert ff.frame(clip, 60.0) is None                           # past the end
    assert ff.frame(clip.with_name("missing.mp4"), 1.0) is None


@needs_ffmpeg
def test_probe(clip):
    assert abs(ff.duration(clip) - 4.0) < 0.1
    assert ff.video_size(clip) == (640, 360)
    data = ff.probe(clip, "stream=codec_type,codec_name")
    assert {s["codec_type"] for s in data["streams"]} == {"video", "audio"}
    assert ff.probe(clip.with_name("missing.mp4"), "format=duration") == {}
    assert ff.duration(clip.with_name("missing.mp4")) is None


@needs_ffmpeg
def test_capabilities():
    assert ff.has_filter("scale") and ff.has_encoder("mjpeg")
    assert not ff.has_filter("scal") and not ff.has_encoder("no_such_encoder")
