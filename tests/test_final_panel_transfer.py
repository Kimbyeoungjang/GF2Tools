from copy import deepcopy
from random import Random
import pytest
from gfl2tool.services.final_panel_transfer import build_transfer_guide, format_transfer_guide
from gfl2tool.services.final_panel_joint import optimize_final_panel_joint
from test_final_panel_joint import setup


def result(e,target,**kw):
    return dict(binding=e._binding(),loadouts=target,confirmed=False,**kw)


def replay(before, guide):
    weapons={p:r['weapon'] for p,r in before.items()}
    parts={(r['weapon'],s):u for r in before.values() for s,u in r['parts'].items() if u}
    keys={(p,i):u for p,r in before.items() for i,u in enumerate(r['keys']) if u}
    for s in guide['steps']:
        if s['action']=='weapon_cycle':
            moves=s['moves']
            assert set(m['uid'] for m in moves)==set(m['old'] for m in moves)
            for m in moves:
                assert weapons[m['position']]==m['old']
                assert all(w!=m['old'] for w,_ in parts)
            weapons.update({m['position']:m['uid'] for m in moves})
        elif s['kind']=='weapon':
            p=s['position']
            assert weapons[p]==s['weapon'] and s['uid'] not in weapons.values()
            assert all(w!=s['weapon'] for w,_ in parts)
            weapons[p]=s['uid']
        else:
            if s['kind']=='parts':
                assert weapons[s['position']]==s['weapon']
                ledger,address=parts,(s['weapon'],s['slot'])
            else:
                ledger,address=keys,(s['position'],s['slot'])
            if s['action']=='remove':
                assert ledger.pop(address)==s['uid']
            else:
                assert address not in ledger and s['uid'] not in ledger.values()
                ledger[address]=s['uid']
        assert len(set(weapons.values()))==len(weapons)
        assert len(set(parts.values()))==len(parts)
        assert len(set(keys.values()))==len(keys)
    return weapons,parts,keys


def assert_target(before,target,guide):
    weapons,parts,keys=replay(before,guide)
    assert weapons=={p:r['weapon'] for p,r in target.items()}
    assert parts=={(r['weapon'],s):u for r in target.values() for s,u in r['parts'].items() if u}
    assert keys=={(p,i):u for p,r in target.items() for i,u in enumerate(r['keys']) if u}


def test_no_change(monkeypatch):
    e,d,*_=setup(monkeypatch)
    assert build_transfer_guide(e,d,result(e,deepcopy(d)))==dict(steps=[],weapon_cycles=0,reattached_parts=0,manual_only=True)


@pytest.mark.parametrize('weapons',[('10','11'),('11','10'),('12','10'),('11','12'),('10','12')])
def test_weapon_chains_and_cycles(monkeypatch,weapons):
    e,d,*_=setup(monkeypatch); t=deepcopy(d)
    for p,w in zip(t,weapons): t[p]['weapon']=w
    g=build_transfer_guide(e,d,result(e,t)); assert_target(d,t,g)
    assert g['weapon_cycles']==int(weapons==('11','10'))
    assert g['reattached_parts']==sum(d[p]['weapon']!=t[p]['weapon'] for p in d)*2
    if weapons==('11','12'): assert [s['position'] for s in g['steps'] if s['action']=='replace']==['2','1']
    if weapons==('12','10'): assert [s['position'] for s in g['steps'] if s['action']=='replace']==['1','2']


def test_mixed_moves_and_render(monkeypatch):
    e,d,*_=setup(monkeypatch); t=deepcopy(d)
    t['1']['weapon'],t['2']['weapon']='11','10'
    t['1']['parts']['1'],t['2']['parts']['1']='b','a'
    t['1']['keys'][0],t['2']['keys'][0]='b','a'; t['1']['keys'][1]='c'
    g=build_transfer_guide(e,d,result(e,t,fill_empty_keys=True)); assert_target(d,t,g)
    assert g['reattached_parts']==2
    text=format_transfer_guide(e,g,{'1':'인형 A','2':'인형 B'},lambda p,k,s,u:f'장비 {u}')
    assert '수동 확인 필요' in text and '임시 무기' in text and '공용키 2' in text
    assert text.index('해제')<text.index('무기 순환 교환')<text.rindex('장착:')


@pytest.mark.parametrize('bad',['stale','baseline','external_weapon','external_part','unknown_key','empty_key','skipped','unknown_part','locked','owner_mismatch','hidden_part'])
def test_reject_invalid_source_or_target(monkeypatch,bad):
    e,d,*_=setup(monkeypatch);t=deepcopy(d);r=result(e,t)
    if bad=='stale':r['binding']={}
    if bad=='baseline':d=deepcopy(d);d['1']['weapon']='12'
    if bad=='external_weapon':t['1']['weapon']='external'
    if bad=='external_part':e.parts['c']['weapon_uid']='external';t['1']['parts']['1']='c'
    if bad=='unknown_key':t['1']['keys'][0]='f'
    if bad=='empty_key':t['1']['keys'][1]='c'
    if bad=='skipped':t['1']['weapon']='12';r['skipped']={'1':'고정'}
    if bad=='locked':t['1']['weapon']='12';r['locked_members']=('1',)
    if bad=='owner_mismatch':t['1']['weapon']='12';e.weapons['10']['equipped_doll_id']='9'
    if bad=='hidden_part':t['1']['weapon']='12';e.parts['c']['weapon_uid']='10'
    if bad=='unknown_part':t['1']['parts']['1']=None
    with pytest.raises(ValueError):build_transfer_guide(e,d,r)


def test_optimizer_output_and_random_permutations(monkeypatch):
    e,d,p,*_=setup(monkeypatch); original=deepcopy(d)
    r=optimize_final_panel_joint(e,p,d,{'1':'attack','2':'hp'},['1','2'],complete_part_owners=True)
    assert_target(d,r['loadouts'],build_transfer_guide(e,d,r))
    rng=Random(558)
    for _ in range(80):
        t=deepcopy(d); ws=rng.sample(['10','11','12'],2); ps=rng.sample(['a','b','c'],2); ks=rng.sample(['a','b','c'],2)
        for i,pos in enumerate(t):t[pos]['weapon']=ws[i];t[pos]['parts']['1']=ps[i];t[pos]['keys'][0]=ks[i]
        g=build_transfer_guide(e,d,result(e,t));assert_target(d,t,g)
        assert g==build_transfer_guide(e,d,result(e,t))
    assert d==original


def test_three_weapon_cycle(monkeypatch):
    e,d,*_=setup(monkeypatch)
    e.members['3']='3'
    d['3']={'weapon':'12','parts':{'1':'c','2':'z'},'keys':['c',None,None]}
    e.weapons['12'].update(owner_reference_status='verified',equipped_doll_id='3')
    e.dolls['3']={'weapon_uid':'12'}
    for u in ('c','z'): e.parts[u]['weapon_uid']='12'
    e.weapon_slots['12']=[{'attachment_uid':u} for u in ('c','z')]
    t=deepcopy(d)
    for p,w in zip(t,('11','12','10')): t[p]['weapon']=w
    g=build_transfer_guide(e,d,result(e,t)); assert_target(d,t,g)
    assert g['weapon_cycles']==1 and g['reattached_parts']==6
    assert len(next(s for s in g['steps'] if s['action']=='weapon_cycle')['moves'])==3
