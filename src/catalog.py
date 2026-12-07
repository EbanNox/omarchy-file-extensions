#!/usr/bin/python3
"""Generate and operate an XDG MIME-based Omarchy file type catalog."""
import collections, hashlib, json, os, re, shutil, subprocess, sys
import menu_store
from pathlib import Path
import gi
gi.require_version('Gio', '2.0')
from gi.repository import Gio

HOME=Path.home()
BASE=Path(os.environ.get('EXTENSION_CATALOG_BASE', Path(os.environ.get('XDG_DATA_HOME', HOME/'.local/share'))/'omarchy-file-extensions'))
DATA=BASE/'catalog.json'
CONFIG=Path(os.environ.get('XDG_CONFIG_HOME', HOME/'.config'))
MENU=Path(os.environ.get('EXTENSION_CATALOG_MENU', CONFIG/'omarchy/extensions/omarchy-menu.jsonc'))
PREFIX='setup.default.file-extensions'

def group(mime):
    m=mime.lower()
    if m.startswith('audio/'): return ('Media','Audio')
    if m.startswith('video/'): return ('Media','Video')
    if m.startswith('image/'): return ('Media','Images')
    if re.search(r'(zip|tar|compress|archive|7z|rar|bzip|gzip|zstd|xz|cab|arj|lzh|lzma)',m): return ('Archives','Compressed files')
    if re.search(r'(pdf|postscript|djvu|epub|mobi|ebook)',m): return ('Documents','Books and PDFs')
    if re.search(r'(spreadsheet|excel|opendocument.spreadsheet|csv)',m): return ('Documents','Spreadsheets')
    if re.search(r'(presentation|powerpoint|opendocument.presentation|keynote)',m): return ('Documents','Presentations')
    if re.search(r'(word|wordprocessing|opendocument.text|rtf|msword)',m): return ('Documents','Word processing')
    if m.startswith('text/') or re.search(r'(xml|json|yaml|toml|script|source|program|x-desktop)',m): return ('Text and code','Text and source')
    if re.search(r'(font|opentype|truetype|woff)',m): return ('Design','Fonts')
    if re.search(r'(3d|model/|blender|cad|stl|collada|gltf)',m): return ('Design','3D and CAD')
    if re.search(r'(database|sqlite|sql)',m): return ('Data','Databases')
    if re.search(r'(certificate|pkcs|pgp|signature|key|crypto)',m): return ('Security','Certificates and keys')
    if re.search(r'(package|debian|rpm|appimage|flatpak|executable|sharedlib|disk-image|iso9660)',m): return ('Software','Packages and images')
    return ('Other','Other file types')

def catalog():
    candidates=collections.defaultdict(list)
    files=[Path('/usr/share/mime/globs2'),HOME/'.local/share/mime/globs2']
    for path in files:
        if not path.exists(): continue
        for line in path.read_text(errors='replace').splitlines():
            if line.startswith('#'): continue
            parts=line.split(':')
            if len(parts)<3: continue
            weight,mime,glob=parts[:3]
            if not weight.isdigit() or not re.fullmatch(r'\*\.[A-Za-z0-9][A-Za-z0-9_+.-]*',glob): continue
            ext=glob[1:].lower()
            candidates[ext].append((int(weight),mime))
    out={}
    for ext,choices in candidates.items():
        ordered=sorted(set(choices),key=lambda x:(-x[0],x[1]))
        mime=ordered[0][1]
        out[ext]={'mime':mime,'alternatives':sorted({x[1] for x in ordered[1:] if x[1]!=mime}),'group':group(mime)}
    return dict(sorted(out.items()))

def key(s): return hashlib.sha256(s.encode()).hexdigest()[:16]
def generate():
    data=catalog(); groups=collections.defaultdict(lambda: collections.defaultdict(list))
    for ext,info in data.items(): groups[info['group'][0]][info['group'][1]].append(ext)
    menu={}
    menu[PREFIX]={'icon':'󰈔','label':'File Extensions','title':'File Extensions'}
    runner=str(BASE/'catalog.py')
    import shlex
    menu[PREFIX+'.refresh']={'label':'Refresh extension catalog','action':shlex.quote(runner)+' refresh','description':'Update the catalog from the system MIME database'}
    action=lambda kind,value: ' '.join(map(shlex.quote,[runner,'choose',kind,value]))
    for cat,subs in sorted(groups.items()):
        c=PREFIX+'.c'+key(cat); menu[c]={'label':cat,'title':cat}
        menu[c+'.all']={'label':'Set all in '+cat,'action':action('category',cat),'description':'Choose one app for all file types in this category'}
        for sub,exts in sorted(subs.items()):
            s=c+'.s'+key(sub); menu[s]={'label':sub,'title':sub}
            menu[s+'.all']={'label':'Set all in '+sub,'action':action('subcategory',cat+'\t'+sub),'description':'Choose one app for this whole group'}
            for ext in exts:
                info=data[ext]; eid=s+'.e'+key(ext)
                note=info['mime'] + ('; multiple possible types' if info['alternatives'] else '')
                menu[eid]={'label':ext,'description':note,'action':action('extension',ext)}
    BASE.mkdir(parents=True,exist_ok=True)
    DATA.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
    return menu

def dialog(*args):
    return subprocess.run(['zenity',*args],text=True,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)

def choose(kind,value):
    data=json.loads(DATA.read_text())
    if kind=='extension': exts=[value] if value in data else []
    elif kind=='category': exts=[e for e,d in data.items() if d['group'][0]==value]
    elif kind=='subcategory':
        cat,sub=value.split('\t',1); exts=[e for e,d in data.items() if d['group']==[cat,sub]]
    else: raise ValueError('Unknown selection')
    if not exts: raise ValueError('No file types found')
    mimes=sorted({data[e]['mime'] for e in exts})
    apps=[]; seen=set()
    for app in Gio.AppInfo.get_all():
        ident=app.get_id()
        if not ident or ident in seen or not app.should_show(): continue
        seen.add(ident); apps.append((app.get_display_name(),ident))
    apps.sort(key=lambda a:(a[0].casefold(),a[1]))
    title=value.replace('\t',' / ')
    helptext=(f'{title}: {len(exts)} extensions, {len(mimes)} file types. '\
      'Settings apply to MIME file types: extensions that share a type change together. '\
      'Choose an app capable of opening these files.')
    args=['--list','--title=Choose default application','--text='+helptext,'--width=720','--height=560','--column=Application','--column=Desktop ID','--print-column=2']
    for name,ident in apps: args.extend([name,ident])
    selected=dialog(*args)
    if selected.returncode: return
    ident=selected.stdout.strip(); app=Gio.DesktopAppInfo.new(ident)
    if not app: raise ValueError('Application no longer available')
    if len(mimes)>1:
        confirm=dialog('--question','--title=Confirm file defaults','--text='+f'Set {app.get_display_name()} as the default for {len(mimes)} file types ({len(exts)} extensions) in {title}?\n\nSome file types also cover extensions in other groups. You can change them again later.','--ok-label=Set defaults','--cancel-label=Cancel')
        if confirm.returncode: return
    backup=BASE/'backups'; backup.mkdir(parents=True,exist_ok=True)
    from datetime import datetime
    settings=CONFIG/'mimeapps.list'
    if settings.exists(): shutil.copy2(settings,backup/('mimeapps-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.list'))
    # Some desktop defaults use older MIME aliases (for example video/x-matroska).
    # Set those too so canonical and alias lookups agree.
    all_mimes=set(mimes)
    for alias_file in (Path('/usr/share/mime/aliases'), HOME/'.local/share/mime/aliases'):
        if alias_file.exists():
            for line in alias_file.read_text(errors='replace').splitlines():
                parts=line.split()
                if len(parts)==2 and parts[1] in mimes: all_mimes.add(parts[0])
    failures=[]
    for mime in sorted(all_mimes):
        try:
            if not app.set_as_default_for_type(mime): failures.append(mime)
        except Exception as e: failures.append(mime+': '+str(e))
    if failures: dialog('--error','--title=Some defaults were not changed','--text='+'\n'.join(failures[:20]))
    else: dialog('--info','--title=File defaults updated','--text='+f'{app.get_display_name()} is now the default for {len(mimes)} file type(s).')

if __name__=='__main__':
    try:
        if sys.argv[1]=='generate': print(json.dumps(generate(),ensure_ascii=False))
        elif sys.argv[1]=='choose': choose(sys.argv[2],sys.argv[3])
        elif sys.argv[1]=='refresh':
            raw=MENU.read_text() if MENU.exists() else '{}\n'
            menu_store.clean(raw)  # Refuse conflicts before generating data.
            entries=generate()
            menu_store.write_atomic(MENU,menu_store.merge(raw,entries))
            dialog('--info','--title=File Extensions','--text=Catalog refreshed from the system MIME database.')
        else: raise ValueError('Unknown command')
    except Exception as exc:
        if os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'): dialog('--error','--title=File Extensions','--text='+str(exc))
        else: print(str(exc),file=sys.stderr)
        sys.exit(1)
