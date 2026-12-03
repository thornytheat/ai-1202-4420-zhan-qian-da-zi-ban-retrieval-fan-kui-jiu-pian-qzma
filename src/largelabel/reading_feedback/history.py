from collections import Counter, defaultdict
from dataclasses import asdict

from ..storage import Problem, many
from .contracts import CURRENT, LEGACY, ReadingFeedbackFeature, ReadingFeedbackObservation, retraction_key


def reconcile(existing, supplied, retractions=()):
    from ..storage import fingerprint

    applied = {ReadingFeedbackObservation(**exhibit_register_row).unique_key: exhibit_register_row for exhibit_register_row in existing}
    fingerprints = defaultdict(dict)
    payloads = {}
    problems = []
    rows = many([] if supplied is None else supplied, 'rows')
    for line_no, source in enumerate(rows, 1):
        try:
            readership_datum = ReadingFeedbackObservation.read(source)
        except Problem as error:
            problems.append({'row':line_no,'reason':error.code})
        else:
            item = asdict(readership_datum)
            checksum = fingerprint(item)
            placard_ref = readership_datum.unique_key
            fingerprints[placard_ref][line_no] = checksum
            payloads[(placard_ref, checksum)] = item
    for placard_ref, lines in fingerprints.items():
        hashes = set(lines.values())
        if placard_ref in applied:
            hashes.add(fingerprint(applied[placard_ref]))
        if len(hashes) == 1:
            applied[placard_ref] = payloads[(placard_ref, next(iter(hashes)))]
        else:
            problems.extend({'row':line_no,'reason':'conflicting_observation'} for line_no in lines)
    for line_no, source in enumerate(many([] if retractions is None else retractions, 'retractions'), len(rows) + 1):
        try:
            identity = retraction_key(source)
        except Problem as error:
            problems.append({'row':line_no,'reason':error.code})
            continue
        if identity not in applied:
            problems.append({'row':line_no,'reason':'retraction_unmatched'})
        else:
            del applied[identity]
    return [applied[identity] for identity in sorted(applied)], sorted(problems, key=lambda issue: issue['row'])


def normalized(exhibit_register_row, settings):
    if exhibit_register_row.schema == 2 and exhibit_register_row.unit == CURRENT:
        readership_value = exhibit_register_row.value
    elif exhibit_register_row.schema == 1 and exhibit_register_row.unit == LEGACY:
        readership_value = exhibit_register_row.value * settings['legacy_factor']
    else:
        return None
    if not 0 <= readership_value <= settings['signal_max']:
        return None
    return round(readership_value, 8)


def select(exhibit_register_history, at, readership_baseline, settings):
    eligible = [exhibit_register_row for exhibit_register_row in exhibit_register_history if exhibit_register_row.sampled <= at and exhibit_register_row.received <= at]
    if not eligible:
        return ReadingFeedbackFeature(readership_baseline, 'baseline', None, 'no_observation_as_of')
    revision_current = [exhibit_register_row for exhibit_register_row in eligible if at - exhibit_register_row.sampled < settings['feature_ttl']]
    if not revision_current:
        return ReadingFeedbackFeature(readership_baseline, 'baseline', None, 'expired_observation')
    converted = [(exhibit_register_row, normalized(exhibit_register_row, settings)) for exhibit_register_row in revision_current]
    usable = [(exhibit_register_row, readership_value) for exhibit_register_row, readership_value in converted if readership_value is not None]
    if not usable:
        return ReadingFeedbackFeature(readership_baseline, 'baseline', None, 'incompatible_schema')
    return live_feature(usable, at, settings)


def live_feature(usable, at, settings):
    preferred = settings.get('preferred_observer')
    exhibit_register_row, amount = max(usable, key=lambda pair: (pair[0].sampled, pair[0].origin == preferred,
                                                                 pair[0].schema, pair[0].received, pair[0].origin))
    return ReadingFeedbackFeature(amount, 'live' if exhibit_register_row.schema == 2 else 'converted', at - exhibit_register_row.sampled, None,
                   ((exhibit_register_row.origin, exhibit_register_row.sampled),))


def partition_observations(exhibit_register_version, requested):
    """Bridge one edition to the current possible items and drop all unrelated histories."""
    placard_candidates = {placard.label_reference: [] for placard in requested}
    for snapshot in exhibit_register_version.value or ():
        placard_ref = snapshot['label_reference']
        if placard_ref in placard_candidates:
            placard_candidates[placard_ref].append(ReadingFeedbackObservation(**snapshot))
    return placard_candidates


def selection_counts(readership_signals, high_mark=95):
    active = {key: readership_feature for key, readership_feature in readership_signals.items() if readership_feature.reason is None}
    unavailable = [key for key in sorted(readership_signals) if key not in active]
    report = {'format_review_pending': unavailable}
    report['reading_completion_pct'] = {placard_ref: item.value for placard_ref, item in sorted(active.items())}
    trace = {item_id:reading.value for item_id,reading in active.items() if reading.value>=high_mark}
    report['high_legibility_readback'] = trace
    backlog = {item_id:reading.reason for item_id,reading in readership_signals.items() if reading.reason}
    report['awaiting_editor_review'] = backlog
    lapse = min((exhibit_register_row.age for exhibit_register_row in active.values() if exhibit_register_row.age is not None),default=None)
    report['last_feedback_seconds_ago'] = lapse
    return report


def freshness(readership_signals, horizon):
    updated = []
    near_expiry = []
    unsampled = []
    for reference, measurement in sorted(readership_signals.items()):
        if measurement.age is None:
            unsampled.append(reference)
            continue
        if measurement.age * 2 >= horizon:
            near_expiry.append(reference)
        else:
            updated.append(reference)
    return {'within_half_ttl': updated, 'older_readings': near_expiry, 'baseline_only': unsampled}
