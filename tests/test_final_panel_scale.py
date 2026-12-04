"""Synthetic release-scale regression; no account data or wall-clock assertions."""
from copy import deepcopy
from fractions import Fraction as F
from random import Random

import pytest

from gf2_account_import.account_panel import combine, primary_projection, term
from gfl2tool.services import final_panel_weapons as weapons_module
from gfl2tool.services.final_panel_joint import optimize_final_panel_joint
from gfl2tool.services.final_panel_keys import FIELDS
from gfl2tool.services.final_panel_parts import FLAT
from gfl2tool.services.panel_expansion import allowed_weapon
from test_final_panel_joint import setup


def scale_case(monkeypatch, *, members=5, weapons=150, parts=1500, keys=200, tradeoff=False):
    engine, draft, panel, _, _, _, _ = setup(monkeypatch)
    rng = Random(561)
    fields = (2, 3, 5, *FIELDS.values())
    engine.members = {str(i): str(i) for i in range(1, members+1)}
    engine.catalog['dolls'].update(dict.fromkeys(engine.members, 1))
    for i in range(1, 5):
        engine.catalog['types'][str(29+i)] = [1,i,str(i)]
        engine.catalog['parts'][str(19+i)] = [29+i,str(i)]
    engine.weapons, engine.parts, engine.keys = {}, {}, {}
    engine.dolls, engine.weapon_slots, engine.key_slots, engine.key_owners = {}, {}, {}, {}
    wv, pv, kv = {}, {}, {}
    draft.clear()

    def values(i, *, key=False):
        if tradeoff:
            v = {f:F(rng.randrange(1, 100),10) for f in fields}
        else:
            v = {f:F(i+1,10) for f in fields}
        if key:
            v.update(dict.fromkeys((2,3,5),F(0)))
        return v

    for i in range(weapons):
        uid = f'w{i}'
        equipped = i < members
        engine.weapons[uid] = dict(item_id='10', rank='1', rank_reference_status='within_observed_positive_range',
            owner_reference_status='verified' if equipped else 'no_link_observed', equipped_doll_id=str(i+1) if equipped else '')
        wv[uid] = values(i)
        if equipped:
            engine.dolls[str(i+1)] = {'weapon_uid':uid}
            draft[str(i+1)] = {'weapon':uid,'parts':{},'keys':[]}
            engine.weapon_slots[uid] = []
    for i in range(parts):
        uid,slot = f'p{i}',str(i%4+1)
        owner = f'w{i//4}' if i < 4*members else '0'
        engine.parts[uid] = {'part_id':str(19+int(slot)), 'weapon_uid':owner}
        pv[uid] = values(i)
        if owner != '0':
            draft[str(i//4+1)]['parts'][slot] = uid
            engine.weapon_slots[owner].append({'attachment_uid':uid})
    for i in range(keys):
        uid = f'k{i}'
        owner = str(i//3+1) if i < 3*members else '0'
        engine.keys[uid] = {'key_id':'900001','key_type':'2'}
        engine.key_owners[uid] = {'reference_status':'detached' if owner=='0' else 'verified','owner_field_present':'1','owner_doll_id':owner}
        kv[uid] = values(i,key=True)
        if owner != '0':
            draft[owner]['keys'].append(uid)
            engine.key_slots.setdefault(owner,[]).append({'kind':'common_uids','value':uid})
    monkeypatch.setattr(weapons_module,'weapon_properties',lambda _,u:wv[u])
    monkeypatch.setattr(engine,'part_contributions',lambda u,**kw:pv[u])
    monkeypatch.setattr(engine,'key_contributions',lambda u,**kw:kv[u])
    monkeypatch.setattr(engine,'current',lambda:deepcopy(draft))
    monkeypatch.setattr(engine,'observed_empty_key_slots',lambda _:set())
    monkeypatch.setattr(engine,'part_set',lambda _:(None,'no_static_set_plan'))
    for pos,row in draft.items():
        metrics = {}
        for goal,f in FIELDS.items():
            w = wv[row['weapon']]
            p = sum(pv[u][f] for u in row['parts'].values())
            k = sum(kv[u][f] for u in row['keys'])+3
            if goal in FLAT:
                flat = sum(pv[u][FLAT[goal]] for u in row['parts'].values())
                metrics[goal] = primary_projection({'doll':term(100*int(pos),'base'),'remolding':term(0,'core'),'weapon':term(w[FLAT[goal]],'weapon'),'parts':term(flat,'parts'),'keys':term(0,'keys')},
                    {'doll':term(20,'rate'),'remolding':term(0,'rate'),'weapon':term(w[f],'weapon'),'parts':term(p,'parts'),'keys':term(k,'keys incl bond')},term(7,'emblem'))
            else:
                metrics[goal] = combine({'doll':term(30,'base'),'weapon':term(w[f],'weapon'),'parts':term(p,'parts'),'keys':term(k,'keys incl bond')})
                metrics[goal]['unresolved_rules'] = []
        panel.results[int(pos)] = {'metrics':metrics}
    goals = {p:list(FIELDS)[i%len(FIELDS)] for i,p in enumerate(draft)}
    return engine,draft,panel,goals,wv,pv,kv


def independent_scores(plan,goals,wv,pv,kv):
    values = []
    for pos,goal in goals.items():
        row = plan[pos]
        f = FIELDS[goal]
        items = [wv[row['weapon']],*(pv[u] for u in row['parts'].values()),*(kv[u] for u in row['keys'])]
        pp = sum(v[f] for v in items)+3
        values.append((100*int(pos)+sum(v[FLAT[goal]] for v in items))*(F(6,5)+pp/100)+7 if goal in FLAT else 30+pp)
    return tuple(values)


def run_scale(case,budget):
    e,d,p,g,wv,pv,kv = case
    before = deepcopy(d)
    r = optimize_final_panel_joint(e,p,d,g,list(g),complete_part_owners=True,node_budget=budget)
    actual = independent_scores(r['loadouts'],g,wv,pv,kv)
    assert actual == tuple(r['scores'][pos][1] for pos in g)
    assert actual >= independent_scores(d,g,wv,pv,kv)
    assert not r['skipped'] and r['nodes'] <= budget and e.validate(r['loadouts']) == r['loadouts'] and d == before
    return r


@pytest.mark.parametrize('tradeoff',[False,True])
def test_five_member_scale(monkeypatch,tradeoff):
    case = scale_case(monkeypatch,tradeoff=tradeoff)
    low = run_scale(case,64)
    high = run_scale(case,512)
    assert tuple(v[1] for v in high['scores'].values()) >= tuple(v[1] for v in low['scores'].values())
    if not tradeoff:
        assert high['candidate_edges_after'] < high['candidate_edges_before']//10


def test_indexed_weapon_predicate_matches_scan(monkeypatch):
    e,d,p,g,_,_,_ = scale_case(monkeypatch, members=2, weapons=30, parts=40, keys=20)
    e.parts['p9']['weapon_uid'] = 'w10'
    e.dolls['99'] = {'weapon_uid':'w11'}
    e.weapon_slots['w12'] = [{'attachment_uid':'p20'}]
    e.weapons['w13']['rank'] = ''
    e.weapons['w14']['owner_reference_status'] = 'field_absent'
    linked = {str(r.get('weapon_uid')) for r in (*e.dolls.values(),*e.parts.values())}
    for old in ('w0','w1'):
        for uid in e.weapons:
            for static in (False,True):
                assert allowed_weapon(e,old,uid,static_only=static) == allowed_weapon(e,old,uid,static_only=static,linked_weapon_uids=linked)
    result = weapons_module.optimize_final_panel_weapons(e,p,d,g,list(g),complete_part_owners=True)
    assert not {'w10','w11','w12','w13','w14'} & {row['weapon'] for row in result['loadouts'].values()}
