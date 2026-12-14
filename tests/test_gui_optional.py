"""Run these smoke tests on a machine with PySide6 (headless/offscreen)."""
import os
import unittest
import importlib.util
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')

@unittest.skipUnless(importlib.util.find_spec('PySide6'), 'PySide6 not available')
class QtSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app=QApplication.instance() or QApplication([])

    def test_type_exclusivity_and_interpretation(self):
        from gui import PetriNetEditor
        from propertiesDialogs import PlacePropertiesDialog, TransitionPropertiesDialog
        w=PetriNetEditor()
        for kind in ('P-timed PN','T-time PN','Untimed PN','Interpreted PN','T-timed PN','Interpreted PN'):
            w.set_petri_net_type(kind)
            actions=w.modeling_menu_controller.net_type_actions
            self.assertEqual([k for k,a in actions.items() if a.isChecked()],[kind])
            self.assertIs(w.modeling_menu_controller.net_type_group.checkedAction(),actions[kind])
        self.assertTrue(w.interpretation_menu_controller.menu.isEnabled())
        self.assertTrue(w.action_switch_mode.isEnabled())
        self.assertEqual(w.action_switch_mode.text(), "Interactive Simulation")
        p=w.net.add_place(); t=w.net.add_transition(); w.net.input_variables=['Start']; w.net.output_variables=['Motor']
        w.net.places[p].output_function='Motor'; w.net.transitions[t].guard='Start'
        d=PlacePropertiesDialog(w.net.places[p],parent=w,interpreted_net=w.net)
        self.assertEqual(d.values()['output_function'],'Motor')
        d=TransitionPropertiesDialog(w.net.transitions[t],parent=w,interpreted_net=w.net)
        self.assertEqual(d.values()['guard'],'Start')
        w.set_clean(); w.close()

    def test_interactive_simulation_dialog(self):
        from gui import PetriNetEditor
        from interpreted import InterpretedSimulator
        from interpretedSimulationDialog import InterpretedSimulationDialog
        w=PetriNetEditor(); w.set_petri_net_type('Interpreted PN')
        a=w.net.add_place(tokens=1); b=w.net.add_place(); t=w.net.add_transition()
        w.net.add_arc(a,t); w.net.add_arc(t,b); w.net.input_variables=['Go']; w.net.output_variables=['Motor']
        w.net.transitions[t].guard='Go'; w.net.places[b].output_function='Motor'; w.scene.rebuild_from_net()
        d=InterpretedSimulationDialog(w,InterpretedSimulator(w.net)); d.auto.setChecked(False)
        d.inputs['Go'].setChecked(True); self.assertEqual(d.outputs['Motor'].text(),'FALSE (0)')
        d.step.click(); self.assertEqual(d.outputs['Motor'].text(),'TRUE (1)')
        self.assertEqual(w.scene.place_items[b].tokens,1); self.assertEqual(w.net.places[b].tokens,0)
        d.reset.click(); self.assertEqual(d.outputs['Motor'].text(),'FALSE (0)')
        d.auto.setChecked(True); d.inputs['Go'].setChecked(True); self.assertEqual(d.outputs['Motor'].text(),'TRUE (1)')
        d.cleanup(); self.assertFalse(d.timer.isActive()); self.assertEqual(w.scene.place_items[b].tokens,0)
        w.set_clean(); w.close()
