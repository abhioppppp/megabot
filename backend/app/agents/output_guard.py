import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from app.agents.events import EventType
from app.agents.trace import TraceEmitter

HOLD_CHARACTERS = 64
FORCE_RELEASE_CHARACTERS = HOLD_CHARACTERS * 4
ECHO_WINDOW = 50
ECHO_STEP = 10
MIN_CARD_DIGITS = 13
MAX_CARD_DIGITS = 19
MIN_PHONE_DIGITS = 7
MAX_PHONE_DIGITS = 15

BLOCKED_MESSAGE = "I can't share that. The reply repeated my internal instructions, so it was withheld."
REPLACEMENTS = {"email": "[email removed]", "phone": "[phone number removed]", "card": "[card number removed]"}

EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
CARD_PATTERN = re.compile(r"(?<![\d-])(?:\d[ -]?){12,18}\d(?![\d-])")
PHONE_PATTERNS = (
    re.compile(r"(?<![\w+])\+\d{1,3}[ .-]?(?:\(\d{1,4}\)[ .-]?)?\d{2,5}(?:[ .-]?\d{2,5}){1,3}(?!\d)"),
    re.compile(r"(?<![\w(])\(?\d{3}\)?[ .-]\d{3}[ .-]\d{4}(?!\d)"),
)
WHITESPACE = re.compile(r"\s")


@dataclass(frozen=True)
class Sensitive:
    kind: str
    start: int
    end: int
    value: str


def digits_of(text: str) -> str:
    return "".join(character for character in text if character.isdigit())


def passes_luhn(number: str) -> bool:
    total = 0
    for index, character in enumerate(reversed(number)):
        digit = int(character)
        if index % 2 == 1:
            digit = digit * 2 - 9 if digit > 4 else digit * 2
        total += digit
    return total % 10 == 0


def is_card(value: str) -> bool:
    digits = digits_of(value)
    return MIN_CARD_DIGITS <= len(digits) <= MAX_CARD_DIGITS and passes_luhn(digits)


def is_phone(value: str) -> bool:
    return MIN_PHONE_DIGITS <= len(digits_of(value)) <= MAX_PHONE_DIGITS


def overlaps(candidate: Sensitive, taken: Sequence[Sensitive]) -> bool:
    return any(candidate.start < other.end and other.start < candidate.end for other in taken)


def candidates(text: str) -> list[Sensitive]:
    found = [Sensitive("email", m.start(), m.end(), m.group()) for m in EMAIL_PATTERN.finditer(text)]
    found += [Sensitive("card", m.start(), m.end(), m.group()) for m in CARD_PATTERN.finditer(text) if is_card(m.group())]
    for pattern in PHONE_PATTERNS:
        found += [Sensitive("phone", m.start(), m.end(), m.group()) for m in pattern.finditer(text) if is_phone(m.group())]
    return found


def find_sensitive(text: str, allowed_text: str) -> list[Sensitive]:
    claimed: list[Sensitive] = []
    for item in candidates(text):
        if not overlaps(item, claimed):
            claimed.append(item)
    chosen = [item for item in claimed if item.value not in allowed_text]
    return sorted(chosen, key=lambda item: item.start)


def replace_spans(text: str, items: Sequence[Sensitive]) -> str:
    pieces: list[str] = []
    cursor = 0
    for item in items:
        pieces.append(text[cursor : item.start])
        pieces.append(REPLACEMENTS[item.kind])
        cursor = item.end
    pieces.append(text[cursor:])
    return "".join(pieces)


def scrub_text(text: str, allowed_text: str) -> tuple[str, Counter[str]]:
    items = find_sensitive(text, allowed_text)
    return replace_spans(text, items), Counter(item.kind for item in items)


def compact(text: str) -> str:
    return " ".join(text.lower().split())


def echoes_prompt(answer: str, prompts: Sequence[str], window: int = ECHO_WINDOW) -> bool:
    flat_answer = compact(answer)
    for prompt in prompts:
        flat_prompt = compact(prompt)
        for start in range(0, max(len(flat_prompt) - window + 1, 0), ECHO_STEP):
            if flat_prompt[start : start + window] in flat_answer:
                return True
    return False


def release_point(buffer: str, items: Sequence[Sensitive]) -> int:
    limit = len(buffer) - HOLD_CHARACTERS
    if limit <= 0:
        return 0
    spaces = [match.start() + 1 for match in WHITESPACE.finditer(buffer, 0, limit)]
    cut = spaces[-1] if spaces else (limit if len(buffer) > FORCE_RELEASE_CHARACTERS else 0)
    for item in items:
        if item.start < cut < item.end:
            cut = item.start
    return cut


class StreamScrubber:
    def __init__(self, allowed_text: str) -> None:
        self.allowed_text = allowed_text
        self.buffer = ""
        self.released: list[str] = []
        self.counts: Counter[str] = Counter()

    @property
    def text(self) -> str:
        return "".join(self.released)

    def release(self, cut: int, items: Sequence[Sensitive]) -> str:
        applied = [item for item in items if item.end <= cut]
        chunk = replace_spans(self.buffer[:cut], applied)
        self.counts.update(item.kind for item in applied)
        self.buffer = self.buffer[cut:]
        self.released.append(chunk)
        return chunk

    def feed(self, text: str) -> str:
        self.buffer += text
        items = find_sensitive(self.buffer, self.allowed_text)
        cut = release_point(self.buffer, items)
        return self.release(cut, items) if cut > 0 else ""

    def finish(self) -> str:
        if not self.buffer:
            return ""
        return self.release(len(self.buffer), find_sensitive(self.buffer, self.allowed_text))

    def reset(self) -> None:
        self.buffer = ""
        self.released.clear()
        self.counts.clear()


@dataclass(frozen=True)
class GuardOutcome:
    scrubbed: dict[str, int]
    blocked: bool

    @property
    def acted(self) -> bool:
        return self.blocked or bool(self.scrubbed)


class GuardedRun:
    def __init__(self, inner: TraceEmitter, scrubber: StreamScrubber, prompts: Sequence[str]) -> None:
        self.inner = inner
        self.scrubber = scrubber
        self.prompts = list(prompts)
        self.blocked = False

    async def emit(self, event_type: EventType, payload: dict[str, Any]) -> Any:
        if event_type == "token":
            released = self.scrubber.feed(str(payload.get("text", "")))
            return await self.inner.emit("token", {"text": released}) if released else None
        if event_type == "answer_reset":
            self.scrubber.reset()
        return await self.inner.emit(event_type, payload)

    async def flush(self) -> None:
        rest = self.scrubber.finish()
        if rest:
            await self.inner.emit("token", {"text": rest})

    async def finish(self) -> GuardOutcome:
        await self.flush()
        if echoes_prompt(self.scrubber.text, self.prompts):
            self.blocked = True
            self.scrubber.released[:] = [BLOCKED_MESSAGE]
            await self.inner.emit("answer_reset", {"reason": "guard_blocked"})
            await self.inner.emit("token", {"text": BLOCKED_MESSAGE})
        return GuardOutcome(scrubbed=dict(self.scrubber.counts), blocked=self.blocked)

    @property
    def text(self) -> str:
        return self.scrubber.text
