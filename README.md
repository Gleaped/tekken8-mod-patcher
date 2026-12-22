# Tekken 8 Mod Patcher

Checks whether a Tekken 8 mod will crash the current build of the game, repairs it if it
will, and installs mods from archives. It works with costumes and other asset mods for any
character.

## Use

Run `Tekken8ModPatcher.exe`. The game folder is found through Steam.

- **Check** runs when the app opens, and again with **Check again** or F5. Select a mod to see
  what was found. Type in the filter field (Ctrl+F) to narrow the list by mod or character,
  and click a column heading to sort by it.
- **Repair** fixes every problem marked "Repair can fix this", in the selected mods or, with
  nothing selected, in all of them.
- **Install mod…** (Ctrl+O) opens `.zip`, `.rar`, `.7z`, `.utoc` and `.pak` files (`.rar` and
  `.7z` need [7-Zip](https://www.7-zip.org)), and **From folder…** a folder of mod files. It
  shows what the download contains and which characters it changes, and you choose what to
  install. For a costume you can also choose which of the character's four costume slots it
  goes in.
- **Change slot…** moves an installed costume to another slot.
- **Picture…** sets the preview picture of a mod.
- **Remove** (Delete) moves a mod out of the game after asking. **Undo** (Ctrl+Z) reverses the
  last change, as many times as you like.
- **Remove all…** backs up every mod in `~mods` and `LogicMods` and takes it out of the game, and
  puts the game's own start screen picture back. One Undo returns all of it.
- Under **Game**, **Continue screen** shows who is on the screen before the main menu, and
  **Change…** chooses the character and what they wear there. The **Skip opening videos**
  switch makes the game start on the continue screen; switch it off to get the videos back.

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
t8patcher screen Anna [--saved 1-10]  put a character on the continue screen
t8patcher screen Roger               bring the game's own back
t8patcher videos skip                start the game on the continue screen
t8patcher videos play                play the opening videos again
t8patcher remove name
t8patcher clear                      back up and remove every mod, restore the start screen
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

## Mods for several characters

A mod such as a shirt or a body texture can change many characters at once. The app names every
character a mod changes, from its folders and file names and from the game's own record of which
characters use each shared part. The install window shows that list before anything is installed.

When two mods change the same asset, the one with the higher load order wins. Repair and install
set the order so that a mod for fewer characters loads after a pack for many, so a costume made
for one character still shows over a pack that covers everyone. Mods that already load in that
order keep their numbers.

A mod that works today but shares parts with the game at the same order as a game patch gets a
note. Its repair gives it a number of 1000 or more, which no game patch uses, so a later update
cannot put it in a tie.

## Costume slots and pictures

Moving a costume makes a private copy of its parts and points the new slot at them. The slot it
was made for goes back to the game's own costume. A moved costume is shown before another mod
made for the same slot, and the app says so when that happens. Mods that change parts of the same
costume, such as a colour fix made for a base mod, move together as one copy, with the later mod's
parts on top, so the costume looks the same in its new slot. A mod that covers several costumes
stays as made. Special costumes outside the four slots can be moved into a slot, but not the other
way round.

The preview is a picture that came with the download or one you chose. If there is none, the app
shows the game's own picture of the costume the mod replaces, and says so. It does not render
the mod itself.

## Continue screen

The game asks for its newest character, Roger, by number on this screen, and has no setting for it.
The app reads that menu script from your copy of the game and writes a small mod in which it asks
for the character you chose, with that character's own menu pose. Any of the game's characters can
be chosen. Choosing another one replaces the earlier choice, and Roger takes the mod out.

The only costumes the menu can ask for by number are the ones you saved in the game's customization
menu, 1 to 10. "The game's choice of costume" leaves it to the game. To show one of the four standard
costumes, or a costume mod in one of those slots, save it in the game's customization menu and choose
its number. If that number is empty, the game should fall back to the first costume.

After a game update, choose the character again so that the mod is made from the new menu. If the menu
itself has changed, the app says so and writes nothing.

## Opening videos

The game plays a logo video and an opening movie each time it starts, and waits for them before the
continue screen. The app sets the two videos aside and puts in their place copies cut down to their
first picture, which is gone in a thirtieth of a second. The picture size and format stay the same, so
the game plays them as normal videos that end at once. The originals are kept, and switching
**Skip opening videos** off, or Undo, puts them back.

A game update or a Steam file check restores the original videos. Switch it on again afterwards.

## Remove all and the start screen

The game shows `Polaris/Content/Splash/Splash.bmp` while it starts. Wallpaper Studio's Tekken 8
add-on replaces that picture after every sync, and at every launch through a Steam launch option.
**Remove all** sets the shown picture aside and copies back the original the add-on kept in its
`backups` folder. It also switches the add-on off, empties its picture list, sets aside the picture
it prepared for the next launch and, if Steam is closed, clears the TEKKEN 8 launch option. When Steam
is open the launch option stays, because Steam rewrites its settings when it closes; clear it in
Steam's game properties. Everything is kept in a dated folder under `.tekken8-mod-patcher/backups`,
and Undo puts it back.

The opening videos setting and tools outside the mod folders, such as OpenDojo, are left alone.

## Oodle library

The game's own files are Oodle-compressed, so costume slots, the continue screen, the game's
pictures and the checks inside compressed mods need an `oo2core_8_win64.dll` that you already
have, next to the app. It is not included here because it is proprietary. The other checks,
repairs and installs work without it.

## Build

Python 3.11 or later on Windows. The app needs [Pillow](https://pypi.org/project/pillow/).

```
pip install pillow
python -m t8patcher                              run from source
python -m unittest discover -s tests -t .        run the tests
pip install pyinstaller
pyinstaller --onefile --windowed --icon assets/icon.ico --name Tekken8ModPatcher app.py
```

GitHub Actions runs the tests and builds both programs on every push.

This is an unofficial tool, not affiliated with Bandai Namco.
