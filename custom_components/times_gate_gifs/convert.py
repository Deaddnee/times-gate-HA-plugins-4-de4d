"""Turn any picture or GIF into something the Times Gate can play."""
from __future__ import annotations

from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps

SIZE = 128
SCREENS = 5
MAX_FRAMES = 40


def _timeline(durations: list[int]) -> tuple[list[int], int]:
    """Map uneven frame times onto an even beat.

    The device plays every frame at the same speed, so a frame that should be
    held longer is repeated instead.
    """
    # Browsers treat anything this short as 100 ms, so authors rely on it.
    durations = [d if d > 10 else 100 for d in durations]
    if len(durations) == 1:
        return [0], 1000
    total = sum(durations)
    count = max(2, min(MAX_FRAMES, round(total / max(20, min(durations)))))
    step = total / count
    picks: list[int] = []
    index, end = 0, durations[0]
    for beat in range(count):
        while beat * step >= end - 0.001 and index < len(durations) - 1:
            index += 1
            end += durations[index]
        picks.append(index)
    return picks, max(20, round(step / 10) * 10)


def _force_change(frame: Image.Image, previous: Image.Image) -> None:
    """Make a repeated frame differ by one barely visible pixel.

    Pillow merges identical frames into one longer frame, which the device
    would then play too fast.
    """
    if frame.convert("RGB").tobytes() != previous.convert("RGB").tobytes():
        return
    palette = frame.getpalette() or []
    colors = [tuple(palette[i : i + 3]) for i in range(0, len(palette), 3)]
    here = frame.getpixel((0, 0))
    others = [i for i, color in enumerate(colors) if color != colors[here]]
    if others:
        frame.putpixel(
            (0, 0),
            min(
                others,
                key=lambda i: sum(
                    abs(a - b) for a, b in zip(colors[i], colors[here], strict=True)
                ),
            ),
        )
    else:
        # One flat color: add a near-identical one to the palette.
        red, green, blue = colors[here]
        near = [red, green, blue - 8 if blue > 127 else blue + 8]
        frame.putpalette([*colors[here], *near])
        frame.paste(0, (0, 0, *frame.size))
        frame.putpixel((0, 0), 1)


def _save(frames: list[Image.Image], beat: int, target: Path | BytesIO) -> None:
    out: list[Image.Image] = []
    for frame in frames:
        image = frame.quantize(256)
        if out:
            _force_change(image, out[-1])
        out.append(image)
    out[0].save(
        target,
        "GIF",
        save_all=True,
        append_images=out[1:],
        duration=beat,
        loop=0,
        disposal=1,
        optimize=False,
    )


def animate(frames: list[Image.Image], beat: int) -> bytes:
    """A GIF of frames that are already the right size."""
    out = BytesIO()
    _save(frames, beat, out)
    return out.getvalue()


def convert(
    source: Path,
    folder: Path,
    item_id: str,
    *,
    wide: bool,
    contain: bool,
    pixel: bool,
    contrast: bool,
) -> dict[str, int | list[str]]:
    """Write one GIF, or five for a picture that spans every screen."""
    width = SIZE * SCREENS if wide else SIZE
    resample = Image.Resampling.NEAREST if pixel else Image.Resampling.LANCZOS
    curve = [max(0, min(255, int((v - 38) * 255 / 177))) for v in range(256)] * 3

    with Image.open(source, formats=("GIF", "PNG", "JPEG", "WEBP")) as image:
        total = getattr(image, "n_frames", 1)
        durations = []
        for index in range(total):
            image.seek(index)
            durations.append(int(image.info.get("duration") or 0))
        picks, beat = _timeline(durations)

        done: dict[int, Image.Image] = {}
        for index in sorted(set(picks)):
            image.seek(index)
            frame = ImageOps.exif_transpose(image.convert("RGBA"))
            flat = Image.new("RGBA", frame.size, "black")
            flat.alpha_composite(frame)
            rgb = flat.convert("RGB")
            fit = ImageOps.pad if contain else ImageOps.fit
            rgb = fit(rgb, (width, SIZE), method=resample)
            done[index] = rgb.point(curve) if contrast else rgb

    names: list[str] = []
    size = 0
    for tile in range(SCREENS if wide else 1):
        name = f"{item_id}_{tile}.gif"
        box = (tile * SIZE, 0, (tile + 1) * SIZE, SIZE)
        _save([done[i].crop(box) for i in picks], beat, folder / name)
        names.append(name)
        size += (folder / name).stat().st_size
    return {"files": names, "frames": len(picks), "bytes": size}
