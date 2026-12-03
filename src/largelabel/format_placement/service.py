from math import isfinite

from ..storage import Problem
from .contracts import FormatPlacementCandidate, FormatPlacementDecisionInput
from .selection import explain, plan


class FormatPlacementDeskDecision:
    def __init__(self, settings):
        self.settings = settings

    def choose(self, placard_entries, placard_hits, readership_signals, inquiry, gallery_question_demand, gallery_question, at, location_events, control=None):
        by_identifier = {placard.label_reference: placard for placard in placard_entries}
        placard_candidates = []
        for match in placard_hits:
            item = by_identifier.get(match.label_reference)
            readership_feature = readership_signals.get(match.label_reference)
            if item is None or readership_feature is None:
                raise Problem('candidate_context_changed', 'inconsistent catalog, retrieval or feature input', 409)
            placard_candidates.append(FormatPlacementCandidate(item, match, readership_feature))
        environment = FormatPlacementDecisionInput(inquiry, gallery_question_demand, at, gallery_question['limit'], gallery_question['subject'],
                                    gallery_question['request_id'], tuple(location_events), control or {})
        label_card_selection = plan(tuple(placard_candidates), environment, self.settings)
        self.validate(label_card_selection, by_identifier, environment)
        label_card_selection.details['allocation_notes'] = explain(label_card_selection, placard_candidates, environment)
        return label_card_selection

    def validate(self, plan_result, indexed, gallery_question):
        identifiers = [line.candidate.label_reference for line in plan_result.lines]
        if len(identifiers) != len(set(identifiers)) or len(identifiers) > gallery_question.limit:
            raise Problem('invalid_selection_count', 'recommendations exceed the allowed display count', 409)
        for line in plan_result.lines:
            item = line.candidate
            capacity = indexed[item.label_reference].placements
            if not 0 < line.quantity <= capacity or not isfinite(item.feature.value):
                raise Problem('invalid_selection_quantity', 'selection exceeds capacity or uses an invalid signal', 409)
        if self.settings.get('collective_amount') and sum(line.quantity for line in plan_result.lines) > gallery_question.demand.amount:
            raise Problem('invalid_selection_quantity', 'allocation exceeds requested quantity', 409)
        self.verify_evidence(plan_result,indexed)

    def verify_evidence(self, plan_result, indexed):
        identifiers = [line.candidate.label_reference for line in plan_result.lines]
        if not self.settings['citations']:
            return
        source_ids = []
        for span in plan_result.details.get('citations', ()):
            placard_ref = span['identifier']
            placard = indexed.get(placard_ref)
            if placard is None or placard.label_text[span['start']:span['end']] != span['quote']:
                raise Problem('citation_changed', 'citation no longer maps to its exact source', 409)
            source_ids.append(placard_ref)
        if source_ids != identifiers:
            raise Problem('citation_missing', 'every answer must have the matching source span', 409)
