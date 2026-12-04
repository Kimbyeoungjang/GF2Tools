"""Vector: rank reference contract; not full combat coverage."""
import pytest

from ._contract import assert_rank_contract


@pytest.mark.parametrize("rank", range(7))
def test_rank_reference(rank):
    assert_rank_contract(1044, "support_vector", rank)


@pytest.mark.parametrize('rank',range(7))
def test_nominal_fixed_damage_not_promoted_into_secondary_objective(rank):
    from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
    from test_team_followup_mechanics import vector
    from test_batch_search import single, no_numbers, round_plan
    v=vector(1,rank)
    args=single(1044,rank,v['hit']['selection']['skill_id'],[no_numbers(v,'unit_id')])
    actions=args.pop('actions')
    args.pop('action_count')
    args['rounds']=[round_plan(actions)]
    out=search_team_rounds(**args,collect_callback_objective=True)
    assert out['ranked_orders']==1
    assert out['callback_objective']['status']=='incomplete'
    assert out['branches'][0]['nominal_vector_fixed_delta']>0


@pytest.mark.parametrize('rank',range(7))
def test_direct_splash_stability_not_fixed_splash(rank):
    from test_team_followup_mechanics import member,turn,vector,run
    from test_team_stability import gauge,loss
    es=[turn(),gauge(target=9),vector(3,rank),loss(command_index=1 if rank<3 else 2,current_after=5)]
    out=run(es,[member(1,1044,rank)])
    assert out['stability_receipts'][0]['nominal_receipt']['raw_value']==3
    assert out['stability_states'][9]['current']==5 and 10 not in out['stability_states']
