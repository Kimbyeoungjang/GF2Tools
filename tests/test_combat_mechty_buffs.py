"""Source-bound acid buff observations and independent-run comparison."""
from copy import deepcopy
import pytest
from test_combat_mechty_cycle import fixture as cycle_fixture
from test_combat_mechty_leap import fixture as leap_fixture
from test_combat_klukai_allies import result
from test_combat_observed_team import report, run


def snap(stacks=1,ticks=2):
    return dict(stacks=stacks,remaining_confirmed_ticks=ticks)


def buff(n,kind,bid,recipient,before,after,**kw):
    return dict(event=kind,occurrence=n,source_unit_id=2,recipient_id=recipient,buff_id=bid,
                before=before,after=after,isolated_observed=True,**kw)


def shift(s):
    # Leave gaps between existing occurrences, including all lineage references.
    def walk(v):
        if isinstance(v,list):
            for e in v: walk(e)
        elif isinstance(v,dict):
            for k,x in v.items():
                if k in ('occurrence','action_occurrence','anchor_occurrence','trigger_occurrence','source_occurrence') and type(x) is int:
                    v[k]=x*10
                elif k in ('loss_occurrences','fixed_losses'):
                    v[k]=[n*10 for n in x]
                else: walk(x)
    walk(s)
    return s


def add(s,rows):
    s['mechty_buff_observations']=rows
    s['event_turns']=sorted(s['event_turns']+[dict(occurrence=e['occurrence'],turn=1) for e in rows],key=lambda e:e['occurrence'])
    return s


def night(rank=6,stacks=None,delta=0):
    s=shift(cycle_fixture(rank,False,delta));bid=105107021 if rank>=3 else 105107011
    stacks=stacks if stacks is not None else 2 if rank>=3 else 1
    return add(s,[buff(31,'grant',105107,1,None,snap(),source_occurrence=30),
                  buff(32,'grant',105107,2,None,snap(),source_occurrence=30),
                  buff(33,'grant',bid,2,None,snap(stacks),source_occurrence=30),
                  buff(34,'activate',1051072,2,None,snap(1,None),parent_buff_id=105107),
                  buff(41,'consume',1051072,2,snap(1,None),None,attack_occurrence=40),
                  buff(42,'update',bid,2,snap(stacks),snap(stacks,1)),
                  buff(43,'remove',105107,2,snap(),None,reason='dispelled')])


@pytest.mark.parametrize('rank',range(7))
def test_night(rank):
    s=night(rank);saved=deepcopy(s);r=result(s);b=r['support_observations']['mechty_buffs']
    assert s==saved and not b['incomplete'] and not b['damage_application_confirmed']
    hit=next(h for h in r['hits'] if h['unit_id']==2)
    point=next(p for p in r['observed_context']['checkpoints'] if p['occurrence']==hit['pre_event_context_occurrence'])
    assert {x['buff_id']:x['nominal_permille'] for x in point['active_buffs'] if x['recipient_id']==2}=={105107:0,1051072:300,105107021 if rank>=3 else 105107011:200 if rank>=3 else 100}
    assert not any(x['buff_id']==1051072 for x in b['final'])
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded']=='500'
    assert 'pending_followup' not in r['coverage_flags']
    assert r['observed_context']['checkpoints'][-1]['active_buffs']==b['final'] # no auto ticks


@pytest.mark.parametrize('rank',[0,3,6])
@pytest.mark.parametrize('points',[0,1,6])
def test_leap(rank,points):
    s=shift(leap_fixture(rank,points));bid=105107011 if rank<3 else 105107021;cap=2 if rank<3 else 3
    rows=[buff(21,'grant',bid,2,None,snap(cap),source_occurrence=20)]
    if points:
        rows += [buff(n,'grant',1051091815,u,None,snap(points,1),source_occurrence=20) for n,u in [(22,1),(23,2)]]
    r=result(add(s,rows));b=r['support_observations']['mechty_buffs']
    assert not b['incomplete'];assert len(b['final'])==1+2*bool(points)
    assert all(x['nominal_permille']==points*50 for x in b['final'] if x['buff_id']==1051091815)
    assert r['by_unit'][2]['applied_damage_including_transitions']['exact_all_recorded']==str(100+100*cap)


@pytest.mark.parametrize('case',['source','recipient','rank','duplicate','before','tick','stack','activation','consume','bool','zero','bad_reason','future','clock','update_increase','unknown'])
def test_invalid(case):
    s=night();rows=s['mechty_buff_observations'];a,b,c,d,e,f,g=rows
    if case=='source': a['source_occurrence']=20
    elif case=='recipient': a['recipient_id']=99
    elif case=='rank': c['buff_id']=105107011
    elif case=='duplicate': b['recipient_id']=1;b['before']=snap()
    elif case=='before': f['before']=snap(1)
    elif case=='tick': c['after']['remaining_confirmed_ticks']=3
    elif case=='stack': c['after']['stacks']=4
    elif case=='activation': d['recipient_id']=99
    elif case=='consume': e['attack_occurrence']=10
    elif case=='bool': a['isolated_observed']=1
    elif case=='zero': a['after']['stacks']=0
    elif case=='bad_reason': g['reason']='guess'
    elif case=='future': a['source_occurrence']=40
    elif case=='clock': a['occurrence']=30
    elif case=='update_increase': f['after']=snap(3,1)
    else: a['unknown']=1
    with pytest.raises(ValueError): result(s)


def test_repeat_and_pending():
    a=night();b=night(delta=5);c=night(stacks=1)
    r=report(run(a,mode='klukai'),run(b,2,mode='klukai'),run(c,3,mode='klukai'))
    assert [g['run_ids'] for g in r['path_cohorts']]==[[1,2],[3]]
    a['mechty_buff_observations'].pop(0);a['event_turns']=[e for e in a['event_turns'] if e['occurrence']!=31]
    r=report(run(a,mode='klukai'));assert r['pending_run_ids']==[1] and not r['path_cohorts']
    assert r['runs'][0]['support_observations']['mechty_buffs']['missing_grants'][0]['recipient_id']==1


def test_legacy_unchanged():
    s=cycle_fixture();r=result(s)
    assert 'mechty_buffs' not in r['support_observations']
    assert all(not p['active_buffs'] for p in r['observed_context']['checkpoints'])


def test_alternate_parent_and_peritya_recipient():
    s=night();rows=s['mechty_buff_observations']
    # A distinct 3-tick parent is admitted only when explicitly observed.
    rows[1].update(buff_id=10510712,after=snap(1,3))
    rows[3]['parent_buff_id']=10510712
    rows[-1].update(buff_id=10510712,before=snap(1,3))
    s['members'].append(dict(unit_id=3,doll_id=1021,rank=0))
    s['mechty_cycle_observations'][0]['events'][0]['recipients'].append(3)
    s['mechty_cycle_observations'][0]['events'][1]['recipients'].append(3)
    rows.insert(3,buff(35,'grant',105107,3,None,snap(),source_occurrence=30))
    rows.sort(key=lambda e:e['occurrence'])
    s['event_turns'].append(dict(occurrence=35,turn=1))
    from test_combat_klukai_acid import event
    from test_combat_klukai_chain import loss
    s['state']['chain']['events'].append(event(44,'external_loss',target_id=93,**loss(900,850)))
    s['ally_attacks'].append(dict(unit_id=3,skill_id=10210401,loss_occurrences=[44],hit_list_complete=True,trigger_occurrence=None))
    s['event_turns'].append(dict(occurrence=44,turn=1));s['event_turns'].sort(key=lambda e:e['occurrence'])
    r=result(s);b=r['support_observations']['mechty_buffs'];assert not b['incomplete']
    assert any(e['buff_id']==10510712 for e in b['events'])
    h=next(x for x in r['hits'] if x['unit_id']==3)
    pre=next(p for p in r['observed_context']['checkpoints'] if p['occurrence']==h['pre_event_context_occurrence'])
    assert [x['buff_id'] for x in pre['active_buffs'] if x['recipient_id']==3]==[105107]
    assert r['by_unit'][3]['hits']['applied_damage']['exact_all_recorded']=='50'
    rows[3]['parent_buff_id']=105107 # actual parent for unit 2 is alternate
    with pytest.raises(ValueError): result(s)
