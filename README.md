# File Extensions for Omarchy

The current project version is recorded in [VERSION](VERSION).

Choose default applications for file types from **Super + Space → Setup → Defaults → File Extensions**. Browse categories such as Media → Audio or Video, Documents, Archives, and Text and Code. Choose an individual extension or use **Set all** at the top of a group.

This is a community **menu extension**, not an official Omarchy shell plugin. It uses Omarchy's user menu extension file; it does not modify `/usr/share/omarchy` or install packages. The chooser lists installed desktop applications. Pick one that supports the files you want to open.

## Screenshots

| Main menu | Setup | Defaults |
|:---:|:---:|:---:|
| ![Omarchy main menu with Setup selected](screenshots/1.png) | ![Setup menu with Defaults selected](screenshots/2.png) | ![Defaults menu with File Extensions selected](screenshots/3.png) |

| File Extensions | Media | Video extensions |
|:---:|:---:|:---:|
| ![File Extensions categories with Media selected](screenshots/4.png) | ![Media menu with Video selected](screenshots/5.png) | ![Video extensions with MP4 selected](screenshots/6.png) |
| | ![Video menu with Set all in Video selected](screenshots/7.png)<br>**Set all in Video** | |

## Install

You need Omarchy with its current JSONC menu-extension support, Python 3 with PyGObject, Zenity, and the shared MIME database. If any are missing, install them through Omarchy first:
```bash
omarchy pkg add python python-gobject zenity shared-mime-info
```

To Install, copy and paste this:
```bash
git clone https://github.com/EbanNox/omarchy-file-extensions.git && cd omarchy-file-extensions && ./install.sh
```

Run it as your normal user, **without sudo**. It backs up and merges your existing menu file, preserves other entries and comments, and refuses conflicting unmanaged File Extensions entries rather than overwriting them. To update an older installation, run the installer again and select **Update**. The menu normally reloads automatically; if needed run `omarchy menu refresh`.

The installer opens a keyboard-driven menu. Use the arrow keys to select an action and Enter to start it.  

Existing Installer Options:
```bash
./install.sh --install    # Install or update without the menu
./install.sh --repair     # Inspect and select available repairs (-r also works)
./install.sh --reinstall  # Rebuild an existing installation (-re also works)
```

The installer records its files and menu entries, verifies its work, and uses an operation journal to help recover interrupted changes. Existing unversioned managed installations can be updated. Repair can restore an interrupted operation, rebuild missing or changed managed files and entries, offer to restore missing markers when tracked entries establish clear boundaries, remove an adjacent duplicate marker, and remove a second identical managed section when the resulting menu is valid. Different sections require inspection. It does not automatically resolve every damaged or ambiguous menu. If another program changed a file after an interrupted operation, recovery stops for inspection rather than overwriting that change. The compatibility check looks for known prerequisites and the Omarchy menu-extension interface; it cannot guarantee compatibility with future changes.

There is no root access or background service involved.

## Use

1. Open **Super + Space → Setup → Defaults → File Extensions**.
2. Choose a category, then a subgroup such as **Media → Video**.
3. Select an extension or **Set all**, then choose an installed application.
4. Confirm a group-wide change. Select **Refresh extension catalog** to rebuild the list after MIME database updates.

The catalog is generated from `shared-mime-info` and user MIME entries. The exact extensions available depend on the machine; it cannot enumerate every extension that exists. Linux chooses applications using MIME types, not solely filename suffixes: multiple extensions may share a type, a suffix may match more than one type, and file content can affect detection. Changing one entry may therefore affect related extensions. MIME aliases are also set so common legacy names resolve consistently. The tool does not verify that an app can actually open every selected format.

Before changing associations, the tool backs up the user MIME defaults under `${XDG_DATA_HOME:-~/.local/share}/omarchy-file-extensions/backups/`. Some settings may also be governed by desktop-specific association files or other tools. Bulk changes can be partially applied if a setting fails; an error lists failures, and the backup remains available.

## Uninstall

From the cloned repository:

```bash
./uninstall.sh
```

This removes the managed menu entries after backing up the menu, along with the installed helpers and generated catalog. It keeps previously chosen file associations, backups, and the cloned repository. If the menu is damaged or contains conflicting unmanaged entries, removal stops rather than guessing what to remove. To revert an association, use the menu before uninstalling or carefully restore an appropriate `mimeapps.list` backup. Backups may contain personal application choices; review them before sharing.

When run in a terminal, uninstall offers an optional source-checkout deletion after the extension is removed. Keeping the checkout is the default. Deleting it also removes its Git history, local changes and ignored files. Installation history is retained with backups.

## Develop and test

```bash
/usr/bin/python3 -m unittest discover -s tests -v
```

#### Coming soon

An update is on its way! File Extensions will have a TUI and GUI, along with management tools for adding, moving, or removing entries in the Omarchy menu, including custom entries for file extensions that aren't in the MIME database. The update will also help detect and recover from problems if something goes wrong or a problem already exists.

---
###  License and attribution
This project is available under the [MIT license](LICENSE). Two JSONC parsing expressions in `src/menu_store.py` are adapted from Omarchy's `shell/plugins/menu/MenuModel.js`; Omarchy's copyright and MIT license notice are included in [THIRD-PARTY-NOTICES](THIRD-PARTY-NOTICES).
