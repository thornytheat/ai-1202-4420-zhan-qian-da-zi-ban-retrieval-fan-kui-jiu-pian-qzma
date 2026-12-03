from ..storage import fingerprint
from .contracts import LabelPassagesMatch, LabelPassagesRetrieval
from .matching import channel_counts, fractions, fused, hit_spans, inspect, lexical, prepared, secondary


class LabelPassagesFinder:
    def __init__(self, settings):
        self.settings = settings

    def search(self, gallery_question_terms, placard_entries, versions):
        # The key describes the filtered index, not any hidden documents or other requests.
        cue = tuple(dict.fromkeys((*gallery_question_terms.terms, *gallery_question_terms.context_terms)))
        support = [placard.label_reference for placard in placard_entries]
        context = fingerprint({'query': cue, 'index_inputs': versions, 'eligible': sorted(support)})
        if not placard_entries:
            return LabelPassagesRetrieval((), context, {}, 'all_candidates_filtered')
        postings, lengths = prepared(tuple(placard_entries), fingerprint(versions))
        phrase = lexical(postings, lengths, cue)
        extra = secondary(gallery_question_terms, placard_entries, cue)
        head = self.settings['per_channel']
        channels = {'terms': phrase, 'dispatch_tags': extra}
        if gallery_question_terms.context_terms and not set(gallery_question_terms.context_terms) <= set(gallery_question_terms.terms):
            channels['prior_turn'] = lexical(postings, lengths, gallery_question_terms.context_terms)
        return self.combine(channels, set(support), (postings,lengths), cue, context, head, gallery_question_terms, placard_entries)

    def combine(self, channels, glyph_size_permitted, index, cue, context, head, gallery_question_terms, placard_entries):
        exhibit_register_rows = fused(channels, glyph_size_permitted, self.settings['rrf_floor'], head)
        portion = fractions(index[0], cue, exhibit_register_rows)
        picks = []
        for placard_reference, values in exhibit_register_rows.items():
            relevance = sum(values[channel] * self.settings['weights'].get(channel, 1.0) for channel in values)
            picks.append(LabelPassagesMatch(placard_reference, tuple(sorted(values.items())), relevance, portion.get(placard_reference, 0.0)))
        picks.sort(key=lambda item: (-item.relevance, -item.coverage, item.label_reference))
        label_card_issued = tuple(picks[:self.settings['candidate_limit']])
        counts = channel_counts(exhibit_register_rows, channels)
        return LabelPassagesRetrieval(label_card_issued, context, counts, None if label_card_issued else 'no_relevant_terms',
                         inspect(gallery_question_terms,index,label_card_issued,placard_entries) | {'title_matches':hit_spans(placard_entries,label_card_issued,cue)})
