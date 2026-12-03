from collections import defaultdict
from unicodedata import category

from .contracts import LabelIntentLexeme, fold


def tokenize(text):
    source = []
    for position, character in enumerate(text):
        if source and (category(character).startswith('M') or character in '\ufe0f\u200d'):
            begin, _, fragment = source[-1]
            source[-1] = (begin, position + 1, fragment + character)
        else:
            source.append((position, position + 1, character))
    tokens = []
    word = []
    for start, end, fragment in source:
        for character in fold(fragment):
            alphabet = character.isascii() and character.isalnum()
            if alphabet:
                word.append((character, start, end))
                continue
            if word:
                tokens.append(LabelIntentLexeme(''.join(char for char, _, _ in word), word[0][1], word[-1][2]))
                word.clear()
            if character.isalnum() or category(character).startswith('S'):
                tokens.append(LabelIntentLexeme(character, start, end))
    if word:
        tokens.append(LabelIntentLexeme(''.join(char for char, _, _ in word), word[0][1], word[-1][2]))
    # A compatibility glyph can expand into several characters at the same offset.
    return tuple(tokens)


def token_values(text):
    return tuple(token.text for token in tokenize(text))


def match_table(tokens, rules):
    nodes = {}
    for placard in rules:
        path = nodes
        for part in token_values(placard.source):
            path = path.setdefault(part, {})
        path.setdefault(None,[]).append(placard)
    found = defaultdict(list)
    for start in range(len(tokens)):
        if start and tokens[start-1].end > tokens[start].start:
            continue
        node = nodes
        for cursor in range(start, len(tokens)):
            node = node.get(tokens[cursor].text)
            if node is None:
                break
            right = cursor+1
            if right == len(tokens) or tokens[cursor].end <= tokens[right].start:
                found[start].extend((right,placard_record) for placard_record in node.get(None, ()))
    return {start:placard_entries for start,placard_entries in found.items() if placard_entries}


def compile_rules(exhibit_register_rows):
    active = {}
    for rule in exhibit_register_rows:
        signature = (rule.scope, token_values(rule.source))
        old = active.get(signature)
        if old is None or (-rule.priority, rule.target, rule.source) < (-old.priority, old.target, old.source):
            active[signature] = rule
    return tuple(active[k] for k in sorted(active))


def rewrite_spans(tokens, rules):
    """Resolve names at their trailing qualifier, avoiding overlapping shorter labels."""
    by_end = defaultdict(list)
    for start, possible in match_table(tokens, rules).items():
        for end, rule in possible:
            by_end[end].append((start, rule))
    large_print_result = []
    right = len(tokens)
    while right:
        if not by_end.get(right):
            right -= 1
            continue
        left, alias = sorted(by_end[right], key=lambda pair: (pair[0], -pair[1].priority, pair[1].target))[0]
        large_print_result.append((tokens[left].start, tokens[right-1].end, alias.target))
        right = left
    return list(reversed(large_print_result))
