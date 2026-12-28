"""Reusable modal, sequential wizards with guarded navigation.

Domain code owns validation and hardware actions. A wizard may own its index or
bind ``index_source`` to an existing workflow, avoiding a second state machine.
When modal, hosts must not draw interactive controls behind this window.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from . import im
from .dialog_window import DialogWindow
from .i18n import tr

__all__ = ['Wizard', 'WizardStep']


@dataclass
class WizardStep:
    """One visible task; instructions may be a callable for live guidance."""
    key: str
    title: str
    instructions: str | Callable[[], str] = ''
    can_next: Callable[[], bool | tuple[bool, str]] | None = None


class Wizard:
    """A modal wizard with safe navigation hooks and a fixed task order.

    ``on_next`` may refuse by returning False; it is never called if the current
    step's guard fails. With ``index_source``, only domain code advances state.
    ``on_cancel`` may return False to keep the wizard open (for an emergency
    Stop action rather than dismissing a safety-critical workflow).
    """
    def __init__(self, title, steps, *, on_next=None, on_cancel=None, on_back=None, can_back=None,
                 index_source=None, allow_back=True, size=(820, 680),
                 next_label=None, cancel_label=None):
        self.steps = tuple(steps)
        keys = [s.key for s in self.steps]
        if not keys or len(set(keys)) != len(keys):
            raise ValueError('Wizard requires nonempty, unique step keys.')
        self.on_next, self.on_cancel = on_next, on_cancel
        self.on_back, self.can_back = on_back, can_back
        self.index_source = index_source
        self.allow_back = bool(allow_back)
        self.next_label = str(next_label) if next_label is not None else tr('Next')
        self.cancel_label = str(cancel_label) if cancel_label is not None else tr('Cancel')
        self.window = DialogWindow(title, size=size, modal=True, close_button=False,
                                   escape_closes=False, resizable=False)
        self._index = 0
        self.message = ''
        self.rects = {}

    @property
    def index(self):
        value = int(self.index_source()) if self.index_source else self._index
        if not 0 <= value < len(self.steps):
            raise ValueError('Wizard current step is outside its declared sequence.')
        return value

    @property
    def current(self):
        return self.steps[self.index]

    def show(self):
        """Open the window of the wizard."""
        self.window.show()

    def hide(self):
        """Close the window of the wizard. The step is kept."""
        self.window.hide()

    def ready(self):
        """Whether the current step is complete, and why not: ``(ready, reason)``."""
        guard = self.current.can_next
        result = guard() if guard else True
        if isinstance(result, tuple):
            return bool(result[0]), str(result[1])
        return bool(result), '' if result else 'Complete the current step before continuing.'

    def next(self):
        """Go to the next step. Returns ``False``, and shows the reason, when the current one is not
        complete.
        """
        ok, why = self.ready()
        if not ok:
            self.message = why
            return False
        if self.index >= len(self.steps)-1:
            return False
        if self.on_next is not None and self.on_next() is False:
            return False
        if self.index_source is None:
            self._index += 1
        self.message = ''
        return True

    def back(self):
        """Go to the step before. Returns ``False`` when there is none or going back is not allowed."""
        # External workflows own rollback, including invalidating affected later stages.
        if (not self.allow_back or self.index <= 0
                or (self.can_back is not None and not self.can_back())
                or (self.index_source is not None and self.on_back is None)):
            return False
        if self.on_back is not None and self.on_back() is False:
            return False
        if self.index_source is None:
            self._index -= 1
        self.message = ''
        return True

    def cancel(self):
        """Close the wizard, unless ``on_cancel`` returns ``False``. Returns whether it was closed."""
        if self.on_cancel is not None and self.on_cancel() is False:
            return False
        self.hide()
        return True

    def _button(self, label, key, enabled, action, tooltip, *, width=None, role=None):
        if not enabled:
            im.begin_disabled()
        pressed = im.button(f'{label}##{key}', (width, 0) if width else None, role=role)
        self.rects[key] = im.get_current_context().get_item_rect()
        im.set_item_tooltip(tooltip)
        if not enabled:
            im.end_disabled()
        if pressed and enabled:
            action()

    def draw(self, frame, body=None):
        """Scrollable task body with a fixed Previous / Cancel / Next footer."""
        if not self.window.open:
            return
        self.rects.clear()
        self.window.begin(frame)
        top = im.get_cursor_screen_pos()
        avail_w, avail_h = im.get_content_region_avail()[:2]
        style = im.get_style()
        footer_h = im.get_font_size() + 2 * style.frame_padding[1]
        footer_y = top[1] + max(0., avail_h-footer_h)
        nav_w = max(1., (avail_w-2*style.item_spacing[0])/3)
        # Process navigation before the body so the release frame shows the new
        # step immediately. Spatially the buttons stay OUTSIDE the scrolling body.
        im.set_cursor_screen_pos((top[0], footer_y))
        if self.allow_back:
            enabled = (self.index > 0 and (self.index_source is None or self.on_back is not None)
                       and (self.can_back is None or bool(self.can_back())))
            self._button('Previous', 'wizard_back', enabled, self.back,
                         'Return to the previous task when the host permits it.', width=nav_w)
        else:
            im.dummy((nav_w, footer_h))
        im.same_line()
        self._button(self.cancel_label, 'wizard_cancel', True, self.cancel,
                     'Stop or cancel through the host application’s safety handler.', width=nav_w)
        im.same_line()
        ok, why = self.ready()
        self._button(self.next_label, 'wizard_next', ok and self.index<len(self.steps)-1,
                     self.next, why or 'Complete this task and advance to the next one.',
                     width=nav_w, role='primary')
        im.set_cursor_screen_pos(top)
        step = self.current
        im.push_font_scale(1.3)
        im.text_wrapped(f'{self.index+1} / {len(self.steps)} — {step.title}')
        im.pop_font_scale()
        body_h = max(1., footer_y-im.get_cursor_screen_pos()[1]-2*style.item_spacing[1]-2.)
        im.begin_child('wizard_step_body', (avail_w, body_h))
        instructions = step.instructions() if callable(step.instructions) else step.instructions
        im.text_wrapped(str(instructions))
        if self.message:
            im.text_wrapped(self.message)
        if body is not None:
            body(step)
        im.end_child()
        im.separator()
        self.window.end()
