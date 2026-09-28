# reduction.py

from dataclasses import dataclass
from itertools import combinations

from petriNet import PetriNet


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
        # Reversibility is preserved only when t -> p2 is the only input arc
        # of p2.  Other output arcs of p2 do not alter this RA1 condition.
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
    - p1 -> t and t -> p2 are regular unit arcs;
    - all arcs connected to the disappearing place p2 are regular unit arcs;
    - p1 and p2 are different places.

    p2 may have additional input arcs.  Such a candidate remains reducible, but
    reversibility is not preserved.  ``preferred_ra1_candidates`` implements the
    editor policy of searching reversibility-preserving candidates first.
    """
    if not net.is_untimed():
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

        # Global convention for all reduction rules: every arc connected to a
        # place that disappears in the reduction has unit weight.
        if not _unit_regular_incident_arcs(net, p2_id):
            continue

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
    if not net.is_untimed():
        return []

    candidates: list[RA2Candidate] = []

    for place_id in sorted(net.places):
        place = net.places[place_id]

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

def _place_parallel_signature(net: PetriNet, place_id: str):
    """Return (preset, postset, arc_ids) for a simple ordinary place.

    A signature is returned only when each adjacent transition is connected by
    exactly one regular unit arc.  This avoids treating parallel unit arcs as a
    hidden arc of weight greater than one.
    """
    incoming = [arc for arc in net.arcs.values() if arc.target == place_id]
    outgoing = [arc for arc in net.arcs.values() if arc.source == place_id]

    if not _unit_regular_incident_arcs(net, place_id):
        return None

    if any(arc.source not in net.transitions for arc in incoming):
        return None
    if any(arc.target not in net.transitions for arc in outgoing):
        return None

    input_transitions = [arc.source for arc in incoming]
    output_transitions = [arc.target for arc in outgoing]

    # A repeated endpoint would represent multiplicity > 1 even though each
    # graphical arc has weight 1, so it is not an RB1 ordinary-net construction.
    if len(set(input_transitions)) != len(input_transitions):
        return None
    if len(set(output_transitions)) != len(output_transitions):
        return None

    return (
        tuple(sorted(input_transitions)),
        tuple(sorted(output_transitions)),
        tuple(sorted(arc.id for arc in incoming + outgoing)),
    )


def find_rb1_candidates(net: PetriNet) -> list[RB1Candidate]:
    """Find RB1 pairs of structurally parallel places.

    Two places are an RB1 construction when they have the same input-transition
    set and the same output-transition set.  Their incident arcs are ordinary
    unit arcs.  The place with the greater initial marking is redundant and is
    selected for deletion; the place with the lower initial marking is kept.
    Equal markings are resolved deterministically by keeping the first place id.
    """
    if not net.is_untimed():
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
                input_transition_ids=first_sig[0],
                output_transition_ids=first_sig[1],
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
    """Return (preset, postset, arc_ids) for an RB2 transition.

    Each adjacent place must be connected by exactly one ordinary arc of
    weight 1.  Repeated endpoints are rejected because they would represent
    multiplicity greater than one even if each graphical arc had weight 1.
    """
    incoming = [arc for arc in net.arcs.values() if arc.target == transition_id]
    outgoing = [arc for arc in net.arcs.values() if arc.source == transition_id]

    incident = incoming + outgoing
    if any(arc.arc_type != "regular" or int(arc.weight) != 1 for arc in incident):
        return None

    if any(arc.source not in net.places for arc in incoming):
        return None
    if any(arc.target not in net.places for arc in outgoing):
        return None

    input_places = [arc.source for arc in incoming]
    output_places = [arc.target for arc in outgoing]

    if len(set(input_places)) != len(input_places):
        return None
    if len(set(output_places)) != len(output_places):
        return None

    return (
        tuple(sorted(input_places)),
        tuple(sorted(output_places)),
        tuple(sorted(arc.id for arc in incident)),
    )


def find_rb2_candidates(net: PetriNet) -> list[RB2Candidate]:
    """Find RB2 pairs of structurally parallel transitions.

    Two transitions form an RB2 construction when they have exactly the same
    input places and exactly the same output places, with regular unit arcs.
    One transition can then be deleted.  The first transition id is retained
    deterministically.
    """
    if not net.is_untimed():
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
                input_place_ids=first_sig[0],
                output_place_ids=first_sig[1],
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
    net.rebuild_transition_structures()

    return current.keep_transition_id, remove_id

# ---------------------------------------------------------------------------
# RC1 - redundant marked self-loop place
# ---------------------------------------------------------------------------

def find_rc1_candidates(net: PetriNet) -> list[RC1Candidate]:
    """Find generalized RC1 places that can be removed.

    A place ``p`` is an RC1 candidate when:

    - the net is an Untimed PN;
    - ``M0(p) >= 1``;
    - ``p`` is connected to at least one transition;
    - every arc incident to ``p`` is a regular unit arc;
    - for every connected transition ``t`` there is exactly one arc ``p -> t``
      and exactly one arc ``t -> p``;
    - there are no other arcs incident to ``p``.

    Hence all transitions connected to ``p`` consume one token from ``p`` and
    immediately return one token to ``p``.  Starting with at least one token,
    the place never constrains the reachable markings of the remaining net.
    """
    if not net.is_untimed():
        return []

    candidates: list[RC1Candidate] = []

    for place_id in sorted(net.places):
        place = net.places[place_id]
        if int(place.initial_tokens) < 1:
            continue

        incident = _incident_arcs(net, place_id)
        if not incident:
            continue

        # RC1 uses only ordinary unit arcs.  This also enforces the general
        # unit-weight convention for every arc attached to a removed place.
        if not _unit_regular_incident_arcs(net, place_id):
            continue

        incoming_by_transition: dict[str, str] = {}
        outgoing_by_transition: dict[str, str] = {}
        valid = True

        for arc in incident:
            if arc.target == place_id:
                transition_id = arc.source
                if transition_id not in net.transitions:
                    valid = False
                    break
                # Exactly one t -> p arc for each connected transition.
                if transition_id in incoming_by_transition:
                    valid = False
                    break
                incoming_by_transition[transition_id] = arc.id

            elif arc.source == place_id:
                transition_id = arc.target
                if transition_id not in net.transitions:
                    valid = False
                    break
                # Exactly one p -> t arc for each connected transition.
                if transition_id in outgoing_by_transition:
                    valid = False
                    break
                outgoing_by_transition[transition_id] = arc.id

            else:
                valid = False
                break

        if not valid:
            continue

        connected_in = set(incoming_by_transition)
        connected_out = set(outgoing_by_transition)
        if not connected_in or connected_in != connected_out:
            continue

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
    if not net.is_untimed():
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

        candidates.append(
            RC2Candidate(
                transition_id=transition_id,
                place_ids=place_ids,
                construction_arc_ids=construction_arc_ids,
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

    # Detection guarantees that these are all arcs incident to the transition.
    for arc_id in current.construction_arc_ids:
        net.arcs.pop(arc_id, None)

    net.transitions.pop(current.transition_id, None)
    net.remove_conflict_resolution_sets_containing_transition(current.transition_id)
    net.rebuild_transition_structures()

    return current.transition_id

