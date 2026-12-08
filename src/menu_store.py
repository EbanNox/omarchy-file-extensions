"""Merge only this project's menu rows, preserving other entries and comments."""
import json, os, re, tempfile
from pathlib import Path

START='  // BEGIN omarchy-file-extensions (managed; do not edit)\n'
END='  // END omarchy-file-extensions\n'
PREFIX='setup.default.file-extensions'

def parse(raw):
    # Adapted from Omarchy's MenuModel.js; see THIRD-PARTY-NOTICES.
    raw=re.sub(r'^\s*//[^\n]*(\n|$)', '', raw, flags=re.MULTILINE)
    raw=re.sub(r',(\s*[}\]])',r'\1',raw)
    def unique_pairs(pairs):
        result={}
        for key,value in pairs:
            if key in result: raise ValueError(f'Duplicate menu key: {key}')
            result[key]=value
        return result
    data=json.loads(raw,object_pairs_hook=unique_pairs)
    if not isinstance(data,dict): raise ValueError('Menu must be a JSON object')
    if 'items' in data and isinstance(data['items'],dict):
        raise ValueError('The wrapped items menu format is not supported yet; menu left unchanged')
    return data

def clean(raw):
    if raw.count(START)!=raw.count(END) or raw.count(START)>1:
        raise ValueError('Incomplete or duplicate managed section; menu left unchanged')
    if START in raw:
        a=raw.index(START)
        try: end=raw.index(END,a)
        except ValueError: raise ValueError('Managed section markers are out of order; menu left unchanged')
        inside=raw[a+len(START):end]
        if re.search(r'^\s*//\s*(?:BEGIN|END)\s+(?!omarchy-file-extensions\b)',inside,re.MULTILINE):
            raise ValueError('Another marked section is nested inside File Extensions; menu left unchanged')
        b=end+len(END)
        if a and raw[a-1]=='\n': a-=1
        raw=raw[:a]+raw[b:]
    data=parse(raw)
    if any(k==PREFIX or k.startswith(PREFIX+'.') for k in data):
        raise ValueError('Existing File Extensions entries are not managed by this installer; menu left unchanged')
    return raw,data

def missing_end_proposal(raw, tracked_keys):
    """Locate a missing end marker only when the tracked block is unambiguous.

    Return the repaired text and the last tracked key, or None when the menu
    or inventory does not provide enough evidence for a safe placement.
    """
    if raw.count(START)!=1 or END in raw or not isinstance(tracked_keys,dict) or not tracked_keys:
        return None
    try:
        data=parse(raw)
    except ValueError:
        return None
    keys=set(tracked_keys)
    if any(not isinstance(key,str) or not (key==PREFIX or key.startswith(PREFIX+'.')) for key in keys):
        return None
    # Untracked project-prefixed rows might have been added to the block.
    if {key for key in data if key==PREFIX or key.startswith(PREFIX+'.')} != keys:
        return None
    decoder=json.JSONDecoder()
    def skip(pos):
        while pos<len(raw):
            if raw[pos].isspace(): pos+=1
            elif raw.startswith('//',pos):
                end=raw.find('\n',pos)
                pos=len(raw) if end<0 else end+1
            else: break
        return pos
    try:
        pos=skip(0)
        if raw[pos]!='{': return None
        pos+=1; members=[]
        while True:
            pos=skip(pos)
            if raw[pos]=='}': break
            start=pos
            key,pos=decoder.raw_decode(raw,pos)
            if not isinstance(key,str): return None
            pos=skip(pos)
            if raw[pos]!=':': return None
            pos=skip(pos+1)
            _,pos=decoder.raw_decode(raw,pos)
            # Do not place a marker on a line containing a trailing comment.
            end=pos
            while pos<len(raw) and raw[pos] in ' \t\r': pos+=1
            if pos<len(raw) and raw[pos]==',': pos+=1
            while pos<len(raw) and raw[pos] in ' \t\r': pos+=1
            if pos<len(raw) and raw[pos]!='\n' and raw[pos]!='}': return None
            members.append((key,start,pos,end))
        selected=[i for i,(key,_,_,_) in enumerate(members) if key in keys]
        if len(selected)!=len(keys) or selected!=list(range(selected[0],selected[-1]+1)):
            return None
        first=members[selected[0]][1]; last=members[selected[-1]][2]
        marker_end=raw.index(START)+len(START)
        if first<marker_end or raw[marker_end:first].strip(): return None
        # Refuse nested markers or other comments between our tracked entries.
        section=raw[first:last]
        if any(line.lstrip().startswith('//') for line in section.splitlines()): return None
        if last>=len(raw) or raw[last]!='\n': return None
        proposed=raw[:last+1]+END+raw[last+1:]
        clean(proposed)
        return proposed,members[selected[-1]][0]
    except (ValueError,IndexError,TypeError):
        return None

def missing_begin_proposal(raw, tracked_keys):
    """Propose a beginning only when the tracked section and end agree."""
    if START in raw or raw.count(END)!=1 or not isinstance(tracked_keys,dict) or not tracked_keys:
        return None
    if any(not isinstance(key,str) for key in tracked_keys): return None
    pattern=r'(?m)^  ("(?:\\.|[^"\\])*")\s*:'
    for match in re.finditer(pattern,raw):
        if match.start()>=raw.index(END): break
        try: key=json.loads(match.group(1))
        except ValueError: return None
        if key not in tracked_keys: continue
        active=[]
        for marker in re.finditer(r'(?m)^\s*//\s*(BEGIN|END)\s+([^\s(]+)',raw[:match.start()]):
            kind,name=marker.groups()
            if kind=='BEGIN': active.append(name)
            elif active and active[-1]==name: active.pop()
            else: return None
        if active: return None
        proposed=raw[:match.start()]+START+raw[match.start():]
        # Require the end-marker check to recover exactly the existing boundary.
        checked=missing_end_proposal(proposed.replace(END,'',1),tracked_keys)
        return (proposed,key) if checked and checked[0]==proposed else None
    return None

def missing_both_proposal(raw, tracked_keys):
    """Propose both markers around a single verified tracked section."""
    if START in raw or END in raw or not isinstance(tracked_keys,dict) or not tracked_keys:
        return None
    if any(not isinstance(key,str) for key in tracked_keys): return None
    pattern=r'(?m)^  ("(?:\\.|[^"\\])*")\s*:'
    for match in re.finditer(pattern,raw):
        try: key=json.loads(match.group(1))
        except ValueError: return None
        if key not in tracked_keys: continue
        with_begin=raw[:match.start()]+START+raw[match.start():]
        end=missing_end_proposal(with_begin,tracked_keys)
        if not end: return None
        repaired,last=end
        # Independently validate the start boundary, including foreign markers.
        begin=missing_begin_proposal(repaired.replace(START,'',1),tracked_keys)
        if not begin or begin[0]!=repaired: return None
        return repaired,key,last
    return None

def duplicate_marker_proposal(raw):
    """Remove one adjacent duplicate only if the resulting menu is valid."""
    for marker,other,label in ((START,END,'begin'),(END,START,'end')):
        if raw.count(marker)!=2 or raw.count(other)!=1 or marker+marker not in raw:
            continue
        proposed=raw.replace(marker+marker,marker,1)
        try:
            clean(proposed)
            parse(proposed)
        except ValueError:
            continue
        return proposed,label
    return None

def duplicate_section_proposal(raw):
    """Remove a second exact section when the resulting menu is valid."""
    if raw.count(START)!=2 or raw.count(END)!=2: return None
    first=raw.find(START); first_end=raw.find(END,first+len(START))
    if first_end<0: return None
    second=raw.find(START,first_end+len(END))
    if second<0: return None
    second_end=raw.find(END,second+len(START))
    if second_end<0: return None
    # Interleaved markers and marked blocks belonging to others are ambiguous.
    first_body=raw[first+len(START):first_end]
    second_body=raw[second+len(START):second_end]
    if START in first_body or END in first_body or START in second_body or END in second_body: return None
    if any(re.search(r'^\s*//\s*(?:BEGIN|END)\s+',body,re.MULTILINE) for body in (first_body,second_body)):
        return None
    # A final comma can differ because the surrounding menu differs.
    def normalized(body): return re.sub(r',(?=\s*$)','',body)
    if normalized(first_body)!=normalized(second_body): return None
    proposed=raw[:second]+raw[second_end+len(END):]
    try:
        clean(proposed)
        parse(proposed)
    except ValueError:
        return None
    return proposed

def duplicate_sections_differ(raw):
    """Identify two well-ordered sections with different contents."""
    if raw.count(START)!=2 or raw.count(END)!=2: return False
    first=raw.find(START); first_end=raw.find(END,first+len(START))
    second=raw.find(START,first_end+len(END)) if first_end>=0 else -1
    second_end=raw.find(END,second+len(START)) if second>=0 else -1
    if second_end<0: return False
    first_body=raw[first+len(START):first_end]
    second_body=raw[second+len(START):second_end]
    if START in first_body or END in first_body or START in second_body or END in second_body: return False
    return re.sub(r',(?=\s*$)','',first_body)!=re.sub(r',(?=\s*$)','',second_body)

def merge(raw, entries):
    raw,data=clean(raw)
    pos=raw.find('{')
    if pos<0: raise ValueError('Menu object not found')
    body=json.dumps(entries,ensure_ascii=False,indent=2)[1:-1].strip()
    block='\n'+START+('  '+body.replace('\n','\n  ') if body else '')
    if data: block+=','
    block+='\n'+END
    result=raw[:pos+1]+block+raw[pos+1:]
    parse(result)
    return result

def write_atomic(path,content):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    if path.is_symlink(): raise ValueError('Menu is a symlink; refusing to replace it')
    fd,tmp=tempfile.mkstemp(prefix='.file-extensions-',dir=path.parent)
    try:
        with os.fdopen(fd,'w') as f: f.write(content); f.flush(); os.fsync(f.fileno())
        os.chmod(tmp,0o600); os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
