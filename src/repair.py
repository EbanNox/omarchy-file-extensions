"""Plan and apply explicitly selected, bounded repairs."""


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
        if action == 'recover': manager.recover_operation(manager.BASE, manager.targets())
        elif action == 'restore_end': manager.repair_missing_end()
        elif action == 'restore_begin': manager.repair_missing_begin()
        elif action == 'restore_both': manager.repair_missing_both()
        elif action == 'remove_duplicate_marker': manager.repair_duplicate_marker()
        elif action == 'remove_duplicate_section': manager.repair_duplicate_section()
        elif action == 'rebuild': manager.install('repair')
        print(f'Completed: {label}')
    remaining = manager.check_installation()['findings']
    for code, detail in remaining: print(f'Remaining: {code}: {detail}')
    return not remaining
