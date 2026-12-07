from pathlib import Path
from typing import Any, cast

import pytest

from app.agents.tools.calculator import evaluate_expression, register_calculator
from app.agents.tools.registry import ToolContext, ToolError, ToolRegistry
from tests.conftest import build_test_settings


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("0.15 * 8400", 1260),
        ("15 / 100 * 8400", 1260),
        ("(1250 * 12) / 7", 2142.8571428571),
        ("2 ** 10", 1024),
        ("-3 + 5", 2),
        ("17 // 5", 3),
        ("17 % 5", 2),
        ("sqrt(2025)", 45),
        ("abs(-4.5)", 4.5),
        ("round(3.14159, 2)", 3.14),
        ("max(3, 9, 4) - min(3, 9, 4)", 6),
        ("0.1 + 0.2", 0.3),
    ],
)
def test_calculator_gives_correct_results(expression: str, expected: float) -> None:
    assert evaluate_expression(expression) == expected


@pytest.mark.parametrize(
    "expression",
    [
        "x + 1",
        "__import__('os')",
        "(1).__class__",
        "open('secrets.txt')",
        "print(1)",
        "[1, 2]",
        "'a' * 3",
        "True + 1",
        "lambda: 1",
        "1 if 2 else 3",
        "abs(x=1)",
    ],
)
def test_calculator_rejects_names_attributes_and_other_calls(expression: str) -> None:
    with pytest.raises(ToolError):
        evaluate_expression(expression)


@pytest.mark.parametrize("expression", ["2 ** 101", "9 ** 99 ** 99", "(10 ** 100) ** 100", "10 ** -101"])
def test_calculator_rejects_huge_exponents(expression: str) -> None:
    with pytest.raises(ToolError, match="exponents above|more than"):
        evaluate_expression(expression)


@pytest.mark.parametrize("expression", ["1 / 0", "sqrt(-1)", "1 +", "round(2.5, 1.5)"])
def test_calculator_reports_bad_arithmetic(expression: str) -> None:
    with pytest.raises(ToolError):
        evaluate_expression(expression)


async def test_calculator_rejects_over_long_input_through_the_registry(tmp_path: Path) -> None:
    registry = ToolRegistry()
    register_calculator(registry)
    context = ToolContext(user_id="user-a", session_factory=cast(Any, None), settings=build_test_settings(tmp_path))

    too_long = await registry.run("calculator", {"expression": "1+" * 150 + "1"}, context)
    fine = await registry.run("calculator", {"expression": "0.15 * 8400"}, context)

    assert too_long.error is not None and "200 characters" in too_long.error
    assert fine.output == {"expression": "0.15 * 8400", "result": 1260}
