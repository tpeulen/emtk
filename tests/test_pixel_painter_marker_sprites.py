"""Dense markers are stamped from a sprite; the sprite's corners must stay see-through.

The sprite was rasterised on an opaque black scratch painter, so beyond ten markers every circle
came with a black square around it, hiding whatever was under it.
"""

from emtk.implot_items import _MARKER_FILL, _MARKER_LINE
from emtk import implot_internal as I
from emtk.testing import PixelPainter


def _corner(points):
    painter = PixelPainter(40, 40, background=(255, 255, 255, 255))
    painter.markers(points, I.MARKER_CIRCLE, _MARKER_FILL[I.MARKER_CIRCLE],
                    _MARKER_LINE[I.MARKER_CIRCLE], (255, 0, 0, 255), (0, 0, 0, 255), 6.0, 1.0)
    o = (14 * 40 + 14) * 4  # inside the marker's bounding square, outside its circle
    return tuple(painter.px[o:o + 3])


def test_sprite_markers_leave_their_corners_alone():
    dense = [(20.0, 20.0)] * 11  # more than ten: the sprite path
    assert _corner(dense) == (255, 255, 255)


def test_sprite_and_triangle_paths_agree():
    assert _corner([(20.0, 20.0)] * 11) == _corner([(20.0, 20.0)])
