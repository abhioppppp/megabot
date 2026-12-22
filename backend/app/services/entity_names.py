import unicodedata

from app.services.retrieval import STOPWORDS, TOKEN_PATTERN

MAX_NGRAM_WORDS = 4
MAX_QUESTION_TOKENS = 200
POSSESSIVE_SUFFIX = "'s"
LEADING_ARTICLE = "the"
APOSTROPHES = str.maketrans({"\u2019": "'", "\u2018": "'"})


def name_tokens(text: str) -> list[str]:
    folded = unicodedata.normalize("NFKC", text).translate(APOSTROPHES).casefold()
    tokens = [token.removesuffix(POSSESSIVE_SUFFIX) for token in TOKEN_PATTERN.findall(folded)]
    return [token for token in tokens if token]


def normalize_name(text: str) -> str:
    tokens = name_tokens(text)
    if len(tokens) > 1 and tokens[0] == LEADING_ARTICLE:
        tokens = tokens[1:]
    return " ".join(tokens)


def is_usable_name(normalized: str) -> bool:
    return len(normalized) > 1 and any(character.isalpha() for character in normalized)


def display_name(text: str) -> str:
    words = " ".join(text.split())
    head, _, rest = words.partition(" ")
    return rest if rest and head.casefold() == LEADING_ARTICLE else words


def question_ngrams(question: str) -> list[str]:
    tokens = name_tokens(question)[:MAX_QUESTION_TOKENS]
    grams: dict[str, None] = {}
    for size in range(1, MAX_NGRAM_WORDS + 1):
        for start in range(len(tokens) - size + 1):
            words = tokens[start : start + size]
            if size == 1 and words[0] in STOPWORDS:
                continue
            gram = " ".join(words)
            if is_usable_name(gram):
                grams[gram] = None
    return list(grams)
