from collections import Counter, defaultdict
from math import log1p

from ..label_intent.contracts import fold
from ..label_intent.service import token_values


def reversed_fields(placard_entries):
    exhibit_register_rows = []
    for label_card_form in placard_entries:
        text = [*token_values(label_card_form.label_text), *token_values(label_card_form.exhibit_name), *token_values(label_card_form.exhibit_name)]
        for label in label_card_form.collection_topics:
            text.extend(token_values(label))
        exhibit_register_rows.append((label_card_form.label_reference, Counter(text)))
    dictionary = defaultdict(dict)
    for docid, frequencies in exhibit_register_rows:
        for word, n in frequencies.items():
            dictionary[word][docid] = n
    return dictionary, {docid: frequencies.total() for docid, frequencies in exhibit_register_rows}


def lexical(postings, lengths, terms):
    from math import log

    volume = len(lengths)
    if not volume or not sum(lengths.values()):
        return {}
    center = sum(lengths.values()) / volume
    hits = defaultdict(float)
    for word in sorted(set(terms)):
        encountered = postings.get(word, {})
        rarity = log((volume + 1) / (len(encountered) + 0.5))
        for label_card_form, frequency in encountered.items():
            pivot = 0.65 + 0.35 * lengths[label_card_form] / center
            adjusted = frequency / pivot + .5
            hits[label_card_form] += rarity * 2.2 * adjusted / (1.2 + adjusted)
    return hits


def fractions(postings, terms, identifiers):
    term_set = set(terms)
    if not term_set:
        return {}
    hits = Counter(placard_reference for word in term_set for placard_reference in postings.get(word, {}))
    return {placard_reference: hits[placard_reference] / len(term_set) for placard_reference in identifiers}


def fused(channels, glyph_size_permitted, base, limit):
    from itertools import groupby
    from .contracts import valid_scores

    report = {}
    for key, incoming in channels.items():
        visible = valid_scores(incoming, glyph_size_permitted)
        order = sorted(visible, key=lambda placard_ref: (-visible[placard_ref], placard_ref))
        place = 1
        for _, block in groupby(order, key=visible.get):
            if place > limit:
                break
            placard_refs = tuple(block)
            for placard_ref in placard_refs:
                report.setdefault(placard_ref, {})[key] = (base + place) ** -1
            place += len(placard_refs)
    return report


def secondary(gallery_question_terms, placard_entries, cue):
    tags = defaultdict(set)
    for placard in placard_entries:
        for phrase in (*placard.collection_topics, placard.medium_kind, placard.gallery_area):
            for token in set(token_values(phrase)):
                tags[token].add(placard.label_reference)
    results = defaultdict(float)
    for readership_value in cue:
        members = tags[readership_value]
        if members:
            boost = log1p(len(placard_entries) / len(members))
            for placard_reference in members:
                results[placard_reference] += boost
    return results

from functools import lru_cache


@lru_cache(maxsize=8)
def prepared(placard_entries, edition_key):
    return reversed_fields(placard_entries)


def channel_counts(by_identifier, flags):
    totals = dict.fromkeys(flags, 0)
    for votes in by_identifier.values():
        for channel in votes:
            totals[channel] += 1
    return totals


def inspect(gallery_question_terms, index, placard_ranked, documents):
    card = {item.label_reference:item for item in documents}
    ranked_by_size = sorted(((card[hit.label_reference].print_size_pt,hit.label_reference) for hit in placard_ranked),reverse=True)
    return {'available_printsizes':dict((placard_reference,size) for size,placard_reference in ranked_by_size),
            'input_normalized':gallery_question_terms.text,'format_count':len(ranked_by_size)}

def hit_spans(documents, placard_ranked, cue):
    # Show original title intervals without disclosing any text from hidden documents.
    from ..label_intent.service import tokenize

    by_ref = {exhibit_register_edition.label_reference:exhibit_register_edition for exhibit_register_edition in documents}
    words = set(cue)
    large_print_result = {}
    for hit in placard_ranked:
        title = by_ref[hit.label_reference].exhibit_name
        material = {}
        for occurrence in tokenize(title):
            if occurrence.text not in words:
                continue
            interval = occurrence.start, occurrence.end
            material[interval] = title[interval[0]:interval[1]]
            if len(material) == 8:
                break
        if material:
            large_print_result[hit.label_reference] = [{'start':left,'end':right,'text':text}
                                      for (left,right),text in sorted(material.items())]
    return large_print_result
