# reductionMenu.py

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMessageBox

from reduction import (
    reduction_supported,
    apply_ra1,
    apply_ra2,
    apply_rb1,
    apply_rb2,
    apply_rc1,
    apply_rc2,
    find_ra1_candidates,
    preferred_ra1_candidates,
    find_ra2_candidates,
    find_rb1_candidates,
    find_rb2_candidates,
    find_rc1_candidates,
    find_rc2_candidates,
)


class ReductionMenuController:
    """Controller for structural Petri-net reduction rules."""

    RULE_RA1 = "RA1"
    RULE_RA2 = "RA2"
    RULE_RB1 = "RB1"
    RULE_RB2 = "RB2"
    RULE_RC1 = "RC1"
    RULE_RC2 = "RC2"

    def __init__(self, editor_window):
        self.editor_window = editor_window
        self.active_candidate = None
        self.active_rule = None
        self._application_enabled = True

        self.reduction_menu = self.editor_window.menuBar().addMenu("Reduction")
        self.find_menu = self.reduction_menu.addMenu("Find reducible construction")

        self.action_find_ra1 = QAction("RA1 - Place fusion", self.editor_window)
        self.action_find_ra1.setToolTip(
            "Find a p1 -> t -> p2 construction where RA1 place fusion can be applied. "
            "Reversibility-preserving constructions are searched first."
        )
        self.action_find_ra1.triggered.connect(self.find_ra1)
        self.find_menu.addAction(self.action_find_ra1)

        self.action_find_ra2 = QAction(
            "RA2 - Fusion of series transitions",
            self.editor_window,
        )
        self.action_find_ra2.setToolTip(
            "Find a t1 -> p -> t2 construction where RA2 fusion of series "
            "transitions can be applied."
        )
        self.action_find_ra2.triggered.connect(self.find_ra2)
        self.find_menu.addAction(self.action_find_ra2)

        self.action_find_rb1 = QAction(
            "RB1 - Redundant parallel place",
            self.editor_window,
        )
        self.action_find_rb1.setToolTip(
            "Find two places with identical input and output transition sets; "
            "the place with the larger initial marking is redundant."
        )
        self.action_find_rb1.triggered.connect(self.find_rb1)
        self.find_menu.addAction(self.action_find_rb1)

        self.action_find_rb2 = QAction(
            "RB2 - Redundant parallel transition",
            self.editor_window,
        )
        self.action_find_rb2.setToolTip(
            "Find two transitions with identical input-place and output-place sets; "
            "one of the parallel transitions can be removed."
        )
        self.action_find_rb2.triggered.connect(self.find_rb2)
        self.find_menu.addAction(self.action_find_rb2)

        self.action_find_rc1 = QAction(
            "RC1 - Redundant self-loop place",
            self.editor_window,
        )
        self.action_find_rc1.setToolTip(
            "Find a place p whose arcs are balanced self-loops (Pre[p,t] = Post[p,t] "
            "for every connected t, any weight) with M0(p) >= max Pre[p,t]. "
            "Its marking is constant and never restricts firing, so it can be removed."
        )
        self.action_find_rc1.triggered.connect(self.find_rc1)
        self.find_menu.addAction(self.action_find_rc1)

        self.action_find_rc2 = QAction(
            "RC2 - Redundant self-loop transition",
            self.editor_window,
        )
        self.action_find_rc2.setToolTip(
            "Find a transition t connected to one or more places by regular "
            "unit arcs in both directions. If every incident arc belongs to "
            "such a reciprocal pair, the transition can be removed."
        )
        self.action_find_rc2.triggered.connect(self.find_rc2)
        self.find_menu.addAction(self.action_find_rc2)

        self.action_clear = QAction("Clear highlighted construction", self.editor_window)
        self.action_clear.setEnabled(False)
        self.action_clear.triggered.connect(self.clear_active_candidate)
        self.reduction_menu.addSeparator()
        self.reduction_menu.addAction(self.action_clear)

        self.update_availability()

    def set_enabled(self, enabled: bool):
        self._application_enabled = bool(enabled)
        self.update_availability()

    def update_availability(self):
        available = self._application_enabled and reduction_supported(self.editor_window.net)
        self.reduction_menu.setEnabled(self._application_enabled and self.editor_window.net.is_untimed())
        self.find_menu.setEnabled(available)
        self.find_menu.setToolTip("Classical reductions require only regular arcs and no conflict-resolution sets.")
        self.action_find_ra1.setEnabled(available)
        self.action_find_ra2.setEnabled(available)
        self.action_find_rb1.setEnabled(available)
        self.action_find_rb2.setEnabled(available)
        self.action_find_rc1.setEnabled(available)
        self.action_find_rc2.setEnabled(available)

        if not available:
            self.clear_active_candidate()

    def clear_active_candidate(self):
        if hasattr(self.editor_window, "scene"):
            self.editor_window.scene.clear_reduction_highlight()
        self.active_candidate = None
        self.active_rule = None
        self.action_clear.setEnabled(False)

    # ------------------------------------------------------------
    # Candidate searching
    # ------------------------------------------------------------

    def _candidate_index(self, candidates, rule: str) -> int:
        """Return the next candidate index, cycling on repeated searches."""
        if self.active_candidate is None or self.active_rule != rule:
            return 0

        signatures = [candidate.signature() for candidate in candidates]
        try:
            current_index = signatures.index(self.active_candidate.signature())
        except ValueError:
            return 0
        return (current_index + 1) % len(candidates)

    def _activate_candidate(self, candidate, rule: str):
        self.active_candidate = candidate
        self.active_rule = rule
        self.editor_window.scene.highlight_reduction_candidate(candidate)
        self.action_clear.setEnabled(True)

    def find_ra1(self):
        if not reduction_supported(self.editor_window.net):
            return

        all_candidates = find_ra1_candidates(self.editor_window.net)
        if not all_candidates:
            self.clear_active_candidate()
            QMessageBox.information(
                self.editor_window,
                "RA1 - Place fusion",
                "No construction satisfying RA1 was found in the current Petri net.",
            )
            self.editor_window.statusBar().showMessage(
                "RA1: no reducible construction found."
            )
            return

        # Strict search policy requested for RA1: as long as at least one
        # reversibility-preserving candidate exists, non-preserving candidates
        # are not offered.  They become searchable only after no preserving
        # construction remains in the current net.
        candidates = preferred_ra1_candidates(self.editor_window.net)
        preserving_mode = bool(candidates and candidates[0].preserves_reversibility)

        next_index = self._candidate_index(candidates, self.RULE_RA1)
        candidate = candidates[next_index]
        self._activate_candidate(candidate, self.RULE_RA1)

        p1 = self.editor_window.net.places[candidate.p1_id]
        t = self.editor_window.net.transitions[candidate.transition_id]
        p2 = self.editor_window.net.places[candidate.p2_id]

        message = (
            f"RA1 candidate {next_index + 1}/{len(candidates)}: "
            f"{p1.name} ({candidate.p1_id}) -> "
            f"{t.name} ({candidate.transition_id}) -> "
            f"{p2.name} ({candidate.p2_id}). "
            "Right-click a red element to apply RA1."
        )
        if preserving_mode:
            message += (
                f" Reversibility transfers only if an output transition of "
                f"{candidate.p2_id} can fire in the reduced graph (so {candidate.p2_id} "
                "can be emptied); Analysis > Liveness and reversibility checks it."
            )
        else:
            message += (
                " No reversibility-preserving RA1 construction exists; "
                "this candidate does NOT preserve reversibility."
            )

        self.editor_window.statusBar().showMessage(message)

    def find_ra2(self):
        if not reduction_supported(self.editor_window.net):
            return

        candidates = find_ra2_candidates(self.editor_window.net)
        if not candidates:
            self.clear_active_candidate()
            QMessageBox.information(
                self.editor_window,
                "RA2 - Fusion of series transitions",
                "No construction satisfying RA2 was found in the current Petri net.\n\n"
                "RA2 requires exactly one input t1 -> p and one output p -> t2, "
                "and p must be the only input of t2. Arcs connected to the "
                "disappearing place p must be regular unit arcs. The intermediate "
                "place may contain initial tokens; before fusion, t2 will be fired "
                "once per initial token to consume them.",
            )
            self.editor_window.statusBar().showMessage(
                "RA2: no reducible construction found."
            )
            return

        next_index = self._candidate_index(candidates, self.RULE_RA2)
        candidate = candidates[next_index]
        self._activate_candidate(candidate, self.RULE_RA2)

        t1 = self.editor_window.net.transitions[candidate.t1_id]
        p = self.editor_window.net.places[candidate.place_id]
        t2 = self.editor_window.net.transitions[candidate.t2_id]

        self.editor_window.statusBar().showMessage(
            f"RA2 candidate {next_index + 1}/{len(candidates)}: "
            f"{t1.name} ({candidate.t1_id}) -> "
            f"{p.name} ({candidate.place_id}) -> "
            f"{t2.name} ({candidate.t2_id}). "
            + ("" if candidate.preserves_reversibility else
               f"M0({candidate.place_id}) > 0: t2 will be pre-fired and "
               "reversibility is NOT preserved. ")
            + "Right-click a red element to apply RA2."
        )

    def find_rb1(self):
        if not reduction_supported(self.editor_window.net):
            return

        candidates = find_rb1_candidates(self.editor_window.net)
        if not candidates:
            self.clear_active_candidate()
            QMessageBox.information(
                self.editor_window,
                "RB1 - Redundant parallel place",
                "No construction satisfying RB1 was found in the current Petri net.\n\n"
                "RB1 requires two places with identical rows of Pre and Post "
                "(same transitions and same weights, any weight). The arcs must "
                "be regular. The place with the larger M0 is removed.",
            )
            self.editor_window.statusBar().showMessage(
                "RB1: no reducible construction found."
            )
            return

        next_index = self._candidate_index(candidates, self.RULE_RB1)
        candidate = candidates[next_index]
        self._activate_candidate(candidate, self.RULE_RB1)

        keep = self.editor_window.net.places[candidate.keep_place_id]
        remove = self.editor_window.net.places[candidate.remove_place_id]

        self.editor_window.statusBar().showMessage(
            f"RB1 candidate {next_index + 1}/{len(candidates)}: "
            f"keep {keep.name} ({candidate.keep_place_id}), M0={keep.initial_tokens}; "
            f"remove {remove.name} ({candidate.remove_place_id}), M0={remove.initial_tokens}. "
            "Right-click a red element to apply RB1."
        )

    def find_rb2(self):
        if not reduction_supported(self.editor_window.net):
            return

        candidates = find_rb2_candidates(self.editor_window.net)
        if not candidates:
            self.clear_active_candidate()
            QMessageBox.information(
                self.editor_window,
                "RB2 - Redundant parallel transition",
                "No construction satisfying RB2 was found in the current Petri net.\n\n"
                "RB2 requires two transitions with identical columns of Pre and "
                "Post (same places and same weights, any weight). All arcs must "
                "be regular.",
            )
            self.editor_window.statusBar().showMessage(
                "RB2: no reducible construction found."
            )
            return

        next_index = self._candidate_index(candidates, self.RULE_RB2)
        candidate = candidates[next_index]
        self._activate_candidate(candidate, self.RULE_RB2)

        keep = self.editor_window.net.transitions[candidate.keep_transition_id]
        remove = self.editor_window.net.transitions[candidate.remove_transition_id]

        self.editor_window.statusBar().showMessage(
            f"RB2 candidate {next_index + 1}/{len(candidates)}: "
            f"parallel transitions {keep.name} ({candidate.keep_transition_id}) and "
            f"{remove.name} ({candidate.remove_transition_id}). "
            f"{candidate.keep_transition_id} will be kept. "
            "Right-click a red element to apply RB2."
        )

    def find_rc1(self):
        if not reduction_supported(self.editor_window.net):
            return

        candidates = find_rc1_candidates(self.editor_window.net)
        if not candidates:
            self.clear_active_candidate()
            QMessageBox.information(
                self.editor_window,
                "RC1 - Redundant self-loop place",
                "No construction satisfying RC1 was found in the current Petri net.\n\n"
                "RC1 requires a place p connected to one or more transitions, only "
                "by balanced self-loops: Pre[p,t] = Post[p,t] for every connected t "
                "(any weight), with M0(p) >= max Pre[p,t]. Arcs must be regular.",
            )
            self.editor_window.statusBar().showMessage(
                "RC1: no reducible construction found."
            )
            return

        next_index = self._candidate_index(candidates, self.RULE_RC1)
        candidate = candidates[next_index]
        self._activate_candidate(candidate, self.RULE_RC1)

        p = self.editor_window.net.places[candidate.place_id]
        transition_text = ", ".join(
            f"{self.editor_window.net.transitions[transition_id].name} ({transition_id})"
            for transition_id in candidate.transition_ids
        )

        self.editor_window.statusBar().showMessage(
            f"RC1 candidate {next_index + 1}/{len(candidates)}: "
            f"place {p.name} ({candidate.place_id}), M0={p.initial_tokens}, "
            f"with reciprocal unit arcs to {len(candidate.transition_ids)} transition(s): "
            f"{transition_text}. Right-click a red element to apply RC1."
        )

    def find_rc2(self):
        if not reduction_supported(self.editor_window.net):
            return

        candidates = find_rc2_candidates(self.editor_window.net)
        if not candidates:
            self.clear_active_candidate()
            QMessageBox.information(
                self.editor_window,
                "RC2 - Redundant self-loop transition",
                "No construction satisfying RC2 was found in the current Petri net.\n\n"
                "RC2 requires a transition t connected to one or more places. "
                "For every connected place p there must be one arc p -> t and one "
                "arc t -> p. All arcs incident to t must be regular and have weight 1.",
            )
            self.editor_window.statusBar().showMessage(
                "RC2: no reducible construction found."
            )
            return

        next_index = self._candidate_index(candidates, self.RULE_RC2)
        candidate = candidates[next_index]
        self._activate_candidate(candidate, self.RULE_RC2)

        t = self.editor_window.net.transitions[candidate.transition_id]
        place_text = ", ".join(
            f"{self.editor_window.net.places[place_id].name} ({place_id})"
            for place_id in candidate.place_ids
        )

        self.editor_window.statusBar().showMessage(
            f"RC2 candidate {next_index + 1}/{len(candidates)}: "
            f"transition {t.name} ({candidate.transition_id}) with reciprocal unit "
            f"arcs to {len(candidate.place_ids)} place(s): {place_text}. "
            + ("Liveness is preserved. " if candidate.preserves_liveness
               else "Liveness is NOT preserved (generalized RC2). ")
            + "Right-click a red element to apply RC2."
        )

    # ------------------------------------------------------------
    # Context-menu integration
    # ------------------------------------------------------------

    def item_belongs_to_active_candidate(self, item) -> bool:
        candidate = self.active_candidate
        if candidate is None:
            return False

        node_id = getattr(item, "node_id", None)
        if node_id is not None:
            return node_id in candidate.node_ids()

        arc_id = getattr(item, "arc_id", None)
        if arc_id is not None:
            return arc_id in candidate.arc_ids()

        return False

    def active_apply_action_text(self) -> str | None:
        if self.active_candidate is None:
            return None
        if self.active_rule == self.RULE_RA1:
            return "Apply RA1 - Place fusion"
        if self.active_rule == self.RULE_RA2:
            return "Apply RA2 - Fusion of series transitions"
        if self.active_rule == self.RULE_RB1:
            return "Apply RB1 - Remove redundant parallel place"
        if self.active_rule == self.RULE_RB2:
            return "Apply RB2 - Remove redundant parallel transition"
        if self.active_rule == self.RULE_RC1:
            return "Apply RC1 - Remove redundant self-loop place"
        if self.active_rule == self.RULE_RC2:
            return "Apply RC2 - Remove redundant self-loop transition"
        return None

    def apply_active_candidate(self):
        if self.active_rule == self.RULE_RA1:
            self.apply_active_ra1()
        elif self.active_rule == self.RULE_RA2:
            self.apply_active_ra2()
        elif self.active_rule == self.RULE_RB1:
            self.apply_active_rb1()
        elif self.active_rule == self.RULE_RB2:
            self.apply_active_rb2()
        elif self.active_rule == self.RULE_RC1:
            self.apply_active_rc1()
        elif self.active_rule == self.RULE_RC2:
            self.apply_active_rc2()

    # ------------------------------------------------------------
    # RA1 application
    # ------------------------------------------------------------

    def apply_active_ra1(self):
        candidate = self.active_candidate
        if candidate is None or self.active_rule != self.RULE_RA1:
            return

        if not candidate.preserves_reversibility:
            p2 = self.editor_window.net.places.get(candidate.p2_id)
            p2_text = (
                f"{p2.name} ({candidate.p2_id})"
                if p2 is not None
                else candidate.p2_id
            )
            extra = len(candidate.additional_p2_input_arc_ids)
            answer = QMessageBox.question(
                self.editor_window,
                "Apply RA1 - Place fusion",
                f"{p2_text} has {extra} additional input arc(s).\n\n"
                "RA1 can be applied, but reversibility is not preserved in this case.\n\n"
                "Apply the reduction anyway?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return

        p1_id = candidate.p1_id
        p2_id = candidate.p2_id
        transition_id = candidate.transition_id

        try:
            fused_place_id = apply_ra1(self.editor_window.net, candidate)
        except ValueError as error:
            self.clear_active_candidate()
            QMessageBox.warning(
                self.editor_window,
                "RA1 - Place fusion",
                str(error),
            )
            return

        self.active_candidate = None
        self.active_rule = None
        self.action_clear.setEnabled(False)

        self.editor_window.handle_place_deleted_for_breakpoint(p2_id)
        self._rebuild_after_reduction()

        self.editor_window.statusBar().showMessage(
            f"RA1 applied: {p1_id} and {p2_id} fused into {fused_place_id}; "
            f"transition {transition_id} removed."
        )

    # ------------------------------------------------------------
    # RA2 application
    # ------------------------------------------------------------

    def apply_active_ra2(self):
        candidate = self.active_candidate
        if candidate is None or self.active_rule != self.RULE_RA2:
            return

        t1_id = candidate.t1_id
        p_id = candidate.place_id
        t2_id = candidate.t2_id

        p = self.editor_window.net.places.get(p_id)
        initial_tokens = int(p.initial_tokens) if p is not None else 0

        if initial_tokens > 0:
            t2 = self.editor_window.net.transitions.get(t2_id)
            t2_name = t2.name if t2 is not None else t2_id
            answer = QMessageBox.question(
                self.editor_window,
                "Apply RA2 - Fusion of series transitions",
                f"The intermediate place {p_id} contains {initial_tokens} initial "
                f"token(s).\n\nTo apply RA2, the output transition "
                f"{t2_name} ({t2_id}) will first be fired {initial_tokens} time(s), "
                "consuming all tokens from the intermediate place and updating "
                "the initial marking of its output places.\n\n"
                "This changes the initial marking. Properties of the reduced model "
                "must be interpreted with respect to the pre-fired marking.\n\n"
                "Classical RA2 requires M0(p) = 0. With this pre-firing, "
                "reversibility of the reduced net does NOT imply reversibility "
                "of the original net: check reversibility on the original net.\n\n"
                "After that, the intermediate place will be removed and the two "
                "transitions will be fused.\n\nContinue?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                self.editor_window.statusBar().showMessage(
                    "RA2 cancelled: the output transition was not fired."
                )
                return

        try:
            fused_transition_id = apply_ra2(self.editor_window.net, candidate)
        except ValueError as error:
            self.clear_active_candidate()
            QMessageBox.warning(
                self.editor_window,
                "RA2 - Fusion of series transitions",
                str(error),
            )
            return

        self.active_candidate = None
        self.active_rule = None
        self.action_clear.setEnabled(False)

        self.editor_window.handle_place_deleted_for_breakpoint(p_id)
        self._rebuild_after_reduction()

        if initial_tokens > 0:
            self.editor_window.statusBar().showMessage(
                f"RA2 applied: {t2_id} fired {initial_tokens} time(s) to consume "
                f"the initial marking of {p_id}; transitions {t1_id} and {t2_id} "
                f"fused into {fused_transition_id}."
            )
        else:
            self.editor_window.statusBar().showMessage(
                f"RA2 applied: transitions {t1_id} and {t2_id} fused into "
                f"{fused_transition_id}; intermediate place {p_id} removed."
            )

    # ------------------------------------------------------------
    # RB1 application
    # ------------------------------------------------------------

    def apply_active_rb1(self):
        candidate = self.active_candidate
        if candidate is None or self.active_rule != self.RULE_RB1:
            return

        try:
            kept_place_id, removed_place_id = apply_rb1(
                self.editor_window.net,
                candidate,
            )
        except ValueError as error:
            self.clear_active_candidate()
            QMessageBox.warning(
                self.editor_window,
                "RB1 - Redundant parallel place",
                str(error),
            )
            return

        self.active_candidate = None
        self.active_rule = None
        self.action_clear.setEnabled(False)

        self.editor_window.handle_place_deleted_for_breakpoint(removed_place_id)
        self._rebuild_after_reduction()

        self.editor_window.statusBar().showMessage(
            f"RB1 applied: redundant place {removed_place_id} removed; "
            f"place {kept_place_id} retained."
        )

    # ------------------------------------------------------------
    # RB2 application
    # ------------------------------------------------------------

    def apply_active_rb2(self):
        candidate = self.active_candidate
        if candidate is None or self.active_rule != self.RULE_RB2:
            return

        try:
            kept_transition_id, removed_transition_id = apply_rb2(
                self.editor_window.net,
                candidate,
            )
        except ValueError as error:
            self.clear_active_candidate()
            QMessageBox.warning(
                self.editor_window,
                "RB2 - Redundant parallel transition",
                str(error),
            )
            return

        self.active_candidate = None
        self.active_rule = None
        self.action_clear.setEnabled(False)

        self._rebuild_after_reduction()

        self.editor_window.statusBar().showMessage(
            f"RB2 applied: redundant transition {removed_transition_id} removed; "
            f"transition {kept_transition_id} retained."
        )

    # ------------------------------------------------------------
    # RC1 application
    # ------------------------------------------------------------

    def apply_active_rc1(self):
        candidate = self.active_candidate
        if candidate is None or self.active_rule != self.RULE_RC1:
            return

        place_id = candidate.place_id
        transition_ids = candidate.transition_ids

        try:
            removed_place_id = apply_rc1(self.editor_window.net, candidate)
        except ValueError as error:
            self.clear_active_candidate()
            QMessageBox.warning(
                self.editor_window,
                "RC1 - Redundant self-loop place",
                str(error),
            )
            return

        self.active_candidate = None
        self.active_rule = None
        self.action_clear.setEnabled(False)

        self.editor_window.handle_place_deleted_for_breakpoint(removed_place_id)
        self._rebuild_after_reduction()

        self.editor_window.statusBar().showMessage(
            f"RC1 applied: redundant place {place_id} removed together with its "
            f"unit self-loop arcs to {len(transition_ids)} transition(s)."
        )

    # ------------------------------------------------------------
    # RC2 application
    # ------------------------------------------------------------

    def apply_active_rc2(self):
        candidate = self.active_candidate
        if candidate is None or self.active_rule != self.RULE_RC2:
            return

        place_ids = candidate.place_ids

        if candidate.preserves_liveness:
            rc2_text = (
                "RC2 removes a self-loop transition that does not change the "
                "marking. Another transition consumes from the same place, so "
                "liveness of the reduced net implies liveness of the original "
                "net.\n\nNote: a deadlock found in the reduced net need not "
                "be a deadlock of the original net (the removed transition "
                "may still be enabled there).\n\nContinue?"
            )
        else:
            rc2_text = (
                "WARNING: generalized RC2 (self-loop on several places, or no "
                "other transition consumes from the place).\n\n"
                "Boundedness and reversibility are preserved, but LIVENESS IS NOT: "
                "the removed transition may be dead in the original net while "
                "the reduced net is live. Check its liveness in the original "
                "net.\n\nA deadlock found in the reduced net need not be a "
                "deadlock of the original net.\n\nContinue?"
            )
        answer = QMessageBox.question(
            self.editor_window, "Apply RC2", rc2_text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            removed_transition_id = apply_rc2(self.editor_window.net, candidate)
        except ValueError as error:
            self.clear_active_candidate()
            QMessageBox.warning(
                self.editor_window,
                "RC2 - Redundant self-loop transition",
                str(error),
            )
            return

        self.active_candidate = None
        self.active_rule = None
        self.action_clear.setEnabled(False)

        self._rebuild_after_reduction()

        self.editor_window.statusBar().showMessage(
            f"RC2 applied: redundant transition {removed_transition_id} removed "
            f"together with its unit self-loop arcs to {len(place_ids)} place(s)."
        )

    # ------------------------------------------------------------
    # Common post-reduction synchronization
    # ------------------------------------------------------------

    def _rebuild_after_reduction(self):
        self.editor_window.scene.rebuild_from_net()

        # Reset simulation state/counters because the topology changed.
        self.editor_window.simulation.reset()
        self.editor_window.scene.update_tokens_from_net()
        self.editor_window.update_simulation_status()

        self.editor_window.mark_dirty()
