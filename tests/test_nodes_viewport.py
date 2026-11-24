"""Viewport culling avoids tessellation while retaining graph layout, 2026-11-17."""
from emtk import im, nodes
from emtk.testing import RecordingPainter


BOX = (0., 0., 400., 300.)


def draw_graph(ctx, positions, edges=(), labels=None):
    nodes.begin_node_editor(ctx, box=BOX)
    for key, position in positions.items():
        nodes.set_node_grid_space_pos(ctx, key, position)
        nodes.begin_node(key, shape=nodes.NodeShape.DISC,
                         label=(labels or {}).get(key, ""), radius=10.)
        nodes.begin_input_attribute(key * 10, nodes.PinShape.NONE)
        nodes.end_input_attribute()
        nodes.begin_output_attribute(key * 10 + 1, nodes.PinShape.NONE)
        nodes.end_output_attribute()
        nodes.end_node()
    for key, a, b in edges:
        nodes.link(key, a * 10 + 1, b * 10)
    nodes.end_node_editor()


def test_offscreen_marks_are_not_tessellated_but_remain_in_layout(monkeypatch):
    painted = []
    original = nodes._draw_shaded_disc

    def record(draw, centre, *args):
        painted.append(centre)
        return original(draw, centre, *args)

    monkeypatch.setattr(nodes, "_draw_shaded_disc", record)
    ctx = nodes.EditorContext()
    with im.frame(RecordingPainter(), BOX):
        draw_graph(ctx, {1: (30., 30.), 2: (1000., 1000.)})
    assert len(painted) == 1
    assert ctx._nodes[2].alive and ctx._nodes[2].pins
    assert ctx._content_bounds[2] >= 1020.


def test_a_label_still_draws_when_its_disc_is_above_the_viewport():
    ctx = nodes.EditorContext()
    painter = RecordingPainter()
    with im.frame(painter, BOX):
        draw_graph(ctx, {1: (30., -24.)}, labels={1: "visible label"})
    assert "visible label" in painter.strings


def test_only_offscreen_control_hulls_skip_link_tessellation(monkeypatch):
    from emtk import drawlist

    flattened = []
    original = drawlist._bezier_cubic

    def record(*args):
        flattened.append(args)
        return original(*args)

    monkeypatch.setattr(drawlist, "_bezier_cubic", record)
    ctx = nodes.EditorContext()
    with im.frame(RecordingPainter(), BOX):
        draw_graph(ctx, {1: (-1000., -1000.), 2: (-800., -1000.),
                         3: (-100., 150.), 4: (600., 150.)}, [(1, 1, 2), (2, 3, 4)])
    assert len(flattened) == 1
    assert flattened[0][0][0] < 0 and flattened[0][3][0] > BOX[2]


def test_hover_rejects_distant_link_hulls_before_curve_sampling(monkeypatch):
    def reject(*args):
        raise AssertionError("a distant curve reached expensive hover sampling")

    monkeypatch.setattr(nodes, "_bezier_distance", reject)
    ctx = nodes.EditorContext()
    io = im.IO()
    io.mouse_pos = (200., 200.)
    with im.frame(RecordingPainter(), BOX, io=io):
        draw_graph(ctx, {1: (-1000., -1000.), 2: (-800., -1000.)}, [(1, 1, 2)])
    assert nodes.is_link_hovered(ctx) is None
