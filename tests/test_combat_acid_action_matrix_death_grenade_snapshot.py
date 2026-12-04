"""Branch-local grenade death snapshots; never apply extra strong-acid grants."""
from copy import deepcopy
from fractions import Fraction
from math import ceil
import pytest
from gfl2tool.services.doll_combat.acid_matrix_death_chain import death_chain_snapshot, grenade_death_snapshot, _chain
from gfl2tool.services.doll_combat.mechty_grenade import configure_grenades, grenade_sequence
from test_combat_acid_action_matrix_death_dynamic import dynamic
from test_combat_acid_action_matrix_death_critical import probability
from test_combat_acid_action_matrix_followup import _cfg, _obs
from test_combat_acid_action_matrix_mechty_grenade_intra_acid import setup, GEO, POS
from test_combat_acid_vitals import state

FLAG='assume_grenade_occurrence_snapshot'


def run_grenade(*, enabled=True, rank=2, used=2, initial=5, rate=None, decisions=None, hp=(10,1000,1000), count=1):
    f=dynamic(**({FLAG:True} if enabled else {}))
    if rate is not None:
        probability(rate,base=f)
    chain=death_chain_snapshot(dict(_cfg(damages=()),formula=f),{2:(initial,2)},'allied_action_start')
    raw=setup(); cfg=configure_grenades(raw,GEO,4)
    snapshot=dict(counts={2:initial},rank=rank,mode='per_stack_percent')
    saved=deepcopy((chain,cfg,snapshot))
    states={i:state(h,30) for i,h in enumerate(hp,1)}
    support=dict(used=used,cap=6,rank=5,leap=True,radius=8,gain=3)
    result=grenade_sequence(cfg,count,POS,states,'immediate_zero',chain,{1},(2,1),rank,support,
        acid_snapshot=snapshot,decisions=decisions)
    assert (chain,cfg,snapshot)==saved
    return result,states


@pytest.mark.parametrize('rank,initial,used',[(2,1,0),(2,5,2),(2,14,2),(2,15,2),(0,9,2),(6,5,2)])
def test_updated_snapshot(rank,initial,used):
    r,st=run_grenade(rank=rank,initial=initial,used=used)
    assert r[-1] is None
    hit=r[2][0]['bursts'][0]['hits'][0]['formula_receipt']
    event=r[0]['events'][0]
    expected=min(10 if rank<2 else 15,initial+(1 if rank<2 else 2)*(1+int(event['support']['fired'] and event['support']['skill_id']==102109081)))
    assert hit['death_formula_snapshot']=='after_grenade_and_support_grants'
    assert hit['strong_acid_defense']['stacks']==expected
    exact=Fraction(101*(800 if rank>=5 else 600),1000)*101/(201-(expected if rank>=2 else 0))
    assert hit['damage']==ceil(exact)
    assert r[4]==r[5]+r[6] and r[5]==2010-sum(s['hp'] for s in st.values())


def test_legacy_snapshot():
    r,_=run_grenade(enabled=False)
    h=r[2][0]['bursts'][0]['hits'][0]['formula_receipt']
    assert h['death_formula_snapshot']=='allied_action_start' and h['strong_acid_defense']['stacks']==5


@pytest.mark.parametrize('critical',[False,True])
def test_probability_replay(critical):
    r,_=run_grenade(rate=25)
    key=tuple(r[-1]['decision_key']); assert key[0]=='grenade_death_1'
    assert not r[2][0]['bursts']
    done,_=run_grenade(rate=25,decisions={key:critical})
    assert done[-1] is None
    h=done[2][0]['bursts'][0]['hits'][0]['formula_receipt']
    assert h['conditional_critical'] is critical
    assert h['strong_acid_defense']['stacks']>=7


@pytest.mark.parametrize('bad',[False,1,None])
def test_invalid_flag(bad):
    cfg=dict(_cfg(damages=()),formula=dynamic(**{FLAG:bad}))
    with pytest.raises(ValueError): _chain(cfg,_obs(),(1,1),2)


def test_missing_intra_and_no_mutation():
    cfg=death_chain_snapshot(dict(_cfg(damages=()),formula=dynamic(**{FLAG:True})),{2:(1,2)},'allied_action_start')
    counts={1:10,2:7,3:0}; st=_obs()['final_targets']; saved=deepcopy((cfg,counts,st))
    with pytest.raises(ValueError): grenade_death_snapshot(cfg,counts,st,intra_acid=False)
    updated=grenade_death_snapshot(cfg,counts,st,intra_acid=True)
    assert updated['death_formula_snapshot']['counts']=={2:7}
    assert (cfg,counts,st)==saved


def test_integrated_threshold_and_probability():
    from test_combat_acid_action_matrix_mechty_grenade_threshold import setup as full_setup
    from test_combat_acid_action_matrix_mechty_grenade_occurrence_threshold import enable_occurrences
    from test_combat_acid_action_matrix_dynamic import condition,model
    from test_combat_acid_action_matrix_toxic import run,chain
    p,sid,ult,raw=full_setup(5)
    enable_occurrences(raw)
    acid=p['klukai_resource']['strong_acid']
    acid['initial_stacks'].append(dict(target_id=2,stacks=5,duration=2))
    acid['toxic_lifecycle']['initial_durations']=[dict(target_id=1,duration=2)]
    p['klukai_resource']['initial_counter']=2
    st={1:state(190,30),2:state(10000,30),3:state(10000,30)}
    rows=[condition(i,attack=100,defense=100) for i in (1,2,210,211,201,202,203)]
    f=probability(25,base=dynamic(**{FLAG:True}))
    ch=dict(chain(active=(1,),damages=()),formula=f)
    original=deepcopy((p,st,rows,ch))
    m=model(run(p,st,rows,slots=[(2,sid,1),(2,ult,3)],ch=ch))
    assert m['complete'] and m['total_probability']=='1'
    assert (p,st,rows,ch)==original
    observed=[]
    for path in m['paths']:
        a=path['actions'][0]
        g=a['mechty_grenades']
        for report in path['death_chains']:
            if 'grenade_index' not in report: continue
            event=g['events'][report['grenade_index']-1]
            for burst in report['bursts']:
                for h in burst['hits']:
                    r=h['formula_receipt']; observed.append(r)
                    assert r['death_formula_snapshot']=='after_grenade_and_support_grants'
                    assert r['strong_acid_defense']['stacks']==event['support_threshold_research']['stacks_after'].get(h['target_id'],0)
        assert path['effective_hp_loss']==sum(st[i]['hp']-v['hp'] for i,v in path['projected_targets'].items())
    assert observed and {r['conditional_critical'] for r in observed}=={True,False}
