"""Regression tests added during the 2026-11 course audit.

They document (1) the reduction example of the course (H17: 84 -> 7 markings),
and (2) counterexamples and the strict H17 applicability conditions.
"""
import unittest

from petriNet import PetriNet
from reachabilityAnalysis import (ReachabilityAnalyzer, analyze_liveness_and_reversibility,
                                  transfer_report)
import reduction as R


def properties(net):
    result = ReachabilityAnalyzer(net).compute()
    props = analyze_liveness_and_reversibility(result)
    return len(result.markings), props.is_live, props.is_reversible


def h17_net():
    net = PetriNet()
    places = {name: net.add_place(name=name, tokens=m0) for name, m0 in
              [("p1", 6), ("p2", 0), ("p3", 0), ("p4", 0), ("q", 0), ("r", 1)]}
    transitions = {name: net.add_transition(name=name) for name in
                   ["a", "b", "c", "c'", "d", "tau"]}
    node = {**places, **transitions}
    for source, target in [
        ("p1", "a"), ("a", "p2"), ("p2", "b"), ("b", "p3"), ("b", "q"),
        ("p3", "c"), ("q", "c"), ("r", "c"), ("c", "p4"), ("c", "r"),
        ("p3", "c'"), ("q", "c'"), ("r", "c'"), ("c'", "p4"), ("c'", "r"),
        ("p4", "d"), ("d", "p1"), ("p1", "tau"), ("tau", "p1"),
    ]:
        net.add_arc(node[source], node[target])
    return net


class CourseReductionExample(unittest.TestCase):
    def test_h17_chain_84_to_7(self):
        net = h17_net()
        self.assertEqual(properties(net), (84, True, True))
        expected = [("ra2", 28), ("rb1", 28), ("rb2", 28), ("rc1", 28), ("ra1", 7), ("rc2", 7)]
        for rule, markings in expected:
            candidates = getattr(R, f"find_{rule}_candidates")(net)
            self.assertTrue(candidates, rule)
            getattr(R, f"apply_{rule}")(net, candidates[0])
            self.assertEqual(properties(net), (markings, True, True), rule)
        self.assertEqual(len(net.places), 2)
        self.assertEqual(len(net.transitions), 2)
        self.assertEqual(sorted(p.initial_tokens for p in net.places.values()), [0, 6])


class ReductionPropertyFlags(unittest.TestCase):
    def test_generalized_rc2_is_rejected(self):
        net = PetriNet()
        p1 = net.add_place(tokens=1)
        p2 = net.add_place(tokens=0)
        t1 = net.add_transition()
        t2 = net.add_transition()
        for place in (p1,):
            net.add_arc(place, t1); net.add_arc(t1, place)
        for place in (p1, p2):
            net.add_arc(place, t2); net.add_arc(t2, place)
        self.assertNotIn(t2, [c.transition_id for c in R.find_rc2_candidates(net)])
        self.assertFalse(properties(net)[1])          # t2 is dead: not live

    def test_classical_rc2_preserves_liveness(self):
        net = PetriNet()
        p = net.add_place(tokens=1)
        q = net.add_place()
        loop = net.add_transition()
        a = net.add_transition()
        b = net.add_transition()
        net.add_arc(p, loop); net.add_arc(loop, p)
        net.add_arc(p, a); net.add_arc(a, q); net.add_arc(q, b); net.add_arc(b, p)
        candidate = next(c for c in R.find_rc2_candidates(net) if c.transition_id == loop)
        self.assertTrue(candidate.preserves_liveness)

    def test_ra2_with_initial_tokens_is_rejected(self):
        net = PetriNet()
        s = net.add_place(tokens=0)
        p = net.add_place(tokens=1)
        q = net.add_place(tokens=0)
        t1 = net.add_transition()
        t2 = net.add_transition()
        net.add_arc(s, t1); net.add_arc(t1, p); net.add_arc(p, t2); net.add_arc(t2, q)
        self.assertFalse(R.find_ra2_candidates(net))
        self.assertFalse(properties(net)[2])

    def test_ra2_without_initial_tokens_is_classical(self):
        net = h17_net()
        candidate = R.find_ra2_candidates(net)[0]
        self.assertTrue(candidate.preserves_reversibility)

    def test_rb1_keeps_the_place_with_fewer_tokens(self):
        net = PetriNet()
        p = net.add_place(tokens=2)
        q = net.add_place(tokens=1)
        a = net.add_transition()
        b = net.add_transition()
        for place in (p, q):
            net.add_arc(a, place); net.add_arc(place, b)
        candidate = R.find_rb1_candidates(net)[0]
        self.assertEqual((candidate.keep_place_id, candidate.remove_place_id), (q, p))


def verdict(net):
    result = ReachabilityAnalyzer(net).compute()
    return transfer_report(result, analyze_liveness_and_reversibility(result))[1]


class TransferToOriginalNet(unittest.TestCase):
    """Properties of the reduced net that do or do not hold for the original net."""

    def test_h17_all_properties_transfer(self):
        net = h17_net()
        for rule in ["ra2", "rb1", "rb2", "rc1", "ra1", "rc2"]:
            getattr(R, f"apply_{rule}")(net, getattr(R, f"find_{rule}_candidates")(net)[0])
        self.assertEqual(verdict(net), {"bounded": True, "live": True, "reversible": True})

    def test_ra1_reversibility_needs_q_to_be_emptied(self):
        # p(1) -> t -> q(1); q has no output transition. Original: (1,1) -> (0,2), not
        # reversible. Reduced: one marking, reversible.  •q = {t} is not enough.
        net = PetriNet()
        p = net.add_place(tokens=1); q = net.add_place(tokens=1); t = net.add_transition()
        net.add_arc(p, t); net.add_arc(t, q)
        self.assertFalse(properties(net)[2])
        candidate = R.find_ra1_candidates(net)[0]
        self.assertTrue(candidate.preserves_reversibility)          # •q = {t}
        R.apply_ra1(net, candidate)
        self.assertTrue(properties(net)[2])                          # reduced: reversible
        self.assertIs(verdict(net)["reversible"], False)             # original: NOT reversible

    def test_ra1_reversibility_when_q_can_be_emptied(self):
        # Same structure plus u: q -> p. Now q can be emptied and the original is reversible.
        net = PetriNet()
        p = net.add_place(tokens=1); q = net.add_place(tokens=1)
        t = net.add_transition(); u = net.add_transition()
        net.add_arc(p, t); net.add_arc(t, q); net.add_arc(q, u); net.add_arc(u, p)
        self.assertTrue(properties(net)[2])
        R.apply_ra1(net, next(c for c in R.find_ra1_candidates(net) if c.transition_id == t))
        self.assertIs(verdict(net)["reversible"], True)

    def test_ra1_without_input_to_p_is_not_live(self):
        net = PetriNet()
        p = net.add_place(tokens=0); q = net.add_place(tokens=0)
        net.add_transition()  # isolated transition, always enabled
        t = net.add_transition()
        net.add_arc(p, t); net.add_arc(t, q)
        self.assertFalse(properties(net)[1])                         # t is dead
        R.apply_ra1(net, R.find_ra1_candidates(net)[0])
        self.assertTrue(properties(net)[1])                          # only 'loop' remains
        self.assertIs(verdict(net)["live"], False)

    def test_ra2_boundedness_needs_a_covering_p_semiflow(self):
        # t1 keeps its own input (self-loop on s) and feeds p; t2 empties p.
        # Original: p unbounded. Reduced: bounded. No P-semiflow covers p.
        net = PetriNet()
        s = net.add_place(tokens=1); p = net.add_place(tokens=0)
        t1 = net.add_transition(); t2 = net.add_transition()
        net.add_arc(s, t1); net.add_arc(t1, s); net.add_arc(t1, p); net.add_arc(p, t2)
        self.assertTrue(ReachabilityAnalyzer(net).compute().unbounded)
        R.apply_ra2(net, R.find_ra2_candidates(net)[0])
        self.assertIsNone(verdict(net)["bounded"])

    def test_rc2_no_other_consumer_is_rejected(self):
        net = PetriNet()
        p = net.add_place(tokens=0)
        loop = net.add_transition()
        net.add_arc(p, loop); net.add_arc(loop, p)
        self.assertFalse(R.find_rc2_candidates(net))
        self.assertFalse(properties(net)[1])

    def test_ra1_no_certified_drain_does_not_infer_reversibility(self):
        net = PetriNet()
        p = net.add_place(); q = net.add_place()
        t = net.add_transition()
        net.add_arc(p,t); net.add_arc(t,q)
        R.apply_ra1(net, R.find_ra1_candidates(net)[0])
        self.assertIsNone(verdict(net)["reversible"])

    def test_ra2_covering_semiflow_certifies_boundedness(self):
        net = h17_net()
        R.apply_ra2(net, R.find_ra2_candidates(net)[0])
        self.assertTrue(net.reduction_notes[-1]["covered"])
        self.assertIs(verdict(net)["bounded"], True)

    def test_manual_edit_clears_notes(self):
        net = h17_net()
        R.apply_ra2(net, R.find_ra2_candidates(net)[0])
        self.assertTrue(net.reduction_notes)
        net.add_place()
        self.assertEqual(net.reduction_notes, [])


class WeightedRules(unittest.TestCase):
    """H17: RB1/RB2 with equal weights, RC1 with balanced self-loops and M0 >= weight,
    RA1 with weighted external arcs."""

    def test_rc1_weighted_self_loop(self):
        for m0, expected in ((3, 1), (2, 0)):
            net = PetriNet()
            p = net.add_place(tokens=m0); o = net.add_place(tokens=1); t = net.add_transition()
            net.add_arc(p, t, 3); net.add_arc(t, p, 3); net.add_arc(o, t); net.add_arc(t, o)
            self.assertEqual(len([c for c in R.find_rc1_candidates(net) if c.place_id == p]), expected)

    def test_rb1_needs_equal_weights(self):
        for w2, expected in ((2, 1), (1, 0)):
            net = PetriNet()
            a = net.add_place(tokens=2); b = net.add_place(tokens=4)
            t = net.add_transition(); u = net.add_transition()
            net.add_arc(a, t, 2); net.add_arc(b, t, w2); net.add_arc(u, a, 2); net.add_arc(u, b, w2)
            self.assertEqual(len(R.find_rb1_candidates(net)), expected)

    def test_rb2_needs_equal_weights(self):
        net = PetriNet()
        a = net.add_place(tokens=2); b = net.add_place()
        t = net.add_transition(); u = net.add_transition()
        for x in (t, u):
            net.add_arc(a, x, 2); net.add_arc(x, b, 3)
        self.assertEqual(len(R.find_rb2_candidates(net)), 1)

    def test_rb2_equal_incidence_is_not_enough(self):
        net = PetriNet()
        p = net.add_place(tokens=2); t = net.add_transition(); u = net.add_transition()
        net.add_arc(p,t,1); net.add_arc(t,p,1)
        net.add_arc(p,u,2); net.add_arc(u,p,2)
        self.assertFalse(R.find_rb2_candidates(net))

    def test_ra1_sums_coincident_external_arcs(self):
        net = PetriNet()
        p = net.add_place(tokens=2); q = net.add_place(tokens=3)
        t = net.add_transition(); u = net.add_transition()
        net.add_arc(p,t); net.add_arc(t,q)
        net.add_arc(u,p,2); net.add_arc(u,q,3)
        candidate = next(c for c in R.find_ra1_candidates(net) if c.transition_id==t)
        self.assertFalse(candidate.preserves_reversibility)
        self.assertTrue(candidate.has_feed)
        R.apply_ra1(net,candidate)
        self.assertEqual(net.places[p].initial_tokens,5)
        self.assertEqual(net.transition_structure(u).regular_outputs[p],5)

    def test_ra2_rejects_nonunit_internal_arcs(self):
        net = PetriNet()
        p = net.add_place(); a = net.add_transition(); b = net.add_transition()
        net.add_arc(a,p,2); net.add_arc(p,b,1)
        self.assertFalse(R.find_ra2_candidates(net))

    def test_ra1_with_weighted_external_arc(self):
        net = PetriNet()
        p = net.add_place(tokens=2); q = net.add_place()
        t = net.add_transition(); u = net.add_transition()
        net.add_arc(p, t); net.add_arc(t, q); net.add_arc(q, u, 2); net.add_arc(u, p, 2)
        self.assertTrue(any(c.transition_id == t for c in R.find_ra1_candidates(net)))


class DrainRemovedLater(unittest.TestCase):
    """RA1 condition when the transition that empties q is removed later by RC2."""

    def build(self, tokens):
        net = PetriNet()
        a = net.add_place(tokens=tokens); q = net.add_place()
        t = net.add_transition(); u = net.add_transition(); v = net.add_transition()
        for x, y in ((a,t),(t,q),(q,u),(u,a),(q,v),(v,a)):
            net.add_arc(x,y)
        R.apply_ra1(net, next(c for c in R.find_ra1_candidates(net) if c.transition_id == t))
        R.apply_rc2(net, next(c for c in R.find_rc2_candidates(net) if c.transition_id == u))
        return net

    def test_drain_checked_before_removal(self):
        self.assertIs(verdict(self.build(1))["reversible"], True)

    def test_drain_that_never_fires(self):
        self.assertIsNone(verdict(self.build(0))["reversible"])


if __name__ == "__main__":
    unittest.main()
