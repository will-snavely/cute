"""Show-wide problems, tied to the cues and fields they're about."""

import pytest
from pydantic import ValidationError

from cutey.model import Show
from cutey.model.show import DEFER_CHECKS, Issue


def _show(*cues):
    return {"cutey": 1, "cue_lists": [{"id": "main", "cues": list(cues)}]}


BROKEN = _show(
    {"type": "memo", "id": "a"},
    {"type": "stop", "id": "b", "target": "nowhere"},
    {"type": "memo", "id": "a"},
)


def test_problems_raise_by_default():
    with pytest.raises(ValidationError, match="nowhere"):
        Show.model_validate(BROKEN)


def test_deferred_checks_return_issues():
    show = Show.model_validate(BROKEN, context={DEFER_CHECKS: True})
    issues = show.issues()
    assert any(i.cue_id == "b" and i.field == "target" and "nowhere" in i.message for i in issues)
    assert any(i.field == "id" and "a" in i.message for i in issues)
    assert show.problems() == [i.message for i in issues]


def test_valid_show_has_no_issues():
    show = Show.model_validate(_show({"type": "memo", "id": "a"}, {"type": "start", "id": "b", "target": "a"}))
    assert show.issues() == []


def test_trigger_loop_warning_names_cue():
    show = Show.model_validate(_show(
        {"type": "memo", "id": "a", "triggers": [{"type": "cue", "cue": "b"}]},
        {"type": "memo", "id": "b", "triggers": [{"type": "cue", "cue": "a"}]},
    ))
    warnings = show.warning_issues()
    assert warnings and all(isinstance(w, Issue) for w in warnings)
    assert {w.cue_id for w in warnings} <= {"a", "b"}
    assert show.warnings() == [w.message for w in warnings]
