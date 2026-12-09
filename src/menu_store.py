"""Merge only this project's menu rows, preserving other entries and comments."""
import json, os, re, tempfile
from pathlib import Path

START='  // BEGIN omarchy-file-extensions (managed; do not edit)\n'
END='  // END omarchy-file-extensions\n'
PREFIX='setup.default.file-extensions'

def _json_text(raw):
    # Strip line comments and trailing commas only outside JSON strings.
    chars=list(raw); quoted=False; escaped=False; i=0
    while i<len(chars):
        char=chars[i]
        if quoted:
            if escaped: escaped=False
            elif char=='\\': escaped=True
            elif char=='"': quoted=False
        elif char=='"': quoted=True
        elif char=='/' and i+1<len(chars) and chars[i+1]=='/':
            while i<len(chars) and chars[i]!='\n': chars[i]=' '; i+=1
            continue
        i+=1
    quoted=False; escaped=False
    for i,char in enumerate(chars):
        if quoted:
            if escaped: escaped=False
            elif char=='\\': escaped=True
            elif char=='"': quoted=False
        elif char=='"': quoted=True
        elif char==',':
            following=i+1
            while following<len(chars) and chars[following].isspace(): following+=1
            if following<len(chars) and chars[following] in '}]': chars[i]=' '
    return ''.join(chars)

def parse(raw):
    raw=_json_text(raw)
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

def parse_entry_pairs(raw):
    """Return top-level entries in order, preserving repeated entry names."""
    class Pairs(list): pass
    def convert(value):
        if isinstance(value,Pairs):
            result={}
            for key,item in value:
                if key in result: raise ValueError(f'Duplicate nested key: {key}')
                result[key]=convert(item)
            return result
        if isinstance(value,list): return [convert(item) for item in value]
        return value
    data=json.loads(_json_text(raw),object_pairs_hook=Pairs)
    if not isinstance(data,Pairs): raise ValueError('Menu must be a JSON object')
    result=[(key,convert(value)) for key,value in data]
    if any(key=='items' and isinstance(value,dict) for key,value in result):
        raise ValueError('The wrapped items menu format is not supported yet; menu left unchanged')
    return result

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

def retrieve(path, format='text', errors='strict'):
    """Retrieve a menu as bytes, text, or parsed entries without changing it."""
    path=Path(path)
    if path.is_symlink(): raise ValueError('Menu file is a symlink; refusing to read it')
    if not path.exists(): return None
    if not path.is_file(): raise ValueError('Menu path is not a regular file')
    raw=path.read_bytes()
    if format=='bytes': return raw
    text=raw.decode('utf-8',errors=errors)
    if format=='text': return text
    if format=='entries': return parse(text)
    if format=='entry_pairs': return parse_entry_pairs(text)
    raise ValueError('Unknown menu retrieval format')

def replace_entry_field(raw, entry_key, field, expected, replacement):
    """Change one top-level entry field without rewriting surrounding text."""
    import copy
    original=parse(raw)
    row=original.get(entry_key)
    if not isinstance(row,dict) or row.get(field)!=expected:
        raise ValueError('Entry field no longer matches the inspected value')
    text=_json_text(raw); decoder=json.JSONDecoder()
    def skip(pos):
        while pos<len(text) and text[pos].isspace(): pos+=1
        return pos
    def members(start):
        pos=skip(start)
        if pos>=len(text) or text[pos]!='{': raise ValueError('Expected object')
        pos=skip(pos+1)
        while pos<len(text) and text[pos]!='}':
            key,pos=decoder.raw_decode(text,pos)
            pos=skip(pos)
            if pos>=len(text) or text[pos]!=':': raise ValueError('Invalid object member')
            value_start=skip(pos+1)
            _,value_end=decoder.raw_decode(text,value_start)
            yield key,value_start,value_end
            pos=skip(value_end)
            if pos<len(text) and text[pos]==',': pos=skip(pos+1)
            elif pos>=len(text) or text[pos]!='}': raise ValueError('Invalid object separator')
    targets=[(start,end) for key,start,end in members(0) if key==entry_key]
    if len(targets)!=1: raise ValueError('Entry is missing or duplicated')
    fields=[(start,end) for key,start,end in members(targets[0][0]) if key==field]
    if len(fields)!=1: raise ValueError('Entry field is missing or duplicated')
    start,end=fields[0]
    changed=raw[:start]+json.dumps(replacement,ensure_ascii=False)+raw[end:]
    expected_data=copy.deepcopy(original)
    expected_data[entry_key][field]=replacement
    if parse(changed)!=expected_data: raise ValueError('Unexpected menu change')
    return changed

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
