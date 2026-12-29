"""The wrapping message box: long prompts fold, the box grows, Enter sends, Up recalls."""

from emtk import im
from emtk.app import ImApp
from emtk.events import SHIFT_MODIFIER
from emtk.keys import KEY_DOWN, KEY_END, KEY_HOME, KEY_RETURN, KEY_UP
from emtk.testing import Driver
from emtk.widgets.chat import chat_input_bar_height, draw_chat_input_bar
from emtk.widgets.wrap_field import PromptHistory, WrapField, wrap_spans

LONG = (
    "write a script that processes multiple folders with burst analysis and "
    "exports the FRET efficiency histograms of every measurement it finds"
)


def _width(text):
    return 7.0 * len(text)


def test_wrap_spans_break_at_words_and_keep_a_trailing_empty_line():
    spans = wrap_spans(_width, "alpha beta gamma delta", 7.0 * 11)
    assert ["alpha beta gamma delta"[a:b] for a, b in spans] == ["alpha beta", "gamma delta"]
    assert wrap_spans(_width, "one\n", 1000.0) == [(0, 3), (4, 4)]
    assert wrap_spans(_width, "", 100.0) == [(0, 0)]
    assert wrap_spans(_width, "a\n\nb", 1000.0) == [(0, 1), (2, 2), (3, 4)]


def test_the_field_keeps_newlines_and_moves_by_visual_line():
    field = WrapField()
    field.set_layout(_width, 7.0 * 11)
    field.set_text("alpha beta gamma delta")
    field.move(2)
    assert field.caret_line() == (0, 2)
    assert field.key(KEY_DOWN)
    assert field.caret_line() == (1, 2)
    assert field.cursor == 11 + 2, "Down keeps the column"
    assert not field.key(KEY_DOWN), "Down on the last line is left to the history"
    field.key(KEY_HOME)
    assert field.cursor == 11
    field.key(KEY_END)
    assert field.cursor == len(field.text)
    field.paste("\r\nnext\tline")
    assert field.text.endswith("delta\nnext line")


def test_history_steps_back_and_returns_to_the_draft():
    entries = []
    history = PromptHistory(entries, limit=3)
    for text in ("one", "two", "two", "three", "four"):
        history.record(text)
    assert entries == ["two", "three", "four"], "capped, no consecutive duplicates"
    assert history.previous("draft") == "four"
    assert history.previous("four") == "three"
    assert history.previous("three") == "two"
    assert history.previous("two") is None, "nothing older"
    assert history.next() == "three"
    assert history.next() == "four"
    assert history.next() == "draft", "past the newest comes the draft back"
    assert history.next() is None


class Box(ImApp):
    def __init__(self, generating=False, busy_send=False):
        super().__init__(self.render)
        self.text = ""
        self.sent = []
        self.history = PromptHistory()
        self.generating = generating
        self.busy_send = busy_send
        self.bar_height = 0.0

    def render(self):
        im.begin("Chat", (0, 0, 320, 300))
        y0 = im.get_cursor_screen_pos()[1]
        self.bar_height = chat_input_bar_height(self.text, input_height=40.0)
        self.text, _ = draw_chat_input_bar(
            self.text,
            is_generating=self.generating,
            on_send=self.sent.append,
            input_height=40.0,
            history=self.history,
            send_while_generating=self.busy_send,
            send_label="Queue" if self.busy_send else None,
        )
        self.drawn_height = im.get_cursor_screen_pos()[1] - y0
        self.remember("input", (0, y0 + 4, 300, 30))
        im.end()


def _lines(drv):
    """Every text the last frame drew, in order."""
    return [entry[5] for entry in drv.painter.texts]


def test_a_long_prompt_wraps_instead_of_scrolling_sideways():
    app = Box()
    drv = Driver(app, (320, 300))
    drv.frame(2)
    short_height = app.bar_height
    drv.click("input")
    drv.type(LONG)
    assert app.text == LONG
    drawn = _lines(drv)
    assert any(line.startswith("write a script") for line in drawn), "the start stays in sight"
    pieces = [line for line in drawn if line and line in LONG]
    assert len(pieces) >= 3, f"wrapped onto several lines: {pieces}"
    assert app.bar_height > short_height, "the box grew with the text"


def test_the_box_stops_growing_at_six_lines_and_scrolls():
    app = Box()
    drv = Driver(app, (320, 300))
    drv.frame(2)
    drv.click("input")
    drv.type(" ".join([LONG] * 4))
    height = app.bar_height
    drv.type(" more words at the end")
    assert app.bar_height == height
    drawn = _lines(drv)
    assert any("at the end" in line for line in drawn), "scrolled to the caret"
    assert not any(line.startswith("write a script") for line in drawn), "the top scrolled away"


def test_enter_sends_and_shift_enter_breaks_the_line():
    app = Box()
    drv = Driver(app, (320, 300))
    drv.frame(2)
    drv.click("input")
    drv.type("first line")
    drv.press(KEY_RETURN, SHIFT_MODIFIER)
    drv.type("second line")
    assert app.text == "first line\nsecond line"
    assert app.sent == []
    drv.press(KEY_RETURN)
    assert app.sent == ["first line\nsecond line"]
    assert app.text == ""


def test_enter_while_generating_waits_unless_the_host_accepts_it():
    app = Box(generating=True)
    drv = Driver(app, (320, 300))
    drv.frame(2)
    drv.click("input")
    drv.type("later")
    drv.press(KEY_RETURN)
    assert app.sent == [] and app.text == "later", "kept for when the run ends"
    assert "■ Stop" in _lines(drv)

    busy = Box(generating=True, busy_send=True)
    drv = Driver(busy, (320, 300))
    drv.frame(2)
    drv.click("input")
    drv.type("steer this")
    assert "▶ Queue" in _lines(drv) and "■ Stop" in _lines(drv)
    drv.press(KEY_RETURN)
    assert busy.sent == ["steer this"]


def test_the_buttons_take_the_colours_of_the_theme_and_send_is_greyed_without_a_message():
    """A fixed dark grey behind the greyed Send was unreadable in the light theme."""
    from emtk import style

    seen = {}
    previous = style.set_role_policy(lambda label, role: seen.update({label: role}) or role)
    try:
        app = Box(generating=True, busy_send=True)
        drv = Driver(app, (320, 300))
        drv.frame(2)
        assert seen["▶ Queue"] == "start" and seen["■ Stop"] == "stop"
        x, y, w, h = next(t[:4] for t in drv.painter.texts if t[5] == "▶ Queue")
        drv.click((x + w / 2, y + h / 2))
        assert app.sent == []
        drv.click("input")
        drv.type("steer this")
        x, y, w, h = next(t[:4] for t in drv.painter.texts if t[5] == "▶ Queue")
        drv.click((x + w / 2, y + h / 2))
        assert app.sent == ["steer this"]
    finally:
        style.set_role_policy(previous)


def test_up_and_down_walk_the_history_and_keep_the_draft():
    app = Box()
    drv = Driver(app, (320, 300))
    drv.frame(2)
    drv.click("input")
    for prompt in ("what is loaded?", "fit the decay"):
        drv.type(prompt)
        drv.press(KEY_RETURN)
    assert app.history.entries == ["what is loaded?", "fit the decay"]
    drv.type("half typed")
    drv.press(KEY_UP)
    assert app.text == "fit the decay"
    drv.press(KEY_UP)
    assert app.text == "what is loaded?"
    drv.press(KEY_DOWN)
    drv.press(KEY_DOWN)
    assert app.text == "half typed", "the draft comes back"


def test_up_moves_between_wrapped_lines_before_the_history():
    app = Box()
    app.history.record("older prompt")
    drv = Driver(app, (320, 300))
    drv.frame(2)
    drv.click("input")
    drv.type(LONG)
    drv.press(KEY_UP)
    assert app.text == LONG, "Up on a lower line moves the caret, it does not recall"
    for _ in range(10):
        drv.press(KEY_UP)
    assert app.text == "older prompt"


def test_a_message_note_is_drawn_beside_its_sender():
    from emtk.widgets.chat import ChatHistory, draw_chat_transcript

    history = ChatHistory()
    history.add_message("user", "export the fits too", metadata={"note": "· queued"})

    def render():
        im.begin("T", (0, 0, 320, 200))
        draw_chat_transcript(history, size=(300.0, 180.0))
        im.end()

    drv = Driver(ImApp(render), (320, 200))
    drv.frame(2)
    assert "· queued" in _lines(drv)
