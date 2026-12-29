"""The interface on the GPU: one renderer, one draw call.

What it is for
--------------
:class:`~.quad_painter.QuadPainter` emits *vertices* instead of rasterising: a
frame of interface is a few hundred rectangles and a few thousand glyphs, which
as vertices is kilobytes. :class:`WgpuRenderer` turns them into pixels. Every
window of emtk draws through it: :mod:`emtk.native` on the desktop,
:mod:`emtk.web` in a page, and an application that renders its own scene and
wants emtk's interface on top.

Why WGSL and not GLSL
---------------------
emtk is **WGSL-native**. ``wgsl/ui.wgsl`` is the toolkit's shader, and it is
the *same file* a wgpu application embedding emtk loads -- a second shading
language would mean two shaders to keep in step for one pipeline, and they
would not stay in step: the failure is not a crash but a panel that looks
subtly wrong in one of the two programs, months later.

One draw call, and why that is the whole design
-----------------------------------------------
The entire interface -- panels, menus, text, images -- is **one** ``draw``.
Two things make that possible and both are unusual:

* **The clip rectangle rides on the vertex** rather than being a scissor
  rect. A scissor would split the frame into one draw call per clip, and
  menus alone would multiply that.
* **A rectangle samples the atlas's opaque block.** There is no "is this
  text" branch and no second pipeline: the difference between a panel
  background and a letter is which texels the quad points at.

:attr:`WgpuRenderer.draw_calls` counts them, and a test asserts the number
is one.

Premultiplied out, always
-------------------------
The fragment stage emits ``vec4(rgb * a, a)`` and the blend state is
``one, one_minus_src_alpha``. Straight alpha is the trap here: it darkens
every antialiased glyph edge, which is invisible on a dark panel and obvious
the moment the background is white.

Images
------
Image quads point at a **second** texture and say so by carrying a
**negative u** -- see :func:`~.gpu_atlas.image_u`. The fragment stage tests
``u < -0.5`` and selects. That keeps one draw call, one vertex format and
one pipeline, and it keeps images in the interface's own draw order, so text
drawn after an image lands *on* it rather than under it.

Nothing in :class:`~.quad_painter.QuadPainter` had to change for this. The
painter already asks the host where an image lives, through
``image_uv_resolver``; the encoding is the *host's* answer, which is exactly
where knowledge of the host's own textures belongs.

The renderer needs no window and no toolkit
-------------------------------------------
:class:`WgpuRenderer` is a plain object. It draws into a view someone else
supplies -- a window's swapchain texture, or, through :meth:`~WgpuRenderer.grab`,
an offscreen one it makes itself. That is what makes the GPU path testable
without a display: an adapter is all it takes, and the result is a NumPy
array to assert on.

Every heavy import here happens on first **use**, so ``import emtk.wgpu_host``
in a headless process costs nothing.

Bind groups
-----------
The shader's bindings are **group 1**, and group 0 is left empty. That is
not an oversight. An application that embeds emtk's interface in its own
render pass typically prepends a shared prelude declaring group 0 to every
shader it loads; a file that claimed group 0 could not be that file too.
Binding one empty group is what one shader costs instead of two.
"""
from __future__ import annotations

import logging
import sys
import threading

from .gpu_atlas import (
    ATTRIBUTES,
    BAKED_FONT_PT,
    IMAGE_ATLAS_SIZE,
    VERTEX_BYTES,
    ImageAtlas,
    atlas_coverage,
    image_texel,
    image_u,
)
from .wgsl import UI_SHADER, load_wgsl

#: The frosted-backdrop shader (:meth:`WgpuRenderer._render_frosted`).
BACKDROP_SHADER = "backdrop.wgsl"

__all__ = [
    "WgpuRenderer",
    "ImageAtlas",
    "ui_bind_group_layout_entries",
    "ui_bind_group_entries",
    "ui_samplers",
    "coverage_shader",
    "default_device",
    "NoGraphicsDevice",
    "is_lost",
    "device_is_lost",
    "replace_device",
    "OPTIONAL_FEATURES",
    "MAX_LOSSES",
    "image_u",
    "image_texel",
    "UI_SHADER",
    "TEXTURE_FORMAT",
    "UNIFORM_FLOATS",
    "BAKED_FONT_PT",
    "IMAGE_ATLAS_SIZE",
]

logger = logging.getLogger(__name__)

#: The format an offscreen :meth:`WgpuRenderer.grab` renders into. A window
#: uses whatever its surface prefers, which is usually a ``*-srgb`` variant;
#: this one is linear, so a grab reads back the bytes the shader wrote and a
#: test comparing it against the CPU rasteriser compares like with like.
TEXTURE_FORMAT = "rgba8unorm"

#: Floats in the shader's ``UiUniforms``: viewport, atlas, atlas2 -- six,
#: padded to eight. WGSL rounds a uniform struct's size up to a multiple of
#: 16 bytes, and a buffer smaller than the struct is a validation error on
#: some backends and silence on others, which is the worse half.
UNIFORM_FLOATS = 8


# --------------------------------------------------------------------------- #
# Lazy imports
# --------------------------------------------------------------------------- #
def _numpy():
    """NumPy, imported on use."""
    import numpy  # noqa: PLC0415

    return numpy


def _wgpu():
    """The GPU seam, :mod:`emtk.gpu.api`, spelled like the binding.

    Not ``wgpu`` itself: the constants are the specification's and the
    adapter comes from whichever backend is live -- ``wgpu-py`` on the
    desktop, the browser's ``navigator.gpu`` in a page -- so this renderer
    draws in both without knowing which. Importing the seam imports no
    binding; asking it for an adapter without ``wgpu`` installed raises
    ``ImportError`` there.
    """
    from .gpu import api  # noqa: PLC0415

    return api


#: The adapter and device shared by every renderer that did not ask for its
#: own. Requesting a device is not free and a machine has one GPU; a test
#: file that made one per test spends more time in the driver than in the
#: tests.
_DEVICE = None
_DEVICE_LOCK = threading.Lock()

#: Devices a window may lose in a row, without a frame in between, before it gives up. A driver
#: that fails at once every time must not keep the machine busy.
MAX_LOSSES = 3


#: Features asked for when the adapter has them. ``timestamp-query`` measures what a pass costs on
#: the graphics device; emtk itself draws without it.
OPTIONAL_FEATURES = ("timestamp-query",)


#: What helps on a machine where no graphics device can be had, by :data:`sys.platform`.
_WITHOUT_ADAPTER = {
    "linux": "Install the Vulkan driver of the graphics card. On a virtual machine, over remote access or "
             "without a graphics card, Mesa's software driver is enough (package mesa-vulkan-drivers).",
    "win32": "Update the driver of the graphics card (it needs Direct3D 12 or Vulkan).",
    "darwin": "macOS needs a graphics card with Metal, also in a virtual machine.",
}


class NoGraphicsDevice(RuntimeError):
    """This machine offers no graphics device emtk can draw with; the text says what helps."""

    def __init__(self, reason: object = "") -> None:
        help_ = _WITHOUT_ADAPTER.get(sys.platform, "Install or update the driver of the graphics card.")
        reason = " ".join(str(reason).split())
        super().__init__("No graphics device was found on this computer. " + help_
                         + (f" (Reported by the system: {reason})" if reason else ""))


def _request_device(adapter):
    """A device with :data:`OPTIONAL_FEATURES`, as far as the adapter has them, or without any."""
    offered = getattr(adapter, "features", None) or ()
    wanted = [name for name in OPTIONAL_FEATURES if name in offered]
    if wanted:
        try:
            return adapter.request_device_sync(required_features=wanted)
        except Exception as error:  # noqa: BLE001 - offered, and refused all the same
            logger.info("the graphics device comes without %s: %s", ", ".join(wanted), error)
    return adapter.request_device_sync()


def default_device():
    """The ``GPUDevice`` of this process: one for all windows, renderers and computations.

    It is requested once. A program that draws or computes with emtk's device asks for it here
    each time rather than keeping it: when the device was lost (:func:`is_lost`, asked in every
    call; some 20 µs) a new one is returned, the same to everybody. What was made on the old one
    -- textures, buffers, pipelines -- has to be made again; ``device is not the_one_before`` says
    when. emtk never destroys the device, nor does it give it up when the last window closes.

    Its limits are those of the adapter. :data:`OPTIONAL_FEATURES` are there where the machine has
    them (``"timestamp-query" in device.features``).

    Returns
    -------
    wgpu.GPUDevice

    Raises
    ------
    NoGraphicsDevice
        If no adapter can be had (a ``RuntimeError``). Raised rather than
        returning ``None``, which a caller would carry three calls further
        before failing on something that does not mention the GPU.
    """
    global _DEVICE
    device = _DEVICE
    if device is not None and not is_lost(device):
        return device
    with _DEVICE_LOCK:  # two threads asking first get the same device
        if _DEVICE is not None and _DEVICE is not device:
            return _DEVICE
        if device is not None:
            logger.warning("the graphics device was lost; a new one takes its place")
            _DEVICE = None
        wgpu = _wgpu()
        try:
            adapter = wgpu.gpu.request_adapter_sync(power_preference="high-performance")
        except RuntimeError as error:
            if sys.platform == "emscripten":
                raise  # the browser's own message says what to do there
            raise NoGraphicsDevice(error) from error
        if adapter is None:
            raise NoGraphicsDevice()
        _DEVICE = _request_device(adapter)
        return _DEVICE


def is_lost(device) -> bool:
    """Whether *device* is gone, found out by asking it for four bytes.

    In a browser the answer to that comes later, as a message; there this is always ``False``.
    """
    try:
        buffer = device.create_buffer(size=4, usage=_wgpu().BufferUsage.COPY_DST)
    except Exception as error:  # noqa: BLE001 - only one of them means "lost"
        return device_is_lost(error)
    destroy = getattr(buffer, "destroy", None)
    if callable(destroy):
        destroy()
    return False


def device_is_lost(error: BaseException) -> bool:
    """Whether *error* says that the graphics device is gone.

    The driver was reset or updated, the graphics card was switched or taken away (a laptop that
    leaves its dock), or the machine slept: everything made on the device is gone with it.
    """
    text = str(error).lower()
    return "device is lost" in text or "device lost" in text or "device_lost" in text


def replace_device(lost):
    """The shared device in place of *lost*. All windows that lose it get the same new one."""
    global _DEVICE
    with _DEVICE_LOCK:
        if _DEVICE is lost:
            _DEVICE = None
    return default_device()


# --------------------------------------------------------------------------- #
# The shader's bindings, for anyone who draws with it
# --------------------------------------------------------------------------- #
def coverage_shader() -> str:
    """``ui.wgsl`` for a one-channel (``r8unorm``) glyph texture.

    The file reads the coverage from alpha, which is right for an application that
    uploads the RGBA atlas itself; this renderer uploads only the coverage
    (:func:`~.gpu_atlas.atlas_coverage`), which a one-channel texture returns in red.
    """
    source = load_wgsl(UI_SHADER)
    if source.count(").a;") != 1:
        raise RuntimeError("ui.wgsl no longer reads the glyph coverage in one place")
    return source.replace(").a;", ").r;")


def ui_bind_group_layout_entries() -> list:
    """The group-1 bind-group layout ``ui.wgsl`` declares, as layout entries.

    One definition for every pipeline that compiles ``ui.wgsl`` -- this
    renderer's, and an application's that draws emtk's interface inside its
    own render pass. A copy kept by the application goes stale the moment the
    shader gains a binding, and the failure is not an error at the change but
    a pipeline that no longer validates: a window cleared to its error colour.

    Bindings: 0 the uniforms (``UiUniforms``), 1 the glyph atlas, 2 its
    linear sampler, 3 the image atlas, 4 its linear sampler, 5 the nearest
    sampler for ``Texture(filter="nearest")``.
    """
    wgpu = _wgpu()
    fragment = wgpu.ShaderStage.FRAGMENT
    texture = {"sample_type": wgpu.TextureSampleType.float}
    sampler = {"type": wgpu.SamplerBindingType.filtering}
    return [
        # VERTEX|FRAGMENT: the vertex places the quad, the fragment decodes
        # the image quads' uvs against `atlas2`.
        {"binding": 0, "visibility": wgpu.ShaderStage.VERTEX | fragment,
         "buffer": {"type": wgpu.BufferBindingType.uniform}},
        {"binding": 1, "visibility": fragment, "texture": dict(texture)},
        {"binding": 2, "visibility": fragment, "sampler": dict(sampler)},
        # The image atlas. Zero texels are transparent, so it binds
        # harmlessly empty for an interface that shows no pictures.
        {"binding": 3, "visibility": fragment, "texture": dict(texture)},
        {"binding": 4, "visibility": fragment, "sampler": dict(sampler)},
        # Nearest texel, for textures drawn block by block (a histogram).
        {"binding": 5, "visibility": fragment, "sampler": dict(sampler)},
    ]


def ui_samplers(device) -> tuple:
    """``(linear, nearest)`` samplers for :func:`ui_bind_group_entries`.

    Linear for the atlases -- the glyphs are baked supersampled and sampled
    down, so filtering is what turns coverage into a smooth edge -- and
    nearest for textures drawn texel by texel.
    """
    wgpu = _wgpu()
    linear = device.create_sampler(
        label="emtk.ui.sampler",
        mag_filter=wgpu.FilterMode.linear, min_filter=wgpu.FilterMode.linear,
    )
    nearest = device.create_sampler(
        label="emtk.ui.sampler.nearest",
        mag_filter=wgpu.FilterMode.nearest, min_filter=wgpu.FilterMode.nearest,
    )
    return linear, nearest


def ui_bind_group_entries(uniform_buffer, atlas_view, image_view,
                          linear_sampler, nearest_sampler) -> list:
    """The group-1 bind-group entries matching :func:`ui_bind_group_layout_entries`."""
    return [
        {"binding": 0, "resource": {"buffer": uniform_buffer, "offset": 0,
                                    "size": uniform_buffer.size}},
        {"binding": 1, "resource": atlas_view},
        {"binding": 2, "resource": linear_sampler},
        {"binding": 3, "resource": image_view},
        {"binding": 4, "resource": linear_sampler},
        {"binding": 5, "resource": nearest_sampler},
    ]


# --------------------------------------------------------------------------- #
# The renderer
# --------------------------------------------------------------------------- #
class WgpuRenderer:
    """Draw a :class:`~.quad_painter.QuadPainter` frame in one call.

    Separate from the widget on purpose, and more usefully so than in the
    OpenGL host: this needs **no window and no toolkit**. Give it a texture
    view and it draws into it; give it nothing and :meth:`grab` makes one and
    hands back the pixels. That is how the GPU path is tested on a machine
    with no display.

    Parameters
    ----------
    atlas : emtk.font.Atlas, optional
        The glyph atlas. Loaded if not given.
    images : ImageAtlas, optional
        Where :meth:`~.quad_painter.QuadPainter.image` handles are placed.
        One is made if none is given.
    device : wgpu.GPUDevice, optional
        Defaults to :func:`default_device`.
    format : str, optional
        The colour format of the views this will draw into. A pipeline is
        built per format, so a renderer that draws into a window *and* into
        an offscreen grab keeps both.

    Attributes
    ----------
    draw_calls : int
        How many draws the last frame issued. The whole design is this
        number staying at one -- 0 for an empty frame.

    Examples
    --------
    >>> import numpy as np, pytest
    >>> renderer = WgpuRenderer()                        # doctest: +SKIP
    >>> painter = renderer.painter()                     # doctest: +SKIP
    >>> painter.fill_rect(4, 4, 40, 20, (255, 0, 0, 255))  # doctest: +SKIP
    >>> pixels = renderer.grab(painter, 64, 32)          # doctest: +SKIP
    >>> pixels.shape                                     # doctest: +SKIP
    (32, 64, 4)
    """

    def __init__(self, atlas=None, images=None, device=None,
                 format: str = TEXTURE_FORMAT) -> None:
        from .font import load_atlas  # noqa: PLC0415

        self.atlas = atlas if atlas is not None else load_atlas()
        self.images = images if images is not None else ImageAtlas()
        self.format = str(format)
        self.draw_calls = 0
        #: Asked for the shared device, rather than given one: only then can a lost one be replaced.
        self._own_device = device is None
        #: Frosted frames that blurred, and that reused the blur (tests, profiling).
        self.frost_stats = {"blurred": 0, "reused": 0}
        self._forget(device)

    def _forget(self, device=None) -> None:
        """Start again on *device* (``None``: the shared one): nothing made on another is of use."""
        self._device = device
        self._module = None
        self._layout = None
        self._empty_layout = None
        self._empty_group = None
        self._sampler = None
        #: ``format -> pipeline``. One per colour format drawn into; a
        #: pipeline is bound to the format of its target and a window's is
        #: not the offscreen one's.
        self._pipelines: dict = {}
        self._atlas_texture = None
        self._atlas_size = (1, 1)
        #: The glyph-cache version last uploaded. Tracked **per renderer**,
        #: by version rather than by a dirty list: a list that is consumed
        #: can only ever feed one consumer, and there are several devices in
        #: play -- a window and an offscreen grab, each with its own texture.
        self._glyph_version = None
        self._image_texture = None
        #: ``(id(image atlas), its version)``. The identity matters as well
        #: as the version: a renderer handed a *different* image atlas whose
        #: version happens to match would otherwise keep drawing the old
        #: one's texels.
        self._image_version = None
        self._vertex_buffer = None
        self._vertex_capacity = 0
        self._uniform_buffer = None
        self._bind_group = None
        self._bind_key = None
        #: The frosted-backdrop pass (:meth:`_render_frosted`): its pipelines per
        #: format, its layout, and the offscreen textures by ``(name, size, format)``.
        self._blur_pipelines: dict = {}
        self._blur_layout = None
        #: What the last frosted frame blurred (:meth:`_render_frosted`): behind a modal window
        #: nothing usually changes, so an unchanged scene reuses its blur -- two cheap passes
        #: instead of rendering the scene and blurring it again every frame.
        self._frost_key = None
        self._blur_sampler = None
        self._blur_textures: dict = {}

    # -- lifecycle ------------------------------------------------------- #
    @property
    def device(self):
        """The ``GPUDevice`` this draws with, requested on first use."""
        if self._device is None:
            self._device = default_device()
        return self._device

    def painter(self, font_pt: float | None = None, scale: float = 1.0):
        """A :class:`~.quad_painter.QuadPainter` wired to this renderer.

        Parameters
        ----------
        font_pt : float, optional
            Point size of the interface font (default: the user's setting,
            :func:`emtk.type_scale.ui_font_pt`). Converted to the atlas's
            ``font_scale``: the atlas is a bitmap face, so there is no
            second size to bake.
        scale : float, optional
            Device pixels per interface pixel.

        Returns
        -------
        emtk.quad_painter.QuadPainter
            With :attr:`~.quad_painter.QuadPainter.image_uv_resolver` already
            pointed at this renderer's image atlas -- which is the one thing
            a caller building the painter itself reliably forgets, and the
            symptom is every image drawing as a flat tinted box.
        """
        from .quad_painter import QuadPainter  # noqa: PLC0415

        if font_pt is None:
            from .type_scale import ui_font_pt  # noqa: PLC0415

            font_pt = ui_font_pt()
        baked = float(getattr(self.atlas, "font_pt", BAKED_FONT_PT))
        painter = QuadPainter(
            atlas=self.atlas,
            scale=scale,
            font_scale=float(font_pt) / baked if baked else 1.0,
        )
        painter.image_uv_resolver = self.images.region
        return painter

    def _shader(self):
        """The compiled ``ui.wgsl`` module, built once per renderer."""
        if self._module is None:
            self._module = self.device.create_shader_module(
                label="emtk.ui", code=coverage_shader()
            )
        return self._module

    def _layouts(self):
        """``(empty group 0 layout, group 1 layout)``, built once.

        Group 0 is empty here and declared by an embedding application's
        prelude there; see the module docstring. An empty layout is legal,
        costs nothing, and is what lets both compile the *same* source.
        """
        if self._layout is not None:
            return self._empty_layout, self._layout
        device = self.device
        self._empty_layout = device.create_bind_group_layout(
            label="emtk.ui.group0", entries=[]
        )
        self._empty_group = device.create_bind_group(
            layout=self._empty_layout, entries=[]
        )
        self._layout = device.create_bind_group_layout(
            label="emtk.ui.group1", entries=ui_bind_group_layout_entries()
        )
        return self._empty_layout, self._layout

    def pipeline(self, format: str | None = None):
        """The render pipeline for *format*, built once per format.

        Parameters
        ----------
        format : str, optional
            Defaults to :attr:`format`.

        Returns
        -------
        wgpu.GPURenderPipeline
        """
        format = str(format or self.format)
        got = self._pipelines.get(format)
        if got is not None:
            return got

        wgpu = _wgpu()
        device = self.device
        empty_layout, layout = self._layouts()
        module = self._shader()
        # Premultiplied, as `ui.wgsl` outputs. Straight alpha here darkens
        # every antialiased glyph edge against a light background.
        blend = {
            "src_factor": wgpu.BlendFactor.one,
            "dst_factor": wgpu.BlendFactor.one_minus_src_alpha,
            "operation": wgpu.BlendOperation.add,
        }
        pipeline = device.create_render_pipeline(
            label=f"emtk.ui[{format}]",
            layout=device.create_pipeline_layout(
                bind_group_layouts=[empty_layout, layout]
            ),
            vertex={
                "module": module,
                "entry_point": "vs_ui",
                "buffers": [
                    {
                        "array_stride": VERTEX_BYTES,
                        "step_mode": "vertex",
                        # position, uv, colour, clip box -- see
                        # :data:`emtk.gpu_atlas.ATTRIBUTES`, which is the
                        # one place the layout is written down.
                        "attributes": [
                            {
                                "format": f"float32x{count}",
                                "offset": offset,
                                "shader_location": location,
                            }
                            for location, count, offset in ATTRIBUTES
                        ],
                    }
                ],
            },
            # No depth attachment: the interface is drawn in the order it
            # was emitted, and that order is what decides what covers what.
            fragment={
                "module": module,
                "entry_point": "fs_ui",
                "targets": [
                    {"format": format, "blend": {"color": blend, "alpha": blend}}
                ],
            },
            primitive={"topology": wgpu.PrimitiveTopology.triangle_list},
        )
        self._pipelines[format] = pipeline
        return pipeline

    # -- textures -------------------------------------------------------- #
    def _upload_atlas(self) -> None:
        """Create the glyph texture once, then patch the cache rows.

        Both halves, always: ``Atlas.cell_of`` returns coordinates in the
        *combined* space, so a host holding only the baked half samples past
        the end of its texture for any character the baker never saw -- out
        of bounds a hard failure, in bounds silently the **wrong glyph**.
        See :func:`~.gpu_atlas.atlas_coverage`.

        One channel (``r8unorm``): the shader reads only the coverage; see
        :func:`coverage_shader`.

        The baked rows are uploaded once; only the cache rows underneath are
        re-written, and only when a character has been rasterised since the
        last frame. Rebuilding the whole 640x3835 texture per new glyph
        would put back most of the cost that drawing quads removed.
        """
        np = _numpy()
        wgpu = _wgpu()
        cache = self.atlas.cache
        version = cache.version if cache is not None else -1
        if self._atlas_texture is not None and int(self.atlas.texture_height) != self._atlas_size[1]:
            # The glyph cache grew (rather than evict a glyph in use): a taller texture, all of it
            # written again; the bind group follows the texture, the uniforms its size.
            self._atlas_texture = None
        if self._atlas_texture is None:
            pixels = atlas_coverage(self.atlas)
            height, width = int(pixels.shape[0]), int(pixels.shape[1])
            self._atlas_texture = self.device.create_texture(
                label="emtk.ui.glyphs",
                size=(width, height, 1),
                format=wgpu.TextureFormat.r8unorm,
                usage=(wgpu.TextureUsage.TEXTURE_BINDING
                       | wgpu.TextureUsage.COPY_DST),
            )
            self.device.queue.write_texture(
                {"texture": self._atlas_texture, "origin": (0, 0, 0)},
                pixels,
                {"bytes_per_row": width, "rows_per_image": height},
                (width, height, 1),
            )
            self._atlas_size = (width, height)
            self._glyph_version = version
            return

        if version == self._glyph_version or cache is None:
            return
        patch = np.ascontiguousarray(cache.image[..., 3])
        rows, width = int(patch.shape[0]), int(patch.shape[1])
        if rows <= 0:
            return
        self.device.queue.write_texture(
            {"texture": self._atlas_texture,
             "origin": (0, int(self.atlas.baked_height), 0)},
            patch,
            {"bytes_per_row": width, "rows_per_image": rows},
            (width, rows, 1),
        )
        self._glyph_version = version

    def _upload_images(self) -> None:
        """Create the image texture once, then write what has changed.

        A live camera frame changes every frame and a colour map almost
        never; both go through here, so the atlas is asked *what* moved
        rather than re-uploaded whole. See
        :meth:`~.gpu_atlas.ImageAtlas.dirty_since`.
        """
        np = _numpy()
        wgpu = _wgpu()
        images = self.images
        # The atlas grows when its live images no longer fit (gpu_atlas.ImageAtlas._grow):
        # a new size is a new texture, as a new atlas is.
        identity = (id(images), images.width, images.height)
        if self._image_texture is None or self._image_version[0] != identity:
            limits = getattr(self.device, "limits", None) or {}
            limit = limits.get("max_texture_dimension_2d", limits.get("max-texture-dimension-2d"))
            if limit:
                images.max_size = min(images.max_size, int(limit))
            self._image_texture = self.device.create_texture(
                label="emtk.ui.images",
                size=(images.width, images.height, 1),
                format=wgpu.TextureFormat.rgba8unorm,
                usage=(wgpu.TextureUsage.TEXTURE_BINDING
                       | wgpu.TextureUsage.COPY_DST),
            )
            self._image_version = (identity, -1)
            self._bind_group = None

        if self._image_version[1] == images.version:
            return
        dirty, version = images.dirty_since(self._image_version[1])
        if dirty is None:
            dirty = [(0, 0, images.width, images.height)]
        for x, y, w, h in dirty:
            patch = np.ascontiguousarray(images.pixels[y:y + h, x:x + w])
            self.device.queue.write_texture(
                {"texture": self._image_texture, "origin": (int(x), int(y), 0)},
                patch,
                {"bytes_per_row": int(patch.shape[1]) * 4,
                 "rows_per_image": int(patch.shape[0])},
                (int(patch.shape[1]), int(patch.shape[0]), 1),
            )
        self._image_version = (identity, version)

    def _bind(self, width: float, height: float):
        """The group-1 bind group for a viewport of *width* x *height*.

        Kept between frames and rebuilt only when something in it moved: the
        uniform buffer is written in place, so a window that is not being
        resized rebuilds nothing at all.
        """
        np = _numpy()
        wgpu = _wgpu()
        device = self.device
        if self._sampler is None:
            self._sampler, self._nearest_sampler = ui_samplers(device)
        uniforms = np.zeros(UNIFORM_FLOATS, dtype=np.float32)
        uniforms[0:2] = (float(width), float(height))
        uniforms[2:4] = (float(self._atlas_size[0]), float(self._atlas_size[1]))
        uniforms[4:6] = (float(self.images.width), float(self.images.height))
        if self._uniform_buffer is None:
            self._uniform_buffer = device.create_buffer_with_data(
                data=uniforms,
                usage=wgpu.BufferUsage.UNIFORM | wgpu.BufferUsage.COPY_DST,
            )
        else:
            device.queue.write_buffer(self._uniform_buffer, 0, uniforms)

        key = (id(self._atlas_texture), id(self._image_texture))
        if self._bind_group is None or self._bind_key != key:
            _empty_layout, layout = self._layouts()
            self._bind_group = device.create_bind_group(
                label="emtk.ui.bind",
                layout=layout,
                entries=ui_bind_group_entries(
                    self._uniform_buffer,
                    self._atlas_texture.create_view(),
                    self._image_texture.create_view(),
                    self._sampler,
                    self._nearest_sampler,
                ),
            )
            self._bind_key = key
        return self._bind_group

    def _upload_vertices(self, data):
        """The vertex buffer holding *data*, grown only when it has to.

        An interface settles at a size within a frame or two, so after that
        a repaint writes into a live buffer rather than allocating one --
        which is the difference between a redraw and a redraw plus a
        driver allocation, every frame.
        """
        wgpu = _wgpu()
        payload = data.tobytes()
        if self._vertex_buffer is None or len(payload) > self._vertex_capacity:
            self._vertex_buffer = self.device.create_buffer(
                label="emtk.ui.vertices",
                size=max(len(payload), 4096),
                usage=wgpu.BufferUsage.VERTEX | wgpu.BufferUsage.COPY_DST,
            )
            self._vertex_capacity = self._vertex_buffer.size
        self.device.queue.write_buffer(self._vertex_buffer, 0, payload)
        return self._vertex_buffer

    # -- drawing --------------------------------------------------------- #
    def draw(self, render_pass, vertices, width: float, height: float,
             format: str | None = None) -> int:
        """Encode the interface into *render_pass*. One draw.

        Parameters
        ----------
        render_pass : wgpu.GPURenderPassEncoder
            Someone else's pass -- a 3-D viewport's second pass, say. The
            interface is drawn *into* it rather than over it in a pass of
            its own, so that what a program has already drawn stays under
            the panel with no extra target and no composite.
        vertices : numpy.ndarray or QuadPainter
            ``(n, 12)`` float32 straight from
            :meth:`~.quad_painter.QuadPainter.vertices`, or the painter
            itself.
        width, height : float
            Viewport size in **device** pixels -- the same space the vertex
            positions are in.
        format : str, optional
            The colour format of the pass's target. Defaults to
            :attr:`format`; pass it when drawing into a window whose surface
            prefers something else, or the pipeline will not match the
            attachment and wgpu will say so.

        Returns
        -------
        int
            :attr:`draw_calls`: 1 for any non-empty frame, 0 for an empty
            one.
        """
        np = _numpy()
        self.draw_calls = 0
        if hasattr(vertices, "vertices"):
            vertices = vertices.vertices()
        data = np.ascontiguousarray(vertices, dtype=np.float32)
        count = int(data.shape[0])
        if count == 0:
            return 0

        # Before the draw, not after: a glyph rasterised or an image written
        # while the quads were being built is needed by *this* frame, and
        # uploading it next frame shows one frame of the wrong texels.
        self._upload_atlas()
        self._upload_images()
        bind = self._bind(width, height)
        buffer = self._upload_vertices(data)

        render_pass.set_pipeline(self.pipeline(format))
        render_pass.set_bind_group(0, self._empty_group)
        render_pass.set_bind_group(1, bind)
        render_pass.set_vertex_buffer(0, buffer)
        render_pass.draw(count, 1, 0, 0)
        self.draw_calls = 1
        return 1

    def _ui_range(self, render_pass, bind, buffer, first: int, count: int,
                  format: str | None) -> None:
        """Draw vertices ``[first, first + count)`` of the uploaded frame into *render_pass*."""
        if count <= 0:
            return
        render_pass.set_pipeline(self.pipeline(format))
        render_pass.set_bind_group(0, self._empty_group)
        render_pass.set_bind_group(1, bind)
        render_pass.set_vertex_buffer(0, buffer)
        render_pass.draw(count, 1, first, 0)

    def _blur_pipeline(self, format: str, entry: str = "fs_blur"):
        """The fullscreen blur (``fs_blur``) or copy (``fs_copy``) pipeline of
        ``backdrop.wgsl`` for *format*."""
        got = self._blur_pipelines.get((format, entry))
        if got is not None:
            return got
        wgpu = _wgpu()
        device = self.device
        if self._blur_layout is None:
            self._blur_layout = device.create_bind_group_layout(
                label="emtk.backdrop.group0",
                entries=[
                    {"binding": 0, "visibility": wgpu.ShaderStage.FRAGMENT,
                     "texture": {"sample_type": wgpu.TextureSampleType.float}},
                    {"binding": 1, "visibility": wgpu.ShaderStage.FRAGMENT,
                     "sampler": {"type": wgpu.SamplerBindingType.filtering}},
                    {"binding": 2, "visibility": wgpu.ShaderStage.FRAGMENT,
                     "buffer": {"type": wgpu.BufferBindingType.uniform}},
                ],
            )
            self._blur_sampler = device.create_sampler(
                label="emtk.backdrop.sampler",
                # WebGPU's default address mode clamps to the edge, as a blur wants.
                mag_filter=wgpu.FilterMode.linear, min_filter=wgpu.FilterMode.linear,
            )
        module = device.create_shader_module(label="emtk.backdrop",
                                             code=load_wgsl(BACKDROP_SHADER))
        pipeline = device.create_render_pipeline(
            label=f"emtk.backdrop[{format},{entry}]",
            layout=device.create_pipeline_layout(bind_group_layouts=[self._blur_layout]),
            vertex={"module": module, "entry_point": "vs_fullscreen", "buffers": []},
            fragment={"module": module, "entry_point": entry,
                      "targets": [{"format": format}]},
            primitive={"topology": wgpu.PrimitiveTopology.triangle_list},
        )
        self._blur_pipelines[(format, entry)] = pipeline
        return pipeline

    def _blur_texture(self, name: str, width: int, height: int, format: str):
        """An offscreen target of the backdrop pass, kept while its size and format hold."""
        key = (name, width, height, format)
        texture = self._blur_textures.get(key)
        if texture is None:
            wgpu = _wgpu()
            for stale in [k for k in self._blur_textures if k[0] == name]:
                self._blur_textures.pop(stale)
            texture = self.device.create_texture(
                label=f"emtk.backdrop.{name}",
                size=(width, height, 1),
                format=format,
                usage=(wgpu.TextureUsage.RENDER_ATTACHMENT
                       | wgpu.TextureUsage.TEXTURE_BINDING),
            )
            self._blur_textures[key] = texture
        return texture

    def _blur_pass(self, encoder, source, target, format, step=(0.0, 0.0), sigma=1.0,
                   scissor=None, load=False) -> None:
        """Copy (*step* zero) or blur *source* into the view *target*."""
        np = _numpy()
        wgpu = _wgpu()
        device = self.device
        uniforms = np.array([step[0], step[1], sigma, 0.0], dtype=np.float32)
        buffer = device.create_buffer_with_data(
            data=uniforms, usage=wgpu.BufferUsage.UNIFORM)
        pipeline = self._blur_pipeline(format, "fs_copy" if tuple(step) == (0.0, 0.0) else "fs_blur")
        group = device.create_bind_group(
            layout=self._blur_layout,
            entries=[
                {"binding": 0, "resource": source.create_view()},
                {"binding": 1, "resource": self._blur_sampler},
                {"binding": 2, "resource": {"buffer": buffer, "offset": 0,
                                            "size": uniforms.nbytes}},
            ],
        )
        attachment = {"view": target, "resolve_target": None,
                      "load_op": "load" if load else "clear", "store_op": "store",
                      "clear_value": (0.0, 0.0, 0.0, 0.0)}
        render_pass = encoder.begin_render_pass(color_attachments=[attachment])
        if scissor is not None:
            render_pass.set_scissor_rect(*scissor)
        render_pass.set_pipeline(pipeline)
        render_pass.set_bind_group(0, group)
        render_pass.draw(3, 1, 0, 0)
        render_pass.end()

    def _blur_scene(self, encoder, bind, buffer, split, format, background, scene, half_a,
                    half_b, radius, w, h) -> None:
        """Render the frame's part before the backdrop into *scene* and blur it into *half_b*
        (horizontal into *half_a*, then vertical)."""
        attachment = {"view": scene.create_view(), "resolve_target": None,
                      "load_op": "clear", "store_op": "store",
                      "clear_value": _clear_value(background if background is not None
                                                  else (0, 0, 0, 0))}
        under = encoder.begin_render_pass(color_attachments=[attachment])
        self._ui_range(under, bind, buffer, 0, split, format)
        under.end()

        # sigma in taps = TAPS / 3 in backdrop.wgsl, so the tap spacing makes it *radius*.
        sigma_taps = 4.0
        spacing = max(float(radius), 0.5) / sigma_taps
        self._blur_pass(encoder, scene, half_a.create_view(), format,
                        step=(spacing / w, 0.0), sigma=sigma_taps)
        self._blur_pass(encoder, half_a, half_b.create_view(), format,
                        step=(0.0, spacing / h), sigma=sigma_taps)

    def _render_frosted(self, painter, width, height, view, background, format, mark) -> int:
        """:meth:`render` for a frame with a :meth:`~.quad_painter.QuadPainter.backdrop`.

        What was drawn before the marker is rendered into a texture, blurred into a
        half-size one (horizontal, then vertical) and drawn back: sharp everywhere,
        blurred inside the backdrop's rectangle. Then the rest of the frame -- the
        tint, the modal window and whatever comes after -- is drawn over it.

        Cheap on any renderer, a software rasteriser too: the blur runs at a quarter of the
        resolution (a Gaussian of a few pixels loses nothing there, upsampled linearly), and
        only when what lies behind changed -- the scene's vertices, size, format, radius,
        background and atlases are its key. An unchanged backdrop costs a full-size copy and
        the blurred rectangle: two one-tap passes before the window.
        """
        np = _numpy()
        format = str(format or self.format)
        data = np.ascontiguousarray(painter.vertices(), dtype=np.float32)
        count = int(data.shape[0])
        split, (bx, by, bw, bh), radius = mark
        split = max(0, min(int(split), count))
        self._upload_atlas()
        self._upload_images()
        bind = self._bind(width, height)
        buffer = self._upload_vertices(data)
        w, h = max(1, int(width)), max(1, int(height))
        # the blur's resolution: a quarter for a reach of a few pixels and more, else a half
        down = 4 if float(radius) >= 4.0 else 2
        hw, hh = max(1, w // down), max(1, h // down)
        scene = self._blur_texture("scene", w, h, format)
        half_a = self._blur_texture("half_a", hw, hh, format)
        half_b = self._blur_texture("half_b", hw, hh, format)
        device = self.device
        encoder = device.create_command_encoder(label="emtk.ui.frosted")
        key = (hash(data[:split].tobytes()), w, h, format, float(radius),
               tuple(background) if background is not None else None,
               self._glyph_version, self._image_version)
        if key != self._frost_key:
            self._blur_scene(encoder, bind, buffer, split, format, background, scene,
                             half_a, half_b, radius, w, h)
            self._frost_key = key
            self.frost_stats["blurred"] += 1
        else:
            self.frost_stats["reused"] += 1

        x0, y0 = max(0, int(bx)), max(0, int(by))
        x1, y1 = min(w, int(round(bx + bw))), min(h, int(round(by + bh)))
        if (x0, y0, x1, y1) != (0, 0, w, h):   # the sharp scene shows outside the backdrop
            self._blur_pass(encoder, scene, view, format)
        if x1 > x0 and y1 > y0:
            self._blur_pass(encoder, half_b, view, format, scissor=(x0, y0, x1 - x0, y1 - y0),
                            load=(x0, y0, x1, y1) != (0, 0, w, h))
        over = encoder.begin_render_pass(color_attachments=[
            {"view": view, "resolve_target": None, "load_op": "load", "store_op": "store"}])
        self._ui_range(over, bind, buffer, split, count - split, format)
        over.end()
        device.queue.submit([encoder.finish()])
        self.draw_calls = int(split > 0) + int(count > split)
        return self.draw_calls

    def render(self, vertices, width: float, height: float, view,
               background=None, format: str | None = None) -> int:
        """Draw into *view* in a pass of this renderer's own.

        Parameters
        ----------
        vertices : numpy.ndarray or QuadPainter
        width, height : float
            Viewport size in device pixels.
        view : wgpu.GPUTextureView
            What to draw into -- a window's current texture, usually.
        background : tuple, optional
            Cleared to first, as 0-255 RGB(A). ``None`` loads what is
            already there instead, which is what an interface drawn over a
            3-D scene wants.
        format : str, optional

        Returns
        -------
        int
            :attr:`draw_calls`.
        """
        marks = vertices.backdrops() if hasattr(vertices, "backdrops") else []
        if marks:
            # The first backdrop frosts; any later one (a question over a question) is
            # its tint only.
            return self._render_frosted(vertices, width, height, view, background,
                                        format, marks[0])
        device = self.device
        encoder = device.create_command_encoder(label="emtk.ui")
        attachment = {
            "view": view,
            "resolve_target": None,
            "load_op": "clear" if background is not None else "load",
            "store_op": "store",
        }
        if background is not None:
            attachment["clear_value"] = _clear_value(background)
        render_pass = encoder.begin_render_pass(color_attachments=[attachment])
        drawn = self.draw(render_pass, vertices, width, height, format=format)
        render_pass.end()
        device.queue.submit([encoder.finish()])
        return drawn

    def grab(self, vertices, width: int, height: int, background=(30, 32, 38)):
        """Render offscreen and read the pixels back.

        Parameters
        ----------
        vertices : numpy.ndarray or QuadPainter
        width, height : int
            Size in device pixels.
        background : tuple, optional
            0-255 RGB(A). ``None`` leaves the target transparent.

        Returns
        -------
        numpy.ndarray
            ``(height, width, 4)`` uint8 RGBA.

        Notes
        -----
        This is the half of the design that makes the GPU path *checkable*.
        Headless green is not the same as the app working -- a whole
        interface once went missing behind a clean render and a passing
        suite -- so a test that measures ink, and its bounding box, against
        the CPU rasteriser is worth more than any number of assertions
        about calls made.
        """
        try:
            return self._grab(vertices, int(width), int(height), background)
        except Exception as error:
            if not (self._own_device and device_is_lost(error)):
                raise
            logger.warning("the graphics device was lost; drawing on with a new one")
            self._forget(replace_device(self._device))
            return self._grab(vertices, int(width), int(height), background)

    def _grab(self, vertices, width: int, height: int, background):
        np = _numpy()
        wgpu = _wgpu()
        target = self.device.create_texture(
            label="emtk.ui.grab",
            size=(width, height, 1),
            format=TEXTURE_FORMAT,
            usage=(wgpu.TextureUsage.RENDER_ATTACHMENT
                   | wgpu.TextureUsage.COPY_SRC),
        )
        self.render(vertices, width, height, target.create_view(),
                    background=background, format=TEXTURE_FORMAT)
        raw = self.device.queue.read_texture(
            {"texture": target, "origin": (0, 0, 0)},
            {"bytes_per_row": width * 4, "rows_per_image": height},
            (width, height, 1),
        )
        return np.frombuffer(bytes(raw), np.uint8).reshape(height, width, 4)


def _clear_value(background) -> tuple:
    """A 0-255 colour as wgpu's 0-1 clear value.

    Colours are **bytes** in emtk and floats in wgpu. Handing 0-1 floats
    straight through is the mistake this exists to make impossible: it does
    not raise, it draws a black window.
    """
    values = tuple(float(c) / 255.0 for c in background[:4])
    if len(values) == 3:
        values += (1.0,)
    return values
