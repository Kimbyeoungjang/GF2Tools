from copy import deepcopy
from fractions import Fraction
import pytest
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.profile import _rank_catalog
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
from gfl2tool.services.doll_combat.buff_damage import compare_team_buff_damage, MODEL

REV='1216453'
def e(n,kind,**kw): return dict(event=kind,occurrence=n,**kw)
def m(u,d,r=0): return dict(unit_id=u,doll_id=d,rank=r)
def start(n=1,t=1): return e(n,'confirmed_turn_start',turn=t)
def ally(n,u,hp=1800,shield=0,maximum=3000): return e(n,'ally_state_start',unit_id=u,max_hp=maximum,hp=hp,shield=shield)
def run(es,ms): return replay_team_sequence(revision=REV,members=ms,model=SEQUENCE_MODEL,tololo_initial=[],events=es)
def hit(n,u=2): return e(n,'confirmed_hit',hit=dict(attacker_id=u,target_id=99,selection=dict(rank=0,skill_id=10220101),component_index=0,element='physical',attack_type='single',panel=dict(attack=1000,crit_rate=20,crit_damage=150),target_base_defense=0,weakness_count=0,cover_multiplier=1,other_effects=dict(attack_buff_percent=0,crit_rate_bonus_pp=0,crit_damage_bonus_pp=0,damage_bonus_percent=0,fixed_damage=0)))
def cases(kind):
    grades,_=_rank_catalog()
    out=[]
    for d,mod in BY_DOLL.items():
        for r in range(7):
            if (d,r) not in grades: continue
            allowed={x['skill_id'] for x in grades[d,r]}
            if kind=='heal':
                out.extend((d,r,sid,j,b,v) for sid,rows in getattr(mod,'DIRECT_RECEIPTS',{}).items() if sid in allowed for k,b,v,j in rows if k=='heal_nominal')
            elif kind=='shield':
                out.extend((d,r,sid,rule) for sid,rule in getattr(mod,'SHIELD_RECEIPTS',{}).items() if sid in allowed)
            else:
                out.extend((r,sid,rule) for sid,rule in getattr(mod,'SUMMON_REPLAY',{}).items() if sid in allowed)
    return out

@pytest.mark.parametrize('d,r,sid,j,basis,value',cases('heal'))
def test_heal_all_rank_variants(d,r,sid,j,basis,value):
    es=[start(),ally(2,2),e(3,'team_heal',unit_id=1,skill_id=sid,command_index=j,basis_value=1234,recipients=[dict(target_id=2,hp_recovered=777)])]
    original=deepcopy(es)
    out=run(es,[m(1,d,r),m(2,1039)])
    rec=out['team_heal_receipts'][0]['nominal_receipt']['components'][0]
    assert rec['basis']==basis and Fraction(rec['targets'][0]['nominal_value'])==Fraction(1234*value,1000)
    assert out['ally_survival_states'][2]['hp']==2577
    assert out['expected_total']==dict(before=0,after=0) and es==original

@pytest.mark.parametrize('d,r,sid,rule',cases('shield'))
def test_shield_all_rank_variants(d,r,sid,rule):
    _,basis,rate,cap,step,extra,mode=rule
    target=1 if mode=='self' else 2
    source=3000 if mode=='self' else 3456
    es=[start(),ally(2,target,shield=100),e(3,'team_shield_grant',unit_id=1,skill_id=sid,source_basis_value=source,confirmed_other_allies=1 if step else 0,recipients=[dict(target_id=target,shield_after=555)])]
    out=run(es,[m(1,d,r),m(2,1047)])
    receipt=out['team_shield_receipts'][0]['nominal_receipt']; row=receipt['targets'][0]
    nominal=Fraction(source*rate,1000); ceiling=Fraction(3000*cap,1000) if cap is not None else None
    assert Fraction(row['nominal_base'])==nominal
    assert row['raw_cap']==ceiling
    assert Fraction(row['base_capped_without_other_modifiers'])==(min(nominal,ceiling) if ceiling is not None else nominal)
    assert Fraction(receipt['displayed_grant_bonus_percent'])==Fraction(step+extra,10)
    assert out['ally_survival_states'][target]['shield']==555

@pytest.mark.parametrize('r,sid,rule',cases('summon'))
@pytest.mark.parametrize('shortfall_remaining',[0,1])
def test_summon_all_ranks(r,sid,rule,shortfall_remaining):
    gain,upkeep=rule
    initial=upkeep+1-gain
    es=[start(),e(2,'lainie_state_start',unit_id=1,initial_points=initial,point_cap=6,initial_summon_present=False),e(3,'lainie_summon',unit_id=1,skill_id=sid),start(4,2),e(5,'lainie_round_end',unit_id=1,round=1,observed_remaining_if_shortfall=None),e(6,'lainie_round_end',unit_id=1,round=2,observed_remaining_if_shortfall=shortfall_remaining)]
    out=run(es,[m(1,1058,r)])
    assert out['trace'][2]['points']==upkeep+1 and out['trace'][4]['points']==1
    assert out['lainie_states'][1]['points']==shortfall_remaining and not out['lainie_states'][1]['summon_present']


def test_summon_overflow_remove_and_independent_instances():
    es=[start(),e(2,'lainie_state_start',unit_id=1,initial_points=5,point_cap=6,initial_summon_present=False),e(3,'lainie_state_start',unit_id=2,initial_points=4,point_cap=6,initial_summon_present=True),e(4,'lainie_summon',unit_id=1,skill_id=10580402),e(5,'lainie_round_end',unit_id=2,round=1,observed_remaining_if_shortfall=None),e(6,'lainie_remove',unit_id=1),e(7,'lainie_gain',unit_id=1,points=2)]
    out=run(es,[m(1,1058,1),m(2,1058)])
    assert out['lainie_states'][1]['points']==6 and not out['lainie_states'][1]['summon_present']
    assert out['trace'][3]['receipt']['overflow']==2 and out['trace'][6]['receipt']['overflow']==2
    assert out['lainie_states'][2]['points']==1 and out['lainie_states'][2]['summon_present']


def grant(n=3,**kw): return e(n,'team_shield_grant',unit_id=1,skill_id=10390701,source_basis_value=3000,confirmed_other_allies=0,recipients=[dict(target_id=2,shield_after=2000)])|kw
def heal(n=5,**kw): return e(n,'team_heal',unit_id=3,skill_id=10470701,command_index=0,basis_value=1000,recipients=[dict(target_id=2,hp_recovered=500)])|kw
def damage(n=4,**kw): return e(n,'ally_damage_observed',unit_id=2,hp_lost=700,shield_consumed=1000)|kw
MS=[m(1,1039),m(2,1022),m(3,1047)]

def test_observed_sequence_and_no_implicit_absorption():
    es=[start(),ally(2,2),grant(),damage(),heal(),e(6,'ally_shield_observed',unit_id=2,shield_after=0),start(7,2)]
    out=run(es,MS)
    assert out['ally_survival_states'][2]==dict(max_hp=3000,hp=1600,shield=0)
    assert out['trace'][2]['nominal_receipt']['targets'][0]['base_capped_without_other_modifiers']==3000
    assert out['trace'][3]['after']==dict(max_hp=3000,hp=1100,shield=1000)
    assert out['trace'][4]['observed_changes'][0]['hp_before']==1100
    assert out['trace'][5]['before']['shield']==1000

@pytest.mark.parametrize('es',[
    [ally(1,2)], [start(),ally(2,2,hp=4000)], [start(),ally(2,2,maximum=0)],
    [start(),ally(2,2),ally(3,2)], [start(),ally(2,99)], [start(),grant(2)],
    [start(),ally(2,2),grant(skill_id=10390702)], [start(),ally(2,2),grant(confirmed_other_allies=1)],
    [start(),ally(2,1),grant(recipients=[dict(target_id=1,shield_after=1)])],
    [start(),ally(2,2),grant(recipients=[dict(target_id=2,shield_after=1)]*2)],
    [start(),ally(2,2),grant(),damage(hp_lost=2000)], [start(),ally(2,2),grant(),damage(shield_consumed=2001)],
    [start(),ally(2,2),grant(),damage(hp_lost=0,shield_consumed=0)],
    [start(),ally(2,2),heal(3,recipients=[dict(target_id=2,hp_recovered=1201)])],
    [start(),ally(2,2),heal(3,command_index=1,basis_value=None)],
    [start(),ally(2,2,hp=0),heal(3)], [start(),ally(2,2,hp=0),grant()],
    [start(),ally(2,2),e(3,'ally_shield_observed',unit_id=2,shield_after=1)],
    [start(),ally(2,2,hp=0),damage(3,hp_lost=0,shield_consumed=0)],
    [start(),ally(2,2),e(3,'lainie_state_start',unit_id=2,initial_points=0,point_cap=6,initial_summon_present=False)],
    [start(),ally(2,2,hp=0),hit(3)],
])
def test_bad_survival(es):
    with pytest.raises(ValueError):run(es,MS)

@pytest.mark.parametrize('extra',[
    e(3,'lainie_summon',unit_id=1,skill_id=10580402),
    e(3,'lainie_round_end',unit_id=1,round=1,observed_remaining_if_shortfall=1),
    e(3,'lainie_state_start',unit_id=1,initial_points=0,point_cap=6,initial_summon_present=True),
])
def test_invalid_lainie(extra):
    with pytest.raises(ValueError):run([start(),e(2,'lainie_state_start',unit_id=1,initial_points=0,point_cap=6,initial_summon_present=True),extra],[m(1,1058)])

def test_empty_damage_public_contract_unchanged():
    with pytest.raises(ValueError):compare_team_buff_damage(revision=REV,members=MS,model=MODEL,events=[],hits=[])
    with pytest.raises(ValueError):run([start()],MS)


def test_survival_does_not_change_enemy_damage():
    from gfl2tool.services.doll_combat.profile import _rank_catalog
    grades,_=_rank_catalog()
    # Lotta's verified normal attack, same as existing team fixtures.
    base=hit(3)
    base['hit']['selection']['skill_id']=10410101
    base['hit']['element']='physical'
    members=[m(1,1039),m(2,1041),m(3,1047)]
    # Choose verified basic skill from the known rank catalog; actual element is caller-confirmed.
    assert 10410101 in {r['skill_id'] for r in grades[1041,0]}
    a=run([start(),base],members)
    b=run([start(),ally(2,2),base,grant(4),damage(5),heal(6)],members)
    assert a['expected_total']==b['expected_total'] and a['hits']==b['hits']


def test_multi_recipient_grant_and_heal_keep_actual_values_separate():
    es=[start(),ally(2,1,hp=1000,shield=500),ally(3,2,hp=1500),
        grant(4,skill_id=10390401,source_basis_value=1000,recipients=[dict(target_id=1,shield_after=250),dict(target_id=2,shield_after=1800)]),
        heal(5,basis_value=100,recipients=[dict(target_id=1,hp_recovered=200),dict(target_id=2,hp_recovered=0)])]
    out=run(es,MS)
    assert out['ally_survival_states'][1]==dict(max_hp=3000,hp=1200,shield=250)
    assert out['ally_survival_states'][2]==dict(max_hp=3000,hp=1500,shield=1800)
    assert [r['nominal_value'] for r in out['team_heal_receipts'][0]['nominal_receipt']['components'][0]['targets']]==[100,100]


def test_death_does_not_infer_shield_cleanup():
    es=[start(),ally(2,2,hp=100,shield=800),damage(3,hp_lost=100,shield_consumed=0)]
    assert run(es,MS)['ally_survival_states'][2]==dict(max_hp=3000,hp=0,shield=800)
    es.append(e(4,'ally_shield_observed',unit_id=2,shield_after=0))
    assert run(es,MS)['ally_survival_states'][2]['shield']==0


@pytest.mark.parametrize('provider,event',[(1,grant(4)),(3,heal(4))])
def test_dead_provider_rejected(provider,event):
    with pytest.raises(ValueError):run([start(),ally(2,provider,hp=0),ally(3,2),event],MS)


def test_round_number_duplicate_rejected():
    es=[start(),e(2,'lainie_state_start',unit_id=1,initial_points=6,point_cap=6,initial_summon_present=True),e(3,'lainie_round_end',unit_id=1,round=1,observed_remaining_if_shortfall=None),e(4,'lainie_round_end',unit_id=1,round=1,observed_remaining_if_shortfall=None)]
    with pytest.raises(ValueError):run(es,[m(1,1058)])
