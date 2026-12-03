from collections import Counter
from dataclasses import asdict
import json

from ..storage import Problem, fingerprint
from .contracts import LabelWayfindingBinding


OUTPUT = 'legible_labels'


def assemble(gallery_question, gallery_question_terms, placard_hits, access_label_review, label_card, binding, lookup):
    ledger = {placard_name:gallery_question[placard_name] for placard_name in ('request_id','subject')}
    ledger['as_of'] = gallery_question['at']
    placard_record = label_card.describe()
    revision_status, room_records = placard_record.pop('status'),placard_record.pop('items')
    recorded = dict(normalized=gallery_question_terms.text,anchors=gallery_question_terms.anchors,replacements=gallery_question_terms.replacements)
    recalled = dict(channels=placard_hits.channels,diagnostics=placard_hits.diagnostics,fallback=placard_hits.reason)
    context = tuple(dict.fromkeys((*gallery_question_terms.terms,*gallery_question_terms.context_terms)))
    return ledger | {'legible_labels':room_records,'outcome':revision_status,'details':placard_record,
                     'eligible_count':len(access_label_review.accepted),'rejected':access_label_review.reasons,
                     'query':recorded,'retrieval':recalled,'context_terms':context,
                     'referenced_receipt':gallery_question.get('from_request') if gallery_question_terms.continuation else None,
                     'selection':lookup(room_records,gallery_question,placard_record),'binding':binding.describe()}


def verified(large_print_result, versions):
    label_card_form = large_print_result['binding']
    holder = LabelWayfindingBinding(label_card_form['query_editions'], label_card_form['live_editions'], label_card_form['retrieval_key'])
    outdated = holder.outdated(versions)
    if outdated:
        raise Problem('edition_changed', ', '.join(outdated), 409)
    return large_print_result


def event_target(large_print_result, item, kind):
    if kind == 'zero_results':
        if item or large_print_result[OUTPUT]:
            raise Problem('unexpected_result_feedback', 'zero_results requires an empty result')
        return ''
    if item not in {line['identifier'] for line in large_print_result[OUTPUT]}:
        raise Problem('item_not_presented', 'item is not part of this receipt')
    return large_print_result['details'].get('delivery_keys', {}).get(item, item)


def occurrences(exhibit_register_transaction, curator, subject, at, window, kinds, global_events):
    statement = 'SELECT item_id,kind,happened,extra,principal FROM actions WHERE happened BETWEEN ? AND ? ORDER BY happened DESC,action_id'
    values = [max(0,at-window)+1,at]
    location_events = []
    for code,kind,seconds,raw,writer in exhibit_register_transaction.sql.execute(statement,values):
        if kind not in kinds:
            continue
        if global_events or (writer == curator and json.loads(raw)['subject'] == subject):
            location_events.append(dict(kind=kind,item_id=code,happened=seconds))
        if len(location_events) >= 4000:
            break
    return tuple(location_events)


def action_signature(action):
    return fingerprint(asdict(action))


def pick_totals(picks):
    label_card_chosen = Counter()
    allocated = 0
    for item in picks:
        label_card_chosen[item['source']] += 1
        allocated += item['quantity']
    return label_card_chosen, allocated


def outcome_view(picks, gallery_question, exhibit_register_data):
    return {'reading_positions': {item['identifier']: i for i, item in enumerate(picks, 1)},
            'largest_print_pt': max((item['font_pt'] for item in picks), default=None),
            'prior_failed_searches': exhibit_register_data.get('previous_zero_results', 0)}
