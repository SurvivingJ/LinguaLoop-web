"""PracticeSessionService._interleave_extras: the pure helper that spreads extra items
(acquisition / review extras) through a session's normal items evenly."""

from services.practice_session_service import PracticeSessionService


class TestInterleaveExtras:

    def test_extras_are_spread_not_clumped_at_end(self):
        normal = [{'id': f'n{i}'} for i in range(8)]
        extras = [{'id': 'e0'}, {'id': 'e1'}]
        out = PracticeSessionService._interleave_extras(normal, extras)
        ids = [x['id'] for x in out]
        assert len(out) == 10
        # First item is a normal item (extras land AFTER a normal item).
        assert ids[0] == 'n0'
        # Extras are not both jammed at the tail.
        assert ids[-1] != 'e0'
        pos_e0, pos_e1 = ids.index('e0'), ids.index('e1')
        assert pos_e0 < pos_e1
        assert pos_e1 - pos_e0 >= 3  # genuinely spaced apart

    def test_no_extras_returns_copy_of_normal(self):
        normal = [{'id': 'a'}, {'id': 'b'}]
        out = PracticeSessionService._interleave_extras(normal, [])
        assert out == normal
        assert out is not normal

    def test_no_normal_returns_copy_of_extras(self):
        extras = [{'id': 'e'}]
        out = PracticeSessionService._interleave_extras([], extras)
        assert out == extras
        assert out is not extras

    def test_preserves_internal_order_of_both_lists(self):
        normal = [{'id': f'n{i}'} for i in range(3)]
        extras = [{'id': f'e{i}'} for i in range(3)]
        out = PracticeSessionService._interleave_extras(normal, extras)
        ids = [x['id'] for x in out]
        assert [i for i in ids if i.startswith('n')] == ['n0', 'n1', 'n2']
        assert [i for i in ids if i.startswith('e')] == ['e0', 'e1', 'e2']
