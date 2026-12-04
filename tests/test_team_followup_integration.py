"""Template-local followups remain rank-bound and isolated across permutations."""
from copy import deepcopy
from fractions import Fraction

import pytest

from gfl2tool.services.doll_combat.team_search import search_team_orders
from test_team_sequence import hit as sequence_hit, regular
from test_team_survival import m, start
from test_team_resources import init, skill_cases
from test_team_search import action, config


def maki(rank, unit=1, name='maki', target=99):
    sid = 10340501 if rank == 0 else 10340502
    h = sequence_hit(unit, sid, rank, 'ice', target_id=target)
    events = [dict(event='makiatto_first_hit', hit=deepcopy(h))]
    if rank:
        events.append(dict(event='makiatto_second_hit', hit=deepcopy(h)))
    result = action(name, unit, events=events)
    result['candidate']['skill_id'] = sid
    return result


def q_support(rank=0, ref=0, unit=3, target=99, optional=True):
    return dict(event='qiongjiu_support_if_available' if optional else 'qiongjiu_support',
                unit_id=unit, trigger_hit_index=ref, in_range=True,
                hit=sequence_hit(unit,102701011,rank,'physical',target_id=target))


def setup_maki(rank=1, qrank=0, second_action=True, prefix=()):
    a = maki(rank)
    a['events'].insert(1, q_support(qrank))
    if rank:
        a['events'].append(q_support(qrank, 1))
    a['events'].append(dict(event='team_resource_cast_hits'))
    actions = [a, action('other',2)] if second_action else [a]
    args = config(actions, 2 if second_action else 1)
    args.update(members=[m(1,1034,rank), m(2,1021), m(3,1027,qrank)],
                events=[init(1,1,[(a['candidate']['skill_id'],0)]),init(2,2,[(10210701,0)]),start(3)]+list(prefix))
    return args


@pytest.mark.parametrize('rank', range(7))
@pytest.mark.parametrize('qrank', range(7))
def test_maki_and_qiongjiu_all_ranks(rank,qrank):
    args=setup_maki(rank,qrank)
    original=deepcopy(args)
    out=search_team_orders(**args)
    assert args==original and out['ranked_orders']==2
    for row in (r for r in out['branches'] if r['leaf']):
        snap=row['snapshot']
        assert snap['hit_count']==(2 if rank==0 else 4)
        assert snap['support_states'][3]['used']==(1 if rank==0 else 2)
        assert snap['support_skips']==[]
        # Base Maki rank 0 first crit damage +30pp; rank 1+ conditional
        # 100% crit, +80pp on second if first crits. 20% base chance.
        expected = Fraction(1600)*Fraction(116,100) if rank==0 else Fraction(1100)+Fraction(4,5)*1100+Fraction(1,5)*2300
        expected += 990*(1 if rank==0 else 2)
        assert Fraction(row['modeled_delta']['after'])==expected


def test_support_cap_and_prefix_preservation():
    # Three confirmed supports before the search; optional requests must not
    # invalidate the remaining route, but required supports still must fail.
    prefix=[]
    for n in (4,6,8):
        prefix.extend([regular(n,u=2,sid=10210101,target_id=99),
                       dict(event='qiongjiu_support',occurrence=n+1,unit_id=3,trigger_hit=n,in_range=True,
                            hit=sequence_hit(3,102701011,0,'physical',target_id=99))])
    # The source Peritya regular shot is area; use another roster unit's known
    # single hit as the prefix trigger, with no general resource enrollment.
    for event in prefix:
        if event['event']=='confirmed_hit':
            event['hit']=sequence_hit(4,10410101,0,'physical',target_id=99)
    args=setup_maki(prefix=prefix)
    args['members'].append(m(4,1041))
    out=search_team_orders(**args)
    assert out['ranked_orders']==2
    for row in (r for r in out['branches'] if r['leaf']):
        assert row['snapshot']['support_states'][3]['used']==3
        assert row['snapshot']['hit_count']==8
        assert len(row['snapshot']['support_skips'])==2
        assert row['modeled_delta']['after']==2440
    args['actions'][0]['events'][1]['event']='qiongjiu_support'
    assert search_team_orders(**args)['ranked_orders']==0


@pytest.mark.parametrize('variant', ['future','duplicate','self','missing_second','wrong_target','range','wrong_rank','ordinary'])
def test_invalid_followups(variant):
    args=setup_maki(second_action=False)
    tail=args['actions'][0]['events']
    if variant=='future': tail[1]['trigger_hit_index']=1
    elif variant=='duplicate': tail.insert(2,deepcopy(tail[1]))
    elif variant=='self': tail[1]['unit_id']=1
    elif variant=='missing_second': tail.pop(2);tail.pop(2)
    elif variant=='wrong_target': tail[1]['hit']['target_id']=101
    elif variant=='range': tail[1]['in_range']=False
    elif variant=='wrong_rank': tail[1]['hit']['selection']['rank']=6
    else: tail[0]['event']='confirmed_hit'
    if variant in ('future','duplicate','self','missing_second','ordinary'):
        with pytest.raises(ValueError): search_team_orders(**args)
    else:
        out=search_team_orders(**args)
        assert out['ranked_orders']==0 and out['branches'][0]['status']=='invalid_branch'


def test_tololo_water_local_trigger():
    # A confirmed source hit plus explicitly confirmed water stack; no
    # automatic element assignment or extra-action generation.
    a=action('water',1,events=[dict(event='confirmed_hit',hit=sequence_hit(1,10470501,0,'water',target_id=99)),
                                dict(event='tololo_water_stack',unit_id=3,trigger_hit_index=0)])
    a['candidate']['skill_id']=10470501
    args=config([a,action('other',2)])
    args.update(members=[m(1,1047),m(2,1021),m(3,1025)],tololo_initial=[dict(unit_id=3,initial_points=0,initial_stacks=7)],
                events=[init(1,1,[(10470501,0)]),init(2,2,[(10210701,0)]),start(3)])
    result=search_team_orders(**args)
    assert result['ranked_orders']==2
    assert all(r['snapshot']['tololo_states'][3]['stacks']==8 for r in result['branches'] if r['leaf'])
    a['events'][0]['hit']['element']='physical'
    assert search_team_orders(**args)['ranked_orders']==0


@pytest.mark.parametrize('did,rank,sid,rule',list(skill_cases('SKILL_GAINS')))
def test_linked_gain_templates(did,rank,sid,rule):
    mode,amount,_=rule
    gain=dict(event='team_resource_cast_gain')
    count=1 if mode=='fixed' else 3
    if mode!='fixed':gain['recipient_count']=count
    a=action('gain',events=[gain]); a['candidate']['skill_id']=sid
    args=config([a],1,1)
    args.update(members=[m(1,did,rank)],events=[init(1,1,[(sid,0)],points=4),start(2)])
    out=search_team_orders(**args)
    assert out['ranked_orders']==1
    assert out['branches'][0]['snapshot']['resource_states'][1]['remaining_points']==min(6,3+count*amount)


def test_example_buff_order_changes_damage():
    import json
    from pathlib import Path
    data=json.loads((Path(__file__).resolve().parents[1]/'examples/team_followup_integration_SYNTHETIC.json').read_text())
    out=search_team_orders(**data)
    assert out['ranked_orders']==2
    assert out['comparison_groups'][0]['best_orders']==[['buff','maki']]
    rows={tuple(r['action_ids']):r for r in out['branches'] if r['leaf']}
    assert rows['buff','maki']['snapshot']['support_states']==rows['maki','buff']['snapshot']['support_states']
    assert rows['buff','maki']['modeled_delta']['after']>rows['maki','buff']['modeled_delta']['after']


def test_gain_rejects_duplicate_and_wrong_mode():
    a=action('gain',events=[dict(event='team_resource_cast_gain'),dict(event='team_resource_cast_gain')]); a['candidate']['skill_id']=10340701
    args=config([a],1,1)
    args.update(members=[m(1,1034)],events=[init(1,1,[(10340701,0)]),start(2)])
    with pytest.raises(ValueError):search_team_orders(**args)
    a['events']=[dict(event='team_resource_cast_gain',recipient_count=1)]
    assert search_team_orders(**args)['ranked_orders']==0
