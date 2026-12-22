"""Command line. Run without arguments to open the window."""
import argparse
import sys
import tempfile
from pathlib import Path

from . import menu, slots
from .check import CRASH, LABELS, character, check, open_mods
from .game import Game, find_game
from .iostore import ContainerError, has_oodle, load_oodle
from .manage import Manager, ManageError, unpack
from .pictures import nearby


def app_folder():
    return Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent


def oodle_folders():
    return [app_folder(), app_folder().parent, Path.cwd()]


def show(report):
    who = "; ".join(report.places) or ", ".join(report.characters)
    who = f"  [{who}]" if who else ""
    print(f"{LABELS[report.level]:17} {report.path.name}{who}")
    for f in report.findings:
        print(f"    - {f.text}{' (can be fixed)' if f.fixable else ''}")


def find_installed(game, name):
    found = [p for p in game.installed() if name.lower() in p.stem.lower()]
    if len(found) != 1:
        raise ManageError(f"{len(found)} installed mods match {name!r}; be more specific"
                          if found else f"No installed mod matches {name!r}")
    return found[0]


def slot_for(game, path, number):
    """The slot name behind a costume number, for the character this mod changes."""
    if not has_oodle():
        raise ManageError("costume slots need the Oodle library: put oo2core_8_win64.dll next to the app")
    found = check(game, path).slots
    if len(found) != 1:
        raise ManageError(f"{path.name} is not tied to one costume slot")
    return slots.slots(game, found[0][0])[number - 1]


def find_character(game, name):
    """The code of a character given by name or code."""
    names = {character(c): c for c in menu.characters(game)}
    found = [c for n, c in names.items() if name.lower() in (n.lower(), c)]
    if not found:
        raise ManageError(f"No character is called {name!r}. Choose from: {', '.join(sorted(names))}")
    return found[0]


def main(argv=None):
    ap = argparse.ArgumentParser(prog="t8patcher", description="Check, repair and install Tekken 8 mods")
    ap.add_argument("--game", type=Path, help="Tekken 8 folder (found through Steam by default)")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("check", help="check installed mods, or the files given")
    p.add_argument("files", nargs="*", type=Path)
    p = sub.add_parser("fix", help="repair installed mods; all that need it if none are named")
    p.add_argument("names", nargs="*")
    p = sub.add_parser("install", help="install from an archive, folder or .utoc")
    p.add_argument("source", type=Path)
    p.add_argument("--only", action="append", metavar="TEXT",
                   help="install only containers whose name has this text (repeatable)")
    p.add_argument("--slot", type=int, choices=(1, 2, 3, 4), help="costume slot to install to")
    p = sub.add_parser("slot", help="move an installed costume to another slot")
    p.add_argument("name")
    p.add_argument("slot", type=int, choices=(1, 2, 3, 4))
    p = sub.add_parser("screen", help="choose the character on the continue screen")
    p.add_argument("character", help="a name; Roger is the game's own")
    p.add_argument("--saved", type=int, choices=menu.SAVED, metavar="1-10",
                   help="which of that character's saved costumes to wear")
    p = sub.add_parser("remove", help="move an installed mod out of the game")
    p.add_argument("name")
    sub.add_parser("undo", help="reverse the last change")
    sub.add_parser("clear", help="back up and remove every mod, and put the game's own start screen back")
    p = sub.add_parser("videos", help="skip the opening videos, or play them again")
    p.add_argument("choice", choices=("skip", "play", "status"))
    args = ap.parse_args(argv)

    if not args.cmd:
        from .gui import run
        load_oodle(oodle_folders())
        return run(args.game)
    for stream in (sys.stdout, sys.stderr):
        if stream:
            stream.reconfigure(errors="replace")
    load_oodle(oodle_folders())
    try:
        return command(args)
    except (ManageError, ContainerError, OSError, RuntimeError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2


def command(args):
    folder = args.game or find_game()
    if not folder:
        raise ManageError("Tekken 8 was not found; pass its folder with --game")
    game = Game(folder)
    manager = Manager(game)

    if args.cmd == "check":
        worst = 0
        with tempfile.TemporaryDirectory() as tmp:
            paths = [q for i, f in enumerate(args.files) for q in unpack(f, Path(tmp) / str(i))] \
                if args.files else game.installed()
            others = {} if args.files else open_mods(paths)
            for path in paths:
                report = check(game, path, others)
                show(report)
                worst = max(worst, report.level)
        for s in game.skipped:
            print(f"Skipped game file {s}", file=sys.stderr)
        return int(worst == CRASH)

    if args.cmd == "fix":
        paths = [find_installed(game, n) for n in args.names] or game.installed()
        others = open_mods(game.installed())
        paths = [p for p in paths if check(game, p, others).fixable]
        moved = manager.repair(paths) if paths else {}
        for path, new in moved.items():
            print(f"{path.name} -> {new.name}")
            show(check(game, new, open_mods(game.installed())))
        print(f"{len(moved)} moved")
    elif args.cmd == "install":
        with tempfile.TemporaryDirectory() as tmp:
            found = unpack(args.source, tmp)
            if args.only:
                found = [p for p in found if any(t.lower() in p.stem.lower() for t in args.only)]
            elif len(found) > 1:
                others = open_mods([*game.installed(), *found])
                order = manager.preview(found)
                for p in found:
                    show(check(game, p, others))
                    for line in order.get(p, ()):
                        print(f"    * {line}")
                raise ManageError(f"{len(found)} containers found. Choose with --only TEXT, "
                                  "or --only \"\" for all")
            if not found:
                raise ManageError("Nothing matches --only")
            targets = {p: slot_for(game, p, args.slot) for p in found} if args.slot else None
            for path in manager.install(found, targets, {p: nearby(p, args.source, tmp) for p in found}):
                show(check(game, path, open_mods(game.installed())))
    elif args.cmd == "slot":
        path = find_installed(game, args.name)
        others, target = manager.companions(path), slot_for(game, path, args.slot)
        there = manager.occupants(path, target)
        new = manager.change_slot(path, target)
        if others:
            print("Moved with it: " + ", ".join(p.name for p in others))
        if there:
            print("Shown instead of: " + ", ".join(p.name for p in there))
        show(check(game, new, open_mods(game.installed())))
    elif args.cmd == "screen":
        if not has_oodle():
            raise ManageError("the continue screen needs the Oodle library: "
                              "put oo2core_8_win64.dll next to the app")
        new = manager.set_screen(menu.Choice(find_character(game, args.character), args.saved))
        if new:
            show(check(game, new, open_mods(game.installed())))
        else:
            print("The game's own continue screen is back.")
    elif args.cmd == "remove":
        path = find_installed(game, args.name)
        manager.remove(path)
        print(f"Removed {path.name}. Use undo to bring it back.")
    elif args.cmd == "clear":
        for line in cleared(manager.clear()):
            print(line)
    elif args.cmd == "undo":
        print(manager.undo())
    elif args.cmd == "videos":
        if args.choice == "skip":
            manager.skip_videos(True)
        elif args.choice == "play":
            manager.skip_videos(False)
        print("The opening videos are skipped." if manager.skipping_videos()
              else "The opening videos play.")
    return 0


def cleared(done):
    """What Manager.clear() did, in words."""
    lines = [f"Backed up and removed {done['mods']} mod{'s' * (done['mods'] != 1)}."]
    if done["picture"]:
        lines.append("The game's own start screen picture is back.")
    if done["addons"]:
        lines.append("Wallpaper Studio's Tekken 8 add-on is switched off.")
    if done["launch"]:
        lines.append("The Steam launch option that changed the start screen is cleared.")
    if done["launch_left"]:
        lines.append("Steam is open, so its launch option is left as it is. A launch now keeps the "
                     "game's picture, but to remove the option, clear the TEKKEN 8 launch options in Steam.")
    lines.append(f"Backup: {done['backup']}. Use undo to put it all back.")
    return lines


if __name__ == "__main__":
    sys.exit(main())
