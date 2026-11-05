from emtk import im
from emtk.pil_painter import PilPainter


def test_normalized_text_color_draws_visible_numeric_results():
    painter = PilPainter(200, 60)
    with im.frame(painter, (0, 0, 200, 60)):
        im.text_colored((0.55, 0.8, 1.0, 1.0), "0.667")
    assert max(painter.frame.tobytes()) > 100


def test_colour_bytes_kept_per_type_of_its_elements():
    """The memo answers by the colour *and* its element types: bytes and normalised floats that
    compare equal convert differently, before and after either was kept."""
    import numpy as np

    from emtk.painter import colour_bytes

    for _ in range(2):
        assert colour_bytes((1, 1, 1, 1)) == (1, 1, 1, 1)
        assert colour_bytes((1.0, 1.0, 1.0, 1.0)) == (255, 255, 255, 255)
        assert colour_bytes([0.5, 0.0, 1.0]) == (128, 0, 255)
        assert colour_bytes(np.array([1.0, 0.0, 0.0, 1.0])) == (255, 0, 0, 255)
        assert colour_bytes((200, 10, 0, 255)) == (200, 10, 0, 255)
