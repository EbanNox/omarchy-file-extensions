"""Plan and apply explicitly selected, bounded repairs."""
import base64
import json
import re
import sys
from pathlib import Path
import menu_store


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
    for code, detail in report['findings']:
        print(f'{code}: {detail}')
    actions = plan(report)
    if not actions:
        print('No automatic repairs available.' if report['findings'] else 'No problems detected by the available checks.')
        return not report['findings']
    print('\nAvailable repairs:')
    for index, (_, label) in enumerate(actions, 1): print(f'{index}. {label}')
    if not __import__('sys').stdin.isatty():
        raise RuntimeError('Repair selection requires an interactive terminal')
    if __import__('sys').stdout.isatty():
        import installer_ui
        selected=installer_ui.select_repairs(actions)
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
    return not remaining
