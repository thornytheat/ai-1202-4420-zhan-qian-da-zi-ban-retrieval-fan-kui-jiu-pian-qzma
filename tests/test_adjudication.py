from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from largelabel.desk import LabelsDesk
from largelabel.fixtures import load_scenario, load_settings, stage_initial
from largelabel.storage import LabelsLedger, Problem
from largelabel.tour_editions.contracts import TourEditionsEntry
from largelabel.reading_access.contracts import ReadingAccessDemand
from largelabel.reading_feedback.contracts import ReadingFeedbackFeature
from largelabel.reading_feedback.service import ReadingFeedbackObservations
from largelabel.label_intent.contracts import LabelIntentInquiry
from largelabel.label_intent.service import token_values
from largelabel.label_passages.contracts import LabelPassagesMatch
from largelabel.format_placement.contracts import FormatPlacementCandidate, FormatPlacementDecisionInput
from largelabel.format_placement.selection import plan


def make_view(scenario, events=()):
    first = scenario['query']
    terms = token_values('大字展签')
    return FormatPlacementDecisionInput(LabelIntentInquiry('大字展签', terms, (), (), (), (), {}),
                                        ReadingAccessDemand.read(first, 'reader'), first['at'], first['limit'],
                                        first['subject'], first['request_id'], tuple(events), {})


class TestFeedbackAdjudication(unittest.TestCase):
    def setUp(self):
        self.settings = load_settings()
        scenario = load_scenario()
        self.at = scenario['query']['at']
        rows = scenario['catalog']['changes'][:3]
        self.candidates = tuple(FormatPlacementCandidate(TourEditionsEntry.read(row), LabelPassagesMatch(row['identifier'], (), 0.17, 0.85),
                                          ReadingFeedbackFeature(value, 'live', 10, None))
                                for row, value in zip(rows, (89, 86, 91)))
        self.view = make_view(scenario)

    def decide(self, candidates=None, view=None):
        return plan(self.candidates if candidates is None else candidates, view or self.view, self.settings)

    def identifiers(self, result):
        return [line.candidate.label_reference for line in result.lines]

    def test_single_accidental_tap_does_not_count_as_completion(self):
        # 高完成率的展签可能只是收到了一次误点
        target = self.candidates[1].label_reference
        events = ({'kind': 'located', 'item_id': target, 'happened': self.at},)
        result = self.decide(view=make_view(load_scenario(), events))
        self.assertEqual(self.identifiers(result), self.identifiers(self.decide()))
        sample = result.details['adjudication'][target]['feedback']
        self.assertEqual(sample['located'], 1)
        self.assertEqual(sample['trusted_located'], 0)

    def test_repeated_located_feedback_lifts_preference(self):
        target = self.candidates[1].label_reference
        events = tuple({'kind': 'located', 'item_id': target, 'happened': self.at - i}
                       for i in range(self.settings['measurement_tolerance']))
        result = self.decide(view=make_view(load_scenario(), events))
        self.assertEqual(result.details['adjudication'][target]['feedback']['trusted_located'],
                         self.settings['measurement_tolerance'])
        self.assertEqual(self.identifiers(result)[0], target)

    def test_fresh_unreadable_overrides_high_reading(self):
        # 灯光刚变时，无法辨读反馈先于终端发现反光
        top = self.candidates[2].label_reference
        events = ({'kind': 'unreadable', 'item_id': top, 'happened': self.at},)
        result = self.decide(view=make_view(load_scenario(), events))
        self.assertNotIn(top, self.identifiers(result))
        self.assertEqual(result.details['adjudication'][top]['verdict'], 'unreadable_overrides_reading')
        self.assertEqual(result.details['excluded_by_feedback'], [top])

    def test_stale_unreadable_does_not_override_newer_reading(self):
        top = self.candidates[2].label_reference
        events = ({'kind': 'unreadable', 'item_id': top, 'happened': self.at - 20},)
        result = self.decide(view=make_view(load_scenario(), events))
        self.assertEqual(self.identifiers(result)[0], top)
        self.assertEqual(result.details['adjudication'][top]['verdict'], 'recommendable')

    def test_decayed_unreadable_must_reach_one_fresh_report(self):
        top = self.candidates[2].label_reference
        stale_reading = ReadingFeedbackFeature(91, 'live', 400, None)
        aged = tuple(FormatPlacementCandidate(item.entry, item.match, stale_reading if item is self.candidates[2] else item.feature)
                     for item in self.candidates)
        moment = self.at - 3 * self.settings['half_life']
        single = ({'kind': 'unreadable', 'item_id': top, 'happened': moment},)
        result = self.decide(aged, make_view(load_scenario(), single))
        self.assertIn(top, self.identifiers(result))
        self.assertLess(result.details['adjudication'][top]['feedback']['decayed_unreadable'], 1)
        repeated = single * 8
        result = self.decide(aged, make_view(load_scenario(), repeated))
        self.assertNotIn(top, self.identifiers(result))

    def test_missing_measurement_discloses_basis_and_follows_fresh_feedback(self):
        # 缺测时的依据：目录兜底值与原因都要交代
        baseline = FormatPlacementCandidate(self.candidates[2].entry, self.candidates[2].match,
                                            ReadingFeedbackFeature(72, 'baseline', None, 'no_observation_as_of'))
        aged = (self.candidates[0], self.candidates[1], baseline)
        result = self.decide(aged)
        verdict = result.details['adjudication'][baseline.label_reference]
        self.assertEqual(verdict['basis'], 'baseline')
        self.assertEqual(verdict['missing_reading_reason'], 'no_observation_as_of')
        self.assertEqual(verdict['verdict'], 'recommendable')
        events = ({'kind': 'unreadable', 'item_id': baseline.label_reference, 'happened': self.at},)
        result = self.decide(aged, make_view(load_scenario(), events))
        self.assertEqual(result.details['adjudication'][baseline.label_reference]['verdict'], 'unreadable_overrides_reading')
        self.assertNotIn(baseline.label_reference, self.identifiers(result))

    def test_all_vetoed_candidates_report_the_reason(self):
        events = tuple({'kind': 'unreadable', 'item_id': item.label_reference, 'happened': self.at}
                       for item in self.candidates)
        result = self.decide(view=make_view(load_scenario(), events))
        self.assertEqual(result.lines, ())
        self.assertEqual(result.reasons, {'unreadable_overrides_reading': len(self.candidates)})


class TestObservationRetraction(unittest.TestCase):
    def setUp(self):
        self.root = TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.ledger = LabelsLedger(Path(self.root.name) / 'features.sqlite3')
        self.settings = load_settings()
        self.features = ReadingFeedbackObservations(self.settings)
        scenario = load_scenario()
        self.feature_input = scenario['observations']
        self.clock = scenario['query']['at']
        self.entries = tuple(TourEditionsEntry.read(row) for row in scenario['catalog']['changes'])

    def load(self, rows=None, retractions=None, generation=0, effective=1780000000):
        data = {'expected_generation': generation, 'effective_at': effective}
        if rows is not None:
            data['rows'] = rows
        if retractions is not None:
            data['retractions'] = retractions
        with self.ledger.transaction(writing=True) as tx:
            return self.features.append(tx, data)

    def resolve(self, time=None):
        with self.ledger.transaction() as tx:
            return self.features.at(tx, self.entries, self.clock if time is None else time)

    def retraction_of(self, row):
        return {field: row[field] for field in ('identifier', 'sampled', 'received', 'schema', 'origin')}

    def test_retraction_removes_only_the_named_reading(self):
        self.load(self.feature_input['rows'])
        result = self.load(retractions=[self.retraction_of(self.feature_input['rows'][0])], generation=1, effective=1780000300)
        self.assertEqual(result['stored'], len(self.feature_input['rows']) - 1)
        _, values = self.resolve()
        self.assertEqual(values[self.entries[0].label_reference].reason, 'no_observation_as_of')
        self.assertIsNone(values[self.entries[1].label_reference].reason)

    def test_unmatched_retraction_is_rejected(self):
        self.load(self.feature_input['rows'])
        ghost = self.retraction_of(self.feature_input['rows'][0]) | {'sampled': 1780000999}
        result = self.load(retractions=[ghost], generation=1, effective=1780000300)
        self.assertEqual([row['reason'] for row in result['rejected']], ['retraction_unmatched'])
        self.assertEqual(result['stored'], len(self.feature_input['rows']))

    def test_retraction_batch_retry_takes_effect_once(self):
        self.load(self.feature_input['rows'])
        document = {'retractions': [self.retraction_of(self.feature_input['rows'][0])]}
        first = self.load(generation=1, effective=1780000300, **document)
        retry = self.load(generation=2, effective=1780000300, **document)
        self.assertEqual(retry['edition']['generation'], first['edition']['generation'])
        self.assertEqual(retry['stored'], first['stored'])
        with self.ledger.transaction() as tx:
            self.assertEqual(tx.edition('observations').generation, 2)

    def test_monitoring_batch_retry_keeps_one_edition(self):
        first = self.load(self.feature_input['rows'])
        retry = self.load(self.feature_input['rows'], generation=1, effective=1780000000)
        self.assertEqual(retry['edition']['generation'], first['edition']['generation'])
        with self.ledger.transaction() as tx:
            self.assertEqual(tx.edition('observations').generation, 1)

    def test_preferred_observer_wins_ties(self):
        row = self.feature_input['rows'][0]
        other = dict(row, value=row['value'] + 5, origin='handheld')
        self.load([row, other])
        feature = self.resolve()[1][self.entries[0].label_reference]
        self.assertEqual(feature.value, row['value'])
        self.assertEqual(feature.observations, ((row['origin'], row['sampled']),))


class TestReceiptAdjudication(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.actor = 'reader'
        self.data = load_scenario()
        self.now = self.data['query']['at']
        self.desk = LabelsDesk(Path(folder.name) / 'receipt.sqlite3', load_settings(), lambda: self.now)
        stage_initial(self.desk, self.data)

    def request(self, **options):
        return self.desk.search(self.data['query'] | options, self.actor)

    def test_receipt_discloses_reading_source_feedback_sample_and_fallback_basis(self):
        receipt = self.request()
        line = receipt['legible_labels'][0]
        self.assertEqual(line['signals']['source'], 'live')
        self.assertEqual(line['signals']['observations'], [['registered', 1780000240]])
        verdict = receipt['details']['adjudication'][line['identifier']]
        self.assertEqual(verdict['basis'], 'live')
        self.assertIsNone(verdict['missing_reading_reason'])
        self.assertEqual(verdict['feedback'], {'located': 0, 'trusted_located': 0, 'unreadable': 0,
                                               'fresh_unreadable': 0, 'decayed_unreadable': 0})
        self.assertTrue(verdict['high_completion'])
        self.assertEqual(receipt['selection']['reading_positions'][line['identifier']], 1)

    def test_fresh_unreadable_feedback_removes_label_from_current_ranking(self):
        first = self.request()
        top = first['legible_labels'][0]['identifier']
        self.desk.feedback(self.actor, dict(request_id='first-look', action_id='glare-1', item_id=top, kind='unreadable'))
        followup = self.request(request_id='second-look')
        identifiers = [line['identifier'] for line in followup['legible_labels']]
        self.assertNotIn(top, identifiers)
        verdict = followup['details']['adjudication'][top]
        self.assertEqual(verdict['verdict'], 'unreadable_overrides_reading')
        self.assertEqual(verdict['feedback']['unreadable'], 1)
        self.assertEqual(followup['details']['excluded_by_feedback'], [top])

    def test_retracted_reading_ends_dependent_current_recommendation(self):
        first = self.request()
        row = next(row for row in self.data['observations']['rows'] if row['identifier'] == 'labels-north')
        retraction = {field: row[field] for field in ('identifier', 'sampled', 'received', 'schema', 'origin')}
        self.desk.manage('observations', {'expected_generation': 1, 'effective_at': self.now + 100,
                                          'retractions': [retraction]})
        self.now += 200
        with self.assertRaises(Problem) as error:
            self.desk.receipt(self.actor, 'first-look')
        self.assertEqual(error.exception.code, 'edition_changed')
        followup = self.request(request_id='second-look', at=self.now)
        north = next(line for line in followup['legible_labels'] if line['identifier'] == 'labels-north')
        self.assertEqual(north['signals']['source'], 'baseline')
        self.assertEqual(north['signals']['reason'], 'no_observation_as_of')
        verdict = followup['details']['adjudication']['labels-north']
        self.assertEqual(verdict['basis'], 'baseline')
        self.assertEqual(verdict['missing_reading_reason'], 'no_observation_as_of')

    def test_retried_monitoring_batch_keeps_issued_receipt_current(self):
        first = self.request()
        with self.assertRaises(Problem) as stale:
            self.desk.manage('observations', self.data['observations'])
        self.assertEqual(stale.exception.code, 'stale_generation')
        retry = self.desk.manage('observations', self.data['observations'] | {'expected_generation': 1})
        self.assertEqual(retry['edition']['generation'], 1)
        self.assertEqual(self.desk.receipt(self.actor, 'first-look'), first)

    def test_late_monitoring_record_cannot_rewrite_issued_ranking(self):
        first = self.request()
        late = {'identifier': 'labels-central', 'field': 'read_rate', 'sampled': self.now - 30,
                'received': self.now + 30, 'schema': 2, 'unit': 'pct', 'value': 99.0, 'origin': 'registered'}
        self.now += 100
        self.desk.manage('observations', {'expected_generation': 1, 'effective_at': self.now, 'rows': [late]})
        with self.assertRaises(Problem) as error:
            self.desk.receipt(self.actor, 'first-look')
        self.assertEqual(error.exception.code, 'edition_changed')
        replay = self.request(request_id='replay')
        self.assertEqual([line['identifier'] for line in replay['legible_labels']],
                         [line['identifier'] for line in first['legible_labels']])
