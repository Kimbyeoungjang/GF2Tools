"""Offline research generator. Run only against the manually supplied pinned Base ZIP.
No client file discovery, network access, account data or raw command output.
Use a temporary output path and compare the generated numeric catalog before updating it.
"""
import argparse
import struct,zipfile,collections
def var(b,p):
 v=0;s=0
 while True:
  c=b[p];p+=1;v|=(c&127)<<s
  if c<128:return v,p
  s+=7
  if s>70:raise ValueError('varint')
def fields(b):
 p=0;out=collections.defaultdict(list)
 while p<len(b):
  t,p=var(b,p);f,w=t>>3,t&7
  if not f:raise ValueError('field')
  if w==0:v,p=var(b,p)
  elif w==2:
   n,p=var(b,p);v=b[p:p+n];p+=n
  elif w in (1,5):n=8 if w==1 else 4;v=b[p:p+n];p+=n
  else:raise ValueError(w)
  if p>len(b):raise ValueError('truncated')
  out[f].append(v)
 return dict(out)
def recs(Z,name):
 b=Z.read(name+'.bytes');n=struct.unpack_from('<I',b)[0]; data=b[4+n:];return [fields(x) for x in fields(data)[1]]

from hashlib import sha256
from pathlib import Path
from collections import Counter, deque
from pprint import pformat
from gfl2tool.services.doll_combat.profile import _rank_catalog
from gfl2tool.services.doll_combat.skill_source_catalog import RAW_SKILL_FIELDS,SOURCE_SHA256
from gfl2tool.services.combat_key_catalog import KEY_CATALOG


def generate(Z,output):
    for n,h in (SOURCE_SHA256 | {'BattleBuffData':'de282734434a017aa6ceff8ac7d341999e7b5a09c5261c419255dbec15074bc4','GunGradeData':'c6f26a13d1232a56d447983c709365525401a08f0940cb3588bf569e21797fee'}).items():
     if sha256(Z.read(n+'.bytes')).hexdigest()!=h: raise ValueError(f'Pinned table mismatch: {n}')
    
    def index(n):
     rows=recs(Z,n); d={r[1][0]:r for r in rows}; assert len(d)==len(rows); return d
    s,b,g=(index(n) for n in ('BattleSkillData','BattleBuffData','GunGradeData'))
    def packed(vals):
     out=[]
     for v in vals:
      if type(v)==int: out.append(v); continue
      p=0
      while p<len(v): i,p=var(v,p);out.append(i)
     return tuple(out)
    def number(v):
     try: return int(v)
     except (ValueError,TypeError): return None
    
    def strings(r,f,sep=b';'):
     return [v for x in r.get(f,()) if type(x)==bytes for v in x.split(sep) if v]
    
    def opcodes(r,f,sep=b';'):
     return tuple(number(v.split(b',')[0]) for v in strings(r,f,sep))
    
    def facts(kind,i):
     r=(s if kind=='skill' else b)[i]; edges=[]; unresolved=[]; attacks=[]; gains=[]
     def edge(field,j,target_type,target,tag=None):
      if target is None or target<=0: unresolved.append((field,j,tag)); return
      edges.append((field,j,target_type,target,tag))
     def commands(f):
      for j,c in enumerate(strings(r,f)):
       p=c.split(b','); op=number(p[0]); a=number(p[1]) if len(p)>1 else None
       if op in (5,6) and len(p)>2: edge(f,j,'buff',number(p[2]),op)
       elif kind=='skill' and op==13 and len(p)>1: edge(f,j,'skill',a,op)
       if kind=='skill' and op==1 and len(p)>3 and p[2]==b'pow':
        coef=number(p[3]);
        if coef is not None: attacks.append((j,coef))
       if kind=='skill' and op==7 and a is not None:gains.append((j,a))
     if kind=='skill':
      for j,x in enumerate(strings(r,3)):
       p=x.split(b','); edge(3,j,'skill',number(p[1]) if len(p)==2 else None,number(p[0]))
      for j,x in enumerate(strings(r,8,b',')):edge(8,j,'buff',number(x))
      commands(17)
      return (tuple(edges), tuple(unresolved), opcodes(r,17),tuple(attacks),tuple(gains), ())
     for j,v in enumerate(r.get(26,())):edge(26,j,'skill',v if type(v)==int else None)
     commands(30)
     # Condition opcodes are structural; not interpreted as runtime conditions.
     return (tuple(edges),tuple(unresolved),opcodes(r,30),(),(),opcodes(r,23,b'|'))
    
    ranks={}; upgrades={}; roots={('skill',i) for i in RAW_SKILL_FIELDS}
    for (did,rank),rows in sorted(_rank_catalog()[0].items()):
     gid=rows[0]['grade_record_id']; r=g[gid]; assert r[2]==[did]
     ids=packed(r.get(5,[])); ranks[did,rank]=ids
     upgrade_ids=packed(r.get(4,[])); upgrades[did,rank]=upgrade_ids
     if any(i not in s for i in upgrade_ids): raise ValueError("Grade field4 missing skill record")
     for i in ids+upgrade_ids:
      if i in s:roots.add(('skill',i))
      if i in b:roots.add(('buff',i))
    key_roots={k:entry[1] for k,entry in KEY_CATALOG.items() if entry[0] in (3,5) and entry[1] in s}
    roots.update(('skill',i) for i in key_roots.values())
    # Deliberately bounded catalog. Every node includes all typed reference edges;
    # nodes outside the three-hop closure remain visible as not catalogued.
    queue=deque((x,0) for x in sorted(roots)); seen=set(); data={}
    while queue:
     (kind,i),depth=queue.popleft()
     if (kind,i) in seen:continue
     seen.add((kind,i)); row=facts(kind,i);data[kind,i]=row
     if depth<3:
      for _field,_,t,j,op in row[0]:
       if op==6 and _field in (17,30):continue # removal is not a grant path
       if j in (s if t=='skill' else b):queue.append(((t,j),depth+1))
    stability_operands = {}
    for kind, sid in sorted(data):
     if kind!='skill': continue
     values = []
     for j, cmd in enumerate(strings(s[sid],17)):
      parts=cmd.split(b',')
      if len(parts)>1 and parts[0]==b'2' and parts[1].isdigit():
       values.append((j,int(parts[1])))
     if values: stability_operands[sid]=tuple(values)
    # Distinguish a genuine missing raw record from a deliberately bounded catalog.
    missing=tuple(sorted({(t,j) for v in data.values() for _,_,t,j,_ in v[0] if j not in (s if t=='skill' else b)}))
    # Numeric raw metadata only. No game command strings, localization, or assets.
    file=output
    file.write_text('''"""Derived numeric reference graph from manually supplied revision 1216453 tables.
No raw commands, descriptions, assets or automatic execution. Edge tags are raw operands.
Node tuple: edges, unresolved, command opcodes, literal pow arguments, opcode7 operands, condition opcodes.
"""\n\n'''+ 'GRAPH_SOURCE_SHA256 = '+pformat({n:sha256(Z.read(n+'.bytes')).hexdigest() for n in ('BattleSkillData','BattleBuffData','GunGradeData')})+'\n\n'+ 'GRADE_AUXILIARY_IDS = '+pformat(ranks,width=120)+'\n\n'+ 'GRADE_UPGRADE_IDS = '+pformat(upgrades,width=120)+'\n\n'+ 'KEY_ROOT_SKILLS = '+pformat(key_roots,width=120)+'\n\n'+ 'GRAPH_NODES = '+pformat(dict(sorted(data.items())),width=130)+'\n\n'+ 'MISSING_RAW_NODES = '+pformat(missing,width=120)+'\n\n'+ 'SKILL_OPCODE2_OPERANDS = '+pformat(stability_operands,width=120)+'\n',encoding='utf-8')
    print('ranks',len(ranks),'distinct aux',len({i for r in ranks.values() for i in r}),'roots',len(roots),'nodes',Counter(k for k,i in data),'edges',sum(len(v[0]) for v in data.values()),'missing',len(missing),'key roots',len(key_roots),'bytes',file.stat().st_size)
    print('aux missing',sorted({i for r in ranks.values() for i in r if i not in s and i not in b}))
    from gfl2tool.services.doll_combat.skill_source_catalog import REPLACEMENT_FIELD_PAIRS
    # All direct parent references in the declared arrays, not positional guesses.
    pairs={(a,c) for _,_,_,before,after in REPLACEMENT_FIELD_PAIRS for a in before for c in after if s[c].get(10)==[a]}
    changes={}
    for a,c in sorted(pairs):
     before,after=s[a],s[c]
     fields_changed=tuple(f for f in sorted(set(before)|set(after)) if before.get(f)!=after.get(f))
     before_commands,after_commands=strings(before,17),strings(after,17)
     changes[a,c]=(fields_changed,before_commands==after_commands)
    with file.open('a',encoding='utf-8') as out:out.write('\nVARIANT_FIELD_CHANGES = '+pformat(changes,width=120)+'\n')
    print('direct pair count',len(changes),'changed field17',sum(not v[1] for v in changes.values()))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('base_zip',type=Path)
    p.add_argument('output',type=Path)
    a=p.parse_args()
    if a.output.exists():
        p.error('Use a new output file')
    with zipfile.ZipFile(a.base_zip) as z:
        generate(z,a.output)
