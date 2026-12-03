from dataclasses import dataclass, field


@dataclass(frozen=True)
class FormatPlacementCandidate:
    entry: object
    match: object
    feature: object

    @property
    def label_reference(self):
        return self.entry.label_reference


@dataclass(frozen=True)
class FormatPlacementLine:
    candidate: FormatPlacementCandidate
    quantity: int
    reason: str

    def describe(self):
        placard_record = self.candidate.entry
        return {'identifier': placard_record.label_reference, 'title': placard_record.exhibit_name, 'source': placard_record.source,
                'district': placard_record.gallery_area, 'category': placard_record.medium_kind, 'quantity': self.quantity,
                'reason': self.reason, 'capacity': placard_record.placements, 'font_pt': placard_record.print_size_pt,
                'until': placard_record.removed_at, 'signals': self.candidate.feature.describe(),
                'retrieval': self.candidate.match.describe()}


@dataclass(frozen=True)
class FormatPlacementDecision:
    lines: tuple[FormatPlacementLine, ...] = ()
    status: str = 'no_match'
    reasons: dict = field(default_factory=dict)
    details: dict = field(default_factory=dict)

    def describe(self):
        return {'status': self.status, 'items': [line.describe() for line in self.lines],
                'reason_counts': self.reasons, **self.details}


@dataclass(frozen=True)
class FormatPlacementDecisionInput:
    query: object
    demand: object
    at: int
    limit: int
    subject: str
    as_of_receipt: str
    events: tuple[dict, ...]
    control: dict
