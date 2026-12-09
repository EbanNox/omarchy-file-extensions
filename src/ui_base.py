"""Shared user-interface module; currently provides a terminal interface."""
import curses
import os
import sys
import textwrap
from pathlib import Path


def theme_color():
    """Approximate the active theme's accent with a portable terminal color."""
    try:
        import tomllib
        path=Path.home()/'.local/state/omarchy/current/theme/colors.toml'
        value=tomllib.loads(path.read_text()).get('accent','#55cccc').lstrip('#')
        rgb=tuple(int(value[i:i+2],16) for i in (0,2,4))
        palette=[(curses.COLOR_RED,(255,0,0)),(curses.COLOR_GREEN,(0,255,0)),
                 (curses.COLOR_YELLOW,(255,255,0)),(curses.COLOR_BLUE,(0,0,255)),
                 (curses.COLOR_MAGENTA,(255,0,255)),(curses.COLOR_CYAN,(0,255,255)),
                 (curses.COLOR_WHITE,(255,255,255))]
        return min(palette,key=lambda p:sum((a-b)**2 for a,b in zip(rgb,p[1])))[0]
    except (OSError,ValueError,TypeError,ImportError): return curses.COLOR_CYAN


def select_repairs(actions):
    """Select a batch with arrows and Space; Enter applies the selection."""
    def draw(screen):
        curses.curs_set(0); screen.keypad(True)
        selected=0; enabled=set(range(len(actions)))
        while True:
            screen.erase(); h,w=screen.getmaxyx()
            lines=['SELECT REPAIRS','↑↓ move   Space toggle   Enter apply   Esc cancel','']
            lines += [('› ' if i==selected else '  ')+('[x] ' if i in enabled else '[ ] ')+label
                      for i,(_,label) in enumerate(actions)]
            lines += ['', 'Selected repair:'] + textwrap.wrap(actions[selected][1],width=max(10,w-2))
            for i,line in enumerate(lines[:max(0,h-1)]):
                try: screen.addnstr(i,0,line,max(0,w-1),curses.A_REVERSE if i==selected+3 else 0)
                except curses.error: pass
            screen.refresh(); key=screen.getch()
            if key==27: return set()
            if key==curses.KEY_UP: selected=(selected-1)%len(actions)
            elif key==curses.KEY_DOWN: selected=(selected+1)%len(actions)
            elif key==ord(' '):
                if selected in enabled: enabled.remove(selected)
                else: enabled.add(selected)
            elif key in (10,13,curses.KEY_ENTER): return {i+1 for i in enabled}
    return curses.wrapper(draw)


def select(manager):
    report=manager.check_installation()
    record=report['record']
    old_menu=manager.MENU.exists() and manager.menu_store.START in manager.menu_store.retrieve(manager.MENU, errors='replace') if not manager.MENU.is_symlink() else False
    installed=bool(record or old_menu)
    installed_version=record.get('project_version') if record else None
    def version(value):
        try: return tuple(int(part) for part in value.split('.'))
        except (ValueError,AttributeError): return None
    current=version(manager.VERSION); prior=version(installed_version)
    allow_install=not installed or (prior is not None and current is not None and current>prior)
    allow_reinstall=installed and (prior is None or current is None or prior<=current)
    items=[('Update' if installed else 'Install','install',allow_install),
           ('Repair / inspect','repair',True),('Reinstall','reinstall',allow_reinstall),('Quit','quit',True)]
    def draw(screen):
        curses.curs_set(0)
        screen.keypad(True)
        if curses.has_colors():
            curses.start_color(); curses.use_default_colors(); curses.init_pair(1,theme_color(),-1)
        selected=0
        if not os.environ.get('NO_COLOR') and not os.environ.get('REDUCE_MOTION'):
            screen.timeout(70)
            for frame in ('░','▒','▓','█'):
                screen.erase()
                try: screen.addnstr(1,1,frame*min(28,max(0,screen.getmaxyx()[1]-2)),max(0,screen.getmaxyx()[1]-2),curses.color_pair(1) if curses.has_colors() else 0)
                except curses.error: pass
                screen.refresh()
                if screen.getch()!=-1: break
            screen.timeout(-1)
        while True:
            screen.erase(); h,w=screen.getmaxyx()
            compact=h<16 or w<60
            lines=['╭──────────────────────────────────────────────────────────╮',
                   '│  █▀▀ █ █   █▀▀   █▀▀ ▀▄▀ ▀█▀ █▀▀ █▄ █ █▀ █ █▀█ █▄ █ █▀   │',
                   '│  █▀  █ █▄▄ ██▄   ██▄ █ █  █  ██▄ █ ▀█ ▄█ █ █▄█ █ ▀█ ▄█   │',
                   '│              F O R   O M A R C H Y                       │',
                   '╰──────────────────────────────────────────────────────────╯',
                   'FILE EXTENSIONS  v'+manager.VERSION,
                   'Installed: '+(installed_version or ('legacy / unknown' if installed else 'no')),'']
            if compact: lines=['FILE EXTENSIONS  v'+manager.VERSION,'']
            item_start=len(lines)
            for i,(label,_,enabled) in enumerate(items):
                lines.append(('  › ' if i==selected else '    ')+label+('' if enabled else '  (unavailable)'))
            lines+=['','↑↓ move   Enter select   q quit']
            for i,line in enumerate(lines[:max(0,h-1)]):
                attr=curses.A_BOLD if i<6 else 0
                if item_start<=i<item_start+len(items):
                    idx=i-item_start
                    if not items[idx][2]: attr|=curses.A_DIM
                    if idx==selected: attr|=curses.A_REVERSE
                if curses.has_colors() and i<6: attr|=curses.color_pair(1)
                try: screen.addnstr(i,0,line,max(0,w-1),attr)
                except curses.error: pass
            screen.refresh(); key=screen.getch()
            if key in (ord('q'),27): return 'quit'
            if key in (curses.KEY_UP,ord('k')): selected=(selected-1)%len(items)
            elif key in (curses.KEY_DOWN,ord('j')): selected=(selected+1)%len(items)
            elif key in (10,13,curses.KEY_ENTER) and items[selected][2]: return items[selected][1]
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise RuntimeError('Interactive menu requires a terminal; use --install, --repair or --reinstall')
    return curses.wrapper(draw)
