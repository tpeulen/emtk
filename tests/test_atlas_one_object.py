"""One glyph atlas object per name, also when threads ask for it at once.

Glyphs rasterised at run time are added to the atlas object. A start-up thread (an app's warm-up,
icons.preload) loading the atlas while the first frame loaded it made two objects, and text drawn
with one read cells the other had filled: misplaced and flickering glyphs, only sometimes.
"""

import threading

from emtk import font


def test_concurrent_loads_share_one_atlas(monkeypatch):
    import time

    monkeypatch.setattr(font, "_CACHE", {})
    original = font.Atlas

    class SlowAtlas(original):
        def __init__(self, *a, **k):
            time.sleep(0.05)  # every thread is inside the load at once
            super().__init__(*a, **k)

    monkeypatch.setattr(font, "Atlas", SlowAtlas)
    got = []
    threads = [threading.Thread(target=lambda: got.append(font.load_atlas())) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(got) == 8 and len({id(a) for a in got}) == 1
