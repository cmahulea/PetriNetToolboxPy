"""Exact structural semiflows, Memmi et al., Structural analysis of Petri nets,
Algorithm 3, pp. 24–25. The generators span the nonnegative rational cone,
not necessarily the nonnegative integer monoid (Hilbert basis).
"""
from math import gcd
from functools import reduce

from petriNet import sorted_ids


def incidence_matrix(net):
    """Regular token-change incidence; reading/inhibitor arcs contribute zero."""
    places, transitions = sorted_ids(net.places), sorted_ids(net.transitions)
    net.rebuild_transition_structures()
    columns = [net.transition_structure(t) for t in transitions]
    return places, transitions, [
        [s.regular_outputs.get(p, 0) - s.regular_inputs.get(p, 0) for s in columns]
        for p in places
    ]


def generating_set(matrix, ncols=None, *, max_rows=50000, max_pairs=2000000):
    """Return primitive integer generators of {d >= 0 : d^T matrix = 0}.

    Maintain A = D @ matrix throughout. Use opposite-sign row pairs and
    normalize both rows together. Strict support containment is the redundancy
    criterion described in the paper. No approximate arithmetic is used.
    Limits raise rather than returning an incomplete generating set.
    """
    matrix = [tuple(row) for row in matrix]
    q = len(matrix)
    n = len(matrix[0]) if q else (ncols or 0)
    if any(len(row) != n for row in matrix):
        raise ValueError('Non-rectangular incidence matrix.')
    if any(not isinstance(x, int) for row in matrix for x in row):
        raise ValueError('Integer incidence matrix required.')
    # Limit the dense intermediate A/D storage as well as row count.
    max_rows = min(max_rows, max(1, 5_000_000 // max(1, q+n)))
    if q > max_rows:
        raise RuntimeError('Semiflow row limit exceeded.')
    rows = {tuple(int(i == j) for j in range(q)): a for i, a in enumerate(matrix)}
    pairs = 0
    for col in range(n):
        positive = [(d,a) for d,a in rows.items() if a[col] > 0]
        negative = [(d,a) for d,a in rows.items() if a[col] < 0]
        next_rows = {d:a for d,a in rows.items() if a[col] == 0}
        pairs += len(positive)*len(negative)
        if pairs > max_pairs:
            raise RuntimeError('Semiflow pair limit exceeded; no complete result is available.')
        for dp, ap in positive:
            for dn, an in negative:
                x, y = -an[col], ap[col]
                d = tuple(x*u+y*v for u,v in zip(dp,dn))
                k = reduce(gcd,d,0)
                d = tuple(u//k for u in d)
                if d not in next_rows:
                    a = tuple((x*u+y*v)//k for u,v in zip(ap,an))
                    next_rows[d] = a
                    if len(next_rows) > max_rows:
                        raise RuntimeError('Semiflow row limit exceeded; no complete result is available.')
        rows = next_rows
        if not rows:
            break
        # Support pruning is valid for this nonnegative rational cone at each
        # stage, and reduces intermediate combinatorial explosion.
        rows = {d:rows[d] for d in minimal_support_rows(rows)}
    return sorted(rows)


def minimal_support_rows(rows):
    # Integer bit masks make strict support comparisons inexpensive.
    masks = [(sum(1 << i for i,v in enumerate(d) if v), d) for d in rows]
    kept, smaller = [], {}
    for mask,d in sorted(masks, key=lambda x:(x[0].bit_count(),x[1])):
        size = mask.bit_count()
        if not any(k & mask == k for n, group in smaller.items() if n < size for k in group):
            kept.append(d)
            smaller.setdefault(size,set()).add(mask)
    return kept


def compute_semiflows(net, kind):
    p,t,c = incidence_matrix(net)
    if kind == 'P':
        return p, generating_set(c, len(t))
    if kind == 'T':
        return t, generating_set([[c[i][j] for i in range(len(p))] for j in range(len(t))], len(p))
    raise ValueError('Semiflow type must be P or T.')


def semiflow_report(net, kind):
    ids, vectors = compute_semiflows(net, kind)
    nodes = net.places if kind == 'P' else net.transitions
    lines = [f'{kind}-semiflows: {len(vectors)} primitive minimal-support generators',
             'Generating set over nonnegative rationals (not necessarily over N).',
             'Incidence C = Post - Pre; reading and inhibitor arcs have zero incidence.',
             'Order: '+', '.join(f'{i} ({nodes[i].name})' for i in ids), '']
    for j,v in enumerate(vectors,1):
        lines.append(f'{kind}{j}: ['+', '.join(map(str,v))+']')
        if kind == 'P':
            terms = ' + '.join(f'{a}*M({p})' for p,a in zip(ids,v) if a)
            lines.append(f'    {terms} = {sum(a*net.places[p].initial_tokens for p,a in zip(ids,v))}')
    covered = {i for v in vectors for i,a in zip(ids,v) if a}
    lines += ['', 'Covered: '+(', '.join(i for i in ids if i in covered) or 'none'),
              'Not covered: '+(', '.join(i for i in ids if i not in covered) or 'none')]
    if kind == 'P':
        lines.append('Conservative: '+('YES' if ids and covered == set(ids) else 'NO'))
        lines.append('Upper bounds from P-semiflows (not necessarily exact):')
        for i,p in enumerate(ids):
            bounds = [sum(a*net.places[j].initial_tokens for j,a in zip(ids,v))//v[i] for v in vectors if v[i]]
            lines.append(f'    {p}: {min(bounds) if bounds else "unknown"}')
    else:
        lines.append('Consistent: '+('YES' if ids and covered == set(ids) else 'NO'))
        lines.append('T-semiflows do not guarantee executable firing sequences.')
    return '\n'.join(lines)
