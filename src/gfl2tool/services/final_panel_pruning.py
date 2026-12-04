"""Lossless candidate reduction for nonnegative static panel assignments.

A non-incumbent edge can be removed if enough retained alternatives for the
same slot dominate both contributions. At most one alternative per competing
slot can be occupied. Empty edges never compete and are always preserved.
"""
from collections import defaultdict
from heapq import heappush, heapreplace



def _equivalent_resources(slots, candidates, check):
    """Drop surplus physical UIDs only if their entire slot profiles match.

    A profile includes every eligible slot and its full contribution vector.
    Preserve all incumbents; replacing a removed (non-incumbent) UID with an
    unused equivalent never worsens the change-count tie-breaker. A group with
    k eligible slots needs at most k representatives (or all incumbents if
    there are more). Kind namespaces remain independent. Empty edges do not
    represent a physical resource. Return only UIDs to remove, not copies of
    the candidate vectors.
    """
    profiles = defaultdict(list)
    incumbents = {(kind, old) for kind, old in slots if old}
    for i, ((kind, _), edges) in enumerate(zip(slots, candidates)):
        check()
        for uid, vector in edges:
            check()
            if uid:
                profiles[kind, uid].append((i, vector))
    groups = defaultdict(list)
    for (kind, uid), profile in profiles.items():
        check()
        groups[kind, tuple(profile)].append(uid)
    del profiles
    dropped = set()
    for (kind, profile), uids in groups.items():
        check()
        capacity = len(profile)
        if len(uids) <= capacity:
            continue
        kept = sum((kind, u) in incumbents for u in uids)
        for u in uids:
            if (kind, u) in incumbents:
                continue
            if kept < capacity:
                kept += 1
            else:
                dropped.add((kind, u))
    return dropped


def prune_panel_candidates(slots, check):
    """Return reduced lists and edge counts; never modify caller-owned lists.

    slots: (resource kind, incumbent UID, [(uid, flat, bonus), ...]).
    Call after reservations/mandatory edges have been resolved. The only shared
    constraint must be unique nonempty UIDs within each kind. The objective must
    be monotone in both nonnegative contributions, with incumbent retention as
    the final tie-breaker. Required singleton lists are preserved automatically.
    """
    before = sum(len(entries) for _, _, entries in slots)
    dropped = _equivalent_resources([(k,o) for k,o,_ in slots],
        (((u,(x,y)) for u,x,y in entries) for _,_,entries in slots), check)
    if dropped:
        slots = [(k,o,[e for e in entries if (k,e[0]) not in dropped]) for k,o,entries in slots]
    claims = defaultdict(set)
    for i, (kind, _, entries) in enumerate(slots):
        check()
        for uid, _, _ in entries:
            if uid:
                claims[kind, uid].add(i)
    reduced = []
    for i, (kind, old, entries) in enumerate(slots):
        check()
        competitors = {i}
        for uid, _, _ in entries:
            if uid:
                competitors.update(claims[kind, uid])
        capacity = len(competitors)
        if len(entries) <= capacity:
            reduced.append(list(entries))
            continue
        # Process by decreasing flat value. The heap tracks the highest bonus
        # values of *retained* nonempty alternatives already processed.
        # A full heap of >= bonus therefore certifies capacity many distinct
        # alternatives with both components >= the current edge.
        heap, keep = [], set()
        for j in sorted(range(len(entries)), key=lambda j: (-entries[j][1], -entries[j][2], j)):
            check()
            uid, _, bonus = entries[j]
            if not uid:
                keep.add(j)
                continue
            if uid != old and len(heap) == capacity and heap[0] >= bonus:
                continue
            keep.add(j)
            if len(heap) < capacity:
                heappush(heap, bonus)
            elif bonus > heap[0]:
                heapreplace(heap, bonus)
        reduced.append([e for j, e in enumerate(entries) if j in keep])
    after = sum(map(len, reduced))
    return reduced, {'candidate_edges_before': before, 'candidate_edges_after': after,
                     'candidate_edges_pruned': before - after,
                     'equivalent_resources_pruned': len(dropped)}


class PanelTradeoffBound:
    """Admissible weighted-sum envelope for opposing flat/bonus options.

    For nonnegative A,B and positive r, A*B <= (A+r*B)^2/(4*r).
    Maximizing the weighted sum per slot (ignoring UID collisions) is cheap
    and captures some of the tradeoff lost by independent component maxima.
    Only nontrivial mixed-vector slots can improve this bound.
    """
    def __init__(self, contexts, slots, suffix, check):
        self.ratios = {}
        for pos, (a,b,_,_) in contexts.items():
            x,y = suffix[0][pos]
            if a+x>0 and b+y/100>0:
                self.ratios[pos] = (a+x)/(b+y/100)
        self.suffix = [{} for _ in range(len(slots)+1)]
        self.suffix[-1] = dict.fromkeys(self.ratios,0)
        useful = set()
        for i in range(len(slots)-1,-1,-1):
            check()
            pos,entries = slots[i]
            row = self.suffix[i] = dict(self.suffix[i+1])
            if pos not in self.ratios:
                continue
            r = self.ratios[pos]
            maximum = max(x+r*y/100 for _,x,y in entries)
            if maximum < max(x for _,x,_ in entries)+r*max(y for _,_,y in entries)/100:
                useful.add(pos)
            row[pos] += maximum
        self.ratios = {p:r for p,r in self.ratios.items() if p in useful}

    def tighten(self, i, pos, context, sums, upper):
        r = self.ratios.get(pos)
        if r is None:
            return upper
        a,b,c,_ = context
        x,y = sums
        weighted = a+x+r*(b+y/100)+self.suffix[i][pos]
        return min(upper, weighted*weighted/(4*r)+c)


def prune_multi_metric_candidates(slots, vectors, check, *, comparison_budget=250_000):
    """Lossless dominance across *all* metrics, respecting shared ownership.

    Only prune an edge when enough retained nonempty alternatives dominate
    every component. At most capacity-1 of them can be used elsewhere.
    A bounded comparison budget limits preprocessing, never solution quality.
    """
    before = sum(map(len, vectors))
    dropped = _equivalent_resources([(k,o) for _,k,_,o,_ in slots],
        (((u,tuple(sorted(v.items()))) for u,v in candidates.items()) for candidates in vectors), check)
    if dropped:
        vectors = [{u:v for u,v in candidates.items() if (k,u) not in dropped}
                   for (_,k,_,_,_),candidates in zip(slots,vectors)]
    claims = defaultdict(set)
    for i, ((_, kind, _, _, _), candidates) in enumerate(zip(slots, vectors)):
        check()
        for uid in candidates:
            if uid:
                claims[kind, uid].add(i)
    reduced = []
    comparisons = 0
    for i, ((_, kind, _, old, _), candidates) in enumerate(zip(slots, vectors)):
        check()
        competitors = {i}
        for uid in candidates:
            if uid:
                competitors.update(claims[kind, uid])
        capacity = len(competitors)
        if len(candidates) <= capacity or comparisons >= comparison_budget:
            reduced.append(dict(candidates))
            continue
        dims = sorted(next(iter(candidates.values())))
        flat = {u: tuple(x for d in dims for x in v[d]) for u,v in candidates.items()}
        retained = []
        keep = set()
        for u in sorted(candidates, key=lambda u: flat[u], reverse=True):
            check()
            count = 0
            if u and u != old:
                for v in retained:
                    if comparisons >= comparison_budget:
                        break
                    comparisons += 1
                    if all(a >= b for a,b in zip(flat[v],flat[u])):
                        count += 1
                        if count >= capacity:
                            break
            if count >= capacity:
                continue
            keep.add(u)
            if u:
                retained.append(u)
        reduced.append({u:v for u,v in candidates.items() if u in keep})
    after = sum(map(len, reduced))
    return reduced, dict(candidate_edges_before=before, candidate_edges_after=after,
                         candidate_edges_pruned=before-after,
                         dominance_comparisons=comparisons, equivalent_resources_pruned=len(dropped))


class MultiMetricTradeoffBound:
    """Admissible weighted-sum envelope for each multi-metric dimension."""
    def __init__(self, contexts, vectors, suffix, check):
        self.ratios = {}
        for d, (a,b,_,_) in contexts.items():
            x,y = suffix[0][d]
            if a+x>0 and b+y/100>0:
                self.ratios[d] = (a+x)/(b+y/100)
        self.suffix = [{} for _ in range(len(vectors)+1)]
        self.suffix[-1] = dict.fromkeys(self.ratios,0)
        useful = set()
        for i in range(len(vectors)-1,-1,-1):
            check()
            row = self.suffix[i] = dict(self.suffix[i+1])
            candidates = vectors[i]
            for d in next(iter(candidates.values())):
                if d not in self.ratios:
                    continue
                r = self.ratios[d]
                edges = [v[d] for v in candidates.values()]
                maximum = max(x+r*y/100 for x,y in edges)
                if maximum < max(x for x,_ in edges)+r*max(y for _,y in edges)/100:
                    useful.add(d)
                row[d] += maximum
        self.ratios = {d:r for d,r in self.ratios.items() if d in useful}

    def tighten(self, i, contexts, sums, upper):
        result = dict(upper)
        for d,r in self.ratios.items():
            a,b,c,_ = contexts[d]
            x,y = sums[d]
            weighted = a+x+r*(b+y/100)+self.suffix[i][d]
            result[d] = min(result[d], weighted*weighted/(4*r)+c)
        return result
