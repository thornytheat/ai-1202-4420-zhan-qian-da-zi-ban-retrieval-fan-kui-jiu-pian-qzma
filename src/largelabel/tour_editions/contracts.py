from dataclasses import dataclass

from ..storage import Problem, as_object, key, many, number, whole

MEASURE = 'font_pt'


def words(exhibit_register_row, field, default=None):
    supplied = exhibit_register_row.get(field, [] if default is None else default)
    return tuple(sorted({key(readership_value, field) for readership_value in many(supplied, field, 64)}))


@dataclass(frozen=True)
class TourEditionsEntry:
    label_reference: str
    exhibit_name: str
    label_text: str
    source: str
    gallery_area: str
    medium_kind: str
    collection_topics: tuple[str, ...]
    accessibility_groups: tuple[str, ...]
    installed_from: int
    removed_at: int
    placements: int
    print_size_pt: float
    baseline_readability: float
    print_quality: float
    publication_flags: tuple[str, ...]
    exhibit_family: str

    @classmethod
    def read(cls, raw):
        exhibit_register_row = as_object(raw, 'catalog entry')
        opens = whole(exhibit_register_row.get('opens'), 'opens')
        closes = whole(exhibit_register_row.get('closes'), 'closes')
        if closes <= opens:
            raise Problem('invalid_window', 'entry closes must be after opens')
        return cls(
            label_reference=key(exhibit_register_row.get('identifier'), 'identifier'), exhibit_name=key(exhibit_register_row.get('title'), 'title', 240),
            label_text=key(exhibit_register_row.get('detail'), 'detail', 3000), source=key(exhibit_register_row.get('source'), 'source'),
            gallery_area=key(exhibit_register_row.get('district'), 'district'), medium_kind=key(exhibit_register_row.get('category'), 'category'),
            collection_topics=words(exhibit_register_row, 'tags'), accessibility_groups=words(exhibit_register_row, 'audience', ['public']),
            installed_from=opens, removed_at=closes, placements=whole(exhibit_register_row.get('capacity'), 'capacity', 0, 1_000_000),
            print_size_pt=number(exhibit_register_row.get(MEASURE), MEASURE), baseline_readability=number(exhibit_register_row.get('fallback'), 'fallback'),
            print_quality=number(exhibit_register_row.get('quality'), 'quality', 0.0, 1.0), publication_flags=words(exhibit_register_row, 'flags'),
            exhibit_family=key(exhibit_register_row.get('partner', exhibit_register_row.get('source')), 'partner'),
        )

    @classmethod
    def from_snapshot(cls, exhibit_register_row):
        return cls(**(exhibit_register_row | {field: tuple(exhibit_register_row[field]) for field in ('collection_topics', 'accessibility_groups', 'publication_flags')}))


@dataclass(frozen=True)
class TourEditionsChange:
    row: int
    label_reference: str
    sequence: int
    entry: TourEditionsEntry | None
