"""Per-frame cost of dense ``implot`` lines: a fit window's decay, model and residuals.

The frame this times is what ChiSurf's Burst MLE "Decay and fit" tab draws: a residual strip
(two NaN-gapped residual traces and a thick zero line) over a log-y decay plot (the VV|VH data
as markers, the model in its two fit windows, IRF and background per half, the VV|VH divider).
Each painter draws the same frames; the median is reported, in ms::

    python tools/bench_implot_lines.py [--channels 2000] [--frames 30] [--profile]

``--digest`` prints a hash of what each painter received (the triangles a
:class:`~emtk.testing.RecordingPainter` recorded, the pixels of a
:class:`~emtk.testing.PixelPainter`, the vertices of a :class:`~emtk.quad_painter.QuadPainter`),
so a change to the renderers can be checked to draw the same thing.
"""
from __future__ import annotations

import argparse
import cProfile
import hashlib
import pstats
import time

import numpy as np

import emtk
from emtk import implot
from emtk.quad_painter import QuadPainter
from emtk.testing import PixelPainter, RecordingPainter

W, H = 900, 640


def _curves(channels: int):
    rng = np.random.default_rng(7)
    half = channels // 2
    t = np.arange(half, dtype=float)
    irf = np.exp(-0.5 * ((t - 60.0) / 4.0) ** 2) * 5e3 + 0.05  # a measured IRF has a floor
    decay = np.convolve(irf, np.exp(-t / 120.0))[:half] / 40.0 + 2.0
    model = np.concatenate((decay, decay * 0.6))
    data = rng.poisson(model).astype(float)
    background = np.full(channels, 2.0)
    irf_full = np.concatenate((irf, irf * 0.6))
    windows = ((40, half - 20), (half + 40, channels - 20))
    res = np.full(channels, np.nan)
    for lo, hi in windows:
        res[lo:hi] = (data[lo:hi] - model[lo:hi]) / np.sqrt(np.maximum(model[lo:hi], 1.0))
    return np.arange(channels, dtype=float), data, model, irf_full, background, windows, res


def _gui(c) -> None:
    x, data, model, irf, bg, windows, res = c
    half = data.size // 2
    if implot.begin_plot("##wres", (W - 20, 140), implot.FLAGS_NO_LEGEND):
        implot.setup_axis_limits(implot.AXIS_Y1, -4.0, 4.0, implot.COND_ALWAYS)
        implot.plot_line("w.res.", x, res)
        implot.plot_line("w.res. 2", x, res * 0.5)
        implot.set_next_line_style((250, 250, 250, 255), 3.0)
        implot.plot_inf_lines("##zero", np.array([0.0]), flags=implot.INF_LINES_HORIZONTAL)
        implot.end_plot()
    if implot.begin_plot("##data", (W - 20, H - 200)):
        implot.setup_axis_scale(implot.AXIS_Y1, implot.SCALE_LOG10)
        implot.plot_inf_lines("##VV|VH", np.array([data.size / 2.0 - 0.5]))
        implot.plot_scatter("Data (VV|VH)", x, data, marker_size=1.8)
        for lo, hi in windows:
            seg = np.arange(lo, hi)
            implot.plot_line("Model (fit)", seg, model[seg])
        for label, values in (("IRF", irf), ("Background (fit)", bg)):
            for lo, hi in ((0, half), (half, data.size)):
                seg = np.arange(lo, hi)
                seg = seg[values[seg] > 0]
                implot.plot_line(label, seg, values[seg])
        implot.plot_stairs("Data (stairs)", x[:half], data[:half])
        implot.end_plot()


def _painters():
    return {
        "RecordingPainter": lambda: RecordingPainter(),
        "PixelPainter": lambda: PixelPainter(W, H),
        "QuadPainter": lambda: QuadPainter(),
    }


def _digest(name, p) -> str:
    h = hashlib.sha256()
    if name == "RecordingPainter":
        h.update(repr(p.triangles).encode())
        h.update(repr(p.fills).encode())
    elif name == "PixelPainter":
        h.update(bytes(p.px))
    else:
        h.update(np.ascontiguousarray(p.vertices()).tobytes() if hasattr(p, "vertices") else b"")
    return h.hexdigest()[:16]


def run(channels: int, frames: int, profile: bool, digest: bool) -> dict:
    c = _curves(channels)
    out = {}
    for name, make in _painters().items():
        storage, io = {}, emtk.IO()
        times = []
        prof = cProfile.Profile() if profile else None
        p = None
        for k in range(frames + 2):
            p = make()
            if prof is not None and k >= 2:
                prof.enable()
            t0 = time.perf_counter()
            with emtk.frame(p, (0, 0, W, H), io=io, storage=storage):
                emtk.begin("bench")
                _gui(c)
                emtk.end()
            dt = time.perf_counter() - t0
            if prof is not None:
                prof.disable()
            if k >= 2:  # the first frames fit the axes
                times.append(dt)
        times.sort()
        out[name] = 1e3 * times[len(times) // 2]
        line = f"{name:18s} {out[name]:8.2f} ms/frame (median of {frames})"
        if digest:
            line += f"  digest {_digest(name, p)}"
        print(line, flush=True)
        if prof is not None:
            pstats.Stats(prof).sort_stats("cumulative").print_stats(18)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--channels", type=int, default=2000)
    ap.add_argument("--frames", type=int, default=30)
    ap.add_argument("--profile", action="store_true")
    ap.add_argument("--digest", action="store_true")
    args = ap.parse_args(argv)
    run(args.channels, args.frames, args.profile, args.digest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
