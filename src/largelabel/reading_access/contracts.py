from dataclasses import dataclass

from ..storage import Problem, as_object, key, many, number, whole


@dataclass(frozen=True)
class ReadingAccessGate:
    selector: str
    subject: str
    kind: str
    installed_from: int
    removed_at: int
    reason: str

    @classmethod
    def read(cls, raw):
        exhibit_register_row = as_object(raw, 'restriction')
        selector = exhibit_register_row.get('selector')
        kind = exhibit_register_row.get('kind')
        if selector not in ('identifier', 'source', 'district', 'category', 'audience'):
            raise Problem('unknown_selector', 'restriction selector is not recognized')
        if (kind not in ('suspend', 'allow') or (selector == 'audience') != (kind == 'allow')):
            raise Problem('unknown_rule', 'allow rules require audience and suspension requires a catalog selector')
        opens = whole(exhibit_register_row.get('opens'), 'opens')
        closes = whole(exhibit_register_row.get('closes'), 'closes')
        if opens >= closes:
            raise Problem('invalid_window', 'restriction must have a positive interval')
        return cls(selector, key(exhibit_register_row.get('subject'), 'subject'), kind, opens, closes,
                   key(exhibit_register_row.get('reason'), 'reason'))


@dataclass(frozen=True)
class ReadingAccessDemand:
    gallery_area: str | None
    medium_kind: str | None
    amount: int
    print_size_pt: float | None
    actor: str

    @classmethod
    def read(cls, raw, curator):
        district = key(raw['district'], 'district') if 'district' in raw else None
        category = key(raw['category'], 'category') if 'category' in raw else None
        amount = whole(raw.get('amount', 1), 'amount', 1, 100_000)
        measure = number(raw['font_pt'], 'font_pt') if 'font_pt' in raw else None
        return cls(district, category, amount, measure, curator)


@dataclass(frozen=True)
class ReadingAccessReview:
    accepted: tuple
    reasons: dict[str, int]
    edition: dict
