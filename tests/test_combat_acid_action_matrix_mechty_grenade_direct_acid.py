"""Pre-grenade direct grants are provisional, not a second commit."""
from copy import deepcopy
import pytest
from test_combat_acid_action_matrix_mechty_grenade_intra_acid import intra, opt, support_formula, formula, enable_extra, leap_config, multi_turn, enable, GEO
from gfl2tool.services.doll_combat.mechty_grenade import configure_grenades
from gfl2tool.services.doll_combat.acid_matrix_skill_policy import _strong_acid_direct_prefix, _strong_acid_step


def configure_prefix(raw):
    intra(raw)
    options = raw['intra_grenade_acid']
    del options['assume_direct_and_threshold_grants_deferred']
    options['assume_direct_grants_before_grenades_threshold_deferred'] = True
    return raw


@pytest.mark.parametrize('initial',[1,8,14,15])
def test_integrated_prefix(initial):
    p,sid,ult,g,n = leap_config()
    raw = configure_prefix(opt(support_formula(formula(enable_extra(n)),acid=True)))
    p['klukai_resource']['strong_acid']['initial_stacks'] = [dict(target_id=1,stacks=initial,duration=2)]
    enable(p)
    saved = deepcopy(p)
    result = multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
    assert result['complete'] and p == saved
    for path in result['paths']:
        action = path['actions'][0]
        gr = action['mechty_grenades']
        prefix = gr['direct_acid_prefix_research']
        assert prefix['action_start_stacks'] == {1:initial}
        assert prefix['before_grenades'] == {1:min(15,initial+2)}
        assert prefix['complete'] and not prefix['direct_hit_damage_recomputed']
        assert gr['events'][0]['hits'][0]['formula_research']['strong_acid_defense']['stacks'] == min(15,initial+2)
        committed = action['strong_acid']['events']
        assert prefix['events'] == [e for e in committed if e['cause']=='ally_acid_damage']
        assert gr['intra_grenade_acid_research']['threshold_grants_deferred']
        assert not gr['intra_grenade_acid_research']['direct_and_threshold_grants_deferred']
    intra(raw)
    baseline = multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
    assert baseline['complete']
    for x,y in zip(result['paths'],baseline['paths']):
        assert x['projected_strong_acid_stacks'] == y['projected_strong_acid_stacks']
        assert x['projected_strong_acid_durations'] == y['projected_strong_acid_durations']
        assert x['actions'][0]['hits'] == y['actions'][0]['hits']


@pytest.mark.parametrize('rank',[0,1,2,6])
@pytest.mark.parametrize('alive',[True,False])
@pytest.mark.parametrize('initial',[1,8])
def test_prefix_shared_grant_semantics(rank,alive,initial):
    cap,gain = (10,1) if rank<2 else (15,2)
    cfg = dict(cap=cap,existing_hit_gain=gain,nominal_duration=2,threshold_grants=True)
    # Direct acid, physical support, leap acid support, zero damage, no initial stack.
    hits = [dict(target_id=1,skill_id=10510102,predicted_damage=50),
            dict(target_id=1,skill_id=102108011,predicted_damage=10),
            dict(target_id=1,skill_id=102109081,predicted_damage=10),
            dict(target_id=1,skill_id=102109081,predicted_damage=0),
            dict(target_id=2,skill_id=102109081,predicted_damage=10)]
    action = dict(doll_id=1051,hits=hits)
    initial = {1:initial}
    living = {1,2} if alive else {2}
    saved = deepcopy((initial,action))
    counts,events = _strong_acid_direct_prefix(cfg,initial,action,living)
    assert counts == ({1:min(cap,initial[1]+2*gain)} if alive else {})
    assert len(events) == (2 if alive else 0)
    leaf = dict(complete=True,projected_targets={i:dict(hp=int(i in living)) for i in (1,2)},actions=[action])
    committed,receipts = _strong_acid_step(cfg,initial,leaf,[dict(thresholds=1)])
    assert committed == ({1:min(cap,counts[1]+1)} if alive else {})
    assert receipts[:len(events)] == events
    assert len(receipts) == len(events)+int(alive)
    assert (initial,action) == saved
    leaf['complete'] = False
    assert _strong_acid_step(cfg,initial,leaf,[]) == (initial,[])


@pytest.mark.parametrize('bad',['false','both','missing'])
def test_prefix_configuration_guard(bad):
    *_,n = leap_config()
    raw = configure_prefix(opt(support_formula(formula(enable_extra(n)),acid=True)))
    opts = raw['intra_grenade_acid']
    if bad=='false': opts['assume_direct_grants_before_grenades_threshold_deferred']=False
    if bad=='both': opts['assume_direct_and_threshold_grants_deferred']=True
    if bad=='missing': del opts['assume_direct_grants_before_grenades_threshold_deferred']
    with pytest.raises(ValueError): configure_grenades(raw,GEO,4)
