"""Regex pattern interpolation (cf. spec §8.2)."""

import re
from dataclasses import dataclass

from p2pwatch.domain.matching.models import TargetSegment

# Detects ONLY identifier placeholders ``{name}``; a regex quantifier like
# ``{2,4}`` or ``{3}`` is not an identifier and is left untouched.
PLACEHOLDER = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}")
# Placeholders filled per target by ``interpolate``; fragments may not shadow them.
TARGET_PLACEHOLDERS: frozenset[str] = frozenset(
    {"season", "seasonal_number", "absolute_number", "letter", "title"}
)


class InterpolationError(Exception):
    """Interpolation error: unknown placeholder."""


def interpolate(pattern: str, *, target: TargetSegment) -> str:
    """Substitutes the whitelist ``{season} {seasonal_number} {absolute_number} {letter}
    {title}``.

    All values are inserted ``re.escape``-d (literal). Any other placeholder raises
    :class:`InterpolationError`.
    """
    return PLACEHOLDER.sub(_PlaceholderReplacer(target=target), pattern)


@dataclass(frozen=True, kw_only=True)
class _PlaceholderReplacer:
    """A placeholder's match replaced by ``target``'s value, escaped."""

    target: TargetSegment

    def __call__(self, match: "re.Match[str]") -> str:
        name = match.group(1)
        if name == "season":
            return str(re.escape(str(self.target.season)))
        if name == "seasonal_number":
            return str(re.escape(str(self.target.seasonal_number)))
        if name == "absolute_number":
            return str(re.escape(str(self.target.absolute_number)))
        if name == "letter":
            return str(re.escape(self.target.letter.upper()))
        if name == "title":
            return str(re.escape(self.target.title))
        raise InterpolationError(f"unknown placeholder: {{{name}}}")
