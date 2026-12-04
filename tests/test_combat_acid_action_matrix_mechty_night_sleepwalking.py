"""Opt-in scheduled night followup while sleepwalking; state suffix is preserved."""
from copy import deepcopy
import pytest
from test_combat_acid_action_matrix_mechty_sleepwalking import leap_config
from test_combat_acid_action_matrix_mechty_dream import multi_turn
from test_combat_acid_action_matrix_mechty_awakening import recovery, awaken
from test_combat_acid_action_matrix_mechty_grenade import enable_grenades
from test_combat_acid_action_matrix_mechty_grenade_state import carry
from test_combat_acid_action_matrix_mechty_night import add_klukai_basic


def combined(rank=4, points=3, cost=0):
    p,sid,ult,g,n=leap_config(rank,points)
    n['sleepwalking']['assume_night_followup_after_turn_start']=True
    n['casts']=[dict(turn=2,skill_id=10510702 if rank>=3 else 10510701,point_cost=cost)]
    return p,sid,ult,g,n


@pytest.mark.parametrize('rank',[0,2,3,4,6])
@pytest.mark.parametrize('points',[0,3])
def test_followup_preserves_turn_start(rank,points):
    p,sid,ult,g,n=combined(rank,points)
    recovery(n)
    saved=deepcopy(p)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
    assert m['complete'] and p==saved
    a,b=m['paths'][0]['actions']; e=a['preceding_mechty_night_cast']; w=a['preceding_mechty_sleepwalking']
    assert e['before']==w['after']
    assert e['points_before']==e['points_after']==0
    assert e['after']['sleepwalking'] and e['after']['excitement_stacks']==points
    assert e['after']['sweet_sleep_stacks']==(2 if rank<3 else 3)
    assert e['after']['guardian_remaining'][1021]==2
    assert 'mechty_sleepwalking_recovery' in a and 'mechty_sleepwalking_recovery' not in b
    assert 'preceding_mechty_night_cast' not in b
    assert m['paths'][0]['projected_mechty_night']['sleepwalking']


def test_cost_after_consumption():
    p,sid,ult,g,n=combined(cost=1)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
    assert not m['complete']
    assert m['paths'][0]['blocking']['detail']['reason']=='insufficient_points'


def test_awakening_before_night():
    p,sid,ult,g,n=combined(cost=1)
    recovery(n); awaken(n,turn=2,destination=(2,2))
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
    assert m['complete']
    a=m['paths'][0]['actions'][0]; e=a['preceding_mechty_night_cast']
    assert e['points_before']==3 and e['points_after']==2
    assert e['after']['sleepwalking'] is False
    assert 'preceding_mechty_sleepwalking' not in a and 'mechty_sleepwalking_recovery' not in a


@pytest.mark.parametrize('bad',['missing','false','empty','no_followup','wrong_skill'])
def test_explicit_followup_required(bad):
    p,sid,ult,g,n=combined()
    slots=[(2,sid,1),(2,ult,3)]
    if bad=='missing': n['sleepwalking'].pop('assume_night_followup_after_turn_start')
    if bad=='false': n['sleepwalking']['assume_night_followup_after_turn_start']=False
    if bad=='empty': n['casts']=[]
    if bad=='no_followup': add_klukai_basic(p); slots=[(2,10520101,3)]
    if bad=='wrong_skill': n['casts'][0]['skill_id']=10510701
    with pytest.raises(ValueError): multi_turn(p,sid,ult,slots)


def test_grenade_phase_and_cooldown():
    p,sid,ult,g,n=combined()
    carry(enable_grenades(n))
    n['cooldown']=1
    n['casts'].append(dict(turn=3,skill_id=10510702,point_cost=0))
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3),(3,10510102,3)])
    assert m['complete']
    a,_,b=m['paths'][0]['actions']; e=b['preceding_mechty_night_cast']
    assert a['mechty_grenades']['events'][0]['kind']=='area'
    assert e['before']['grenade_next_kind']==e['after']['grenade_next_kind']=='basic'
    assert e['before']['cooldown']==0
    assert b['mechty_grenades']['events'][0]['kind']=='basic'


def test_guardian_from_actual_night_cast_and_expiry():
    from test_combat_acid_action_matrix_mechty_grenade_support_formula import support_formula
    from test_combat_acid_action_matrix_mechty_grenade_support import enable_extra
    p,sid,ult,g,n=combined()
    support_formula(enable_extra(n),guardian=True)
    add_klukai_basic(p)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3),(3,10510102,3),(4,10520101,3)])
    assert m['complete']
    for path in m['paths']:
        a,_,b,c=path['actions']
        for action,remaining in ((a,2),(b,1)):
            hits=[h for ev in action['mechty_grenades']['events'] for h in ev['support']['hits']]
            assert hits
            assert all(h['formula_research']['guardian']['remaining']==remaining for h in hits)
            assert all(h['formula_research']['guardian']['bonus_percent']==30*bool(remaining) for h in hits)
        assert path['projected_mechty_night']['guardian_remaining']=={}


def test_night_key_tiles_and_grenades():
    from test_combat_acid_action_matrix_mechty_keys import keys
    from test_combat_acid_action_matrix_mechty_tiles import enable_tiles
    p,sid,ult,g,n=combined()
    keys(p,[205104]); enable_tiles(p['mechty_area']['dream_state'])
    n['casts'][0]['skill_id']+=10
    enable_grenades(n)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
    assert m['complete']
    a=m['paths'][0]['actions'][0]
    assert len(a['preceding_mechty_night_cast']['acid_tiles']['created_or_refreshed'])==13
    assert a['mechty_grenades']['executed_count']==3


@pytest.mark.parametrize('reason',['cooldown_active','extra_action_requires_dream'])
def test_infeasible_reserved_night(reason):
    p,sid,ult,g,n=combined()
    if reason=='cooldown_active': n['initial_cooldown']=3
    else: p['mechty_area']['dream_state']['initial_remaining']=1
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
    assert not m['complete']
    assert m['paths'][0]['blocking']['detail']['reason']==reason
