"""Plan and apply explicitly selected, bounded repairs."""
import base64
import hashlib
import json
import re
import shlex
import sys
from pathlib import Path
import menu_store


def inspect_entries(entries, record, catalog_data, runner):
    """Compare extension clues and return findings without changing anything."""
    if not isinstance(entries,(dict,list)) or not isinstance(catalog_data,dict):
        return {'available':False,'reason':'Menu or catalog is not a valid object','findings':[]}
    details=record.get('entry_details') if isinstance(record,dict) else None
    if not isinstance(details,dict):
        return {'available':False,'reason':'Detailed tracking data is unavailable','findings':[]}
    known={ext for ext in catalog_data if isinstance(ext,str)}
    for info in details.values():
        if isinstance(info,dict) and isinstance(info.get('extension'),str): known.add(info['extension'])
    hashes={}
    for ext in known:
        value=hashlib.sha256(ext.encode()).hexdigest()[:16]
        hashes.setdefault(value,set()).add(ext)
    pairs=list(entries.items()) if isinstance(entries,dict) else entries
    if any(not isinstance(item,(tuple,list)) or len(item)!=2 or not isinstance(item[0],str) for item in pairs):
        return {'available':False,'reason':'Invalid menu entry list','findings':[]}
    relevant=[(key,row) for key,row in pairs if key in details or (key.startswith(menu_store.PREFIX+'.') and re.search(r'\.e[0-9a-f]{16}$',key))]
    counts={}
    for key,_ in relevant: counts[key]=counts.get(key,0)+1
    for key in details:
        if not isinstance(key,str): return {'available':False,'reason':'Invalid tracked entry key','findings':[]}
        if key not in counts: relevant.append((key,None))
    observed=[]
    occurrences={}
    for key,row in relevant:
        occurrences[key]=occurrences.get(key,0)+1
        occurrence=occurrences[key]
        ref=key if counts.get(key,0)<2 else key+' (occurrence '+str(occurrence)+')'
        tracked=details.get(key); issues=[]; clues=set()
        if counts.get(key,0)>1: issues.append('duplicate menu key ('+str(counts[key])+' occurrences)')
        if not isinstance(row,dict):
            observed.append({'key':key,'ref':ref,'occurrence':occurrence,'issues':issues+['tracked entry missing or invalid'],'clues':set(),'hash_candidates':[]}); continue
        label=row.get('label')
        if isinstance(label,str): clues.add(label)
        else: issues.append('label missing or invalid')
        try:
            action_text=row.get('action')
            command=shlex.split(action_text) if isinstance(action_text,str) else []
        except (ValueError,TypeError): command=[]
        action_ext=command[3] if len(command)==4 and command[:3]==[str(runner),'choose','extension'] else None
        if action_ext is None: issues.append('action is not a recognized extension selection')
        else:
            clues.add(action_ext)
            if label!=action_ext: issues.append('label and action select different extensions')
        match=re.search(r'\.e([0-9a-f]{16})$',key)
        candidates=sorted(hashes.get(match.group(1),())) if match else []
        clues.update(candidates)
        if not candidates: issues.append('entry hash has no known extension match')
        elif len(candidates)>1: issues.append('entry hash matches multiple known extensions')
        elif isinstance(label,str) and candidates[0]!=label: issues.append('entry hash and label identify different extensions')
        if isinstance(tracked,dict):
            expected=tracked.get('extension')
            if isinstance(expected,str):
                clues.add(expected)
                if label!=expected: issues.append('label differs from tracked extension')
                if action_ext!=expected: issues.append('action differs from tracked extension')
                if tracked.get('action')!={'kind':'choose_extension','extension':expected}:
                    issues.append('tracked action is missing or inconsistent')
                expected_hash=hashlib.sha256(expected.encode()).hexdigest()[:16]
                if not match or match.group(1)!=expected_hash or tracked.get('extension_hash')!=expected_hash:
                    issues.append('entry or tracked hash differs from tracked extension')
                current=catalog_data.get(expected)
                if not isinstance(current,dict): issues.append('tracked extension is absent from the current catalog')
                else:
                    if current.get('mime')!=tracked.get('mime_type'): issues.append('catalog MIME type differs from tracking')
                    group=current.get('group')
                    if not isinstance(group,(list,tuple)) or list(group)!=[tracked.get('category'),tracked.get('subcategory')]:
                        issues.append('catalog category differs from tracking')
                    category=tracked.get('category'); subcategory=tracked.get('subcategory')
                    if isinstance(category,str) and isinstance(subcategory,str):
                        h=lambda value: hashlib.sha256(value.encode()).hexdigest()[:16]
                        expected_key=menu_store.PREFIX+'.c'+h(category)+'.s'+h(subcategory)+'.e'+expected_hash
                        if key!=expected_key: issues.append('entry key differs from tracked category and extension')
                    mime=tracked.get('mime_type')
                    if isinstance(mime,str) and row.get('description') not in (mime,mime+'; multiple possible types'):
                        issues.append('description differs from tracked MIME type')
            else: issues.append('tracked extension missing or invalid')
        else: issues.append('detailed tracking is unavailable for this entry')
        observed.append({'key':key,'ref':ref,'occurrence':occurrence,'issues':issues,'clues':clues,'hash_candidates':candidates})
    by_clue={}; by_original={}
    for item in observed:
        by_original.setdefault(item['key'],set()).add(item['ref'])
        for clue in item['clues']: by_clue.setdefault(clue,set()).add(item['ref'])
    findings=[]
    by_key={item['ref']:item for item in observed}
    for item in observed:
        if not item['issues']: continue
        related=set(); pending=[item['ref']]; visited=set()
        while pending:
            current=pending.pop()
            if current in visited: continue
            visited.add(current)
            for linked in by_original[by_key[current]['key']]:
                if linked not in visited: pending.append(linked)
            for clue in by_key[current]['clues']:
                for linked in by_clue.get(clue,()):
                    if linked not in visited: pending.append(linked)
        related=visited-{item['ref']}
        findings.append({'key':item['key'],'occurrence':item['occurrence'],'issues':item['issues'],
                         'hash_candidates':item['hash_candidates'],'related_keys':sorted(related)})
    return {'available':True,'reason':None,'findings':findings}


def inspect_entry_information(manager):
    """Request current data from its owner and inspect without writing files."""
    try:
        entries=manager.menu_store.retrieve(manager.MENU,format='entry_pairs')
        record=manager.load_record(manager.BASE/'installation.json')
        raw_catalog=manager.read_file(manager.BASE/'catalog.json')
        if raw_catalog is None: return {'available':False,'reason':'Catalog is missing','findings':[]}
        catalog_data=json.loads(raw_catalog)
        return inspect_entries(entries,record,catalog_data,manager.BASE/'catalog.py')
    except (OSError,ValueError,UnicodeError) as error:
        return {'available':False,'reason':str(error),'findings':[]}


def investigate_entries(entries, record, catalog_data, runner):
    """Build read-only cases from connected entry clues; never choose a fix."""
    tracking_available=isinstance(record,dict) and isinstance(record.get('entry_details'),dict)
    catalog_available=isinstance(catalog_data,dict)
    details=record['entry_details'] if tracking_available else {}
    catalog=catalog_data if catalog_available else {}
    inspection=inspect_entries(entries,{'entry_details':details},catalog,runner)
    if not inspection['available']:
        return {'available':False,'reason':inspection['reason'],'cases':[]}
    pairs=list(entries.items()) if isinstance(entries,dict) else entries
    known={ext for ext in catalog if isinstance(ext,str)}
    known.update(item.get('extension') for item in details.values() if isinstance(item,dict) and isinstance(item.get('extension'),str))
    hashes={}
    for ext in known:
        value=hashlib.sha256(ext.encode()).hexdigest()[:16]
        hashes.setdefault(value,[]).append(ext)
    counts={}
    for key,_ in pairs: counts[key]=counts.get(key,0)+1
    occurrences={}; evidence={}
    for key,row in pairs:
        occurrences[key]=occurrences.get(key,0)+1
        occurrence=occurrences[key]
        ref=key if counts[key]==1 else key+' (occurrence '+str(occurrence)+')'
        info=details.get(key)
        tracked=info if isinstance(info,dict) else None
        label=row.get('label') if isinstance(row,dict) else None
        action=row.get('action') if isinstance(row,dict) else None
        try: command=shlex.split(action) if isinstance(action,str) else []
        except ValueError: command=[]
        action_extension=command[3] if len(command)==4 and command[:3]==[str(runner),'choose','extension'] else None
        match=re.search(r'\.e([0-9a-f]{16})$',key)
        hash_value=match.group(1) if match else None
        hash_matches=sorted(hashes.get(hash_value,()))
        candidates={value for value in (label,action_extension,tracked.get('extension') if tracked else None) if isinstance(value,str)}
        candidates.update(hash_matches)
        catalog_clues={ext:catalog[ext] for ext in sorted(candidates) if ext in catalog}
        evidence[ref]={'key':key,'occurrence':occurrence,'label':label,'action':action,
                       'description':row.get('description') if isinstance(row,dict) else None,
                       'action_extension':action_extension,'key_hash':hash_value,
                       'hash_matches':hash_matches,'tracked':tracked,'catalog':catalog_clues}
    findings={}
    for item in inspection['findings']:
        # A missing source is a global limitation, not one separate incident
        # for every otherwise normal entry in a large catalog.
        generic=set()
        if not tracking_available: generic.add('detailed tracking is unavailable for this entry')
        if not catalog_available: generic.add('tracked extension is absent from the current catalog')
        if not tracking_available and not catalog_available: generic.add('entry hash has no known extension match')
        if set(item['issues']).issubset(generic): continue
        key=item['key']; occurrence=item['occurrence']
        ref=key if counts.get(key,0)<2 else key+' (occurrence '+str(occurrence)+')'
        findings[ref]=item
        if ref not in evidence:
            evidence[ref]={'key':key,'occurrence':occurrence,'label':None,'action':None,'description':None,
                           'action_extension':None,'key_hash':None,'hash_matches':[],
                           'tracked':details.get(key),'catalog':{}}
    cases=[]; visited=set()
    for ref,item in findings.items():
        if ref in visited: continue
        group={ref,*item['related_keys']}; visited.update(group)
        members=[evidence[name] for name in sorted(group) if name in evidence]
        hypotheses=[]; questions=[]
        if len(members)==2:
            a,b=members; ta=a['tracked']; tb=b['tracked']
            ea=ta.get('extension') if isinstance(ta,dict) else None
            eb=tb.get('extension') if isinstance(tb,dict) else None
            if (isinstance(ea,str) and isinstance(eb,str) and ea!=eb and
                a['label']==eb and b['label']==ea and
                a['action_extension']==eb and b['action_extension']==ea):
                hypotheses.append('Labels and actions may be swapped between the tracked extensions.')
        labels=[member['label'] for member in members if isinstance(member['label'],str)]
        if len(labels)!=len(set(labels)):
            hypotheses.append('Entries may be duplicates or a different entry may have acquired the same label.')
        if any('duplicate menu key' in issue for name in group if name in findings for issue in findings[name]['issues']):
            hypotheses.append('A repeated menu key may represent a duplicate or distinct conflicting entries.')
        hypotheses.append('One or more entries may be damaged or may reflect an intentional edit.')
        if not tracking_available: questions.append('Detailed tracking data is unavailable.')
        if not catalog_available: questions.append('Catalog data is unavailable.')
        if any(member['tracked'] is None for member in members): questions.append('Some entries have no detailed tracking record.')
        if any(not member['hash_matches'] for member in members): questions.append('Some entry hashes have no known match.')
        if any(len(member['hash_matches'])>1 for member in members): questions.append('Some entry hashes match more than one known extension.')
        if any(member['action'] is not None and member['action_extension'] is None for member in members):
            questions.append('Some actions are not recognized extension-selection commands.')
        if any(isinstance(member['tracked'],dict) and
               ((member['label'] is not None and member['label']!=member['tracked'].get('extension')) or
                (member['action_extension'] is not None and member['action_extension']!=member['tracked'].get('extension')))
               for member in members):
            questions.append('Do the differing labels or actions reflect damage or intentional edits?')
        cases.append({'entries':members,'findings':[findings[name] for name in sorted(group) if name in findings],
                      'possible_explanations':hypotheses,'unresolved_questions':questions})
    limitations=[]
    if not tracking_available: limitations.append('Detailed tracking data is unavailable.')
    if not catalog_available: limitations.append('Catalog data is unavailable.')
    return {'available':True,'reason':None,'cases':cases,'limitations':limitations}


def investigate_entry_information(manager):
    """Request menu, tracking and catalog data without changing any files."""
    try:
        entries=manager.menu_store.retrieve(manager.MENU,format='entry_pairs')
        try: record=manager.load_record(manager.BASE/'installation.json')
        except (OSError,ValueError,UnicodeError): record=None
        try:
            raw_catalog=manager.read_file(manager.BASE/'catalog.json')
            catalog_data=json.loads(raw_catalog) if raw_catalog is not None else None
        except (OSError,ValueError,UnicodeError): catalog_data=None
        return investigate_entries(entries,record,catalog_data,manager.BASE/'catalog.py')
    except (OSError,ValueError,UnicodeError) as error:
        return {'available':False,'reason':str(error),'cases':[]}


def plan_investigated_case(case):
    """Describe alternative entry changes; do not select or apply a fix."""
    entries=case.get('entries',[]) if isinstance(case,dict) else []
    if not entries:
        return {'candidates':[],'unresolved':['No entry evidence is available.']}
    unresolved=list(case.get('unresolved_questions',[]))
    if len({(entry.get('key'),entry.get('occurrence')) for entry in entries})!=len(entries):
        return {'candidates':[],'unresolved':unresolved+['Entry occurrences are not uniquely identified.']}
    def candidate_target(entry,basis):
        if basis=='tracking':
            info=entry.get('tracked')
            return info.get('extension') if isinstance(info,dict) else None
        if basis=='hash':
            values=entry.get('hash_matches',[])
            return values[0] if isinstance(values,list) and len(values)==1 else None
        if basis=='action': return entry.get('action_extension')
        return entry.get('label')
    candidates=[]; signatures=set()
    for basis in ('tracking','hash','action','label'):
        assignments=[candidate_target(entry,basis) for entry in entries]
        if any(not isinstance(value,str) or not value.startswith('.') for value in assignments):
            continue
        signature=tuple(assignments)
        if signature in signatures:
            next(item for item in candidates if item['assignments']==list(signature))['basis'].append(basis)
            continue
        signatures.add(signature)
        changes=[]; concerns=[]; resulting_keys=[]
        for entry,extension in zip(entries,assignments):
            key=entry.get('key'); occurrence=entry.get('occurrence'); tracked=entry.get('tracked')
            if not isinstance(key,str) or not isinstance(occurrence,int):
                concerns.append('An entry identity is incomplete.')
                continue
            old_label=entry.get('label')
            if old_label!=extension:
                changes.append({'key':key,'occurrence':occurrence,'field':'label','before':old_label,'after':extension})
            current_action=entry.get('action_extension')
            if current_action!=extension:
                if current_action is None:
                    concerns.append('An unrecognized action needs inspection before it can be changed.')
                else:
                    changes.append({'key':key,'occurrence':occurrence,'field':'action_extension','before':current_action,'after':extension})
            match=re.search(r'\.e[0-9a-f]{16}$',key)
            expected_hash=hashlib.sha256(extension.encode()).hexdigest()[:16]
            if match:
                new_key=key[:match.start()]+'.e'+expected_hash
                resulting_keys.append(new_key)
                if new_key!=key:
                    changes.append({'key':key,'occurrence':occurrence,'field':'key','before':key,'after':new_key})
                    concerns.append('A proposed key change requires checking the whole menu for collisions.')
            else:
                concerns.append('The entry key does not have a recognized extension hash.')
            clues=entry.get('catalog')
            info=clues.get(extension) if isinstance(clues,dict) else None
            if not isinstance(info,dict):
                concerns.append('The catalog does not establish details for '+extension+'.')
            else:
                mime=info.get('mime')
                description=entry.get('description')
                if isinstance(mime,str) and description not in (mime,mime+'; multiple possible types'):
                    concerns.append('The description for '+extension+' also needs review.')
                if isinstance(tracked,dict) and isinstance(info.get('group'),(list,tuple)) and list(info['group'])!=[tracked.get('category'),tracked.get('subcategory')]:
                    concerns.append('Catalog and tracked categories differ for '+extension+'.')
            if not isinstance(tracked,dict) or tracked.get('source')!='generated':
                concerns.append('An entry is custom or its source is unknown; preserve its user settings.')
        if len(set(assignments))!=len(assignments):
            concerns.append('Multiple entries would represent the same extension; check whether both are intended.')
        if len(set(resulting_keys))!=len(resulting_keys):
            concerns.append('The proposed entry keys would collide.')
        candidates.append({'basis':[basis],'assignments':list(signature),'changes':changes,
                           'concerns':list(dict.fromkeys(concerns))})
    if not candidates: unresolved.append('No complete assignment can be derived from the available clues.')
    if len(candidates)>1: unresolved.append('Different clues suggest different possible assignments.')
    return {'candidates':candidates,'unresolved':list(dict.fromkeys(unresolved))}


def plan_investigation(investigation):
    """Plan each connected case without modifying the evidence or menu."""
    if not isinstance(investigation,dict) or not investigation.get('available'):
        return {'available':False,'reason':investigation.get('reason') if isinstance(investigation,dict) else 'Invalid investigation','cases':[]}
    return {'available':True,'reason':None,
            'cases':[plan_investigated_case(case) for case in investigation.get('cases',[])]}


def label_correction_proposals(raw, record, catalog_data, runner):
    """Find label-only fixes backed by an unchanged tracked original row."""
    if not isinstance(record,dict) or not isinstance(record.get('menu_entries'),dict): return []
    try:
        menu_store.clean(raw)
        entries=menu_store.parse(raw)
        inspection=inspect_entries(entries,record,catalog_data,runner)
    except ValueError:
        return []
    if not inspection['available']: return []
    findings={item['key']:item for item in inspection['findings']}
    allowed={'label and action select different extensions',
             'entry hash and label identify different extensions',
             'label differs from tracked extension'}
    proposals=[]
    for key,item in findings.items():
        if not item['issues'] or not set(item['issues']).issubset(allowed): continue
        tracked=record.get('entry_details',{}).get(key)
        row=entries.get(key)
        if not isinstance(tracked,dict) or tracked.get('source')!='generated' or not isinstance(row,dict): continue
        expected=tracked.get('extension'); current=row.get('label')
        if not isinstance(expected,str) or not isinstance(current,str) or current==expected: continue
        if item['hash_candidates']!=[expected]: continue
        if any(related in findings for related in item['related_keys']): continue
        restored=dict(row); restored['label']=expected
        fingerprint=hashlib.sha256(json.dumps(restored,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        if record['menu_entries'].get(key)!=fingerprint: continue
        proposals.append({'key':key,'before':current,'after':expected})
    return proposals


def repair_clear_labels(manager):
    """Apply clear label-only corrections in one guarded transaction."""
    if manager.BASE.is_symlink() or manager.MENU.is_symlink(): raise RuntimeError('Unsafe installation or menu path')
    if (manager.BASE/'operation.json').exists(): return []
    original=manager.menu_store.retrieve(manager.MENU,format='bytes')
    record_path=manager.BASE/'installation.json'; catalog_path=manager.BASE/'catalog.json'
    record_bytes=manager.read_file(record_path); catalog_bytes=manager.read_file(catalog_path)
    if original is None or record_bytes is None or catalog_bytes is None: return []
    try:
        record=manager.load_record(record_path)
        catalog_data=json.loads(catalog_bytes)
        raw=original.decode()
        if manager.read_file(record_path)!=record_bytes: raise RuntimeError('Tracking changed during inspection')
        proposals=label_correction_proposals(raw,record,catalog_data,manager.BASE/'catalog.py')
    except (ValueError,UnicodeError):
        return []
    if not proposals: return []
    updated=raw
    for proposal in proposals:
        updated=manager.menu_store.replace_entry_field(updated,proposal['key'],'label',proposal['before'],proposal['after'])
    manager.backup(manager.MENU)
    tx=manager.Transaction(manager.BASE,manager.targets(),'repair-labels')
    try:
        if manager.read_file(record_path)!=record_bytes or manager.read_file(catalog_path)!=catalog_bytes:
            raise RuntimeError('Tracking or catalog changed during inspection')
        tx.write('menu',updated.encode(),expected=original)
        if manager.read_file(record_path)!=record_bytes or manager.read_file(catalog_path)!=catalog_bytes:
            raise RuntimeError('Tracking or catalog changed during repair')
        manager.menu_store.clean(manager.menu_store.retrieve(manager.MENU))
        manager.menu_store.parse(manager.menu_store.retrieve(manager.MENU))
        tx.finish()
    except BaseException:
        tx.close()
        try: recover_operation(manager,manager.BASE,manager.targets())
        except Exception as error: print(f'Recovery requires inspection: {error}',file=sys.stderr)
        raise
    return proposals


def missing_end_proposal(raw, tracked_keys):
    """Locate a missing end marker only when the tracked block is unambiguous.

    Return the repaired text and the last tracked key, or None when the menu
    or inventory does not provide enough evidence for a safe placement.
    """
    if raw.count(menu_store.START)!=1 or menu_store.END in raw or not isinstance(tracked_keys,dict) or not tracked_keys:
        return None
    try:
        data=menu_store.parse(raw)
    except ValueError:
        return None
    keys=set(tracked_keys)
    if any(not isinstance(key,str) or not (key==menu_store.PREFIX or key.startswith(menu_store.PREFIX+'.')) for key in keys):
        return None
    # Untracked project-prefixed rows might have been added to the block.
    if {key for key in data if key==menu_store.PREFIX or key.startswith(menu_store.PREFIX+'.')} != keys:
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
        marker_end=raw.index(menu_store.START)+len(menu_store.START)
        if first<marker_end or raw[marker_end:first].strip(): return None
        # Refuse nested markers or other comments between our tracked entries.
        section=raw[first:last]
        if any(line.lstrip().startswith('//') for line in section.splitlines()): return None
        if last>=len(raw) or raw[last]!='\n': return None
        proposed=raw[:last+1]+menu_store.END+raw[last+1:]
        menu_store.clean(proposed)
        return proposed,members[selected[-1]][0]
    except (ValueError,IndexError,TypeError):
        return None

def missing_begin_proposal(raw, tracked_keys):
    """Propose a beginning only when the tracked section and end agree."""
    if menu_store.START in raw or raw.count(menu_store.END)!=1 or not isinstance(tracked_keys,dict) or not tracked_keys:
        return None
    if any(not isinstance(key,str) for key in tracked_keys): return None
    pattern=r'(?m)^  ("(?:\\.|[^"\\])*")\s*:'
    for match in re.finditer(pattern,raw):
        if match.start()>=raw.index(menu_store.END): break
        try: key=json.loads(match.group(1))
        except ValueError: return None
        if key not in tracked_keys: continue
        active=[]
        for marker in re.finditer(r'(?m)^\s*//\s*(BEGIN|menu_store.END)\s+([^\s(]+)',raw[:match.start()]):
            kind,name=marker.groups()
            if kind=='BEGIN': active.append(name)
            elif active and active[-1]==name: active.pop()
            else: return None
        if active: return None
        proposed=raw[:match.start()]+menu_store.START+raw[match.start():]
        # Require the end-marker check to recover exactly the existing boundary.
        checked=missing_end_proposal(proposed.replace(menu_store.END,'',1),tracked_keys)
        return (proposed,key) if checked and checked[0]==proposed else None
    return None

def missing_both_proposal(raw, tracked_keys):
    """Propose both markers around a single verified tracked section."""
    if menu_store.START in raw or menu_store.END in raw or not isinstance(tracked_keys,dict) or not tracked_keys:
        return None
    if any(not isinstance(key,str) for key in tracked_keys): return None
    pattern=r'(?m)^  ("(?:\\.|[^"\\])*")\s*:'
    for match in re.finditer(pattern,raw):
        try: key=json.loads(match.group(1))
        except ValueError: return None
        if key not in tracked_keys: continue
        with_begin=raw[:match.start()]+menu_store.START+raw[match.start():]
        end=missing_end_proposal(with_begin,tracked_keys)
        if not end: return None
        repaired,last=end
        # Independently validate the start boundary, including foreign markers.
        begin=missing_begin_proposal(repaired.replace(menu_store.START,'',1),tracked_keys)
        if not begin or begin[0]!=repaired: return None
        return repaired,key,last
    return None

def duplicate_marker_proposal(raw):
    """Remove one adjacent duplicate only if the resulting menu is valid."""
    for marker,other,label in ((menu_store.START,menu_store.END,'begin'),(menu_store.END,menu_store.START,'end')):
        if raw.count(marker)!=2 or raw.count(other)!=1 or marker+marker not in raw:
            continue
        proposed=raw.replace(marker+marker,marker,1)
        try:
            menu_store.clean(proposed)
            menu_store.parse(proposed)
        except ValueError:
            continue
        return proposed,label
    return None

def duplicate_section_proposal(raw):
    """Remove a second exact section when the resulting menu is valid."""
    if raw.count(menu_store.START)!=2 or raw.count(menu_store.END)!=2: return None
    first=raw.find(menu_store.START); first_end=raw.find(menu_store.END,first+len(menu_store.START))
    if first_end<0: return None
    second=raw.find(menu_store.START,first_end+len(menu_store.END))
    if second<0: return None
    second_end=raw.find(menu_store.END,second+len(menu_store.START))
    if second_end<0: return None
    # Interleaved markers and marked blocks belonging to others are ambiguous.
    first_body=raw[first+len(menu_store.START):first_end]
    second_body=raw[second+len(menu_store.START):second_end]
    if menu_store.START in first_body or menu_store.END in first_body or menu_store.START in second_body or menu_store.END in second_body: return None
    if any(re.search(r'^\s*//\s*(?:BEGIN|menu_store.END)\s+',body,re.MULTILINE) for body in (first_body,second_body)):
        return None
    # A final comma can differ because the surrounding menu differs.
    def normalized(body): return re.sub(r',(?=\s*$)','',body)
    if normalized(first_body)!=normalized(second_body): return None
    proposed=raw[:second]+raw[second_end+len(menu_store.END):]
    try:
        menu_store.clean(proposed)
        menu_store.parse(proposed)
    except ValueError:
        return None
    return proposed

def duplicate_sections_differ(raw):
    """Identify two well-ordered sections with different contents."""
    if raw.count(menu_store.START)!=2 or raw.count(menu_store.END)!=2: return False
    first=raw.find(menu_store.START); first_end=raw.find(menu_store.END,first+len(menu_store.START))
    second=raw.find(menu_store.START,first_end+len(menu_store.END)) if first_end>=0 else -1
    second_end=raw.find(menu_store.END,second+len(menu_store.START)) if second>=0 else -1
    if second_end<0: return False
    first_body=raw[first+len(menu_store.START):first_end]
    second_body=raw[second+len(menu_store.START):second_end]
    if menu_store.START in first_body or menu_store.END in first_body or menu_store.START in second_body or menu_store.END in second_body: return False
    return re.sub(r',(?=\s*$)','',first_body)!=re.sub(r',(?=\s*$)','',second_body)

def analyze_invalid_menu(raw, record, error):
    """Classify a damaged menu using the repair specialist's analysis."""
    keys=record.get('menu_entries') if record else None
    proposal=missing_end_proposal(raw,keys)
    if proposal: return ('missing_end_marker','Proposed placement: immediately after '+proposal[1])
    proposal=missing_begin_proposal(raw,keys)
    if proposal: return ('missing_begin_marker','Proposed placement: immediately before '+proposal[1])
    proposal=missing_both_proposal(raw,keys)
    if proposal: return ('missing_both_markers','Proposed section: '+proposal[1]+' through '+proposal[2])
    proposal=duplicate_marker_proposal(raw)
    if proposal: return ('duplicate_marker','Remove one adjacent duplicate '+proposal[1]+' marker')
    if duplicate_section_proposal(raw) is not None:
        return ('duplicate_section','Remove the second matching managed section')
    if duplicate_sections_differ(raw):
        return ('duplicate_sections_differ','Managed sections have different contents; inspection is required')
    return ('menu_invalid',str(error))


def recover_operation(manager, base, targets):
    """Undo a recorded operation only when every current target is recognized."""
    lock=manager.acquire_lock(base)
    try:
        return _recover(manager,base,targets)
    finally:
        lock.close()


def _recover(manager, base, targets):
    journal = Path(base) / 'operation.json'
    data = manager.load_record(journal)
    if data is None:
        return False
    changes = data.get('changes')
    if not isinstance(changes, list): raise ValueError('Invalid recovery journal')
    if data.get('state') == 'complete':
        journal.unlink()
        return True
    # Work backwards; preflight every target before changing any of them.
    virtual = {}
    restores = []
    for change in reversed(changes):
        name = change.get('target')
        if name not in targets: raise ValueError('Journal names an unknown target')
        path = Path(targets[name])
        current = virtual[name] if name in virtual else (menu_store.retrieve(path, format='bytes') if name=='menu' else manager.read_file(path))
        try:
            before = None if change['before'] is None else base64.b64decode(change['before'], validate=True)
        except (KeyError, ValueError, TypeError) as error:
            raise ValueError('Invalid recovery snapshot') from error
        if manager.digest(before) != change.get('before_hash'):
            raise ValueError('Recovery snapshot checksum mismatch')
        if manager.digest(current) not in (change.get('before_hash'), change.get('after_hash')):
            raise RuntimeError(f'{path} changed since the interrupted operation; recovery requires inspection')
        virtual[name] = before
        restores.append((path, before, change.get('before_mode') or 0o600))
    for path, before, mode in restores:
        manager.replace_file(path, before, mode)
    journal.unlink()
    return True



def repair_missing_end(manager):
    """Recheck and insert the missing marker without changing menu entries."""
    if manager.BASE.is_symlink() or manager.MENU.is_symlink(): raise RuntimeError('Unsafe installation or menu path')
    if (manager.BASE/'operation.json').exists(): raise RuntimeError('Recover the unfinished operation first')
    original=manager.menu_store.retrieve(manager.MENU, format='bytes')
    if original is None: raise RuntimeError('Menu file is missing')
    raw=original.decode()
    record=manager.load_record(manager.BASE/'installation.json')
    proposal=missing_end_proposal(raw,record.get('menu_entries') if record else None)
    if not proposal: raise RuntimeError('Marker placement is no longer clear; menu left unchanged')
    manager.backup(manager.MENU)
    tx=manager.Transaction(manager.BASE,manager.targets(),'repair-marker')
    try:
        tx.write('menu',proposal[0].encode(),expected=original)
        manager.menu_store.clean(manager.menu_store.retrieve(manager.MENU))
        tx.finish()
    except BaseException:
        tx.close()
        try: recover_operation(manager,manager.BASE,manager.targets())
        except Exception as error: print(f'Recovery requires inspection: {error}',file=sys.stderr)
        raise
    print('Restored end marker after '+proposal[1])

def repair_missing_begin(manager):
    """Recheck and insert the missing begin marker without changing entries."""
    if manager.BASE.is_symlink() or manager.MENU.is_symlink(): raise RuntimeError('Unsafe installation or menu path')
    if (manager.BASE/'operation.json').exists(): raise RuntimeError('Recover the unfinished operation first')
    original=manager.menu_store.retrieve(manager.MENU, format='bytes')
    if original is None: raise RuntimeError('Menu file is missing')
    record=manager.load_record(manager.BASE/'installation.json')
    proposal=missing_begin_proposal(original.decode(),record.get('menu_entries') if record else None)
    if not proposal: raise RuntimeError('Marker placement is no longer clear; menu left unchanged')
    manager.backup(manager.MENU)
    tx=manager.Transaction(manager.BASE,manager.targets(),'repair-marker')
    try:
        tx.write('menu',proposal[0].encode(),expected=original)
        manager.menu_store.clean(manager.menu_store.retrieve(manager.MENU))
        tx.finish()
    except BaseException:
        tx.close()
        try: recover_operation(manager,manager.BASE,manager.targets())
        except Exception as error: print(f'Recovery requires inspection: {error}',file=sys.stderr)
        raise
    print('Restored begin marker before '+proposal[1])

def repair_missing_both(manager):
    """Restore both markers only after validating their proposed boundaries."""
    if manager.BASE.is_symlink() or manager.MENU.is_symlink(): raise RuntimeError('Unsafe installation or menu path')
    if (manager.BASE/'operation.json').exists(): raise RuntimeError('Recover the unfinished operation first')
    original=manager.menu_store.retrieve(manager.MENU, format='bytes')
    if original is None: raise RuntimeError('Menu file is missing')
    record=manager.load_record(manager.BASE/'installation.json')
    proposal=missing_both_proposal(original.decode(),record.get('menu_entries') if record else None)
    if not proposal: raise RuntimeError('Marker placement is no longer clear; menu left unchanged')
    manager.backup(manager.MENU)
    tx=manager.Transaction(manager.BASE,manager.targets(),'repair-markers')
    try:
        tx.write('menu',proposal[0].encode(),expected=original)
        manager.menu_store.clean(manager.menu_store.retrieve(manager.MENU))
        tx.finish()
    except BaseException:
        tx.close()
        try: recover_operation(manager,manager.BASE,manager.targets())
        except Exception as error: print(f'Recovery requires inspection: {error}',file=sys.stderr)
        raise
    print('Restored markers around '+proposal[1]+' through '+proposal[2])

def repair_duplicate_marker(manager):
    """Remove an adjacent duplicate marker after rechecking the menu."""
    if manager.BASE.is_symlink() or manager.MENU.is_symlink(): raise RuntimeError('Unsafe installation or menu path')
    if (manager.BASE/'operation.json').exists(): raise RuntimeError('Recover the unfinished operation first')
    original=manager.menu_store.retrieve(manager.MENU, format='bytes')
    if original is None: raise RuntimeError('Menu file is missing')
    proposal=duplicate_marker_proposal(original.decode())
    if not proposal: raise RuntimeError('Duplicate marker is no longer clear; menu left unchanged')
    manager.backup(manager.MENU)
    tx=manager.Transaction(manager.BASE,manager.targets(),'repair-marker')
    try:
        tx.write('menu',proposal[0].encode(),expected=original)
        manager.menu_store.clean(manager.menu_store.retrieve(manager.MENU))
        manager.menu_store.parse(manager.menu_store.retrieve(manager.MENU))
        tx.finish()
    except BaseException:
        tx.close()
        try: recover_operation(manager,manager.BASE,manager.targets())
        except Exception as error: print(f'Recovery requires inspection: {error}',file=sys.stderr)
        raise
    print('Removed adjacent duplicate '+proposal[1]+' marker')

def repair_duplicate_section(manager):
    """Remove the second identical section after rechecking the menu."""
    if manager.BASE.is_symlink() or manager.MENU.is_symlink(): raise RuntimeError('Unsafe installation or menu path')
    if (manager.BASE/'operation.json').exists(): raise RuntimeError('Recover the unfinished operation first')
    original=manager.menu_store.retrieve(manager.MENU, format='bytes')
    if original is None: raise RuntimeError('Menu file is missing')
    proposal=duplicate_section_proposal(original.decode())
    if proposal is None: raise RuntimeError('Duplicate sections are no longer identical or safe; menu left unchanged')
    manager.backup(manager.MENU)
    tx=manager.Transaction(manager.BASE,manager.targets(),'repair-section')
    try:
        tx.write('menu',proposal.encode(),expected=original)
        manager.menu_store.clean(manager.menu_store.retrieve(manager.MENU))
        manager.menu_store.parse(manager.menu_store.retrieve(manager.MENU))
        tx.finish()
    except BaseException:
        tx.close()
        try: recover_operation(manager,manager.BASE,manager.targets())
        except Exception as error: print(f'Recovery requires inspection: {error}',file=sys.stderr)
        raise
    print('Removed second matching managed section')


def plan(report):
    findings = report['findings']
    actions = []
    if any(code == 'interrupted' for code, _ in findings):
        actions.append(('recover', 'Recover interrupted operation'))
    for code, detail in findings:
        if code == 'missing_end_marker':
            actions.append(('restore_end', 'Restore end marker: '+detail))
        elif code == 'missing_begin_marker':
            actions.append(('restore_begin', 'Restore begin marker: '+detail))
        elif code == 'missing_both_markers':
            actions.append(('restore_both', 'Restore both markers: '+detail))
        elif code == 'duplicate_marker':
            actions.append(('remove_duplicate_marker',detail))
        elif code == 'duplicate_section':
            actions.append(('remove_duplicate_section',detail))
    if any(code in ('legacy', 'menu_missing', 'helper_missing', 'catalog_missing', 'entry_missing', 'entry_changed', 'helper_changed') for code, _ in findings):
        actions.append(('rebuild', 'Rebuild files and menu (replaces edits inside our managed section)'))
    return actions


def run(manager):
    report = manager.check_installation()
    cases=investigate_entry_information(manager)
    if not cases['available']:
        print('Linked-entry investigation unavailable:',cases['reason'])
    else:
        for limitation in cases.get('limitations',[]): print('Investigation limitation:',limitation)
        plans=plan_investigation(cases)['cases']
        for number,case in enumerate(cases['cases'],1):
            print('Linked-entry case',str(number)+':')
            for entry in case['entries']:
                print('  Entry:',entry['key'],'(occurrence '+str(entry['occurrence'])+')')
                print('    Label:',entry['label'],'| Action extension:',entry['action_extension'])
                if entry['action'] is not None: print('    Action:',entry['action'])
                print('    Key hash:',entry['key_hash'],'| Known matches:',', '.join(entry['hash_matches']) or 'none')
                if isinstance(entry['tracked'],dict):
                    print('    Tracked:',entry['tracked'].get('extension'),'| Category:',entry['tracked'].get('category'),'/',entry['tracked'].get('subcategory'))
                for ext,info in entry['catalog'].items():
                    print('    Catalog:',ext,info)
            for explanation in case['possible_explanations']: print('  Possible explanation:',explanation)
            for question in case['unresolved_questions']: print('  Unresolved:',question)
            case_plan=plans[number-1]
            for candidate in case_plan['candidates']:
                print('  Possible plan based on:',', '.join(candidate['basis']))
                for change in candidate['changes']:
                    print('    Propose:',change['key'],'(occurrence '+str(change['occurrence'])+')',
                          change['field'],repr(change['before']),'→',repr(change['after']))
                for concern in candidate['concerns']: print('    Needs review:',concern)
            for question in case_plan['unresolved']:
                if question not in case['unresolved_questions']: print('  Unresolved:',question)
    # Do not recover labels while another operation needs recovery or the menu
    # has structural damage. The planner independently validates all evidence.
    blocked={'interrupted','menu_invalid','menu_unsafe','missing_begin_marker','missing_end_marker',
             'missing_both_markers','duplicate_marker','duplicate_section','duplicate_sections_differ'}
    if not any(code in blocked for code,_ in report['findings']):
        corrected=repair_clear_labels(manager)
        for item in corrected:
            print('Corrected label:',item['before'],'→',item['after'],'('+item['key']+')')
        if corrected: report=manager.check_installation()
    for code, detail in report['findings']:
        print(f'{code}: {detail}')
    inspection=inspect_entry_information(manager)
    if not inspection['available']:
        print('Entry inspection unavailable:',inspection['reason'])
    else:
        for finding in inspection['findings']:
            print('Entry:',finding['key'],'(occurrence '+str(finding['occurrence'])+')')
            for issue in finding['issues']: print('  -',issue)
            if finding['hash_candidates']: print('  Hash matches:',', '.join(finding['hash_candidates']))
            if finding['related_keys']: print('  Related entries:',', '.join(finding['related_keys']))
    actions = plan(report)
    if not actions:
        if report['findings'] or inspection['findings']:
            print('Findings require inspection; no automatic repairs are available.')
            return False
        if not inspection['available']:
            print('Entry inspection could not be completed.')
            return False
        print('No problems detected by the available checks.')
        return True
    print('\nAvailable repairs:')
    for index, (_, label) in enumerate(actions, 1): print(f'{index}. {label}')
    if not __import__('sys').stdin.isatty():
        raise RuntimeError('Repair selection requires an interactive terminal')
    if __import__('sys').stdout.isatty():
        import ui_base
        selected=ui_base.select_repairs(actions)
    else:
        selection = input('Enter repair numbers separated by spaces, or press Enter to cancel: ').split()
        try: selected = {int(item) for item in selection}
        except ValueError: raise ValueError('Invalid repair selection')
        if any(item < 1 or item > len(actions) for item in selected): raise ValueError('Invalid repair selection')
    for index, (action, label) in enumerate(actions, 1):
        if index not in selected: continue
        if action == 'recover': recover_operation(manager,manager.BASE,manager.targets())
        elif action == 'restore_end': repair_missing_end(manager)
        elif action == 'restore_begin': repair_missing_begin(manager)
        elif action == 'restore_both': repair_missing_both(manager)
        elif action == 'remove_duplicate_marker': repair_duplicate_marker(manager)
        elif action == 'remove_duplicate_section': repair_duplicate_section(manager)
        elif action == 'rebuild': manager.install('repair')
        print(f'Completed: {label}')
    remaining = manager.check_installation()['findings']
    for code, detail in remaining: print(f'Remaining: {code}: {detail}')
    updated=inspect_entry_information(manager)
    if not updated['available']: print('Entry inspection unavailable after repair:',updated['reason'])
    elif updated['findings']: print('Entry inspection still reports',len(updated['findings']),'finding(s).')
    return not remaining and updated['available'] and not updated['findings']
