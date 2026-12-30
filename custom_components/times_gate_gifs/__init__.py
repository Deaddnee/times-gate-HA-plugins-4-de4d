"""Times Gate GIFs: a sidebar page for putting GIFs on a Divoom Times Gate.

Works alongside the Divoom Times Gate integration. It converts what you upload,
hosts it for the device, and edits that integration's screen layout.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
import re
import secrets
import shutil
import tempfile
from typing import Any

from aiohttp import web

from homeassistant.components import frontend, network, panel_custom
from homeassistant.components.http import (
    KEY_HASS,
    HomeAssistantView,
    StaticPathConfig,
    require_admin,
)
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.storage import Store

from .convert import SCREENS, convert
from .cs2 import Cs2
from .live import SCREENS as LIVE, Live, render

DOMAIN = "times_gate_gifs"
GATE = "divoom_times_gate"
VERSION = "1.5.2"
MAX_UPLOAD = 100 * 1024 * 1024
FILE_NAME = re.compile(r"[0-9a-f]{32}_[0-4]\.gif")
BANKS = 5
# What the empty memories start out with. The first one is whatever was there.
STARTERS = {
    1: ["clock", "playing", "cat", "servers", "torrents"],
    2: ["bigclock"],
    3: ["dialclock"],
    4: ["wordclock"],
}
LIVE_NAME = re.compile(r"([a-z]+)_([0-4])\.png")


class UserError(Exception):
    """Something to tell the user, in plain words."""


class Library:
    """The converted GIFs, and what each screen showed before one replaced it."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.folder = Path(hass.config.path(DOMAIN))
        self.lock = asyncio.Lock()
        self._store: Store[dict[str, Any]] = Store(hass, 1, DOMAIN)
        self.items: dict[str, dict[str, Any]] = {}
        self.previous: dict[str, dict[str, Any]] = {}
        self.secret = ""
        self.banks: dict[str, str] = {}  # entry id: the layout behind memory 1
        self.live = Live(hass)
        self.cs2 = Cs2(hass, self.save, self.redraw_cs2)

    async def load(self) -> None:
        await self.hass.async_add_executor_job(
            lambda: self.folder.mkdir(parents=True, exist_ok=True)
        )
        data = await self._store.async_load() or {}
        self.items = data.get("items", {})
        self.previous = data.get("previous", {})
        self.secret = data.get("secret", "")
        self.banks = data.get("banks", {})
        self.cs2.load(data.get("cs2", {}))
        if not self.secret or not self.cs2.token:
            self.secret = self.secret or secrets.token_hex(16)
            self.cs2.token = self.cs2.token or secrets.token_hex(16)
            await self.save()

    async def save(self) -> None:
        await self._store.async_save(
            {
                "items": self.items,
                "previous": self.previous,
                "secret": self.secret,
                "banks": self.banks,
                "cs2": self.cs2.dump(),
            }
        )

    # --- the Times Gate integration's layout ---------------------------------

    def gate(self, entry_id: str) -> ConfigEntry:
        entry = self.hass.config_entries.async_get_entry(entry_id)
        if entry is None or entry.domain != GATE:
            raise UserError("That Times Gate isn't set up in Home Assistant any more.")
        return entry

    def _layout(self, entry: ConfigEntry) -> tuple[dict[str, list[Any]], str]:
        """Every layout plus the active one's name, as that integration reads them."""
        from custom_components.divoom_times_gate.defaults import (  # noqa: PLC0415
            DEFAULT_SCREENS,
        )
        from custom_components.divoom_times_gate.presets import (  # noqa: PLC0415
            active_screens,
            read_presets,
        )

        options = dict(entry.options)
        presets = read_presets(options)
        screens = list(active_screens(options) or DEFAULT_SCREENS)
        name = str(options.get("active_preset") or "")
        if name not in presets:
            name = "default" if "default" in presets or not presets else next(iter(presets))
        pages = list(presets.get(name) or screens)[:SCREENS]
        pages += [{"page_type": "off"}] * (SCREENS - len(pages))
        presets[name] = pages
        # Memories nobody has touched yet exist only here until something is saved.
        self.banks.setdefault(entry.entry_id, name)
        for index, bank in enumerate(self.bank_names(entry)):
            if bank not in presets:
                presets[bank] = self._starter(index)
            full = list(presets[bank])[:SCREENS]
            presets[bank] = full + [{"page_type": "off"}] * (SCREENS - len(full))
        return presets, name

    def bank_names(self, entry: ConfigEntry) -> list[str]:
        """The layout behind each memory, in order."""
        first = self.banks[entry.entry_id]
        return [first, *(f"memory {number}" for number in range(2, BANKS + 1))]

    def _starter(self, index: int) -> list[Any]:
        keys = STARTERS.get(index, [])
        pages = [page for key in keys for page in self._live_pages(key)]
        return pages or [{"page_type": "off"}] * SCREENS

    def _live_pages(self, key: str) -> list[dict[str, Any]]:
        # The Times Gate integration fetches these itself, from this machine.
        base = f"http://127.0.0.1:{self.hass.http.server_port}/api/{DOMAIN}/live"
        return [
            {"page_type": "image", "image_url": f"{base}/{self.secret}/{key}_{index}.png"}
            for index in range(LIVE[key][1])
        ]

    def item_of(self, page: Any) -> str | None:
        """What one of our screens shows: a library id, or live:<name>."""
        if not isinstance(page, dict):
            return None
        url = str(page.get("gif_url") or page.get("image_url") or "")
        name = url.rsplit("/", 1)[-1]
        if f"/api/{DOMAIN}/file/" in url:
            return name[:32]
        if f"/api/{DOMAIN}/live/" in url:
            return "live:" + name.split("_")[0]
        return None

    def gate_banks(self, entry: ConfigEntry) -> dict[str, Any]:
        """All five memories, and which one is on (none, if it's another layout)."""
        presets, name = self._layout(entry)
        names = self.bank_names(entry)
        return {
            "bank": names.index(name) if name in names else None,
            "banks": [self._describe(presets[bank]) for bank in names],
        }

    def screens(self, entry: ConfigEntry) -> list[dict[str, Any]]:
        presets, name = self._layout(entry)
        return self._describe(presets[name])

    def _describe(self, pages: list[Any]) -> list[dict[str, Any]]:
        out = []
        for page in pages:
            item = self.item_of(page)
            kind = "several pages" if isinstance(page, list) else str(
                (page or {}).get("card") or (page or {}).get("page_type") or "card"
            )
            src = None
            if item:
                url = str(page.get("gif_url") or page.get("image_url"))
                src = "/api/" + url.split("/api/", 1)[1]
            out.append({"item": item, "src": src, "kind": kind.replace("_", " ")})
        return out

    def live_items(self) -> list[dict[str, Any]]:
        return [
            {
                "id": f"live:{key}",
                "name": label,
                "srcs": [f"/api/{DOMAIN}/live/{self.secret}/{key}_{i}.png" for i in range(count)],
            }
            for key, (label, count) in LIVE.items()
        ]

    async def collect(self, key: str) -> dict[str, Any]:
        if key.startswith("cs"):
            return {"cs2": self.cs2.data()}
        return await self.live.collect(key)

    async def redraw_cs2(self, which: str = "live:cs") -> None:
        """Repaint right away, for a match in progress."""
        for entry in self.hass.config_entries.async_entries(GATE):
            if entry.state is ConfigEntryState.LOADED and any(
                str(screen["item"]).startswith(which) for screen in self.screens(entry)
            ):
                refresh = getattr(entry.runtime_data, "async_refresh", None)
                if refresh:
                    await refresh()

    async def flip(self, _now: Any) -> None:
        """Between ticks, turn the skill screen's page. A match redraws itself."""
        if not self.cs2.live:
            await self.redraw_cs2("live:cspage")

    async def cs2_config(self) -> str:
        """The file that tells CS2 to report here."""
        entries = self.hass.config_entries.async_entries(GATE)
        if not entries:
            raise UserError("Add the Divoom Times Gate integration first.")
        url = f"{await self._base_url(entries[0])}/api/{DOMAIN}/cs2"
        parts = (
            "provider", "map", "round", "player_id", "player_state", "player_match_stats",
        )
        lines = [
            '"Times Gate"', "{", f'  "uri" "{url}"', '  "timeout" "5.0"',
            '  "buffer" "0.5"', '  "throttle" "1.0"', '  "heartbeat" "20.0"',
            '  "auth"', "  {", f'    "token" "{self.cs2.token}"', "  }",
            '  "data"', "  {", *(f'    "{part}" "1"' for part in parts), "  }", "}", "",
        ]
        return "\r\n".join(lines)

    async def tick(self, _now: Any) -> None:
        """Keep the graphs fed, and redraw any Times Gate showing a live screen."""
        self.live.sample()
        for entry in self.hass.config_entries.async_entries(GATE):
            if entry.state is not ConfigEntryState.LOADED:
                continue
            if any(str(s["item"]).startswith("live:") for s in self.screens(entry)):
                refresh = getattr(entry.runtime_data, "async_request_refresh", None)
                if refresh:
                    await refresh()

    def _write(self, entry: ConfigEntry, changes: dict[int, Any]) -> None:
        presets, name = self._layout(entry)
        for screen, page in changes.items():
            presets[name][screen] = page
        # The Times Gate integration reloads itself when its options change.
        self.hass.config_entries.async_update_entry(
            entry, options={**entry.options, "presets": presets, "active_preset": name}
        )

    async def show(self, entry: ConfigEntry, item_id: str, screens: list[int]) -> None:
        if item_id.startswith("live:"):
            key = item_id.removeprefix("live:")
            if key not in LIVE:
                raise UserError("There's no live screen by that name.")
            self._plain_http()
            pages = self._live_pages(key)
        else:
            item = self.items.get(item_id)
            if item is None:
                raise UserError("That GIF has been deleted.")
            base = f"{await self._base_url(entry)}/api/{DOMAIN}/file"
            pages = [
                {"page_type": "gif", "gif_url": f"{base}/{name}"} for name in item["files"]
            ]
        if len(pages) == SCREENS:
            screens = list(range(SCREENS))
        if not screens:
            raise UserError("Pick at least one screen.")
        presets, name = self._layout(entry)
        changes = {}
        for screen in screens:
            page = presets[name][screen]
            self._remember(entry, name, screen, page)
            changes[screen] = pages[screen] if len(pages) == SCREENS else pages[0]
        await self.save()
        self._write(entry, changes)

    def _remember(self, entry: ConfigEntry, name: str, screen: int, page: Any) -> None:
        """Keep a page that isn't ours, so it can be put back."""
        if self.item_of(page) is not None:
            return
        saved = self.previous.setdefault(entry.entry_id, {})
        if isinstance(page, dict) and page.get("page_type") == "off":
            saved.setdefault(f"{name}:{screen}", page)
        else:
            saved[f"{name}:{screen}"] = page

    async def blank(self, entry: ConfigEntry, screens: list[int]) -> None:
        presets, name = self._layout(entry)
        for screen in screens:
            self._remember(entry, name, screen, presets[name][screen])
        await self.save()
        self._write(entry, {screen: {"page_type": "off"} for screen in screens})

    async def tune(self, entry: ConfigEntry, bank: int) -> None:
        """Switch to a memory."""
        self._plain_http()
        presets, _ = self._layout(entry)
        await self.save()
        self.hass.config_entries.async_update_entry(
            entry,
            options={
                **entry.options,
                "presets": presets,
                "active_preset": self.bank_names(entry)[bank],
            },
        )

    async def restore(self, entry: ConfigEntry, screens: list[int]) -> None:
        """Put back what each screen showed before."""
        presets, name = self._layout(entry)
        saved = self.previous.get(entry.entry_id, {})
        changes = {
            screen: saved.pop(f"{name}:{screen}", {"page_type": "off"})
            for screen in screens
            if self.item_of(presets[name][screen]) is not None
        }
        if changes:
            await self.save()
            self._write(entry, changes)

    async def delete(self, item_id: str) -> None:
        item = self.items.get(item_id)
        if item is None:
            return
        for entry in self.hass.config_entries.async_entries(GATE):
            # It may sit in a memory that isn't on right now, so look in all of them.
            presets, name = self._layout(entry)
            saved = self.previous.get(entry.entry_id, {})
            found = False
            for layout, pages in presets.items():
                for screen, page in enumerate(pages):
                    if self.item_of(page) == item_id:
                        found = True
                        pages[screen] = saved.pop(
                            f"{layout}:{screen}", {"page_type": "off"}
                        )
            if found:
                self.hass.config_entries.async_update_entry(
                    entry,
                    options={**entry.options, "presets": presets, "active_preset": name},
                )
        self.items.pop(item_id)
        await self.save()

        def _remove() -> None:
            for name in item["files"]:
                (self.folder / name).unlink(missing_ok=True)

        await self.hass.async_add_executor_job(_remove)

    def _plain_http(self) -> None:
        if self.hass.http.ssl_certificate:
            raise UserError(
                "Home Assistant is using its own HTTPS certificate, so the Times "
                "Gate can't download from it. It needs plain http on your network."
            )

    async def _base_url(self, entry: ConfigEntry) -> str:
        """This server's address as the Times Gate sees it."""
        self._plain_http()
        address = await network.async_get_source_ip(
            self.hass, target_ip=str(entry.data.get("ip_address") or "")
        )
        return f"http://{address}:{self.hass.http.server_port}"


def _library(request: web.Request) -> Library:
    library = request.app[KEY_HASS].data.get(DOMAIN)
    if library is None:
        raise web.HTTPServiceUnavailable
    return library


class ListView(HomeAssistantView):
    """Everything the page draws."""

    url = f"/api/{DOMAIN}/list"
    name = f"api:{DOMAIN}:list"

    @require_admin
    async def get(self, request: web.Request) -> web.Response:
        library = _library(request)
        gates = [
            {
                "id": entry.entry_id,
                "title": entry.title,
                "ok": entry.state
                not in (ConfigEntryState.SETUP_RETRY, ConfigEntryState.SETUP_ERROR),
                "screens": library.screens(entry),
                **library.gate_banks(entry),
            }
            for entry in library.hass.config_entries.async_entries(
                GATE, include_ignore=False, include_disabled=False
            )
        ]
        items = [
            {
                "id": key,
                **item,
                "srcs": [f"/api/{DOMAIN}/file/{name}" for name in item["files"]],
            }
            for key, item in library.items.items()
        ]
        return self.json(
            {
                "gates": gates,
                "items": items[::-1],
                "live": library.live_items(),
                "cs2": {
                    "steam_id": library.cs2.steam_id,
                    "problem": library.cs2.problem,
                    "has_key": bool(library.cs2.key),
                    "live": library.cs2.live,
                },
            }
        )


class UploadView(HomeAssistantView):
    """Take a file, convert it, add it to the library."""

    url = f"/api/{DOMAIN}/upload"
    name = f"api:{DOMAIN}:upload"

    @require_admin
    async def post(self, request: web.Request) -> web.Response:
        library = _library(request)
        run = library.hass.async_add_executor_job
        flags = {
            key: request.query.get(key) == "1"
            for key in ("wide", "contain", "pixel", "contrast")
        }
        work = Path(await run(tempfile.mkdtemp))
        try:
            source = work / "upload"
            reader = await request.multipart()
            part = await reader.next()
            if part is None or getattr(part, "filename", None) is None:
                return self.json_message("No file was sent.", 400)
            label = Path(str(part.filename).replace("\\", "/")).stem[:60] or "GIF"
            handle = await run(source.open, "wb")
            size = 0
            try:
                while chunk := await part.read_chunk(1024 * 1024):
                    size += len(chunk)
                    if size > MAX_UPLOAD:
                        return self.json_message("That file is over 100 MB.", 413)
                    await run(handle.write, chunk)
            finally:
                await run(handle.close)

            item_id = secrets.token_hex(16)
            async with library.lock:
                try:
                    result = await run(
                        lambda: convert(source, library.folder, item_id, **flags)
                    )
                except Exception:  # noqa: BLE001 - Pillow raises many kinds
                    return self.json_message(
                        "Couldn't read that file. Use a GIF, PNG, JPG or WebP.", 400
                    )
                library.items[item_id] = {"name": label, **result}
                await library.save()
            return self.json({"id": item_id, **library.items[item_id]})
        finally:
            await run(lambda: shutil.rmtree(work, ignore_errors=True))


class ActionView(HomeAssistantView):
    """Show, put back or delete."""

    url = f"/api/{DOMAIN}/action"
    name = f"api:{DOMAIN}:action"

    @require_admin
    async def post(self, request: web.Request) -> web.Response:
        library = _library(request)
        try:
            body = await request.json()
            action = body["action"]
            item = str(body.get("item") or "")
            gate = str(body.get("gate") or "")
            screens = sorted({int(s) for s in body.get("screens") or []})
            bank = int(body.get("bank") or 0)
            if action not in ("show", "restore", "delete", "tune", "blank") or bank not in range(
                BANKS
            ) or any(
                s not in range(SCREENS) for s in screens
            ):
                raise ValueError
        except (ValueError, KeyError, TypeError, AttributeError):
            return self.json_message("Bad request.", 400)
        async with library.lock:
            try:
                if action == "delete":
                    await library.delete(item)
                elif action == "tune":
                    await library.tune(library.gate(gate), bank)
                elif action == "blank":
                    await library.blank(library.gate(gate), screens)
                elif action == "show":
                    await library.show(library.gate(gate), item, screens)
                else:
                    await library.restore(library.gate(gate), screens)
            except UserError as err:
                return self.json_message(str(err), 400)
        return self.json({"ok": True})


class FileView(HomeAssistantView):
    """Hosts converted GIFs. The device can't log in, so names are unguessable."""

    url = f"/api/{DOMAIN}/file/{{name}}"
    name = f"api:{DOMAIN}:file"
    requires_auth = False

    async def get(self, request: web.Request, name: str) -> web.StreamResponse:
        library = _library(request)
        if not FILE_NAME.fullmatch(name) or name[:32] not in library.items:
            raise web.HTTPNotFound
        path = library.folder / name
        if not await library.hass.async_add_executor_job(path.is_file):
            raise web.HTTPNotFound
        return web.FileResponse(path, headers={"Content-Type": "image/gif"})


class Cs2SetupView(HomeAssistantView):
    """Who you are, and the file the game needs."""

    url = f"/api/{DOMAIN}/cs2/setup"
    name = f"api:{DOMAIN}:cs2_setup"

    @require_admin
    async def get(self, request: web.Request) -> web.Response:
        try:
            return self.json({"config": await _library(request).cs2_config()})
        except UserError as err:
            return self.json_message(str(err), 400)

    @require_admin
    async def post(self, request: web.Request) -> web.Response:
        try:
            body = await request.json()
            what = "key" if "key" in body else "player"
            value = str(body[what])[:200]
        except (ValueError, KeyError, TypeError):
            return self.json_message("Bad request.", 400)
        cs2 = _library(request).cs2
        if problem := await (cs2.set_key if what == "key" else cs2.set_player)(value):
            return self.json_message(problem, 400)
        return self.json({"ok": True})


class Cs2View(HomeAssistantView):
    """Where CS2 reports to. It can't log in, so it sends a token instead."""

    url = f"/api/{DOMAIN}/cs2"
    name = f"api:{DOMAIN}:cs2"
    requires_auth = False

    async def post(self, request: web.Request) -> web.Response:
        library = _library(request)
        if (request.content_length or 0) > 256 * 1024:
            raise web.HTTPRequestEntityTooLarge(256 * 1024, request.content_length or 0)
        try:
            data = await request.json()
            token = str(data["auth"]["token"])
        except (ValueError, KeyError, TypeError):
            raise web.HTTPBadRequest from None
        if not secrets.compare_digest(token.encode(), library.cs2.token.encode()):
            raise web.HTTPForbidden
        await library.cs2.receive(data)
        return web.Response()


class LiveView(HomeAssistantView):
    """Draws a live screen. The secret in the link stands in for a login."""

    url = f"/api/{DOMAIN}/live/{{secret}}/{{name}}"
    name = f"api:{DOMAIN}:live"
    requires_auth = False

    async def get(self, request: web.Request, secret: str, name: str) -> web.Response:
        library = _library(request)
        match = LIVE_NAME.fullmatch(name)
        if (
            not secrets.compare_digest(secret.encode(), library.secret.encode())
            or not match
            or match[1] not in LIVE
            or int(match[2]) >= LIVE[match[1]][1]
        ):
            raise web.HTTPNotFound
        data = await library.collect(match[1])
        body = await library.hass.async_add_executor_job(
            render, match[1], int(match[2]), data
        )
        return web.Response(
            body=body, content_type="image/png", headers={"Cache-Control": "no-store"}
        )


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up the library and the sidebar page."""
    library = Library(hass)
    await library.load()
    hass.data[DOMAIN] = library

    if not hass.data.get(f"{DOMAIN}_views"):
        hass.data[f"{DOMAIN}_views"] = True
        for view in (
            ListView, UploadView, ActionView, FileView, LiveView, Cs2SetupView, Cs2View,
        ):
            hass.http.register_view(view())
        await hass.http.async_register_static_paths(
            [
                StaticPathConfig(
                    f"/{DOMAIN}/panel.js", str(Path(__file__).parent / "panel.js"), False
                )
            ]
        )
    entry.async_on_unload(
        async_track_time_change(hass, library.tick, second=[1, 21, 41])
    )
    entry.async_on_unload(
        async_track_time_change(hass, library.flip, second=[11, 31, 51])
    )
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path="times-gate",
        webcomponent_name="times-gate-gifs",
        module_url=f"/{DOMAIN}/panel.js?v={VERSION}",
        sidebar_title="Times Gate",
        sidebar_icon="mdi:television-ambient-light",
        require_admin=True,
        embed_iframe=False,
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Take the page out of the sidebar."""
    frontend.async_remove_panel(hass, "times-gate")
    hass.data.pop(DOMAIN, None)
    return True
