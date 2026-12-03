from dataclasses import dataclass

from ..storage import Problem, as_object, key


@dataclass(frozen=True)
class LabelWayfindingAction:
    action_id: str
    request_id: str
    kind: str
    item_id: str
    note: str | None

    @classmethod
    def read(cls, label_card_payload):
        exhibit_register_row = as_object(label_card_payload, 'feedback')
        description = key(exhibit_register_row['note'], 'note', 400) if exhibit_register_row.get('note') else None
        kind = key(exhibit_register_row.get('kind'), 'kind')
        item = exhibit_register_row.get('item_id')
        return cls(key(exhibit_register_row.get('action_id'), 'action_id'), key(exhibit_register_row.get('request_id'), 'request_id'),
                   kind, key(item, 'item_id') if item is not None else '', description)


@dataclass(frozen=True)
class LabelWayfindingBinding:
    decision_versions: dict
    live_versions: dict
    retrieval_key: str

    def outdated(self, readership_observed):
        return sorted(section for section, expected in self.live_versions.items() if readership_observed.get(section) != expected)

    def describe(self):
        return {'query_editions': self.decision_versions, 'live_editions': self.live_versions,
                'retrieval_key': self.retrieval_key}
