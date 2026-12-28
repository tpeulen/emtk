"""Random input for an app, and what must hold after every frame of it.

:class:`Monkey` sends an app what a host sends -- moves, presses, drags, the wheel, keys, typed text,
input-method text, dropped files, resizes, focus lost in the middle of a drag -- in a random order that
only depends on its seed, draws a frame after each event and checks it. ``python tests/fuzz.py --help``
runs it for as long as you like and prints the seed and the step of a failure.
"""
from __future__ import annotations

import argparse
import random
import time
import traceback
import warnings

import numpy as np

from emtk import events, gallery, keys
from emtk.wgpu_host import WgpuRenderer

#: Text a person can paste or an input method can send, kind to unkind.
TEXTS = [
    "", " ", "a", "12.5", "-1e308", "1e999", "nan", "inf", "0x1f", "1,5", "τ₁ = 3.2 ns", "R_{0}^{6}", "_{", "^{}}",
    "مرحبا بالعالم", "שלום 123", "日本語テキスト", "é", "👩‍🔬👍🏽🇩🇪", "\u200b\u200d\ufeff", "\u202eabc\u202c", "\x00\x07\x1b[31m",
    "line one\nline two\r\nthree\ttab", "%s %d {0} {name}", "##only an id", "a##b##c", "###", "\ud800",
    "/a/very/long/folder/name/that/does/not/fit/anywhere/data_0001_of_9999.ptu", "x" * 3000, "long words " * 200,
]
SCALES = (1.0, 1.25, 1.5, 2.0, 3.0)
SIZES = [(1, 1), (2, 700), (900, 3), (40, 30), (160, 120), (333, 217), (640, 480), (1000, 700), (1920, 1080), (7680, 4320)]
_KEYS = sorted({value for name, value in vars(keys).items() if name.startswith("KEY_") and isinstance(value, int)})
_BUTTONS = (events.LEFT_BUTTON, events.LEFT_BUTTON, events.LEFT_BUTTON, events.RIGHT_BUTTON, events.MIDDLE_BUTTON)
_MODIFIERS = (0, 0, 0, 0, events.SHIFT_MODIFIER, events.CONTROL_MODIFIER, events.ALT_MODIFIER, events.META_MODIFIER)


class Broken(AssertionError):
    """A frame broke a rule; the message holds the seed, the step and the last events."""


class Monkey:
    """Random events for *app*, which has the control contract with the rich pointer hooks."""

    def __init__(self, app, seed: int, renderer: WgpuRenderer, size=(900, 600), scale: float = 1.0) -> None:
        self.app, self.seed, self.renderer = app, seed, renderer
        self.random = random.Random(seed)
        self.size, self.scale = size, scale
        self.pos, self.held = (0.0, 0.0), set()
        self.log: list[str] = []
        self.slowest = (0.0, "")
        self.step_no = 0

    # -- events ------------------------------------------------------------- #
    def _point(self) -> tuple[float, float]:
        r, (w, h) = self.random, self.size
        kind = r.random()
        if kind < 0.80:
            return r.uniform(0, w), r.uniform(0, h)
        if kind < 0.93:                                    # next to the last place: double clicks, small drags
            return self.pos[0] + r.uniform(-4, 4), self.pos[1] + r.uniform(-4, 4)
        return r.choice([(-1e6, -1e6), (1e6, 1e6), (-1.0, h / 2), (w, h), (0.0, 0.0)])

    def _event(self) -> str:
        r, app = self.random, self.app
        kind = r.choices(("move", "press", "release", "click", "drag", "wheel", "key", "text", "compose", "files", "resize",
                          "blur", "nothing"), (16, 6, 8, 26, 10, 8, 16, 6, 2, 1, 2, 1, 3))[0]
        modifiers, button = r.choice(_MODIFIERS), r.choice(_BUTTONS)
        if kind in ("move", "press", "click", "drag"):
            self.pos = self._point()
        x, y = self.pos
        if kind == "move":
            app.pointer_move(x, y, sum(self.held), modifiers)
        elif kind in ("press", "click", "drag"):
            app.pointer_move(x, y, sum(self.held), modifiers)
            app.pointer_press(x, y, button, modifiers, r.choice((1, 1, 1, 2, 3)))
            self.held.add(button)
            if kind == "drag":
                for _ in range(r.randint(1, 5)):
                    self.frame("drag")
                    self.pos = self._point()
                    app.pointer_move(*self.pos, sum(self.held), modifiers)
            if kind != "press":
                app.pointer_release(*self.pos, button, modifiers)
                self.held.discard(button)
        elif kind == "release":
            app.pointer_release(x, y, button, modifiers)
            self.held.discard(button)
        elif kind == "wheel":
            app.wheel(x, y, r.choice((-1, 1, -3, 3, -100, 100)), modifiers)
        elif kind == "key":
            key = r.choice(_KEYS)
            app.key(key, "", modifiers)
            if r.random() < 0.9 and hasattr(app, "key_release"):       # an optional hook, as for a host
                app.key_release(key, "", modifiers)
            return f"key {key} {modifiers}"
        elif kind == "text":
            text = r.choice(TEXTS)
            for piece in ([text] if r.random() < 0.5 else text[:8]):
                app.key(ord(piece[0]) if piece else 0, piece, 0)
            return f"text {text[:20]!r}"
        elif kind == "compose":
            text = r.choice(TEXTS)
            app.compose(text, r.randint(-1, len(text) + 1))
            return f"compose {text[:20]!r}"
        elif kind == "files" and hasattr(app, "on_files_dropped"):
            app.on_files_dropped([r.choice(TEXTS), "/no/such/file.ptu"])
        elif kind == "resize":
            self.size, self.scale = r.choice(SIZES), r.choice(SCALES)
        elif kind == "blur":                               # the host tells of no release: the pointer is gone
            app.pointer_move(-1.0, -1.0, 0, 0)
        return f"{kind} ({x:.0f}, {y:.0f}) button {button} modifiers {modifiers} size {self.size} scale {self.scale}"

    # -- frames ------------------------------------------------------------- #
    def frame(self, what: str = "") -> int:
        """Draw one frame and check it; the number of vertices."""
        painter = self.renderer.painter(scale=self.scale)
        start = time.perf_counter()
        self.app.draw(painter, 0.0, 0.0, float(self.size[0]), float(self.size[1]))
        vertices = painter.vertices()
        spent = time.perf_counter() - start
        if spent > self.slowest[0]:
            self.slowest = (spent, f"step {self.step_no}: {what}")
        if len(vertices) and not np.isfinite(vertices).all():
            raise AssertionError("a vertex is not a finite number")
        return len(vertices)

    def step(self) -> None:
        """One random event and the frame after it."""
        self.step_no += 1
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error")
                what = "?"
                what = self._event()
                self.log.append(what)
                self.frame(what)
        except Exception as error:
            last = "\n  ".join(self.log[-6:])
            raise Broken(f"seed {self.seed}, step {self.step_no}: {type(error).__name__}: {error}\n  {last}\n"
                         + traceback.format_exc()) from error

    def run(self, steps: int) -> Monkey:
        for _ in range(steps):
            self.step()
        return self

    def rest(self, frames: int = 400) -> int:
        """Let go of everything and count the frames until the app asks for no more of them."""
        for button in (events.LEFT_BUTTON, events.RIGHT_BUTTON, events.MIDDLE_BUTTON):
            self.app.pointer_release(*self.pos, button, 0)
        self.held.clear()
        end = time.monotonic() + 20.0
        for n in range(1, frames + 1):
            self.frame("rest")
            if not self.app.animating():
                return n
            if time.monotonic() > end:
                break
            time.sleep(0.004)
        raise Broken(f"seed {self.seed}: the app still asks for frames after {n} frames without input\n  "
                     + "\n  ".join(self.log[-6:]))


def stay_inside() -> None:
    """Random clicks reach neither the clipboard of the person at the machine nor a browser."""
    import webbrowser

    from emtk import clipboard

    clipboard.commands = clipboard.paste_commands = clipboard.image_commands = lambda *_a, **_k: []
    webbrowser.open = webbrowser.open_new = webbrowser.open_new_tab = lambda *_a, **_k: False


def page_app(title: str):
    """One gallery page that fills the window, as an app."""
    from emtk.app import ImApp

    page = gallery.Pages().page(title)

    def gui() -> None:
        from emtk import im

        x, y = im.get_main_viewport().pos
        w, h = im.get_main_viewport().size
        page.draw((x, y, w, h))

    return ImApp(gui)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=float, default=60.0)
    parser.add_argument("--steps", type=int, default=300, help="events per app before a new one starts")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--page", default="", help="one page of the gallery instead of all")
    parser.add_argument("--keep-going", action="store_true", help="collect the distinct failures")
    args = parser.parse_args()
    stay_inside()
    renderer, end, seed, seen = WgpuRenderer(), time.monotonic() + args.seconds, args.seed, {}
    titles = [args.page] if args.page else [page.title for page in gallery.Pages().pages]
    slow, runs = [], 0
    while time.monotonic() < end:
        title = titles[seed % len(titles)]
        monkey = Monkey(page_app(title), seed, renderer, scale=SCALES[seed % len(SCALES)])
        try:
            monkey.run(args.steps)
            monkey.rest()
        except Broken as error:
            text = str(error)
            where = [line for line in text.splitlines() if line.lstrip().startswith("File")][-1:] or [text.splitlines()[0]]
            key = (where[0].strip(), text.splitlines()[0].split(": ", 1)[-1][:80])
            if key not in seen:
                print(f"=== {title}\n{text}\n", flush=True)
            seen[key] = seen.get(key, 0) + 1
            if not args.keep_going:
                raise SystemExit(1) from None
        slow.append((*monkey.slowest, title, seed))
        runs, seed = runs + 1, seed + 1
    print(f"{runs} runs, {len(seen)} distinct failures")
    for key, n in sorted(seen.items(), key=lambda item: -item[1]):
        print(f"{n:4d}  {key[1]}  {key[0]}")
    for spent, what, title, seed in sorted(slow, reverse=True)[:6]:
        print(f"slowest {spent * 1e3:7.1f} ms  {title} seed {seed} {what}")


if __name__ == "__main__":
    main()
