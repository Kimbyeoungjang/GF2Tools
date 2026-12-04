"""Replay-ranked candidates and fair shared trial budget (synthetic only)."""
from copy import deepcopy
from decimal import Decimal as D

from gfl2tool.services import joint_key_part_refinement as joint
from gfl2tool.services import integrated_formation as integration
from gfl2tool.services.key_allocation import CRIT_INDEX
from gfl2tool.services.part_allocation import CRIT_EXPECTATION
from test_joint_key_part_refinement import case  # noqa: F401


def test_one_trial_uses_part_replay_not_key_only(case, monkeypatch):
    p, i, _, repo, _ = case
    # Slightly inferior key-only choice (144.95 vs 144), but the already
    # recommended crit-rate part makes its final score only 150 vs 155.
    p['common_key_properties'].append({'id':3, 'property_raw':{'9':99}})
    i['common_keys_by_uid']['d'] = dict(i['common_keys_by_uid']['b'], key_id=3)
    monkeypatch.setattr(joint, 'MAX_TRIALS', 1)
    result = integration.preview_formation(repo,p,i,5,priority_keys=['char1','char2'],
        key_objective=CRIT_INDEX,part_objective=CRIT_EXPECTATION,include_remoldings=False)
    assert result['keys']['rows'][0]['new_uids'] == ['b']
    assert result['parts']['rows'][0]['after'] == D(155)
    assert result['key_part_refinement']['trials'] == 1
    assert result['key_part_refinement']['projection_ranked_trials'] == 1


def _budget_case(n):
    # Same available options for each member; evaluator deliberately finds no
    # improvements to isolate traversal and budget from the part allocator.
    p = {'common_key_properties':[{'id':1,'property_raw':{'9':100}}] +
         [{'id':j,'property_raw':{'10':j*10}} for j in range(2,8)]}
    keys, dolls, ctx, kr, pr = {}, {}, {}, [], []
    for did in range(1,n+1):
        uid = f'own{did}'
        keys[uid] = dict(key_id=1,key_type='2',evolution_observation_status='field_absent',
                         owner_link=dict(reference_status='verified',owner_field_present='1',owner_doll_id=str(did)))
        dolls[str(did)] = {'common_key_uids':[uid]}
        ctx[did] = {'calculated_panel':dict(fixed=D(100),bonus_percent=D(0),emblem=D(0),
                                           attack=D(100),crit_rate=D(30),crit_damage=D(150))}
        kr.append(dict(doll_id=did, old_uids=[uid],new_uids=[uid],before=D(115),after=D(115),
                       changes=0,calculated_basis=True))
        pr.append(dict(doll_id=did,after=D(115),calculated_basis=True))
    for j in range(2,8):
        keys[f'free{j}'] = dict(key_id=j,key_type='2',evolution_observation_status='field_absent',
                              owner_link=dict(reference_status='detached',owner_field_present='1',owner_doll_id='0'))
    return p, {'dolls':dolls,'common_keys_by_uid':keys}, ctx, {'rows':kr}, {'rows':pr}


def _run_budget(n):
    p,i,ctx,k,r = _budget_case(n)
    original = deepcopy((p,i,ctx,k,r))
    visits, progress = [], []
    def evaluate(trial):
        changed = [did for did in ctx if trial[did] != ctx[did]]
        assert len(changed) == 1
        visits.append((changed[0], joint._score(trial[changed[0]])))
        return r
    def audit(*_):
        raise AssertionError('non-improving trial audited')
    out = joint.refine_joint_keys_parts(p,i,ctx,ctx,k,r,evaluate,audit,on_progress=progress.append)
    assert (p,i,ctx,k,r) == original
    assert out[:3] == (k,r,ctx)
    assert all(a['work_done'] <= b['work_done'] for a,b in zip(progress,progress[1:]))
    assert len(visits) == len(set(visits)) == out[3]['trials']
    return visits,out[3]


def test_budget_reserves_later_members():
    visits, info = _run_budget(5)
    assert info['trials'] == 12 and info['members_evaluated'] == 5
    assert {did for did,_ in visits} == set(range(1,6))


def test_unused_budget_revisits_untried_vectors():
    visits, info = _run_budget(1)
    assert info['trials'] == 6 and info['rounds'] == 2
    assert info['accepted'] == 0


def test_replay_rejects_mismatched_scores():
    _,_,ctx,_,_ = _budget_case(1)
    row = dict(calculated_basis=True,crit_estimate=True,before=D(115),after=D(126),
               before_fixed=D(0),after_fixed=D(0),before_percent=D(0),after_percent=D(0),
               before_crit=D(30),after_crit=D(50),before_crit_damage=D(150),after_crit_damage=D(150))
    assert joint._part_projection(ctx[1],row) is None
    row['after'] = D(125)
    assert joint._part_projection(ctx[1],row)(ctx[1]) == D(125)


def test_second_round_can_improve_same_member_again(case):
    p,i,_,repo,c = case
    i['common_keys_by_uid']['a2'] = deepcopy(i['common_keys_by_uid']['a'])
    i['common_keys_by_uid']['b2'] = deepcopy(i['common_keys_by_uid']['b'])
    i['dolls']['1']['common_key_uids'].append('a2')
    c['calculated_panel']['crit_rate'] = D(100)
    original = deepcopy((p,i,c))
    result = integration.preview_formation(repo,p,i,5,priority_keys=['char1','char2'],
        key_objective=CRIT_INDEX,part_objective=CRIT_EXPECTATION,include_remoldings=False)
    assert set(result['keys']['rows'][0]['new_uids']) == {'b','b2'}
    assert result['parts']['rows'][0]['after'] == D(160)
    info = result['key_part_refinement']
    assert info['rounds'] >= 2 and info['accepted'] == 1 and info['trials'] <= 12
    assert (p,i,c) == original
