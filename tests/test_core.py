import tempfile
import unittest
from pathlib import Path
from itertools import product
from math import gcd
from functools import reduce

from petriNet import PetriNet
from pnmlIO import save_pnml, load_pnml
from simulation import PetriNetSimulation
from reachabilityAnalysis import (ReachabilityAnalyzer, ReachabilityResult,
    analyze_liveness_and_reversibility, strongly_connected_components,
    save_reachability_graph_pdf, save_scc_graph_pdf)
from semiflows import generating_set, compute_semiflows
from interpreted import BooleanExpression, validate_io, normalize_functions, generate_st, InterpretedSimulator, MAX_MARKING
from reduction import *

TEL = [[-1,0,1,0,0,1,0,0,0],[0,1,-1,-1,0,0,0,0,0],
       [0,0,0,1,1,-1,0,0,0],[0,0,0,0,0,0,-1,0,1],
       [0,0,0,0,0,0,1,-1,0],[0,0,0,0,0,0,0,1,-1],
       [1,0,0,0,0,0,-1,0,0],[0,-1,0,0,-1,0,1,0,0],
       [0,0,-1,0,0,-1,0,1,0],[0,0,1,1,1,0,0,0,-1]]

def cycle(kind='Untimed PN'):
    n=PetriNet(); n.set_net_type(kind)
    a=n.add_place(tokens=1); b=n.add_place(); x=n.add_transition(); y=n.add_transition()
    n.add_arc(a,x); n.add_arc(x,b); n.add_arc(b,y); n.add_arc(y,a)
    return n,a,b,x,y

class LabelPersistenceTests(unittest.TestCase):
    def test_pnml_roundtrip_edited_names_offsets_and_visibility(self):
        n=PetriNet(); p=n.add_place(); t=n.add_transition()
        n.set_place_properties(p,"Depósito & salida <1>",0)
        n.set_transition_properties(t,"Arranque")
        n.places[p].label_position=(12.5,-20.25)
        n.transitions[t].label_position=(-45.0,65.75)
        n.transitions[t].label_visible=False
        with tempfile.TemporaryDirectory() as d:
            file=Path(d)/"labels.pnml"
            save_pnml(n,file); loaded=load_pnml(file)
            self.assertEqual(loaded.places[p].name,"Depósito & salida <1>")
            self.assertEqual(loaded.transitions[t].name,"Arranque")
            self.assertEqual(loaded.places[p].label_position,(12.5,-20.25))
            self.assertEqual(loaded.transitions[t].label_position,(-45.0,65.75))
            self.assertTrue(loaded.places[p].label_visible)
            self.assertFalse(loaded.transitions[t].label_visible)
            loaded.set_place_properties(p,"",0)
            loaded.set_transition_properties(t,"")
            save_pnml(loaded,file); loaded=load_pnml(file)
            self.assertEqual(loaded.places[p].name,"")
            self.assertEqual(loaded.transitions[t].name,"")

    def test_old_pnml_without_name_offset_uses_defaults(self):
        xml='<pnml><net><page><place id="p1"/><transition id="t1"><name><text>Old</text></name></transition></page></net></pnml>'
        with tempfile.TemporaryDirectory() as d:
            file=Path(d)/"legacy.xml"; file.write_text(xml)
            net=load_pnml(file)
        self.assertEqual(net.places["p1"].name,"p1")
        self.assertEqual(net.transitions["t1"].name,"Old")
        for model in (net.places["p1"],net.transitions["t1"]):
            self.assertIsNone(model.label_position)
            self.assertTrue(model.label_visible)


class SemiflowTests(unittest.TestCase):
    def test_tel_p(self):
        expected={(1,1,1,0,0,0,1,1,0,0),(1,0,0,0,1,0,1,0,1,0),
                  (0,1,0,1,0,0,0,1,0,1),(0,0,0,1,1,1,0,0,0,0)}
        self.assertEqual(set(generating_set(TEL)),expected)
    def test_tel_t(self):
        expected={(1,0,0,0,1,1,1,1,1),(1,1,0,1,0,1,1,1,1),(1,1,1,0,0,0,1,1,1)}
        self.assertEqual(set(generating_set(list(zip(*TEL)))),expected)
    def test_weighted(self):
        self.assertEqual(generating_set([[2],[-3]]),[(3,2)])
    def test_zero_matrix(self):
        self.assertEqual(set(generating_set([[0,0],[0,0]])),{(1,0),(0,1)})
    def test_no_semiflow(self):
        self.assertEqual(generating_set([[1],[2]]),[])
    def test_empty_matrix(self):
        self.assertEqual(generating_set([],3),[])
        self.assertEqual(set(generating_set([[],[]])),{(1,0),(0,1)})
    def test_figure3(self):
        self.assertEqual(set(generating_set([[-1,-1],[-1,1],[1,0],[1,0]])),{(1,1,2,0),(1,1,0,2)})
    def test_network(self):
        n,*_=cycle(); self.assertEqual(compute_semiflows(n,'P')[1],[(1,1)])
        self.assertEqual(compute_semiflows(n,'T')[1],[(1,1)])
    def test_read_and_inhibitor_zero_incidence(self):
        n=PetriNet(); p=n.add_place(); t=n.add_transition(); n.add_arc(p,t,arc_type='reading'); n.add_arc(p,t,arc_type='inhibitor')
        self.assertEqual(compute_semiflows(n,'P')[1],[(1,)])
        self.assertEqual(compute_semiflows(n,'T')[1],[(1,)])

class ReachabilityTests(unittest.TestCase):
    def test_cycle(self):
        n,*_=cycle(); r=ReachabilityAnalyzer(n).compute(); p=analyze_liveness_and_reversibility(r)
        self.assertTrue(r.completed and p.is_live and p.is_reversible); self.assertEqual(len(r.markings),2)
    def test_comparable_but_bounded(self):
        n=PetriNet(); p=n.add_place(tokens=1); q=n.add_place(); a=n.add_transition(); b=n.add_transition()
        for t,w in [(a,1),(b,2)]: n.add_arc(p,t); n.add_arc(t,q,weight=w)
        r=ReachabilityAnalyzer(n).compute(); self.assertTrue(r.completed); self.assertFalse(r.unbounded); self.assertEqual(len(r.markings),3)
    def test_unbounded(self):
        n=PetriNet(); p=n.add_place(tokens=1); t=n.add_transition(); n.add_arc(p,t); n.add_arc(t,p,weight=2)
        self.assertTrue(ReachabilityAnalyzer(n).compute().unbounded)
    def test_inhibitor_bounded(self):
        n=PetriNet(); p=n.add_place(); t=n.add_transition(); n.add_arc(p,t,weight=2,arc_type='inhibitor'); n.add_arc(t,p)
        r=ReachabilityAnalyzer(n).compute(); self.assertTrue(r.completed); self.assertEqual(len(r.markings),3)
    def test_terminal_scc(self):
        r=ReachabilityResult(completed=True,transition_ids=['t1','t2'],markings={'m0':(0,), 'm1':(1,), 'm2':(2,)},
             edges=[('m0','m1','t1'),('m1','m2','t1'),('m2','m1','t2')],edge_transition_ids=['t1','t1','t2'])
        p=analyze_liveness_and_reversibility(r); self.assertTrue(p.is_live); self.assertFalse(p.is_reversible); self.assertEqual(p.terminal_components,{1})
    def test_deep_graph(self):
        r=ReachabilityResult(markings={f'm{i}':(i,) for i in range(2500)},edges=[(f'm{i}',f'm{i+1}','t') for i in range(2499)]+[('m2499','m0','t')])
        self.assertEqual(len(strongly_connected_components(r)),1)
    def test_partial(self):
        n,*_=cycle(); r=ReachabilityAnalyzer(n).compute(max_markings_before_question=1)
        self.assertFalse(r.completed); self.assertRaises(ValueError,analyze_liveness_and_reversibility,r)
    def test_graphviz(self):
        import shutil
        import importlib.util
        if not shutil.which('dot') or not importlib.util.find_spec('graphviz'):
            self.skipTest('Graphviz executable or Python package not installed')
        n,*_=cycle(); r=ReachabilityAnalyzer(n).compute(); p=analyze_liveness_and_reversibility(r)
        with tempfile.TemporaryDirectory() as d:
            for f,call in [('rg.pdf',lambda f:save_reachability_graph_pdf(r,f)),('scc.pdf',lambda f:save_scc_graph_pdf(r,p,f))]:
                path=Path(d)/f; call(str(path)); self.assertTrue(path.read_bytes().startswith(b'%PDF'))

class SimulationTests(unittest.TestCase):
    def test_untimed(self):
        n,a,b,x,y=cycle(); s=PetriNetSimulation(n); self.assertEqual([s.step() for _ in range(4)],[x,y,x,y]); self.assertEqual(s.simulation_time,0)
    def test_t_timed(self):
        n,a,b,x,y=cycle('T-timed PN'); n.transitions[x].time_distribution='deterministic'; n.transitions[x].mean_time=2
        n.transitions[y].time_distribution='deterministic'; n.transitions[y].mean_time=3
        s=PetriNetSimulation(n); self.assertEqual(s.step(),x); self.assertEqual(s.simulation_time,2); self.assertEqual(s.step(),y); self.assertEqual(s.simulation_time,5)
        self.assertAlmostEqual(s.transition_firing_count_rows()[0]['throughput'],.2)
    def test_t_time_equal_interval(self):
        n,a,b,x,y=cycle('T-time PN'); n.set_transition_properties(x,'A',min_time=3,max_time=3)
        s=PetriNetSimulation(n); self.assertEqual(s.step(),x); self.assertEqual(s.simulation_time,3)
    def test_p_timed_and_breakpoint(self):
        n,a,b,x,y=cycle('P-timed PN'); n.places[b].time_distribution='deterministic'; n.places[b].mean_time=5
        s=PetriNetSimulation(n); self.assertEqual(s.step(),x); self.assertEqual(s.waiting_tokens_in_place(b),1); s.set_breakpoint_simulation_time(3)
        self.assertIsNone(s.step()); self.assertEqual(s.simulation_time,3); self.assertEqual(s.waiting_tokens_in_place(b),1)
        s.set_breakpoint_simulation_time(6); self.assertEqual(s.step(),y); self.assertEqual(s.simulation_time,5); self.assertEqual(s.waiting_tokens_in_place(b),0)
    def test_parallel_reading_inhibitor(self):
        n=PetriNet(); p=n.add_place(tokens=2); t=n.add_transition(); n.add_arc(p,t,weight=2,arc_type='reading'); n.add_arc(t,p,weight=1,arc_type='reading')
        self.assertTrue(n.is_enabled(t)); n.add_arc(p,t,weight=2,arc_type='inhibitor'); n.add_arc(p,t,weight=3,arc_type='inhibitor'); self.assertFalse(n.is_enabled(t))
    def test_priority(self):
        n=PetriNet(); p=n.add_place(tokens=1); a=n.add_transition(); b=n.add_transition(); n.add_arc(p,a); n.add_arc(p,b)
        n.add_conflict_resolution_set([a,b],'priority',priorities={a:1,b:0}); self.assertEqual(PetriNetSimulation(n).step(),b)
    def test_reset_seed(self):
        n,a,b,x,y=cycle('T-timed PN'); n.transitions[x].time_distribution='exponential'; n.transitions[x].mean_time=1
        s=PetriNetSimulation(n); s.step(); v=s.simulation_time; s.reset(); s.step(); self.assertEqual(v,s.simulation_time)

class ReductionTests(unittest.TestCase):
    def test_ra1(self):
        n=PetriNet(); a=n.add_place(tokens=2); b=n.add_place(tokens=3); t=n.add_transition(); u=n.add_transition(); n.add_arc(a,t); n.add_arc(t,b); n.add_arc(b,u)
        c=preferred_ra1_candidates(n)[0]; self.assertTrue(c.preserves_reversibility); apply_ra1(n,c); self.assertEqual(n.places[a].initial_tokens,5); self.assertNotIn(t,n.transitions)
    def test_ra2_requires_empty_place_and_merges_weighted_outputs(self):
        n=PetriNet(); a=n.add_place(tokens=1); p=n.add_place(); b=n.add_place()
        t=n.add_transition(); u=n.add_transition()
        n.add_arc(a,t); n.add_arc(t,p); n.add_arc(p,u)
        n.add_arc(t,b,weight=3); n.add_arc(u,b,weight=2)
        candidate=find_ra2_candidates(n)[0]
        n.add_token(p)
        self.assertFalse(find_ra2_candidates(n))
        before=n.to_dict()
        with self.assertRaises(ValueError): apply_ra2(n,candidate)
        self.assertEqual(n.to_dict(),before)
        n.set_tokens(p,0,update_initial=True)
        apply_ra2(n,find_ra2_candidates(n)[0])
        self.assertEqual(n.places[b].initial_tokens,0)
        self.assertEqual(n.transition_structure(t).regular_outputs[b],5)
    def test_rb1(self):
        n=PetriNet(); a=n.add_place(tokens=1); b=n.add_place(tokens=2); t=n.add_transition(); u=n.add_transition()
        for p in (a,b): n.add_arc(t,p); n.add_arc(p,u)
        keep,removed=apply_rb1(n,find_rb1_candidates(n)[0]); self.assertEqual((keep,removed),(a,b))
    def test_rb2(self):
        n=PetriNet(); a=n.add_place(); b=n.add_place(); t=n.add_transition(); u=n.add_transition()
        for v in (t,u): n.add_arc(a,v); n.add_arc(v,b)
        apply_rb2(n,find_rb2_candidates(n)[0]); self.assertEqual(len(n.transitions),1)
    def test_rc1(self):
        n=PetriNet(); p=n.add_place(tokens=1)
        for _ in range(3): t=n.add_transition(); n.add_arc(p,t); n.add_arc(t,p)
        apply_rc1(n,find_rc1_candidates(n)[0]); self.assertFalse(n.places); self.assertEqual(len(n.transitions),3)
    def test_rc2_requires_one_place_and_another_consumer(self):
        n=PetriNet(); p=n.add_place(tokens=1); t=n.add_transition()
        n.add_arc(p,t); n.add_arc(t,p)
        self.assertFalse(find_rc2_candidates(n))
        u=n.add_transition(); q=n.add_place(); a=n.add_arc(p,u); n.add_arc(u,q)
        candidate=find_rc2_candidates(n)[0]
        n.delete_arc(a)
        with self.assertRaises(ValueError): apply_rc2(n,candidate)
        n.add_arc(p,u)
        apply_rc2(n,find_rc2_candidates(n)[0])
        self.assertEqual(set(n.transitions),{u})
        self.assertEqual(n.places[p].initial_tokens,1)

    def test_rc2_rejects_nonunit_and_multiplace(self):
        n=PetriNet(); p=n.add_place(tokens=2); q=n.add_place(tokens=1)
        t=n.add_transition(); u=n.add_transition(); v=n.add_transition()
        n.add_arc(p,t,2); n.add_arc(t,p,2)
        for place in (p,q): n.add_arc(place,u); n.add_arc(u,place)
        n.add_arc(p,v); n.add_arc(v,q)
        self.assertFalse(find_rc2_candidates(n))
    def test_reject_extended_nets(self):
        n,a,b,t,u=cycle(); n.add_arc(a,t,arc_type='reading'); self.assertFalse(reduction_supported(n)); self.assertFalse(find_ra1_candidates(n))

class InterpretedTests(unittest.TestCase):
    def model(self):
        n,a,b,x,y=cycle('Interpreted PN'); n.input_variables=['Start','Stop']; n.output_variables=['Motor','Lamp']
        n.transitions[x].guard='Start AND NOT Stop'; n.transitions[y].guard='Stop'; n.places[b].output_function='Motor\nLamp := NOT Stop'; return n
    def test_parser(self):
        e=BooleanExpression('Start AND NOT Stop OR Stop XOR Start',['Start','Stop'])
        for a,b in product([False,True],repeat=2): self.assertEqual(e.evaluate({'start':a,'stop':b}),(a and not b) or (b!=a))
    def test_reject_bad_names(self):
        for names in [['Start','start'],['PN_M_1'],['IF'],['bad-name']]: self.assertRaises(ValueError,validate_io,names,[])
    def test_reject_injection(self):
        self.assertRaises(ValueError,BooleanExpression,'TRUE; Motor := TRUE',['Start'])
        self.assertRaises(ValueError,normalize_functions,'Unknown := TRUE',[],['Motor'])
    def test_st(self):
        n=self.model(); st=generate_st(n,'iec')
        for s in ['FUNCTION_BLOCK PN_Controller','PROGRAM PN_Main','Start : BOOL;','Motor : BOOL;',
                  'PN_M : ARRAY [1..2] OF INT := [1, 0];','(Start AND (NOT Stop))','IF Stop AND (PN_Libre[2] >= 1) THEN',
                  'PN_Libre[PN_i] := PN_M[PN_i];','Motor := (PN_M[2] > 0);','Lamp := ((PN_M[2] > 0) AND (NOT Stop));',
                  'PN_Fallo := (PN_M[1] + PN_M[2] <> 1);','PN_Instance(Start := Start, Stop := Stop, PN_Reset := FALSE);', 'IF PN_Reset THEN']:
            self.assertIn(s,st)
        self.assertNotIn('ELSIF',st)
        tia=generate_st(n,'tia')
        for s in ['FUNCTION_BLOCK "PN_Controller"','BEGIN','PN_M : Array[1..2] of Int := [1, 0];',
                  'IF (#Start AND (NOT #Stop)) AND (#PN_Libre[1] >= 1) THEN','#Motor := (#PN_M[2] > 0);']:
            self.assertIn(s,tia)
        self.assertNotIn('PROGRAM',tia.split('END_FUNCTION_BLOCK')[0])
    def test_weighted_st(self):
        n=self.model(); n.add_arc('p1','t1',weight=2); n.add_arc('t1','p2',weight=4); n.add_arc('p2','t1',arc_type='inhibitor',weight=7)
        st=generate_st(n,'iec'); self.assertIn('PN_Libre[1] >= 3',st); self.assertIn('PN_Libre[1] := PN_Libre[1] - 3;',st); self.assertIn('PN_M[2] < 7',st); self.assertIn('PN_M[2] := PN_M[2] + 5;',st); self.assertNotIn(' <= ',st)
    def test_interactive_start_stop(self):
        n=self.model(); original=n.to_dict(); sim=InterpretedSimulator(n)
        self.assertEqual(sim.marking,[1,0]); self.assertEqual(sim.outputs(),{'Motor':False,'Lamp':False})
        self.assertEqual(sim.scan(),())
        sim.set_input('Start',True); self.assertEqual(sim.scan(),('t1',))
        self.assertEqual(sim.marking,[0,1]); self.assertEqual(sim.outputs(),{'Motor':True,'Lamp':True})
        self.assertEqual(sim.scan(),())  # Guard true but input place empty.
        sim.set_input('Stop',True); self.assertEqual(sim.scan(),('t2',))
        self.assertEqual(sim.marking,[1,0]); self.assertEqual(sim.outputs(),{'Motor':False,'Lamp':False})
        self.assertEqual(sim.firing_counts,{'t1':1,'t2':1}); self.assertEqual(n.to_dict(),original)
        sim.reset(); self.assertEqual(sim.marking,[1,0]); self.assertFalse(any(sim.inputs.values()))
        self.assertEqual(sim.scan_count,0)

    def test_interactive_weighted_reading_inhibitor(self):
        n=PetriNet(); n.set_net_type('Interpreted PN'); n.input_variables=['Go']
        a=n.add_place(tokens=3); b=n.add_place(tokens=1); c=n.add_place(tokens=2); t=n.add_transition()
        n.transitions[t].guard='Go'; n.add_arc(a,t,weight=2); n.add_arc(b,t,arc_type='reading',weight=1)
        n.add_arc(c,t,arc_type='inhibitor',weight=3); n.add_arc(t,c,weight=4)
        sim=InterpretedSimulator(n); self.assertEqual(sim.scan(),()); sim.set_input('Go',True)
        self.assertEqual(sim.scan(),(t,)); self.assertEqual(sim.marking,[1,1,6]); self.assertEqual(sim.scan(),())
        sim.marking=[3,0,2]; self.assertEqual(sim.scan(),())  # Reading threshold.
        sim.marking=[3,1,3]; self.assertEqual(sim.scan(),())  # Inhibitor threshold.
        st=generate_st(n,'iec')
        for fragment in ('IF Go AND (PN_Libre[1] >= 2)', '(PN_Libre[2] >= 1)', '(PN_M[3] < 3)', 'PN_M[3] := PN_M[3] + 4;'):
            self.assertIn(fragment,st)

    def test_reservation_and_output_or(self):
        n=PetriNet(); n.set_net_type('Interpreted PN'); n.input_variables=['Go']; n.output_variables=['Lamp']
        a=n.add_place(tokens=1); b=n.add_place(); c=n.add_place(); x=n.add_transition(); y=n.add_transition(); z=n.add_transition()
        for t in (x,y,z): n.transitions[t].guard='Go'
        n.add_arc(a,x); n.add_arc(x,b); n.add_arc(a,y); n.add_arc(y,c); n.add_arc(b,z); n.add_arc(z,c)
        n.places[b].output_function='Lamp := Go'; n.places[c].output_function='Lamp'
        sim=InterpretedSimulator(n); sim.set_input('Go',True)
        # x reserves the token of a, so y cannot fire; the token created in b waits for the next cycle.
        self.assertEqual(sim.scan(),(x,)); self.assertEqual(sim.marking,[0,1,0]); self.assertTrue(sim.outputs()['Lamp'])
        self.assertEqual(sim.scan(),(z,)); self.assertEqual(sim.marking,[0,0,1]); self.assertTrue(sim.outputs()['Lamp'])
        sim.set_input('Go',False); self.assertTrue(sim.outputs()['Lamp']); self.assertEqual(sim.scan(),())
        self.assertIn('Lamp := ((PN_M[2] > 0) AND Go) OR (PN_M[3] > 0);',generate_st(n,'iec'))

    def test_interactive_selfloop_without_capacity_guard(self):
        n=PetriNet(); n.set_net_type('Interpreted PN'); p=n.add_place(tokens=MAX_MARKING); t=n.add_transition()
        n.add_arc(p,t); n.add_arc(t,p); sim=InterpretedSimulator(n)
        self.assertEqual(sim.scan(),(t,)); self.assertEqual(sim.marking,[MAX_MARKING]); self.assertEqual(sim.firing_counts[t],1)
        n.add_arc(t,p); sim=InterpretedSimulator(n); self.assertEqual(sim.scan(),(t,)); self.assertEqual(sim.marking,[MAX_MARKING+1])
        self.assertIn('IF (PN_Libre[1] >= 1) THEN',generate_st(n,'iec'))
        self.assertNotIn(' <= ',generate_st(n,'iec'))

    def test_int_range(self):
        self.assertEqual(MAX_MARKING,32767)
        n=PetriNet(); n.set_net_type('Interpreted PN'); p=n.add_place(tokens=32766); t=n.add_transition(); n.add_arc(t,p)
        sim=InterpretedSimulator(n); self.assertEqual(sim.scan(),(t,)); self.assertEqual(sim.marking,[32767]); self.assertEqual(sim.scan(),(t,)); self.assertEqual(sim.marking,[32768])
        st=generate_st(n,'iec'); self.assertNotIn('LINT',st); self.assertIn('OF INT := [32766];',st); self.assertIn('IF TRUE THEN',st); self.assertNotIn(' <= ',st)
        n.places[p].initial_tokens=32768
        self.assertRaises(ValueError,generate_st,n); self.assertRaises(ValueError,InterpretedSimulator,n)
        n.places[p].initial_tokens=0; n.arcs[next(iter(n.arcs))].weight=32768
        self.assertRaises(ValueError,generate_st,n)
        n.arcs[next(iter(n.arcs))].weight=32767; n.add_arc(t,p)
        self.assertRaises(ValueError,generate_st,n)

    def test_pnml_roundtrip(self):
        n=self.model(); n.arcs['a1'].control_points=[(1.,2.),(3.,4.)]
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'n.xml'; save_pnml(n,str(f)); m=load_pnml(str(f)); self.assertEqual(m.to_dict(),n.to_dict()); self.assertEqual(generate_st(n),generate_st(m))
    def test_json_roundtrip(self):
        n=self.model(); self.assertEqual(PetriNet.from_dict(n.to_dict()).to_dict(),n.to_dict())
    def test_no_uninterpreted_simulation(self):
        n=self.model(); self.assertRaises(ValueError,PetriNetSimulation(n).step); self.assertRaises(ValueError,ReachabilityAnalyzer(n).compute)
    def test_no_explicit_conflicts(self):
        n=self.model(); n.add_conflict_resolution_set(['t1','t2'],'priority'); self.assertRaises(ValueError,generate_st,n)

if __name__ == '__main__': unittest.main()
