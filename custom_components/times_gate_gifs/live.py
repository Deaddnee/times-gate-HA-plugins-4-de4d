"""Live screens in the de4d.lol style, drawn from whatever Home Assistant knows."""
from __future__ import annotations

from collections import deque
from datetime import datetime, timedelta
from io import BytesIO
import math
from pathlib import Path
import time
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageOps

from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util

from .convert import animate

S = 128
BLACK = (0, 0, 0)
WHITE = (255, 255, 255)
PINK = (255, 139, 226)
BLUE = (139, 226, 255)
GREY = (150, 150, 150)
DIM = (52, 44, 50)
ASSETS = Path(__file__).parent / "assets"

# key: (name in the library, screens it fills)
SCREENS: dict[str, tuple[str, int]] = {
    "clock": ("Clock + weather", 1),
    "playing": ("Now playing", 1),
    "servers": ("Servers", 1),
    "torrents": ("Torrents", 1),
    "upnext": ("Up next", 1),
    "guests": ("VMs + containers", 1),
    "network": ("Internet", 1),
    "photos": ("Photos", 1),
    "cat": ("Cat", 1),
    "newyear": ("New Year countdown", 1),
    "csrank": ("CS2 rank", 1),
    "csmatch": ("CS2 match", 1),
    "cspage": ("CS2", 5),
    "bigclock": ("Big clock", 5),
    "wordclock": ("Word clock", 5),
    "dotclock": ("Dot clock", 5),
    "dialclock": ("Dial clock", 5),
    "binaryclock": ("Binary clock", 5),
}

_RATE = {  # to MB/s
    "B/s": 1e-6, "kB/s": 1e-3, "KiB/s": 1024e-6, "MB/s": 1.0, "MiB/s": 1.048576,
    "GB/s": 1e3, "GiB/s": 1073.741824, "bit/s": 1.25e-7, "kbit/s": 1.25e-4,
    "Mbit/s": 0.125, "Gbit/s": 125.0,
}
_WEATHER = {
    "clear-night": "clear", "partlycloudy": "some clouds", "lightning-rainy": "storms",
    "lightning": "lightning", "snowy-rainy": "sleet", "windy-variant": "windy",
    "exceptional": "weird out",
}


# --- drawing ---------------------------------------------------------------


_fonts: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def ace(size: int) -> ImageFont.FreeTypeFont:
    return _font("BrunoAce", size)


def mono(size: int) -> ImageFont.FreeTypeFont:
    return _font("DMMono", size)


def _font(name: str, size: int) -> ImageFont.FreeTypeFont:
    if (name, size) not in _fonts:
        _fonts[name, size] = ImageFont.truetype(str(ASSETS / f"{name}.ttf"), size)
    return _fonts[name, size]


class Canvas:
    """A 128x128 screen with the site's few habits built in."""

    def __init__(self, image: Image.Image | None = None) -> None:
        self.image = image or Image.new("RGB", (S, S), BLACK)
        self.draw = ImageDraw.Draw(self.image)

    def text(self, xy, text, font, fill=WHITE, anchor="ls", width: int | None = None):
        if width is not None:
            text = self.clip(text, font, width)
        self.draw.text(xy, text, font=font, fill=fill, anchor=anchor)

    def clip(self, text: str, font, width: int) -> str:
        if self.draw.textlength(text, font=font) <= width:
            return text
        while text and self.draw.textlength(text + "..", font=font) > width:
            text = text[:-1]
        return text.rstrip(" -:") + ".."

    def biggest(self, text: str, face, width: int, start: int, least: int = 10):
        for size in range(start, least, -1):
            if self.draw.textlength(text, font=face(size)) <= width:
                return face(size)
        return face(least)

    def dots(self, x0, y0, x1, y1, fill=PINK):
        """The dotted box from the site's headings."""
        for x in range(x0, x1, 4):
            self.draw.rectangle((x, y0, min(x + 1, x1), y0 + 1), fill)
            self.draw.rectangle((x, y1 - 1, min(x + 1, x1), y1), fill)
        for y in range(y0, y1, 4):
            self.draw.rectangle((x0, y, x0 + 1, min(y + 1, y1)), fill)
            self.draw.rectangle((x1 - 1, y, x1, min(y + 1, y1)), fill)

    def title(self, text: str):
        width = int(self.draw.textlength(text, font=ace(12)))
        self.dots(4, 4, 4 + ((width + 12) // 4) * 4 + 1, 25)
        self.text((10, 19), text, ace(12))

    def bar(self, x, y, width, share, color, height=5):
        self.draw.rectangle((x, y, x + width - 1, y + height - 1), DIM)
        fill = round(width * max(0.0, min(1.0, share)))
        if fill:
            self.draw.rectangle((x, y, x + fill - 1, y + height - 1), color)

    def spark(self, values, x, y, width, height, color, top):
        if len(values) < 2 or top <= 0:
            return
        step = width / (len(values) - 1)
        points = [
            (x + i * step, y + height - (v / top) * height) for i, v in enumerate(values)
        ]
        self.draw.line(points, fill=color, width=2)

    def cat(self, box: tuple[int, int, int, int], color=WHITE):
        with Image.open(ASSETS / "cat.png") as source:
            mask = ImageOps.contain(
                source.convert("L"), (box[2] - box[0], box[3] - box[1]), Image.Resampling.LANCZOS
            )
        mask = mask.point([min(255, round(v * 1.35)) for v in range(256)])
        x = box[0] + (box[2] - box[0] - mask.width) // 2
        self.image.paste(color, (x, box[3] - mask.height), mask)

    def empty(self, title: str, first: str, second: str = ""):
        self.title(title)
        self.cat((24, 32, 104, 92))
        self.text((64, 108), first, mono(11), WHITE, "ms", 122)
        self.text((64, 122), second, mono(11), PINK, "ms", 122)


def _speed(value: float) -> tuple[str, str]:
    if value >= 100:
        return f"{value:.0f}", "MB/s"
    if value >= 1:
        return f"{value:.1f}", "MB/s"
    return f"{value * 1000:.0f}", "KB/s"


def _hour(now: datetime) -> str:
    return str(now.hour % 12 or 12)


def _half(now: datetime) -> str:
    return "am" if now.hour < 12 else "pm"


def draw_clock(d: dict[str, Any]) -> Image.Image:
    c, now = Canvas(), d["now"]
    c.dots(4, 4, 123, 81)
    clock = f"{_hour(now)}:{now.minute:02d}"
    c.text((64, 53), clock, c.biggest(clock, ace, 106, 46), WHITE, "ms")
    c.text((64, 72), f"{now:%a} {now:%b} {now.day}".lower(), mono(13), PINK, "ms")
    weather = d.get("weather")
    if weather:
        c.text((6, 116), weather["temp"], ace(24), BLUE)
        left = 14 + int(c.draw.textlength(weather["temp"], font=ace(24)))
        words = weather["state"].split(" ", 1)
        if len(words) == 2:
            c.text((left, 104), words[0], mono(11), WHITE, width=124 - left)
            c.text((left, 117), words[1], mono(11), WHITE, width=124 - left)
        else:
            c.text((left, 111), words[0], mono(11), WHITE, width=124 - left)
    else:
        c.text((64, 109), _half(now), ace(16), BLUE, "ms")
    return c.image


def draw_playing(d: dict[str, Any]) -> Image.Image:
    p = d.get("playing")
    if not p:
        c = Canvas()
        c.empty("jellyfin", "nothing playing", "put something on")
        return c.image
    if p.get("art"):
        with Image.open(BytesIO(p["art"])) as art:
            image = ImageOps.fit(
                art.convert("RGB"), (S, S), Image.Resampling.LANCZOS, centering=(0.5, 0.25)
            )
        shade = Image.new("L", (1, S))
        for y in range(S):
            shade.putpixel((0, y), max(0, min(235, int((y - 52) * 6.5))))
        image.paste(BLACK, (0, 0), shade.resize((S, S)))
        c = Canvas(image)
    else:
        c = Canvas()
        c.cat((24, 6, 104, 76))
    c.text((5, 101), p["title"].lower(), c.biggest(p["title"].lower(), ace, 118, 13), WHITE, width=118)
    c.text((5, 115), p["sub"].lower(), mono(11), PINK, width=118)
    if p["share"] is not None:
        c.bar(5, 120, 118, p["share"], GREY if p["paused"] else BLUE, 4)
    return c.image


def draw_servers(d: dict[str, Any]) -> Image.Image:
    c, nodes, disk = Canvas(), d["nodes"], d["disk"]
    if not nodes:
        c.empty("proxmox", "no nodes yet", "add proxmox ve")
        return c.image
    nodes = nodes[:2]
    y = 8
    for node in nodes:
        up = node["up"]
        c.text((5, y + 10), node["name"].lower(), c.biggest(node["name"].lower(), ace, 118, 13), WHITE if up else PINK, width=118)
        if not up:
            c.text((5, y + 28), "offline", mono(12), PINK)
        else:
            for row, (label, value) in enumerate((("cpu", node["cpu"]), ("ram", node["ram"]))):
                top = y + 17 + row * 13
                c.text((5, top + 8), label, mono(11), GREY)
                if value is None:
                    c.text((123, top + 8), "?", mono(11), GREY, "rs")
                    continue
                c.bar(31, top + 2, 60, value / 100, PINK if value >= 85 else BLUE)
                c.text((123, top + 8), f"{value:.0f}%", mono(11), WHITE, "rs")
        y += 47
    if disk:
        for x in range(5, 123, 4):
            c.draw.rectangle((x, 104, x + 1, 105), PINK)
        color = PINK if disk["used"] >= 85 else WHITE
        c.text((5, 121), disk["name"].lower(), mono(11), GREY, width=80)
        c.text((123, 121), f"{disk['used']:.0f}%", ace(13), color, "rs")
    return c.image


def _two_speeds(c: Canvas, title: str, down, up, history, note: str) -> Image.Image:
    c.title(title)
    if note:
        c.text((123, 19), note, mono(11), GREY, "rs")
    for y, value, color, label in ((52, down, BLUE, "down"), (76, up, PINK, "up")):
        number, unit = _speed(value or 0)
        c.text((5, y), number, ace(22), color)
        left = 10 + int(c.draw.textlength(number, font=ace(22)))
        c.text((left, y), unit, mono(10), GREY)
        c.text((123, y), label, mono(11), GREY, "rs")
    downs, ups = [h[0] for h in history], [h[1] for h in history]
    top = max([*downs, *ups, 0.05])
    c.draw.line((5, 122, 122, 122), DIM)
    c.spark(ups, 5, 88, 117, 33, PINK, top)
    c.spark(downs, 5, 88, 117, 33, BLUE, top)
    return c.image


def draw_torrents(d: dict[str, Any]) -> Image.Image:
    c, t = Canvas(), d.get("torrents")
    if not t:
        c.empty("torrents", "no qbittorrent yet", "add it in ha")
        return c.image
    note = f"{t['active']} on" if t["active"] is not None else ""
    return _two_speeds(c, "torrents", t["down"], t["up"], d["torrent_history"], note)


def draw_network(d: dict[str, Any]) -> Image.Image:
    c, n = Canvas(), d.get("network")
    if not n:
        c.empty("internet", "no router stats", "add upnp/igd")
        return c.image
    return _two_speeds(c, "internet", n["down"], n["up"], d["network_history"], "")


def draw_upnext(d: dict[str, Any]) -> Image.Image:
    c, events = Canvas(), d["events"]
    if not events:
        c.empty("up next", "nothing this week", "sonarr + radarr")
        return c.image
    c.title("up next")
    today = d["now"].date()
    for index, event in enumerate(events[:3]):
        y = 42 + index * 33
        days = (event["day"] - today).days
        when = "today" if days <= 0 else "tomorrow" if days == 1 else f"{event['day']:%a}".lower()
        c.text((5, y), event["title"].lower(), c.biggest(event["title"].lower(), ace, 118, 12, 9), WHITE, width=118)
        c.text((5, y + 13), when, mono(11), BLUE if days <= 0 else PINK)
        c.text((123, y + 13), event["sub"].lower(), mono(11), GREY, "rs", 60)
    return c.image


def draw_guests(d: dict[str, Any]) -> Image.Image:
    c, guests = Canvas(), d["guests"]
    if not guests:
        c.empty("guests", "no vms yet", "add proxmox ve")
        return c.image
    c.title("guests")
    up = sum(g["up"] for g in guests)
    c.text((123, 19), f"{up}/{len(guests)}", ace(12), BLUE if up == len(guests) else PINK, "rs")
    room = 7 if len(guests) <= 7 else 6
    for index, guest in enumerate(guests[:room]):
        y = 40 + index * 13
        color = BLUE if guest["up"] else PINK
        if guest["up"]:
            c.draw.rectangle((6, y - 7, 11, y - 2), color)
        else:
            c.draw.rectangle((6, y - 7, 11, y - 2), outline=color)
        c.text((18, y), guest["name"].lower(), mono(11), WHITE if guest["up"] else GREY, width=105)
    if len(guests) > room:
        c.text((18, 40 + room * 13), f"+{len(guests) - room} more", mono(11), GREY)
    return c.image


def draw_photos(d: dict[str, Any]) -> Image.Image:
    c, p = Canvas(), d.get("photos")
    if not p:
        c.empty("immich", "no photos yet", "add immich")
        return c.image
    c.title("immich")
    for y, value, label, color in ((53, p["photos"], "photos", WHITE), (92, p["videos"], "videos", WHITE)):
        text = "?" if value is None else f"{value:,.0f}"
        c.text((5, y), text, c.biggest(text, ace, 118, 24), color)
        c.text((5, y + 12), label, mono(11), PINK)
    if p["disk"] is not None:
        c.bar(5, 115, 84, p["disk"] / 100, PINK if p["disk"] >= 85 else BLUE)
        c.text((123, 121), f"{p['disk']:.0f}%", mono(11), WHITE, "rs")
    return c.image


def draw_cat(d: dict[str, Any]) -> Image.Image:
    c = Canvas()
    trouble = d["trouble"]
    c.cat((10, 4, 118, 92), PINK if trouble else WHITE)
    if trouble:
        c.text((64, 107), trouble[0][0].lower(), mono(11), WHITE, "ms", 122)
        more = len(trouble) - 1
        c.text((64, 121), trouble[0][1] + (f" +{more}" if more else ""), mono(11), PINK, "ms")
    else:
        c.text((64, 107), "de4d.lol", ace(15), WHITE, "ms")
        c.text((64, 121), "powered by hate", mono(11), PINK, "ms")
    return c.image


def draw_newyear(d: dict[str, Any]) -> Image.Image:
    c, now = Canvas(), d["now"]
    if now.month == 1 and now.day == 1:
        c.cat((24, 4, 104, 62))
        c.text((64, 96), str(now.year), ace(34), PINK, "ms")
        c.text((64, 115), "happy new year", mono(12), WHITE, "ms")
        return c.image
    # Whole minutes, rounded up, so it reads zero only at midnight.
    end = now.replace(year=now.year + 1, month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
    left = int(((end - now).total_seconds() + 59) // 60)
    days, hours, minutes = left // 1440, left // 60 % 24, left % 60
    c.title(str(now.year + 1))
    c.text((123, 19), "in", mono(12), GREY, "rs")
    big, unit = (str(days), "day" if days == 1 else "days") if days else (f"{hours}:{minutes:02d}", "to go")
    c.text((64, 78), big, c.biggest(big, ace, 112, 50), WHITE, "ms")
    c.text((64, 96), unit, mono(13), PINK, "ms")
    if days:
        c.text((64, 119), f"{hours}h {minutes:02d}m", ace(14), BLUE, "ms")
    return c.image


def draw_bigclock(d: dict[str, Any], tile: int) -> Image.Image:
    c, now = Canvas(), d["now"]
    digits = f"{_hour(now):>2}{now.minute:02d}"
    if tile == 2:
        c.cat((14, 6, 114, 84))
        c.text((64, 103), f"{now:%a} {now:%b} {now.day}".lower(), mono(13), PINK, "ms")
        c.text((64, 121), _half(now), ace(14), BLUE, "ms")
        return c.image
    digit = digits[tile if tile < 2 else tile - 1]
    c.dots(4, 4, 123, 123)
    if digit.strip():
        c.text((64, 65), digit, ace(104), WHITE, "mm")
    return c.image


_ONES = (
    "twelve one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen"
).split()
_TENS = ("", "", "twenty", "thirty", "forty", "fifty")


def _words(now: datetime) -> list[str]:
    """Five screens of words. An empty one gets the cat."""
    hour, minute = _ONES[now.hour % 12], now.minute
    if minute == 0:
        rest = ["o'clock", ""]
    elif minute < 10:
        rest = ["oh", _ONES[minute]]
    elif minute < 20:
        rest = [_ONES[minute], ""]
    else:
        rest = [_TENS[minute // 10], _ONES[minute % 10] if minute % 10 else ""]
    return ["it's", hour, *rest, _half(now)]


def draw_wordclock(d: dict[str, Any], tile: int) -> Image.Image:
    c, word = Canvas(), _words(d["now"])[tile]
    if not word:
        c.cat((8, 10, 120, 118))
        return c.image
    color = {0: PINK, 1: WHITE, 4: BLUE}.get(tile, WHITE)
    c.text((64, 66), word, c.biggest(word, ace, 116, 44), color, "mm")
    if tile in (1, 2, 3):
        for x in range(8, 120, 4):
            c.draw.rectangle((x, 100, x + 1, 101), PINK)
    return c.image


# 5x7 digits, one string per row.
_DIGITS = {
    "0": "01110 10001 10011 10101 11001 10001 01110",
    "1": "00100 01100 00100 00100 00100 00100 01110",
    "2": "01110 10001 00001 00110 01000 10000 11111",
    "3": "11110 00001 00001 01110 00001 00001 11110",
    "4": "00010 00110 01010 10010 11111 00010 00010",
    "5": "11111 10000 11110 00001 00001 10001 01110",
    "6": "00110 01000 10000 11110 10001 10001 01110",
    "7": "11111 00001 00010 00100 01000 01000 01000",
    "8": "01110 10001 10001 01110 10001 10001 01110",
    "9": "01110 10001 10001 01111 00001 00010 01100",
    " ": "00000 00000 00000 00000 00000 00000 00000",
}


def draw_dotclock(d: dict[str, Any], tile: int) -> Image.Image:
    c, now = Canvas(), d["now"]
    if tile == 2:
        for y in (47, 79):
            c.draw.rectangle((58, y - 6, 69, y + 5), PINK)
        c.text((64, 119), f"{now:%a} {now.day}".lower(), mono(13), GREY, "ms")
        return c.image
    digits = f"{_hour(now):>2}{now.minute:02d}"
    digit = digits[tile if tile < 2 else tile - 1]
    color = PINK if tile < 2 else BLUE
    for row, line in enumerate(_DIGITS[digit].split()):
        for column, on in enumerate(line):
            x, y = 22 + column * 17, 6 + row * 17
            if on == "1":
                c.draw.rectangle((x, y, x + 13, y + 13), color)
            else:
                c.draw.rectangle((x + 5, y + 5, x + 8, y + 8), DIM)
    return c.image


def _dial(share: float, label: str, unit: str, color) -> Image.Image:
    """A ring that fills up, drawn large then shrunk so it's smooth."""
    big = Image.new("RGB", (S * 4, S * 4), BLACK)
    draw = ImageDraw.Draw(big)
    ring = (24, 24, S * 4 - 24, S * 4 - 24)
    draw.arc(ring, 0, 360, DIM, 28)
    if share > 0:
        draw.arc(ring, -90, -90 + 360 * share, color, 28)
    c = Canvas(big.resize((S, S), Image.Resampling.LANCZOS))
    c.text((64, 60), label, c.biggest(label, ace, 74, 40), WHITE, "mm")
    c.text((64, 95), unit, mono(11), color, "ms")
    return c.image


def draw_dialclock(d: dict[str, Any], tile: int) -> Image.Image:
    now = d["now"]
    if tile == 0:
        return _dial((now.hour % 12 + now.minute / 60) / 12, _hour(now), _half(now), PINK)
    if tile == 1:
        return _dial(now.minute / 60, f"{now.minute:02d}", "min", BLUE)
    if tile == 3:
        share = (now.hour * 60 + now.minute) / 1440
        return _dial(share, f"{int(share * 100)}%", "of day", PINK)
    if tile == 4:
        first = now.replace(month=1, day=1)
        length = (first.replace(year=now.year + 1) - first).days
        share = now.timetuple().tm_yday / length
        return _dial(share, f"{int(share * 100)}%", "of year", BLUE)
    # A plain analog face in the middle.
    big = Image.new("RGB", (S * 4, S * 4), BLACK)
    draw = ImageDraw.Draw(big)
    mid = S * 2

    def spot(turn: float, reach: float) -> tuple[float, float]:
        angle = turn * 2 * math.pi
        return mid + math.sin(angle) * reach, mid - math.cos(angle) * reach

    for hour in range(12):
        x, y = spot(hour / 12, 226)
        size = 14 if hour % 3 == 0 else 8
        draw.rectangle((x - size, y - size, x + size, y + size), PINK)
    for turn, reach, width, color in (
        ((now.hour % 12 + now.minute / 60) / 12, 118, 26, WHITE),
        (now.minute / 60, 184, 16, BLUE),
    ):
        x, y = spot(turn, reach)
        draw.line((mid, mid, x, y), fill=color, width=width)
        draw.ellipse((x - width / 2, y - width / 2, x + width / 2, y + width / 2), color)
    draw.ellipse((mid - 20, mid - 20, mid + 20, mid + 20), WHITE)
    return big.resize((S, S), Image.Resampling.LANCZOS)


def draw_binaryclock(d: dict[str, Any], tile: int) -> Image.Image:
    c, now = Canvas(), d["now"]
    if tile == 2:
        c.cat((14, 6, 114, 84))
        c.text((64, 105), "8 4 2 1", mono(13), GREY, "ms")
        c.text((64, 121), "top to bottom", mono(11), PINK, "ms")
        return c.image
    digits = f"{now.hour % 12 or 12:02d}{now.minute:02d}"
    value = int(digits[tile if tile < 2 else tile - 1])
    color = PINK if tile < 2 else BLUE
    for row, bit in enumerate((8, 4, 2, 1)):
        y = 6 + row * 30
        if value & bit:
            c.draw.rectangle((36, y, 91, y + 23), color)
        else:
            c.draw.rectangle((36, y, 91, y + 23), outline=DIM, width=2)
    return c.image


def render(key: str, tile: int, data: dict[str, Any]) -> bytes:
    if key.startswith("cs"):
        from . import cs2  # noqa: PLC0415 - it draws with the tools above

        image = cs2.draw(key, tile, data["cs2"])
        if isinstance(image, list):
            return animate(image, cs2.BEAT)
    elif SCREENS[key][1] > 1:
        image = globals()[f"draw_{key}"](data, tile)
    else:
        image = globals()[f"draw_{key}"](data)
    out = BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


# --- what Home Assistant knows ---------------------------------------------


def _number(state: State | None) -> float | None:
    try:
        return float(state.state) if state else None
    except ValueError:
        return None


class Live:
    """Collects the numbers. Finds sensors by what they are, not their names."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.torrent_history: deque[tuple[float, float]] = deque(maxlen=60)
        self.network_history: deque[tuple[float, float]] = deque(maxlen=60)
        self._art: tuple[str, bytes | None] = ("", None)
        self._events: tuple[float, list[dict[str, Any]]] = (0.0, [])

    def _entities(self, platform: str, *kinds: str) -> list[tuple[str, er.RegistryEntry]]:
        """Enabled entities of an integration whose unique id ends with a kind."""
        found = []
        for entry in er.async_get(self.hass).entities.values():
            if entry.platform != platform or entry.disabled_by:
                continue
            for kind in kinds:
                # Whole words only: "inactive_torrents" is not "active_torrents".
                uid = str(entry.unique_id)
                before = uid.removesuffix(kind)[-1:] if uid.endswith(kind) else "x"
                if entry.translation_key == kind or not before.isalnum():
                    found.append((kind, entry))
                    break
        return found

    def _first(self, platform: str, kind: str) -> State | None:
        for _, entry in self._entities(platform, kind):
            return self.hass.states.get(entry.entity_id)
        return None

    def _device_name(self, entry: er.RegistryEntry) -> str:
        device = dr.async_get(self.hass).async_get(entry.device_id or "")
        return (device and (device.name_by_user or device.name)) or entry.entity_id

    def _rate(self, state: State | None) -> float | None:
        value = _number(state)
        if value is None or state is None:
            return None
        return value * _RATE.get(str(state.attributes.get("unit_of_measurement")), 1.0)

    def _torrents(self) -> dict[str, Any] | None:
        down = self._first("qbittorrent", "download_speed")
        up = self._first("qbittorrent", "upload_speed")
        if down is None and up is None:
            return None
        active = _number(self._first("qbittorrent", "active_torrents"))
        return {
            "down": self._rate(down),
            "up": self._rate(up),
            "active": None if active is None else int(active),
        }

    def _network(self) -> dict[str, Any] | None:
        speeds: dict[str, float | None] = {}
        for entry in er.async_get(self.hass).entities.values():
            if entry.platform != "upnp" or entry.disabled_by:
                continue
            for part, way in (("KiB/sec_received", "down"), ("KiB/sec_sent", "up")):
                if part in str(entry.unique_id) and way not in speeds:
                    speeds[way] = self._rate(self.hass.states.get(entry.entity_id))
        return {"down": None, "up": None, **speeds} if speeds else None

    def _nodes(self) -> list[dict[str, Any]]:
        kinds = ("node_cpu", "node_memory_percentage", "node_status")
        nodes: dict[str, dict[str, Any]] = {}
        for kind, entry in self._entities("proxmoxve", *kinds):
            node = nodes.setdefault(
                entry.device_id or entry.entity_id,
                {"name": self._device_name(entry), "up": True, "cpu": None, "ram": None},
            )
            state = self.hass.states.get(entry.entity_id)
            if kind == "node_status":
                if entry.domain == "sensor" and state:
                    node["up"] = state.state not in ("offline", "unavailable")
            else:
                node["cpu" if kind == "node_cpu" else "ram"] = _number(state)
        for node in nodes.values():
            node["name"] = node["name"].removeprefix("Node ")
        return sorted(nodes.values(), key=lambda n: n["name"].lower())

    def _disk(self) -> dict[str, Any] | None:
        """The fullest storage, which is the one worth knowing about."""
        disks = []
        for _, entry in self._entities("proxmoxve", "storage_used_percentage"):
            used = _number(self.hass.states.get(entry.entity_id))
            if used is not None:
                name = self._device_name(entry).removeprefix("Storage ")
                disks.append({"name": name, "used": used})
        return max(disks, key=lambda disk: disk["used"], default=None)

    def _guests(self) -> list[dict[str, Any]]:
        guests: dict[str, dict[str, Any]] = {}
        for _, entry in self._entities("proxmoxve", "container_status", "vm_status"):
            state = self.hass.states.get(entry.entity_id)
            guests[entry.device_id or entry.entity_id] = {
                "name": self._device_name(entry),
                "up": bool(state and state.state in ("running", "on")),
            }
        return sorted(guests.values(), key=lambda g: (g["up"], g["name"].lower()))

    def _photos(self) -> dict[str, Any] | None:
        photos = self._first("immich", "photos_count")
        videos = self._first("immich", "videos_count")
        disk = self._first("immich", "disk_usage")
        if photos is None and videos is None and disk is None:
            return None
        return {"photos": _number(photos), "videos": _number(videos), "disk": _number(disk)}

    def _weather(self) -> dict[str, str] | None:
        for state in self.hass.states.async_all("weather"):
            temp = state.attributes.get("temperature")
            if temp is not None and state.state not in ("unavailable", "unknown"):
                word = _WEATHER.get(state.state, state.state)
                return {"temp": f"{round(temp)}°", "state": word}
        return None

    async def _playing(self) -> dict[str, Any] | None:
        registry = er.async_get(self.hass)
        found = []
        for state in self.hass.states.async_all("media_player"):
            if state.state in ("playing", "paused") and state.attributes.get("media_title"):
                entry = registry.async_get(state.entity_id)
                jellyfin = bool(entry and entry.platform == "jellyfin")
                found.append(((state.state != "playing", not jellyfin, state.entity_id), state))
        if not found:
            return None
        state = min(found, key=lambda pair: pair[0])[1]
        a = state.attributes
        title, sub = str(a["media_title"]), str(a.get("media_artist") or "")
        if a.get("media_series_title"):
            season, episode = a.get("media_season"), a.get("media_episode")
            numbers = f"s{int(season):02d}e{int(episode):02d} " if str(season).isdigit() and str(episode).isdigit() else ""
            title, sub = str(a["media_series_title"]), numbers + title
        share = None
        length, position = a.get("media_duration"), a.get("media_position")
        if length and position is not None:
            since = a.get("media_position_updated_at")
            if state.state == "playing" and isinstance(since, datetime):
                position += (dt_util.utcnow() - since).total_seconds()
            share = position / length
        return {
            "title": title,
            "sub": sub or ("paused" if state.state == "paused" else "playing"),
            "share": share,
            "paused": state.state == "paused",
            "art": await self._picture(state),
        }

    async def _picture(self, state: State) -> bytes | None:
        link = str(state.attributes.get("entity_picture") or "")
        if not link:
            return None
        if self._art[0] != link:
            art = None
            component = self.hass.data.get("media_player")
            entity = component.get_entity(state.entity_id) if component else None
            if entity:
                try:
                    art, _ = await entity.async_get_media_image()
                    if art:
                        await self.hass.async_add_executor_job(_check, art)
                except Exception:  # noqa: BLE001 - no art is fine, a crash isn't
                    art = None
            if art is None:
                return None
            self._art = (link, art)
        return self._art[1]

    async def _upcoming(self, now: datetime) -> list[dict[str, Any]]:
        """The next week from the Sonarr and Radarr calendars."""
        if self._events[0] > time.monotonic():
            return [e for e in self._events[1] if e["end"] > now]
        ids = [
            entry.entity_id
            for entry in er.async_get(self.hass).entities.values()
            if entry.platform in ("sonarr", "radarr")
            and entry.domain == "calendar"
            and not entry.disabled_by
        ]
        events = []
        if ids:
            try:
                answer = await self.hass.services.async_call(
                    "calendar",
                    "get_events",
                    {
                        "entity_id": ids,
                        "start_date_time": now.isoformat(),
                        "end_date_time": (now + timedelta(days=7)).isoformat(),
                    },
                    blocking=True,
                    return_response=True,
                )
            except Exception:  # noqa: BLE001 - try again next time
                answer = {}
            for calendar in (answer or {}).values():
                for event in calendar.get("events", []):
                    start = dt_util.parse_datetime(str(event["start"]))
                    end = dt_util.parse_datetime(str(event["end"]))
                    if start is None:  # an all-day event
                        day = dt_util.parse_date(str(event["start"]))
                        if day is None:
                            continue
                        start = dt_util.start_of_local_day(day)
                        end = start + timedelta(days=1)
                    start = dt_util.as_local(start)
                    parts = str(event.get("summary") or "?").split(" - ")
                    code = next((p for p in parts[1:] if p[:1] == "S" and p[1:3].isdigit()), "")
                    events.append(
                        {
                            "title": parts[0],
                            "sub": code or "movie",
                            "day": start.date(),
                            "start": start,
                            "end": dt_util.as_local(end or start),
                        }
                    )
            events.sort(key=lambda event: event["start"])
        self._events = (time.monotonic() + (900 if events else 120), events)
        return events

    def sample(self) -> None:
        """Remember speeds for the little graphs."""
        for data, history in (
            (self._torrents(), self.torrent_history),
            (self._network(), self.network_history),
        ):
            if data:
                history.append((data["down"] or 0.0, data["up"] or 0.0))

    async def collect(self, key: str) -> dict[str, Any]:
        """Everything one screen needs, read fresh."""
        now = dt_util.now()
        data: dict[str, Any] = {"now": now}
        if key == "clock":
            data["weather"] = self._weather()
        elif key == "playing":
            data["playing"] = await self._playing()
        elif key == "servers":
            data |= {"nodes": self._nodes(), "disk": self._disk()}
        elif key == "torrents":
            data |= {"torrents": self._torrents(), "torrent_history": list(self.torrent_history)}
        elif key == "network":
            data |= {"network": self._network(), "network_history": list(self.network_history)}
        elif key == "upnext":
            data["events"] = await self._upcoming(now)
        elif key == "guests":
            data["guests"] = self._guests()
        elif key == "photos":
            data["photos"] = self._photos()
        elif key == "cat":
            trouble = [(n["name"], "is down") for n in self._nodes() if not n["up"]]
            disk = self._disk()
            if disk and disk["used"] >= 85:
                trouble.append((disk["name"], f"{disk['used']:.0f}% full"))
            data["trouble"] = trouble
        return data


def _check(art: bytes) -> None:
    with Image.open(BytesIO(art)) as image:
        image.verify()
