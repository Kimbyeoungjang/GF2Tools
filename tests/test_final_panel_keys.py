from copy import deepcopy
from fractions import Fraction as F
from itertools import permutations
from random import Random
import pytest

from gf2_account_import.account_panel import term, primary_projection, combine
from gfl2tool.services.panel_calculation import AccountPanel, VALIDATED_PANEL_REFERENCE
from gfl2tool.services.final_panel_keys import optimize_final_panel_keys, FIELDS
from gfl2tool.services.formation_attachment_optimizer import AssignmentCancelled
from test_panel_calculation_v2 import fixture
from test_formation_key_optimizer_v2 import synthetic


def scenario(monkeypatch):
    e, draft = synthetic(monkeypatch)
    e.identity = VALIDATED_PANEL_REFERENCE
    e.complete_key_owners = True
    draft['1']['keys'] = ['a', None, None]
    draft['2']['keys'] = ['b', None, None]
    e.keys = {u:{'key_id':str(900000+i),'key_type':'2'} for i,u in enumerate('abcdef')}
    e.keys['bond'] = {'key_id':'911001','key_type':'2'}
    e.key_slots = {'1':[{'kind':'common_uids','value':'a'}],
                   '2':[{'kind':'common_uids','value':'b'}],
                   '99':[{'kind':'common_uids','value':'f'}]}
    e.key_owners = {u:{'reference_status':'detached','owner_field_present':'1','owner_doll_id':'0'} for u in e.keys}
    for u,did in [('a','1'),('b','2'),('f','99')]:
        e.key_owners[u] = {'reference_status':'verified','owner_field_present':'1','owner_doll_id':did}
    monkeypatch.setattr(e,'current',lambda:deepcopy(draft))
    monkeypatch.setattr(e,'observed_empty_key_slots',lambda did: {1,2})
    values = {u:{2:0,3:0,5:0,29:0,30:0,32:0,9:0,10:0} for u in e.keys}
    for u in 'abcdef':
        values[u].update({29:ord(u)-96,30:(ord(u)-96)*2,32:ord(u)-96,9:ord(u)-96,10:ord(u)-96})
    values['f'][29] = 999
    values['bond'][29] = 10
    values['bond'][30] = 999
    monkeypatch.setattr(e,'key_contributions',lambda u, **kw: values[u])
    s = fixture()
    s['bundle_sha256'] = s['panel']['bundle_sha256'] = e.digest
    s['reference_data']['sha256'] = e.identity
    s['sidecar_status']['equipment_state']='valid'
    s['panel']['options']['round_each_affix']=True
    for did,uid in [(1,'a'),(2,'b')]:
        metrics = {}
        for goal,field in FIELDS.items():
            key = term(values[uid][field]+3,'common plus fixed bond')
            if goal in ('attack','hp','defense'):
                base = {1:1000,2:2500}[did] * (2 if goal=='hp' else 1)
                metrics[goal] = primary_projection({'doll':term(base,'growth'),'remolding':term(0,'growth'),'keys':term(0,'keys')},
                    {'doll':term(10,'rate'),'keys':key,'remolding':term(0,'rate')},term(7,'emblem'))
            else:
                metrics[goal] = combine({'doll':term(30,'base'),'keys':key})
                metrics[goal]['unresolved_rules'] = []
        s['panel']['private_results'][did]={'metrics':metrics}
    return e,draft,AccountPanel(s),values


@pytest.mark.parametrize('goal',list(FIELDS))
def test_final_panel_exact_changes_and_priority(monkeypatch,goal):
    e,draft,p,values = scenario(monkeypatch)
    original=deepcopy(draft)
    result=optimize_final_panel_keys(e,p,draft,{'1':goal,'2':goal},['2','1'])
    field=FIELDS[goal]
    selected=[result['loadouts'][pos]['keys'][0] for pos in ('2','1')]
    candidates=[u for u in e.keys if u not in ('f','bond')]
    best=max((values[b][field],values[a][field]) for b,a in permutations(candidates,2) if b!='bond')
    assert tuple(values[u][field] for u in selected)==best
    for pos,old in [('1','a'),('2','b')]:
        uid=result['loadouts'][pos]['keys'][0]
        before,after=result['scores'][pos]
        factor=F(1) if goal.startswith('crit') else F((1000 if pos=='1' else 2500)*(2 if goal=='hp' else 1),100)
        assert before==p.calculated_combat_metric(int(pos),goal)['exact']
        assert after-before==(values[uid][field]-values[old][field])*factor
        assert result['loadouts'][pos]['keys'][1:]==[None,None]
    assert original==draft
    assert not result['confirmed']


def test_mixed_goals_against_exhaustive(monkeypatch):
    e,draft,p,values=scenario(monkeypatch)
    rng=Random(548)
    for i in range(50):
        for u in ('c','d','e','bond'):
            for f in (29,30):
                values[u][f]=F(rng.randrange(30),rng.choice((1,2,3,10)))
        order=['1','2'] if i%2 else ['2','1']
        goals={'1':'attack','2':'hp'}
        def objective(a,b):
            score={'1':values[a][29]*10,'2':values[b][30]*50}
            return tuple(score[x] for x in order)+(int(a=='a')+int(b=='b'),)
        expected=max(objective(a,b) for a,b in permutations('abcde',2))
        r=optimize_final_panel_keys(e,p,draft,goals,order)
        assert objective(*(r['loadouts'][pos]['keys'][0] for pos in ('1','2')))==expected


def test_missing_target_only_and_skipped_protection(monkeypatch):
    e,draft,p,values=scenario(monkeypatch)
    values['c'][29]=None
    values['c'][30]=500
    r=optimize_final_panel_keys(e,p,draft,{'1':'attack','2':'hp'},['1','2'])
    assert r['loadouts']['2']['keys'][0]=='c'
    p.results[1]['metrics']['attack']['unresolved_rules']=['unknown']
    values['a'][30]=9999
    r=optimize_final_panel_keys(e,p,draft,{'1':'attack','2':'hp'},['1','2'])
    assert '1' in r['skipped'] and r['loadouts']['1']==draft['1']
    assert r['loadouts']['2']['keys'][0]=='c'


def test_cancel_invalid_order_and_capture(monkeypatch):
    e,draft,p,_=scenario(monkeypatch)
    goals={'1':'attack','2':'hp'}
    with pytest.raises(AssignmentCancelled):
        optimize_final_panel_keys(e,p,draft,goals,['1','2'],should_cancel=lambda:True)
    with pytest.raises(ValueError,match='우선순위'):
        optimize_final_panel_keys(e,p,draft,goals,['1','1'])
    e.complete_key_owners=False
    with pytest.raises(ValueError,match='원본'):
        optimize_final_panel_keys(e,p,draft,goals,['1','2'])


def test_unknown_slots_do_not_become_free(monkeypatch):
    e,draft,p,values=scenario(monkeypatch)
    monkeypatch.setattr(e,'observed_empty_key_slots',lambda did: set() if did=='1' else {1,2})
    values['a'][30]=99999
    r=optimize_final_panel_keys(e,p,draft,{'1':'attack','2':'hp'},['1','2'])
    assert r['loadouts']['1']==draft['1'] and r['loadouts']['2']['keys'][0]!='a'


def test_multiple_slots_and_lower_priority_tradeoff(monkeypatch):
    e,draft,p,values=scenario(monkeypatch)
    draft['1']['keys']=['a','c',None]
    draft['2']['keys']=['b','d',None]
    monkeypatch.setattr(e,'observed_empty_key_slots',lambda did:{2})
    e.key_slots['1'].append({'kind':'common_uids','value':'c'})
    e.key_slots['2'].append({'kind':'common_uids','value':'d'})
    for uid,did in [('c','1'),('d','2')]:
        e.key_owners[uid]={'reference_status':'verified','owner_field_present':'1','owner_doll_id':did}
    # A shared key is especially valuable to both members. First member
    # must get it even at the cost of a large second-member HP reduction.
    values['b'][29]=100
    values['b'][30]=100
    for pos,goal in [('1','attack'),('2','hp')]:
        f=FIELDS[goal]
        p.results[int(pos)]['metrics'][goal]['bonus_pp']['terms']['keys']=term(
            sum(values[u][f] for u in draft[pos]['keys'] if u)+3,'common plus fixed bond')
    def score(seq):
        a,c,b,d=seq
        return (values[a][29]+values[c][29],values[b][30]+values[d][30],
                sum(x==y for x,y in zip(seq,['a','c','b','d'])))
    result=optimize_final_panel_keys(e,p,draft,{'1':'attack','2':'hp'},['1','2'])
    seq=result['loadouts']['1']['keys'][:2]+result['loadouts']['2']['keys'][:2]
    assert score(seq)==max(map(score,permutations('abcde',4)))
    assert 'b' in seq[:2]
    assert result['scores']['2'][1]<result['scores']['2'][0]
    assert len(set(seq))==4


def test_no_stat_or_empty_slot_and_current_binding(monkeypatch):
    e,draft,p,_=scenario(monkeypatch)
    bad=deepcopy(draft)
    bad['1']['keys'][0]='c'
    with pytest.raises(ValueError,match='현재 장비'):
        optimize_final_panel_keys(e,p,bad,{'1':'attack','2':'hp'},['1','2'])
    p.bundle_sha256='different'
    with pytest.raises(ValueError,match='원본'):
        optimize_final_panel_keys(e,p,draft,{'1':'attack','2':'hp'},['1','2'])
