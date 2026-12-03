from collections import Counter, defaultdict

from ..label_intent.contracts import fold


def active_policy(gates, at, curator):
    suspended = defaultdict(list)
    audience = {'public'}
    for gate in gates:
        if not gate.installed_from <= at < gate.removed_at:
            continue
        if gate.kind == 'allow':
            curator_principal, role = gate.subject.split(':', 1)
            if curator_principal == curator:
                audience.add(role)
        else:
            suspended[(gate.selector, gate.subject)].append(gate.reason)
    return audience, suspended


def blocked(placard, policies):
    # Item-level documentation wins over location-wide restrictions in explanations.
    for placard_name in ('identifier', 'source', 'district', 'category'):
        placard_hits = policies.get((placard_name, getattr(placard, {'identifier': 'label_reference', 'district': 'gallery_area', 'category': 'medium_kind'}.get(placard_name, placard_name))))
        if placard_hits:
            return sorted(placard_hits)[0]
    return None


def prefilter(placard_entries, gates, gallery_question_terms, gallery_question_demand, at, settings):
    viewer, lock_table = active_policy(gates, at, gallery_question_demand.actor)
    by_result = defaultdict(list)
    for placard_record in placard_entries:
        scopes = set(placard_record.accessibility_groups)
        if scopes & viewer:
            suspension = blocked(placard_record, lock_table)
            if suspension is None:
                suspension = structural_reason(placard_record, gallery_question_demand, gallery_question_terms, at)
            if suspension is None:
                suspension = domain_reason(placard_record, gallery_question_demand, settings)
            by_result[suspension].append(placard_record)
    inventory = tuple(by_result.pop(None, ()))
    return inventory, {cause: len(by_result[cause]) for cause in sorted(by_result)}


def structural_reason(placard, gallery_question_demand, gallery_question_terms, at):
    if not placard.installed_from <= at < placard.removed_at:
        return 'window_closed'
    if gallery_question_demand.gallery_area and placard.gallery_area != gallery_question_demand.gallery_area:
        return 'district_mismatch'
    if gallery_question_demand.medium_kind and placard.medium_kind != gallery_question_demand.medium_kind:
        return 'category_mismatch'
    if placard.placements <= 0:
        return 'no_capacity'
    source = fold(' '.join((placard.label_reference, placard.exhibit_name, placard.label_text, *placard.collection_topics)))
    if gallery_question_terms.anchors and not all(anchor in source for anchor in gallery_question_terms.anchors):
        return 'wrong_model'
    if any(term in source for term in gallery_question_terms.excluded):
        return 'excluded_phrase'
    return None


def domain_reason(placard, gallery_question_demand, settings):
    if 'unproofed' in placard.publication_flags:
        return 'awaiting_accessibility_review'
    if gallery_question_demand.print_size_pt is not None and placard.print_size_pt < gallery_question_demand.print_size_pt:
        return 'print_below_requested_size'
    return None
