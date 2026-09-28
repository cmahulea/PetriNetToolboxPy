import unittest

from petriNet import PetriNet
from simulation import PetriNetSimulation


class TimedSimulationTests(unittest.TestCase):
    def test_t_timed_race_keeps_continuous_clock(self):
        net = PetriNet()
        net.set_net_type("T-timed PN")

        p1 = net.add_place(tokens=1)
        p2 = net.add_place(tokens=1)
        q1 = net.add_place(tokens=0)
        q2 = net.add_place(tokens=0)
        t1 = net.add_transition()
        t2 = net.add_transition()

        net.add_arc(p1, t1)
        net.add_arc(t1, q1)
        net.add_arc(p2, t2)
        net.add_arc(t2, q2)

        net.set_transition_properties(
            t1, t1, time_distribution="deterministic", mean_time=5.0
        )
        net.set_transition_properties(
            t2, t2, time_distribution="deterministic", mean_time=2.0
        )

        sim = PetriNetSimulation(net, seed=100)
        sim.reset()

        self.assertEqual(sim.step(), t2)
        self.assertAlmostEqual(sim.simulation_time, 2.0)
        self.assertEqual(sim.step(), t1)
        self.assertAlmostEqual(sim.simulation_time, 5.0)

    def test_p_timed_token_residence(self):
        net = PetriNet()
        net.set_net_type("P-timed PN")

        p1 = net.add_place(tokens=1)
        p2 = net.add_place(tokens=0)
        p3 = net.add_place(tokens=0)
        t1 = net.add_transition()
        t2 = net.add_transition()

        net.add_arc(p1, t1)
        net.add_arc(t1, p2)
        net.add_arc(p2, t2)
        net.add_arc(t2, p3)

        net.set_place_properties(
            p2, p2, 0, time_distribution="deterministic", mean_time=5.0
        )

        sim = PetriNetSimulation(net, seed=100)
        sim.reset()

        self.assertEqual(sim.step(), t1)
        self.assertAlmostEqual(sim.simulation_time, 0.0)
        self.assertEqual(sim.available_tokens_in_place(p2), 0)

        self.assertEqual(sim.step(), t2)
        self.assertAlmostEqual(sim.simulation_time, 5.0)

    def test_priority_uses_enabled_subset(self):
        net = PetriNet()

        p1 = net.add_place(tokens=0)
        p2 = net.add_place(tokens=1)
        p3 = net.add_place(tokens=1)
        out = net.add_place(tokens=0)
        t1 = net.add_transition()
        t2 = net.add_transition()
        t3 = net.add_transition()

        for place_id, transition_id in ((p1, t1), (p2, t2), (p3, t3)):
            net.add_arc(place_id, transition_id)
            net.add_arc(transition_id, out)

        net.add_conflict_resolution_set(
            [t1, t2, t3],
            "priority",
            priorities={t1: 0, t2: 1, t3: 2},
        )

        sim = PetriNetSimulation(net, seed=100)
        sim.reset()
        self.assertEqual(sim.select_transition_to_fire(), t2)

    def test_time_breakpoint_stops_before_later_event(self):
        net = PetriNet()
        net.set_net_type("T-timed PN")

        p1 = net.add_place(tokens=1)
        p2 = net.add_place(tokens=0)
        t1 = net.add_transition()
        net.add_arc(p1, t1)
        net.add_arc(t1, p2)
        net.set_transition_properties(
            t1, t1, time_distribution="deterministic", mean_time=10.0
        )

        sim = PetriNetSimulation(net, seed=100)
        sim.reset()
        sim.set_breakpoint_simulation_time(5.0)

        self.assertIsNone(sim.step())
        self.assertAlmostEqual(sim.simulation_time, 5.0)
        self.assertTrue(sim.breakpoint_reached())
        self.assertEqual(net.places[p1].tokens, 1)


if __name__ == "__main__":
    unittest.main()
