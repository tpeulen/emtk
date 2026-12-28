"""EMTK Chat and conversation widgets.

Provides immediate-mode and retained chat components for agentic AI interactions,
supporting streaming tokens, message bubbles, markdown code block extraction with
copy/insert actions, tool execution badges, and scrolling history.
"""

from __future__ import annotations

import dataclasses
import re
import time
from collections.abc import Callable
from typing import Any

from .. import im
from .. import style as _style
from ..i18n import tr
from ..im_core import Col
from ..painter import Colour
from .wrap_field import PromptHistory


@dataclasses.dataclass
class ChatMessage:
    """A single message in a conversation transcript."""

    role: str  # "user", "assistant", "system", "tool", "error"
    content: str
    timestamp: float = dataclasses.field(default_factory=time.time)
    tool_calls: list[dict[str, Any]] = dataclasses.field(default_factory=list)
    status: str = "complete"  # "streaming", "complete", "error", "pending"
    metadata: dict[str, Any] = dataclasses.field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """The message as a ``dict`` for JSON; ``from_dict`` reads it."""
        return {
            "role": self.role,
            "content": self.content,
            "timestamp": self.timestamp,
            "tool_calls": self.tool_calls,
            "status": self.status,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ChatMessage:
        return cls(
            role=data.get("role", "user"),
            content=data.get("content", ""),
            timestamp=data.get("timestamp", time.time()),
            tool_calls=data.get("tool_calls", []),
            status=data.get("status", "complete"),
            metadata=data.get("metadata", {}),
        )


class ChatHistory:
    """Manages chat messages and provides streaming helpers."""

    def __init__(self, max_messages: int = 200) -> None:
        self.messages: list[ChatMessage] = []
        self.max_messages = max_messages
        self.auto_scroll: bool = True

    def add_message(
        self,
        role: str,
        content: str = "",
        status: str = "complete",
        tool_calls: list[dict[str, Any]] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> ChatMessage:
        """Append a message of *role* (``"user"``, ``"assistant"``, ``"system"``) and return it."""
        msg = ChatMessage(
            role=role,
            content=content,
            status=status,
            tool_calls=tool_calls or [],
            metadata=metadata or {},
        )
        self.messages.append(msg)
        if len(self.messages) > self.max_messages:
            self.messages = self.messages[-self.max_messages:]
        self.auto_scroll = True
        return msg

    def append_chunk(self, chunk: str) -> None:
        """Append *chunk* to the answer that is being received."""
        if not self.messages or self.messages[-1].role != "assistant":
            self.add_message("assistant", chunk, status="streaming")
        else:
            self.messages[-1].content += chunk
            self.messages[-1].status = "streaming"
        self.auto_scroll = True

    def add_or_update_tool_call(
        self,
        call_id: str,
        name: str,
        arguments: Any = None,
        status: str = "running",
        output: str = "",
    ) -> None:
        """Enter the call *call_id* of a tool into the last answer, or bring it up to date."""
        if not self.messages or self.messages[-1].role != "assistant":
            self.add_message("assistant", "", status="streaming")

        msg = self.messages[-1]
        for tc in msg.tool_calls:
            if tc.get("id") == call_id:
                if name:
                    tc["name"] = name
                if arguments is not None:
                    tc["arguments"] = arguments
                if status:
                    tc["status"] = status
                if output:
                    tc["output"] = output
                self.auto_scroll = True
                return

        msg.tool_calls.append(
            {
                "id": call_id,
                "name": name,
                "arguments": arguments or {},
                "status": status,
                "output": output,
            }
        )
        self.auto_scroll = True

    def finish_generation(self, status: str = "complete") -> None:
        """The answer that was being received is complete, or ended with another *status*."""
        if self.messages and self.messages[-1].role == "assistant":
            self.messages[-1].status = status

    def clear(self) -> None:
        """Forget all messages."""
        self.messages.clear()

    def to_list(self) -> list[dict[str, Any]]:
        """All messages as ``dict`` for JSON."""
        return [m.to_dict() for m in self.messages]

    def load_list(self, data: list[dict[str, Any]]) -> None:
        """Replace the messages by those that :meth:`to_list` gave."""
        self.messages = [ChatMessage.from_dict(d) for d in data if isinstance(d, dict)]
        self.auto_scroll = True


def parse_code_blocks(text: str) -> list[tuple[str, str, str]]:
    """Split markdown text into ('text', content, '') and ('code', content, lang)."""
    blocks: list[tuple[str, str, str]] = []
    pattern = re.compile(r"```([a-zA-Z0-9_\-+]*)\n?(.*?)```", re.DOTALL)
    last_idx = 0
    for match in pattern.finditer(text):
        start, end = match.span()
        if start > last_idx:
            prose = text[last_idx:start].strip("\r\n")
            if prose:
                blocks.append(("text", prose, ""))
        lang = match.group(1).strip()
        code = match.group(2).rstrip("\r\n")
        blocks.append(("code", code, lang))
        last_idx = end
    if last_idx < len(text):
        remaining = text[last_idx:].strip("\r\n")
        if remaining:
            blocks.append(("text", remaining, ""))
    return blocks


def _open_web_link(target: str) -> None:
    """Default link action: open http(s) and mailto targets in the system browser."""
    if str(target).startswith(("http://", "https://", "mailto:")):
        import webbrowser

        try:
            webbrowser.open_new(str(target))
        except Exception:
            pass


def draw_chat_transcript(
    history: ChatHistory | list[ChatMessage],
    size: tuple[float, float] = (0.0, 0.0),
    on_insert_code: Callable[[str], None] | None = None,
    on_replace_code: Callable[[str], None] | None = None,
    on_link: Callable[[str], None] | None = None,
    *,
    default_font: bool = True,
) -> None:
    """Draw the conversation transcript inside an immediate-mode child container.

    Message prose is rendered as Markdown (bold, lists, headings, ``[title](target)``
    links); ``on_link(target)`` is called when a link is clicked. Without ``on_link``
    web links open in the system browser and other targets are inert.

    Parameters
    ----------
    default_font : bool, optional
        When True (the default), message text renders in the interface's default
        font for visual unity across the chat and host application.
    """
    if on_link is None:
        on_link = _open_web_link
    messages = history.messages if isinstance(history, ChatHistory) else history
    avail_w, avail_h = im.get_content_region_avail()[:2]
    w = float(size[0]) if size and size[0] > 0.0 else float(avail_w)
    h = float(size[1]) if size and size[1] > 0.0 else max(100.0, float(avail_h))

    im.begin_child((*im.get_cursor_screen_pos(), w, h))

    if not messages:
        im.dummy(0.0, 16.0)
        im.text_colored(_style.HEADING_1, tr("ChiSurf AI Assistant", domain="emtk"))
        im.dummy(0.0, 4.0)
        im.text_disabled(tr("Ready to assist with scripting, burst analysis,", domain="emtk"))
        im.text_disabled(tr("and ChiSurf algorithms.", domain="emtk"))
        im.dummy(0.0, 8.0)
        im.text_disabled(tr("Type a message below and click Send.", domain="emtk"))
        im.end_child()
        return

    i = 0
    n = len(messages)
    while i < n:
        msg = messages[i]
        role = msg.role.lower()

        if role == "system":
            # Group consecutive system messages into a single foldable box
            group = [msg]
            j = i + 1
            while j < n and messages[j].role.lower() == "system":
                group.append(messages[j])
                j += 1

            im.push_id(f"sys_grp_{i}")
            if len(group) == 1:
                content = (group[0].content or "").strip()
                first_line = content.splitlines()[0] if content else tr("System notice", domain="emtk")
                if len(first_line) > 55:
                    first_line = first_line[:52] + "..."
                header_title = f"[System] {first_line}##sys_hdr"
            else:
                skills = []
                for m in group:
                    c = (m.content or "").strip()
                    m_skill = re.search(r"Skill\s+([\w-]+)", c)
                    if m_skill:
                        skills.append(m_skill.group(1))
                if skills:
                    if len(skills) <= 2:
                        summary = f"{len(group)} skills: {', '.join(skills)}"
                    else:
                        summary = f"{len(group)} skills: {skills[0]}, {skills[1]} (+{len(skills)-2} more)"
                else:
                    first_line = (group[0].content or "").strip().splitlines()[0] if group[0].content else ""
                    if len(first_line) > 35:
                        first_line = first_line[:32] + "..."
                    summary = f"{len(group)} notifications: {first_line}"
                header_title = f"[System] {summary}##sys_hdr"

            store = im.get_current_context().get_storage(im.get_current_context().get_id("sys_hdr"))
            is_open = im.collapsing_header(header_title, open_=store.setdefault("open", False))
            store["open"] = is_open

            if is_open:
                im.indent(10.0)
                from ..type_scale import pop_text_style, push_text_style

                push_text_style("caption")
                for s_idx, s_msg in enumerate(group):
                    if s_idx > 0:
                        im.dummy(0.0, 2.0)
                    if s_msg.content:
                        from .markdown import render_markdown

                        render_markdown(s_msg.content, on_link=on_link, default_font=default_font, role="caption")
                pop_text_style()
                im.unindent(10.0)

            im.dummy(0.0, 2.0)
            im.separator()
            im.dummy(0.0, 2.0)
            im.pop_id()

            i = j
            continue

        im.push_id(f"msg_{i}")

        # Sender header badge
        if role == "user":
            im.text_colored(_style.TEXT_NOTE, tr("> You", domain="emtk"))
        elif role == "assistant":
            im.text_colored(_style.TEXT_TIP, tr("Assistant", domain="emtk"))
        elif role == "tool":
            im.text_colored(_style.TEXT_WARNING, tr("[Tool]", domain="emtk"))
        elif role == "error":
            im.text_colored(_style.TEXT_DANGER, tr("[Error]", domain="emtk"))
        else:
            im.text_colored(_style.DIM, f"[{msg.role.capitalize()}]")
        # A host's note on the message's state ("queued", "steering the run"),
        # beside the sender: it changes, so it is not part of the content.
        note = str((msg.metadata or {}).get("note", "") or "")
        if note:
            im.same_line()
            im.text_disabled(note)

        # Message body
        if msg.content:
            blocks = parse_code_blocks(msg.content)
            for b_idx, (b_type, b_content, b_lang) in enumerate(blocks):
                if b_type == "text":
                    from .markdown import render_markdown

                    render_markdown(b_content, on_link=on_link, default_font=default_font)
                elif b_type == "code":
                    im.dummy(0.0, 2.0)
                    lang_tag = f" [{b_lang}]" if b_lang else ""
                    im.text_disabled(tr("Code", domain="emtk") + lang_tag)
                    im.same_line()
                    if im.small_button(tr("Copy", domain="emtk") + f"##c_{b_idx}"):
                        try:
                            from ..clipboard import set_clipboard_text

                            set_clipboard_text(b_content)
                        except Exception:
                            pass
                    im.set_item_tooltip(tr("Copy this code block to the clipboard.", domain="emtk"))
                    if on_insert_code:
                        im.same_line()
                        if im.small_button(tr("Insert", domain="emtk") + f"##ins_{b_idx}"):
                            on_insert_code(b_content)
                        im.set_item_tooltip(tr("Insert this code at the active editor cursor.", domain="emtk"))
                    if on_replace_code:
                        im.same_line()
                        if im.small_button(tr("Replace", domain="emtk") + f"##rep_{b_idx}"):
                            on_replace_code(b_content)
                        im.set_item_tooltip(tr("Replace the selected editor text with this code.", domain="emtk"))

                    # Code box display
                    im.push_style_color(Col.FRAME_BG, _style.CODE_BG)
                    im.text_wrapped(b_content)
                    im.pop_style_color()
                    im.dummy(0.0, 2.0)

        # Tool calls attached to the message
        if msg.tool_calls:
            for t_idx, tc in enumerate(msg.tool_calls):
                im.push_id(f"tc_{t_idx}")
                t_name = tc.get("name", "tool")
                t_status = tc.get("status", "running")
                status_icon = "..." if t_status == "running" else ("[ok]" if t_status == "success" else "[x]")

                header_title = f"{status_icon} " + tr("Tool: {name}", domain="emtk").format(name=t_name)
                # Tool details are collapsed by default: the transcript reads
                # as the conversation, and the arguments/output stay one click
                # away. The open/closed state is owned per tool call (storage
                # keyed by the push_id above), so the user's toggles stick
                # across frames; ``open_=`` forces the state each call and the
                # return value carries the user's click back into storage.
                store = im.get_current_context().get_storage(im.get_current_context().get_id(f"tc_{t_idx}"))
                if im.collapsing_header(header_title, open_=store.setdefault("open", False)):
                    store["open"] = True
                    args_str = str(tc.get("arguments", ""))
                    if args_str:
                        im.text_disabled(tr("Arguments:", domain="emtk"))
                        im.text_wrapped(args_str)
                    output_str = str(tc.get("output", ""))
                    if output_str:
                        im.text_disabled(tr("Output:", domain="emtk"))
                        im.text_wrapped(output_str)
                else:
                    store["open"] = False
                im.pop_id()

        if msg.status == "streaming":
            im.text_colored(_style.TEXT_TIP, tr("... Thinking...", domain="emtk"))

        im.dummy(0.0, 2.0)
        im.separator()
        im.dummy(0.0, 2.0)
        im.pop_id()
        i += 1

    if isinstance(history, ChatHistory) and history.auto_scroll:
        im.set_scroll_here_y(1.0)
        history.auto_scroll = False

    im.end_child()


#: Height of the Send / Stop / Clear row under the input box.
_BAR_BUTTONS_H = 26.0


def _input_lines(input_height: float) -> int:
    """The minimum number of lines an ``input_height`` in pixels asks for (at least 1)."""
    ctx = im.get_current_context()
    line_h = ctx.p.line_height()
    pad_y = ctx.style.frame_padding[1]
    return max(1, round((float(input_height) - 2.0 * pad_y) / max(line_h, 1.0)))


def chat_input_bar_height(
    prompt_text: str,
    width: float = 0.0,
    input_height: float = 56.0,
    max_lines: int = 6,
) -> float:
    """The height :func:`draw_chat_input_bar` takes for *prompt_text*, buttons included.

    A host lays the transcript out above the bar, so it needs the bar's height
    before drawing it -- and the box grows with the wrapped prompt.
    """
    box_h = im.input_text_wrapped_height(
        prompt_text, width, min_lines=_input_lines(input_height), max_lines=max_lines
    )
    return box_h + 2.0 + _BAR_BUTTONS_H + 2.0 * im.get_style().item_spacing[1]


def draw_chat_input_bar(
    prompt_text: str,
    is_generating: bool = False,
    on_send: Callable[[str], None] | None = None,
    on_cancel: Callable[[], None] | None = None,
    on_clear: Callable[[], None] | None = None,
    input_height: float = 56.0,
    *,
    history: PromptHistory | None = None,
    max_lines: int = 6,
    send_while_generating: bool = False,
    send_label: str | None = None,
    send_tooltip: str | None = None,
    hint: str = "",
) -> tuple[str, bool]:
    """Draw the chat input box and Send / Stop / Clear buttons.

    The box wraps long lines and grows from *input_height* up to *max_lines*
    lines, then scrolls (:func:`emtk.im.input_text_wrapped`). **Enter** sends,
    **Shift+Enter** breaks the line, and with a *history* Up/Down at the top and
    bottom line step through what was sent before; a sent prompt is recorded
    there.

    While *is_generating*, Stop replaces Send -- unless *send_while_generating*,
    which keeps the box sending (Enter and a Send button, named *send_label*)
    next to Stop: the host decides what a message sent mid-run does (queue it,
    steer the run, interrupt it).

    Returns (new_prompt_text, send_requested).
    """
    avail_w = im.get_content_region_avail()[0]
    accepts = not is_generating or send_while_generating
    _changed, new_prompt, submitted = im.input_text_wrapped(
        "##chat_input",
        prompt_text,
        width=avail_w,
        hint=hint,
        min_lines=_input_lines(input_height),
        max_lines=max_lines,
        history=history,
        submit_on_enter=True,
    )
    im.set_item_tooltip(
        tr("Write a message for the assistant. Enter sends, Shift+Enter starts a new line.",
           domain="emtk")
    )

    send_requested = False

    def send() -> None:
        nonlocal new_prompt, send_requested
        send_requested = True
        if history is not None:
            history.record(new_prompt)
        if on_send:
            on_send(new_prompt)
        new_prompt = ""

    can_send = bool(new_prompt.strip())
    if submitted and can_send and accepts:
        send()
        can_send = False

    im.dummy(0.0, 2.0)

    if is_generating:
        im.push_style_color(Col.BUTTON, (180, 50, 50, 255))
        im.push_style_color(Col.BUTTON_HOVERED, (210, 70, 70, 255))
        if im.button("■ " + tr("Stop", domain="emtk"), (80.0, _BAR_BUTTONS_H)):
            if on_cancel:
                on_cancel()
        im.set_item_tooltip(tr("Stop the current assistant response.", domain="emtk"))
        im.pop_style_color(2)
        im.same_line()
    if accepts:
        label = send_label or tr("Send", domain="emtk")
        im.push_style_color(Col.BUTTON, (46, 140, 67, 255) if can_send else (60, 65, 75, 255))
        im.push_style_color(
            Col.BUTTON_HOVERED, (56, 160, 77, 255) if can_send else (60, 65, 75, 255)
        )
        if im.button("▶ " + label + "##chat_send", (90.0, _BAR_BUTTONS_H)) and can_send:
            send()
        im.set_item_tooltip(
            (send_tooltip or tr("Send this message to the assistant.", domain="emtk"))
            if can_send
            else tr("Write a message before sending.", domain="emtk")
        )
        im.pop_style_color(2)
        im.same_line()
    if im.button(tr("Clear", domain="emtk"), (70.0, _BAR_BUTTONS_H)):
        if on_clear:
            on_clear()
    im.set_item_tooltip(tr("Clear the conversation history.", domain="emtk"))

    return new_prompt, send_requested
