from .history import freshness, partition_observations, reconcile, select, selection_counts


class ReadingFeedbackObservations:
    def __init__(self, settings):
        self.settings = settings

    def append(self, exhibit_register_transaction, label_card_form):
        latest = exhibit_register_transaction.edition('observations')
        exhibit_register_rows, label_card_rejects = reconcile(latest.value or (), label_card_form.get('rows'), label_card_form.get('retractions'))
        actual = exhibit_register_transaction.append('observations', label_card_form.get('expected_generation'), label_card_form.get('effective_at'), exhibit_register_rows)
        return {'edition': actual.marker, 'stored': len(exhibit_register_rows), 'rejected': label_card_rejects}

    def at(self, exhibit_register_transaction, placard_entries, as_of):
        active = exhibit_register_transaction.edition('observations',at=as_of)
        partition = partition_observations(active,placard_entries)
        reading = {placard_record.label_reference:select(partition.get(placard_record.label_reference,()),as_of,placard_record.baseline_readability,self.settings)
                   for placard_record in placard_entries}
        return active.marker, reading
