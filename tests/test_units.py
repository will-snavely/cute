import pytest
from pydantic import TypeAdapter, ValidationError

from cutey.units import CueNumber, Duration

duration = TypeAdapter(Duration)
number = TypeAdapter(CueNumber)


@pytest.mark.parametrize(
    ("text", "seconds"),
    [
        (5, 5.0),
        (2.5, 2.5),
        ("5", 5.0),
        ("5s", 5.0),
        ("500ms", 0.5),
        ("2m", 120.0),
        ("1h", 3600.0),
        (".5s", 0.5),
        ("1:23.5", 83.5),
        ("1:02:03", 3723.0),
        ("0:00", 0.0),
    ],
)
def test_duration_parses(text, seconds):
    assert duration.validate_python(text) == pytest.approx(seconds)


@pytest.mark.parametrize("bad", [-1, "-2s", "1:75", "1:61:00", "soon", True, float("inf")])
def test_duration_rejects(bad):
    with pytest.raises(ValidationError):
        duration.validate_python(bad)


def test_duration_dumps_whole_seconds_as_int():
    assert duration.dump_python(5.0, mode="json") == 5
    assert duration.dump_python(2.5, mode="json") == 2.5


@pytest.mark.parametrize(("value", "expected"), [(12, "12"), (12.5, "12.5"), (" A ", "A"), (None, "")])
def test_cue_number_coerces(value, expected):
    assert number.validate_python(value) == expected
