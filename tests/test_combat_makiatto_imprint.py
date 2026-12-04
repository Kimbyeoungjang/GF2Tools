"""Explicit imprint lifecycle and key receipt contracts."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.mechanics import resolve_doll_mechanics


def run(events, rank=4, keys=None, mechanic='makiatto_imprint_observations', did=1034):
    return resolve_doll_mechanics(revision='1216453', doll_id=did, rank=rank, mechanic=mechanic,
        state={'key_ids':[921034,92103401] if keys is None else keys,'events':events})['result']


def ev(n, kind, **kw):
    return dict(event=kind, occurrence=n, **kw)


def prefix(hit=True):
    return [ev(1,'turn_start',turn=1),ev(2,'attack',skill_id=103404011,target_id=91,hit_observed=hit)]


def terrain(tile=10, complete=True):
    return ev(3,'terrain_spawn',attack_occurrence=2,terrain_id=1,tile_id=tile,complete_candidates_observed=complete,
              candidates=[dict(id=10,distance=1,empty=True),dict(id=11,distance=1,empty=True),dict(id=12,distance=0,empty=False),dict(id=13,distance=2,empty=True)])


def spawn(n=4):
    return ev(n,'summon_spawn',attack_occurrence=2,summon_id=7,model_id=103409,tile_id=20)


def pulse(n=5, phase='spawn', action=None, buffs=None, immediate=None, complete=True, d=3):
    return ev(n,'summon_pulse',summon_id=7,phase=phase,action_id=action,
              targets=[dict(id=91,distance=1),dict(id=92,distance=d),dict(id=93,distance=4)],
              buff_targets=[91,92] if buffs is None else buffs,immediate_targets=[92] if immediate is None else immediate,
              complete_targets_observed=complete)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('tile',[10,11,13])
@pytest.mark.parametrize('complete',[False,True])
def test_terrain_selection(rank,tile,complete,did=1034):
    events=prefix()+[terrain(tile,complete),ev(4,'terrain_occupancy',tile_id=tile,high_ground_observed=True),ev(5,'terrain_remove',terrain_id=1),ev(6,'terrain_occupancy',tile_id=tile,high_ground_observed=False)]
    orig=deepcopy(events); out=run(events,rank)
    _,t,o,_,end=out['observations']
    assert t['nearest_observed_tiles']==[10,11]
    assert t['nearest_matches'] is (False if tile==13 else True if complete else None)
    assert o['nominal_damage_bonus_permille']==800 and o['nominal_crit_damage_bonus_permille']==300
    assert not end['generated_high_ground'] and not out['terrain'][1]['active'] and events==orig
    assert out['damage_scoring'] is False


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('d',[0,2,3,4,8])
@pytest.mark.parametrize('complete',[True,False])
def test_summon_pulse(rank,d,complete,did=1034):
    events=prefix()+[terrain(),spawn(),pulse(d=d,complete=complete),ev(6,'turn_start',turn=2),ev(7,'summon_move',summon_id=7,tile_id=22),pulse(8,'action_end',11,buffs=[91],immediate=[],d=4),ev(9,'summon_remove',summon_id=7)]
    out=run(events,rank); p=out['observations'][3]; q=out['observations'][5]
    assert p['expected_observed_targets']==([91,92] if d<=3 else [91])
    assert p['coverage_matches'] is (False if d>3 else True if complete else None)
    assert p['spawn_immediate_exception_matches'] is True and p['nominal_duration_turns']==2 and p['buff_id']==401012
    assert q['spawn_immediate_exception_matches'] is None and q['coverage_matches'] is True
    assert out['summons'][7]['tile_id']==22 and not out['summons'][7]['active']


@pytest.mark.parametrize('bad',['key','miss','skill','model','reuse_spawn','stale','occupied','duplicate_tile','duplicate_terrain','wrong_ref','pulse_reuse','pulse_unknown','immediate_unknown','after_remove','action_reuse','late_spawn','bool_distance','duplicate_target','bool_model','turn_skip'])
def test_reject(bad,did=1034):
    events=prefix()+[terrain(),spawn(),pulse()]; keys=[921034,92103401]
    if bad=='key': keys.pop()
    elif bad=='miss': events[1]['hit_observed']=False
    elif bad=='skill': events[1]['skill_id']=10340101
    elif bad=='model': events[3]['model_id']=103408
    elif bad=='reuse_spawn': events.append(dict(spawn(6),summon_id=8))
    elif bad=='stale': events[2]=ev(3,'turn_start',turn=2)
    elif bad=='occupied': events[2]['tile_id']=12
    elif bad=='duplicate_tile': events[2]['candidates'].append(dict(id=10,distance=2,empty=True))
    elif bad=='duplicate_terrain': events.append(dict(terrain(),occurrence=6))
    elif bad=='wrong_ref': events[2]['attack_occurrence']=1
    elif bad=='pulse_reuse': events.append(pulse(6))
    elif bad=='pulse_unknown': events[4]['buff_targets'].append(94)
    elif bad=='immediate_unknown': events[4]['immediate_targets'].append(93)
    elif bad=='after_remove': events.extend([ev(6,'summon_remove',summon_id=7),pulse(7,'action_end',1)])
    elif bad=='action_reuse': events.extend([pulse(6,'action_end',1),pulse(7,'action_end',1)])
    elif bad=='late_spawn': events[4:]=[ev(5,'turn_start',turn=2),pulse(6)]
    elif bad=='bool_distance': events[4]['targets'][0]['distance']=True
    elif bad=='duplicate_target': events[4]['targets'].append(dict(id=91,distance=2))
    elif bad=='bool_model': events[3]['model_id']=True
    elif bad=='turn_skip': events.append(ev(6,'turn_start',turn=3))
    with pytest.raises(ValueError): run(events,keys=keys)


@pytest.mark.parametrize('hp',[1,1999,2000,2001])
@pytest.mark.parametrize('effect',[False,True])
def test_status(hp,effect,did=1034):
    out=run(prefix()+[terrain(),spawn(),pulse(immediate=[91]),ev(6,'summon_status',summon_id=7,max_hp=hp,hp=hp,buff_received=effect,displacement_received=effect,control_received=effect)])
    assert out['observations'][3]['spawn_immediate_exception_matches'] is False
    r=out['observations'][-1]
    assert r['hp_cap_matches'] is (hp<=2000)
    assert r['buff_immunity_matches'] is r['displacement_immunity_matches'] is r['control_immunity_matches'] is (not effect)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('distance',[0,3,4,9,None])
@pytest.mark.parametrize('complete',[True,False])
@pytest.mark.parametrize('before',[0,2,3])
def test_replacement(rank,distance,complete,before,did=1034):
    sid=10340711 if rank<4 else 10340712
    event=ev(1,'pro_replacement',skill_id=sid,ally_distances=[] if distance is None else [dict(id=20,distance=distance)],complete_allies_observed=complete,isolation_stack_observed=1,defense_stacks_before=before,defense_stacks_after=min(3,before+2),point_cap=6,points_before=4,points_after=6)
    r,=run([event],rank,[203403],'makiatto_key_observations')['observations']
    expected=0 if distance is not None and distance<=3 else 1 if complete else None
    assert r['nominal_isolation_stack']==expected and r['isolation_matches'] is (None if expected is None else expected==1)
    assert r['coefficient_permille']==1300 and r['nominal_stability_damage']==2
    assert r['defense_minus_nominal']==r['points_minus_nominal']==0


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('on_tile',[True,False])
@pytest.mark.parametrize('kind',['shield','chain','chain_key','pro','pro_key'])
def test_cleanse(rank,on_tile,kind,did=1034):
    keys=[203404]
    pro=10340701 if rank<4 else 10340702; chain=10340501 if rank==0 else 10340502
    if kind=='chain_key': keys.append(203401)
    if kind=='pro_key': keys.append(203403)
    sid={'shield':10340401 if rank<2 else 10340403 if rank==6 else 10340402,'chain':chain,'chain_key':chain+10,'pro':pro,'pro_key':pro+10}[kind]
    before=[330101,330301]; after=[] if on_tile else before
    r,=run([ev(1,'ice_tile_cleanse',skill_id=sid,ice_tile_observed=on_tile,debuffs_before=before,debuffs_after=after,extra_movement_observed=3*on_tile)],rank,keys,'makiatto_key_observations')['observations']
    assert r['cleanse_matches'] and r['movement_minus_nominal']==0


@pytest.mark.parametrize('bad',['no_key','wrong_rank','wrong_variant','unknown_debuff','bool_movement','duplicate_debuff','other_skill'])
def test_cleanse_reject(bad,did=1034):
    keys=[203404]; event=ev(1,'ice_tile_cleanse',skill_id=10340702,ice_tile_observed=True,debuffs_before=[330101],debuffs_after=[],extra_movement_observed=3)
    if bad=='no_key': keys=[203403]
    elif bad=='wrong_rank': event['skill_id']=10340701
    elif bad=='wrong_variant': event['skill_id']=10340712
    elif bad=='unknown_debuff': event['debuffs_before']=[401012]
    elif bad=='bool_movement': event['extra_movement_observed']=True
    elif bad=='duplicate_debuff': event['debuffs_before']=[330101,330101]
    elif bad=='other_skill': event['skill_id']=10340101
    with pytest.raises(ValueError): run([event],4,keys,'makiatto_key_observations')


@pytest.mark.parametrize('active',[True,False])
@pytest.mark.parametrize('removed',[True,False])
def test_taunt_status(active,removed,did=1034):
    events=prefix()+[terrain(),spawn(),pulse()]
    if removed:
        events.extend([ev(6,'summon_status',summon_id=7,max_hp=2000,hp=0,buff_received=False,displacement_received=False,control_received=False),ev(7,'summon_remove',summon_id=7)])
    events.append(ev(8,'taunt_status',summon_id=7,target_id=91,active_observed=active))
    out=run(events)
    row=out['observations'][-1]
    assert row['defeat_cleanup_matches'] is (not active if removed else None)
    assert out['taunts'][0]['active_observed'] is active and out['taunts'][1]['active_observed'] is True


@pytest.mark.parametrize('kind',['summon_move','summon_pulse'])
def test_dead_summon_no_action(kind,did=1034):
    events=prefix()+[terrain(),spawn(),pulse(),ev(6,'summon_status',summon_id=7,max_hp=2000,hp=0,buff_received=False,displacement_received=False,control_received=False)]
    events.append(ev(7,kind,summon_id=7,tile_id=22) if kind=='summon_move' else pulse(7,'action_end',1))
    with pytest.raises(ValueError): run(events)


def test_unknown_taunt_status(did=1034):
    with pytest.raises(ValueError): run(prefix()+[terrain(),spawn(),pulse(),ev(6,'taunt_status',summon_id=7,target_id=93,active_observed=True)])


def test_unsupported_doll(did=1034):
    with pytest.raises(ValueError): run([],did=1035)
