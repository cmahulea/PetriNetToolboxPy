# pnmlIO.py

import xml.etree.ElementTree as ET

from petriNet import PetriNet, Place, Transition, Arc, ConflictResolutionSet, PETRI_NET_TYPES

PNML_NS = "http://www.pnml.org/version-2009/grammar/pnml"
PTNET_TYPE = "http://www.pnml.org/version-2009/grammar/ptnet"
TOOL_NAME = "PythonPetriNetEditor"
TOOL_VERSION = "1.0"

ET.register_namespace("", PNML_NS)


def qname(tag: str) -> str:
    return f"{{{PNML_NS}}}{tag}"


def local_name(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def child(element, name: str):
    for c in element:
        if local_name(c.tag) == name:
            return c
    return None


def children(element, name: str):
    return [c for c in element if local_name(c.tag) == name]


def child_text(element, *path, default=""):
    current = element

    for name in path:
        current = child(current, name)
        if current is None:
            return default

    return current.text if current.text is not None else default


def add_text_element(parent, name: str, text_value):
    element = ET.SubElement(parent, qname(name))
    text = ET.SubElement(element, qname("text"))
    text.text = str(text_value)
    return element


def add_node_name(parent, node):
    """Persist the name and optional label offset (relative to its node)."""
    name = add_text_element(parent, "name", node.name)
    if node.label_position is not None:
        graphics = ET.SubElement(name, qname("graphics"))
        x, y = node.label_position
        ET.SubElement(graphics, qname("offset"), {"x": str(x), "y": str(y)})


def read_node_name(parent, node_id):
    """Distinguish a missing name from an explicitly empty label."""
    name = child(parent, "name")
    if name is None:
        return node_id, None
    text = child(name, "text")
    label = node_id if text is None else (text.text or "")
    graphics = child(name, "graphics")
    offset = child(graphics, "offset") if graphics is not None else None
    position = None
    if offset is not None:
        position = (parse_float(offset.get("x")), parse_float(offset.get("y")))
    return label, position


def add_toolspecific(parent):
    return ET.SubElement(
        parent,
        qname("toolspecific"),
        {
            "tool": TOOL_NAME,
            "version": TOOL_VERSION,
        },
    )


def add_simple_text(parent, name: str, value):
    element = ET.SubElement(parent, qname(name))
    element.text = str(value)
    return element


def parse_float(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def parse_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def save_pnml(net: PetriNet, filename: str):
    """
    Saves the current Petri net in PNML/XML format.

    Standard PNML elements are used for:
    - places;
    - transitions;
    - arcs;
    - names;
    - initial markings;
    - arc inscriptions;
    - graphical positions.

    Editor-specific information is stored in toolspecific elements.
    """
    root = ET.Element(qname("pnml"))

    net_element = ET.SubElement(
        root,
        qname("net"),
        {
            "id": "net1",
            "type": PTNET_TYPE,
        },
    )

    net_tool = add_toolspecific(net_element)
    add_simple_text(net_tool, "netType", net.net_type)
    for tag, variables in [("inputVariables", net.input_variables), ("outputVariables", net.output_variables)]:
        container = ET.SubElement(net_tool, qname(tag))
        for name in variables:
            add_simple_text(container, "variable", name)

    conflicts_el = ET.SubElement(net_tool, qname("conflictResolutions"))

    for conflict_set in net.conflict_resolution_sets.values():
        conflict_el = ET.SubElement(
            conflicts_el,
            qname("conflictResolution"),
            {
                "id": conflict_set.id,
                "name": conflict_set.name,
                "type": conflict_set.resolution_type,
            },
        )

        for transition_id in conflict_set.transition_ids:
            attributes = {
                "id": transition_id,
            }

            if conflict_set.resolution_type == "probability":
                attributes["probability"] = str(
                    conflict_set.probabilities.get(transition_id, 0.0)
                )

            elif conflict_set.resolution_type == "priority":
                attributes["priority"] = str(
                    conflict_set.priorities.get(transition_id, 0)
                )

            ET.SubElement(conflict_el, qname("transitionRef"), attributes)

    page = ET.SubElement(net_element, qname("page"), {"id": "page1"})

    # Places
    for place in net.places.values():
        place_el = ET.SubElement(page, qname("place"), {"id": place.id})

        add_node_name(place_el, place)

        graphics = ET.SubElement(place_el, qname("graphics"))
        ET.SubElement(
            graphics,
            qname("position"),
            {
                "x": str(place.x),
                "y": str(place.y),
            },
        )

        add_text_element(place_el, "initialMarking", place.initial_tokens)

        ts = add_toolspecific(place_el)
        add_simple_text(ts, "timeDistribution", place.time_distribution)
        add_simple_text(ts, "meanTime", place.mean_time)
        add_simple_text(ts, "outputFunction", place.output_function)
        add_simple_text(ts, "labelVisible", str(place.label_visible).lower())

    # Transitions
    for transition in net.transitions.values():
        transition_el = ET.SubElement(
            page,
            qname("transition"),
            {"id": transition.id},
        )

        add_node_name(transition_el, transition)

        graphics = ET.SubElement(transition_el, qname("graphics"))
        ET.SubElement(
            graphics,
            qname("position"),
            {
                "x": str(transition.x),
                "y": str(transition.y),
            },
        )

        ts = add_toolspecific(transition_el)
        add_simple_text(ts, "orientation", transition.orientation)
        add_simple_text(ts, "guard", transition.guard)
        add_simple_text(ts, "labelVisible", str(transition.label_visible).lower())
        add_simple_text(ts, "timeDistribution", transition.time_distribution)
        add_simple_text(ts, "meanTime", transition.mean_time)
        add_simple_text(ts, "minTime", transition.min_time)
        add_simple_text(
            ts,
            "maxTime",
            "inf" if transition.max_time is None else transition.max_time,
        )

    # Arcs
    for arc in net.arcs.values():
        arc_el = ET.SubElement(
            page,
            qname("arc"),
            {
                "id": arc.id,
                "source": arc.source,
                "target": arc.target,
            },
        )

        add_text_element(arc_el, "inscription", arc.weight)

        ts = add_toolspecific(arc_el)
        add_simple_text(ts, "arcType", arc.arc_type)

        if len(arc.control_points) == 2:
            control_points_el = ET.SubElement(ts, qname("controlPoints"))
            for x, y in arc.control_points:
                ET.SubElement(
                    control_points_el,
                    qname("point"),
                    {"x": str(x), "y": str(y)},
                )

    tree = ET.ElementTree(root)
    ET.indent(tree, space="    ")

    filename = str(filename)
    tree.write(filename, encoding="utf-8", xml_declaration=True)


def load_pnml(filename: str) -> PetriNet:
    """
    Loads a Petri net from a PNML/XML file.
    """
    tree = ET.parse(filename)
    root = tree.getroot()

    net = PetriNet()

    net_el = None
    for element in root.iter():
        if local_name(element.tag) == "net":
            net_el = element
            break

    if net_el is None:
        raise ValueError("Invalid PNML file: no <net> element found.")

    net_tool = child(net_el, "toolspecific")
    if net_tool is not None:
        net_type = child_text(net_tool, "netType", default="Untimed PN")
        if net_type in PETRI_NET_TYPES:
            net.net_type = net_type
        for tag, attribute in [("inputVariables", "input_variables"), ("outputVariables", "output_variables")]:
            container = child(net_tool, tag)
            if container is not None:
                setattr(net, attribute, [v.text or "" for v in children(container, "variable")])

    page = child(net_el, "page")
    if page is None:
        raise ValueError("Invalid PNML file: no <page> element found.")

    # Places
    for place_el in children(page, "place"):
        place_id = place_el.attrib.get("id")
        if not place_id:
            continue

        name, label_position = read_node_name(place_el, place_id)

        marking_text = child_text(place_el, "initialMarking", "text", default="0")
        initial_tokens = parse_int(marking_text, default=0)

        x = 0.0
        y = 0.0

        graphics = child(place_el, "graphics")
        if graphics is not None:
            position = child(graphics, "position")
            if position is not None:
                x = parse_float(position.attrib.get("x"), 0.0)
                y = parse_float(position.attrib.get("y"), 0.0)

        time_distribution = "untimed"
        mean_time = 0.0

        ts = child(place_el, "toolspecific")
        if ts is not None:
            time_distribution = child_text(ts, "timeDistribution", default="untimed")
            mean_time = parse_float(child_text(ts, "meanTime", default="0.0"), 0.0)

        net.places[place_id] = Place(
            id=place_id,
            name=name,
            label_position=label_position,
            label_visible=ts is None or child_text(ts, "labelVisible", default="true").lower() != "false",
            tokens=initial_tokens,
            initial_tokens=initial_tokens,
            x=x,
            y=y,
            time_distribution=time_distribution,
            mean_time=mean_time,
            output_function=child_text(ts, "outputFunction", default="") if ts is not None else "",
        )

    # Transitions
    for transition_el in children(page, "transition"):
        transition_id = transition_el.attrib.get("id")
        if not transition_id:
            continue

        name, label_position = read_node_name(transition_el, transition_id)

        x = 0.0
        y = 0.0

        graphics = child(transition_el, "graphics")
        if graphics is not None:
            position = child(graphics, "position")
            if position is not None:
                x = parse_float(position.attrib.get("x"), 0.0)
                y = parse_float(position.attrib.get("y"), 0.0)

        orientation = "vertical"
        time_distribution = "untimed"
        mean_time = 0.0
        min_time = 0.0
        max_time = None

        ts = child(transition_el, "toolspecific")
        if ts is not None:
            orientation = child_text(ts, "orientation", default="vertical")
            time_distribution = child_text(ts, "timeDistribution", default="untimed")
            mean_time = parse_float(child_text(ts, "meanTime", default="0.0"), 0.0)
            min_time = parse_float(child_text(ts, "minTime", default="0.0"), 0.0)

            max_text = child_text(ts, "maxTime", default="inf")
            if max_text != "inf":
                max_time = parse_float(max_text, default=None)

        net.transitions[transition_id] = Transition(
            id=transition_id,
            name=name,
            label_position=label_position,
            label_visible=ts is None or child_text(ts, "labelVisible", default="true").lower() != "false",
            x=x,
            y=y,
            orientation=orientation,
            time_distribution=time_distribution,
            mean_time=mean_time,
            min_time=min_time,
            max_time=max_time,
            guard=child_text(ts, "guard", default="TRUE") if ts is not None else "TRUE",
        )

    # Arcs
    for arc_el in children(page, "arc"):
        arc_id = arc_el.attrib.get("id")
        source = arc_el.attrib.get("source")
        target = arc_el.attrib.get("target")

        if not arc_id or not source or not target:
            continue

        weight_text = child_text(arc_el, "inscription", "text", default="1")
        weight = parse_int(weight_text, default=1)

        arc_type = "regular"
        control_points = []
        ts = child(arc_el, "toolspecific")
        if ts is not None:
            arc_type = child_text(ts, "arcType", default="regular")
            control_points_el = child(ts, "controlPoints")
            if control_points_el is not None:
                for point_el in children(control_points_el, "point")[:2]:
                    control_points.append((
                        parse_float(point_el.attrib.get("x"), 0.0),
                        parse_float(point_el.attrib.get("y"), 0.0),
                    ))
            if len(control_points) != 2:
                control_points = []

        net._validate_arc(source, target, weight, arc_type)
        net.arcs[arc_id] = Arc(
            id=arc_id,
            source=source,
            target=target,
            weight=weight,
            arc_type=arc_type,
            control_points=control_points,
        )

    net._place_counter = PetriNet._max_counter(net.places.keys(), "p")
    net._transition_counter = PetriNet._max_counter(net.transitions.keys(), "t")
    net._arc_counter = PetriNet._max_counter(net.arcs.keys(), "a")

    conflict_sets = []

    if net_tool is not None:
        conflicts_el = child(net_tool, "conflictResolutions")

        if conflicts_el is not None:
            for conflict_el in children(conflicts_el, "conflictResolution"):
                conflict_id = conflict_el.attrib.get("id", "")
                name = conflict_el.attrib.get("name", conflict_id)
                resolution_type = conflict_el.attrib.get("type", "probability")

                transition_ids = []
                probabilities = {}
                priorities = {}

                for transition_ref in children(conflict_el, "transitionRef"):
                    transition_id = transition_ref.attrib.get("id")

                    if not transition_id:
                        continue

                    transition_ids.append(transition_id)

                    if resolution_type == "probability":
                        probabilities[transition_id] = parse_float(
                            transition_ref.attrib.get("probability"),
                            0.0,
                        )

                    elif resolution_type == "priority":
                        priorities[transition_id] = parse_int(
                            transition_ref.attrib.get("priority"),
                            0,
                        )

                if conflict_id:
                    conflict_sets.append(
                        ConflictResolutionSet(
                            id=conflict_id,
                            name=name,
                            transition_ids=transition_ids,
                            resolution_type=resolution_type,
                            probabilities=probabilities,
                            priorities=priorities,
                        )
                    )

    try:
        net.set_conflict_resolution_sets(conflict_sets)
    except ValueError as error:
        raise ValueError(f"Invalid conflict resolution in PNML: {error}") from error

    net.rebuild_transition_structures()

    return net