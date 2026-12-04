"""RC577: verified minima, lossless shared-resource pruning and unified plan save."""
from copy import deepcopy
from fractions import Fraction as F
from itertools import product
from random import Random

import pytest
from gfl2tool.services.final_panel_pruning import prune_multi_metric_candidates
from gfl2tool.services.final_panel_comparison import attach_panel_comparison
from gfl2tool.services.final_panel_presets import FinalPanelPresetStore
from gfl2tool.services import integrated_loadouts as integration
from gfl2tool.services import final_panel_joint as joint
from gfl2tool.services.panel_calculation import AccountPanel
from gfl2tool.services.optimizer import EquipmentOptimizer
from gfl2tool.services.formations import FormationService
from gfl2tool.services.integrated_formation_revision import formation_file_token
from gfl2tool.services.formation_attachment_optimizer import AssignmentCancelled
from gfl2tool.models import Doll
from gfl2tool.repository import Repository
from test_final_panel_joint import setup, solve
from test_optimizer import _piece


def test_dominance_oracle():
    rng = Random(577)
    total_pruned = 0
    for _ in range(100):
        slots, vectors = [], []
        for i in range(4):
            kind = 'keys' if i == 0 else 'parts'
            old = str(i)
            ids = [str(j) for j in range(6) if rng.randrange(3)] or [old]
            if kind == 'keys':
                ids.append('')
            slots.append((str(i//2),kind,i,old,[]))
            vectors.append({u:{('d','attack'):(rng.randrange(5),rng.randrange(5)),
                               ('d','crit_pp'):(rng.randrange(5),0)} for u in ids})
        def oracle(vs):
            best = None
            for ids in product(*vs):
                claims = [(slot[1],u) for slot,u in zip(slots,ids) if u]
                if len(set(claims)) != len(claims):
                    continue
                x,y,z = (sum(v[u][d][j] for v,u in zip(vs,ids)) for d,j in
                         [(('d','attack'),0),(('d','attack'),1),(('d','crit_pp'),0)])
                rank = (min(z,8),int(z>=12),(10+x)*(100+y),-sum(u!=s[3] for u,s in zip(ids,slots)))
                if best is None or rank > best:
                    best = rank
            return best
        reduced, report = prune_multi_metric_candidates(slots,vectors,lambda:None)
        assert oracle(vectors) == oracle(reduced)
        total_pruned += report['candidate_edges_pruned']
        for slot, original, kept in zip(slots,vectors,reduced):
            assert all(u in kept for u in original if u in (slot[3],''))
    assert total_pruned > 0


def test_pruning_comparison_budget():
    slots = [('1','parts','1','old',[])]
    vectors = [{'old':{('1','attack'):(0,1)}, **{str(i):{('1','attack'):(i,i)} for i in range(100)}}]
    reduced, counts = prune_multi_metric_candidates(slots,vectors,lambda:None,comparison_budget=4)
    assert counts['dominance_comparisons'] == 4 and counts['candidate_edges_pruned'] == 4
    assert 'old' in reduced[0] and '99' in reduced[0]
    with pytest.raises(AssignmentCancelled):
        prune_multi_metric_candidates(slots,vectors,lambda: (_ for _ in ()).throw(AssignmentCancelled('cancel')))


def test_fixed_minimum_is_checked_and_preset_roundtrip(tmp_path,monkeypatch):
    e,d,p,*_ = setup(monkeypatch)
    goals = {'1':'attack','2':'hp'}
    val = p.calculated_combat_metric(1,'crit_pp')['exact']
    for target, met in [(val,True),(val+1,False)]:
        minima = {'1':[('crit_pp',target,False)]}
        result = solve(e,d,p,goals,list(d),locked_members=('1',),minimum_goals=minima)
        assert result['mandatory_met'] is met and result['loadouts']['1'] == d['1']
        assert result['minimum_goals']['1'][0]['actual'] == val
        assert result['minimum_goals']['1'][0]['search_complete']
        assert attach_panel_comparison(e,p,d,result)['panel_comparison']['1']['crit_pp']['after'] == val
    opts = dict(kinds=joint.KINDS,locked_members=('1',),required_slots={},fill_empty_keys=False,
                allow_set_changes=False,minimum_goals={'1':[('crit_pp',val,False)]})
    store = FinalPanelPresetStore(tmp_path)
    store.save(e,'locked goal',goals,list(d),opts)
    assert store.load(e,'locked goal')[2]['minimum_goals'] == joint.normalize_minimum_goals(opts['minimum_goals'],e.members)


@pytest.fixture
def scenario(tmp_path,monkeypatch):
    e,d,p,*_ = setup(monkeypatch)
    with Repository(tmp_path/'account.db') as repo:
        repo.replace_dolls([Doll(1,'A',60,1),Doll(2,'B',60,1)])
        repo.replace_remoldings([_piece(f's{i}',985401,'sentinel','sentinel_1') for i in range(6)]
                                + [_piece(f'v{i}',985201,'vanguard','vanguard_1') for i in range(6)])
        svc=FormationService(repo)
        pid=svc.create('team')
        svc.set_member(pid,1,1,remolding_uids=['s0','v0'])
        svc.set_member(pid,2,2,remolding_uids=['s1'])
        e.plan=svc.get(pid)
        monkeypatch.setattr(e,'set_effects',lambda:{1:(3,1001,'A')})
        monkeypatch.setattr(integration.FormationLoadouts,'from_repo',lambda *_:e)
        monkeypatch.setattr(AccountPanel,'from_repo',lambda *_:p)
        monkeypatch.setattr(EquipmentOptimizer,'character_key_for_doll',lambda self,did:{1:'nemesis',2:'daiyan'}.get(did))
        def preview(repo,pid,draft,goals,order,**opts):
            return attach_panel_comparison(e,p,draft,solve(e,draft,p,goals,order,**opts))
        monkeypatch.setattr(joint,'preview_final_panel_joint',preview)
        yield repo,svc,pid,e,d,p


def test_combined_preview_save_and_stale(scenario):
    repo,svc,pid,e,d,p=scenario
    start=repo.state_token(),formation_file_token(repo.path)
    orig=svc.get(pid)
    goals={'1':'attack','2':'hp'}
    val=p.calculated_combat_metric(1,'crit_pp')['exact']
    events=[]
    result=integration.preview_goal_integrated_loadouts(repo,pid,d,goals,['2','1'],
        locked_members=('1',),minimum_goals={'1':[('crit_pp',val,False)]},progress=events.append)
    assert not result['joint_optimal'] and result['mandatory_met']
    assert result['remolding']['members'][1]['remolding_uids']==['s0','v0']
    assert not set(result['remolding']['members'][2]['remolding_uids']) & {'s0','v0'}
    assert result['remolding']['remolding_character_priority_order']==['daiyan']
    assert result['remolding']['solver']['backend']
    assert svc.get(pid)==orig and (repo.state_token(),formation_file_token(repo.path))==start
    assert events[0].startswith('1/2') and any(e.startswith('2/2') for e in events)
    bad=deepcopy(result); bad['mandatory_met']=False
    with pytest.raises(ValueError,match='목표'):
        integration.apply_integrated_loadouts(repo,pid,bad,expected_token=start)
    assert svc.get(pid)==orig
    # The valid result is accepted with the unchanged current revision.
    start=repo.state_token(),formation_file_token(repo.path)
    saved=integration.apply_integrated_loadouts(repo,pid,result,expected_token=start)
    assert saved['members'][0]['remolding_uids']==['s0','v0']
    assert saved['members'][1]['remolding_uids']==result['remolding']['members'][2]['remolding_uids']
    with pytest.raises(ValueError,match='변경'):
        integration.apply_integrated_loadouts(repo,pid,result,expected_token=start)


def test_combined_rollback(scenario,monkeypatch):
    repo,svc,pid,e,d,p=scenario
    from gfl2tool.services.formation_preferences import FormationMemberPreferenceStore
    start=repo.state_token(),formation_file_token(repo.path)
    orig=svc.get(pid)
    result=integration.preview_goal_integrated_loadouts(repo,pid,d,{'1':'attack','2':'hp'},['1','2'])
    original=FormationMemberPreferenceStore.save
    def fail(self,payload):
        original(self,payload)
        raise OSError('injected')
    monkeypatch.setattr(FormationMemberPreferenceStore,'save',fail)
    with pytest.raises(OSError,match='injected'):
        integration.apply_integrated_loadouts(repo,pid,result,expected_token=start)
    assert svc.get(pid)==orig and not FormationMemberPreferenceStore(repo.path.parent).path.exists()


def test_multimetric_bound_never_excludes_feasible_completion():
    from gfl2tool.services.final_panel_pruning import MultiMetricTradeoffBound
    rng = Random(578)
    tightened = 0
    for _ in range(100):
        dims = [('1','attack'),('1','hp'),('2','defense')]
        contexts = {d:(F(rng.randrange(1,200)),F(1),F(7),F(0)) for d in dims}
        vectors = [{str(u):{d:(F(rng.randrange(80)),F(rng.randrange(80))) for d in ds}
                    for u in range(3)} for ds in (dims[:2],dims[:2],dims[2:])]
        suffix = [dict.fromkeys(dims,(F(0),F(0))) for _ in range(len(vectors)+1)]
        for i in reversed(range(len(vectors))):
            suffix[i] = dict(suffix[i+1])
            for d in next(iter(vectors[i].values())):
                x,y = suffix[i][d]
                suffix[i][d] = (x+max(v[d][0] for v in vectors[i].values()),y+max(v[d][1] for v in vectors[i].values()))
        envelope = MultiMetricTradeoffBound(contexts,vectors,suffix,lambda:None)
        def actual(sums):
            return {d:(a+sums[d][0])*(b+sums[d][1]/100)+c for d,(a,b,c,_) in contexts.items()}
        for i in range(len(vectors)+1):
            sums = dict.fromkeys(dims,(F(0),F(0)))
            for v in vectors[:i]:
                for d,(x,y) in v['0'].items():
                    sums[d] = (sums[d][0]+x,sums[d][1]+y)
            raw = actual({d:(sums[d][0]+suffix[i][d][0],sums[d][1]+suffix[i][d][1]) for d in dims})
            upper = envelope.tighten(i,contexts,sums,raw)
            assert all(upper[d] <= raw[d] for d in dims)
            tightened += sum(upper[d] < raw[d] for d in dims)
            for choices in product(*(list(v) for v in vectors[i:])):
                completed = dict(sums)
                for v,u in zip(vectors[i:],choices):
                    for d,(x,y) in v[u].items():
                        completed[d] = (completed[d][0]+x,completed[d][1]+y)
                assert all(value <= upper[d] for d,value in actual(completed).items())
    assert tightened > 0


def test_multi_goal_exact_oracle_and_budget(monkeypatch):
    from itertools import permutations
    from gfl2tool.services.final_panel_keys import FIELDS
    from gfl2tool.services.final_panel_parts import FLAT
    e,d,p,w,parts,keys,rebuild = setup(monkeypatch)
    rng = Random(578)
    plans = [{str(i+1):{'weapon':ws[i],'keys':[ks[i],None,None],'parts':{'1':ps[i],'2':qs[i]}}
              for i in range(2)} for ws,ks,ps,qs in product(permutations(('10','11','12'),2),permutations('abc',2),permutations('abc',2),permutations('xyz',2))]
    for trial in range(6):
        for v in (w['12'],parts['c'],parts['z'],keys['c']):
            for f in v:
                if v is keys['c'] and f in (2,3,5): continue
                v[f] = F(rng.randrange(100),rng.choice((1,2,10)))
        rebuild()
        order = rng.sample(list(d),2)
        goals = dict(zip(order,rng.sample(list(FIELDS),2)))
        minima = {pos:tuple((m,p.calculated_combat_metric(int(pos),m)['exact']+rng.choice((-3,3,10)),ignore)
                         for m,ignore in zip(rng.sample(list(FIELDS),2),(False,True))) for pos in d}
        def objective(plan):
            values = {}
            changes = 0
            for pos,row in plan.items():
                v = w[row['weapon']]; ps = [parts[u] for u in row['parts'].values()]; k=keys[row['keys'][0]]
                for m,f in FIELDS.items():
                    rate = v[f]+sum(x[f] for x in ps)+k[f]+3
                    values[pos,m] = ((100*int(pos)+v[FLAT[m]]+sum(x[FLAT[m]] for x in ps))*(F(6,5)+rate/100)+7 if m in FLAT else 30+rate)
                changes += int(row['weapon']!=d[pos]['weapon'])+int(row['keys'][0]!=d[pos]['keys'][0])+sum(row['parts'][s]!=u for s,u in d[pos]['parts'].items())
            return tuple(int(values[pos,m]>=a) if ignore else min(values[pos,m],a) for kind in (False,True) for pos in order for m,a,ignore in minima[pos] if kind==ignore)+tuple(values[pos,goals[pos]] for pos in order)+(-changes,)
        expected = max(map(objective,plans))
        last = objective(d)
        for budget in (1,32,512,100000):
            result = solve(e,d,p,goals,order,minimum_goals=minima,node_budget=budget)
            value = objective(result['loadouts'])
            assert last <= value <= expected
            last = value
            assert result['nodes'] <= budget
        assert result['optimal'] and last == expected
        attach_panel_comparison(e,p,d,result)


def test_goal_summary_distinguishes_optional_and_unknown():
    from gfl2tool.services.final_panel_comparison import minimum_goal_status,minimum_goal_summary
    rows = [dict(met=True,ignore=False,actual=80,search_complete=True),
            dict(met=False,ignore=True,actual=70,search_complete=True),
            dict(met=False,ignore=False,actual=None,search_complete=False),
            dict(met=False,ignore=True,actual=60,search_complete=False)]
    assert [minimum_goal_status(r) for r in rows] == ['충족','미달 · 우선순위 기준','계산 불가','미달 · 탐색 제한']
    assert minimum_goal_summary({'minimum_goals':{'1':rows}}) == dict(required_met=1,required_total=2,optional_met=0,optional_total=2,unavailable=1,incomplete=1)


def test_global_equivalence_preserves_incumbents_and_all_slot_profiles():
    slots = [('1','parts',0,'old',[]), ('2','parts',1,'copy0',[]),
             ('3','keys',0,'copy0',[]), ('3','parts',2,'required',[])]
    d1,d2,d3,d4 = ('1','attack'),('2','hp'),('3','crit_pp'),('3','defense')
    copies = [f'copy{i}' for i in range(80)]
    vectors = [
        {**{u:{d1:(5,2)} for u in copies}, 'old':{d1:(5,2)},
         'different':{d1:(5,2)}, 'local':{d1:(5,2)}, '':{d1:(0,0)}},
        {**{u:{d2:(3,7)} for u in copies}, 'old':{d2:(3,7)}, 'different':{d2:(3,8)}},
        {'copy0':{d3:(9,0)}}, {'required':{d4:(4,2)}}]
    reduced, report = prune_multi_metric_candidates(slots,vectors,lambda:None,comparison_budget=0)
    assert report['equivalent_resources_pruned']==79
    assert set(reduced[0])=={'old','copy0','different','local',''}
    assert set(reduced[1])=={'old','copy0','different'}
    assert reduced[2:]==vectors[2:]
    assert len(vectors[0])==84
    def rank(vs):
        return max((sum(v[u][d][0] for v,u,d in zip(vs,ids,(d1,d2,d3,d4))),
                    sum(v[u][d][1] for v,u,d in zip(vs,ids,(d1,d2,d3,d4))),
                    -sum(u!=s[3] for u,s in zip(ids,slots)))
                   for ids in product(*vs)
                   if len({(s[1],u) for s,u in zip(slots,ids) if u})==sum(bool(u) for u in ids))
    assert rank(vectors)==rank(reduced)


def test_global_equivalence_survives_comparison_budget():
    slots=[(str(i),'parts',i,f'old{i}',[]) for i in range(5)]
    vectors=[]
    for i,slot in enumerate(slots):
        d=(str(i),'attack'); c=(str(i),'crit_pp')
        vectors.append({f'old{i}':{d:(0,0),c:(0,0)}, **{
            f'{group}:{j}':{d:(group,0),c:(10-group,0)}
            for group in range(10) for j in range(100)}})
    reduced,r=prune_multi_metric_candidates(slots,vectors,lambda:None,comparison_budget=0)
    assert r['equivalent_resources_pruned']==950
    assert r['candidate_edges_before']==5005 and r['candidate_edges_after']==255
    assert r['dominance_comparisons']==0
    assert all(slot[3] in v for slot,v in zip(slots,reduced))
