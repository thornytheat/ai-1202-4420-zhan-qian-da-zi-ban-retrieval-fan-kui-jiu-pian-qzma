from dataclasses import replace
import unittest

from largelabel.fixtures import load_scenario, load_settings
from largelabel.tour_editions.contracts import TourEditionsEntry
from largelabel.reading_access.contracts import ReadingAccessDemand
from largelabel.label_intent.contracts import LabelIntentInquiry
from largelabel.label_intent.service import token_values
from largelabel.reading_feedback.contracts import ReadingFeedbackFeature
from largelabel.label_passages.contracts import LabelPassagesMatch
from largelabel.format_placement.contracts import FormatPlacementCandidate, FormatPlacementDecisionInput
from largelabel.format_placement.selection import plan


class TestDecision(unittest.TestCase):
    def setUp(self):
        self.settings = load_settings()
        scenario = load_scenario()
        rows = scenario['catalog']['changes'][:3]
        self.candidates = tuple(FormatPlacementCandidate(TourEditionsEntry.read(row), LabelPassagesMatch(row['identifier'],(),0.17,0.85),
                                          ReadingFeedbackFeature(value,'live',0,None))
                                for row, value in zip(rows, (89, 86, 91)))
        first = scenario['query']
        terms = token_values('大字展签')
        self.view = FormatPlacementDecisionInput(LabelIntentInquiry('大字展签', terms, (), (), (), (), {}), ReadingAccessDemand.read(first,'reader'),
                                  first['at'],first['limit'],first['subject'],first['request_id'],(),{})

    def decide(self, candidates=None, view=None):
        return plan(self.candidates if candidates is None else candidates, view or self.view, self.settings)

    def test_empty_candidates_have_typed_reason(self):
        self.assertEqual(self.decide(()).reasons, {'no_candidates':1})

    def test_online_business_outcome_from_measured_inputs(self):
        result = self.decide()
        self.assertEqual(result.status, 'legible_label_found')
        self.assertTrue(result.lines)
        supplied = {item.label_reference:item.entry.placements for item in self.candidates}
        self.assertTrue(all(0 < item.quantity <= supplied[item.candidate.label_reference] for item in result.lines))

    def test_optional_order_is_deterministic(self):
        result = self.decide()
        backwards = self.decide(tuple(reversed(self.candidates)))
        self.assertEqual(backwards, result)

    def test_display_budget_caps_recommendations(self):
        result = self.decide(view=replace(self.view,limit=1))
        self.assertLessEqual(len(result.lines),1)

    def test_domain_edge_changes_actual_recommendation(self):
        failed = replace(self.view,events=({'item_id':'','kind':'zero_results'},))
        first = self.decide(view=failed)
        self.assertEqual(first.lines[0].candidate.label_reference,self.candidates[2].label_reference)
        self.assertEqual(first.details['previous_zero_results'],1)

    def test_explanation_tracks_the_returned_items(self):
        result = self.decide()
        documents = result.describe()['items']
        observed = {item.label_reference:item.feature.value for item in self.candidates}
        for item in documents:
            self.assertEqual(item['signals']['value'], observed[item['identifier']])
            self.assertTrue(item['reason'])
