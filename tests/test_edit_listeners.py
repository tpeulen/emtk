"""A form tells its edit listeners every value it writes (``listen_to_edits``).

A host that computes on a copy of the model replays what was typed meanwhile, so the copy it
merges back does not put a field back to its old value.
"""

from types import SimpleNamespace

from emtk.view_form import EDIT_LISTENERS, FormState, _commit, listen_to_edits


def test_a_committed_value_reaches_the_listeners_until_they_leave():
    model = SimpleNamespace(stop=59)
    heard = []

    def listener(target, attr, value):
        heard.append((target, attr, value))

    listen_to_edits(listener)
    try:
        listen_to_edits(listener)  # once, however often it is added
        _commit(model, {"attr": "stop"}, 100, FormState())
    finally:
        listen_to_edits(listener, False)
    _commit(model, {"attr": "stop"}, 120, FormState())
    assert model.stop == 120
    assert heard == [(model, "stop", 100)]
    assert listener not in EDIT_LISTENERS
