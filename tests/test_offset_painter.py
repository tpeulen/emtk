from emtk import im
from emtk.app import ImApp
from emtk.offset_painter import OffsetPainter
from emtk.testing import RecordingPainter


def test_local_child_docks_draw_inside_parent_region():
    from emtk.docking import DockManager, Region

    docks = DockManager(Region("main"))
    docks.add_window("controls", "Controls", lambda box: im.button("Action"), dock="main")
    child = ImApp(lambda: docks.draw((0, 0, 300, 200)))
    parent = ImApp(lambda: None)
    painter = RecordingPainter()
    parent.draw_child(painter, child, 100, 80, 300, 200, local_coordinates=True)
    action = next(t for t in painter.texts if t[5] == "Action")
    assert action[0] >= 100 and action[1] >= 80
    assert painter.clips == []


def test_geometry_translation_preserves_metrics_and_optional_capabilities():
    painter = RecordingPainter()
    local = OffsetPainter(painter, 10, 20)
    local.fill_triangle((0, 0), (1, 0), (0, 1), (255, 0, 0))
    assert painter.triangles[0][:3] == ((10, 20), (11, 20), (10, 21))
    assert local.text_width("hello") == painter.text_width("hello")
    # The recorder draws images (icons are images), so the capability passes through;
    # a painter without the optional operation must not gain it through the wrapper.
    assert hasattr(local, "image")

    class NoImage:
        def text_width(self, string):
            return 7.0 * len(string)

    assert not hasattr(OffsetPainter(NoImage(), 1, 2), "image")


def test_polylines_moves_every_run():
    """A hosted child's batched strokes land in its region, not at the parent's origin
    (ndX's marginal outlines vanished or drew in the wrong plot inside ChiSurf)."""
    import numpy as np

    class Batch:
        def polylines(self, runs, width, colour):
            self.runs = [np.asarray(run, dtype=float).tolist() for run in runs]

    target = Batch()
    OffsetPainter(target, 10.0, 20.0).polylines(
        [np.array([[0.0, 0.0], [1.0, 2.0]]), [(5.0, 5.0), (6.0, 7.0)]], 1.5, (255, 0, 0, 255))
    assert target.runs == [[[10.0, 20.0], [11.0, 22.0]], [[15.0, 25.0], [16.0, 27.0]]]


#: Painter methods that take no coordinates: they pass through the offset unchanged.
_NOT_GEOMETRY = {"line_height", "pop_clip", "set_font", "set_font_scale", "text_width",
                 "clear", "reset", "vertices", "backdrops"}


def test_every_painter_method_with_coordinates_is_translated():
    """A drawing method a painter gains must be taught to OffsetPainter, or every hosted child
    draws it at the wrong place; name it here only when it takes no coordinates."""
    import inspect

    from emtk.pil_painter import PilPainter
    from emtk.quad_painter import QuadPainter
    from emtk.testing import PixelPainter
    from emtk.vector_painter import VectorPainter

    classes = [PilPainter, QuadPainter, PixelPainter, RecordingPainter, VectorPainter]
    try:
        from emtk.qt_painter import QtPainter
        classes.append(QtPainter)
    except ImportError:
        pass
    source = inspect.getsource(OffsetPainter)
    missing = sorted({f"{cls.__name__}.{name}" for cls in classes
                      for name, _ in inspect.getmembers(cls, inspect.isfunction)
                      if not name.startswith("_") and name not in _NOT_GEOMETRY
                      and f'"{name}"' not in source and f"def {name}(" not in source})
    assert not missing, missing


def test_rotated_text_capability_survives_an_offset_painter():
    class RotatedPainter:
        def __init__(self):
            self.args = None

        def text_rotated(self, x, y, w, h, align, string, colour, degrees=0.0):
            self.args = (x, y, w, h, align, string, colour, degrees)

        def text(self, *args):
            raise AssertionError("a painter with rotated text should keep using it")

    import inspect

    target = RotatedPainter()
    local = OffsetPainter(target, 17.0, 29.0)
    assert len(inspect.signature(local.text_rotated).parameters) == 8
    local.text_rotated(3.0, 5.0, 20.0, 10.0, 1, "Y label", (255, 0, 0, 255), -90.0)
    assert target.args == (20.0, 34.0, 20.0, 10.0, 1, "Y label", (255, 0, 0, 255), -90.0)
