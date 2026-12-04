"""Optional pre-cast movement hypothesis on the declared battle grid."""
from heapq import heappop, heappush

from .receipts import _int, _shape


def configure_movement(raw, size, blocked):
    _shape(raw, ('budget','terrain_costs','assume_cardinal_steps','assume_enter_tile_cost',
                 'assume_live_enemies_block_walk','assume_one_budget_per_primary_cast',
                 'assume_no_extra_action_walk'))
    if any(v is not True for k,v in raw.items() if k.startswith('assume_')):
        raise ValueError('일반 이동 연구 가정 필요')
    budget = _int(raw['budget'],0,8,'정규 행동 이동력')
    rows = raw['terrain_costs']
    if type(rows) is not list or len(rows)>size[0]*size[1]:
        raise ValueError('지형 이동 비용 목록 오류')
    costs = {}
    for row in rows:
        _shape(row, ('tile','cost'))
        tile = row['tile']
        if type(tile) is not list or len(tile)!=2:
            raise ValueError('지형 좌표 [x,y] 필요')
        tile = tuple(_int(v,0,n-1,'지형 좌표') for v,n in zip(tile,size))
        if tile in costs or tile in blocked:
            raise ValueError('지형 비용 중복 또는 장애물')
        costs[tile] = _int(row['cost'],1,8,'지형 진입 비용')
    return dict(budget=budget,costs=costs)


def reachable_walks(start, size, blocked, occupied, movement):
    """Return one cheapest canonical path per reachable tile, including no move."""
    forbidden = blocked | occupied
    best = {start:(0,(start,))}
    queue = [(0,(start,),start)]
    while queue:
        cost,path,tile = heappop(queue)
        if best[tile]!=(cost,path):
            continue
        x,y = tile
        for nxt in ((x-1,y),(x,y-1),(x,y+1),(x+1,y)):
            if not (0<=nxt[0]<size[0] and 0<=nxt[1]<size[1]) or nxt in forbidden:
                continue
            total = cost+movement['costs'].get(nxt,1)
            candidate = (total,path+(nxt,))
            if total>movement['budget'] or (nxt in best and best[nxt]<=candidate):
                continue
            best[nxt] = candidate
            heappush(queue,(*candidate,nxt))
    return [(tile,dict(origin=list(start),destination=list(tile),cost=cost,
                       path=[list(t) for t in path],budget=movement['budget'],
                       actual_movement_confirmed=False))
            for tile,(cost,path) in sorted(best.items(),key=lambda row:(row[1][0],row[0]))]
