/** emtk's TypeScript output: an AutoForm view spec rendered as plain DOM.
 *
 *  The same sections emtk's view_form draws (panel, value, choice, toggle,
 *  button_row, info, progress, custom, and the data_table), bound to a model,
 *  for a web page that wants the form native rather than in emtk's canvas.
 *
 *  The widgets are built once; ``update()`` brings every one of them up to date
 *  with the model (values, visibility, option lists, texts), so the page calls it
 *  after each change. A field being typed in keeps what is typed.
 *
 *  One file, no imports, erasable syntax only: Node runs it with its types
 *  stripped, and an old TypeScript (3.9) compiles it, so a site vendors this file
 *  as it is. The class names are ``af-*``; autoform.css is a default look. */

export type Section = {
  type: string; attr?: string; label?: string; kind?: string; style?: string; placeholder?: string;
  description?: string; text?: string; source?: string; title?: string; key?: string; decimals?: number;
  options?: any; labels?: string[]; options_source?: string; descriptions?: string[]; descriptions_source?: string;
  minimum?: number; maximum?: number; collapsed?: boolean; collapsible?: boolean;
  hidden_when?: { attr: string; equals?: any; not_equals?: any };
  sections?: Section[]; buttons?: { action: string; label: string; description?: string; label_source?: string }[];
};

export type Option = { value: any; label: string };
export type Widget = { el: HTMLElement; update: () => void };

export interface FormModel {
  value(attr: string): any;
  set(attr: string, v: any): void;
  options(s: Section): Option[];
  descriptions(s: Section): string[];
  text(source: string): string;
  label(source: string): string;
  action(name: string): void;
  busy(): boolean;
  progress(): { text: string; fraction?: number };
  /** A ``custom`` section (a data table, a plot): built once, updated with the form. */
  custom(s: Section): Widget | null;
  /** Whether a button's action can be used now; without it, none while busy. */
  enabled?(action: string): boolean;
}

export function h<K extends keyof HTMLElementTagNameMap>(tag: K, attrs: Record<string, any> = {},
                                                        ...children: (Node | string | null | undefined)[]) {
  const el = document.createElement(tag);
  Object.entries(attrs).forEach(([k, v]) => {
    if (v === undefined || v === null || v === false) return;
    if (k === "className") el.className = v;
    else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2).toLowerCase(), v);
    else el.setAttribute(k, String(v));
  });
  children.forEach((c) => { if (c !== null && c !== undefined) el.append(c); });
  return el;
}

/** The children of an element, replaced (replaceChildren is newer than this TypeScript). */
export function fill(el: Element, ...children: (Node | string)[]): void {
  while (el.firstChild) el.removeChild(el.firstChild);
  children.forEach((c) => el.append(c));
}

function hidden(s: Section, model: FormModel): boolean {
  const c = s.hidden_when;
  if (!c) return false;
  const v = String(model.value(c.attr)).toLowerCase();
  if ("equals" in c) return v === String(c.equals).toLowerCase();
  if ("not_equals" in c) return v !== String(c.not_equals).toLowerCase();
  return false;
}

function labelOf(s: Section): HTMLElement {
  return h("span", { className: "af-label", title: s.description }, s.label || "");
}

function stepOf(s: Section): number {
  if (s.kind === "int") return 1;
  if (s.decimals) return Math.pow(10, -s.decimals);
  return ((s.maximum ?? 1) - (s.minimum ?? 0)) / 100 || 0.01;
}

function build(s: Section, model: FormModel): Widget | null {
  switch (s.type) {
    case "panel": {
      const body = h("div", { className: "af-panel-body" });
      const kids = (s.sections || []).map((c) => wrap(c, model)).filter(Boolean) as Widget[];
      kids.forEach((k) => body.append(k.el));
      const el = s.title
        ? h("details", { className: "af-panel", ...(s.collapsed ? {} : { open: "" }) }, h("summary", {}, s.title), body)
        : h("div", { className: "af-panel" }, body);
      return { el, update: () => kids.forEach((k) => k.update()) };
    }
    case "value": {
      const attr = s.attr!;
      if (s.kind === "str") {
        const input = h("input", { type: "text", placeholder: s.placeholder, title: s.description }) as HTMLInputElement;
        input.addEventListener("change", () => model.set(attr, input.value.trim()));
        input.addEventListener("keydown", (e) => { if ((e as KeyboardEvent).key === "Enter") model.set(attr, input.value.trim()); });
        return { el: h("label", { className: "af-row" }, labelOf(s), input),
                 update: () => { if (document.activeElement !== input) input.value = String(model.value(attr) ?? ""); } };
      }
      const num = h("input", { type: "number", min: s.minimum, max: s.maximum, step: stepOf(s), title: s.description }) as HTMLInputElement;
      const parse = (x: string) => (s.kind === "int" ? Math.round(Number(x)) : Number(x));
      num.addEventListener("change", () => { if (num.value !== "") model.set(attr, parse(num.value)); });
      let slider: HTMLInputElement | null = null;
      if (s.style === "slider") {
        slider = h("input", { type: "range", min: s.minimum, max: s.maximum, step: stepOf(s) }) as HTMLInputElement;
        slider.addEventListener("input", () => { num.value = slider!.value; });
        slider.addEventListener("change", () => model.set(attr, parse(slider!.value)));
      }
      return {
        el: h("label", { className: "af-row" }, labelOf(s), slider, num),
        update: () => {
          const v = model.value(attr);
          if (document.activeElement !== num) num.value = v === undefined || v === null ? "" : String(v);
          if (slider && document.activeElement !== slider) slider.value = String(v ?? 0);
        },
      };
    }
    case "choice": {
      const attr = s.attr!;
      if (s.style === "radio_list" || s.style === "radio") {
        const box = h("div", { className: s.style === "radio" ? "af-radios af-inline" : "af-radios" });
        let shown = "";
        const update = () => {
          const opts = model.options(s);
          const key = JSON.stringify(opts);
          if (key !== shown) {
            shown = key;
            const notes = model.descriptions(s);
            fill(box, ...opts.map((o, k) => {
              const r = h("input", { type: "radio", name: `af-${attr}`, value: String(o.value) }) as HTMLInputElement;
              r.addEventListener("change", () => { if (r.checked) model.set(attr, o.value); });
              return h("label", { className: "af-radio", title: notes[k] }, r, " ", o.label);
            }));
          }
          const v = String(model.value(attr));
          box.querySelectorAll("input").forEach((r) => { (r as HTMLInputElement).checked = (r as HTMLInputElement).value === v; });
        };
        return { el: h("div", { className: "af-row af-column" }, labelOf(s), box), update };
      }
      const select = h("select", { title: s.description }) as HTMLSelectElement;
      let shown = "";
      let values: any[] = [];
      select.addEventListener("change", () => model.set(attr, values[select.selectedIndex]));
      return {
        el: h("label", { className: "af-row" }, labelOf(s), select),
        update: () => {
          const opts = model.options(s);
          const key = JSON.stringify(opts);
          if (key !== shown) {
            shown = key;
            values = opts.map((o) => o.value);
            fill(select, ...opts.map((o) => h("option", {}, o.label)));
          }
          select.selectedIndex = values.findIndex((v) => String(v) === String(model.value(attr)));
        },
      };
    }
    case "toggle": {
      const attr = s.attr!;
      const box = h("input", { type: "checkbox" }) as HTMLInputElement;
      box.addEventListener("change", () => model.set(attr, box.checked));
      return { el: h("label", { className: "af-row af-toggle", title: s.description }, box, h("span", {}, s.label || "")),
               update: () => { box.checked = !!model.value(attr); } };
    }
    case "info": {
      const el = h("div", { className: "af-text" });
      return { el, update: () => {
        const t = s.source ? model.text(s.source) : s.text || "";
        el.textContent = t;
        el.style.display = t ? "" : "none";
      } };
    }
    case "progress": {
      const bar = h("progress", { max: 1 }) as HTMLProgressElement;
      const text = h("div", { className: "af-dim" });
      const el = h("div", { className: "af-progress" }, bar, text);
      return { el, update: () => {
        const p = model.progress();
        el.style.display = model.busy() ? "" : "none";
        if (p.fraction === undefined) bar.removeAttribute("value"); else bar.value = p.fraction;
        text.textContent = p.text;
      } };
    }
    case "button_row": {
      const buttons = (s.buttons || []).map((b) => {
        const el = h("button", { type: "button", title: b.description,
                                 className: b.action === "run" ? "af-button af-primary" : "af-button" }, b.label) as HTMLButtonElement;
        el.addEventListener("click", () => model.action(b.action));
        return { b, el };
      });
      return { el: h("div", { className: "af-buttons" }, ...buttons.map((x) => x.el)), update: () => {
        buttons.forEach(({ b, el }) => {
          if (b.label_source) el.textContent = model.label(b.label_source) || b.label;
          el.disabled = model.enabled ? !model.enabled(b.action) : model.busy();
        });
      } };
    }
    case "custom":
      return model.custom(s);
    default:
      return null;
  }
}

/** A section with its visibility (hidden_when) applied on every update. */
function wrap(s: Section, model: FormModel): Widget | null {
  const w = build(s, model);
  if (!w) return null;
  return { el: w.el, update: () => {
    const off = hidden(s, model);
    w.el.style.display = off ? "none" : "";
    if (!off) w.update();
  } };
}

export class AutoForm {
  readonly el: HTMLElement;
  private widgets: Widget[];

  constructor(sections: Section[], model: FormModel, className = "af-form") {
    this.widgets = sections.map((s) => wrap(s, model)).filter(Boolean) as Widget[];
    this.el = h("div", { className });
    this.widgets.forEach((w) => this.el.append(w.el));
  }

  update(): void {
    this.widgets.forEach((w) => w.update());
  }
}

/* ---- numbers, as emtk prints them ---------------------------------------- */

export type Row = Record<string, any>;

/** ``v`` with ``d`` decimals, a half rounded to even (as Python's ``%.nf``). */
export function fixed(v: number, d: number): string {
  const scaled = v * Math.pow(10, d);
  if (Number.isInteger(2 * scaled) && !Number.isInteger(scaled)) {
    const lo = Math.floor(scaled);
    return ((lo % 2 === 0 ? lo : lo + 1) / Math.pow(10, d)).toFixed(d);
  }
  return v.toFixed(d);
}

/** A cell's text: ``format`` is a printf spec (``"%.3f"``); numbers otherwise ``%.6g``. */
export function formatValue(v: any, format?: string): string {
  if (v === null || v === undefined) return "";
  if (typeof v === "number") {
    if (!Number.isFinite(v)) return "\u2013";
    const m = format && /%\.(\d+)f/.exec(format);
    if (m) return fixed(v, Number(m[1]));
    return Number.isInteger(v) ? String(v) : String(Number(v.toPrecision(6)));
  }
  return String(v);
}

/* ---- data_table ----------------------------------------------------------- */

/** The options of a ``data_table`` section (``{"type": "custom", "key":
 *  "data_table", "options": {...}}``), as emtk's widgets/data_table.py reads them. */
export type TableSpec = {
  source: string; selected_call?: string; filter?: boolean; expand?: boolean; height?: number; page_size?: number;
  columns: { key: string; title: string; format?: string; display?: string; range?: [number, number]; tooltip?: string }[];
  sort?: { key: string; descending: boolean }; tooltip_key?: string; row_key?: string;
};

/** A row's identity: its ``row_key`` field, else what it shows and its position. */
export function rowKey(spec: TableSpec, r: Row, k: number): string {
  if (spec.row_key) return String(r[spec.row_key]);
  return spec.columns.map((c) => String(r[c.key] ?? "")).join("\u241f") + "\u241f" + k;
}

const MAX_ROWS = 2000;  // drawn at once; the filter finds the others

/** The table: a filter box, headers that sort (again flips), bars for
 *  ``display: "bar"`` columns (a range spanning zero is diverging), a row's
 *  ``tooltip_key`` field as its tooltip; a click calls ``onSelect`` with the row
 *  and its key, and ``selected()`` says which key to mark. With ``page_size`` the
 *  rows come in pages of that many, a pager under the table (a new filter or
 *  sort goes back to the first page). */
export function dataTable(spec: TableSpec, rows: () => Row[], selected: () => string | undefined,
                          onSelect: (row: Row) => void): Widget {
  let filter = "";
  let sort = spec.sort ? { key: spec.sort.key, descending: spec.sort.descending } : undefined;
  let drawn: Row[] | null = null;
  let drawnKey = "";
  let pageNo = 0;
  const size = spec.page_size && spec.page_size > 0 ? Math.floor(spec.page_size) : 0;
  const input = h("input", { type: "search", placeholder: "filter" }) as HTMLInputElement;
  input.addEventListener("input", () => { filter = input.value.trim().toLowerCase(); pageNo = 0; draw(true); });
  const head = h("tr");
  const body = h("tbody");
  const note = h("div", { className: "af-dim" });
  const pager = h("div", { className: "af-pager" });
  const box = h("div", { className: "af-table-box", style: spec.expand ? "" : `max-height:${spec.height || 260}px` },
                h("table", { className: "af-table" }, h("thead", {}, head), body));
  // expand: no height of its own -- the table fills its container (af-expand: a flex column)
  const el = h("div", { className: spec.expand ? "af-table-wrap af-expand" : "af-table-wrap" },
               spec.filter ? input : null, box, size ? pager : null, note);

  const num = (v: any) => (typeof v === "number" && Number.isFinite(v) ? v : -Infinity);
  function headers() {
    fill(head, ...spec.columns.map((c) => {
      const mark = sort && sort.key === c.key ? (sort.descending ? " \u25be" : " \u25b4") : "";
      const th = h("th", { title: c.tooltip }, c.title + mark);
      th.addEventListener("click", () => {
        sort = sort && sort.key === c.key ? { key: c.key, descending: !sort.descending } : { key: c.key, descending: true };
        pageNo = 0;
        draw(true);
      });
      return th;
    }));
  }
  function cell(c: TableSpec["columns"][0], v: any): HTMLElement {
    const text = formatValue(v, c.format);
    if (c.display === "bar" && typeof v === "number" && Number.isFinite(v)) {
      const lo = c.range ? c.range[0] : 0, hi = c.range ? c.range[1] : 1;
      const at = (x: number) => Math.max(0, Math.min(1, (x - lo) / (hi - lo || 1)));
      const zero = lo < 0 && hi > 0 ? at(0) : 0;
      const f = at(v);
      const left = Math.min(zero, f), width = Math.abs(f - zero);
      const cls = zero > 0 && v < 0 ? "af-bar-fill af-negative" : "af-bar-fill";
      return h("td", {}, h("div", { className: "af-bar" },
        h("div", { className: cls, style: `left:${(100 * left).toFixed(1)}%;width:${(100 * width).toFixed(1)}%` }),
        h("span", {}, text)));
    }
    return h("td", {}, text);
  }
  function draw(force = false) {
    const all = rows();
    const key = `${all.length}:${filter}:${JSON.stringify(sort)}`;
    if (!force && all === drawn && key === drawnKey) { mark(); return; }
    drawn = all;
    drawnKey = key;
    headers();
    let list = all.map((r, k) => ({ r, key: rowKey(spec, r, k) }));
    if (filter) list = list.filter(({ r }) => spec.columns.some((c) => formatValue(r[c.key], c.format).toLowerCase().includes(filter)));
    if (sort) {
      const sk = sort.key, descending = sort.descending;
      list.sort((a, b) => {
        const x = a.r[sk], y = b.r[sk];
        const d = typeof x === "number" || typeof y === "number" ? num(x) - num(y) : String(x ?? "").localeCompare(String(y ?? ""));
        return descending ? -d : d;
      });
    }
    const pages = size ? Math.max(1, Math.ceil(list.length / size)) : 1;
    pageNo = Math.min(pageNo, pages - 1);
    const shown = size ? list.slice(pageNo * size, (pageNo + 1) * size) : list.slice(0, MAX_ROWS);
    if (size) drawPager(pages, list.length);
    fill(body, ...shown.map(({ r, key: k }) => {
      const tr = h("tr", { "data-key": k, title: spec.tooltip_key ? String(r[spec.tooltip_key] || "") : undefined },
                   ...spec.columns.map((c) => cell(c, r[c.key])));
      tr.addEventListener("click", () => { onSelect(Object.assign({}, r, { _key: k })); mark(); });
      return tr;
    }));
    note.textContent = !size && list.length > MAX_ROWS ? `${MAX_ROWS} of ${list.length} rows shown; filter to find the others.` : "";
    mark();
  }
  /** Previous, the page numbers (the first, the last and those around this one), next, and which rows. */
  function drawPager(pages: number, n: number) {
    const go = (k: number) => { pageNo = Math.max(0, Math.min(pages - 1, k)); draw(true); };
    const button = (label: string, k: number, on = false, off = false) => {
      const b = h("button", { type: "button", className: on ? "af-page af-current" : "af-page" }, label) as HTMLButtonElement;
      b.disabled = off;
      b.addEventListener("click", () => go(k));
      return b;
    };
    const items: (HTMLElement | string)[] = [button("\u2039", pageNo - 1, false, pageNo === 0)];
    let last = -1;
    for (let k = 0; k < pages; k++) {
      if (k !== 0 && k !== pages - 1 && Math.abs(k - pageNo) > 1) continue;
      if (last >= 0 && k - last > 1) items.push(h("span", { className: "af-dim" }, "\u2026"));
      items.push(button(String(k + 1), k, k === pageNo));
      last = k;
    }
    items.push(button("\u203a", pageNo + 1, false, pageNo >= pages - 1));
    const from = n ? pageNo * size + 1 : 0, to = Math.min(n, (pageNo + 1) * size);
    items.push(h("span", { className: "af-dim af-pager-text" }, `${from}\u2013${to} of ${n}`));
    fill(pager, ...items);
    pager.style.display = n > size ? "" : "none";
  }
  function mark() {
    const s = selected();
    body.querySelectorAll("tr").forEach((tr) => tr.classList.toggle("af-selected", !!s && tr.getAttribute("data-key") === s));
  }
  return { el, update: () => draw(false) };
}
