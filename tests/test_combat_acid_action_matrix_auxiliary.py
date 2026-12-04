"""Pair-local night buffs and original-owner imprint confirmations."""
from copy import deepcopy

import pytest

from test_combat_acid_action_matrix import plan, prepared, request
from test_combat_acid_action_matrix_buffs import matrix, cfg, klukai_fixture, kplan
from test_combat_acid_schedule_mechty import integrated, config, vital
from test_combat_acid_schedule_nominal import unit
from test_combat_acid_resolved_schedule import expanded_fact, fill
from test_account_traits import key


def fixture():
    b,s=integrated()
    s.pop('mechty_buff_plan')
    r=matrix(s)
    r['search']['domains']=[dict(turn=2,action_index=1,alternatives=[dict(skill_position=1,target_ids=[1],fact={k:v for k,v in expanded_fact(1,turn=2).items() if k not in ('turn','action_index')})])]
    for vid in r['variant_ids']:
        r['search']['extra_skill_rules_by_variant'][vid]=[dict(doll_id=1051,skills=unit(1051,[10510101])['skills'])]
    key(b,1,model=901051,d=1051)
    p=plan(b,r)['action_matrix']
    r['mechty_buff_plan']=dict(pairs=[dict({k:v for k,v in config().items() if k!='variant_id'},pair_id=x['pair_id']) for x in p['pairs']])
    r['imprint_plan']=dict(pairs=[dict(pair_id=x['pair_id'],klukai_initial_ready=None) for x in p['pairs']])
    return b,r


def test_combined_buffs_and_imprint_with_skill_alternatives():
    b,r=fixture()
    r['attack_buff_plan']=dict(pairs=[cfg(i) for i in range(1,5)])
    p=plan(b,r)['action_matrix']
    assert p['pair_count']==4 and p['legal_pair_count']==4
    assert [x['case_id'] for x in p['attack_buffs']['cases']]==list(range(1,9))
    name='901051:105109072'
    assert [x['key_confirmations'][name] for x in p['imprints']['cases']]==[False,False,False,True]*2
    assert [x['heals'][0]['stability_before'] for x in p['mechty_buffs']['pairs']]==[0]*4
    # Combined report must not overwrite either standalone report.
    assert all(not x['terms'] for x in p['imprints']['cases'])
    assert all('key_confirmations' not in x for x in p['mechty_buffs']['cases'])
    cases=prepared(b,r)
    for c in cases: c['key_confirmations'][name]=None
    out=plan(b,r,cases)
    assert out['action_matrix']['evaluation']['status']=='evaluated_static_research_models',out['blocked']
    for c,active in zip(out['research']['cases'],[False,False,False,True]*2,strict=True):
        q=c['account_provenance']
        assert [t['raw_permille'] for t in q['nominal_attack_buff_terms']]==[300,100]
        assert q['nominal_imprint_confirmations']=={name:active}
        assert [t['raw_permille'] for t in q['loadout_effects']['terms'] if t.get('buff_id')==105109072]==([200] if active else [])
    cases[3]['key_confirmations'][name]=False
    with pytest.raises(ValueError,match='불일치'): plan(b,r,cases)


@pytest.mark.parametrize('field',['mechty_buff_plan','imprint_plan'])
@pytest.mark.parametrize('change',[lambda p:p.pop(),lambda p:p.append(deepcopy(p[0])),lambda p:p[1].update(pair_id=1),lambda p:p[0].update(pair_id=True)])
def test_plan_coverage(field,change):
    b,r=fixture(); change(r[field]['pairs'])
    with pytest.raises(ValueError): plan(b,r)


def test_initial_vitals_same_loadout():
    b,r=fixture(); r['mechty_buff_plan']['pairs'][1]['initial_vitals']=[vital(hp=101)]
    with pytest.raises(ValueError,match='초기 아군'): plan(b,r)


def test_same_variant_ready_required():
    b,r=klukai_fixture(); key(b,1,model=901052,d=1052)
    r['imprint_plan']=dict(pairs=[dict(pair_id=i,klukai_initial_ready=(i!=2)) for i in range(1,5)])
    with pytest.raises(ValueError,match='각인 준비'): kplan(b,r)


def test_duplicate_manual_buff_and_stale_plan():
    b,r=fixture(); cases=prepared(b,r)
    for c in cases: c['key_confirmations']={k:None for k in c['key_confirmations']}
    cases[0]['other_damage_terms']=[dict(buff_id=1051072,scalar='hit_damage',raw_permille=300)]
    with pytest.raises(ValueError,match='중복'): plan(b,r,cases)
    cases[0]['other_damage_terms']=[]
    r['mechty_buff_plan']['pairs'][0]['activations'][0]['eligible']=False
    with pytest.raises(ValueError,match='토큰'): plan(b,r,cases)


def test_optional_plans_require_nominal_resolution():
    b,r=request(); r['imprint_plan']=dict(pairs=[])
    with pytest.raises(ValueError,match='명목 타격'): plan(b,r)


def test_unresolved_klukai_blocks_winners():
    b,r=klukai_fixture(); key(b,1,model=901052,d=1052)
    # Replace ultimate with non-ultimate active.
    r['rounds'][0][1]['skill_position']=3
    for m in r['state_models']:
        m['units'][1]=unit(1052,[10520501])
        m["nominal"].update(klukai_counter=None,mechty_dream_remaining=0)
    p=kplan(b,r)['action_matrix']
    r['imprint_plan']=dict(pairs=[dict(pair_id=x['pair_id'],klukai_initial_ready=True) for x in p['pairs']])
    p=kplan(b,r)['action_matrix']
    assert len(p['imprints']['unresolved_case_ids'])==4
    r['input_matrix_token']=p['matrix_token']
    cases=fill({},dict(p,schedule_token=p['matrix_token']))
    out=kplan(b,r,cases)['action_matrix']['evaluation']
    assert out['status']=='blocked_unresolved_attack_buffs' and not out['models'] and not out['pairs']


def test_ordered_night_grant_changes_ally_damage():
    from test_combat_acid_joint_schedule import action
    from test_combat_acid_schedule_nominal import rules
    from test_combat_acid_schedule_mechty import night, trigger
    b,r=klukai_fixture()
    r['rounds']=[[action(skill_position=4,target_ids=[]),action(kind='extra'),action([2],doll_id=1052,skill_position=2)]]
    for m in r['state_models']:
        m['units'][0]=unit(1051,[10510701,10510501])
        m['nominal']=rules(klukai_counter=0,mechty_dream_remaining=3,facts=[expanded_fact(2),expanded_fact(3,(2,))])
    p=kplan(b,r)['action_matrix']
    configs=[]
    for row in p['pairs']:
        origins={a['original_index']:a['action_index'] for a in row['action_origins']}
        n,k=origins[1],origins[3]
        configs.append(dict(pair_id=row['pair_id'],initial_vitals=[vital(),vital(1052)],
            night_casts=[night(index=n,rec=1052)],activations=[trigger(1,k)] if n<k else []))
    r['mechty_buff_plan']=dict(pairs=configs)
    p=kplan(b,r)['action_matrix']
    assert p['pair_count']==p['legal_pair_count']==6
    rows={x['case_id']:x for x in p['mechty_buffs']['cases']}
    assert [[t['raw_permille'] for t in rows[h['case_id']]['terms']] for h in p['mapping'] if h['doll_id']==1052]==[[300],[300],[]]*2
    r['input_matrix_token']=p['matrix_token']
    out=kplan(b,r,fill({},dict(p,schedule_token=p['matrix_token'])))
    assert out['action_matrix']['evaluation']['status']=='evaluated_static_research_models',out['blocked']


def test_night_buff_support_unresolved_blocks_ranking():
    from test_combat_acid_action_matrix_buffs import support_fixture
    from test_combat_acid_joint_schedule import action
    from test_combat_acid_schedule_mechty import night
    b,r=support_fixture(); r.pop('attack_buff_plan')
    r['rounds']=[[action(skill_position=4,target_ids=[]),action([1,2,3],kind='extra')]]
    for m in r['state_models']:
        m['units'][0]['skills'].extend(unit(1051,[10510701])['skills'])
        m['nominal']['mechty_dream_remaining']=3
        m['nominal']['facts'][0]['action_index']=2
    p=plan(b,r,support=True)['action_matrix']
    r['mechty_buff_plan']=dict(pairs=[dict(pair_id=x['pair_id'],initial_vitals=[vital(),vital(1021)],night_casts=[night(rec=1021)],activations=[]) for x in p['pairs']])
    p=plan(b,r,support=True)['action_matrix']
    assert p['mechty_buffs']['unresolved_case_ids']==[4,5,6,10,11,12]
    out=plan(b,r,prepared(b,r,support=True),support=True)
    assert out['action_matrix']['evaluation']['status']=='blocked_unresolved_attack_buffs'
    assert not out['action_matrix']['evaluation']['models']


def test_single_plan_preserves_other_effects():
    b,r=fixture(); r.pop('imprint_plan')
    cases=prepared(b,r)
    cases[0]['other_damage_terms']=[dict(buff_id=10520801,scalar='element_add_poison',raw_permille=50)]
    out=plan(b,r,cases)
    assert out['planned_count']==8 and out['action_matrix']['evaluation']['status']=='evaluated_static_research_models'


def test_imprint_only_keeps_manual_other_buff():
    b,r=fixture(); r.pop('mechty_buff_plan')
    cases=prepared(b,r)
    for c in cases: c['key_confirmations']={k:None for k in c['key_confirmations']}
    cases[0]['other_damage_terms']=[dict(buff_id=1051072,scalar='hit_damage',raw_permille=300)]
    out=plan(b,r,cases)
    assert out['planned_count']==8 and out['action_matrix']['evaluation']['status']=='evaluated_static_research_models'


def test_illegal_pairs_require_no_auxiliary_configs():
    b,r=fixture()
    r['state_models'][0]['units'][0]['skills'][0]['initial_cooldown']=1
    for name in ('mechty_buff_plan','imprint_plan'):
        r[name]['pairs']=r[name]['pairs'][2:]
    p=plan(b,r)['action_matrix']
    assert p['legal_pair_count']==2
    assert [x['pair_id'] for x in p['imprints']['pairs']]==[3,4]
    assert [x['pair_id'] for x in p['mechty_buffs']['pairs']]==[3,4]
    assert p['attack_buffs']['included_plans']==['mechty_buff_plan','imprint_plan']


def test_imprint_plan_change_invalidates_case_token():
    b,r=klukai_fixture(); key(b,1,model=901052,d=1052)
    r['imprint_plan']=dict(pairs=[dict(pair_id=i,klukai_initial_ready=False) for i in range(1,5)])
    p=kplan(b,r)['action_matrix']; r['input_matrix_token']=p['matrix_token']
    cases=fill({},dict(p,schedule_token=p['matrix_token']))
    for c in cases: c['key_confirmations']={k:None for k in c['key_confirmations']}
    assert kplan(b,r,cases)['action_matrix']['evaluation']['status']=='evaluated_static_research_models'
    for cfg_ in r['imprint_plan']['pairs'][:2]: cfg_['klukai_initial_ready']=True
    with pytest.raises(ValueError,match='토큰'): kplan(b,r,cases)
