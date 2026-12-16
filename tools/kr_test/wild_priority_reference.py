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
    # an uncaught species weighs 2, a caught one 1 (user decision 2026-12-16); one group alone -> all even
    uncaught = len(species - set(caught))
    return {sp: Fraction(1 if sp in caught else 2, len(species) + uncaught) for sp in species}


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
                             {1: Fraction(1, 7), 2: Fraction(2, 7),
                              3: Fraction(2, 7), 4: Fraction(2, 7)})

        def test_few_caught(self):
            # two caught, three uncaught (user report 12-16, Yellow Route 1): uncaught 1/4 each > caught 1/8 each
            self.assertEqual(probabilities([1, 2, 3, 4, 5], {1, 2}),
                             {1: Fraction(1, 8), 2: Fraction(1, 8), 3: Fraction(1, 4),
                              4: Fraction(1, 4), 5: Fraction(1, 4)})

        def test_sum_and_group_shares(self):
            for mask in range(1 << 7):
                caught = {n for n in range(7) if mask & (1 << n)}
                rates = probabilities(range(7), caught)
                self.assertEqual(sum(rates.values()), 1)
                if 0 < len(caught) < 7:
                    self.assertEqual(sum(rates[n] for n in caught), Fraction(len(caught), 14 - len(caught)))

    unittest.main()
