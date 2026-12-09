# File Extensions for Omarchy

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

Download or clone this repository, open a terminal in the folder, and run:

```bash
git clone https://github.com/EbanNox/omarchy-file-extensions.git && cd omarchy-file-extensions && ./install.sh
```

Run it as your normal user, **without sudo**. It backs up and merges your existing menu file, preserves other entries and comments, and refuses conflicting unmanaged File Extensions entries rather than overwriting them. Running it again updates its own managed section. The menu normally reloads automatically; if needed run `omarchy menu refresh`.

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

This removes only the managed menu entries, after backing up the menu. It deliberately keeps previously chosen file associations, the installed helper, generated data, and backups. To revert an association, use the menu before uninstalling or carefully restore an appropriate `mimeapps.list` backup. Backups may contain personal application choices; review them before sharing.

## Develop and test

```bash
/usr/bin/python3 -m unittest discover -s tests -v
```

#### Coming soon

An update is on its way! File Extensions will have a TUI and GUI, along with management tools for adding, moving, or removing entries in the Omarchy menu, including custom entries for file extensions that aren't in the MIME database. The update will also help detect and recover from problems if something goes wrong or a problem already exists.

---
###  License and attribution
This project is available under the [MIT license](LICENSE). Two JSONC parsing expressions in `src/menu_store.py` are adapted from Omarchy's `shell/plugins/menu/MenuModel.js`; Omarchy's copyright and MIT license notice are included in [THIRD-PARTY-NOTICES](THIRD-PARTY-NOTICES).
