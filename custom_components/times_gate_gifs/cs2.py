"""CS2: the match you're in, straight from the game, and your Leetify profile.

While you play, the game posts its state here (Valve's Game State Integration).
Otherwise the numbers come from Leetify's public API. Its guidelines ask apps to
credit it, not to store replies and not to rework its metrics, so replies stay in
memory, ratings are shown as sent, and the screens say where they came from.
"""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
import re
import time
from typing import Any

import aiohttp
from PIL import Image

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util

from .live import BLUE, DIM, GREY, PINK, WHITE, Canvas, ace, mono

LEETIFY = "https://api-public.cs-prod.leetify.com"
STEAM_ID = re.compile(r"7656119\d{10}")
VANITY = re.compile(r"steamcommunity\.com/id/([A-Za-z0-9_-]{2,32})")
FRESH = 50  # The game checks in every 20 seconds; after this it's closed.
KEEP = 1800
RETRY = 300  # While Leetify is still working through a match you just finished.
GIVE_UP = 7200
MODES = ("competitive", "premier", "scrimcomp2v2")  # Not casual, deathmatch and so on.
DAY_STARTS = 6  # So a session past midnight counts as one evening.
PREMIER = "11"
# The average player in each Premier band. The API doesn't send these: they're read off
# Leetify's profile pages (December 2026), except time to damage, which is from its data
# library (November 2026).
AVERAGES = (
    (5000, {"aim": 46, "utility": 51, "ttd": 640, "strafe": 71, "crosshair": 9.76,
            "headshot": 17, "spray": 30, "accuracy": 31}),
    (10000, {"aim": 58, "utility": 56, "ttd": 611, "strafe": 75, "crosshair": 9.15,
             "headshot": 18, "spray": 32, "accuracy": 32}),
    (15000, {"aim": 69, "utility": 58, "ttd": 584, "strafe": 78, "crosshair": 8.65,
             "headshot": 20, "spray": 33, "accuracy": 33}),
    (20000, {"aim": 79, "utility": 61, "ttd": 559, "strafe": 79, "crosshair": 8.13,
             "headshot": 22, "spray": 34, "accuracy": 35}),
)
# What the skill screen flips through: the empty and full ends of its bar, and how the
# number is written. Where the full end is the smaller number, lower is better.
SKILLS = {
    "aim": (0, 100, "{:.0f}"),
    "utility": (0, 100, "{:.0f}"),
    "ttd": (800, 400, "{:.0f}ms"),
    "strafe": (40, 100, "{:.0f}%"),
    "crosshair": (15, 5, "{:.1f}°"),
    "headshot": (0, 40, "{:.0f}%"),
    "spray": (10, 50, "{:.0f}%"),
    "accuracy": (10, 50, "{:.0f}%"),
}
ROW = 27
FLIP = 10  # Seconds each page of skills stays up.

def _int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _map(name: Any) -> str:
    name = str(name or "?").rsplit("/", 1)[-1]
    return re.sub(r"^(de|cs|ar|gd|dz)_", "", name).replace("_", " ").lower()[:24]


def _when(value: Any) -> float:
    """Leetify's time for a match, in seconds. 0 if there isn't one."""
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _day_start(now: datetime) -> float:
    start = now.replace(hour=DAY_STARTS, minute=0, second=0, microsecond=0)
    return (start if start <= now else start - timedelta(days=1)).timestamp()


class Cs2:
    """Holds the live match and the Leetify profile."""

    def __init__(
        self,
        hass: HomeAssistant,
        save: Callable[[], Awaitable[None]],
        redraw: Callable[[], Awaitable[None]],
    ) -> None:
        self.hass = hass
        self._save = save
        self._redraw = redraw
        self.steam_id = ""
        self.token = ""
        self.key = ""  # Leetify API key
        self.results: list[dict[str, Any]] = []  # finished matches seen here
        self.match: dict[str, Any] | None = None
        self.seen = 0.0
        self.profile: dict[str, Any] | None = None
        self.last: dict[str, Any] | None = None
        self.problem = ""
        self._due = 0.0
        self._task: asyncio.Task[None] | None = None
        self._drawing = False
        self._dirty = False

    # --- stored settings ---

    def dump(self) -> dict[str, Any]:
        return {
            "steam_id": self.steam_id,
            "token": self.token,
            "key": self.key,
            "results": self.results,
        }

    def load(self, data: dict[str, Any]) -> None:
        self.steam_id = data.get("steam_id", "")
        self.token = data.get("token", "")
        self.key = data.get("key", "")
        self.results = data.get("results", [])

    async def set_player(self, text: str) -> str | None:
        """Take a Steam64 ID or a profile link. Returns what's wrong, if anything."""
        text = text.strip()
        found = STEAM_ID.search(text)
        steam_id = found[0] if found else ""
        if not steam_id and (vanity := VANITY.search(text)):
            try:
                async with async_get_clientsession(self.hass).get(
                    f"https://steamcommunity.com/id/{vanity[1]}/?xml=1",
                    timeout=aiohttp.ClientTimeout(total=10),
                ) as response:
                    page = await response.text()
            except (aiohttp.ClientError, TimeoutError):
                return "Couldn't reach Steam. Try your 17-digit Steam ID instead."
            match = re.search(r"<steamID64>(\d{17})</steamID64>", page)
            steam_id = match[1] if match else ""
        if text and not steam_id:
            return "That isn't a Steam profile link or a 17-digit Steam ID."
        if steam_id != self.steam_id:
            self._player_changed(steam_id)
            await self._save()
        return None

    async def set_key(self, key: str) -> str | None:
        """Take a Leetify API key, after asking Leetify if it's any good."""
        key = key.strip()
        if key:
            if not re.fullmatch(r"[\x21-\x7e]{8,200}", key):
                return "That doesn't look like an API key."
            try:
                async with async_get_clientsession(self.hass).get(
                    f"{LEETIFY}/api-key/validate",
                    headers={"Authorization": f"Bearer {key}"},
                    timeout=aiohttp.ClientTimeout(total=15),
                ) as response:
                    if response.status in (401, 403):
                        return "Leetify says that key isn't valid."
            except (aiohttp.ClientError, TimeoutError):
                pass  # Can't tell right now; the screens will say if it's wrong.
        self.key = key
        self._player_changed(self.steam_id)
        await self._save()
        return None

    def _player_changed(self, steam_id: str) -> None:
        self.steam_id = steam_id
        self.profile = self.last = None
        self.problem = ""
        self._due = 0.0

    # --- from the game ---

    @property
    def live(self) -> bool:
        return self.match is not None and time.monotonic() - self.seen < FRESH

    async def receive(self, data: dict[str, Any]) -> None:
        """One update from the game."""
        self.seen = time.monotonic()
        me = str(_dict(data.get("provider")).get("steamid") or "")
        game, player = _dict(data.get("map")), _dict(data.get("player"))
        if STEAM_ID.fullmatch(me) and not self.steam_id:
            self._player_changed(me)
            await self._save()
        if not game:
            if self.match is not None:
                self.match = None
                self._request_redraw()
            return
        before = self.match
        old = before or {}
        fresh_map = old.get("map") != _map(game.get("name")) or (
            old.get("over") and game.get("phase") != "gameover"
        )
        if fresh_map:
            old = {}
        # After you die the game describes whoever you're watching instead.
        mine = bool(me) and str(player.get("steamid") or "") == me
        stats, state = _dict(player.get("match_stats")), _dict(player.get("state"))
        team = player.get("team") if mine and player.get("team") else old.get("team")
        ct = _int(_dict(game.get("team_ct")).get("score"))
        t = _int(_dict(game.get("team_t")).get("score"))
        turn = _dict(data.get("round"))
        match = {
            "map": _map(game.get("name")),
            "mode": str(game.get("mode") or ""),
            "phase": str(game.get("phase") or ""),
            "over": game.get("phase") == "gameover",
            "team": team,
            "us": t if team == "T" else ct,
            "them": ct if team == "T" else t,
            "round": _int(game.get("round")) + 1,
            "turn": str(turn.get("phase") or ""),
            "bomb": str(turn.get("bomb") or ""),
            "alive": _int(state.get("health")) > 0 if mine else False,
        }
        match["before"] = (
            old.get("before", (ct, t)) if match["turn"] == "over" else (ct, t)
        )
        match["result"] = _result(match, turn.get("win_team"), (ct, t), old)
        for key in ("kills", "assists", "deaths", "mvps"):
            match[key] = _int(stats.get(key)) if mine and stats else old.get(key, 0)
        for key in ("money", "round_kills", "equip_value"):
            match[key] = _int(state.get(key)) if mine and state else old.get(key, 0)
        self.match = match
        if (
            match["over"]
            and not old.get("over")
            and before is not None
            and not fresh_map
            and match["mode"] in MODES
        ):
            self.results = [
                *self.results[-29:],
                {
                    **{k: match[k] for k in ("map", "us", "them", "kills", "assists", "deaths")},
                    "at": time.time(),
                },
            ]
            # Leetify needs a few minutes to work through the demo.
            self._due = time.monotonic() + RETRY
            await self._save()
        if match != before:
            self._request_redraw()

    def _request_redraw(self) -> None:
        """Redraw soon, at most every few seconds however chatty the game is."""
        self._dirty = True
        if not self._drawing:
            self._drawing = True
            self.hass.async_create_background_task(self._draw_loop(), "times_gate_cs2")

    async def _draw_loop(self) -> None:
        try:
            while self._dirty:
                self._dirty = False
                await self._redraw()
                await asyncio.sleep(1.5)
        finally:
            self._drawing = False

    # --- from Leetify ---

    def _refresh(self) -> None:
        if not self.steam_id or time.monotonic() < self._due:
            return
        if self._task and not self._task.done():
            return
        self._task = self.hass.async_create_background_task(
            self._fetch(self.steam_id), "times_gate_leetify"
        )

    async def _fetch(self, steam_id: str) -> None:
        self._due = time.monotonic() + KEEP
        try:
            profile = await self._get("/v3/profile", steam_id)
            await asyncio.sleep(1.1)  # Their limits aren't published, so go easy.
            matches = await self._get("/v3/profile/matches", steam_id)
        except PermissionError:
            profile, matches = None, []
            self.problem = "bad leetify key" if self.key else "needs leetify key"
        except LookupError:
            profile, matches, self.problem = None, [], "not on leetify"
        except (aiohttp.ClientError, TimeoutError, ValueError):
            self._due = time.monotonic() + 300
            self.problem = "can't reach leetify"
            return
        else:
            self.problem = ""
        if steam_id != self.steam_id:
            return
        self.profile = profile if isinstance(profile, dict) else None
        self.last = self._line(matches, steam_id)
        waiting = self._missing()
        if waiting and time.time() - waiting[-1]["at"] < GIVE_UP:
            self._due = time.monotonic() + RETRY

    async def _get(self, path: str, steam_id: str) -> Any:
        async with async_get_clientsession(self.hass).get(
            LEETIFY + path,
            params={"steam64_id": steam_id},
            headers={
                "Accept": "application/json",
                **({"Authorization": f"Bearer {self.key}"} if self.key else {}),
            },
            timeout=aiohttp.ClientTimeout(total=20),
        ) as response:
            if 400 <= response.status < 500 and response.status != 429:
                # Whatever the code, a missing or bad key is explained in words.
                words = (await response.text())[:500].lower()
                if response.status in (401, 403) or "api key" in words:
                    raise PermissionError
                if response.status == 404:
                    raise LookupError
            response.raise_for_status()
            return await response.json(content_type=None)

    @staticmethod
    def _line(matches: Any, steam_id: str) -> dict[str, Any] | None:
        """Your row in your newest match."""
        rows = [m for m in matches if isinstance(m, dict)] if isinstance(matches, list) else []
        for match in sorted(rows, key=lambda m: str(m.get("finished_at")), reverse=True):
            for stats in match.get("stats") or []:
                if str(stats.get("steam64_id")) == steam_id:
                    return {
                        "map": _map(match.get("map_name")),
                        "us": _int(stats.get("rounds_won")),
                        "them": _int(stats.get("rounds_lost")),
                        "kills": _int(stats.get("total_kills")),
                        "assists": _int(stats.get("total_assists")),
                        "deaths": _int(stats.get("total_deaths")),
                        "adr": stats.get("dpr"),
                        "at": _when(match.get("finished_at")),
                    }
        return None

    def _recent(self) -> list[dict[str, Any]]:
        """Leetify's list of your matches, oldest first."""
        rows = (self.profile or {}).get("recent_matches") or []
        return sorted(
            (m for m in rows if isinstance(m, dict)), key=lambda m: _when(m.get("finished_at"))
        )

    def _missing(self) -> list[dict[str, Any]]:
        """Matches seen here that Leetify doesn't have, or not yet."""
        known = [
            (_when(m.get("finished_at")), _map(m.get("map_name")), m.get("score"))
            for m in self._recent()
        ]
        if self.last:
            known.append((self.last["at"], self.last["map"], [self.last["us"], self.last["them"]]))

        def has(row: dict[str, Any]) -> bool:
            score = sorted((row["us"], row["them"]))
            return any(
                abs(at - row["at"]) < 600
                or (
                    abs(at - row["at"]) < 10800
                    and where == row["map"]
                    and isinstance(points, list)
                    and sorted(map(_int, points)) == score
                )
                for at, where, points in known
            )

        return [row for row in self.results if row.get("at") and not has(row)]

    def data(self) -> dict[str, Any]:
        """Everything the screens draw."""
        self._refresh()
        profile = self.profile or {}
        recent, missing = self._recent(), self._missing()
        # Your Premier rating after each match that has one.
        rated = [
            (_when(m.get("finished_at")), _int(m.get("rank")))
            for m in recent
            if str(m.get("rank_type")) == PREMIER and _int(m.get("rank")) > 0
        ]
        ranks = [rating for _, rating in rated]
        if profile:
            games = sorted(
                [(_when(m.get("finished_at")), str(m.get("outcome"))) for m in recent]
                + [(row["at"], _outcome(row)) for row in missing]
            )
        else:
            games = [(row.get("at") or 0.0, _outcome(row)) for row in self.results]
        last = self.last or (self.results[-1] if self.results else None)
        if missing and (not last or missing[-1]["at"] > (last.get("at") or 0)):
            last = missing[-1]
        now = dt_util.now()
        return {
            "live": self.match if self.live else None,
            "known": bool(self.steam_id),
            "loading": bool(self.steam_id) and not profile and not self.problem,
            "problem": self.problem,
            "leetify": bool(profile),
            "premier": _dict(profile.get("ranks")).get("premier") or (ranks[-1] if ranks else None),
            "history": ranks[-30:],
            "change": ranks[-1] - ranks[-2] if len(ranks) > 1 else None,
            "rating": _dict(profile.get("rating")),
            "stats": _dict(profile.get("stats")),
            "winrate": profile.get("winrate"),
            "total": profile.get("total_matches"),
            "last": last,
            "form": [outcome for _, outcome in games][-10:],
            "today": _today(games, rated, now),
        }


def _today(
    games: list[tuple[float, str]], rated: list[tuple[float, int]], now: datetime
) -> dict[str, Any] | None:
    """Your record since this morning, and what it did to your rating."""
    start = _day_start(now)
    outcomes = [outcome for at, outcome in games if at >= start]
    if not outcomes:
        return None
    before = [rating for at, rating in rated if at < start]
    after = [rating for at, rating in rated if at >= start]
    return {
        "name": "today" if DAY_STARTS <= now.hour < 18 else "tonight",
        "won": outcomes.count("win"),
        "lost": outcomes.count("loss"),
        "tied": outcomes.count("tie"),
        "change": after[-1] - before[-1] if before and after else None,
    }


def _result(
    match: dict[str, Any], winner: Any, now: tuple[int, int], old: dict[str, Any]
) -> str:
    """How the round went for you. Kept through buy time, so there's time to see it."""
    if match["turn"] == "freezetime":
        return old.get("result", "")
    if match["turn"] != "over":
        return ""
    if winner not in ("CT", "T"):
        # The game didn't say, so see whose score went up.
        ct, t = match["before"]
        winner = "CT" if now[0] > ct else "T" if now[1] > t else None
    if winner and match["team"]:
        return "won" if winner == match["team"] else "lost"
    return old.get("result") or "over"


def _outcome(row: dict[str, Any]) -> str:
    return "win" if row["us"] > row["them"] else "loss" if row["us"] < row["them"] else "tie"


def _skills(d: dict[str, Any]) -> dict[str, float]:
    """The numbers for the skill screen, leaving out any Leetify didn't send."""
    stats = d["stats"]
    strafe = next(
        (v for k, v in stats.items() if re.match("counter_strafing.*good.*ratio", k)), None
    )
    found = {
        "aim": d["rating"].get("aim"),
        "utility": d["rating"].get("utility"),
        "ttd": stats.get("reaction_time_ms") or None,
        "strafe": strafe,
        "crosshair": stats.get("preaim") or None,
        "headshot": stats.get("accuracy_head"),
        "spray": stats.get("spray_accuracy"),
        "accuracy": stats.get("accuracy_enemy_spotted"),
    }
    return {k: v for k, v in found.items() if isinstance(v, (int, float))}


def _share(key: str, value: float) -> float:
    """How full a skill's bar is, from 0 to 1."""
    empty, full, _ = SKILLS[key]
    return max(0.0, min(1.0, (value - empty) / (full - empty)))


def _goal(premier: Any, skills: dict[str, float]) -> tuple[int, dict[str, float]]:
    """The nearest band above yours that you don't already beat in every skill.

    Without a rating it starts from the lowest band. Past the highest band with
    averages, that one stays up to compare with.
    """
    for start, averages in AVERAGES:
        if start > (premier or 0) and any(
            _share(key, value) < _share(key, averages[key]) for key, value in skills.items()
        ):
            return start, averages
    return AVERAGES[-1]


# --- drawing ---------------------------------------------------------------


def _credit(c: Canvas) -> None:
    c.text((64, 124), "data by leetify", mono(10), GREY, "ms")


def _waiting(c: Canvas, d: dict[str, Any], title: str) -> Image.Image:
    if not d["known"]:
        c.empty(title, "who are you?", "add your steam id")
    elif d["loading"]:
        c.empty(title, "loading..", "asking leetify")
    elif d["problem"]:
        c.empty(title, d["problem"], "see ha page")
    else:
        c.empty(title, "nothing yet", "go play one")
    return c.image


def _swing(change: int):
    return BLUE if change > 0 else PINK if change < 0 else GREY


def rank(d: dict[str, Any]) -> Image.Image:
    c = Canvas()
    if not d["premier"]:
        if d["leetify"]:
            c.empty("premier", "unranked", "play some premier")
            return c.image
        return _waiting(c, d, "premier")
    c.title("premier")
    if d["change"] is not None:
        c.text((123, 19), f"{d['change']:+,}", ace(12), _swing(d["change"]), "rs")
    number = f"{d['premier']:,}"
    c.text((64, 66), number, c.biggest(number, ace, 118, 34), WHITE, "ms")
    history = d["history"]
    if len(history) > 1:
        low, high = min(history), max(history)
        span = max(high - low, 1)
        c.spark([(h - low) / span for h in history], 6, 80, 116, 28, PINK, 1)
    _credit(c)
    return c.image


def last(d: dict[str, Any]) -> Image.Image:
    c, m = Canvas(), d["last"]
    if not m:
        return _waiting(c, d, "last match")
    outcome = _outcome(m)
    c.title("last match")
    c.text((5, 45), m["map"], c.biggest(m["map"], ace, 118, 15), GREY, width=118)
    score = f"{m['us']}:{m['them']}"
    c.text((64, 82), score, c.biggest(score, ace, 112, 38), WHITE, "ms")
    c.text((64, 100), {"win": "won", "loss": "lost"}.get(outcome, "tied"), mono(12), BLUE if outcome == "win" else PINK, "ms")
    c.text((5, 121), f"{m['kills']}/{m['deaths']}/{m['assists']}", mono(12), WHITE)
    if m.get("adr"):
        c.text((123, 121), f"{m['adr']:.0f} adr", mono(12), GREY, "rs")
    return c.image


def form(d: dict[str, Any]) -> Image.Image:
    c, games = Canvas(), d["form"]
    c.cat((18, 4, 110, 74))
    if not games:
        c.text((64, 96), "cs2", ace(16), WHITE, "ms")
        c.text((64, 114), "no games yet", mono(11), PINK, "ms")
        return c.image
    wins = games.count("win")
    c.text((64, 94), f"{wins} of last {len(games)}", mono(12), WHITE, "ms")
    left = 64 - (len(games) * 12 - 3) // 2
    for index, game in enumerate(games):
        x = left + index * 12
        box = (x, 105, x + 8, 113)
        if game == "win":
            c.draw.rectangle(box, BLUE)
        else:
            c.draw.rectangle(box, outline=PINK if game == "loss" else GREY, width=2)
    return c.image


def _skill_row(c: Canvas, y: int, key: str, value: float, color, target: float):
    c.text((5, y + 13), key, mono(12), GREY)
    c.text((123, y + 13), SKILLS[key][2].format(value), ace(14), WHITE, "rs")
    c.bar(5, y + 18, 118, _share(key, value), color)
    x = 5 + round(118 * _share(key, target))
    c.draw.rectangle((x - 2, y + 15, x + 1, y + 25), (0, 0, 0))
    c.draw.rectangle((x - 1, y + 15, x, y + 25), WHITE)


def ratings(d: dict[str, Any], page: int | None = None) -> Image.Image:
    """Your skills, three at a time, flipping to the next three every few seconds."""
    c = Canvas()
    skills = _skills(d)
    if not skills:
        return _waiting(c, d, "skill")
    c.title("skill")
    band, averages = _goal(d["premier"], skills)
    c.text((123, 19), f"{band // 1000}k", ace(12), GREY, "rs")
    names = list(skills)
    if page is None:
        # Goes by the clock, so asking again in between draws the same page.
        page = int(time.time() - 0.5) // FLIP
    first = page % -(-len(names) // 3) * 3
    for row, color in enumerate((BLUE, PINK, WHITE)):
        if row >= len(names):
            break
        # A last page that comes up short is topped up from the start.
        key = names[(first + row) % len(names)]
        _skill_row(c, 31 + row * ROW, key, skills[key], color, averages[key])
    _credit(c)
    return c.image


def totals(d: dict[str, Any]) -> Image.Image:
    c, day = Canvas(), d["today"]
    if day:
        c.title(day["name"])
        record = f"{day['won']}-{day['lost']}"
        c.text((5, 60), record, c.biggest(record, ace, 118, 32), WHITE)
        c.text((5, 74), "won-lost", mono(12), PINK)
        if day["tied"]:
            c.text((123, 74), f"{day['tied']} tied", mono(12), GREY, "rs")
        change = day["change"]
        if change is not None:
            c.text((5, 100), f"{change:+,}", ace(20), _swing(change))
            c.text((123, 100), "rating", mono(12), GREY, "rs")
        if d["leetify"]:
            _credit(c)
        return c.image
    if d["total"] is None:
        return _waiting(c, d, "career")
    c.title("career")
    rate = d["winrate"]
    for y, text, label in (
        (55, f"{d['total']:,}", "matches"),
        (92, "?" if rate is None else f"{rate * 100:.0f}%", "won"),
    ):
        c.text((5, y), text, c.biggest(text, ace, 118, 26), WHITE)
        c.text((5, y + 13), label, mono(12), PINK)
    _credit(c)
    return c.image


def live_score(m: dict[str, Any]) -> Image.Image:
    c = Canvas()
    c.title(c.clip(m["map"], ace(12), 84))
    if m["team"]:
        c.text((123, 19), m["team"].lower(), ace(12), GREY, "rs")
    score = f"{m['us']}:{m['them']}"
    ahead = m["us"] >= m["them"]
    c.text((64, 82), score, c.biggest(score, ace, 116, 46), BLUE if ahead else PINK, "ms")
    if m["over"]:
        note = {"win": "you won", "loss": "you lost"}.get(_outcome(m), "tied")
    elif m["phase"] == "warmup":
        note = "warmup"
    elif m["phase"] == "intermission":
        note = "halftime"
    else:
        note = f"round {m['round']}"
    c.text((64, 114), note, mono(13), WHITE, "ms")
    return c.image


def live_kills(m: dict[str, Any]) -> Image.Image:
    c = Canvas()
    for index, (key, color) in enumerate((("kills", BLUE), ("deaths", PINK), ("assists", WHITE))):
        y = 38 + index * 40
        c.text((5, y - 2), key, mono(13), GREY)
        c.text((123, y), str(m[key]), ace(32), color, "rs")
        if index < 2:
            for x in range(5, 123, 4):
                c.draw.rectangle((x, y + 9, x + 1, y + 10), DIM)
    return c.image


def _dead(m: dict[str, Any]) -> bool:
    return not m["alive"] and not m["over"] and m["phase"] not in ("warmup", "intermission")


def live_cat(m: dict[str, Any]) -> Image.Image:
    c = Canvas()
    down = _dead(m)
    c.cat((10, 4, 118, 92), PINK if down else WHITE)
    if down:
        words, color = "you died", PINK
    elif m["over"]:
        words, color = "gg", WHITE
    elif m["round_kills"] >= 5:
        words, color = "ace!!", BLUE
    elif m["round_kills"]:
        words, color = f"{m['round_kills']} this round", BLUE
    else:
        words, color = "alive", WHITE
    c.text((64, 114), words, c.biggest(words, ace, 118, 18), color, "ms")
    return c.image


def live_money(m: dict[str, Any]) -> Image.Image:
    c = Canvas()
    c.title("money")
    cash = f"${m['money']:,}"
    c.text((5, 62), cash, c.biggest(cash, ace, 118, 28), WHITE)
    c.text((5, 77), "in the bank", mono(12), GREY)
    c.text((5, 108), f"${m['equip_value']:,}", ace(20), BLUE)
    c.text((5, 122), "gear", mono(12), GREY)
    return c.image


def _aside(m: dict[str, Any]) -> str:
    """The small line under the box: whatever the box itself leaves out."""
    if m["over"] or m["turn"] == "freezetime":
        return ""
    if m["result"]:
        return f"bomb {m['bomb']}" if m["bomb"] in ("exploded", "defused") else ""
    if m["bomb"] == "planted":
        if _dead(m):
            return "you're dead"
        return {"CT": "go defuse", "T": "guard it"}.get(m["team"], "")
    if m["bomb"] and _dead(m):
        return "you're dead"
    return "watching" if _dead(m) else ""


def live_round(m: dict[str, Any]) -> Image.Image:
    c = Canvas()
    if m["over"]:
        words, color = ("match", "over"), WHITE
    elif m["result"]:
        words = ("round", m["result"])
        color = {"won": BLUE, "lost": PINK}.get(m["result"], WHITE)
    elif m["bomb"] == "planted":
        words, color = ("bomb", "planted"), PINK
    elif m["bomb"] in ("exploded", "defused"):
        words, color = ("bomb", m["bomb"]), WHITE
    elif m["turn"] == "freezetime":
        words, color = ("buy", "time"), BLUE
    elif _dead(m):
        words, color = ("you're", "dead"), PINK
    else:
        words, color = ("round", "live"), WHITE
    c.dots(4, 4, 123, 85, color)
    c.text((64, 40), words[0], c.biggest(words[0], ace, 104, 24), WHITE, "ms")
    c.text((64, 67), words[1], c.biggest(words[1], ace, 104, 24), color, "ms")
    c.text((64, 100), _aside(m), mono(12), GREY, "ms")
    c.text((5, 121), "mvps", mono(12), GREY)
    c.text((123, 122), str(m["mvps"]), ace(16), WHITE, "rs")
    return c.image


LIVE_TILES = (live_score, live_kills, live_cat, live_money, live_round)
IDLE_TILES = (rank, last, form, ratings, totals)


def draw(key: str, tile: int, d: dict[str, Any]) -> Image.Image:
    match = d["live"]
    if key == "csrank":
        return rank(d)
    if key == "csmatch":
        return live_score(match) if match else last(d)
    return LIVE_TILES[tile](match) if match else IDLE_TILES[tile](d)
