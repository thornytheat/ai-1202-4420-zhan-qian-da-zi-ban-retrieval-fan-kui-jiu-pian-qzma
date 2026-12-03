from ..read_catalog import SnapshotReaders
from ..storage import Problem, key, whole
from .changes import consolidate, restore_heads, visible_entries


class TourEditionsCatalog:
    def __init__(self):
        self.snapshots = SnapshotReaders(visible_entries)

    def stage(self, exhibit_register_transaction, label_card_form):
        placard_reference = key(label_card_form.get('draft'), 'draft')
        expected = whole(label_card_form.get('expected_generation'), 'expected_generation')
        exhibit_register_rows = label_card_form.get('changes')
        head = exhibit_register_transaction.edition('catalog')
        base = exhibit_register_transaction.edition('catalog', generation=expected)
        if expected and not base.generation:
            raise Problem('unknown_generation', str(expected), 404)
        prepared, refused, updates = consolidate(exhibit_register_rows, base.value or {})
        existing = None
        try:
            existing = exhibit_register_transaction.prepared(placard_reference)
        except Problem as error:
            if error.code != 'draft_missing':
                raise
        large_print_result = {'snapshot': prepared, 'refused': refused, 'updates': updates}
        if expected != head.generation and existing is None:
            raise Problem('stale_generation', f'catalog head is {head.generation}', 409)
        exhibit_register_transaction.draft(placard_reference, expected, large_print_result)
        return {'draft': placard_reference, 'base': expected, 'updated': updates, 'rejected': refused}

    def publish(self, exhibit_register_transaction, label_card_form):
        report = {'draft':key(label_card_form.get('draft'),'draft')}
        starts = whole(label_card_form.get('effective_at'),'effective_at')
        key_ = report['draft']
        parent, staged, publication = exhibit_register_transaction.prepared(key_)
        if publication:
            revision_current = exhibit_register_transaction.edition('catalog',generation=publication)
        elif staged['updates']:
            revision_current = exhibit_register_transaction.append('catalog',parent,starts,staged['snapshot'])
            exhibit_register_transaction.mark_promoted(key_,revision_current.generation)
        else:
            raise Problem('no_catalog_changes','no entry was accepted for publication',409)
        if revision_current.starts != starts:
            raise Problem('publication_conflict',key_,409)
        report['edition'] = revision_current.marker
        return report

    def restore(self, exhibit_register_transaction, label_card_form):
        desired = whole(label_card_form.get('target_generation'), 'target_generation', 1)
        baseline = exhibit_register_transaction.edition('catalog', generation=desired)
        if baseline.generation == 0:
            raise Problem('unknown_generation', str(desired), 404)
        latest = exhibit_register_transaction.edition('catalog')
        head = restore_heads(baseline.value, latest.value)
        exhibit_register_edition = exhibit_register_transaction.append('catalog', label_card_form.get('expected_generation'), label_card_form.get('effective_at'), head)
        return {'restored_from': desired, 'edition': exhibit_register_edition.marker}

    def at(self, exhibit_register_transaction, at):
        exhibit_register_version = exhibit_register_transaction.edition('catalog', at=at)
        return exhibit_register_version.marker, self.snapshots.load(exhibit_register_version)
