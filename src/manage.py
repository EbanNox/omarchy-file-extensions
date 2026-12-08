#!/usr/bin/python3
"""Install or remove user-owned Omarchy menu entries."""
import base64, datetime, fcntl, hashlib, json, os, shlex, shutil, subprocess, sys, tempfile, uuid
from pathlib import Path
import menu_store

HOME=Path.home()
CONFIG=Path(os.environ.get('XDG_CONFIG_HOME',HOME/'.config'))
DATA_HOME=Path(os.environ.get('XDG_DATA_HOME',HOME/'.local/share'))
BASE=Path(os.environ.get('EXTENSION_CATALOG_BASE',DATA_HOME/'omarchy-file-extensions'))
MENU=Path(os.environ.get('EXTENSION_CATALOG_MENU',CONFIG/'omarchy/extensions/omarchy-menu.jsonc'))
SOURCE=Path(__file__).resolve().parent
HELPERS=('catalog.py','menu_store.py','manage.py','repair.py','installer_ui.py')
LEGACY_HELPERS=('installation_store.py','transaction.py')
VERSION_FILE=(SOURCE/'VERSION') if (SOURCE/'VERSION').exists() else SOURCE.parent/'VERSION'
VERSION=VERSION_FILE.read_text().strip() if VERSION_FILE.exists() else '0.1.0'

FORMAT_VERSION = 1
HISTORY_LIMIT = 50


def load_record(path):
    """Read a supported record as data; never interpret its values as code."""
    path = Path(path)
    if path.is_symlink():
        raise ValueError('Installation record is a symlink')
    if not path.exists():
        return None
    with path.open(encoding='utf-8') as file:
        data = json.load(file)
    if not isinstance(data, dict) or data.get('record_format') != FORMAT_VERSION:
        raise ValueError('Unsupported or invalid installation record')
    if not isinstance(data.get('history', []), list):
        raise ValueError('Invalid installation history')
    return data


def write_record(path, record):
    """Replace a record atomically, retaining the old record on write failure."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise ValueError('Installation record is a symlink')
    fd, temporary = tempfile.mkstemp(prefix='.installation-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as file:
            json.dump(record, file, ensure_ascii=False, separators=(',', ':'))
            file.write('\n')
            file.flush()
            os.fsync(file.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def add_history(record, event):
    """Keep a bounded history without deleting snapshots or backups."""
    record['history'] = (record.get('history', []) + [event])[-HISTORY_LIMIT:]


UNSET = object()


def digest(data):
    return None if data is None else hashlib.sha256(data).hexdigest()


def read_file(path):
    path = Path(path)
    if path.is_symlink():
        raise ValueError(f'Refusing symlink: {path}')
    if not path.exists():
        return None
    if not path.is_file():
        raise ValueError(f'Expected a regular file: {path}')
    return path.read_bytes()


def replace_file(path, data, mode=0o600):
    path = Path(path)
    if path.is_symlink():
        raise ValueError(f'Refusing symlink: {path}')
    if data is None:
        if path.exists(): path.unlink()
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.extension-txn-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary): os.unlink(temporary)


class Transaction:
    def __init__(self, base, targets, kind):
        self.base = Path(base)
        self.journal = self.base / 'operation.json'
        self.targets = {name: Path(path) for name, path in targets.items()}
        if self.base.is_symlink() or self.journal.is_symlink():
            raise ValueError('Unsafe installation directory or journal')
        self.lock=acquire_lock(self.base)
        try:
            if self.journal.exists():
                raise RuntimeError('An unfinished operation exists; inspect recovery first')
            self.data = {'record_format': 1, 'id': uuid.uuid4().hex,
                         'kind': kind, 'state': 'in_progress', 'changes': []}
            write_record(self.journal, self.data)
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.lock is not None:
            self.lock.close(); self.lock=None

    def write(self, name, data, mode=0o600, expected=UNSET):
        path = self.targets[name]
        before = read_file(path)
        if expected is not UNSET and before != expected:
            raise RuntimeError(f'{path} changed since it was inspected')
        previous_mode = (path.stat().st_mode & 0o777) if before is not None else None
        change = {'target': name, 'before': None if before is None else base64.b64encode(before).decode('ascii'),
                  'before_mode': previous_mode, 'before_hash': digest(before), 'after_hash': digest(data)}
        self.data['changes'].append(change)
        write_record(self.journal, self.data)
        if digest(read_file(path)) != change['before_hash']:
            raise RuntimeError(f'{path} changed during the operation')
        replace_file(path, data, mode)

    def finish(self):
        self.data['state'] = 'complete'
        write_record(self.journal, self.data)
        self.journal.unlink()
        self.close()


def acquire_lock(base):
    folder=Path(base)/'backups'
    if folder.is_symlink(): raise ValueError('Backup directory is a symlink')
    folder.mkdir(parents=True,exist_ok=True)
    path=folder/'.operation.lock'
    if path.is_symlink(): raise ValueError('Operation lock is a symlink')
    file=path.open('a')
    try: fcntl.flock(file,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BaseException:
        file.close(); raise RuntimeError('Another extension operation is running')
    return file


def recover_operation(base, targets):
    """Undo a recorded operation only when every current target is recognized."""
    lock=acquire_lock(base)
    try:
        return _recover(base,targets)
    finally:
        lock.close()


def _recover(base, targets):
    journal = Path(base) / 'operation.json'
    data = load_record(journal)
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
        current = virtual[name] if name in virtual else read_file(path)
        try:
            before = None if change['before'] is None else base64.b64decode(change['before'], validate=True)
        except (KeyError, ValueError, TypeError) as error:
            raise ValueError('Invalid recovery snapshot') from error
        if digest(before) != change.get('before_hash'):
            raise ValueError('Recovery snapshot checksum mismatch')
        if digest(current) not in (change.get('before_hash'), change.get('after_hash')):
            raise RuntimeError(f'{path} changed since the interrupted operation; recovery requires inspection')
        virtual[name] = before
        restores.append((path, before, change.get('before_mode') or 0o600))
    for path, before, mode in restores:
        replace_file(path, before, mode)
    journal.unlink()
    return True


def targets():
    result={'menu':MENU,'record':BASE/'installation.json','catalog':BASE/'catalog.json','version':BASE/'VERSION'}
    result.update({name:BASE/name for name in (*HELPERS,*LEGACY_HELPERS)})
    return result

def now(): return datetime.datetime.now(datetime.timezone.utc).isoformat()

def version_tuple(value):
    try:
        parts=value.split('.')
        if len(parts)!=3 or any(not part.isdigit() for part in parts): return None
        return tuple(int(part) for part in parts)
    except (AttributeError,TypeError): return None

def check_installation():
    """Return observations; do not modify the installation."""
    findings=[]
    try:
        record=load_record(BASE/'installation.json')
    except (ValueError,OSError) as exc:
        record=None; findings.append(('record_invalid',str(exc)))
    if (BASE/'operation.json').exists(): findings.append(('interrupted','An unfinished operation needs recovery'))
    if MENU.is_symlink(): findings.append(('menu_unsafe','Menu is a symlink'))
    elif MENU.exists():
        raw=MENU.read_text()
        try:
            menu_store.clean(raw)
            if menu_store.START not in raw: findings.append(('menu_missing','Managed menu section is absent'))
            elif record is None: findings.append(('legacy','Managed section exists without a versioned installation record'))
            elif record:
                expected=record.get('menu_entries')
                if not isinstance(expected,dict): findings.append(('record_invalid','Invalid menu inventory'))
                else:
                    current=menu_store.parse(raw)
                    for key,fingerprint in expected.items():
                        if key not in current: findings.append(('entry_missing',key))
                        elif hashlib.sha256(json.dumps(current[key],sort_keys=True,ensure_ascii=False).encode()).hexdigest()!=fingerprint:
                            findings.append(('entry_changed',key))
        except ValueError as exc:
            proposal=menu_store.missing_end_proposal(raw,record.get('menu_entries') if record else None)
            if proposal:
                findings.append(('missing_end_marker','Proposed placement: immediately after '+proposal[1]))
            else:
                proposal=menu_store.missing_begin_proposal(raw,record.get('menu_entries') if record else None)
                if proposal: findings.append(('missing_begin_marker','Proposed placement: immediately before '+proposal[1]))
                else:
                    proposal=menu_store.missing_both_proposal(raw,record.get('menu_entries') if record else None)
                    if proposal: findings.append(('missing_both_markers','Proposed section: '+proposal[1]+' through '+proposal[2]))
                    else:
                        proposal=menu_store.duplicate_marker_proposal(raw)
                        if proposal: findings.append(('duplicate_marker','Remove one adjacent duplicate '+proposal[1]+' marker'))
                        elif menu_store.duplicate_section_proposal(raw) is not None:
                            findings.append(('duplicate_section','Remove the second matching managed section'))
                        elif menu_store.duplicate_sections_differ(raw):
                            findings.append(('duplicate_sections_differ','Managed sections have different contents; inspection is required'))
                        else: findings.append(('menu_invalid',str(exc)))
    else: findings.append(('menu_missing','Menu file is absent'))
    if record:
        for name in HELPERS:
            if not (BASE/name).is_file() or (BASE/name).is_symlink(): findings.append(('helper_missing',name))
        if not (BASE/'catalog.json').is_file(): findings.append(('catalog_missing','catalog.json'))
        fingerprints=record.get('file_fingerprints',{})
        if not isinstance(fingerprints,dict):
            findings.append(('record_invalid','Invalid file inventory')); fingerprints={}
        for name,expected in fingerprints.items():
            if name not in HELPERS: continue
            path=BASE/name
            if path.is_file() and not path.is_symlink() and hashlib.sha256(path.read_bytes()).hexdigest()!=expected:
                findings.append(('helper_changed',name))
    return {'record':record,'findings':findings}

def check_compatibility():
    """Check required capabilities; a detected interface is not a future compatibility guarantee."""
    if not shutil.which('zenity'): raise RuntimeError('zenity is missing. Install it first using: omarchy pkg add zenity')
    try:
        import gi
        from gi.repository import Gio
    except ImportError as e: raise RuntimeError('Python GObject bindings are missing. Install python-gobject via omarchy pkg add python-gobject') from e
    if not Path('/usr/share/mime/globs2').exists(): raise RuntimeError('The shared MIME database is missing')
    model=Path('/usr/share/omarchy/shell/plugins/menu/Menu.qml')
    if not model.is_file() or 'omarchy-menu.jsonc' not in model.read_text(errors='replace'):
        raise RuntimeError('Omarchy menu extension compatibility is unknown; installation stopped')

def backup(path):
    if path.exists():
        folder=BASE/'backups'
        if BASE.is_symlink() or folder.is_symlink(): raise RuntimeError('Unsafe backup location')
        folder.mkdir(parents=True,exist_ok=True)
        target=folder/('menu-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.jsonc')
        shutil.copy2(path,target); print('Menu backup:',target)

def repair_missing_end():
    """Recheck and insert the missing marker without changing menu entries."""
    if BASE.is_symlink() or MENU.is_symlink(): raise RuntimeError('Unsafe installation or menu path')
    if (BASE/'operation.json').exists(): raise RuntimeError('Recover the unfinished operation first')
    original=read_file(MENU)
    if original is None: raise RuntimeError('Menu file is missing')
    raw=original.decode()
    record=load_record(BASE/'installation.json')
    proposal=menu_store.missing_end_proposal(raw,record.get('menu_entries') if record else None)
    if not proposal: raise RuntimeError('Marker placement is no longer clear; menu left unchanged')
    backup(MENU)
    tx=Transaction(BASE,targets(),'repair-marker')
    try:
        tx.write('menu',proposal[0].encode(),expected=original)
        menu_store.clean(MENU.read_text())
        tx.finish()
    except BaseException:
        tx.close()
        try: recover_operation(BASE,targets())
        except Exception as error: print(f'Recovery requires inspection: {error}',file=sys.stderr)
        raise
    print('Restored end marker after '+proposal[1])

def repair_missing_begin():
    """Recheck and insert the missing begin marker without changing entries."""
    if BASE.is_symlink() or MENU.is_symlink(): raise RuntimeError('Unsafe installation or menu path')
    if (BASE/'operation.json').exists(): raise RuntimeError('Recover the unfinished operation first')
    original=read_file(MENU)
    if original is None: raise RuntimeError('Menu file is missing')
    record=load_record(BASE/'installation.json')
    proposal=menu_store.missing_begin_proposal(original.decode(),record.get('menu_entries') if record else None)
    if not proposal: raise RuntimeError('Marker placement is no longer clear; menu left unchanged')
    backup(MENU)
    tx=Transaction(BASE,targets(),'repair-marker')
    try:
        tx.write('menu',proposal[0].encode(),expected=original)
        menu_store.clean(MENU.read_text())
        tx.finish()
    except BaseException:
        tx.close()
        try: recover_operation(BASE,targets())
        except Exception as error: print(f'Recovery requires inspection: {error}',file=sys.stderr)
        raise
    print('Restored begin marker before '+proposal[1])

def repair_missing_both():
    """Restore both markers only after validating their proposed boundaries."""
    if BASE.is_symlink() or MENU.is_symlink(): raise RuntimeError('Unsafe installation or menu path')
    if (BASE/'operation.json').exists(): raise RuntimeError('Recover the unfinished operation first')
    original=read_file(MENU)
    if original is None: raise RuntimeError('Menu file is missing')
    record=load_record(BASE/'installation.json')
    proposal=menu_store.missing_both_proposal(original.decode(),record.get('menu_entries') if record else None)
    if not proposal: raise RuntimeError('Marker placement is no longer clear; menu left unchanged')
    backup(MENU)
    tx=Transaction(BASE,targets(),'repair-markers')
    try:
        tx.write('menu',proposal[0].encode(),expected=original)
        menu_store.clean(MENU.read_text())
        tx.finish()
    except BaseException:
        tx.close()
        try: recover_operation(BASE,targets())
        except Exception as error: print(f'Recovery requires inspection: {error}',file=sys.stderr)
        raise
    print('Restored markers around '+proposal[1]+' through '+proposal[2])

def repair_duplicate_marker():
    """Remove an adjacent duplicate marker after rechecking the menu."""
    if BASE.is_symlink() or MENU.is_symlink(): raise RuntimeError('Unsafe installation or menu path')
    if (BASE/'operation.json').exists(): raise RuntimeError('Recover the unfinished operation first')
    original=read_file(MENU)
    if original is None: raise RuntimeError('Menu file is missing')
    proposal=menu_store.duplicate_marker_proposal(original.decode())
    if not proposal: raise RuntimeError('Duplicate marker is no longer clear; menu left unchanged')
    backup(MENU)
    tx=Transaction(BASE,targets(),'repair-marker')
    try:
        tx.write('menu',proposal[0].encode(),expected=original)
        menu_store.clean(MENU.read_text())
        menu_store.parse(MENU.read_text())
        tx.finish()
    except BaseException:
        tx.close()
        try: recover_operation(BASE,targets())
        except Exception as error: print(f'Recovery requires inspection: {error}',file=sys.stderr)
        raise
    print('Removed adjacent duplicate '+proposal[1]+' marker')

def repair_duplicate_section():
    """Remove the second identical section after rechecking the menu."""
    if BASE.is_symlink() or MENU.is_symlink(): raise RuntimeError('Unsafe installation or menu path')
    if (BASE/'operation.json').exists(): raise RuntimeError('Recover the unfinished operation first')
    original=read_file(MENU)
    if original is None: raise RuntimeError('Menu file is missing')
    proposal=menu_store.duplicate_section_proposal(original.decode())
    if proposal is None: raise RuntimeError('Duplicate sections are no longer identical or safe; menu left unchanged')
    backup(MENU)
    tx=Transaction(BASE,targets(),'repair-section')
    try:
        tx.write('menu',proposal.encode(),expected=original)
        menu_store.clean(MENU.read_text())
        menu_store.parse(MENU.read_text())
        tx.finish()
    except BaseException:
        tx.close()
        try: recover_operation(BASE,targets())
        except Exception as error: print(f'Recovery requires inspection: {error}',file=sys.stderr)
        raise
    print('Removed second matching managed section')

def build_entry_details(entries, catalog_data, runner):
    """Record generated extension rows only when catalog and row agree."""
    details={}
    if not isinstance(entries,dict) or not isinstance(catalog_data,dict): return details
    def key(value): return hashlib.sha256(value.encode()).hexdigest()[:16]
    for extension,info in catalog_data.items():
        if not isinstance(extension,str) or not isinstance(info,dict): continue
        group=info.get('group'); mime=info.get('mime')
        if not isinstance(group,(list,tuple)) or len(group)!=2 or not all(isinstance(item,str) for item in group): continue
        if not isinstance(mime,str) or not mime: continue
        category,subcategory=group
        extension_hash=key(extension)
        entry_key=menu_store.PREFIX+'.c'+key(category)+'.s'+key(subcategory)+'.e'+extension_hash
        row=entries.get(entry_key)
        if not isinstance(row,dict) or row.get('label')!=extension: continue
        try: action=shlex.split(row.get('action',''))
        except (ValueError,TypeError): continue
        if action!=[str(runner),'choose','extension',extension]: continue
        details[entry_key]={'kind':'extension','extension':extension,'extension_hash':extension_hash,
                            'category':category,'subcategory':subcategory,'mime_type':mime,
                            'action':{'kind':'choose_extension','extension':extension},'source':'generated'}
    return details

def install(kind='install'):
    check_compatibility()
    if BASE.is_symlink(): raise RuntimeError('Installation directory is a symlink; refusing installation')
    if MENU.is_symlink(): raise RuntimeError('Menu file is a symlink; refusing to replace it')
    if (BASE/'operation.json').exists(): raise RuntimeError('An unfinished operation exists; run ./install.sh --repair')
    original_menu=read_file(MENU)
    raw=original_menu.decode() if original_menu is not None else '{}\n'
    menu_store.clean(raw)
    import catalog
    catalog.BASE=BASE; catalog.DATA=BASE/'catalog.json'; catalog.MENU=MENU
    entries,data=catalog.generate(persist=False)
    result=menu_store.merge(raw,entries)
    previous=load_record(BASE/'installation.json')
    if previous is not None and not isinstance(previous.get('history',[]),list): raise ValueError('Invalid installation history')
    if previous:
        installed=version_tuple(previous.get('project_version')); available=version_tuple(VERSION)
        if not installed or not available: raise RuntimeError('Cannot determine installed version safely; inspect before continuing')
        if installed>available: raise RuntimeError('Installed version is newer than this installer; downgrade refused')
    record={'record_format':1,'project_version':VERSION,'installation_id':previous.get('installation_id',uuid.uuid4().hex) if previous else uuid.uuid4().hex,
            'state':'complete','menu_entries':{key:hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest() for key,value in entries.items()},
            'entry_details':build_entry_details(entries,data,BASE/'catalog.py'),
            'installed_files':list(HELPERS)+['catalog.json','VERSION'],
            'file_fingerprints':{name:hashlib.sha256((SOURCE/name).read_bytes()).hexdigest() for name in HELPERS},
            'history':previous.get('history',[]) if previous else []}
    add_history(record,{'operation':kind,'at':now(),'version':VERSION,'previous_version':previous.get('project_version') if previous else None})
    backup(MENU)
    tx=Transaction(BASE,targets(),kind)
    try:
        for name in HELPERS:
            src=SOURCE/name
            if src.resolve()!= (BASE/name).resolve(): tx.write(name,src.read_bytes(),0o755 if name=='catalog.py' else 0o600)
        if previous:
            for name in LEGACY_HELPERS:
                if name in previous.get('installed_files',[]) and read_file(BASE/name) is not None:
                    tx.write(name,None)
        tx.write('version',(VERSION+'\n').encode())
        tx.write('catalog',(json.dumps(data,ensure_ascii=False,indent=2)+'\n').encode())
        tx.write('menu',result.encode(),expected=original_menu)
        tx.write('record',(json.dumps(record,ensure_ascii=False,separators=(',',':'))+'\n').encode())
        if MENU.read_text()!=result or menu_store.parse(result).get(menu_store.PREFIX) is None:
            raise RuntimeError('Installation verification failed')
        failures=[item for item in check_installation()['findings'] if item[0]!='interrupted']
        if failures: raise RuntimeError('Installation verification failed: '+str(failures[0]))
        tx.finish()
    except BaseException:
        tx.close()
        try: recover_operation(BASE,targets())
        except Exception as error: print(f'Recovery requires inspection: {error}',file=sys.stderr)
        raise
    print(f'Installed {len(entries)} menu entries in {MENU}')
    print('Open Super + Space > Setup > Defaults > File Extensions.')

def refresh():
    # The same transaction and inventory update are used for catalog refresh.
    install('refresh')

def uninstall():
    if BASE.is_symlink(): raise RuntimeError('Installation directory is a symlink; refusing cleanup')
    if MENU.is_symlink(): raise RuntimeError('Menu file is a symlink; refusing to replace it')
    if (BASE/'operation.json').exists(): raise RuntimeError('An unfinished operation exists; run ./install.sh --repair')
    cleaned=None
    original_menu=None
    if MENU.exists():
        original_menu=read_file(MENU)
        raw=original_menu.decode()
        # Validate even when markers are missing, so a damaged section or an
        # unmanaged collision never causes us to remove helpers still in use.
        cleaned,_=menu_store.clean(raw)
        if menu_store.START in raw:
            backup(MENU)
        else:
            cleaned=None
            print('No managed menu section found.')
    else:
        print('No menu file found.')
    cache=BASE/'__pycache__'
    if cache.is_symlink(): raise RuntimeError('Python cache is a symlink; refusing cleanup')
    record=load_record(BASE/'installation.json')
    if record:
        add_history(record,{'operation':'uninstall','at':now(),'version':record.get('project_version')})
        name='installation-history-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.json'
        write_record(BASE/'backups'/name,record)
    tx=Transaction(BASE,targets(),'uninstall')
    try:
        if cleaned is not None: tx.write('menu',cleaned.encode(),expected=original_menu)
        for name in (*HELPERS,*LEGACY_HELPERS,'catalog','version','record'):
            if read_file(targets()[name]) is not None: tx.write(name,None)
        tx.finish()
    except BaseException:
        tx.close()
        try: recover_operation(BASE,targets())
        except Exception as error: print(f'Recovery requires inspection: {error}',file=sys.stderr)
        raise
    if cleaned is not None: print('Managed menu entries removed.')
    if cache.is_dir():
        for path in cache.iterdir():
            if path.name.startswith(tuple(name[:-3]+'.' for name in (*HELPERS,*LEGACY_HELPERS))) and path.name.endswith('.pyc') and (path.is_file() or path.is_symlink()):
                path.unlink()
        if not any(cache.iterdir()): cache.rmdir()
    print('Installed helpers and catalog removed. Backups remain at',BASE/'backups')
    print('File associations were not changed.')

def offer_source_removal():
    """Offer removal only for the source checkout from which this script runs."""
    if not sys.stdin.isatty(): return
    root=SOURCE.parent
    if root.is_symlink() or not (root/'.git').is_dir() or root.resolve() in (Path.home().resolve(),Path('/')):
        print('Source checkout not identified; it was kept.'); return
    try:
        status=subprocess.run(['git','-C',str(root),'status','--short','--ignored'],capture_output=True,text=True,timeout=10)
        print('Checkout status: '+('changes or ignored files exist' if status.stdout else 'no changes reported') if status.returncode==0 else 'Checkout status could not be determined.')
    except (OSError,subprocess.SubprocessError): print('Checkout status could not be determined.')
    print(f'The source checkout is {root}. Deleting it also deletes its Git history, changes and ignored files.')
    answer=input('Keep it? Press Enter to keep, or type DELETE SOURCE to remove it: ')
    if answer=='DELETE SOURCE':
        if root.resolve() in (Path.home().resolve(),Path('/')) or root.is_symlink(): raise RuntimeError('Unsafe source path')
        shutil.rmtree(root)
        print('Source checkout removed.')
    else: print('Source checkout kept.')

if __name__=='__main__':
    try:
        if os.geteuid()==0: raise RuntimeError('Run as your regular user, without sudo.')
        if len(sys.argv)!=2: raise RuntimeError('Usage: install.sh [--install|--repair|--reinstall]')
        action={'--install':'install','-r':'repair','--repair':'repair','-re':'reinstall','--reinstall':'reinstall'}.get(sys.argv[1],sys.argv[1])
        if action=='menu':
            import installer_ui
            action=installer_ui.select(sys.modules[__name__])
        if action=='install': install()
        elif action=='uninstall':
            uninstall()
            offer_source_removal()
        elif action=='reinstall':
            if not (BASE/'installation.json').exists() and not (MENU.exists() and menu_store.START in MENU.read_text()):
                raise RuntimeError('No existing installation found to reinstall')
            install('reinstall')
        elif action=='repair':
            import repair
            if not repair.run(sys.modules[__name__]): sys.exit(1)
        elif action!='quit': raise RuntimeError('Unknown action: '+action)
    except (Exception,KeyboardInterrupt) as e:
        print('Error:',e,file=sys.stderr)
        if isinstance(e,Exception) and sys.stdin.isatty() and locals().get('action') in ('install','uninstall','reinstall'):
            try:
                reply=input('Run inspection and view available repairs? [y/N] ').strip().lower()
                if reply in ('y','yes'):
                    import repair
                    repair.run(sys.modules[__name__])
            except (Exception,KeyboardInterrupt) as repair_error:
                print('Repair stopped:',repair_error,file=sys.stderr)
        sys.exit(1)
