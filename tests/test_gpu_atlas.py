"""The conventions a GPU host uploads by, tested with no GPU at all.

:mod:`emtk.gpu_atlas` is the layer between :class:`~emtk.quad_painter.QuadPainter`
and a device: the combined glyph atlas, the image atlas, and the negative-u
encoding that lets an image quad and a glyph quad ride in one vertex buffer,
one pipeline and one draw call.

None of it knows what a device is, and that is the point of the module and
of this file. These are the parts that used to be tested only through a
host, which meant they were tested only on a machine that could make a
context. They are arithmetic and NumPy; they should run anywhere, and here
they do.

:mod:`emtk.wgpu_host` is where the same conventions are checked against real
pixels on a real adapter -- see ``tests/test_wgpu_host.py``.
"""
from __future__ import annotations

import pytest

np = pytest.importorskip("numpy", reason="the GPU path builds its buffers "
                                         "with NumPy")

from emtk.font import load_atlas
from emtk.gpu_atlas import (
    DIRTY_LOG,
    ImageAtlas,
    atlas_coverage,
    atlas_pixels,
    image_texel,
    image_u,
)
from emtk.quad_painter import QuadPainter
from emtk.texture import Texture

#: Characters no reasonable build bakes -- the baked charset is Latin-1 and
#: Latin Extended-A, so accented Latin is *in* it and Greek, Cyrillic and CJK
#: are not. These can only come from the runtime cache, which lives in the
#: *lower* half of the texture.
BEYOND_THE_BAKED = "Δ λ 日"


# --------------------------------------------------------------------------- #
# The negative-u convention
# --------------------------------------------------------------------------- #
def test_an_image_u_is_negative_and_a_glyph_u_is_not():
    """The sign is the whole selector. One vertex format, one pipeline, one
    draw call -- the fragment stage tests ``u < -0.5`` and nothing else has
    to say which texture a quad meant."""
    assert image_u(0.0, 1024) == -1.0
    assert image_u(1024.0, 1024) == -2.0
    for x in (0.0, 1.0, 512.0, 1023.0):
        assert image_u(x, 1024) < -0.5

    painter = QuadPainter()
    painter.fill_rect(0.0, 0.0, 10.0, 10.0, (255, 255, 255, 255))
    painter.text(0.0, 0.0, 100.0, 20.0, 0, "Ag", (255, 255, 255, 255))
    uvs = painter.vertices()[:, 2]
    assert (uvs >= 0.0).all(), "a glyph or rect u must never look like an image"


@pytest.mark.parametrize("texel", [0.0, 0.5, 37.25, 512.0, 1023.5])
def test_the_encoding_round_trips(texel):
    assert image_texel(image_u(texel, 1024), 1024) == pytest.approx(texel)


def test_the_encoding_is_affine_so_windowing_survives_it():
    """``QuadPainter.image`` interpolates between the two corners a resolver
    returns when a caller windows into an image with ``uv0``/``uv1``. An
    encoding that was not affine in the texel would decode that
    interpolation to the wrong column -- silently, as a sheared picture."""
    width = 256
    u0, u1 = image_u(0.0, width), image_u(64.0, width)
    for fraction in (0.0, 0.25, 0.5, 1.0):
        midpoint = u0 + fraction * (u1 - u0)
        assert image_texel(midpoint, width) == pytest.approx(64.0 * fraction)


# --------------------------------------------------------------------------- #
# The image atlas
# --------------------------------------------------------------------------- #
def test_a_texture_is_placed_once_and_keeps_its_region():
    atlas = ImageAtlas(64, 64)
    texture = Texture(8, 4)
    texture.fill((10, 20, 30, 255))
    first = atlas.region(texture)
    assert first is not None
    assert atlas.region(texture) == first


def test_a_second_texture_is_packed_beside_the_first():
    atlas = ImageAtlas(64, 64)
    left, right = Texture(8, 4), Texture(8, 4)
    left.fill((255, 0, 0, 255))
    right.fill((0, 255, 0, 255))
    (lu0, _), _ = atlas.region(left)
    (ru0, _), _ = atlas.region(right)
    assert image_texel(ru0, 64) > image_texel(lu0, 64)


def test_a_full_atlas_grows_rather_than_declining():
    """An image that does not fit used to be declined, and the painter's
    fallback drew it as a tinted rectangle -- with a white tint, a blank white
    box where a documentation figure should have been. The atlas now grows,
    keeping every live image's pixels."""
    atlas = ImageAtlas(16, 16, max_size=64)
    first, second = _solid(16, 8, 10), _solid(16, 8, 20)
    assert atlas.region(first) is not None
    assert atlas.region(second) is not None      # the next shelf down
    third = _solid(16, 8, 30)
    assert atlas.region(third) is not None       # no third shelf: grown
    assert (atlas.width, atlas.height) == (32, 32)
    assert _texels(atlas, first) == (16, 8, 10)
    assert _texels(atlas, second) == (16, 8, 20)
    assert _texels(atlas, third) == (16, 8, 30)


def test_growth_tells_a_consumer_to_upload_everything():
    atlas = ImageAtlas(16, 16, max_size=64)
    atlas.region(_keep := _solid(16, 16, 10))
    _, seen = atlas.dirty_since(-1)
    atlas.region(_more := _solid(16, 16, 20))      # grows
    rects, _ = atlas.dirty_since(seen)
    assert rects is None, "a consumer of the old size must re-upload the whole new texture"


def test_an_image_larger_than_the_atlas_is_stored_scaled_down():
    """A 3000 px screenshot in a 1024 atlas: stored at reduced size, drawn
    softer -- never declined, never blank."""
    atlas = ImageAtlas(16, 16, max_size=32, max_side=32)
    big = Texture(100, 50)
    big.fill((200, 100, 50, 255))
    region = atlas.region(big)
    assert region is not None
    w, h, red = _texels(atlas, big)
    assert (w, h) == (32, 16)
    assert red == 200


def test_images_that_do_not_fit_share_a_full_grown_atlas():
    atlas = ImageAtlas(16, 16, max_size=16)
    keep = _solid(16, 12, 10)
    atlas.region(keep)
    newcomer = _solid(16, 16, 90)
    assert atlas.region(newcomer) is not None
    assert _texels(atlas, newcomer) == (8, 8, 90)
    assert _texels(atlas, keep) == (8, 6, 10)


def test_no_image_is_lost_when_far_more_are_shown_than_fit():
    """Sixteen filled the atlas to the last texel; every further one was drawn as a blank box."""
    atlas = ImageAtlas(64, 64, max_size=64)
    shown = [_solid(16, 16, 20 + 3 * i) for i in range(50)]
    icon = _solid(2, 2, 7)
    for image in (*shown, icon):
        assert atlas.region(image) is not None
    for image, value in (*((image, 20 + 3 * i) for i, image in enumerate(shown)), (icon, 7)):
        w, h, stored = _texels(atlas, image)
        assert stored == value
        assert w * h >= (4 if image is icon else 16), "a small sign keeps its size, the pictures give way"


def test_a_reduced_image_gets_its_size_back_when_the_others_have_gone():
    import gc

    atlas = ImageAtlas(64, 64, max_size=64)
    kept, others = _solid(32, 32, 50), [_solid(32, 32, 100 + i) for i in range(12)]
    for image in (kept, *others):
        atlas.region(image)
    assert _texels(atlas, kept)[:2] < (32, 32)
    before = atlas.version
    for image in (kept, *others):
        atlas.region(image)
    assert atlas.version == before, "nothing is packed again while nothing changes"
    del others, image
    gc.collect()
    atlas.region(kept)
    assert _texels(atlas, kept) == (32, 32, 50)


def test_a_repack_moves_the_stored_texels_and_takes_a_new_revision_afterwards():
    atlas = ImageAtlas(32, 32, max_size=32)
    image, dead = _solid(8, 8, 40), _solid(8, 16, 90)
    atlas.region(dead)
    atlas.region(image)
    image.fill((77, 77, 77, 255))                  # changed, and not drawn since
    atlas.forget(dead)
    assert atlas._repack()
    atlas.region(image)
    assert _texels(atlas, image) == (8, 8, 77)


def test_a_stored_size_survives_a_repack():
    import gc

    atlas = ImageAtlas(16, 16, max_size=16)
    dead = _solid(16, 8, 1)
    atlas.region(dead)
    small = _solid(32, 16, 70)                    # stored at 16x8
    atlas.region(small)
    del dead
    gc.collect()
    atlas.region(_solid(16, 12, 5))               # forces a repack
    assert _texels(atlas, small)[:2] == (16, 8)
    assert _texels(atlas, small)[2] == 70


def _solid(width, height, value):
    texture = Texture(width, height, filter="nearest")
    texture.fill((value, value, value, 255))
    return texture


def _texels(atlas, texture):
    """The atlas' copy of *texture*: ``(w, h, first texel's red)``."""
    _ref, _rev, x, y, w, h = atlas._placed[id(texture)]
    return w, h, int(atlas.pixels[y, x, 0])


def test_a_new_texture_at_a_dead_ones_id_gets_its_own_pixels_and_size():
    """An id is only unique among live objects. ndXplorer makes a new
    texture per redraw of its map; one allocated where a dead one was got
    its id, both were at revision 0, and the atlas handed back the dead
    map -- at the dead map's size. The allocator is not deterministic, so
    the reuse is played here the way it happens: the dead one's entry
    under the new one's id."""
    import gc

    atlas = ImageAtlas(64, 64)
    old = _solid(8, 4, 200)
    atlas.region(old)
    entry = atlas._placed.pop(id(old))
    del old
    gc.collect()
    new = _solid(4, 4, 50)
    atlas._placed[id(new)] = entry
    assert atlas.region(new) is not None
    assert _texels(atlas, new) == (4, 4, 50)


def test_textures_replaced_over_and_over_never_fill_the_atlas():
    """A map redrawn with a new colour scale is a new texture each time.
    Every one used to take fresh space, until the atlas was full and the
    map drew as a blank tinted box for the rest of the session."""
    import gc

    atlas = ImageAtlas(64, 64)
    live = None
    for i in range(500):
        size = (16, 16) if i % 3 else (20, 12)
        live = _solid(*size, i % 250 + 1)
        assert atlas.region(live) is not None, f"declined at redraw {i}"
        assert _texels(atlas, live) == (*size, i % 250 + 1)
        gc.collect()


def test_a_forgotten_spot_is_reused():
    atlas = ImageAtlas(16, 16)
    first, second = _solid(16, 8, 10), _solid(16, 8, 20)
    atlas.region(first)
    atlas.region(second)
    atlas.forget(first)
    third = _solid(16, 8, 30)
    assert atlas.region(third) is not None
    assert _texels(atlas, third) == (16, 8, 30)
    assert _texels(atlas, second) == (16, 8, 20)


def test_a_full_atlas_packs_its_live_images_again():
    """Dead space no newcomer fits in by itself is won back by packing
    what is still alive from the top left; the live images keep their
    pixels."""
    import gc

    atlas = ImageAtlas(16, 16)
    keep = _solid(4, 4, 70)
    atlas.region(keep)
    dead = [_solid(4, 4, 1) for _ in range(3)]      # the rest of the top shelf
    for texture in dead:
        atlas.region(texture)
    tall = _solid(16, 12, 2)                        # the rest of the atlas
    assert atlas.region(tall) is not None
    del dead, tall
    gc.collect()
    wide = _solid(12, 12, 90)                       # fits no dead spot alone
    assert atlas.region(wide) is not None
    assert _texels(atlas, wide) == (12, 12, 90)
    assert _texels(atlas, keep) == (4, 4, 70)


def test_a_handle_that_is_not_a_texture_is_declined_rather_than_guessed_at():
    assert ImageAtlas(32, 32).region("just a string") is None
    assert ImageAtlas(32, 32).region(object()) is None


def test_the_pixels_land_premultiplied():
    """The shader multiplies by the tint and composites with
    ``one, one_minus_src_alpha``. Straight alpha here is a light halo
    around every soft edge."""
    atlas = ImageAtlas(8, 8)
    texture = Texture(2, 1)
    texture.set_pixel(0, 0, (200, 100, 50, 128))
    texture.set_pixel(1, 0, (200, 100, 50, 255))
    atlas.region(texture)
    faded = atlas.pixels[0, 0]
    opaque = atlas.pixels[0, 1]
    assert tuple(int(v) for v in faded) == (100, 50, 25, 128)
    assert tuple(int(v) for v in opaque) == (200, 100, 50, 255)


def test_a_changed_texture_is_rewritten_and_an_unchanged_one_is_not():
    """A live camera frame changes every frame and a colour map almost
    never; ``revision`` is what tells the two apart, and ``version`` is what
    an uploader watches."""
    atlas = ImageAtlas(16, 16)
    texture = Texture(4, 4)
    texture.fill((255, 0, 0, 255))
    atlas.region(texture)
    settled = atlas.version
    atlas.region(texture)
    assert atlas.version == settled, "an unchanged texture was re-copied"

    texture.fill((0, 0, 255, 255))
    atlas.region(texture)
    assert atlas.version > settled
    assert tuple(int(v) for v in atlas.pixels[0, 0]) == (0, 0, 255, 255)


def test_the_region_insets_by_half_a_texel():
    """So a linear sample at the edge of one image cannot reach into the one
    packed beside it."""
    atlas = ImageAtlas(64, 64)
    texture = Texture(8, 4)
    (u0, v0), (u1, v1) = atlas.region(texture)
    assert image_texel(u0, 64) == pytest.approx(0.5)
    assert image_texel(u1, 64) == pytest.approx(7.5)
    assert (v0, v1) == pytest.approx((0.5, 3.5))


def test_the_painter_and_the_atlas_agree_on_a_windowed_image():
    """End to end, without a GPU: the painter windows into the region the
    atlas returned, and the shader's own arithmetic decodes it back to the
    right half of the picture."""
    atlas = ImageAtlas(128, 128)
    texture = Texture(20, 10)
    painter = QuadPainter()
    painter.image_uv_resolver = atlas.region
    painter.image(0.0, 0.0, 10.0, 10.0, texture, uv0=(0.5, 0.0), uv1=(1.0, 1.0))

    quad = np.asarray(painter._data, dtype=float)
    left, right = quad[4], quad[6]
    # half a texel in from the left of the right-hand half, and half a texel
    # short of the far edge
    assert image_texel(left, 128) == pytest.approx(0.5 + 0.5 * 19.0)
    assert image_texel(right, 128) == pytest.approx(19.5)


# --------------------------------------------------------------------------- #
# The dirty log
# --------------------------------------------------------------------------- #
def test_only_what_changed_is_reported_dirty():
    """A 1024x1024 atlas re-uploaded whole is 4 MB per frame to move a
    512x512 picture, and putting 4 MB back into the frame's critical path is
    most of the cost that drawing quads removed."""
    atlas = ImageAtlas(64, 64)
    seen = atlas.version
    left, right = Texture(8, 4), Texture(4, 4)
    atlas.region(left)
    atlas.region(right)
    rects, seen = atlas.dirty_since(seen)
    assert rects == [(0, 0, 8, 4), (8, 0, 4, 4)]
    assert atlas.dirty_since(seen)[0] == []

    left.fill((1, 2, 3, 255))
    atlas.region(left)
    assert atlas.dirty_since(seen)[0] == [(0, 0, 8, 4)]


def test_two_consumers_each_get_their_own_answer():
    """A version and a log, not a dirty flag: a flag the window clears
    leaves an offscreen grab drawing stale texels. That has happened -- the
    window drew Japanese and the grab drew blanks."""
    atlas = ImageAtlas(64, 64)
    window = grab = atlas.version
    texture = Texture(4, 4)
    atlas.region(texture)

    rects, window = atlas.dirty_since(window)
    assert rects == [(0, 0, 4, 4)]
    # the second consumer has not asked yet, and must still be told
    rects, grab = atlas.dirty_since(grab)
    assert rects == [(0, 0, 4, 4)]
    assert atlas.dirty_since(window)[0] == []


def test_a_consumer_further_behind_than_the_log_is_told_everything():
    """Slow and correct beats fast and wrong: a texture that missed some
    writes shows stale texels for as long as nothing else touches them."""
    atlas = ImageAtlas(64, 64)
    for _ in range(DIRTY_LOG + 2):
        handle = Texture(1, 1)
        atlas.region(handle)
        atlas.forget(handle)
    assert atlas.dirty_since(0)[0] is None


# --------------------------------------------------------------------------- #
# The combined glyph atlas
# --------------------------------------------------------------------------- #
def test_the_uploaded_atlas_is_both_halves():
    """``Atlas.cell_of`` returns coordinates in the *combined* space, so a
    host that uploads only the baked PNG samples past the end of its own
    texture for any character the baker never saw. Out of bounds that is a
    crash; in bounds it is silently the wrong glyph, which is the version
    that ships."""
    atlas = load_atlas()
    pixels = atlas_pixels(atlas)
    assert pixels.shape == (atlas.texture_height, atlas.size[0], 4)
    assert pixels.dtype == np.uint8
    assert pixels[:atlas.baked_height, :, 3].any(), "the baked half is blank"


@pytest.mark.skipif(load_atlas().cache is None,
                    reason="no glyph rasteriser on this machine; the atlas "
                           "draws its placeholder instead")
def test_a_cached_glyph_reaches_the_uploaded_atlas():
    atlas = load_atlas()
    before = atlas.cache.version
    for char in BEYOND_THE_BAKED.split():
        cell = atlas.cell_of(char)
        assert cell is not None
    if atlas.cache.version == before:
        pytest.skip("this machine's font rasteriser has no glyph for the requested characters")
    pixels = atlas_pixels(atlas)
    assert pixels[atlas.baked_height:, :, 3].any(), (
        "a character the baker never saw was rasterised into the cache but "
        "did not reach the buffer the host uploads")



@pytest.mark.skipif(load_atlas().cache is None, reason="no glyph rasteriser")
def test_the_buffer_is_rebuilt_when_the_cache_grows():
    """The cache bumps ``version`` for every glyph it stores, and that -- not
    a consumed dirty list -- is what each consumer watches, so any number of
    devices can be fed from one cache."""
    atlas = load_atlas()
    atlas_pixels(atlas)
    before = atlas.cache.version
    atlas.cell_of("Ж")          # Cyrillic Zhe: never baked
    if atlas.cache.version == before:
        pytest.skip("this checkout's rasteriser has no glyph for it")
    pixels = atlas_pixels(atlas)
    assert pixels[atlas.baked_height:, :, 3].any()


def test_the_coverage_is_the_alpha_of_the_combined_atlas():
    """What the renderer uploads, one channel, is what the shader used to sample."""
    atlas = load_atlas()
    atlas.cell_of("Ж")
    np.testing.assert_array_equal(atlas_coverage(atlas), atlas_pixels(atlas)[..., 3])


def test_the_decoder_needs_no_toolkit_and_agrees_with_the_one_that_does():
    """Two decoders, one answer. The fast road is Qt's, through
    ``qt_painter``; the slow one is :mod:`emtk.testing`'s, and it is what
    runs on a machine with no toolkit at all. If they ever disagreed, the
    GPU path would draw differently depending on what happened to be
    installed."""
    from emtk.gpu_atlas import png_decode  # noqa: PLC0415
    from emtk.testing import png_decode as slow  # noqa: PLC0415

    data = load_atlas().image_path.read_bytes()
    fast_w, fast_h, fast = png_decode(data)
    slow_w, slow_h, pure = slow(data)
    assert (fast_w, fast_h) == (slow_w, slow_h)
    assert bytes(fast) == bytes(pure)


def test_the_atlas_decodes_without_importing_a_toolkit():
    """The GPU hosts exist so a process need not load Qt; reading the atlas
    must not load it either when Pillow can do the job."""
    import subprocess
    import sys

    pytest.importorskip("PIL")
    code = ("import sys\n"
            "from emtk.font import load_atlas\n"
            "from emtk.gpu_atlas import png_decode\n"
            "png_decode(load_atlas().image_path.read_bytes())\n"
            "print(','.join(m for m in sys.modules if m.split('.')[0] in "
            "('qtpy', 'PyQt5', 'PyQt6', 'PySide2', 'PySide6')))\n")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == ""


def test_a_full_but_fragmented_atlas_packs_again_instead_of_declining():
    """Shelves open at the height of their first image, so a short image followed by
    a tall one wastes the space under the short one. With nothing dead to win back
    the atlas did not repack, could not grow, and halved the newcomer down to
    nothing: a 4096 x 4096 atlas 60 % full declined a 1 x 1 glyph (the help
    reader's documentation sweep). Packing by height makes the room."""
    atlas = ImageAtlas(64, 64, max_size=64)
    kept = [_solid(32, 8, 10), _solid(32, 32, 20), _solid(32, 8, 30), _solid(32, 32, 40)]
    for image in kept:
        assert atlas.region(image) is not None
    newcomer = _solid(32, 16, 50)
    assert atlas.region(newcomer) is not None
    assert atlas._placed[id(newcomer)][4:] == (32, 16), "stored at its own size"
    for image, value in zip(kept, (10, 20, 30, 40)):
        assert _texels(atlas, image) == (image.width, image.height, value)
    assert _texels(atlas, newcomer) == (32, 16, 50)


def test_the_tail_of_a_closed_shelf_takes_a_narrower_image():
    """A shelf closes when the next image is wider than what is left of it, and its
    tail was lost for good. After a repack by height a page of wide figures (two
    1900 px screenshots to a 4096 px row) left only those tails free, so a 4096 x 4096
    atlas 66 % full declined a 1 x 1 glyph and the help reader's page failed to draw."""
    atlas = ImageAtlas(64, 64, max_size=64)
    kept = [_solid(40, 32, 10), _solid(40, 32, 20), _solid(24, 32, 30)]
    for image in kept:
        assert atlas.region(image) is not None
    newcomer = _solid(24, 32, 40)
    assert atlas.region(newcomer) is not None
    assert atlas._placed[id(newcomer)][4:] == (24, 32), "stored at its own size"
    glyph = _solid(1, 1, 50)
    atlas.forget(newcomer)
    assert atlas.region(glyph) is not None
    for image, value in zip(kept, (10, 20, 30)):
        assert _texels(atlas, image) == (image.width, image.height, value)


def test_a_truly_full_atlas_repacks_once_not_per_halving():
    """When packing cannot make room the newcomer is halved; each halving must not
    rewrite every live image again."""
    atlas = ImageAtlas(64, 64, max_size=64)
    kept = [_solid(64, 32, 10), _solid(64, 31, 20)]
    for image in kept:
        atlas.region(image)
    writes = []
    original = atlas._write
    atlas._write = lambda *a, **k: (writes.append(a[2]), original(*a, **k))
    atlas.region(_late := _solid(64, 8, 30))
    rewritten = [w for w in writes if w is not _late]
    assert len(rewritten) <= len(kept)
