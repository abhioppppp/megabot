import pytest

from app.agents.sql import preview_value


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (3200.8333333333335, "3200.83"),
        (149.0, "149"),
        (2.5, "2.5"),
        (-12.3456, "-12.35"),
        (0.0423456, "0.0423"),
        (0.000012345, "1.23e-05"),
        (float("nan"), "nan"),
        (42, "42"),
        (None, "NULL"),
        ("Riverside", "Riverside"),
    ],
)
def test_values_are_shown_to_the_model_compactly(value: object, expected: str) -> None:
    assert preview_value(value) == expected
