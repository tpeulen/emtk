"""emtk's TypeScript output, emtk/web/autoform/autoform.ts, in a browser.

Node strips the types (so the file must stay erasable syntax only), Chromium
runs the result on a page: a view spec of every section type, bound to a model
written in the page, and the form and the data table driven as a person would.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "emtk" / "web" / "autoform" / "autoform.ts"
STYLE = SOURCE.with_suffix(".css")

STRIP = """
const {stripTypeScriptTypes} = require("node:module");
process.stdout.write(stripTypeScriptTypes(require("fs").readFileSync(process.argv[1], "utf8")));
"""

SPEC = [
    {"type": "panel", "title": "Structure", "sections": [
        {"type": "value", "attr": "name", "kind": "str", "label": "Name"},
        {"type": "value", "attr": "n", "kind": "int", "label": "Pairs", "style": "slider", "minimum": 1, "maximum": 20},
        {"type": "choice", "attr": "mode", "label": "Mode", "options": ["one", "ensemble"]},
        {"type": "choice", "attr": "dyes", "label": "Dyes", "style": "radio", "options": ["488-647", "555-647"]},
        {"type": "toggle", "attr": "dimer", "label": "Homodimer"},
        {"type": "value", "attr": "chains", "kind": "str", "label": "Chains",
         "hidden_when": {"attr": "dimer", "equals": False}},
    ]},
    {"type": "info", "source": "summary"},
    {"type": "progress"},
    {"type": "button_row", "buttons": [{"action": "run", "label": "Run", "label_source": "run_label"},
                                       {"action": "help", "label": "Help"}]},
    {"type": "custom", "key": "data_table", "options": {
        "source": "rows", "filter": True, "sort": {"key": "score", "descending": True}, "tooltip_key": "note",
        "row_key": "id",
        "columns": [{"key": "id", "title": "Pair"},
                    {"key": "score", "title": "Score", "format": "%.2f", "display": "bar", "range": [-1, 1]}]}},
]

PAGE = """<!doctype html><meta charset="utf-8"><style>%(css)s</style><body><div id="root"></div><script>
%(js)s
const spec = %(spec)s;
const state = {name: "1omp", n: 4, mode: "one", dyes: "488-647", dimer: false, chains: "A,B"};
window.log = [];
window.busy = false;
const rows = [{id: "A1-A9", score: 0.125, note: "first"}, {id: "A2-A7", score: -0.5, note: "second"},
              {id: "A3-A5", score: 0.875, note: "third"}];
let picked;
const model = {
  value: (a) => state[a],
  set: (a, v) => { state[a] = v; log.push([a, v]); form.update(); },
  options: (s) => (s.options || []).map((o) => ({value: o, label: o})),
  descriptions: () => [],
  text: (src) => src === "summary" ? `${state.n} pairs of ${state.name}` : "",
  label: (src) => window.busy ? "Running" : "Run",
  action: (n) => log.push(["action", n]),
  busy: () => window.busy,
  progress: () => ({text: "step", fraction: 0.5}),
  custom: (s) => s.key === "data_table"
    ? dataTable(s.options, () => rows, () => picked, (r) => { picked = r._key; log.push(["pick", r.id]); })
    : null,
};
const form = new AutoForm(spec, model);
document.getElementById("root").append(form.el);
form.update();
window.state = state; window.form = form;
</script>"""


@pytest.fixture(scope="module")
def page():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    sync = pytest.importorskip("playwright.sync_api")
    js = subprocess.run([node, "-e", STRIP, str(SOURCE)], check=True, capture_output=True, text=True).stdout
    js = js.replace("export ", "")       # one classic script: the exports become globals
    html = PAGE % {"js": js, "spec": json.dumps(SPEC), "css": STYLE.read_text()}
    with sync.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as e:  # browsers not installed
            pytest.skip(f"chromium is not available: {e}")
        pg = browser.new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.set_content(html)
        assert not errors, errors
        yield pg
        browser.close()


def test_strips_to_plain_javascript():
    """Erasable syntax only: Node's type stripping takes it as it is."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    out = subprocess.run([node, "-e", STRIP, str(SOURCE)], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert "class AutoForm" in out.stdout and "function dataTable" in out.stdout


def test_values_are_shown_and_set(page):
    assert page.input_value(".af-row input[type=text]") == "1omp"
    assert page.input_value("input[type=number]") == "4"
    page.fill(".af-row input[type=text]", "6r72")
    page.press(".af-row input[type=text]", "Enter")
    page.fill("input[type=number]", "7.6")
    page.dispatch_event("input[type=number]", "change")
    assert page.evaluate("state.name") == "6r72"
    assert page.evaluate("state.n") == 8                  # kind int rounds
    assert page.text_content(".af-text") == "8 pairs of 6r72"


def test_choices_toggle_and_hidden_when(page):
    page.select_option("select", label="ensemble")
    assert page.evaluate("state.mode") == "ensemble"
    page.check("input[type=radio][value='555-647']")
    assert page.evaluate("state.dyes") == "555-647"
    chains = page.locator(".af-row", has_text="Chains")
    assert not chains.is_visible()
    page.check(".af-toggle input")
    assert page.evaluate("state.dimer") is True and chains.is_visible()


def test_buttons_follow_busy(page):
    page.click("text=Help")
    assert page.evaluate("log.at(-1)") == ["action", "help"]
    page.evaluate("window.busy = true; form.update()")
    assert page.is_disabled("button:has-text('Running')")
    assert page.is_visible(".af-progress")
    page.evaluate("window.busy = false; form.update()")
    assert not page.is_disabled("button:has-text('Run')")
    assert not page.is_visible(".af-progress")


def test_data_table_sorts_filters_selects(page):
    cells = lambda: page.eval_on_selector_all(".af-table tbody tr td:first-child", "t => t.map(x => x.textContent)")
    assert cells() == ["A3-A5", "A1-A9", "A2-A7"]                   # score, descending
    assert page.eval_on_selector_all(".af-table tbody td:nth-child(2)", "t => t.map(x => x.textContent)") == \
        ["0.88", "0.12", "-0.50"]                                     # %.2f, a half to even
    page.click(".af-table th:nth-child(2)")                          # again: ascending
    assert cells() == ["A2-A7", "A1-A9", "A3-A5"]
    assert page.locator(".af-bar-fill.af-negative").count() == 1     # range spans zero: diverging
    page.click(".af-table tbody tr:has-text('A1-A9')")
    assert page.evaluate("log.at(-1)") == ["pick", "A1-A9"]
    assert page.get_attribute(".af-table tr.af-selected", "data-key") == "A1-A9"
    assert page.get_attribute(".af-table tr.af-selected", "title") == "first"
    page.fill(".af-table-wrap input[type=search]", "a2")
    assert cells() == ["A2-A7"]
    page.fill(".af-table-wrap input[type=search]", "")



def test_an_expanded_table_fills_its_container(page):
    """A table without expand has its height; with expand it fills a bounded flex column."""
    assert page.get_attribute(".af-table-wrap", "class") == "af-table-wrap"
    assert page.eval_on_selector(".af-table-box", "b => b.style.maxHeight") == "260px"
    h = page.evaluate("""() => {
        const host = document.createElement("div");
        host.style.cssText = "display:flex; flex-direction:column; height:150px";
        const many = Array.from({length: 50}, (_, k) => ({id: "A" + k, score: k / 50}));
        const t = dataTable({source: "rows", expand: true, filter: true, columns: [{key: "id", title: "Pair"}]},
                            () => many, () => null, () => undefined);
        host.appendChild(t.el); document.body.appendChild(host); t.update();
        const box = t.el.querySelector(".af-table-box");
        const out = [t.el.className, box.style.maxHeight, Math.round(t.el.getBoundingClientRect().height),
                     box.scrollHeight > box.clientHeight,
                     t.el.querySelector("input[type=search]").getBoundingClientRect().height < 40];
        host.remove();
        return out;
    }""")
    assert h == ["af-table-wrap af-expand", "", 150, True, True]  # fills, scrolls inside; the filter keeps its height


def test_a_long_table_comes_in_pages(page):
    """page_size: that many rows a page, a pager; a filter or a sort goes back to page one."""
    out = page.evaluate("""() => {
        const many = Array.from({length: 53}, (_, k) => ({id: "A" + k, score: k}));
        const t = dataTable({source: "rows", page_size: 10, filter: true, sort: {key: "score", descending: true},
                             columns: [{key: "id", title: "Site"}, {key: "score", title: "Score"}]},
                            () => many, () => null, () => undefined);
        document.body.appendChild(t.el); t.update();
        const first = () => t.el.querySelector("tbody td").textContent;
        const n = () => t.el.querySelectorAll("tbody tr").length;
        const text = () => t.el.querySelector(".af-pager-text").textContent;
        const pages = () => Array.from(t.el.querySelectorAll(".af-page")).map((b) => b.textContent);
        const click = (label) => Array.from(t.el.querySelectorAll(".af-page")).find((b) => b.textContent === label).click();
        const out = [[n(), first(), text(), pages().join(" ")]];
        click("6"); out.push([n(), first(), text(), pages().join(" ")]);
        click("\u2039"); out.push([n(), first(), text()]);
        const input = t.el.querySelector("input[type=search]");
        input.value = "A5"; input.dispatchEvent(new Event("input"));
        out.push([n(), first(), t.el.querySelector(".af-pager").style.display]);
        t.el.remove();
        return out;
    }""")
    assert out[0] == [10, "A52", "1\u201310 of 53", "\u2039 1 2 6 \u203a"]
    assert out[1] == [3, "A2", "51\u201353 of 53", "\u2039 1 5 6 \u203a"]
    assert out[2] == [10, "A12", "41\u201350 of 53"]
    assert out[3] == [4, "A52", "none"]             # A5, A50-A52: one page, no pager

def test_format_value():
    """Python's %.nf (a half to even) and %.6g, in the browser's numbers."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    js =subprocess.run([node, "-e", STRIP, str(SOURCE)], check=True, capture_output=True, text=True).stdout
    probe = js.replace("export ", "") + """
console.log(JSON.stringify([formatValue(0.125, "%.2f"), formatValue(0.375, "%.2f"), formatValue(2.5, "%.0f"),
  formatValue(1 / 3), formatValue(12), formatValue(NaN), formatValue(null), formatValue("x")]));
"""
    out = subprocess.run([node, "-e", probe], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == ["0.12", "0.38", "2", "0.333333", "12", "–", "", "x"]
