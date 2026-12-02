"""Pictures on a session's timeline: frames from its videos and photos (a Leica, a phone) — at a moment or over a
stretch, each with a title and a note.

A frame picture keeps only where it is (transcript time and which video): the image is taken from the video when it
is needed, at the video's full size — so marking a moment and grabbing its picture are the same thing, and nothing is
written next to the transcript until you export. A photo keeps its file (not copied) and is placed by hand: cameras'
clocks are rarely right. Photos from one camera keep their intervals, so once one of them is placed, the others can
follow it by their own times (only when you ask).

Stored in the transcript under "pictures": [{"id", "kind": "frame"|"photo", "start", "end", "title", "note",
"video" (frame: None = the transcript's own video, else an id from doc.videos()), "file", "taken", "camera" (photo)}];
start is None for a photo not placed yet.
"""
import io
import os
import shutil
import subprocess
import uuid
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

MAX_IMAGE_H_CM = 13.0
PHOTO_TYPES = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".heic", ".webp", ".dng")


def _new_id() -> str:
    return uuid.uuid4().hex[:8]


def all_pictures(doc) -> List[Dict]:
    """In time order; photos not placed yet last (in the order they were added)."""
    pics = [dict(p) for p in (doc.data.get("pictures") or []) if isinstance(p, dict) and p.get("id")]
    placed = sorted((p for p in pics if p.get("start") is not None), key=lambda p: (p["start"], p.get("end") or p["start"]))
    return placed + [p for p in pics if p.get("start") is None]


def placed(doc) -> List[Dict]:
    return [p for p in all_pictures(doc) if p.get("start") is not None]


def unplaced(doc) -> List[Dict]:
    return [p for p in all_pictures(doc) if p.get("start") is None]


def get(doc, pid: str) -> Optional[Dict]:
    return next((p for p in (doc.data.get("pictures") or []) if isinstance(p, dict) and p.get("id") == pid), None)


def _span(start: Optional[float], end: Optional[float]) -> Tuple[Optional[float], Optional[float]]:
    if start is None:
        return None, None
    s = round(max(0.0, float(start)), 3)
    e = round(float(end), 3) if end is not None else s
    return (s, e) if e >= s else (round(e, 3), s)


def add_frame(doc, start: float, end: Optional[float] = None, video: Optional[str] = None, title: str = "",
              note: str = "") -> str:
    """A picture from one of the session's videos at transcript time start (or over start–end)."""
    s, e = _span(start, end)
    pid = _new_id()
    doc.data.setdefault("pictures", []).append({"id": pid, "kind": "frame", "start": s, "end": e, "video": video,
                                                "title": title, "note": note})
    return pid


def _rel(doc, path: Path) -> str:
    from condense.core.util import is_within
    return os.path.relpath(path, doc.out_dir) if is_within(path, doc.out_dir) else str(Path(path).resolve())


def photo_file(doc, p: Dict) -> Optional[Path]:
    value = p.get("file")
    if not value:
        return None
    f = Path(value)
    return f if f.is_absolute() else (doc.out_dir / f)


def photo_info(path: Path) -> Dict:
    """{"taken": seconds since 1970 by the camera's clock or None, "camera": make and model or ""} from the photo's
    EXIF; the file's modification time when it has none."""
    taken, camera = None, ""
    try:
        from PIL import Image
        with Image.open(path) as im:
            ex = im.getexif()
            sub = ex.get_ifd(0x8769) if hasattr(ex, "get_ifd") else {}
            raw = sub.get(36867) or sub.get(36868) or ex.get(306)  # DateTimeOriginal, DateTimeDigitized, DateTime
            if raw:
                taken = datetime.strptime(str(raw).strip()[:19], "%Y:%m:%d %H:%M:%S").timestamp()
            camera = " ".join(str(x).strip() for x in (ex.get(271), ex.get(272)) if x).strip()
    except Exception:  # noqa: BLE001
        pass
    if taken is None:
        try:
            taken = Path(path).stat().st_mtime
        except OSError:
            taken = None
    return {"taken": taken, "camera": camera}


def add_photos(doc, paths: Sequence[Path]) -> List[str]:
    """Photos to place by hand (not placed yet); a file already among the pictures is not added again."""
    known = {str(photo_file(doc, p).resolve()) for p in all_pictures(doc) if p.get("kind") == "photo" and photo_file(doc, p)}
    ids = []
    for path in sorted(Path(x) for x in paths):
        if str(path.resolve()) in known:
            continue
        info = photo_info(path)
        pid = _new_id()
        doc.data.setdefault("pictures", []).append({"id": pid, "kind": "photo", "start": None, "end": None,
                                                    "file": _rel(doc, path), "taken": info["taken"], "camera": info["camera"],
                                                    "title": path.stem, "note": ""})
        ids.append(pid)
    return ids


def update(doc, pid: str, **changes) -> bool:
    p = get(doc, pid)
    if p is None:
        return False
    if "start" in changes or "end" in changes:
        s, e = _span(changes.pop("start", p.get("start")), changes.pop("end", p.get("end")))
        p["start"], p["end"] = s, e
        for c in codes_of(doc, pid):  # its codes move with it
            c["start"], c["end"] = (s, e) if s is not None else (c["start"], c["end"])
    if "title" in changes and changes["title"] != p.get("title"):
        for c in codes_of(doc, pid):  # (their memo names the picture)
            if str(c.get("memo", "")).startswith("▣ "):
                c["memo"] = f"▣ {changes['title'] or 'picture'}"
    p.update(changes)
    return True


# ----- codes: a picture coded like a stretch of the session (a time coding linked to it) -----------------------------
def codes_of(doc, pid: str) -> List[Dict]:
    """The codings of a picture (the transcript's own coding dicts)."""
    return [c for c in doc.data.get("codings") or [] if c.get("picture") == pid]


def code_picture(doc, pid: str, code: str) -> Optional[str]:
    """Code a placed picture: a time coding over its moment or stretch, so it counts wherever codings count (the
    codebook, the coding list, the timeline's lanes, the exports). Returns the coding's id."""
    from condense.core import coding as cod
    p = get(doc, pid)
    if p is None or p.get("start") is None:
        return None
    for c in codes_of(doc, pid):
        if c["code"] == code:
            return c["id"]
    label = p.get("title") or (p.get("camera") if p.get("kind") == "photo" else "") or "picture"
    return cod.add_coding(doc, code, p["start"], p.get("end") or p["start"], memo=f"▣ {label}", picture=pid)


def uncode_picture(doc, pid: str, code: str) -> bool:
    from condense.core import coding as cod
    hit = [c["id"] for c in codes_of(doc, pid) if c["code"] == code]
    return any([cod.remove_coding(doc, k) for k in hit])


def place(doc, pid: str, start: float, end: Optional[float] = None) -> bool:
    return update(doc, pid, start=start, end=end if end is not None else start)


def remove(doc, pid: str) -> bool:
    """The picture and its codes (the photo file is not deleted)."""
    from condense.core import coding as cod
    for c in codes_of(doc, pid):
        cod.remove_coding(doc, c["id"])
    pics = doc.data.get("pictures") or []
    keep = [p for p in pics if not (isinstance(p, dict) and p.get("id") == pid)]
    if len(keep) == len(pics):
        return False
    if keep:
        doc.data["pictures"] = keep
    else:
        doc.data.pop("pictures", None)
    return True


def place_like(doc, anchor_id: str, duration: Optional[float] = None) -> List[str]:
    """The other photos from the anchor's camera that aren't placed yet, placed by their own times relative to it (the
    camera's clock may be wrong, the intervals between its photos are right). Returns the ids placed."""
    a = get(doc, anchor_id)
    if a is None or a.get("start") is None or a.get("taken") is None:
        return []
    out = []
    for p in doc.data.get("pictures") or []:
        if p.get("kind") != "photo" or p.get("start") is not None or p.get("taken") is None:
            continue
        if (p.get("camera") or "") != (a.get("camera") or ""):
            continue
        t = a["start"] + (p["taken"] - a["taken"])
        if t < 0 or (duration is not None and t > duration):
            continue
        p["start"] = p["end"] = round(t, 3)
        out.append(p["id"])
    return out


# ----- the images -----------------------------------------------------------------------------------------------
def frame_source(doc, p: Dict) -> Tuple[Optional[Path], Optional[float]]:
    """(the video file, the position in it) a frame picture is taken from; (None, None) if it has no picture there."""
    from condense.core import videolink
    vid = p.get("video")
    if vid:
        v = next((x for x in doc.videos() if x["id"] == vid), None)
        if v is None or not v.get("pieces"):
            return None, None
        media, pieces = doc.video_file(v), v["pieces"]
    else:
        media = doc.find_video()
        pieces = doc.video_pieces() if doc.media_path("video") else None
    if media is None or not Path(media).exists():
        return None, None
    vt, _ = videolink.to_video_time(pieces, float(p["start"]))
    return (Path(media), vt) if vt is not None else (None, None)


def _ffmpeg_frame(media: Path, vt: float, max_w: Optional[int], max_h: Optional[int], fmt: str) -> Optional[bytes]:
    if not shutil.which("ffmpeg"):
        return None
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-ss", f"{max(0.0, vt):.3f}", "-i", str(media),
           "-an", "-sn", "-frames:v", "1"]
    if max_w or max_h:
        cmd += ["-vf", f"scale=w={max_w or 8192}:h={max_h or 8192}:force_original_aspect_ratio=decrease:force_divisible_by=2"]
    codec = {"jpeg": "mjpeg", "png": "png", "ppm": "ppm"}[fmt]
    cmd += (["-q:v", "3"] if fmt == "jpeg" else []) + ["-f", "image2pipe", "-vcodec", codec, "-"]
    try:
        res = subprocess.run(cmd, capture_output=True, timeout=60)
    except Exception:  # noqa: BLE001
        return None
    return res.stdout or None


def _photo_bytes(path: Path, max_w: Optional[int], max_h: Optional[int], fmt: str) -> Optional[bytes]:
    try:
        from PIL import Image, ImageOps
        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im)  # (phones store portrait photos turned, with a note to turn them)
            im = im.convert("RGB")
            if max_w or max_h:
                im.thumbnail((max_w or 100000, max_h or 100000))
            buf = io.BytesIO()
            if fmt == "ppm":
                im.save(buf, format="PPM")
            elif fmt == "png":
                im.save(buf, format="PNG")
            else:
                im.save(buf, format="JPEG", quality=88)
            return buf.getvalue()
    except Exception:  # noqa: BLE001
        return None


def image_bytes(doc, p: Dict, max_w: Optional[int] = None, max_h: Optional[int] = None, fmt: str = "jpeg") -> Optional[bytes]:
    """The picture as an image (full size unless max_w / max_h): jpeg, png or ppm. None if it can't be made."""
    if p.get("kind") == "photo":
        f = photo_file(doc, p)
        return _photo_bytes(f, max_w, max_h, fmt) if f is not None and f.exists() else None
    if p.get("start") is None:
        return None
    media, vt = frame_source(doc, p)
    return _ffmpeg_frame(media, vt, max_w, max_h, fmt) if media is not None else None


def image_size(data: bytes) -> Tuple[int, int]:
    from PIL import Image
    with Image.open(io.BytesIO(data)) as im:
        return im.size


def source_label(doc, p: Dict, main_label: str = "") -> str:
    if p.get("kind") == "photo":
        return p.get("camera") or "Photo"
    vid = p.get("video")
    if vid:
        return next((x["label"] for x in doc.videos() if x["id"] == vid), "a removed video")
    v = doc.find_video()
    return doc.data.get("video_label") or main_label or (v.stem if v else "Video")


# ----- export: a picture timeline -----------------------------------------------------------------------------------
def _hms(t: float) -> str:
    t = max(0, int(round(float(t))))
    return f"{t // 3600}:{t // 60 % 60:02d}:{t % 60:02d}"


def when(p: Dict) -> str:
    s, e = p.get("start"), p.get("end")
    if s is None:
        return "not placed"
    return _hms(s) if e is None or e - s < 1 else f"{_hms(s)} – {_hms(e)}"


def export(doc, target: Path, images_dir: Optional[Path] = None, title: str = "",
           section_at: Optional[Callable[[float], str]] = None, progress: Optional[Callable[[float], None]] = None,
           stop=None, code_names: Optional[Dict[str, str]] = None) -> Dict:
    """A Word document with the placed pictures in time order (time, section, source, title, image, note), and with
    images_dir the images themselves (full size, named by their time). Returns {"path", "pictures", "missing", "images"}."""
    from condense.core import docx
    pics = placed(doc)
    d = docx.Document(title or f"Pictures — {doc.base_name}")
    d.heading(title or f"Pictures — {doc.base_name}", 1)
    d.paragraph([(f"{len(pics)} picture(s), in the order of the session.", {"color": "666666"})], after=10)
    missing, written = [], []
    if images_dir is not None:
        images_dir.mkdir(parents=True, exist_ok=True)
    for n, p in enumerate(pics, 1):
        if stop is not None and stop.is_set():
            raise InterruptedError("Cancelled.")
        if progress:
            progress((n - 1) / max(1, len(pics)))
        data = image_bytes(doc, p, fmt="jpeg")
        sec = section_at(p["start"]) if section_at else ""
        head = [(f"{n}. ", {"bold": True}), (p.get("title") or source_label(doc, p), {"bold": True}),
                ("   " + " · ".join(x for x in (when(p), sec, source_label(doc, p)) if x), {"color": "777777", "size": 9})]
        d.paragraph(head, before=10, after=3, keep_next=True)
        if data:
            w, h = image_size(data)
            aspect = h / max(1, w)
            d.picture(data, aspect, width_cm=min(docx.TEXT_W_CM, MAX_IMAGE_H_CM / aspect), after=3,
                      keep_next=bool(p.get("note")))  # (a portrait photo: no higher than about half a page)
            if images_dir is not None:
                stem = f"{n:03d} {when(p).replace(':', '-').replace(' ', '')}"
                name = f"{stem} {p.get('title') or ''}".strip()
                safe = "".join(c for c in name if c not in '\\/:*?"<>|')[:80]
                out = images_dir / f"{safe}.jpg"
                full = data if p.get("kind") == "frame" else (image_bytes(doc, p, fmt="jpeg") or data)
                out.write_bytes(full)
                written.append(out)
        else:
            missing.append(p)
            d.paragraph([("(no image: the video or photo was not found)", {"color": "b91c1c"})], after=3)
        codes = [(code_names or {}).get(c["code"], c["code"]) for c in codes_of(doc, p["id"])]
        if codes:
            d.paragraph([("Codes: ", {"color": "777777", "size": 9}), (", ".join(codes), {"size": 9})], after=3)
        if p.get("note"):
            d.paragraph([(p["note"], None)], after=6)
    path = d.save(Path(target))
    if progress:
        progress(1.0)
    return {"path": path, "pictures": len(pics), "missing": len(missing), "images": written}
