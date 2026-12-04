"""Automatic source-owner imprint confirmations; no double-counted key terms."""
import pytest
from gfl2tool.services.doll_combat.acid_schedule_imprints import compile_imprint_schedule
from gfl2tool.services.doll_combat.acid_schedule_state import replay_schedule_state
from test_combat_acid_schedule_nominal import cast, rules, unit
from test_combat_acid_resolved_schedule import expanded_fact, fill
from test_combat_acid_schedule_state import schedule
from test_combat_acid_joint_schedule import action, plan
from test_owned_weapons import inventory
from test_account_traits import key


def test_mechty_imprint_only_once_in_key_resolver():
    b,_=inventory(); key(b,1,model=901051,d=1051)
    s=schedule(); s['resolve_nominal_hits']=True
    s['rounds']=[[action(skill_position=1)],[action()]]
    for m in s['state_models']:
        m['units']=[unit(1051,[10510101,10510501])]
        m['nominal']=rules(mechty_dream_remaining=1,facts=[expanded_fact(1),expanded_fact(1,turn=2)])
    s['imprint_plan']=dict(variants=[dict(variant_id=m['variant_id'],klukai_initial_ready=None) for m in s['state_models']])
    p=plan(b,s)['joint_schedule']
    name='901051:105109072'
    assert [x['key_confirmations'][name] for x in p['imprints']['cases']]==[True,False]*2
    cases=fill(s,p)
    for c in cases: c['key_confirmations'][name]=None
    r=plan(b,s,cases)
    assert r['joint_evaluation']['status']=='evaluated_research_models'
    for c,active in zip(r['research']['cases'],[True,False]*2,strict=True):
        q=c['account_provenance']; assert q['nominal_attack_buff_terms']==[]
        assert q['nominal_imprint_confirmations']=={name:active}
        assert [t['raw_permille'] for t in q['loadout_effects']['terms'] if t.get('buff_id')==105109072]==([200] if active else [])
    cases[0]['key_confirmations'][name]=False
    with pytest.raises(ValueError,match='불일치'): plan(b,s,cases)


def direct_replay(did, common, casts, targets, points=0, initial=None):
    roster={did:dict(rank=0,loadout=dict(common_key_ids=common))}
    nominal=rules(mechty_dream_remaining=0) if did==1051 else rules(peritya_leap=False) if did==1021 else rules(klukai_counter=0)
    nominal['facts']=[expanded_fact(a['action_index'],tuple(dict.fromkeys(targets[a['turn'],a['action_index']])),turn=a['turn']) for a in casts]
    m=dict(variant_id='current',units=[unit(did,sorted({a['skill_id'] for a in casts}),points=points)],effects=[],nominal=nominal)
    replay=replay_schedule_state([m],['current'],roster,casts,max(a['turn'] for a in casts),targets=targets,resolve_hits=True)['variants'][0]
    mapping=[]
    for a in casts:
        for t in targets[a['turn'],a['action_index']]:
            mapping.append(dict(case_id=len(mapping)+1,variant_id='current',turn=a['turn'],action_index=a['action_index'],doll_id=did,skill_id=a['skill_id'],target_id=t))
    return dict(variants=[dict(variant_id='current',klukai_initial_ready=initial)]),{'current':replay},{'current':roster},mapping,[m]


@pytest.mark.parametrize('points,initial,expected',[(6,False,[True,False]),(5,False,[False,False]),(5,True,[True,False])])
def test_klukai_prepare_consume(points,initial,expected):
    args=direct_replay(1052,[901052],[cast(1052,10520401,1),cast(1052,10520401,1,turn=2)],{(1,1):[1],(2,1):[2]},points,initial)
    # Spend one point on the first cast so the second round does not re-prepare.
    args[1]['current']['round_boundaries'][1]['after']['1052']['points']=5
    p=compile_imprint_schedule(*args)
    assert [r['key_confirmations']['901052:105209072'] for r in p['cases']]==expected
    assert p['variants'][0]['final_klukai_ready'] is False


def test_klukai_non_drift_unresolved():
    args=direct_replay(1052,[901052],[cast(1052,10520501,1),cast(1052,10520401,1,turn=2)],{(1,1):[1],(2,1):[2]},5,True)
    p=compile_imprint_schedule(*args)
    assert p['unresolved_case_ids']==[1,2]
    assert p['variants'][0]['final_klukai_ready'] is None


@pytest.mark.parametrize('targets,active',[([1],False),([1,2],True),([1,1],False)])
def test_peritya_counts_unique_targets(targets,active):
    p=compile_imprint_schedule(*direct_replay(1021,[901021],[cast(1021,10210401,1)],{(1,1):targets}))
    assert all(r['key_confirmations']=={'901021:102109071':active} for r in p['cases'])


def test_transferred_imprint_stays_manual():
    p=compile_imprint_schedule(*direct_replay(1051,[901021],[cast(1051,10510501,1)],{(1,1):[1,2]}))
    assert all(not r['key_confirmations'] for r in p['cases'])


def test_unowned_preparation_rejected():
    args=direct_replay(1051,[],[cast(1051,10510501,1)],{(1,1):[1]},initial=True)
    with pytest.raises(ValueError): compile_imprint_schedule(*args)
