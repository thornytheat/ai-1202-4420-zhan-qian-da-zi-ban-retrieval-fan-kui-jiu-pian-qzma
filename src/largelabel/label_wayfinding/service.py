import json

from ..storage import Problem, encoded, fingerprint
from .audit import action_signature, assemble, event_target, occurrences, outcome_view, verified
from .contracts import LabelWayfindingAction


class LabelWayfindingReceipts:
    def __init__(self, settings):
        self.settings = settings

    def request_key(self, gallery_question):
        # An omitted time stays absent from the retry signature.
        return fingerprint(gallery_question)

    def cached(self, exhibit_register_transaction, curator, request_id, digest, editions):
        exhibit_register_previous = exhibit_register_transaction.receipt(curator, request_id)
        if exhibit_register_previous is None:
            return None
        token, large_print_result = exhibit_register_previous
        if digest != token:
            raise Problem('request_conflict', 'same request_id with different parameters', 409)
        return verified(large_print_result, editions)

    def retrieve(self, exhibit_register_transaction, curator, request_id, editions):
        stored = exhibit_register_transaction.receipt(curator, request_id)
        if stored is None:
            raise Problem('receipt_missing', 'no receipt for the current reader', 404)
        return verified(stored[1], editions)

    def write(self, exhibit_register_transaction, curator, gallery_question, digest, gallery_question_terms, placard_hits, access_label_review, label_card, binding):
        large_print_result = assemble(gallery_question, gallery_question_terms, placard_hits, access_label_review, label_card, binding, outcome_view)
        exhibit_register_transaction.save_receipt(curator, gallery_question['request_id'], digest, large_print_result)
        return json.loads(encoded(large_print_result))

    def recheck(self, exhibit_register_transaction, large_print_result, curator, now, exhibit_register, access_label_constraints):
        saved = {line['identifier'] for line in large_print_result['legible_labels']}
        if not saved:
            return large_print_result
        generation = large_print_result['binding']['query_editions']['catalog']['generation']
        published, current_entries = exhibit_register.at(exhibit_register_transaction, now)
        if generation != published['generation'] and not self.settings['citations']:
            current_entries = exhibit_register.at(exhibit_register_transaction, large_print_result['as_of'])[1]
        targets = tuple(placard for placard in current_entries if placard.label_reference in saved)
        glyph_size_permitted = access_label_constraints.covers(exhibit_register_transaction, curator, targets, now)
        if saved != glyph_size_permitted:
            raise Problem('eligibility_changed', 'cited or selected entries are no longer available', 409)
        return large_print_result

    def history(self, exhibit_register_transaction, curator, subject, at):
        return occurrences(exhibit_register_transaction, curator, subject, at, self.settings['event_horizon'], self.settings['actions'],
                           self.settings['shared_history'])

    def feedback(self, exhibit_register_transaction, curator, raw, time, editions, recheck):
        action = LabelWayfindingAction.read(raw)
        if self.settings['shared_history'] and curator not in self.settings['feedback_authorities']:
            raise Problem('feedback_authority_required', 'shared attendance requires staff', 403)
        if action.kind not in self.settings['actions']:
            raise Problem('unknown_feedback', action.kind)
        signature = action_signature(action)
        exhibit_register_previous = exhibit_register_transaction.action(curator, action.action_id)
        if exhibit_register_previous is not None:
            if json.loads(exhibit_register_previous['extra'])['signature'] != signature:
                raise Problem('action_conflict', action.action_id, 409)
            return {'action_id': action.action_id, 'recorded_at': exhibit_register_previous['happened'], 'duplicate': True}
        answer = recheck(self.retrieve(exhibit_register_transaction, curator, action.request_id, editions))
        if time < answer['as_of']:
            raise Problem('early_feedback', 'feedback cannot precede the decision')
        glyph_size_target = event_target(answer, action.item_id, action.kind)
        routing = answer['details'].get('routing', {})
        exhibit_register_transaction.save_action(curator, action.action_id, action.request_id, glyph_size_target, action.kind, time,
                       {'signature': signature, 'subject': answer['subject'], 'note': action.note,
                        'variant': routing.get('variant'), 'experiment': routing.get('name')})
        return {'action_id': action.action_id, 'recorded_at': time, 'duplicate': False}
