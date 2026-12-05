"""Tag filter expressions, e.g. ``night AND NOT fix-later``. Plain Python, no Qt.

Grammar (keywords are case-insensitive, a bare space means AND)::

    expr   := term ("OR" term)*
    term   := factor (["AND"] factor)*
    factor := "NOT" factor | "(" expr ")" | NAME | "quoted name"

Tag names match case-insensitively, like tags themselves (see Project.add_tag).
A tag literally named ``and`` / ``or`` / ``not`` must be quoted.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

_KEYWORDS = {"AND", "OR", "NOT"}


class TagFilterError(ValueError):
    """The expression can't be parsed. ``position`` is a 0-based character offset."""

    def __init__(self, message: str, position: int):
        super().__init__(f"{message} (at character {position + 1})")
        self.position = position


@dataclass(frozen=True)
class _Token:
    kind: str  # "name" | "AND" | "OR" | "NOT" | "(" | ")"
    text: str
    position: int


def _tokenize(expr: str) -> list[_Token]:
    tokens: list[_Token] = []
    i = 0
    while i < len(expr):
        ch = expr[i]
        if ch.isspace():
            i += 1
        elif ch in "()":
            tokens.append(_Token(ch, ch, i))
            i += 1
        elif ch == '"':
            end = expr.find('"', i + 1)
            if end < 0:
                raise TagFilterError("Missing closing quote", i)
            name = expr[i + 1 : end].strip()
            if not name:
                raise TagFilterError("Empty tag name", i)
            tokens.append(_Token("name", name, i))
            i = end + 1
        else:
            start = i
            while i < len(expr) and not expr[i].isspace() and expr[i] not in '()"':
                i += 1
            word = expr[start:i]
            upper = word.upper()
            tokens.append(_Token(upper if upper in _KEYWORDS else "name", word, start))
    return tokens


_Pred = Callable[[set[str]], bool]


class _Parser:
    def __init__(self, expr: str):
        self.expr = expr
        self.tokens = _tokenize(expr)
        self.pos = 0
        self.names: set[str] = set()

    def peek(self) -> _Token | None:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def take(self) -> _Token:
        token = self.tokens[self.pos]
        self.pos += 1
        return token

    def parse(self) -> _Pred:
        if not self.tokens:
            raise TagFilterError("Empty filter", 0)
        pred = self.expr_()
        token = self.peek()
        if token is not None:
            raise TagFilterError(f"Unexpected {token.text!r}", token.position)
        return pred

    def expr_(self) -> _Pred:
        parts = [self.term()]
        while (token := self.peek()) is not None and token.kind == "OR":
            self.take()
            parts.append(self.term())
        return parts[0] if len(parts) == 1 else (lambda tags: any(p(tags) for p in parts))

    def term(self) -> _Pred:
        parts = [self.factor()]
        while (token := self.peek()) is not None and token.kind not in ("OR", ")"):
            if token.kind == "AND":
                self.take()
            parts.append(self.factor())
        return parts[0] if len(parts) == 1 else (lambda tags: all(p(tags) for p in parts))

    def factor(self) -> _Pred:
        token = self.peek()
        if token is None:
            raise TagFilterError("Expression ends too early", len(self.expr))
        if token.kind == "NOT":
            self.take()
            inner = self.factor()
            return lambda tags: not inner(tags)
        if token.kind == "(":
            self.take()
            inner = self.expr_()
            close = self.peek()
            if close is None or close.kind != ")":
                raise TagFilterError("Missing ')'", close.position if close else len(self.expr))
            self.take()
            return inner
        if token.kind == "name":
            self.take()
            key = token.text.casefold()
            self.names.add(key)
            return lambda tags: key in tags
        raise TagFilterError(f"Unexpected {token.text!r}", token.position)


@dataclass(frozen=True)
class TagFilter:
    expression: str
    names: frozenset[str]  # casefolded tag names the expression refers to
    _pred: _Pred

    def matches(self, tags: set[str] | frozenset[str] | tuple[str, ...]) -> bool:
        return self._pred({t.casefold() for t in tags})


def parse_tag_filter(expression: str) -> TagFilter:
    """Parse ``expression``; raises TagFilterError if it is malformed or empty."""
    parser = _Parser(expression)
    pred = parser.parse()
    return TagFilter(expression.strip(), frozenset(parser.names), pred)


def quote_tag(name: str) -> str:
    """``name`` as it must be written in a filter expression."""
    plain = name and not any(c.isspace() or c in '()"' for c in name) and name.upper() not in _KEYWORDS
    return name if plain else '"' + name.replace('"', "") + '"'
