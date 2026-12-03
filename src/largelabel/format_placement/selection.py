from collections import Counter, defaultdict
from dataclasses import replace
from itertools import groupby
from math import log1p

from .contracts import FormatPlacementDecision, FormatPlacementLine


def ordered(placard_candidates, penalty):
    return sorted(placard_candidates, key=lambda item: (*penalty(item), -item.match.relevance, item.label_reference))


def allocate(placard_candidates, limit, amount, reason):
    remaining = amount
    accepted = []
    for placard_candidate in placard_candidates:
        allocated = min(remaining, placard_candidate.entry.placements)
        if allocated > 0:
            accepted.append(FormatPlacementLine(placard_candidate, allocated, reason))
            remaining -= allocated
        if remaining == 0 or len(accepted) == limit:
            break
    return tuple(accepted), remaining


def placed(room_records, limit, quantity, why):
    return tuple(FormatPlacementLine(item, quantity, why) for item in room_records[:limit])


def diversify(room_records, limit, per_group, attribute, penalty):
    remaining = list(room_records)
    used = Counter()
    label_card_issued = []
    while remaining and len(label_card_issued) < limit:
        valid = [item for item in remaining if used[getattr(item.entry, attribute)] < per_group]
        if not valid:
            break
        choice = min(valid, key=lambda c: (*penalty(c, used[getattr(c.entry, attribute)]),
                                           -c.match.relevance, c.label_reference))
        used[getattr(choice.entry, attribute)] += 1
        remaining.remove(choice)
        label_card_issued.append(choice)
    return label_card_issued, dict(used)


def plan(placard_candidates, view, settings):
    if not placard_candidates:
        return FormatPlacementDecision(reasons={'no_candidates': 1})
    return decide(placard_candidates, view, settings)


def adjudicate(placard_candidates, events, at, settings):
    """Settle conflicts between measured readings and reader feedback.

    A lone 'located' tap may be an accident, so positive feedback only counts
    once the sample reaches measurement_tolerance. A fresh 'unreadable' report
    can precede the terminal noticing glare, so unreadable feedback newer than
    the reading wins once its half-life-decayed weight reaches one fresh report.
    """
    half_life = max(settings['half_life'], 1)
    tolerance = settings['measurement_tolerance']
    high_mark = settings['quantile_pct']
    located = Counter()
    unreadable = defaultdict(list)
    for event in events:
        if event['kind'] == 'located':
            located[event.get('item_id', '')] += 1
        elif event['kind'] == 'unreadable':
            unreadable[event.get('item_id', '')].append(event.get('happened', at))
    verdicts = {}
    for candidate in placard_candidates:
        reference = candidate.label_reference
        feature = candidate.feature
        measured_at = at - feature.age if feature.age is not None else None
        fresh = [moment for moment in unreadable.get(reference, ()) if measured_at is None or moment > measured_at]
        weight = sum(0.5 ** (max(at - moment, 0) / half_life) for moment in fresh)
        taps = located.get(reference, 0)
        verdicts[reference] = {
            'verdict': 'unreadable_overrides_reading' if weight >= 1 else 'recommendable',
            'basis': feature.source,
            'measured_value': feature.value,
            'high_completion': feature.value >= high_mark,
            'missing_reading_reason': feature.reason,
            'feedback': {'located': taps, 'trusted_located': taps if taps >= tolerance else 0,
                         'unreadable': len(unreadable.get(reference, ())), 'fresh_unreadable': len(fresh),
                         'decayed_unreadable': round(weight, 8)},
        }
    return verdicts


def decide(placard_candidates, view, settings):
    failed = sum(event['kind'] == 'zero_results' for event in view.events)
    verdicts = adjudicate(placard_candidates, view.events, view.at, settings)
    vetoed = sorted(reference for reference, outcome in verdicts.items() if outcome['verdict'] != 'recommendable')
    standing = [item for item in placard_candidates if item.label_reference not in vetoed]

    def utility(item):
        sample = verdicts[item.label_reference]['feedback']
        preference = (3 + sample['trusted_located']) / (6 + sample['trusted_located'] + sample['fresh_unreadable'])
        return (-preference, -item.entry.print_size_pt if failed else -item.feature.value, -item.match.coverage)

    ranking = ordered(standing, utility)
    label_card_issued = placed(ranking, view.limit, 1, 'larger_format_priority' if failed else 'readable_label')
    details = {'feedback_revision': len(view.events), 'previous_zero_results': failed, 'adjudication': verdicts}
    if vetoed:
        details['excluded_by_feedback'] = vetoed
    if not label_card_issued:
        reasons = {'unreadable_overrides_reading': len(vetoed)} if vetoed else {'no_candidates': 1}
        return FormatPlacementDecision((), 'no_match', reasons, details)
    return FormatPlacementDecision(label_card_issued, 'legible_label_found', details=details)


def explain(plan, placard_candidates, view):
    formats = sorted({card.candidate.entry.print_size_pt for card in plan.lines},reverse=True)
    received = Counter(event['kind'] for event in view.events)
    return {'large_print_choices':formats,'reader_response_counts':dict(received),
            'observed_labels':len(placard_candidates),'uses_more_than_one_format':len(formats)>1}
