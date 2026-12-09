![File Extensions for Omarchy: a community menu extension](assets/readme/branding/file-extensions-banner.svg)

# File Extensions for Omarchy

Choose default applications for file types from **Super + Space → Setup → Defaults → File Extensions**. Browse categories such as Media → Audio or Video, Documents, Archives, and Text and Code. Choose an individual extension or use **Set all** at the top of a group.

This is a community **menu extension**, not an official Omarchy shell plugin. It uses Omarchy's user menu extension file; it does not modify `/usr/share/omarchy` or install packages. The chooser lists installed desktop applications. Pick one that supports the files you want to open.

The project version is recorded in [VERSION](VERSION). This README describes the **0.1.0 development work** on `development-wip`. Features and repair behavior are still being developed and tested.

## Screenshots

| Main menu | Setup | Defaults |
|:---:|:---:|:---:|
| ![Omarchy main menu with Setup selected](assets/readme/screenshots/1.png) | ![Setup menu with Defaults selected](assets/readme/screenshots/2.png) | ![Defaults menu with File Extensions selected](assets/readme/screenshots/3.png) |

| File Extensions | Media | Video extensions |
|:---:|:---:|:---:|
| ![File Extensions categories with Media selected](assets/readme/screenshots/4.png) | ![Media menu with Video selected](assets/readme/screenshots/5.png) | ![Video extensions with MP4 selected](assets/readme/screenshots/6.png) |
| | ![Video menu with Set all in Video selected](assets/readme/screenshots/7.png)<br>**Set all in Video** | |

---

## Install
You need Omarchy with JSONC menu-extension support, Python 3 with PyGObject, Zenity, and the shared MIME database. If any are missing, install them through Omarchy first:

```bash
omarchy pkg add python python-gobject zenity shared-mime-info
```

To try the development branch, copy and paste this:

```bash
git clone --branch development-wip https://github.com/EbanNox/omarchy-file-extensions.git && cd omarchy-file-extensions && ./install.sh
```

Run it as your normal user, **without sudo**. The installer opens a keyboard-driven menu: use the arrow keys to select an action and Enter to start it. It backs up and merges your existing menu file, preserves other entries and comments, and refuses conflicting unmanaged File Extensions entries rather than overwriting them. The menu normally reloads automatically; if needed run `omarchy menu refresh`.

To update a recorded older installation, run the installer again and select **Update**. If an older installation has no recorded version, the menu identifies it as legacy/unknown; the direct `--install` command can update a recognized managed installation.

---

### Installer options
From the cloned repository:

```bash
./install.sh              # Open the installer menu
./install.sh --install    # Install or update without the menu
./install.sh --repair     # Inspect and select available repairs (-r also works)
./install.sh --reinstall  # Rebuild an existing installation (-re also works)
```

There is no root access or background service involved.

---

## Use
1. Open **Super + Space → Setup → Defaults → File Extensions**.
2. Choose a category, then a subgroup such as **Media → Video**.
3. Select an extension or **Set all**, then choose an installed application.
4. Confirm a change affecting multiple MIME types. Select **Refresh extension catalog** to rebuild the list after MIME database updates.

The catalog is generated from `shared-mime-info` and user MIME entries. The exact extensions available depend on the machine; it cannot enumerate every extension that exists. Linux chooses applications using MIME types, not solely filename suffixes: multiple extensions may share a type, a suffix may match more than one type, and file content can affect detection. Changing one entry may therefore affect related extensions. MIME aliases are also set so common legacy names resolve consistently. The tool currently does not verify that an app can actually open every selected format.

Before changing associations, the tool backs up the user MIME defaults under `${XDG_DATA_HOME:-~/.local/share}/omarchy-file-extensions/backups/`. Some settings may also be governed by desktop-specific association files or other tools. Bulk changes can be partially applied if a setting fails; an error lists failures, and the backup remains available.

---

## Tracking, repair, and recovery
The installer records its installed files and generated menu entries, verifies its work, and uses an operation journal to help recover interrupted changes. Existing unversioned managed installations can be updated.

Run `./install.sh --repair` to inspect the installation. The current development version can:

- Inspect extension keys, hashes, labels, actions, tracking, and catalog data, and report connected findings.
- Automatically correct a narrow label-only mismatch when the recorded evidence supports it.
- Offer repairs for clear missing or adjacent duplicate markers, or a second identical managed section.
- Offer recovery of an interrupted operation when the recorded files can be safely restored.

Other repair actions are currently presented for selection. A **rebuild replaces edits inside the managed menu section**, so review the selected actions before continuing. Different sections and other ambiguous cases may require inspection; the broader automatic, entry-aware repair system is still in development.

If another program changed a file after an interrupted operation, recovery stops for inspection rather than overwriting that change. The compatibility check looks for known prerequisites and the Omarchy menu-extension interface; it cannot guarantee compatibility with future changes.

---

## Uninstall
From the cloned repository:

```bash
./uninstall.sh
```

This removes the managed menu entries after backing up the menu, along with the installed helpers and generated catalog. It keeps previously chosen file associations, backups, and the cloned repository. If the menu is damaged or contains conflicting unmanaged entries, removal stops rather than guessing what to remove. To revert an association, use the menu before uninstalling or carefully restore an appropriate `mimeapps.list` backup. Backups may contain personal application choices; review them before sharing.

When run in a terminal, uninstall offers an optional source-checkout deletion after the extension is removed. Keeping the checkout is the default. Deleting it also removes its Git history, local changes and ignored files. Installation history is retained with backups.

---

## Develop and test
```bash
/usr/bin/python3 -m unittest discover -s tests -v
```

#### Coming soon
An update is on its way! File Extensions is being developed with a more advanced TUI and a GUI, along with management tools for adding, moving, or removing entries in the Omarchy menu, including custom entries for file extensions that aren't in the MIME database. The update will also expand the repair system's ability to investigate and recover from problems.

---

## License and attribution
This project is available under the [MIT license](LICENSE). Omarchy's copyright and MIT license notice are included in [THIRD-PARTY-NOTICES](THIRD-PARTY-NOTICES).
