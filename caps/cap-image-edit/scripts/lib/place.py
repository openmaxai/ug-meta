"""`place`: a product picture laid into a box of another picture, its own pixels, nothing drawn and nothing paid.

The product picture shows the product alone. One that comes see-through is taken as it is; of any other the model on this host
(lib/ground.py) takes the background out, whatever its colour: telling it by its colour loses a white product on a white wall and
leaves a rim on hair. The model keeps whatever stands in front, a stand, a dummy and a hand too. What a box gives is a paste, with
paper edges: the first frame of a clip that makes a picture of it, not a picture to show. What stands on the floor of a scene is sized
by the scene's horizon and the product's own height, with its shadow: that is a picture to show, once a person has looked at it."""

from __future__ import annotations

import hashlib
import tempfile
from pathlib import Path

from lib import contracts, ground, work
from lib.errors import Refused
from lib.fit import box as shares, limits


def _done(got: dict | None, picture: Path) -> dict:
    if got is None:
        raise Refused("place_failed", f"the work on {picture} did not finish on this host (is there enough memory?)", file=str(picture))
    if got["kind"] != "picture":
        raise Refused("source_unreadable", f"{picture} cannot be read as a picture", file=str(picture))
    return got


def _cut(product: Path, out: Path) -> None:
    got = _done(work.run(product, out, {"op": "alone", "model": str(ground.path()) if ground.have() else None}), product)
    if got["subject"] is None:
        ground.require()
    least, most = limits()["place_subject_min"], limits()["place_subject_max"]
    if got["subject"] < least:
        code, why = "subject_lost", "almost nothing is left once the background is taken out"
    elif got["subject"] > most:
        code, why = "background_kept", "almost the whole picture was kept as the subject, so the background was hardly taken out"
    else:
        return
    raise Refused(code, f"{product}: {why}; a picture of the product alone is needed", file=str(product))


def _where(box: str | None, foot: str | None, horizon: float | None, height: float | None, camera: float | None,
           frame: str | None) -> dict:
    """The worker's job: a box, or a place on the floor with the four numbers that make the size."""
    floor = {"foot": foot, "horizon": horizon, "height-mm": height, "camera-mm": camera}
    gone = [f"--{k}" for k, v in floor.items() if v is None]
    if box is not None and (len(gone) < 4 or frame is not None):
        raise Refused("placing_unclear", "--box lays it into a box, the others stand it on the floor: give one or the other")
    if box is not None:
        return {"op": "place", "box": shares(box, "box", "where the product goes")}
    if gone:
        raise Refused("placing_unclear", f"give --box, or all of --foot, --horizon, --height-mm, --camera-mm (missing: {', '.join(gone)})")
    try:
        x, y = (float(v) for v in foot.split(","))
    except ValueError:
        x = y = -1
    if not (0 <= x <= 1 and 0 <= horizon < y <= 1):
        raise Refused("foot_invalid", f"--foot is {foot!r}; it is X,Y, the middle of the product's foot as shares of the picture (0 to 1), "
                      f"below --horizon ({horizon})", value=foot)
    if not (10 <= height <= 20000 and 10 <= camera <= 20000):
        raise Refused("measure_invalid", "--height-mm and --camera-mm are lengths in millimetres, 10 to 20000")
    return {"op": "stand", "foot": [x, y], "horizon": horizon, "height": height, "camera": camera,
            **({"frame": shares(frame, "frame", "the part of the scene that is kept")} if frame is not None else {})}


def place(on: Path, product: Path, out: Path, box: str | None = None, foot: str | None = None, horizon: float | None = None,
          height: float | None = None, camera: float | None = None, frame: str | None = None) -> dict:
    job = _where(box, foot, horizon, height, camera, frame)
    if out.suffix.lower() != ".png":
        raise Refused("out_not_png", f"--out is {out}; it is a .png file", file=str(out))
    for path in (on, product):
        if not path.is_file():
            raise Refused("file_unreadable", f"{path} is not a file here", file=str(path))
        if work.same(out, path):
            raise Refused("source_in_out", f"{out} is a picture this reads: name another file", file=str(out))
    work.require()
    with tempfile.TemporaryDirectory() as tmp:
        cut, made = Path(tmp) / "cut.png", Path(tmp) / "made.png"
        _cut(product, cut)
        got = _done(work.run(on, made, {**job, "product": str(cut)}), on)
        if got.get("outside"):
            raise Refused("product_outside", f"as big as it is there ({got['scale']} of its own picture), it does not fit in {on}: move "
                          "--foot up or to the middle, or keep more of the scene", file=str(on), scale=got["scale"])
        body = made.read_bytes()
    try:
        contracts.put(out, body)
    except OSError as e:
        raise Refused("out_unwritable", f"{out} cannot be written: {e.__class__.__name__}", file=str(out)) from None
    return {"files": [{"path": str(out), "sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body), "written": True}],
            "px": {"width": got["size"][0], "height": got["size"][1]}, "scale": got["scale"]}
