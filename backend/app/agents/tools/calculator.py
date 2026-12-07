import ast
import math
import operator
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.agents.tools.registry import ToolContext, ToolError, ToolOutput, ToolRegistry

MAX_EXPRESSION_CHARACTERS = 200
MAX_EXPONENT = 100
MAX_RESULT_DIGITS = 300
MAX_FUNCTION_ARGUMENTS = 20
RESULT_DECIMALS = 10

Number = int | float

CALCULATOR_DESCRIPTION = (
    "Evaluates one arithmetic expression with numbers, + - * / // % **, parentheses and the functions abs, round, "
    "min, max and sqrt, where % means remainder. "
    "Use it whenever the user asks for a calculation, a percentage or a conversion with known factors, and write "
    "percentages as multiplication, for example 15 percent of 8400 as 0.15 * 8400. "
    "Do not use it for questions about the user's documents or tables, or for anything that is not arithmetic."
)
CALCULATOR_EXAMPLES = (
    "what is 15 percent of 8400",
    "calculate (1250 * 12) / 7",
    "what is the square root of 2025",
)

BINARY_OPERATORS: dict[type[ast.operator], Callable[[Any, Any], Any]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
UNARY_OPERATORS: dict[type[ast.unaryop], Callable[[Any], Any]] = {
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def safe_round(value: Number, digits: Number = 0) -> Number:
    if not isinstance(digits, int):
        raise ToolError("round takes a whole number of digits")
    return round(value, digits)


def safe_sqrt(value: Number) -> float:
    if value < 0:
        raise ToolError("sqrt needs a number that is not negative")
    return math.sqrt(value)


FUNCTIONS: dict[str, Callable[..., Number]] = {
    "abs": abs,
    "round": safe_round,
    "min": min,
    "max": max,
    "sqrt": safe_sqrt,
}


class CalculatorInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expression: str = Field(
        min_length=1,
        max_length=MAX_EXPRESSION_CHARACTERS,
        description="An arithmetic expression such as 0.15 * 8400 or sqrt(2025)",
    )


def check_magnitude(value: Number) -> Number:
    if isinstance(value, float) and not math.isfinite(value):
        raise ToolError("the result is not a finite number")
    if abs(value) >= 10**MAX_RESULT_DIGITS:
        raise ToolError(f"the result has more than {MAX_RESULT_DIGITS} digits")
    return value


def check_power(base: Number, exponent: Number) -> None:
    if abs(exponent) > MAX_EXPONENT:
        raise ToolError(f"exponents above {MAX_EXPONENT} are not allowed")
    if abs(base) > 1 and abs(exponent) * math.log10(abs(base)) > MAX_RESULT_DIGITS:
        raise ToolError(f"the result would have more than {MAX_RESULT_DIGITS} digits")


def apply_binary(node: ast.BinOp, left: Number, right: Number) -> Number:
    function = BINARY_OPERATORS.get(type(node.op))
    if function is None:
        raise ToolError(f"the operator {type(node.op).__name__} is not allowed")
    if isinstance(node.op, ast.Pow):
        check_power(left, right)
    try:
        return check_magnitude(function(left, right))
    except ZeroDivisionError as error:
        raise ToolError("division by zero") from error


def evaluate_call(node: ast.Call) -> Number:
    if not isinstance(node.func, ast.Name) or node.func.id not in FUNCTIONS:
        raise ToolError("only abs, round, min, max and sqrt can be called")
    if node.keywords or not node.args or len(node.args) > MAX_FUNCTION_ARGUMENTS:
        raise ToolError(f"{node.func.id} needs between 1 and {MAX_FUNCTION_ARGUMENTS} plain arguments")
    arguments = [evaluate_node(argument) for argument in node.args]
    try:
        return check_magnitude(FUNCTIONS[node.func.id](*arguments))
    except TypeError as error:
        raise ToolError(f"{node.func.id} got the wrong number of arguments") from error


def evaluate_node(node: ast.AST) -> Number:
    if isinstance(node, ast.Constant) and isinstance(node.value, int | float) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.BinOp):
        return apply_binary(node, evaluate_node(node.left), evaluate_node(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in UNARY_OPERATORS:
        return UNARY_OPERATORS[type(node.op)](evaluate_node(node.operand))
    if isinstance(node, ast.Call):
        return evaluate_call(node)
    raise ToolError(f"{type(node).__name__} is not allowed in an expression")


def parse_expression(expression: str) -> ast.Expression:
    try:
        return ast.parse(expression.strip(), mode="eval")
    except SyntaxError as error:
        raise ToolError("the expression is not valid arithmetic") from error


def tidy_number(value: Number) -> Number:
    if isinstance(value, float):
        rounded = round(value, RESULT_DECIMALS)
        return int(rounded) if rounded.is_integer() and abs(rounded) < 1e15 else rounded
    return value


def evaluate_expression(expression: str) -> Number:
    return tidy_number(evaluate_node(parse_expression(expression).body))


async def calculate(args: CalculatorInput, context: ToolContext) -> ToolOutput:
    return {"expression": args.expression, "result": evaluate_expression(args.expression)}


def register_calculator(registry: ToolRegistry) -> None:
    registry.register(
        "calculator", CALCULATOR_DESCRIPTION, CalculatorInput, calculate, examples=CALCULATOR_EXAMPLES
    )
