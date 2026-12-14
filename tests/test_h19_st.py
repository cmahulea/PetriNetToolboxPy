"""Interpreted PN execution and ST generation as taught in H19 (Redes de Petri en ST)."""
import unittest
from pathlib import Path

from petriNet import PetriNet
from interpreted import InterpretedSimulator, generate_st
from pnmlIO import load_pnml

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def abc_net():
    """H19 question: one token in p and one in r. A consumes p, B moves r to p,
    C consumes p; the three conditions are TRUE. Answer: A and B fire; C waits."""
    n = PetriNet(); n.set_net_type("Interpreted PN"); n.input_variables = ["Go"]
    p = n.add_place(name="p", tokens=1); r = n.add_place(name="r", tokens=1)
    a_out = n.add_place(name="a_out"); c_out = n.add_place(name="c_out")
    A = n.add_transition(name="A"); B = n.add_transition(name="B"); C = n.add_transition(name="C")
    n.add_arc(p, A); n.add_arc(A, a_out)
    n.add_arc(r, B); n.add_arc(B, p)
    n.add_arc(p, C); n.add_arc(C, c_out)
    for t in (A, B, C):
        n.transitions[t].guard = "Go"
    return n, (A, B, C)


class H19Semantics(unittest.TestCase):
    def test_abc_question(self):
        n, (A, B, C) = abc_net()
        sim = InterpretedSimulator(n); sim.set_input("Go", True)
        self.assertEqual(sim.scan(), (A, B))      # C waits: the token created by B is new
        # Next cycle: A and C compete for the token of p; the loop order is a priority.
        self.assertEqual(sim.scan(), (A,))

    def test_cycle_is_a_firing_sequence(self):
        # The transitions fired in one cycle, in loop order, form a firing sequence.
        n, _ = abc_net()
        sim = InterpretedSimulator(n); sim.set_input("Go", True)
        marking = list(sim.marking)
        for t in sim.scan():
            plan = next(p for p in sim.plans if p.transition_id == t)
            self.assertTrue(all(m >= w for m, w in zip(marking, plan.minimum)))
            marking = [m + d for m, d in zip(marking, plan.delta)]
        self.assertEqual(marking, sim.marking)

    def test_natural_order(self):
        n = PetriNet(); n.set_net_type("Interpreted PN")
        ps = [n.add_place(tokens=1) for _ in range(11)]
        ts = [n.add_transition() for _ in range(11)]
        for p, t in zip(ps, ts):
            n.add_arc(p, t)
        st = generate_st(n, "iec")
        self.assertLess(st.index("(* t2:"), st.index("(* t10:"))
        self.assertIn("(* PN_M[10]: p10", st)
        self.assertEqual(InterpretedSimulator(n).place_ids[:3], ["p1", "p2", "p3"])

    def test_cell_example(self):
        n = load_pnml(str(EXAMPLES / "Celula_H19.xml"))
        st = generate_st(n, "tia")
        for fragment in [
            "IF #S_A AND (#PN_Libre[1] >= 1) AND (#PN_Libre[7] >= 1) THEN",
            "IF #T_M_Q AND (#PN_Libre[6] >= 1) THEN",
            "#M_Marcha := (#PN_M[6] > 0);",
            "(#PN_M[5] + #PN_M[6] <> 1)",
            "(#PN_M[3] + #PN_M[4] + #PN_M[7] <> 1)",
            "(#PN_M[1] + #PN_M[2] + #PN_M[3] + #PN_M[4] <> 3)",
        ]:
            self.assertIn(fragment, st)
        self.assertEqual(st, (EXAMPLES / "Celula_H19.scl").read_text(encoding="utf-8"))
        sim = InterpretedSimulator(n)
        sim.set_input("S_A", True); sim.set_input("S_B", True)
        self.assertEqual(sim.scan(), ("t1",))      # t1 reserves the entry (p7): t3 waits
        sim.set_input("S_A", False); sim.set_input("S_B", False); sim.set_input("F_EntAlm", True)
        self.assertEqual(sim.scan(), ("t2",))
        sim.set_input("F_EntAlm", False); sim.set_input("S_Cabeza", True)
        self.assertEqual(sim.scan(), ("t5",))
        self.assertTrue(sim.outputs()["M_Marcha"])
        self.assertEqual(sim.marking, [3, 0, 0, 0, 0, 1, 1])
        self.assertEqual(sim.scan(reset=True), ())          # PN_Reset: m0, no firing
        self.assertEqual(sim.marking, [3, 0, 0, 0, 1, 0, 1])
        self.assertIn("IF #PN_Reset THEN", st)
        self.assertIn("PN_Reset : Bool;", st)


if __name__ == "__main__":
    unittest.main()
