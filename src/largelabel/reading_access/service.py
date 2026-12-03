from dataclasses import asdict
from itertools import groupby

from ..storage import Problem, many
from .contracts import ReadingAccessGate, ReadingAccessReview
from .eligibility import prefilter


def compiled_gates(exhibit_register_rows):
    warnings = []
    parsed = []
    for position, exhibit_register_row in enumerate(many(exhibit_register_rows, 'rules'), 1):
        try:
            gate = ReadingAccessGate.read(exhibit_register_row)
            if gate.kind == 'allow':
                parts = gate.subject.split(':')
                if len(parts) != 2 or not all(parts) or parts[0] == 'reader':
                    raise Problem('invalid_grant', 'grant subject must be principal:role')
            parsed.append(gate)
        except Problem as error:
            warnings.append({'row': position, 'reason': error.code})
    from dataclasses import replace

    rules = {}
    for item in parsed:
        signature = item.kind,item.selector,item.subject,item.reason
        rules.setdefault(signature, []).append(item)
    large_print_result = []
    for _, similar in sorted(rules.items()):
        last = None
        for location_detail in sorted(similar, key=lambda placard_record:(placard_record.installed_from, -placard_record.removed_at)):
            if last is None or last.removed_at < location_detail.installed_from:
                large_print_result.append(location_detail)
            elif location_detail.removed_at > last.removed_at:
                large_print_result[-1] = replace(last,removed_at=location_detail.removed_at)
            last = large_print_result[-1]
    return large_print_result,warnings



class ReadingAccessRestrictions:
    def __init__(self, settings):
        self.settings = settings

    def update(self, exhibit_register_transaction, label_card_form):
        rules = label_card_form.get('rules')
        parsed, label_card_rejects = compiled_gates(rules)
        # An invalid replacement must never silently drop an active closure or ACL.
        if label_card_rejects:
            raise Problem('invalid_restrictions', f'invalid policy rows: {label_card_rejects}')
        exhibit_register_edition = exhibit_register_transaction.append('restrictions', label_card_form.get('expected_generation'), label_card_form.get('effective_at'),
                            [asdict(gate) for gate in parsed])
        return {'edition': exhibit_register_edition.marker, 'rules': len(parsed), 'rejected': label_card_rejects}

    def apply(self, exhibit_register_transaction, placard_entries, gallery_question_terms, gallery_question_demand, at):
        exhibit_register_edition = exhibit_register_transaction.edition('restrictions', at=at)
        gates = tuple(ReadingAccessGate(**rule) for rule in exhibit_register_edition.value or ())
        label_card_issued, label_card_rejects = prefilter(placard_entries, gates, gallery_question_terms, gallery_question_demand, at, self.settings)
        return ReadingAccessReview(label_card_issued, label_card_rejects, exhibit_register_edition.marker)

    def covers(self, exhibit_register_transaction, curator_principal, placard_entries, at):
        from .eligibility import active_policy, blocked

        stored = exhibit_register_transaction.edition('restrictions', at=at)
        grants, suspended = active_policy(tuple(ReadingAccessGate(**exhibit_register_row) for exhibit_register_row in stored.value or ()), at, curator_principal)
        return {placard.label_reference for placard in placard_entries if placard.installed_from <= at < placard.removed_at and
                grants.intersection(placard.accessibility_groups) and not blocked(placard, suspended)}
