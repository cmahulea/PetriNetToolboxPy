"""Boolean interpreted Petri nets and ST export (TIA Portal SCL or IEC 61131-3), H19 semantics.
No arbitrary Python/ST fragments are evaluated or pasted into generated code.
"""
import re
from dataclasses import dataclass

from petriNet import sorted_ids

NAME = re.compile(r'[A-Za-z][A-Za-z0-9_]*\Z')
MAX_MARKING = 32767  # IEC 61131-3 signed INT; markings are nonnegative.
RESERVED = set('TRUE FALSE AND OR XOR NOT MOD IF THEN ELSE ELSIF END_IF CASE OF END_CASE FOR TO BY DO END_FOR WHILE END_WHILE REPEAT UNTIL END_REPEAT RETURN EXIT CONTINUE PROGRAM END_PROGRAM FUNCTION END_FUNCTION FUNCTION_BLOCK END_FUNCTION_BLOCK VAR VAR_INPUT VAR_OUTPUT VAR_IN_OUT VAR_TEMP VAR_GLOBAL VAR_EXTERNAL END_VAR CONSTANT RETAIN NON_RETAIN AT BOOL BYTE WORD DWORD LWORD SINT INT DINT LINT USINT UINT UDINT ULINT REAL LREAL TIME DATE TOD DT STRING WSTRING ARRAY STRUCT END_STRUCT TYPE END_TYPE EN ENO CONFIGURATION RESOURCE TASK WITH END_CONFIGURATION END_RESOURCE ACTION END_ACTION METHOD END_METHOD PROPERTY END_PROPERTY NAMESPACE END_NAMESPACE THIS SUPER REF_TO NULL STEP END_STEP TRANSITION END_TRANSITION INITIAL_STEP INTERVAL INT_TO_BOOL'.split())


def validate_io(inputs, outputs):
    seen = set()
    for name in [*inputs,*outputs]:
        u = name.upper()
        if not NAME.fullmatch(name) or u in RESERVED or u.startswith('PN_') or u in seen:
            raise ValueError(f'Invalid, reserved or duplicate IEC identifier: {name!r}. Prefix PN_ is reserved.')
        seen.add(u)


class BooleanExpression:
    """Recursive descent for NOT, AND, XOR, OR, parentheses, BOOL constants."""
    def __init__(self, expression, inputs):
        self.names = {n.upper():n for n in inputs}
        self.tokens = []
        for m in re.finditer(r'\s+|[A-Za-z][A-Za-z0-9_]*|[()]|.',expression.strip()):
            if not m.group().isspace():
                self.tokens.append(m.group())
        self.i = 0
        self.tree = self.parse_or()
        if self.i != len(self.tokens):
            raise ValueError(f'Unexpected token {self.tokens[self.i]!r} in {expression!r}.')

    def take(self, token):
        if self.i < len(self.tokens) and self.tokens[self.i].upper() == token:
            self.i += 1
            return True
        return False

    def binary(self, parser, op):
        left = parser()
        while self.take(op):
            left = (op,left,parser())
        return left

    def parse_or(self): return self.binary(self.parse_xor,'OR')
    def parse_xor(self): return self.binary(self.parse_and,'XOR')
    def parse_and(self): return self.binary(self.parse_atom,'AND')

    def parse_atom(self):
        if self.take('NOT'): return ('NOT',self.parse_atom())
        if self.take('('):
            node = self.parse_or()
            if not self.take(')'): raise ValueError('Missing closing parenthesis.')
            return node
        if self.i >= len(self.tokens): raise ValueError('Expected BOOL expression.')
        token = self.tokens[self.i].upper(); self.i += 1
        if token in ('TRUE','FALSE'): return (token,)
        if token in self.names: return ('VAR',self.names[token])
        raise ValueError(f'Unknown input or invalid token: {token}.')

    def st(self, prefix=''):
        """ST text of the expression; prefix='#' for TIA Portal local names."""
        def fmt(n):
            if n[0]=='VAR': return prefix + n[1]
            if len(n)==1: return n[0]
            if n[0]=='NOT': return f'(NOT {fmt(n[1])})'
            return f'({fmt(n[1])} {n[0]} {fmt(n[2])})'
        return fmt(self.tree)

    def evaluate(self, values):
        values={k.upper():bool(v) for k,v in values.items()}
        def ev(n):
            op=n[0]
            if op=='VAR': return values[n[1].upper()]
            if op=='TRUE': return True
            if op=='FALSE': return False
            if op=='NOT': return not ev(n[1])
            a,b=ev(n[1]),ev(n[2])
            return {'AND':a and b,'OR':a or b,'XOR':a != b}[op]
        return ev(self.tree)


def normalize_functions(text, inputs, outputs):
    """One assignment per line; RHS can be a BOOL expression of inputs.
    A bare output name means that output is TRUE when the place is marked.
    """
    result = {}
    names = {n.upper():n for n in outputs}
    for line in text.splitlines():
        line=line.strip().rstrip(';').strip()
        if not line: continue
        lhs,sep,rhs=line.partition(':=')
        name=names.get(lhs.strip().upper())
        if name is None or name in result: raise ValueError(f'Unknown or repeated output: {lhs.strip()}')
        result[name]=BooleanExpression(rhs.strip() if sep else 'TRUE',inputs).st()
    return result


def compile_model(net):
    if not net.is_interpreted(): raise ValueError('Select Interpreted PN first.')
    validate_io(net.input_variables,net.output_variables)
    if not net.places or not net.transitions: raise ValueError('At least one place and transition are required.')
    if net.conflict_resolution_sets:
        raise ValueError('Explicit probabilistic/priority conflict sets are not supported in interpreted execution. Remove them or use an ordinary PN. ST uses a deterministic fixed transition order.')
    net.rebuild_transition_structures()
    guards={t: BooleanExpression(v.guard or 'TRUE',net.input_variables) for t,v in net.transitions.items()}
    funcs={p:normalize_functions(v.output_function,net.input_variables,net.output_variables) for p,v in net.places.items()}
    if any(not isinstance(p.initial_tokens,int) or not 0<=p.initial_tokens<=MAX_MARKING for p in net.places.values()):
        raise ValueError('Initial marking outside nonnegative INT range (0..32767).')
    for a in net.arcs.values():
        net._validate_arc(a.source,a.target,a.weight,a.arc_type)
        if not isinstance(a.weight,int) or a.weight>MAX_MARKING: raise ValueError('Arc weight outside INT range (1..32767).')
    for t in net.transitions:
        s=net.transition_structure(t)
        if any(v>MAX_MARKING for group in (s.regular_inputs,s.regular_outputs,s.reading_inputs,s.inhibitor_inputs) for v in group.values()):
            raise ValueError('Aggregated arc weight outside INT range (1..32767).')
    return guards,funcs


@dataclass(frozen=True)
class TransitionPlan:
    transition_id: str
    guard: BooleanExpression
    minimum: tuple      # tokens required in PN_Libre: max(Pre, reading weight)
    consume: tuple      # Pre: tokens reserved in PN_Libre when the transition fires
    inhibitor: tuple    # inhibitor weight (None = no inhibitor arc), tested on PN_M
    delta: tuple        # C = Post - Pre


def transition_plans(net, places, guards):
    """One common firing specification for the simulator and the ST generator.

    Transitions are taken in natural identifier order (t1, t2, ..., t10): this
    order is the priority used inside one PLC cycle (H19).
    """
    plans = []
    for t in sorted_ids(net.transitions):
        structure = net.transition_structure(t)
        minimum = tuple(max(structure.regular_inputs.get(p, 0),
                            structure.reading_inputs.get(p, 0)) for p in places)
        consume = tuple(structure.regular_inputs.get(p, 0) for p in places)
        inhibitor = tuple(structure.inhibitor_inputs.get(p) for p in places)
        delta = tuple(structure.regular_outputs.get(p, 0) -
                      structure.regular_inputs.get(p, 0) for p in places)
        plans.append(TransitionPlan(t, guards[t], minimum, consume, inhibitor, delta))
    return plans


class InterpretedSimulator:
    """Deterministic PLC-cycle emulator, independent of Qt and of the editor marking.

    Semantics of one cycle (course H19, "Redes de Petri en ST"):
      1. PN_Libre := marking at the start of the cycle (tokens not yet reserved).
      2. Transitions are visited once, in fixed order.  A transition fires if its
         condition is TRUE and PN_Libre covers Pre (and the reading weights);
         inhibitor arcs are tested on the current marking.  Firing reserves Pre
         in PN_Libre and adds C = Post - Pre to the marking.
      3. Tokens created in this cycle are not in PN_Libre: they wait for the next
         cycle.  Several non-conflicting transitions can fire in the same cycle;
         in a conflict the transition that comes first in the order wins.
      4. Outputs are computed from the new marking.
    The transitions fired in one cycle, taken in loop order, always form a firing
    sequence of the net, so the PLC only visits reachable markings.
    """
    def __init__(self, net):
        guards, funcs = compile_model(net)
        self.place_ids = sorted_ids(net.places)
        self.plans = transition_plans(net, self.place_ids, guards)
        self.initial_marking = [net.places[p].initial_tokens for p in self.place_ids]
        self.input_names = list(net.input_variables)
        self.output_names = list(net.output_variables)
        self.functions = [{o: BooleanExpression(expr, self.input_names)
                           for o, expr in funcs[p].items()} for p in self.place_ids]
        self.reset()

    def reset(self):
        self.marking = self.initial_marking.copy()
        self.inputs = dict.fromkeys(self.input_names, False)
        self.firing_counts = {plan.transition_id: 0 for plan in self.plans}
        self.scan_count = 0
        self.last_fired = ()

    def set_input(self, name, value):
        if name not in self.inputs:
            raise ValueError(f'Unknown input: {name}')
        self.inputs[name] = bool(value)

    def _fires(self, plan, free):
        return (plan.guard.evaluate(self.inputs)
                and all(f >= w for f, w in zip(free, plan.minimum))
                and all(w is None or m < w for m, w in zip(self.marking, plan.inhibitor)))

    def scan(self, reset=False):
        """Execute one PLC cycle. Return the tuple of transitions fired, in order.

        reset=True emulates PN_Reset: no firing and the marking is loaded with m0.
        """
        self.scan_count += 1
        if reset:
            self.marking = self.initial_marking.copy()
            self.last_fired = ()
            return self.last_fired
        free = list(self.marking)
        fired = []
        for plan in self.plans:
            if self._fires(plan, free):
                free = [f - c for f, c in zip(free, plan.consume)]
                self.marking = [m + d for m, d in zip(self.marking, plan.delta)]
                fired.append(plan.transition_id)
                self.firing_counts[plan.transition_id] += 1
        self.last_fired = tuple(fired)
        return self.last_fired

    def outputs(self):
        values = dict.fromkeys(self.output_names, False)
        for marking, functions in zip(self.marking, self.functions):
            if marking > 0:
                for output, expression in functions.items():
                    values[output] |= expression.evaluate(self.inputs)
        return values


ST_DIALECTS = {
    'tia': 'Siemens TIA Portal (SCL external source)',
    'iec': 'IEC 61131-3 (CODESYS and similar)',
}


def _p_invariant_checks(net, places, ref):
    """Return ST conditions 'sum <> constant' for the minimal P-semiflows, or None."""
    try:
        from semiflows import compute_semiflows
        order, vectors = compute_semiflows(net, 'P')
    except Exception:
        return None
    index = {p: i for i, p in enumerate(places, 1)}
    checks = []
    for vector in vectors:
        terms = []
        for p, a in zip(order, vector):
            if a:
                terms.append(f'{ref("PN_M")}[{index[p]}]' if a == 1 else f'{a} * {ref("PN_M")}[{index[p]}]')
        constant = sum(a * net.places[p].initial_tokens for p, a in zip(order, vector))
        checks.append(f'({" + ".join(terms)} <> {constant})')
    return checks


def generate_st(net, dialect='tia'):
    """Generate the controller as in H19 (reservation of start-of-cycle tokens).

    dialect='tia': SCL external source for TIA Portal (FUNCTION_BLOCK only,
                   called from OB1 with an instance DB).
    dialect='iec': IEC 61131-3 FUNCTION_BLOCK plus an example PROGRAM.
    """
    if dialect not in ST_DIALECTS:
        raise ValueError(f'Unknown ST dialect: {dialect}')
    guards, funcs = compile_model(net)
    tia = dialect == 'tia'
    ref = (lambda name: '#' + name) if tia else (lambda name: name)
    prefix = '#' if tia else ''
    places = sorted_ids(net.places)
    plans = transition_plans(net, places, guards)
    n, k = len(places), len(plans)
    M, L, D, I = ref('PN_M'), ref('PN_Libre'), ref('PN_Disp'), ref('PN_i')
    comment = lambda x: str(x).replace('(*', '(').replace('*)', ')').replace('\n', ' ').replace('\r', ' ')
    typ = (lambda s: {'BOOL': 'Bool', 'INT': 'Int'}[s]) if tia else (lambda s: s)
    array = (lambda size, t: f'Array[1..{size}] of {typ(t)}') if tia else (lambda size, t: f'ARRAY [1..{size}] OF {t}')
    initial = ', '.join(str(net.places[p].initial_tokens) for p in places)
    ind = '   ' if tia else '    '

    head = [
        '(* Interpreted Petri net generated by PetriNetToolboxPy.',
        '   Execution as in H19 (Redes de Petri en ST): call the same instance once per PLC cycle.',
        '   1) PN_Libre := marking at the start of the cycle (tokens not yet reserved).',
        '   2) One IF per transition, in fixed order (the order is a priority in conflicts).',
        '      A transition fires if its condition is TRUE and PN_Libre covers Pre;',
        '      it reserves Pre in PN_Libre and adds -Pre+Post to PN_M. Tokens created in',
        '      this cycle wait for the next one. Inhibitor arcs are tested on PN_M.',
        '   3) Moore outputs from the new marking.  4) PN_Fallo: P-invariants and m >= 0.',
        '   PN_Reset = TRUE: no firing, the marking is loaded with m0 (apply the reset image of',
        '   the outputs outside the block while PN_Reset is TRUE, if the plant needs one).',
        '   Conditions are BOOL inputs: compute edges (R_TRIG) and timers (TON) outside',
        '   the block and pass them as inputs; PN_Disp[j] tells which transitions fired.',
        '   Ensure all reachable markings fit INT (0..32767). Not a safety-certified controller. *)',
    ]
    lines = list(head)
    if tia:
        lines += ['FUNCTION_BLOCK "PN_Controller"', "{ S7_Optimized_Access := 'TRUE' }", 'VERSION : 0.1']
    else:
        lines += ['FUNCTION_BLOCK PN_Controller']
    lines += [f'{ind}VAR_INPUT', *[f'{ind}   {v} : {typ("BOOL")};' for v in net.input_variables],
              f'{ind}   PN_Reset : {typ("BOOL")};   (* TRUE: no firing and marking := m0 *)', f'{ind}END_VAR']
    lines += [f'{ind}VAR_OUTPUT', *[f'{ind}   {v} : {typ("BOOL")};' for v in net.output_variables],
              f'{ind}   PN_M : {array(n, "INT")} := [{initial}];   (* marking; index -> place below *)',
              f'{ind}   PN_Disp : {array(k, "BOOL")};   (* transitions fired in this cycle *)',
              f'{ind}   PN_Fallo : {typ("BOOL")};   (* P-invariant violated or negative marking *)',
              f'{ind}END_VAR',
              f'{ind}VAR_TEMP',
              f'{ind}   PN_Libre : {array(n, "INT")};   (* tokens of the start of the cycle not yet reserved *)',
              f'{ind}   PN_i : {typ("INT")};',
              f'{ind}END_VAR', '']
    lines.append('(* Marking vector index -> place *)')
    lines += [f'(* PN_M[{i}]: {comment(p)} - {comment(net.places[p].name)} *)' for i, p in enumerate(places, 1)]
    lines.append('(* Transition index -> transition *)')
    lines += [f'(* PN_Disp[{j}]: {comment(plan.transition_id)} - {comment(net.transitions[plan.transition_id].name)} *)'
              for j, plan in enumerate(plans, 1)]
    lines.append('')
    if tia:
        lines.append('BEGIN')
    b = ind
    lines += [f'{b}FOR {I} := 1 TO {k} DO',
              f'{b}    {D}[{I}] := FALSE;',
              f'{b}END_FOR;', '',
              f'{b}IF {ref("PN_Reset")} THEN',
              f'{b}    (* Reset: no firing; the marking is loaded with m0 *)']
    lines += [f'{b}    {M}[{i}] := {net.places[p].initial_tokens};' for i, p in enumerate(places, 1)]
    lines += [f'{b}ELSE']
    b = ind + '    '
    lines += [f'{b}(* 1. Tokens at the start of the cycle, not yet reserved *)',
              f'{b}FOR {I} := 1 TO {n} DO',
              f'{b}    {L}[{I}] := {M}[{I}];',
              f'{b}END_FOR;', '',
              f'{b}(* 2. One transition, one IF, in fixed order *)']
    index = {p: i for i, p in enumerate(places, 1)}
    for j, plan in enumerate(plans, 1):
        t = plan.transition_id
        conditions = []
        guard = plan.guard.st(prefix)
        if guard != 'TRUE' or not (any(plan.minimum) or any(w is not None for w in plan.inhibitor)):
            conditions.append(guard)
        for p, w in zip(places, plan.minimum):
            if w:
                conditions.append(f'({L}[{index[p]}] >= {w})')
        for p, w in zip(places, plan.inhibitor):
            if w is not None:
                conditions.append(f'({M}[{index[p]}] < {w})')
        lines.append(f'{b}(* {comment(t)}: {comment(net.transitions[t].name)} *)')
        lines.append(f'{b}IF ' + ' AND '.join(conditions) + ' THEN')
        for p, c in zip(places, plan.consume):
            if c:
                lines.append(f'{b}    {L}[{index[p]}] := {L}[{index[p]}] - {c};')
        for p, d in zip(places, plan.delta):
            if d:
                lines.append(f'{b}    {M}[{index[p]}] := {M}[{index[p]}] {"+" if d > 0 else "-"} {abs(d)};')
        lines.append(f'{b}    {D}[{j}] := TRUE;')
        lines.append(f'{b}END_IF;')
    b = ind
    lines.append(f'{b}END_IF;')
    lines += ['', f'{b}(* 3. Moore outputs from the new marking; OR of the contributions of marked places *)']
    for output in net.output_variables:
        terms = []
        for p in places:
            if output in funcs[p]:
                expression = BooleanExpression(funcs[p][output], net.input_variables).st(prefix)
                terms.append(f'({M}[{index[p]}] > 0)' if expression == 'TRUE'
                             else f'(({M}[{index[p]}] > 0) AND {expression})')
        lines.append(f'{b}{ref(output)} := ' + (' OR '.join(terms) or 'FALSE') + ';')
    lines += ['', f'{b}(* 4. Supervision: P-invariants (minimal P-semiflows) and nonnegative marking *)']
    checks = _p_invariant_checks(net, places, ref)
    if checks:
        lines.append(f'{b}{ref("PN_Fallo")} := ' + f'\n{b}    OR '.join(checks) + ';')
    else:
        lines.append(f'{b}{ref("PN_Fallo")} := FALSE;   (* no P-semiflow available *)')
    lines += [f'{b}FOR {I} := 1 TO {n} DO',
              f'{b}    IF {M}[{I}] < 0 THEN {ref("PN_Fallo")} := TRUE; END_IF;',
              f'{b}END_FOR;', '', 'END_FUNCTION_BLOCK', '']
    if tia:
        call_args = ', '.join([*(f'{v} := "{v}"' for v in net.input_variables), 'PN_Reset := "Reset"'])
        lines += ['(* Call from Main [OB1] with the instance DB "PN_Controller_DB".',
                  '   Edges and timers are computed before the call and passed as inputs, e.g.:',
                  '     "R_Ent"(CLK := "S_EntAlm");   -> input F_EntAlm := "R_Ent".Q',
                  '     "T_M"(IN := "PN_Controller_DB".PN_M[6] > 0 AND NOT "PN_Controller_DB".PN_Disp[5], PT := T#5S);',
                  f'   "PN_Controller_DB"({call_args});',
                  *[f'   "{v}" := "PN_Controller_DB".{v};' for v in net.output_variables],
                  '*)', '']
    else:
        lines += ['(* Map the following variables to the physical I/O in the PLC IDE.',
                  '   Assign PN_Main to a cyclic task; use a single persistent instance. *)',
                  'PROGRAM PN_Main', 'VAR',
                  *[f'    {v} : BOOL;' for v in [*net.input_variables, *net.output_variables]],
                  '    PN_Instance : PN_Controller;', 'END_VAR', '',
                  'PN_Instance(' + ', '.join([*(f'{v} := {v}' for v in net.input_variables), 'PN_Reset := FALSE']) + ');',
                  *[f'{v} := PN_Instance.{v};' for v in net.output_variables],
                  '', 'END_PROGRAM', '']
    return '\n'.join(lines)
