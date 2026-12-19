"""A filmstrip draft must not reuse a photo through another keeper or saved copy choice."""
import tempfile
import unittest
import uuid

from test_organizer import fixture
from organizer_likely_sets import load_page


class FilmstripGuardTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        _, bulk, self.org, self.ids = fixture(root.name)
        self.addCleanup(self.org.finish_shoots.close)
        self.job = bulk.current['id']
        self.placement = dict(key=(self.org.scope, 'owner', 'instance'), owner='owner',
                              library_id='store', instance='instance', digests_by_id={'target': 'a'*64},
                              set_ids_by_sha={}, held_hashes=set())
        self.org.library_placement = self.placement
        self.org.refresh_library_placement = lambda *args, **kwargs: None

    def keep_same_copy(self, *ids):
        state = self.org.state()
        state['duplicate_choices'] = {
            i: dict(action='keep', source_sha=i, target='target', target_sha='a'*64,
                    library_id='store', library_instance='instance') for i in ids}
        with self.org.db() as db:
            self.org.put_state(db, state)

    def page(self):
        page = load_page(self.org, dict(job=self.job, breadth='filmstrip', filmstrip_post='post:2'))
        self.assertEqual(page['post'], 'post:2')
        return page

    def assert_blocked(self, page, *runs):
        state, groups = self.org.state(), self.org.sets()
        with self.assertRaises(ValueError):
            self.org.mutate('save_filmstrip', dict(
                job=self.job, scope=self.org.scope, revision=state['revision'], request_id=uuid.uuid4().hex,
                post=page['post'], session=page['session'], drafts=[dict(ids=ids) for ids in runs]))
        self.assertEqual(self.org.state(), state)
        self.assertEqual(self.org.sets(), groups)

    def test_two_drafts_cannot_resolve_to_one_library_photo(self):
        self.keep_same_copy(self.ids[6], self.ids[8])
        self.assert_blocked(self.page(), self.ids[6:8], self.ids[8:10])

    def test_an_earlier_draft_reserves_its_chosen_library_copy(self):
        self.org.mutate('save', dict(job=self.job, scope=self.org.scope, revision=0, request_id=uuid.uuid4().hex,
                                     ids=self.ids[2:4], name='Earlier draft'))
        self.keep_same_copy(self.ids[2], self.ids[6])
        self.assert_blocked(self.page(), self.ids[6:8])

    def test_basket_change_after_preview_reserves_the_same_copy(self):
        self.keep_same_copy(self.ids[6], self.ids[12])
        page = self.page()
        self.org.mutate('draft', dict(job=self.job, ids=[self.ids[12]]))
        self.assert_blocked(page, self.ids[6:8])

    def test_new_basket_gap_breaks_an_edited_run(self):
        page = self.page()
        self.org.mutate('draft', dict(job=self.job, ids=[self.ids[8]]))
        self.assert_blocked(page, [self.ids[7], self.ids[9]])

    def test_retired_digest_held_or_assigned_after_preview(self):
        former = 'b'*64
        self.org.catalog[self.ids[6]]['retired_hashes'] = [former]
        page = self.page()
        self.placement['held_hashes'] = {former}
        self.assert_blocked(page, self.ids[6:8])
        self.placement['held_hashes'] = set()
        self.placement['set_ids_by_sha'] = {former: {'existing'}}
        self.assert_blocked(page, self.ids[6:8])
