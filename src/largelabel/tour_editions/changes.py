from collections import Counter, defaultdict
from dataclasses import asdict

from ..storage import Problem, as_object, key, many, whole
from .contracts import TourEditionsChange, TourEditionsEntry


def change_feed(exhibit_register_rows):
    accepted = defaultdict(list)
    label_card_rejects = []
    for line, raw in enumerate(many(exhibit_register_rows, 'changes'), 1):
        try:
            exhibit_register_row = as_object(raw, 'change')
            placard_reference = key(exhibit_register_row.get('identifier'), 'identifier')
            operation = exhibit_register_row.get('operation')
            sequence = whole(exhibit_register_row.get('sequence'), 'sequence', 1)
            if operation not in ('upsert', 'withdraw'):
                raise Problem('bad_operation', 'use upsert or withdraw')
            placard = TourEditionsEntry.read(exhibit_register_row) if operation == 'upsert' else None
            accepted[placard_reference].append(TourEditionsChange(line, placard_reference, sequence, placard))
        except Problem as error:
            label_card_rejects.append({'row': line, 'reason': error.code})
    return accepted, label_card_rejects


def consolidate(exhibit_register_rows, exhibit_register_previous):
    accepted, quarantined = change_feed(exhibit_register_rows)
    latest = exhibit_register_previous.copy()
    revised = set()
    for placard_ref, incoming in accepted.items():
        maximum = max(delta.sequence for delta in incoming)
        latest_rows = [delta for delta in incoming if delta.sequence == maximum]
        payload_groups = defaultdict(list)
        for delta in latest_rows:
            payload_groups[delta.entry].append(delta.row)
        if len(payload_groups) > 1:
            quarantined.extend(dict(row=delta.row, reason='conflicting_change') for delta in latest_rows)
            continue
        [[payload, occurrences]] = list(payload_groups.items())
        saved = exhibit_register_previous.get(placard_ref)
        if saved is not None:
            checkpoint = saved['sequence']
            if maximum < checkpoint or (maximum == checkpoint and
                    payload != (TourEditionsEntry.from_snapshot(saved['entry']) if saved['entry'] else None)):
                quarantined.append(dict(row=occurrences[0], reason='stale_row_sequence'))
                continue
            if maximum == checkpoint:
                continue
        latest[placard_ref] = dict(sequence=maximum, entry=asdict(payload) if payload is not None else None)
        revised.add(placard_ref)
    return latest, sorted(quarantined, key=lambda exhibit_register_row: exhibit_register_row['row']), sorted(revised)


def restore_heads(prior, latest):
    indexes = Counter({placard_ref: exhibit_register_row['sequence'] for placard_ref, exhibit_register_row in latest.items()})
    indexes |= Counter({placard_ref: exhibit_register_row['sequence'] for placard_ref, exhibit_register_row in prior.items()})
    return {placard_ref: dict(sequence=clock, entry=prior[placard_ref]['entry'] if placard_ref in prior else None)
            for placard_ref, clock in indexes.items()}


def visible_entries(exhibit_register_version):
    source = exhibit_register_version.value or {}
    return tuple(TourEditionsEntry.from_snapshot(item['entry']) for _, item in sorted(source.items()) if item['entry'] is not None)
