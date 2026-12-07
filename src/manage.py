#!/usr/bin/python3
"""Install or remove user-owned Omarchy menu entries."""
import datetime, os, shutil, sys
from pathlib import Path
import menu_store

HOME=Path.home()
CONFIG=Path(os.environ.get('XDG_CONFIG_HOME',HOME/'.config'))
DATA_HOME=Path(os.environ.get('XDG_DATA_HOME',HOME/'.local/share'))
BASE=Path(os.environ.get('EXTENSION_CATALOG_BASE',DATA_HOME/'omarchy-file-extensions'))
MENU=Path(os.environ.get('EXTENSION_CATALOG_MENU',CONFIG/'omarchy/extensions/omarchy-menu.jsonc'))
SOURCE=Path(__file__).resolve().parent

def backup(path):
    if path.exists():
        folder=BASE/'backups';folder.mkdir(parents=True,exist_ok=True)
        target=folder/('menu-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.jsonc')
        shutil.copy2(path,target); print('Menu backup:',target)

def install():
    if not shutil.which('zenity'): raise RuntimeError('zenity is missing. Install it first using: omarchy pkg add zenity')
    try:
        import gi
        from gi.repository import Gio
    except ImportError as e: raise RuntimeError('Python GObject bindings are missing. Install python-gobject via omarchy pkg add python-gobject') from e
    if not Path('/usr/share/mime/globs2').exists(): raise RuntimeError('The shared MIME database is missing')
    if MENU.is_symlink(): raise RuntimeError('Menu file is a symlink; refusing to replace it')
    raw=MENU.read_text() if MENU.exists() else '{}\n'
    menu_store.clean(raw)
    import catalog
    # Generate with the final installation path as the action target.
    catalog.BASE=BASE; catalog.DATA=BASE/'catalog.json'; catalog.MENU=MENU
    entries=catalog.generate()
    result=menu_store.merge(raw,entries)
    backup(MENU)
    BASE.mkdir(parents=True,exist_ok=True)
    for name in ('catalog.py','menu_store.py','manage.py'):
        src=SOURCE/name; dst=BASE/name
        if src.resolve()!=dst.resolve(): shutil.copy2(src,dst)
    (BASE/'catalog.py').chmod(0o755)
    menu_store.write_atomic(MENU,result)
    print(f'Installed {len(entries)} menu entries in {MENU}')
    print('Open Super + Space > Setup > Defaults > File Extensions.')

def uninstall():
    if not MENU.exists(): print('No menu file found; nothing to remove.'); return
    if MENU.is_symlink(): raise RuntimeError('Menu file is a symlink; refusing to replace it')
    raw=MENU.read_text()
    if menu_store.START not in raw: print('No managed section found; nothing removed.'); return
    cleaned,_=menu_store.clean(raw)
    backup(MENU); menu_store.write_atomic(MENU,cleaned)
    print('Menu entries removed. Settings, catalog and backups remain at',BASE)
    print('File associations were not changed.')

if __name__=='__main__':
    try:
        if os.geteuid()==0: raise RuntimeError('Run as your regular user, without sudo.')
        if len(sys.argv)!=2 or sys.argv[1] not in ('install','uninstall'): raise RuntimeError('Usage: manage.py install|uninstall')
        (install if sys.argv[1]=='install' else uninstall)()
    except (Exception,KeyboardInterrupt) as e:
        print('Error:',e,file=sys.stderr);sys.exit(1)
