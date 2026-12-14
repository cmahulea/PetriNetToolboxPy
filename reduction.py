# reduction.py

from dataclasses import dataclass
from itertools import combinations

from petriNet import PetriNet


def reduction_supported(net: PetriNet) -> bool:
    return (net.is_untimed() and not net.conflict_resolution_sets
            and all(a.arc_type == "regular" for a in net.arcs.values()))


# ---------------------------------------------------------------------------
# Reduction notes: what can be transferred from the reduced net to the original
# ---------------------------------------------------------------------------

def _note(net: PetriNet, **note):
    net.reduction_notes = list(getattr(net, "reduction_notes", [])) + [note]


def _rename_transition_in_notes(net: PetriNet, old: str, new: str | None, fires=None,
                                proxy=None):
    """Keep the transition lists of earlier notes valid after a reduction.

    new: equivalent transition (same firability), or None if ``old`` disappears.
    fires: when ``old`` disappears, whether it can fire in the current net
      (True / False / None = unknown).  Every reduction applied after an RA1
      preserves the firability of the remaining transitions, so this answers the
      condition of that RA1 for ``old``.
    proxy: transitions whose firing implies that ``old`` fired (sufficient
      condition only).
    """
    for note in getattr(net, "reduction_notes", []):
        for key in ("drain", "feed"):
            ids = note.get(key)
            if ids is None or old not in ids:
                continue
            ids = [t for t in ids if t != old]
            if new is not None:
                if new not in ids:
                    ids.append(new)
            elif fires is True:
                note[key + "_fired"] = True
            elif fires is None and proxy:
                note[key + "_proxy"] = sorted(set(note.get(key + "_proxy", [])) | set(proxy))
                note[key + "_lost"] = True
            elif fires is None:
                note[key + "_lost"] = True
            note[key] = ids


def _transition_fires(net: PetriNet, transition_id: str, limit: int = 50000):
    """True/False if ``transition_id`` can fire in some reachable marking of ``net``;
    None if the reachability graph is unbounded or larger than ``limit``.

    Only evaluated when an earlier reduction note depends on the transition."""
    if not any(transition_id in note.get(key, [])
               for note in getattr(net, "reduction_notes", []) for key in ("drain", "feed")):
        return None
    from reachabilityAnalysis import ReachabilityAnalyzer
    notes = list(getattr(net, "reduction_notes", []))
    try:
        result = ReachabilityAnalyzer(net).compute(
            max_markings_before_question=limit, ask_continue_callback=lambda n: False)
    finally:
        net.reduction_notes = notes
    if transition_id in result.edge_transition_ids:
        return True
    if result.unbounded or not result.completed or result.stopped_by_user:
        return None
    return False


def _incident_arcs(net: PetriNet, place_id: str):
    """Return every arc connected to *place_id*."""
    return [
        arc for arc in net.arcs.values()
        if arc.source == place_id or arc.target == place_id
    ]


def _unit_regular_incident_arcs(net: PetriNet, place_id: str) -> bool:
    """True when every arc connected to a place is an ordinary unit arc.

    The structural reduction rules implemented in this module are the ordinary
    P/T-net rules.  Whenever a place disappears, all arcs attached to that place
    must therefore have weight 1.  Extended reading/inhibitor arcs are excluded
    from these constructions as well.
    """
    return all(
        arc.arc_type == "regular" and int(arc.weight) == 1
        for arc in _incident_arcs(net, place_id)
    )


@dataclass(frozen=True)
class RA1Candidate:
    """One reducible RA1 (place fusion) construction: p1 -> t -> p2."""

    p1_id: str
    transition_id: str
    p2_id: str
    input_arc_id: str
    output_arc_id: str
    additional_p2_input_arc_ids: tuple[str, ...] = ()

    @property
    def preserves_reversibility(self) -> bool:
        """True when t -> p2 is the only input arc of p2 (course: •q = {t}).

        Even then reversibility transfers only under a condition that is
        checked on the reduced reachability graph (see apply_ra1): the
        original net is reversible iff the reduced net is reversible AND
        (some output transition of p2 fires in the reduced graph, so that p2
        can be emptied, OR p1 is never marked).  Without •q = {t}
        reversibility cannot be transferred.
        """
        return len(self.additional_p2_input_arc_ids) == 0

    def node_ids(self) -> set[str]:
        return {self.p1_id, self.transition_id, self.p2_id}

    def arc_ids(self) -> set[str]:
        return {self.input_arc_id, self.output_arc_id}

    def signature(self) -> tuple[str, str, str]:
        return self.p1_id, self.transition_id, self.p2_id


@dataclass(frozen=True)
class RA2Candidate:
    """One reducible RA2 construction: t1 -> p -> t2."""

    t1_id: str
    place_id: str
    t2_id: str
    t1_place_arc_id: str
    place_t2_arc_id: str
    # M0(p) when the candidate was found.  The classical RA2 rule (Silva 1993,
    # fig. 1.16) requires M0(p) = 0.  With M0(p) > 0 the tool pre-fires t2;
    # boundedness and liveness are then judged from the pre-fired marking,
    # but reversibility of the reduced net does NOT imply reversibility of the
    # original net (counterexample in tests/test_audit_2026.py).
    initial_tokens: int = 0

    @property
    def preserves_reversibility(self) -> bool:
        return self.initial_tokens == 0

    def node_ids(self) -> set[str]:
        return {self.t1_id, self.place_id, self.t2_id}

    def arc_ids(self) -> set[str]:
        return {self.t1_place_arc_id, self.place_t2_arc_id}

    def signature(self) -> tuple[str, str, str]:
        return self.t1_id, self.place_id, self.t2_id


@dataclass(frozen=True)
class RB1Candidate:
    """Two structurally parallel places, one of which is redundant.

    The two places have exactly the same input-transition set and exactly the
    same output-transition set.  The place with the larger initial marking is
    removed.  If both initial markings are equal, the lexicographically first
    place is kept so that the transformation is deterministic.
    """

    keep_place_id: str
    remove_place_id: str
    input_transition_ids: tuple[str, ...]
    output_transition_ids: tuple[str, ...]
    construction_arc_ids: tuple[str, ...]

    def node_ids(self) -> set[str]:
        return {
            self.keep_place_id,
            self.remove_place_id,
            *self.input_transition_ids,
            *self.output_transition_ids,
        }

    def arc_ids(self) -> set[str]:
        return set(self.construction_arc_ids)

    def signature(self) -> tuple[str, str]:
        # Pair signature independent of the keep/remove wording.
        return tuple(sorted((self.keep_place_id, self.remove_place_id)))


@dataclass(frozen=True)
class RB2Candidate:
    """Two structurally parallel transitions; one is redundant.

    The two transitions have exactly the same input-place set and exactly the
    same output-place set.  Every arc in the construction is a regular unit arc.
    Either transition may therefore be removed; the lexicographically first
    transition is kept to make the transformation deterministic.
    """

    keep_transition_id: str
    remove_transition_id: str
    input_place_ids: tuple[str, ...]
    output_place_ids: tuple[str, ...]
    construction_arc_ids: tuple[str, ...]

    def node_ids(self) -> set[str]:
        return {
            self.keep_transition_id,
            self.remove_transition_id,
            *self.input_place_ids,
            *self.output_place_ids,
        }

    def arc_ids(self) -> set[str]:
        return set(self.construction_arc_ids)

    def signature(self) -> tuple[str, str]:
        return tuple(sorted((self.keep_transition_id, self.remove_transition_id)))


@dataclass(frozen=True)
class RC1Candidate:
    """Redundant marked place connected only through unit self-loops.

    The place is connected to one or more transitions.  For every transition
    connected to the place there is exactly one regular unit arc in each
    direction (p -> t and t -> p).  Since M0(p) >= 1, the place is permanently
    marked and these self-loop conditions are always satisfied; the place and
    all its incident arcs can therefore be removed.
    """

    place_id: str
    transition_ids: tuple[str, ...]
    construction_arc_ids: tuple[str, ...]

    def node_ids(self) -> set[str]:
        return {self.place_id, *self.transition_ids}

    def arc_ids(self) -> set[str]:
        return set(self.construction_arc_ids)

    def signature(self) -> tuple:
        return self.place_id, self.transition_ids


@dataclass(frozen=True)
class RC2Candidate:
    """Redundant transition connected only through unit self-loops.

    The transition is connected to one or more places.  For every connected
    place there is exactly one regular unit arc in each direction (p -> t and
    t -> p).  Firing the transition therefore leaves the marking unchanged, so
    the transition and all its incident arcs can be removed.
    """

    transition_id: str
    place_ids: tuple[str, ...]
    construction_arc_ids: tuple[str, ...]
    # True only for the classical RC2 case: t is a self-loop on ONE place p
    # and another (kept) transition consumes from p.  Then a live reduced net
    # implies that t is live in the original net.  In the generalized
    # multi-place case t may be dead in the original net while the reduced
    # net is live, so liveness of the reduced net is not conclusive.
    preserves_liveness: bool = False

    def node_ids(self) -> set[str]:
        return {self.transition_id, *self.place_ids}

    def arc_ids(self) -> set[str]:
        return set(self.construction_arc_ids)

    def signature(self) -> tuple:
        return self.transition_id, self.place_ids


# ---------------------------------------------------------------------------
# RA1 - place fusion
# ---------------------------------------------------------------------------

def find_ra1_candidates(net: PetriNet) -> list[RA1Candidate]:
    """Find all RA1 place-fusion constructions in an Untimed PN.

    Structure::

        p1 -> t -> p2

    Conditions:
    - p1 may have several input arcs, but exactly one output arc, p1 -> t;
    - t has exactly one input and exactly one output;
    - p1 -> t and t -> p2 are regular unit arcs (internal arcs, H17);
    - the external arcs of p1 and p2 may have any weight;
    - p1 and p2 are different places.

    p2 may have additional input arcs.  Such a candidate remains reducible, but
    reversibility is not preserved.  ``preferred_ra1_candidates`` implements the
    editor policy of searching reversibility-preserving candidates first.
    """
    if not reduction_supported(net):
        return []

    candidates: list[RA1Candidate] = []

    for p1_id in sorted(net.places):
        p1_outgoing = [
            arc for arc in net.arcs.values()
            if arc.source == p1_id
        ]

        if len(p1_outgoing) != 1:
            continue

        input_arc = p1_outgoing[0]
        if (
            input_arc.arc_type != "regular"
            or int(input_arc.weight) != 1
            or input_arc.target not in net.transitions
        ):
            continue

        transition_id = input_arc.target

        t_incoming = [
            arc for arc in net.arcs.values()
            if arc.target == transition_id
        ]
        if len(t_incoming) != 1 or t_incoming[0].id != input_arc.id:
            continue

        t_outgoing = [
            arc for arc in net.arcs.values()
            if arc.source == transition_id
        ]
        if len(t_outgoing) != 1:
            continue

        output_arc = t_outgoing[0]
        if (
            output_arc.arc_type != "regular"
            or int(output_arc.weight) != 1
            or output_arc.target not in net.places
        ):
            continue

        p2_id = output_arc.target
        if p2_id == p1_id:
            continue

        # H17: the internal arcs p1 -> t -> p2 have weight 1 (checked above); the
        # external arcs of p2 (connections with the rest of the net) may have any
        # weight: they are kept on the fused place.

        additional_p2_inputs = tuple(sorted(
            arc.id
            for arc in net.arcs.values()
            if arc.target == p2_id and arc.id != output_arc.id
        ))

        candidates.append(
            RA1Candidate(
                p1_id=p1_id,
                transition_id=transition_id,
                p2_id=p2_id,
                input_arc_id=input_arc.id,
                output_arc_id=output_arc.id,
                additional_p2_input_arc_ids=additional_p2_inputs,
            )
        )

    return candidates


def preferred_ra1_candidates(net: PetriNet) -> list[RA1Candidate]:
    """Return the RA1 constructions that the UI should offer now.

    Reversibility-preserving RA1 constructions have strict priority.  A
    non-preserving construction is offered only when no preserving RA1
    construction exists anywhere in the current net.
    """
    candidates = find_ra1_candidates(net)
    preserving = [c for c in candidates if c.preserves_reversibility]
    if preserving:
        return preserving
    return [c for c in candidates if not c.preserves_reversibility]


def apply_ra1(net: PetriNet, candidate: RA1Candidate) -> str:
    """Apply RA1, keeping p1 as the identifier of the fused place."""
    current = {
        c.signature(): c
        for c in find_ra1_candidates(net)
    }.get(candidate.signature())

    if current is None:
        raise ValueError("The selected RA1 construction is no longer reducible.")

    p1 = net.places[current.p1_id]
    p2 = net.places[current.p2_id]

    # Transitions that empty q (= p2) and transitions that feed p (= p1).
    drain = sorted(
        arc.target for arc in net.arcs.values()
        if arc.source == current.p2_id and arc.arc_type == "regular"
        and arc.target != current.transition_id
    )
    feed = sorted(
        arc.source for arc in net.arcs.values()
        if arc.target == current.p1_id and arc.arc_type == "regular"
    )
    m0_p1 = int(p1.initial_tokens)
    # t disappears.  If an output of p2 fires afterwards, t fired before (sufficient
    # condition only: tokens may reach p2 and stay there).
    _rename_transition_in_notes(net, current.transition_id, None,
                                fires=_transition_fires(net, current.transition_id), proxy=drain)
    _note(net, rule="RA1", place=current.p1_id, removed_place=current.p2_id,
          transition=current.transition_id, q_only_t=current.preserves_reversibility,
          drain=drain, feed=feed, feed_empty=not feed, m0_p=m0_p1)

    p1.tokens = int(p1.tokens) + int(p2.tokens)
    p1.initial_tokens = int(p1.initial_tokens) + int(p2.initial_tokens)

    # Redirect all non-reduction arcs attached to p2 to the fused place p1.
    for arc in net.arcs.values():
        if arc.id == current.output_arc_id:
            continue
        if arc.source == current.p2_id:
            arc.source = current.p1_id
        if arc.target == current.p2_id:
            arc.target = current.p1_id

    net.arcs.pop(current.input_arc_id, None)
    net.arcs.pop(current.output_arc_id, None)

    net.transitions.pop(current.transition_id, None)
    net.remove_conflict_resolution_sets_containing_transition(current.transition_id)
    net.places.pop(current.p2_id, None)
    merged = {}
    for arc in list(net.arcs.values()):
        if current.p1_id not in (arc.source, arc.target):
            continue
        key = (arc.source, arc.target, arc.arc_type)
        if key in merged:
            kept = merged[key]
            kept.weight += arc.weight
            net.arcs.pop(arc.id)
        else:
            merged[key] = arc

    net.rebuild_transition_structures()
    return current.p1_id


# ---------------------------------------------------------------------------
# RA2 - fusion of series transitions
# ---------------------------------------------------------------------------

def find_ra2_candidates(net: PetriNet) -> list[RA2Candidate]:
    """Find all RA2 (fusion of series transitions) constructions.

    Structure::

        inputs --> t1 --> p --> t2 --> outputs
                    |               \\--> ...
                    \\--> other outputs

    Conditions:
    - Untimed PN;
    - p has exactly one input t1 -> p and one output p -> t2;
    - t2 has exactly one input, p -> t2;
    - all arcs connected to the disappearing place p are regular unit arcs;
    - t1 and t2 are different transitions.

    The intermediate place may contain initial tokens.  If M0(p) > 0,
    application of RA2 first fires t2 exactly M0(p) times, so all initial
    tokens of p are consumed and the corresponding output tokens of t2 are
    added to the initial marking before t1 and t2 are fused.
    """
    if not reduction_supported(net):
        return []

    candidates: list[RA2Candidate] = []

    for place_id in sorted(net.places):
        # p may contain initial tokens.  They are removed by pre-firing t2
        # when the reduction is applied.

        # p disappears, therefore every incident arc must be a unit ordinary arc.
        if not _unit_regular_incident_arcs(net, place_id):
            continue

        p_incoming = [
            arc for arc in net.arcs.values()
            if arc.target == place_id
        ]
        p_outgoing = [
            arc for arc in net.arcs.values()
            if arc.source == place_id
        ]

        if len(p_incoming) != 1 or len(p_outgoing) != 1:
            continue

        t1_p_arc = p_incoming[0]
        p_t2_arc = p_outgoing[0]

        if t1_p_arc.source not in net.transitions:
            continue
        if p_t2_arc.target not in net.transitions:
            continue

        t1_id = t1_p_arc.source
        t2_id = p_t2_arc.target
        if t1_id == t2_id:
            continue

        t2_incoming = [
            arc for arc in net.arcs.values()
            if arc.target == t2_id
        ]
        if len(t2_incoming) != 1 or t2_incoming[0].id != p_t2_arc.id:
            continue

        candidates.append(
            RA2Candidate(
                t1_id=t1_id,
                place_id=place_id,
                t2_id=t2_id,
                t1_place_arc_id=t1_p_arc.id,
                place_t2_arc_id=p_t2_arc.id,
                initial_tokens=int(net.places[place_id].initial_tokens),
            )
        )

    return candidates


def _merge_parallel_arcs_after_ra2(net: PetriNet, transition_id: str):
    """Merge coincident arcs created when t2 outputs are redirected to t1."""
    groups: dict[tuple[str, str, str], list] = {}
    for arc in list(net.arcs.values()):
        if arc.source != transition_id and arc.target != transition_id:
            continue
        key = (arc.source, arc.target, arc.arc_type)
        groups.setdefault(key, []).append(arc)

    for arcs in groups.values():
        if len(arcs) <= 1:
            continue

        arcs = sorted(arcs, key=lambda a: a.id)
        survivor = arcs[0]
        survivor.weight = sum(int(arc.weight) for arc in arcs)

        if not survivor.control_points:
            for arc in arcs[1:]:
                if arc.control_points:
                    survivor.control_points = list(arc.control_points)
                    break

        for redundant in arcs[1:]:
            net.arcs.pop(redundant.id, None)


def _prefire_ra2_output_transition(net: PetriNet, candidate: RA2Candidate) -> int:
    """Consume the initial tokens of RA2's intermediate place through t2.

    Because p -> t2 is a regular unit arc and is the only input of t2, t2 can
    be fired once for every token initially stored in p.  The effect of those
    firings is folded into the initial marking of every regular output place of
    t2 before the structural fusion is performed.

    Returns the number of pre-firings performed.
    """
    place = net.places[candidate.place_id]
    firing_count = max(0, int(place.initial_tokens))

    if firing_count == 0:
        return 0

    # Apply the output effect of firing t2 ``firing_count`` times.  Multiple
    # output arcs to the same place naturally accumulate here.
    for arc in list(net.arcs.values()):
        if (
            arc.source == candidate.t2_id
            and arc.target in net.places
            and arc.arc_type == "regular"
        ):
            produced = firing_count * int(arc.weight)
            output_place = net.places[arc.target]
            output_place.initial_tokens += produced
            output_place.tokens += produced

    # All initial tokens in the intermediate place have now been consumed.
    # The place is deleted immediately afterwards, but keeping the marking
    # internally consistent makes the transformation explicit and testable.
    place.initial_tokens = 0
    place.tokens = max(0, int(place.tokens) - firing_count)

    return firing_count


def apply_ra2(net: PetriNet, candidate: RA2Candidate) -> str:
    """Apply RA2, keeping t1 as the identifier of the fused transition.

    If the intermediate place has initial tokens, t2 is first fired once per
    token.  This consumes the marking of p and transfers the corresponding
    output marking of t2 before the place and t2 are removed.
    """
    current = {
        c.signature(): c
        for c in find_ra2_candidates(net)
    }.get(candidate.signature())

    if current is None:
        raise ValueError("The selected RA2 construction is no longer reducible.")

    # Boundedness of the original requires p to be bounded.  A P-semiflow
    # covering p is a sufficient (structural) certificate.  Without it, t1 may
    # fire repeatedly without t2 and p may grow while the reduced net is bounded.
    try:
        from semiflows import compute_semiflows
        order, vectors = compute_semiflows(net, "P")
        index = order.index(current.place_id)
        covered = any(vector[index] > 0 for vector in vectors)
    except Exception:
        covered = None
    _note(net, rule="RA2", place=current.place_id, t1=current.t1_id,
          transition=current.t2_id, prefired=current.initial_tokens > 0,
          covered=covered)
    _rename_transition_in_notes(net, current.t2_id, current.t1_id)

    _prefire_ra2_output_transition(net, current)

    for arc in net.arcs.values():
        if arc.source == current.t2_id:
            arc.source = current.t1_id

    net.arcs.pop(current.t1_place_arc_id, None)
    net.arcs.pop(current.place_t2_arc_id, None)

    net.places.pop(current.place_id, None)
    net.transitions.pop(current.t2_id, None)
    net.remove_conflict_resolution_sets_containing_transition(current.t2_id)

    _merge_parallel_arcs_after_ra2(net, current.t1_id)

    net.rebuild_transition_structures()
    return current.t1_id


# ---------------------------------------------------------------------------
# RB1 - redundant parallel place
# ---------------------------------------------------------------------------

def _row(net: PetriNet, place_id: str):
    """(Pre row, Post row) of a place as sorted tuples {transition: weight}."""
    pre, post = {}, {}
    for arc in net.arcs.values():
        if arc.source == place_id and arc.target in net.transitions:
            pre[arc.target] = pre.get(arc.target, 0) + int(arc.weight)
        elif arc.target == place_id and arc.source in net.transitions:
            post[arc.source] = post.get(arc.source, 0) + int(arc.weight)
    return tuple(sorted(pre.items())), tuple(sorted(post.items()))


def _column(net: PetriNet, transition_id: str):
    """(Pre column, Post column) of a transition as sorted tuples {place: weight}."""
    pre, post = {}, {}
    for arc in net.arcs.values():
        if arc.target == transition_id and arc.source in net.places:
            pre[arc.source] = pre.get(arc.source, 0) + int(arc.weight)
        elif arc.source == transition_id and arc.target in net.places:
            post[arc.target] = post.get(arc.target, 0) + int(arc.weight)
    return tuple(sorted(pre.items())), tuple(sorted(post.items()))


def _place_parallel_signature(net: PetriNet, place_id: str):
    """Return (Pre row, Post row, arc_ids) of a place (H17: rows with the same weights)."""
    if any(arc.arc_type != "regular" for arc in _incident_arcs(net, place_id)):
        return None
    pre, post = _row(net, place_id)
    arc_ids = tuple(sorted(arc.id for arc in _incident_arcs(net, place_id)))
    return pre, post, arc_ids


def find_rb1_candidates(net: PetriNet) -> list[RB1Candidate]:
    """Find RB1 pairs of structurally parallel places.

    Two places are an RB1 construction when they have the same input-transition
    set and the same output-transition set.  Their incident arcs are ordinary
    unit arcs.  The place with the greater initial marking is redundant and is
    selected for deletion; the place with the lower initial marking is kept.
    Equal markings are resolved deterministically by keeping the first place id.
    """
    if not reduction_supported(net):
        return []

    signatures = {}
    for place_id in sorted(net.places):
        signature = _place_parallel_signature(net, place_id)
        if signature is not None:
            signatures[place_id] = signature

    candidates: list[RB1Candidate] = []

    for first_id, second_id in combinations(sorted(signatures), 2):
        first_sig = signatures[first_id]
        second_sig = signatures[second_id]

        # Compare only preset/postset; arc ids are of course different.
        if first_sig[:2] != second_sig[:2]:
            continue

        # Ignore two completely isolated places; RB1 is intended for an actual
        # parallel construction connected to the net.
        if not first_sig[0] and not first_sig[1]:
            continue

        first_tokens = int(net.places[first_id].initial_tokens)
        # first_sig[0] / [1] are now the weighted Pre and Post rows.
        second_tokens = int(net.places[second_id].initial_tokens)

        if first_tokens < second_tokens:
            keep_id, remove_id = first_id, second_id
        elif second_tokens < first_tokens:
            keep_id, remove_id = second_id, first_id
        else:
            keep_id, remove_id = first_id, second_id

        construction_arc_ids = tuple(sorted(set(first_sig[2] + second_sig[2])))
        candidates.append(
            RB1Candidate(
                keep_place_id=keep_id,
                remove_place_id=remove_id,
                input_transition_ids=tuple(t for t, _ in first_sig[1]),
                output_transition_ids=tuple(t for t, _ in first_sig[0]),
                construction_arc_ids=construction_arc_ids,
            )
        )

    return candidates


def apply_rb1(net: PetriNet, candidate: RB1Candidate) -> tuple[str, str]:
    """Apply RB1 and return ``(kept_place_id, removed_place_id)``."""
    current = {
        c.signature(): c
        for c in find_rb1_candidates(net)
    }.get(candidate.signature())

    if current is None:
        raise ValueError("The selected RB1 construction is no longer reducible.")

    remove_id = current.remove_place_id

    # Remove every arc attached to the redundant place.  No redirection is
    # necessary because the surviving place already has exactly the same preset
    # and postset.
    for arc_id in [
        arc.id for arc in net.arcs.values()
        if arc.source == remove_id or arc.target == remove_id
    ]:
        net.arcs.pop(arc_id, None)

    net.places.pop(remove_id, None)
    net.rebuild_transition_structures()

    return current.keep_place_id, remove_id


# ---------------------------------------------------------------------------
# RB2 - redundant parallel transition
# ---------------------------------------------------------------------------

def _transition_parallel_signature(net: PetriNet, transition_id: str):
    """Return (Pre column, Post column, arc_ids) of a transition (H17: same weights)."""
    incident = [arc for arc in net.arcs.values()
                if arc.source == transition_id or arc.target == transition_id]
    if any(arc.arc_type != "regular" for arc in incident):
        return None
    pre, post = _column(net, transition_id)
    return pre, post, tuple(sorted(arc.id for arc in incident))


def find_rb2_candidates(net: PetriNet) -> list[RB2Candidate]:
    """Find RB2 pairs of structurally parallel transitions.

    Two transitions form an RB2 construction when they have exactly the same
    input places and exactly the same output places, with regular unit arcs.
    One transition can then be deleted.  The first transition id is retained
    deterministically.
    """
    if not reduction_supported(net):
        return []

    signatures = {}
    for transition_id in sorted(net.transitions):
        signature = _transition_parallel_signature(net, transition_id)
        if signature is not None:
            signatures[transition_id] = signature

    candidates: list[RB2Candidate] = []

    for first_id, second_id in combinations(sorted(signatures), 2):
        first_sig = signatures[first_id]
        second_sig = signatures[second_id]

        if first_sig[:2] != second_sig[:2]:
            continue

        # Do not reduce two completely isolated transitions.
        if not first_sig[0] and not first_sig[1]:
            continue

        construction_arc_ids = tuple(sorted(set(first_sig[2] + second_sig[2])))
        candidates.append(
            RB2Candidate(
                keep_transition_id=first_id,
                remove_transition_id=second_id,
                input_place_ids=tuple(p for p, _ in first_sig[0]),
                output_place_ids=tuple(p for p, _ in first_sig[1]),
                construction_arc_ids=construction_arc_ids,
            )
        )

    return candidates


def apply_rb2(net: PetriNet, candidate: RB2Candidate) -> tuple[str, str]:
    """Apply RB2 and return ``(kept_transition_id, removed_transition_id)``."""
    current = {
        c.signature(): c
        for c in find_rb2_candidates(net)
    }.get(candidate.signature())

    if current is None:
        raise ValueError("The selected RB2 construction is no longer reducible.")

    remove_id = current.remove_transition_id

    for arc_id in [
        arc.id for arc in net.arcs.values()
        if arc.source == remove_id or arc.target == remove_id
    ]:
        net.arcs.pop(arc_id, None)

    net.transitions.pop(remove_id, None)
    net.remove_conflict_resolution_sets_containing_transition(remove_id)
    _rename_transition_in_notes(net, remove_id, current.keep_transition_id)
    net.rebuild_transition_structures()

    return current.keep_transition_id, remove_id

# ---------------------------------------------------------------------------
# RC1 - redundant marked self-loop place
# ---------------------------------------------------------------------------

def find_rc1_candidates(net: PetriNet) -> list[RC1Candidate]:
    """Find generalized RC1 places that can be removed.

    A place ``p`` is an RC1 candidate when:

    - the net is an Untimed PN;
    - ``p`` is connected to at least one transition, only through regular arcs;
    - for every connected transition ``t``: Pre[p,t] = Post[p,t] (balanced
      self-loop, any weight, H17);
    - ``M0(p) >= max_t Pre[p,t]``.

    The marking of ``p`` is constant and covers every weight, so the place never
    constrains the reachable markings of the remaining net.
    """
    if not reduction_supported(net):
        return []

    candidates: list[RC1Candidate] = []

    for place_id in sorted(net.places):
        place = net.places[place_id]
        if int(place.initial_tokens) < 1:
            continue

        incident = _incident_arcs(net, place_id)
        if not incident:
            continue

        # H17: balanced self-loops Pre[p,t] = Post[p,t] for every connected t,
        # and a constant marking that covers every weight: M0(p) >= max Pre[p,t].
        if any(arc.arc_type != "regular" for arc in incident):
            continue
        pre, post = _row(net, place_id)
        if not pre or pre != post or int(place.initial_tokens) < max(w for _, w in pre):
            continue
        connected_in = {t for t, _ in pre}
        incoming_by_transition = {}
        outgoing_by_transition = {}
        for arc in incident:
            (incoming_by_transition if arc.target == place_id else outgoing_by_transition)[arc.id] = arc.id

        transition_ids = tuple(sorted(connected_in))
        construction_arc_ids = tuple(sorted(
            list(incoming_by_transition.values())
            + list(outgoing_by_transition.values())
        ))

        candidates.append(
            RC1Candidate(
                place_id=place_id,
                transition_ids=transition_ids,
                construction_arc_ids=construction_arc_ids,
            )
        )

    return candidates


def apply_rc1(net: PetriNet, candidate: RC1Candidate) -> str:
    """Apply generalized RC1 and return the removed place identifier."""
    current = {
        c.signature(): c
        for c in find_rc1_candidates(net)
    }.get(candidate.signature())

    if current is None:
        raise ValueError("The selected RC1 construction is no longer reducible.")

    # Detection guarantees that these are all arcs incident to the place.
    for arc_id in current.construction_arc_ids:
        net.arcs.pop(arc_id, None)

    net.places.pop(current.place_id, None)
    net.rebuild_transition_structures()

    return current.place_id


# ---------------------------------------------------------------------------
# RC2 - redundant self-loop transition
# ---------------------------------------------------------------------------

def find_rc2_candidates(net: PetriNet) -> list[RC2Candidate]:
    """Find generalized RC2 transitions that can be removed.

    A transition ``t`` is an RC2 candidate when:

    - the net is an Untimed PN;
    - ``t`` is connected to at least one place;
    - every arc incident to ``t`` is a regular unit arc;
    - for every connected place ``p`` there is exactly one arc ``p -> t`` and
      exactly one arc ``t -> p``;
    - there are no other arcs incident to ``t``.

    Thus firing ``t`` consumes and returns one token in every connected place,
    leaving the marking unchanged.
    """
    if not reduction_supported(net):
        return []

    candidates: list[RC2Candidate] = []

    for transition_id in sorted(net.transitions):
        incident = [
            arc for arc in net.arcs.values()
            if arc.source == transition_id or arc.target == transition_id
        ]
        if not incident:
            continue

        incoming_by_place: dict[str, str] = {}
        outgoing_by_place: dict[str, str] = {}
        valid = True

        for arc in incident:
            if arc.arc_type != "regular" or int(arc.weight) != 1:
                valid = False
                break

            if arc.target == transition_id:
                place_id = arc.source
                if place_id not in net.places:
                    valid = False
                    break
                # Exactly one p -> t arc for each connected place.
                if place_id in incoming_by_place:
                    valid = False
                    break
                incoming_by_place[place_id] = arc.id

            elif arc.source == transition_id:
                place_id = arc.target
                if place_id not in net.places:
                    valid = False
                    break
                # Exactly one t -> p arc for each connected place.
                if place_id in outgoing_by_place:
                    valid = False
                    break
                outgoing_by_place[place_id] = arc.id

            else:
                valid = False
                break

        if not valid:
            continue

        connected_in = set(incoming_by_place)
        connected_out = set(outgoing_by_place)
        if not connected_in or connected_in != connected_out:
            continue

        place_ids = tuple(sorted(connected_in))
        construction_arc_ids = tuple(sorted(
            list(incoming_by_place.values())
            + list(outgoing_by_place.values())
        ))

        preserves_liveness = len(place_ids) == 1 and any(
            arc.arc_type == "regular"
            and arc.source == place_ids[0]
            and arc.target in net.transitions
            and arc.target != transition_id
            for arc in net.arcs.values()
        )

        candidates.append(
            RC2Candidate(
                transition_id=transition_id,
                place_ids=place_ids,
                construction_arc_ids=construction_arc_ids,
                preserves_liveness=preserves_liveness,
            )
        )

    return candidates


def apply_rc2(net: PetriNet, candidate: RC2Candidate) -> str:
    """Apply generalized RC2 and return the removed transition identifier."""
    current = {
        c.signature(): c
        for c in find_rc2_candidates(net)
    }.get(candidate.signature())

    if current is None:
        raise ValueError("The selected RC2 construction is no longer reducible.")

    # Firability of t must be checked on the net before its arcs are removed.
    fires = _transition_fires(net, current.transition_id)

    # Detection guarantees that these are all arcs incident to the transition.
    for arc_id in current.construction_arc_ids:
        net.arcs.pop(arc_id, None)

    if not current.preserves_liveness:
        _note(net, rule="RC2", transition=current.transition_id)
    _rename_transition_in_notes(net, current.transition_id, None, fires=fires)
    net.transitions.pop(current.transition_id, None)
    net.remove_conflict_resolution_sets_containing_transition(current.transition_id)
    net.rebuild_transition_structures()

    return current.transition_id

