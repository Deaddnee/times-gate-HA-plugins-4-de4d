const API = "/api/times_gate_gifs";
const CSS = `
:host{display:block;min-height:100vh;background:var(--primary-background-color,#111);color:var(--primary-text-color,#eee);font-family:var(--ha-font-family-body,Roboto,system-ui,sans-serif)}
header{display:flex;align-items:center;gap:8px;height:56px;padding:0 16px;background:var(--app-header-background-color,#1c1c1c);color:var(--app-header-text-color,#fff);font-size:20px}
header button{background:none;border:0;color:inherit;font-size:24px;width:44px;height:44px;margin-left:-12px;cursor:pointer}
main{max-width:960px;margin:0 auto;padding:20px 16px 64px}
h2{font-size:16px;font-weight:500;margin:28px 0 10px}
p{margin:0 0 10px;color:var(--secondary-text-color,#aaa);font-size:14px;line-height:1.45}
.gate{display:grid;grid-template-columns:repeat(5,1fr);gap:clamp(5px,1.4vw,14px)}
.banks{display:grid;grid-template-columns:repeat(5,1fr);gap:clamp(5px,1.4vw,14px);margin-bottom:26px}
.bank{min-width:0;min-height:56px;padding:8px;border-radius:10px;border:2px solid var(--divider-color,#444);background:var(--card-background-color,#1c1c1c);color:inherit;font:inherit;cursor:pointer}
.bank b{display:block;font-size:20px;font-weight:500;margin-bottom:6px}
.bank span{display:grid;grid-template-columns:repeat(5,1fr);gap:2px}
.bank i{aspect-ratio:1;background:#000;overflow:hidden}
.bank img{image-rendering:auto}
.bank[aria-pressed=true]{border-color:var(--primary-color,#03a9f4)}
.bank[aria-pressed=true] b{color:var(--primary-color,#03a9f4)}
.bank:disabled{cursor:default}
.screen{padding:0;border:0;background:none;color:inherit;font:inherit;cursor:pointer;min-width:0}
.face{aspect-ratio:1;background:#000;color:#bbb;border-radius:6px;display:flex;align-items:center;justify-content:center;overflow:hidden;font-size:clamp(10px,2.4vw,13px);text-align:center;outline:3px solid transparent;outline-offset:2px;box-shadow:inset 0 0 0 1px #444}
img{width:100%;height:100%;object-fit:contain;image-rendering:pixelated;display:block}
.num{display:block;margin-top:8px;font-size:13px}
.row{display:flex;flex-wrap:wrap;gap:8px 18px;align-items:center;margin-top:12px}
.btn{min-height:40px;padding:0 16px;border-radius:20px;border:1px solid var(--divider-color,#444);background:none;color:var(--primary-text-color,#eee);font:inherit;font-size:14px;cursor:pointer}
.btn.main{background:var(--primary-color,#03a9f4);border-color:transparent;color:var(--text-primary-color,#fff)}
.btn:disabled{opacity:.45;cursor:default}
button:focus-visible,.drop:focus-within{outline:2px solid var(--primary-color,#03a9f4);outline-offset:2px}
.drop{display:block;border:2px dashed var(--divider-color,#555);border-radius:12px;padding:26px 16px;text-align:center;cursor:pointer;font-size:15px}
.drop.over{border-color:var(--primary-color,#03a9f4)}
.drop input{position:absolute;opacity:0;width:1px;height:1px}
label.opt{display:flex;align-items:center;gap:8px;min-height:36px;font-size:14px;cursor:pointer}
select{min-height:40px;padding:0 10px;border-radius:8px;border:1px solid var(--divider-color,#444);background:var(--card-background-color,#1c1c1c);color:inherit;font:inherit;font-size:14px}
.lib{display:grid;grid-template-columns:repeat(auto-fill,minmax(148px,1fr));gap:16px}
.item{background:var(--card-background-color,#1c1c1c);border-radius:12px;padding:12px;min-width:0}
.item.wide{grid-column:1/-1}
.strip{display:flex;gap:4px;background:#000;border-radius:6px;overflow:hidden}
.strip img{min-width:0;flex:1;aspect-ratio:1;height:auto}
.name{margin-top:10px;font-size:14px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.meta{font-size:12px;color:var(--secondary-text-color,#aaa);margin-top:2px}
.item .row{margin-top:10px;gap:8px}.item .btn{padding:0 14px}
.screen:hover .face{outline-color:var(--primary-color,#03a9f4)}
dialog{width:min(720px,calc(100vw - 24px));max-height:min(860px,calc(100dvh - 24px));padding:0;border:0;border-radius:16px;background:var(--card-background-color,#1c1c1c);color:var(--primary-text-color,#eee);overflow:hidden}
dialog[open]{display:flex;flex-direction:column}
dialog::backdrop{background:rgba(0,0,0,.65)}
.top{display:flex;align-items:center;justify-content:space-between;padding:10px 10px 10px 20px;font-size:18px;border-bottom:1px solid var(--divider-color,#444)}
.scroll{overflow-y:auto;padding:4px 20px 24px}
.scroll h2{margin:20px 0 10px}
.picks{display:grid;grid-template-columns:repeat(auto-fill,minmax(92px,1fr));gap:14px 12px;align-items:start}
.pick{padding:0;border:0;background:none;color:inherit;font:inherit;font-size:12px;line-height:1.3;cursor:pointer;min-width:0;text-align:center}
.pick .face{margin-bottom:6px}
.pick:hover .face,.pick[aria-current=true] .face{outline-color:var(--primary-color,#03a9f4)}
.field{display:flex;flex-wrap:wrap;gap:10px;align-items:center}
.field input{flex:1 1 240px;min-width:0;min-height:40px;padding:0 12px;border-radius:8px;border:1px solid var(--divider-color,#444);background:var(--card-background-color,#1c1c1c);color:inherit;font:inherit;font-size:16px;box-sizing:border-box}
code{font-size:13px;word-break:break-all}
.sets{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,340px),1fr));gap:18px}
.set{padding:0;border:0;background:none;color:inherit;font:inherit;font-size:13px;text-align:left;cursor:pointer;width:100%}
.set .strip{margin-bottom:6px;outline:3px solid transparent;outline-offset:2px}
.set:hover .strip{outline-color:var(--primary-color,#03a9f4)}
#msg{min-height:20px;margin-top:12px;font-size:14px}#msg.bad{color:var(--error-color,#ff6b60)}
`;
const el = (tag, props = {}, ...kids) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...kids.filter(Boolean));
  return node;
};

class TimesGateGifs extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.data = { gates: [], items: [], live: [] };
    this.gateId = "";
    this.busy = false;
    this.opts = { wide: false, contain: false, pixel: false, contrast: false };
  }
  set hass(value) {
    const first = !this._hass;
    this._hass = value;
    if (first) { this.build(); this.refresh(); }
  }
  set narrow(value) { this._narrow = value; if (this.menu) this.menu.hidden = !value; }

  async call(path, options = {}) {
    const response = await this._hass.fetchWithAuth(API + path, options);
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.message || `Home Assistant answered ${response.status}.`);
    return body;
  }
  say(text, bad = false) { this.msg.textContent = text; this.msg.className = bad ? "bad" : ""; }

  build() {
    this.menu = el("button", { textContent: "☰", hidden: !this._narrow });
    this.menu.setAttribute("aria-label", "Open sidebar");
    this.menu.onclick = () => this.dispatchEvent(new Event("hass-toggle-menu", { bubbles: true, composed: true }));
    this.gateBox = el("div");
    this.libBox = el("div");
    this.setBox = el("div", { className: "sets" });
    this.steam = el("input", { type: "text", placeholder: "Steam profile link or 17-digit ID", autocomplete: "off", spellcheck: false });
    this.steam.setAttribute("aria-label", "Steam profile link or ID");
    this.steam.onkeydown = (e) => { if (e.key === "Enter") this.savePlayer(); };
    this.steam.oninput = () => { this.typed = true; };
    const save = el("button", { className: "btn main", textContent: "Save" });
    save.onclick = () => this.savePlayer();
    const file = el("button", { className: "btn", textContent: "Download game file" });
    file.onclick = () => this.gameFile();
    this.key = el("input", { type: "password", autocomplete: "off", spellcheck: false });
    this.key.setAttribute("aria-label", "Leetify API key");
    this.key.onkeydown = (e) => { if (e.key === "Enter") this.saveKey(); };
    const saveKey = el("button", { className: "btn main", textContent: "Save" });
    saveKey.onclick = () => this.saveKey();
    this.csNote = el("p");
    const cs = el("div", {}, el("div", { className: "field" }, this.steam, save, file), el("div", { className: "field", style: "margin-top:10px" }, this.key, saveKey), this.csNote);
    this.csNote.style.marginTop = "12px";
    this.dialog = el("dialog");
    this.dialog.onclick = (e) => { if (e.target === this.dialog) this.dialog.close(); };
    this.pickInput = el("input", { type: "file", accept: "image/gif,image/png,image/jpeg,image/webp", hidden: true });
    this.pickInput.onchange = () => { this.upload([...this.pickInput.files], this.choosing); this.pickInput.value = ""; };
    this.msg = el("div", { id: "msg" });
    this.msg.setAttribute("role", "status");
    this.input = el("input", { type: "file", multiple: true, accept: "image/gif,image/png,image/jpeg,image/webp" });
    this.input.onchange = () => { this.upload([...this.input.files]); this.input.value = ""; };
    this.drop = el("label", { className: "drop" }, this.input, "Drop GIFs or pictures here, or click to choose");
    this.drop.ondragover = (e) => { e.preventDefault(); this.drop.classList.add("over"); };
    this.drop.ondragleave = () => this.drop.classList.remove("over");
    this.drop.ondrop = (e) => { e.preventDefault(); this.drop.classList.remove("over"); this.upload([...e.dataTransfer.files]); };
    const option = (key, text) => {
      const box = el("input", { type: "checkbox" });
      box.onchange = () => { this.opts[key] = box.checked; };
      return el("label", { className: "opt" }, box, text);
    };
    this.shadowRoot.append(
      el("style", { textContent: CSS }),
      el("header", {}, this.menu, el("span", { textContent: "Times Gate" })),
      el("main", {}, this.gateBox, this.msg,
        el("h2", { textContent: "Fill all five" }), this.setBox,
        el("h2", { textContent: "Add a GIF or picture" }), this.drop,
        el("div", { className: "row" },
          option("wide", "Spread across all five"),
          option("contain", "Show it all, with black bars"),
          option("pixel", "Pixel art (keep sharp)"),
          option("contrast", "Boost contrast")),
        el("h2", { textContent: "Your GIFs" }), this.libBox,
        el("h2", { textContent: "CS2 setup" }), cs), this.dialog, this.pickInput);
  }

  async refresh() {
    try {
      this.data = await this.call("/list");
      if (!this.data.gates.some((g) => g.id === this.gateId)) this.gateId = this.data.gates[0]?.id || "";
    } catch (err) { this.say(err.message, true); }
    this.draw();
  }
  get gate() { return this.data.gates.find((g) => g.id === this.gateId); }

  draw() {
    const gate = this.gate;
    this.gateBox.replaceChildren();
    if (!gate) {
      this.gateBox.append(el("p", { textContent: "No Times Gate found. Add the Divoom Times Gate integration first, then reload this page." }));
    } else {
      if (this.data.gates.length > 1) {
        const pick = el("select");
        pick.setAttribute("aria-label", "Times Gate");
        for (const g of this.data.gates) pick.append(el("option", { value: g.id, textContent: g.title, selected: g.id === this.gateId }));
        pick.onchange = () => { this.gateId = pick.value; this.draw(); };
        this.gateBox.append(pick);
      }
      const banks = el("div", { className: "banks" });
      gate.banks.forEach((screens, index) => {
        const strip = el("span");
        for (const screen of screens) strip.append(el("i", {}, screen.src && this.img(screen.src, false)));
        const button = el("button", { className: "bank" }, el("b", { textContent: index + 1 }), strip);
        button.setAttribute("aria-pressed", gate.bank === index);
        button.setAttribute("aria-label", `Memory ${index + 1}`);
        button.onclick = () => { if (gate.bank !== index) this.act({ action: "tune", bank: index }, `Memory ${index + 1}.`); };
        banks.append(button);
      });
      const row = el("div", { className: "gate" });
      gate.screens.forEach((screen, index) => {
        const face = el("div", { className: "face" });
        if (screen.src) face.append(this.img(screen.src));
        else face.textContent = screen.kind;
        const button = el("button", { className: "screen" }, face, el("span", { className: "num", textContent: index + 1 }));
        button.setAttribute("aria-label", `Change screen ${index + 1}`);
        button.onclick = () => this.choose(index);
        row.append(button);
      });
      this.gateBox.append(el("h2", { textContent: "Memory" }), banks,
        el("h2", { textContent: gate.bank === null ? "Tap a screen to change it" : `Memory ${gate.bank + 1}: tap a screen to change it` }), row);
      if (!gate.ok) this.gateBox.append(el("p", { textContent: "Home Assistant can't reach the Times Gate right now. Changes will show once it's back." }));
    }
    this.setBox.replaceChildren(...[...this.data.live, ...this.data.items].filter((i) => i.srcs.length === 5).map((item) => this.set(item)));
    const cs2 = this.data.cs2 || {};
    if (!this.typed) this.steam.value = cs2.steam_id || "";
    this.key.placeholder = cs2.has_key ? "Leetify API key saved" : "Leetify API key";
    this.csNote.replaceChildren(
      cs2.live ? "Getting live updates from CS2. " : "",
      cs2.problem ? `Leetify: ${cs2.problem}. ` : "",
      "Rank and history come from ", el("a", { href: "https://leetify.com", target: "_blank", rel: "noopener", textContent: "Leetify", style: "color:inherit" }),
      ", which needs a free account and an API key from its ", el("a", { href: "https://leetify.com/app/developer", target: "_blank", rel: "noopener", textContent: "developer page", style: "color:inherit" }),
      ". For live matches, put the game file in ", el("code", { textContent: "Counter-Strike Global Offensive\\game\\csgo\\cfg" }), " and restart CS2.");
    const grid = el("div", { className: "lib" });
    for (const item of this.data.items) grid.append(this.card(item));
    this.libBox.replaceChildren(this.data.items.length ? grid : el("p", { textContent: "Nothing here yet. Anything you add stays here to reuse." }));
    this.buttons();
  }
  img(src, refresh = true) {
    // Live screens are redrawn on every request, so ask again now and then.
    const live = src.includes("/live/");
    const node = el("img", { src: live ? `${src}?${Date.now()}` : src, alt: "" });
    if (live && refresh) node.dataset.live = src;
    return node;
  }
  connectedCallback() {
    this.timer = setInterval(() => {
      if (document.hidden) return;
      for (const node of this.shadowRoot.querySelectorAll("img[data-live]")) node.src = `${node.dataset.live}?${Date.now()}`;
    }, 20000);
  }
  disconnectedCallback() { clearInterval(this.timer); }
  set(item) {
    const strip = el("div", { className: "strip" });
    for (const src of item.srcs) strip.append(this.img(src));
    const button = el("button", { className: "set" }, strip, item.name);
    button.onclick = () => this.act({ action: "show", item: item.id }, `Sent ${item.name}.`);
    return button;
  }
  // Everything that can go on one screen.
  choose(index) {
    if (this.busy || !this.gate) return;
    this.choosing = index;
    const now = this.gate.screens[index];
    const pick = (label, content, body, current) => {
      const face = el("div", { className: "face" }, content);
      const button = el("button", { className: "pick" }, face, label);
      if (current) button.setAttribute("aria-current", "true");
      button.onclick = () => {
        this.dialog.close();
        if (typeof body === "function") body();
        else this.act({ screens: [index], ...body }, `Screen ${index + 1}: ${label}.`);
      };
      return button;
    };
    const grid = (...kids) => el("div", { className: "picks" }, ...kids);
    const of = (list) => list.filter((i) => i.srcs.length === 1).map((i) =>
      pick(i.name, this.img(i.srcs[0]), { action: "show", item: i.id }, i.id === now.item));
    const close = el("button", { className: "btn", textContent: "Close" });
    close.onclick = () => this.dialog.close();
    this.dialog.setAttribute("aria-label", `Screen ${index + 1}`);
    this.dialog.replaceChildren(
      el("div", { className: "top" }, `Screen ${index + 1}`, close),
      el("div", { className: "scroll" },
        el("h2", { textContent: "Live" }), grid(...of(this.data.live)),
        el("h2", { textContent: "Your GIFs" }),
        grid(pick("Add new", "+", () => this.pickInput.click()), ...of(this.data.items)),
        el("h2", { textContent: "Other" }),
        grid(pick("Blank", "", { action: "blank" }, !now.item && now.kind === "off"),
          now.item && pick("What was there before", "undo", { action: "restore" }))));
    this.dialog.showModal();
  }
  card(item) {
    const strip = el("div", { className: "strip" });
    for (const src of item.srcs) strip.append(this.img(src));
    const del = el("button", { className: "btn", textContent: "Delete" });
    del.onclick = () => {
      if (del.dataset.sure) return this.act({ action: "delete", item: item.id }, `Deleted ${item.name}.`);
      del.dataset.sure = "1"; del.textContent = "Sure?";
      setTimeout(() => { delete del.dataset.sure; del.textContent = "Delete"; }, 3000);
    };
    return el("div", { className: item.srcs.length === 5 ? "item wide" : "item" }, strip,
      el("div", { className: "name", textContent: item.name, title: item.name }),
      el("div", { className: "meta", textContent: `${item.frames === 1 ? "Still" : item.frames + " frames"}, ${Math.max(1, Math.round(item.bytes / 1024))} KB` }),
      el("div", { className: "row" }, del));
  }
  buttons() {
    for (const button of this.shadowRoot.querySelectorAll(".bank,.screen,.set")) button.disabled = this.busy || !this.gate;
  }
  async savePlayer() {
    try {
      await this.call("/cs2/setup", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ player: this.steam.value }) });
      this.typed = false;
      this.say(this.steam.value ? "Saved your Steam ID." : "Removed your Steam ID.");
    } catch (err) { this.say(err.message, true); this.msg.scrollIntoView({ block: "center" }); return; }
    await this.refresh();
  }
  async saveKey() {
    if (!this.key.value) return;
    try {
      await this.call("/cs2/setup", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key: this.key.value }) });
      this.key.value = "";
      this.say("Saved your Leetify key.");
    } catch (err) { this.say(err.message, true); this.msg.scrollIntoView({ block: "center" }); return; }
    await this.refresh();
  }
  async gameFile() {
    try {
      const { config } = await this.call("/cs2/setup");
      const link = el("a", { href: URL.createObjectURL(new Blob([config], { type: "text/plain" })), download: "gamestate_integration_timesgate.cfg" });
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 10000);
    } catch (err) { this.say(err.message, true); this.msg.scrollIntoView({ block: "center" }); }
  }
  async act(body, done) {
    if (this.busy) return;
    this.busy = true; this.buttons();
    try {
      await this.call("/action", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ gate: this.gateId, ...body }) });
      this.say(done);
    } catch (err) { this.say(err.message, true); }
    this.busy = false;
    await this.refresh();
  }
  async upload(files, screen = null) {
    if (this.busy || !files.length) return;
    this.busy = true; this.buttons();
    const query = Object.entries(this.opts).filter(([, on]) => on).map(([key]) => `${key}=1`).join("&");
    const failed = [];
    let added = null;
    for (const file of files) {
      this.say(`Converting ${file.name}…`);
      const form = new FormData();
      form.append("file", file, file.name);
      try { added = await this.call(`/upload?${query}`, { method: "POST", body: form }); }
      catch (err) { failed.push(`${file.name}: ${err.message}`); }
    }
    this.busy = false;
    // Chosen from a screen's picker: put it straight there.
    if (added && screen !== null) return this.act({ action: "show", item: added.id, screens: [screen] }, `Screen ${screen + 1}: ${added.name}.`);
    if (failed.length) this.say(failed.join(" "), true);
    else this.say(files.length === 1 ? "Added. Tap a screen above to put it there." : `Added ${files.length}.`);
    await this.refresh();
  }
}
if (!customElements.get("times-gate-gifs")) customElements.define("times-gate-gifs", TimesGateGifs);
