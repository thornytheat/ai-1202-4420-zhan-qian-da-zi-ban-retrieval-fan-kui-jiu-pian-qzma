from dataclasses import dataclass, field
from math import isfinite


@dataclass(frozen=True)
class LabelPassagesMatch:
    label_reference: str
    strengths: tuple[tuple[str, float], ...]
    relevance: float
    coverage: float

    def describe(self):
        return {'relevance': round(self.relevance, 8), 'coverage': round(self.coverage, 6),
                'channels': {placard_name: round(readership_value, 6) for placard_name, readership_value in self.strengths}}


@dataclass(frozen=True)
class LabelPassagesRetrieval:
    matches: tuple[LabelPassagesMatch, ...]
    context_key: str
    channels: dict[str, int]
    reason: str | None
    diagnostics: dict = field(default_factory=dict)


def valid_scores(scores, glyph_size_permitted):
    return {placard_reference: readership_value for placard_reference, readership_value in scores.items() if placard_reference in glyph_size_permitted
            and isfinite(readership_value) and readership_value > 0}
