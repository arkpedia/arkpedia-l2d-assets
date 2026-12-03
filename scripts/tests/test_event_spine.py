import unittest

from event_spine import spine_start


class TestEventSpineStart(unittest.TestCase):
    def test_waits_until_ancestor_activates(self):
        nodes = [{'parent': None, 'active': False}, {'parent': 0, 'active': True}]
        curves = [{'node': 0, 'property': 'active', 'keys': [
            [0, False, None, None], [15.633333206176758, True, None, None],
            [25.516666412353516, False, None, None],
        ]}]
        self.assertEqual(spine_start(nodes, curves, 1, 17.85), 15.633333206176758)

    def test_first_activation_comes_from_runtime_curve_at_zero(self):
        nodes = [{'parent': None, 'active': False}]
        curves = [{'node': 0, 'property': 'active', 'keys': [
            [0, True, None, None], [10, False, None, None],
        ]}]
        self.assertEqual(spine_start(nodes, curves, 0, 17.85), 0)

    def test_reactivation_fails_before_sealing(self):
        nodes = [{'parent': None, 'active': True}]
        curves = [{'node': 0, 'property': 'active', 'keys': [
            [0, True, None, None], [5, False, None, None], [10, True, None, None],
        ]}]
        with self.assertRaisesRegex(ValueError, 'one native activation'):
            spine_start(nodes, curves, 0, 17.85)
