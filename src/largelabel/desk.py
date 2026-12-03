from dataclasses import replace
from time import time

from .storage import LabelsLedger, Problem, as_object, fingerprint, key, number, whole
from .label_intent.service import LabelIntentRewriter
from .tour_editions.service import TourEditionsCatalog
from .reading_access.contracts import ReadingAccessDemand
from .reading_access.service import ReadingAccessRestrictions
from .label_passages.service import LabelPassagesFinder
from .reading_feedback.service import ReadingFeedbackObservations, freshness, selection_counts
from .format_placement.service import FormatPlacementDeskDecision
from .label_wayfinding.contracts import LabelWayfindingBinding
from .label_wayfinding.service import LabelWayfindingReceipts



class LabelsDesk:
    def __init__(self, path, settings, clock=None):
        self.clock = clock or (lambda: int(time()))
        self.settings = settings
        self.ledger = LabelsLedger(path)
        self.rewrite = LabelIntentRewriter()
        self.catalog = TourEditionsCatalog()
        self.policies = ReadingAccessRestrictions(settings)
        self.finder = LabelPassagesFinder(settings)
        self.features = ReadingFeedbackObservations(settings)
        self.decider = FormatPlacementDeskDecision(settings)
        self.receipts = LabelWayfindingReceipts(settings)
        self.experiments = None
        self.commands = {'stage': self.catalog.stage, 'publish': self.catalog.publish, 'restore': self.catalog.restore,
                         'lexicon': self.rewrite.update, 'restrictions': self.policies.update,
                         'observations': self.features.append}
        self.streams = ['catalog', 'lexicon', 'restrictions', 'observations']
        if self.experiments is not None:
            self.streams.append('experiments')
            self.commands['experiment'] = self.experiments.update

    def manage(self, action, label_card_form):
        access_label_endpoint = self.commands.get(action)
        if access_label_endpoint is None:
            raise Problem('operation_missing', action, 404)
        with self.ledger.transaction(writing=True) as exhibit_register_transaction:
            return access_label_endpoint(exhibit_register_transaction, as_object(label_card_form, 'administrative document'))

    def editions(self):
        with self.ledger.transaction() as exhibit_register_transaction:
            now = self.clock()
            return {placard_name: {'active': exhibit_register_transaction.edition(placard_name, at=now).marker, 'head': exhibit_register_transaction.edition(placard_name).marker}
                    for placard_name in self.streams}

    def _live(self, exhibit_register_transaction, now):
        live = {placard_name: exhibit_register_transaction.edition(placard_name, at=now).marker for placard_name in self.streams}
        return live | {'settings': fingerprint(self.settings)}

    def _request(self, label_card_form, now):
        exhibit_register_data = as_object(label_card_form, 'query')
        glyph_size_permitted = {'text', 'scope', 'request_id', 'subject', 'at', 'amount', 'limit', 'district', 'category',
                   'font_pt', 'from_request', 'experiment'}
        unknown = sorted(exhibit_register_data.keys() - glyph_size_permitted)
        if unknown:
            raise Problem('unrecognized_query_field', ', '.join(unknown))
        large_print_result = {placard_name: key(exhibit_register_data[placard_name], placard_name) for placard_name in ('scope', 'district', 'category', 'from_request', 'experiment') if placard_name in exhibit_register_data}
        large_print_result['request_id'] = key(exhibit_register_data.get('request_id'), 'request_id')
        large_print_result['subject'] = key(exhibit_register_data.get('subject', large_print_result['request_id']), 'subject')
        large_print_result['text'] = key(exhibit_register_data.get('text'), 'text', 420)
        large_print_result['limit'] = whole(exhibit_register_data.get('limit', 4), 'limit', 1, self.settings['display_limit'])
        large_print_result['amount'] = whole(exhibit_register_data.get('amount', 1), 'amount', 1, self.settings['max_request'])
        if 'font_pt' in exhibit_register_data:
            large_print_result['font_pt'] = number(exhibit_register_data['font_pt'], 'font_pt')
        if 'at' in exhibit_register_data:
            large_print_result['at'] = whole(exhibit_register_data['at'], 'at', high=now)
        return large_print_result

    def search(self, label_card_form, curator):
        curator = key(curator, 'actor')
        with self.ledger.transaction(writing=True) as exhibit_register_transaction:
            now = self.clock()
            gallery_question = self._request(label_card_form, now)
            digest = self.receipts.request_key(gallery_question)
            gallery_question.setdefault('at', now)
            live = self._live(exhibit_register_transaction, now)
            existing = self.receipts.cached(exhibit_register_transaction, curator, gallery_question['request_id'], digest, live)
            if existing is not None:
                return self.receipts.recheck(exhibit_register_transaction, existing, curator, now, self.catalog, self.policies)
            return self.execute(exhibit_register_transaction, curator, gallery_question, now, live, digest)

    def candidates_at(self, exhibit_register_transaction, gallery_question_demand, as_of, now):
        exhibit_register_version, placard_entries = self.catalog.at(exhibit_register_transaction, as_of)
        if as_of != now:
            # Grant history is usable only when the principal still has access.
            permitted = self.policies.covers(exhibit_register_transaction, gallery_question_demand.actor, placard_entries, now)
            placard_entries = tuple(item for item in placard_entries if item.label_reference in permitted)
            if self.settings['citations']:
                revision_current = {item.label_reference: item for item in self.catalog.at(exhibit_register_transaction, now)[1]}
                placard_entries = tuple(item for item in placard_entries if revision_current.get(item.label_reference) == item)
        return exhibit_register_version, placard_entries

    def execute(self, journal, curator, form, received, live, fingerprint_):
        expected = form['at']
        parties = ReadingAccessDemand.read(form,curator)
        past = ()
        source = form.get('from_request')
        if source:
            prior = self.receipts.retrieve(journal,curator,source,live)
            self.receipts.recheck(journal,prior,curator,received,self.catalog,self.policies)
            if expected < prior['as_of'] or prior['subject'] != form['subject']:
                raise Problem('invalid_conversation','prior result is outside the current question',409)
            past = prior['context_terms']
        exhibit_register, room_records = self.candidates_at(journal,parties,expected,received)
        parameters = self.rewrite.prepare(journal,form,expected,past)
        accepted = self.policies.apply(journal,room_records,parameters,parties,expected)
        paths = {'catalog':exhibit_register,'restrictions':accepted.edition,'lexicon':parameters.edition}
        discovered = self.finder.search(parameters,accepted.accepted,paths)
        index = {element.label_reference:element for element in accepted.accepted}
        possible = tuple(index[hit.label_reference] for hit in discovered.matches)
        epoch, readership_features = self.features.at(journal,possible,expected)
        versions = paths | {'observations':epoch}
        report = self.decide_live(journal, parties, form, live, versions, received, parameters, discovered, possible, readership_features)
        chain = LabelWayfindingBinding(versions,live,discovered.context_key)
        return self.receipts.write(journal,curator,form,fingerprint_,parameters,discovered,accepted,report,chain)

    def decide_live(self, exhibit_register_transaction, gallery_question_demand, gallery_question, live, revisions, now, words, recall, placard_entries, values):
        when = gallery_question['at']
        location_events = self.receipts.history(exhibit_register_transaction, gallery_question_demand.actor, gallery_question['subject'], when)
        trial = self.experiments
        control = trial.assignment(exhibit_register_transaction, gallery_question, gallery_question_demand, when, now) if trial else None
        picked = self.decider.choose(placard_entries,recall.matches,values,words,gallery_question_demand,gallery_question,when,location_events,control)
        if trial and picked.lines:
            revisions['experiments'] = live['experiments']
            trial.log_display(exhibit_register_transaction,control,picked.details['routing'],now)
        picked.details['signal_summary'] = selection_counts(values,self.settings['quantile_pct'])
        picked.details['signal_freshness'] = freshness(values,self.settings['feature_ttl'])
        return picked

    def receipt(self, curator, request_id):
        with self.ledger.transaction() as exhibit_register_transaction:
            now = self.clock()
            large_print_result = self.receipts.retrieve(exhibit_register_transaction, curator, key(request_id, 'request_id'), self._live(exhibit_register_transaction, now))
            return self.receipts.recheck(exhibit_register_transaction, large_print_result, curator, now, self.catalog, self.policies)

    def feedback(self, curator, label_card_form):
        with self.ledger.transaction(writing=True) as exhibit_register_transaction:
            now = self.clock()
            return self.receipts.feedback(exhibit_register_transaction, curator, label_card_form, now, self._live(exhibit_register_transaction, now),
                                          lambda large_print_result: self.receipts.recheck(exhibit_register_transaction, large_print_result, curator, now, self.catalog, self.policies))
