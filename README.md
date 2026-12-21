# Tekken 8 Mod Patcher

Checks whether a Tekken 8 mod will crash the current build of the game, repairs it if it
will, and installs mods from archives. It works with costumes and other asset mods for any
character.

## Use

Run `Tekken8ModPatcher.exe`. The game folder is found through Steam.

- **Check** runs when the app opens. Select a mod to see what was found.
- **Repair** fixes every problem marked "Repair can fix this", in the selected mods or, with
  nothing selected, in all of them.
- **Install archive…** opens `.zip`, `.rar`, `.7z`, `.utoc` and `.pak` files (`.rar` and `.7z`
  need [7-Zip](https://www.7-zip.org)). It shows what the download contains and which
  characters it changes, and you choose what to install. For a costume you can also choose
  which of the character's four costume slots it goes in.
- **Change slot…** moves an installed costume to another slot.
- **Choose picture…** sets the preview picture of a mod.
- **Remove** moves a mod out of the game. **Undo** reverses the last change, as many times as
  you like.

Close the game before you change mods. Nothing is deleted: removed files and the history are
kept in `.tekken8-mod-patcher` in your user folder.

| Result | Meaning |
| --- | --- |
| Crash risk | The mod conflicts with this build, is damaged, or is for another game |
| May not work | It should not crash, but may not appear or may lack parts |
| See notes | Something worth knowing, such as another mod replacing part of this one |
| No problem found | Every check passed |

"No problem found" is not a guarantee. The app cannot check values inside an asset, such as
bones or material settings, or the contents of `.pak`-only mods.

## Command line

```
t8patcher check                      check installed mods
t8patcher check "New costume.zip"    check a download without installing it
t8patcher fix [name ...]             repair all, or the ones named
t8patcher install mod.zip [--only TEXT] [--slot 1-4]
t8patcher slot name 1-4              move an installed costume to another slot
t8patcher remove name
t8patcher undo
```

`check` exits with 1 if it finds a crash risk. Add `--game FOLDER` before the command if the
game is not found.

## Why older mods crash

Unreal loads containers in an order set by the number in the file name. Most mods end in `_P`.
The game's own patches end in `_0_P`, and Unreal gives both the same order.

When a patch updates an asset that a mod also replaces, the game can take the asset's record
from its patch and the data from the mod. The record says how many imports and exports to read.
If the older mod has fewer, the game reads past the end of its data and crashes.

The repair renames the mod's files to a higher number, such as `Costume_1000_P`, so its own
record and data are used together. The contents do not change. Mods that already load after it
still do.

## Costume slots and pictures

Moving a costume makes a private copy of its parts and points the new slot at them. The slot it
was made for goes back to the game's own costume. A moved costume is shown before another mod
made for the same slot, and the app says so when that happens. A mod that covers several costumes
stays as made. Special costumes outside the four slots can be moved into a slot, but not the other
way round.

The preview is a picture that came with the download or one you chose. If there is none, the app
shows the game's own picture of the costume the mod replaces, and says so. It does not render
the mod itself.

## Oodle library

The game's own files are Oodle-compressed, so costume slots, the game's pictures and the checks
inside compressed mods need an `oo2core_8_win64.dll` that you already have, next to the app. It is
not included here because it is proprietary. The other checks, repairs and installs work without it.

## Build

Python 3.11 or later on Windows. The app needs [Pillow](https://pypi.org/project/pillow/).

```
pip install pillow
python -m t8patcher                              run from source
python -m unittest discover -s tests -t .        run the tests
pip install pyinstaller
pyinstaller --onefile --windowed --name Tekken8ModPatcher app.py
```

GitHub Actions runs the tests and builds both programs on every push.

This is an unofficial tool, not affiliated with Bandai Namco.
