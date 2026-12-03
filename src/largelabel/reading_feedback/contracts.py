from dataclasses import dataclass

from ..storage import Problem, as_object, key, number, whole

LABEL = 'read_rate'
CURRENT = 'pct'
LEGACY = 'ratio'


@dataclass(frozen=True)
class ReadingFeedbackObservation:
    label_reference: str
    sampled: int
    received: int
    schema: int
    unit: str
    value: float
    origin: str

    @classmethod
    def read(cls, raw):
        exhibit_register_row = as_object(raw, 'observation')
        if exhibit_register_row.get('field') != LABEL:
            raise Problem('unknown_feature', LABEL)
        sampled = whole(exhibit_register_row.get('sampled'), 'sampled')
        received = whole(exhibit_register_row.get('received'), 'received')
        if received < sampled:
            raise Problem('observation_clock_order', 'received before sampling')
        unit = key(exhibit_register_row.get('unit'), 'unit')
        schema = whole(exhibit_register_row.get('schema'), 'schema', 1, 100)
        readership_value = number(exhibit_register_row.get('value'), 'value')
        return cls(key(exhibit_register_row.get('identifier'), 'identifier'), sampled, received,
                   schema, unit, readership_value, key(exhibit_register_row.get('origin'), 'origin'))

    @property
    def unique_key(self):
        return self.label_reference, self.sampled, self.received, self.schema, self.origin


def retraction_key(raw):
    exhibit_register_row = as_object(raw, 'retraction')
    if 'field' in exhibit_register_row and exhibit_register_row['field'] != LABEL:
        raise Problem('unknown_feature', LABEL)
    return (key(exhibit_register_row.get('identifier'), 'identifier'), whole(exhibit_register_row.get('sampled'), 'sampled'),
            whole(exhibit_register_row.get('received'), 'received'), whole(exhibit_register_row.get('schema'), 'schema', 1, 100),
            key(exhibit_register_row.get('origin'), 'origin'))


@dataclass(frozen=True)
class ReadingFeedbackFeature:
    value: float
    source: str
    age: int | None
    reason: str | None
    observations: tuple[tuple[str, int], ...] = ()

    def describe(self):
        return {'field': LABEL, 'value': self.value, 'unit': CURRENT, 'source': self.source,
                'age': self.age, 'reason': self.reason, 'observations': self.observations}
