"""Exact reference probabilities for the caught/uncaught wild encounter rule.

Slots may repeat a species at different levels. A species, not a slot, is
the unit of probability. The caller resolves time-dependent fishing slots
and availability conditions before passing them here.
"""
from fractions import Fraction


def probabilities(slots, caught):
    species = set(slots)
    if not species:
        return {}
    caught_species = species & set(caught)
    uncaught_species = species - caught_species
    if not caught_species or not uncaught_species:
        return {sp: Fraction(1, len(species)) for sp in species}
    return {sp: Fraction(1, 2 * len(caught_species if sp in caught_species else uncaught_species))
            for sp in species}


if __name__ == "__main__":
    import unittest

    class RuleTest(unittest.TestCase):
        def test_empty(self):
            self.assertEqual(probabilities([], set()), {})

        def test_one_group(self):
            for caught in (set(), {1, 2, 3}):
                self.assertEqual(probabilities([1, 1, 2, 3], caught),
                                 {1: Fraction(1, 3), 2: Fraction(1, 3), 3: Fraction(1, 3)})

        def test_mixed_and_duplicate_slots(self):
            self.assertEqual(probabilities([1, 1, 2, 3, 4], {1}),
                             {1: Fraction(1, 2), 2: Fraction(1, 6),
                              3: Fraction(1, 6), 4: Fraction(1, 6)})

        def test_sum_and_group_shares(self):
            for mask in range(1 << 7):
                caught = {n for n in range(7) if mask & (1 << n)}
                rates = probabilities(range(7), caught)
                self.assertEqual(sum(rates.values()), 1)
                if 0 < len(caught) < 7:
                    self.assertEqual(sum(rates[n] for n in caught), Fraction(1, 2))

    unittest.main()
