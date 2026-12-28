"""What an app saves in a page ends in the browser's downloads (``emtk.web.outbox``)."""
from __future__ import annotations

import io
import json
import os
import zipfile

import pytest

from emtk.file_dialog import FileDialog
from emtk.web import outbox as outbox_module
from emtk.web import page as web_page
from emtk.web import serve
from emtk.web.outbox import MAX_LOAD, QUIET_LOOKS, Outbox


@pytest.fixture
def on_page(monkeypatch, tmp_path):
    """The page's outbox with its downloads recorded, in a process that takes itself for a page."""
    sent: list[tuple[str, bytes]] = []
    box = Outbox(send=lambda name, data: sent.append((name, data)))
    monkeypatch.setattr(outbox_module, "outbox", box)
    monkeypatch.setattr(web_page, "ON_PAGE", True)
    # A folder that took long to look through is left alone for a while; not here, where a slow disk
    # would decide which look finds something.
    monkeypatch.setattr(outbox_module, "MAX_LOAD", float("inf"))
    return box, sent


def looks(box, n=QUIET_LOOKS + 1):
    return [name for name in (box.look() for _ in range(n)) if name]


def test_a_saved_file_is_handed_over_once_when_it_is_complete(on_page, tmp_path):
    box, sent = on_page
    dialog = FileDialog("Save", mode="save", directory=str(tmp_path), filename="fit.csv",
                        filters="Table (*.csv)")
    (path,) = dialog.choose()
    assert not looks(box) and not sent            # chosen, but nothing written yet
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("a")
        handle.flush()
        box.look()
        handle.write("b")                         # still being written
    assert box.look() == "" and not sent
    assert looks(box) == ["fit.csv"]
    assert sent == [("fit.csv", b"ab")]
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("later")                     # not chosen again: the app's own business
    assert not looks(box)


def test_an_overwritten_file_is_handed_over_although_it_was_there_before(on_page, tmp_path):
    box, sent = on_page
    path = tmp_path / "fit.csv"
    path.write_text("old", encoding="utf-8")
    os.utime(path, (1, 1))
    outbox_module.expect(str(path))
    assert not looks(box)
    path.write_text("new", encoding="utf-8")      # the same size
    looks(box)
    assert sent == [("fit.csv", b"new")]


def test_what_is_written_into_a_chosen_folder_goes_as_one_zip(on_page, tmp_path):
    box, sent = on_page
    folder = tmp_path / "results"
    (folder / "sub").mkdir(parents=True)
    (folder / "input.dat").write_text("was there", encoding="utf-8")
    dialog = FileDialog("Results", mode="folder", directory=str(folder))
    assert dialog.choose() == [str(folder)]
    (folder / "a.txt").write_text("1", encoding="utf-8")
    (folder / "sub" / "b.txt").write_text("2", encoding="utf-8")
    assert looks(box) == ["results.zip"]
    with zipfile.ZipFile(io.BytesIO(sent[0][1])) as archive:
        assert sorted(archive.namelist()) == ["results/a.txt", "results/sub/b.txt"]
    (folder / "c.txt").write_text("3", encoding="utf-8")        # a second run into the same folder
    looks(box)
    with zipfile.ZipFile(io.BytesIO(sent[1][1])) as archive:
        assert archive.namelist() == ["results/c.txt"]


def test_a_file_opened_or_in_the_mounted_folder_is_not_handed_over(on_page, tmp_path, monkeypatch):
    box, _sent = on_page
    (tmp_path / "data.csv").write_text("1", encoding="utf-8")
    dialog = FileDialog("Open", directory=str(tmp_path))
    dialog.refresh()
    dialog.select("data.csv")
    assert dialog.choose() and not box.expected
    monkeypatch.setattr(web_page, "MOUNT_DIR", str(tmp_path))
    assert outbox_module.expect(str(tmp_path / "x.csv")) is False and not box.expected


def test_off_a_page_nothing_is_watched(monkeypatch, tmp_path):
    box = Outbox()
    monkeypatch.setattr(outbox_module, "outbox", box)
    FileDialog("Save", mode="save", directory=str(tmp_path), filename="x.csv").choose()
    assert not box.expected


def test_an_app_that_downloads_itself_is_not_served_twice(on_page, tmp_path):
    box, sent = on_page

    class _Anything:
        def __getattr__(self, _name):
            return _Anything()

        def __call__(self, *_args, **_kwargs):
            return _Anything()

    path = tmp_path / "x.csv"
    outbox_module.expect(str(path))
    path.write_text("1", encoding="utf-8")
    web_page.download("x.csv", b"1", js=_Anything())
    assert not looks(box) and not sent


def test_the_listing_menu_of_a_page_downloads_a_file_and_a_folder(on_page, tmp_path, monkeypatch):
    _box, _sent = on_page
    got = []
    monkeypatch.setattr(web_page, "download", lambda name, data, *_a: got.append(name))
    (tmp_path / "folder").mkdir()
    (tmp_path / "folder" / "a.txt").write_text("1", encoding="utf-8")
    (tmp_path / "b.txt").write_text("2", encoding="utf-8")
    dialog = FileDialog("Open", directory=str(tmp_path))
    dialog.refresh()
    assert dialog._table.context_menu[-1]["call"] == "_menu_download"
    for index in range(dialog._rows.row_count()):
        dialog._menu_download(dialog._table.record(index))
    assert sorted(got) == ["b.txt", "folder.zip"]


def test_the_menu_off_a_page_has_no_download(tmp_path):
    dialog = FileDialog("Open", directory=str(tmp_path))
    assert not [item for item in dialog._table.context_menu if item["call"] == "_menu_download"]


def test_only_the_development_server_builds_a_page_that_reports_errors(tmp_path, monkeypatch):
    app = tmp_path / "demoapp"
    app.mkdir()
    (app / "__init__.py").write_text("", encoding="utf-8")
    (app / "main.py").write_text("def make_app(): ...\n", encoding="utf-8")
    bundle = serve.Bundle(app="demoapp.main:make_app", packages=[app])

    def config(site):
        html = (site / "index.html").read_text(encoding="utf-8")
        return json.loads(html.split('type="application/json">')[1].split("</script>")[0])

    assert config(serve.build(bundle, tmp_path / "public"))["report_errors"] is False
    built = []
    real = serve.build
    monkeypatch.setattr(serve, "build", lambda *a, **k: built.append(real(*a, **k)) or built[-1])

    def stop(*_args):
        raise KeyboardInterrupt

    monkeypatch.setattr(serve, "bind", stop)
    with pytest.raises(KeyboardInterrupt):
        serve.serve(bundle, port=1, out_dir=tmp_path / "served")
    assert config(built[0])["report_errors"] is True


def test_a_file_that_cannot_be_handed_over_is_named_and_keeps_no_other_back(on_page, tmp_path, monkeypatch):
    box, _sent = on_page
    got = []

    def send(name, data):
        if name == "a.csv":
            raise RuntimeError("the browser said no")
        got.append(name)

    box.send = send
    for name in ("a.csv", "b.csv"):
        outbox_module.expect(str(tmp_path / name))
        (tmp_path / name).write_text("1", encoding="utf-8")
    page = web_page.WebPage.__new__(web_page.WebPage)
    said = [line for line in (page.hand_over() for _ in range(QUIET_LOOKS + 2)) if line]
    assert said == ["saved: b.csv (in the browser's downloads); "
                    "NOT in the browser's downloads: a.csv (the browser said no)"]
    assert got == ["b.csv"] and not box.expected


def test_two_files_of_one_name_are_both_handed_over(on_page, tmp_path, monkeypatch):
    box, _sent = on_page
    box.send = None                                    # through the page's own download()
    got = []

    def download(name, data, *_args):
        got.append(data)
        outbox_module.outbox.forget(name)              # as the page does

    monkeypatch.setattr(web_page, "download", download)
    for folder in ("one", "two"):
        (tmp_path / folder).mkdir()
        outbox_module.expect(str(tmp_path / folder / "fit.csv"))
        (tmp_path / folder / "fit.csv").write_text(folder, encoding="utf-8")
    looks(box)
    assert sorted(got) == [b"one", b"two"]


def test_a_folder_too_large_is_refused_not_cut(on_page, tmp_path, monkeypatch):
    box, sent = on_page
    monkeypatch.setattr(outbox_module, "MAX_FILES", 3)
    for number in range(5):
        (tmp_path / f"{number}.txt").write_text("1", encoding="utf-8")
    assert outbox_module.expect(str(tmp_path)) is False and not box.expected
    dialog = FileDialog("Open", directory=str(tmp_path.parent))
    dialog.refresh()
    dialog._menu_download({"name": tmp_path.name})
    assert "more than 3 files" in dialog.error and not sent


def test_a_folder_slow_to_look_through_is_seen_less_often(on_page, tmp_path, monkeypatch):
    box, _sent = on_page
    clock = [100.0]
    monkeypatch.setattr(outbox_module, "MAX_LOAD", MAX_LOAD)      # the real one, with a clock of its own
    monkeypatch.setattr(outbox_module.time, "monotonic", lambda: clock[0])
    outbox_module.expect(str(tmp_path))
    walks = []

    def slow(path):
        walks.append(path)
        clock[0] += 0.1
        return {}

    monkeypatch.setattr(outbox_module, "_files_below", slow)
    for _ in range(120):                               # a minute of looks
        box.look()
        clock[0] += 0.5
    assert 10 <= len(walks) <= 13


def test_the_hint_promises_a_download_only_where_there_is_one(on_page, tmp_path, monkeypatch):
    from emtk.file_dialog import _local_files_hint

    monkeypatch.setattr(web_page, "MOUNT_DIR", str(tmp_path / "disk"))
    assert "downloads" in _local_files_hint("save", str(tmp_path))
    assert _local_files_hint("save", str(tmp_path / "disk" / "run")) is None
    assert _local_files_hint("save", str(tmp_path / "disk")) is None
    assert "Drop files" in _local_files_hint("open", str(tmp_path / "disk"))


def test_a_file_saved_into_a_chosen_folder_is_handed_over_once(on_page, tmp_path):
    box, sent = on_page
    outbox_module.expect(str(tmp_path))
    outbox_module.expect(str(tmp_path / "fit.csv"))
    (tmp_path / "fit.csv").write_text("1", encoding="utf-8")
    assert looks(box, 10) == ["fit.csv"]
    (tmp_path / "result.txt").write_text("2", encoding="utf-8")
    assert looks(box, 10) == [f"{tmp_path.name}.zip"]
    with zipfile.ZipFile(io.BytesIO(sent[-1][1])) as archive:
        assert archive.namelist() == [f"{tmp_path.name}/result.txt"]
