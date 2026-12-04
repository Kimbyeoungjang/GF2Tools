from copy import deepcopy
from fractions import Fraction as F
import json

import pytest

from gfl2tool.services.doll_combat.team_account_joint import account_joint_pool, compare_account_joint, _trait_assignments
from gfl2tool.services.doll_combat.team_account_weapons import _panel_from_delta
from gfl2tool.services.panel_calculation import AccountPanel
from test_account_traits import key_panel_fixture, piece
from test_account_parts import add_part
from test_owned_weapons import REV
from test_calculated_panel import complete


def fixture():
    b,ids,a=key_panel_fixture()
    add_part(b,1,2,calibrated=True)
    piece(b,1,1400401,1051)
    piece(b,2,1400301)
    p=account_joint_pool(b,revision=REV,doll_ids=ids)
    v=dict(id='joint',part_assignments=deepcopy(p['parts']['baseline']),trait_assignments=_trait_assignments(p['traits']))
    v['part_assignments'][0]['weapon_choice_id']=2
    next(x for x in v['part_assignments'][0]['parts'] if x['slot_type']==2)['choice_id']=1
    v['trait_assignments'][0]['keys'][0]=2
    v['trait_assignments'][0]['remoldings'][0]=2
    return b,ids,a,p,v


def compare(b,a,p,variants,**kwargs):
    return compare_account_joint(b,account=a,pool_token=p['pool_token'],variants=variants,confirmed_set_candidates=True,**kwargs)


def test_joint_four_categories_exact():
    b,ids,a,p,v=fixture()
    original=deepcopy((b.rows,a,p,v))
    r=compare(b,a,p,[v])
    assert r['result']['status']=='complete'
    assert r['result']['best_variants']==['joint']
    h=next(e['hit'] for e in r['result']['variants'][1]['best_replay_events'] if e['event']=='confirmed_hit')
    w=list(map(F,p['parts']['weapon_choices'][1]['weapon_panel_vector']))
    assert F(h['panel']['attack'])==(1000+w[0]+54)*(1+(16+w[1]+8)/100)+3
    assert F(h['panel']['crit_rate'])==F('21.5')+w[2]+F('6.8')
    assert F(h['panel']['crit_damage'])==156+w[3]+12
    assert (b.rows,a,p,v)==original
    assert '98765' not in json.dumps(r,default=str) and '98764' not in json.dumps(r,default=str)


@pytest.mark.parametrize('flat',[0,54,274])
@pytest.mark.parametrize('bonus',[0,5,8,13])
def test_cross_term_recomputed(flat,bonus):
    from gf2_account_import.account_panel import combine, term
    s=complete(base=1000,core=0,rate='20',emblem=3)
    for m,value in (('crit_pp',20),('crit_damage_pp',150)):
        s['panel']['private_results'][1]['metrics'][m]=combine(dict(doll=term(value,'doll')))
        s['panel']['private_results'][1]['metrics'][m]['unresolved_rules']=[]
    p=AccountPanel(s)
    result=_panel_from_delta(p,1,[F(flat),F(bonus),F(0),F(0)])
    assert F(result['attack'])==(1000+F(flat))*(1+F(20+bonus,100))+3


@pytest.mark.parametrize('bad',['stale','missing_panel','same','unknown_key','different_key','wrong_slot','missing_trait','factor_change','unconfirmed_set','duplicate_candidate'])
def test_joint_guards(bad):
    b,ids,a,p,v=fixture()
    if bad=='stale':
        b.archive_sha256='b'*64
    elif bad=='missing_panel':
        a['account_panel_doll_ids']=[]
    elif bad=='same':
        v['part_assignments']=deepcopy(p['parts']['baseline'])
        v['trait_assignments']=_trait_assignments(p['traits'])
    elif bad=='unknown_key':
        b.rows['common_keys.csv'][1]['evolution_stage_candidate_3']='2'
    elif bad=='different_key':
        b.rows['common_keys.csv'][1].update(key_id='91001',evolution_observation_status='explicit_zero')
    elif bad=='wrong_slot':
        v['part_assignments'][0]['parts'][0]['slot_type']=99
    elif bad=='missing_trait':
        v['trait_assignments']=[]
    elif bad=='factor_change':
        b.rows['remolding_options.csv'][1].update(option_id='1400302',option_level='2')
    with pytest.raises(ValueError):
        if bad=='unconfirmed_set':
            compare_account_joint(b,account=a,pool_token=p['pool_token'],variants=[v],confirmed_set_candidates=False)
        else:
            compare(b,a,p,[v,dict(v,id='duplicate')] if bad=='duplicate_candidate' else [v])


def test_joint_cli(tmp_path,monkeypatch,capsys):
    from gfl2tool.cli import main
    import gfl2tool.services.account_reference_bridge as bridge
    b,ids,a,p,v=fixture()
    monkeypatch.setattr(bridge,'read_application_session',lambda path,include_bundle:(a['panel_session'],b))
    path=tmp_path/'plan.json'
    path.write_text(json.dumps(dict(revision=REV,doll_ids=ids)))
    main(['combat-team-account-joint-pool',str(path),'--bundle','synthetic.zip'])
    assert json.loads(capsys.readouterr().out)['pool_token']==p['pool_token']
    account={k:x for k,x in a.items() if k!='panel_session'}
    path.write_text(json.dumps(dict(account=account,pool_token=p['pool_token'],variants=[v],confirmed_set_candidates=True)))
    main(['combat-team-account-joint-compare',str(path),'--bundle','synthetic.zip'])
    assert json.loads(capsys.readouterr().out)['result']['best_variants']==['joint']


@pytest.mark.parametrize('weapons,keys,expected',[([1,2],[1,2],{(1,2),(2,1),(2,2)}),([2],[2],{(2,2)}),([1],[1],set()),([1,2],[2],{(1,2),(2,2)})])
def test_joint_enumeration(weapons,keys,expected):
    from gfl2tool.services.doll_combat.team_account_joint import enumerate_account_joint_assignments
    b,ids,a,p,v=fixture()
    r=enumerate_account_joint_assignments(b,revision=REV,doll_ids=ids,pool_token=p['pool_token'],choices_by_part_slot=[],choices_by_trait_slot=[dict(doll_id=1051,kind='keys',slot=1,choice_ids=keys)],choices_by_doll=[dict(doll_id=1051,choice_ids=weapons)])
    assert {(x['part_assignments'][0]['weapon_choice_id'],x['trait_assignments'][0]['keys'][0]) for x in r['variants']}==expected


def test_enumeration_empty_space_and_limit():
    from gfl2tool.services.doll_combat.team_account_joint import enumerate_account_joint_assignments
    b,ids,a,p,v=fixture()
    kwargs=dict(revision=REV,doll_ids=ids,pool_token=p['pool_token'],choices_by_part_slot=[dict(doll_id=1051,slot_type=2,choice_ids=[0,1])],choices_by_doll=[dict(doll_id=1051,choice_ids=[1,2])])
    with pytest.raises(ValueError,match='최대 8개'):
        enumerate_account_joint_assignments(b,**kwargs,choices_by_trait_slot=[dict(doll_id=1051,kind='keys',slot=1,choice_ids=[0,1,2])])
    r=enumerate_account_joint_assignments(b,**kwargs,choices_by_trait_slot=[dict(doll_id=1051,kind='remoldings',slot=1,choice_ids=[0])])
    assert r['variants']==[] and r['independent_trait_count']==0
    r=enumerate_account_joint_assignments(b,**kwargs,choices_by_trait_slot=[])
    assert len(r['variants'])==3


def test_joint_real_key_attack_bonus_cross_term():
    from gf2_account_import.account_panel import primary_projection, term
    b,ids,a,p,v=fixture()
    for row in b.rows['common_keys.csv']:
        row['key_id']='901026'
    b.rows['common_keys.csv'][1]['evolution_stage_candidate_3']='10'
    for row in b.rows['doll_key_values.csv']:
        if row['kind']=='common_keys' and row['value']=='901044':
            row['value']='901026'
    metrics=a['panel_session']['panel']['private_results'][1051]['metrics']
    m=metrics['attack']
    rates=deepcopy(m['bonus_pp']['terms'])
    rates['keys']=term(4,'keys')
    metrics['attack']=primary_projection(deepcopy(m['base']['terms']),rates,term(3,'emblem'))
    for obs in a['rounds'][0]['actions'][0]['events'][0]['hit_observations']:
        if obs['event']=='team_key_hit':
            obs['confirmations']={'901026:102609071':False}
    p=account_joint_pool(b,revision=REV,doll_ids=ids)
    r=compare(b,a,p,[v])
    h=next(e['hit'] for e in r['result']['variants'][1]['best_replay_events'] if e['event']=='confirmed_hit')
    assert F(r['allocations'][0]['panel_component_deltas'][0]['key_delta'][1])==2
    w=list(map(F,p['parts']['weapon_choices'][1]['weapon_panel_vector']))
    expected=(1000+w[0]+54)*(1+(14+w[1]+8+2)/100)+3
    assert F(h['panel']['attack'])==expected
    # Summing two separately computed final panel increments omits this term.
    old_w=list(map(F,p['parts']['weapon_choices'][0]['weapon_panel_vector']))
    assert (w[0]-old_w[0]+54)*F(2,100)>0


@pytest.mark.parametrize('modeled',[True,False])
def test_observed_summon_report_excluded_from_joint_objective(modeled):
    from gfl2tool.services.doll_combat.team_loadout_compare import compare_team_loadouts
    from test_summon_resource_callbacks import arguments, local
    from test_observed_summon_callbacks import spawn, attack
    from test_observed_damage_callbacks import CTX, independent
    from test_batch_search import round_plan
    obs=attack(**({'damage_context':CTX} if modeled else {}))
    args=arguments([local(spawn()),local(obs)])
    actions=args.pop('actions')
    args.pop('action_count')
    args['rounds']=[round_plan(actions,1)]
    args['events']=[dict(e,occurrence=e['occurrence']+1) for e in args['events']]
    gear=dict(unit_id=1,weapon_skill_id=0,set_skill_id=0,rolled_option_ids=[])
    args['events'].insert(0,dict(gear,event='team_equipment_loadout',occurrence=1))
    result=compare_team_loadouts(scenario=args,variants=[dict(id='gear',loadouts=[dict(gear,weapon_skill_id=5100011)])])
    assert result['status']=='complete' and result['best_variants']==['baseline','gear']
    for score in result['paired_paths'][0]['scores']:
        snap=score['observed_attack_snapshot']
        assert score['expected_damage']==0
        assert snap['observed_count']==1 and snap['modeled_count']==int(modeled)
        assert snap['modeled_expected_subtotal']==(independent('1000.125',800,CTX)[2] if modeled else None)
        assert not snap['ranking_included'] and not snap['context_recomputed']
