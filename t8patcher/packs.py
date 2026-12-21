"""Work out which characters a mod applies to.

Most assets carry a character's code in their name or folder. Shared assets do not:
a shirt that several characters wear is one mesh, listed once for each character who can
wear it, and a shared skin texture is only reached through the game's links.
"""
import re

# Folders whose next part is a character's code.
_FOLDER = re.compile(r"/(?:Item_Prefab|Customize_\w+|\w+_Item|Squeeze_Bone_Asset|unique_body)/"
                     r"([a-z0-9]{3})/", re.I)
_ASSET = re.compile(r"/(?:[a-z]+_)*(?:CH|LCH|CI|IP|BI|BCI|BMI|BEI|CSRD|item)_([a-z0-9]{3})_[^/]*$", re.I)
_ITEM = re.compile(r"/IP_([a-z0-9]{3})_([^/.]+)\.uasset$", re.I)
_SHARED = re.compile(r"(?:^|[/_])(?:cmn|cf0|cm0)_([a-z]{3}_[^/.]+)", re.I)
_GROUP_FOLDER = re.compile(r"/(cf0|cm0)/", re.I)
SHARED = {"cmn", "cf0", "cm0"}


class Index:
    """The game's items and links, for looking up who uses a shared asset."""

    def __init__(self, game, known=()):
        self.names = game.names
        self.users, self.owners = {}, {}
        for pid, found in game.packages.items():
            for i in max(found, key=lambda f: f[0])[2].imports:
                self.users.setdefault(i, []).append(pid)
        for name in self.names.values():
            m = _ITEM.search(name)
            if m and m[1].lower() not in SHARED:
                self.owners.setdefault(m[2].lower(), set()).add(m[1].lower())
        self.codes = set(known).union(*self.owners.values())
        self._named, self._groups = {}, {}

    def named(self, name):
        """Codes that a package's own name gives. Empty for a shared asset nobody is listed for."""
        found = {m[1].lower() for m in (_FOLDER.search(name), _ASSET.search(name)) if m} & self.codes
        if found:
            return found
        for m in _SHARED.finditer(name):
            item = m[1].lower()
            while item.count("_") > 1:  # "btm_f_skirt_msl" is a part of the item "btm_f_skirt"
                if item in self.owners:
                    return self.owners[item]
                item = item.rsplit("_", 1)[0]
        return set()

    def used_by(self, pid):
        """Codes of every character whose assets lead to a shared package."""
        out, seen, todo = set(), {pid}, [pid]
        while todo:
            for user in self.users.get(todo.pop(), ()):
                if user not in seen:
                    seen.add(user)
                    if user not in self._named:
                        self._named[user] = self.named(self.names.get(user, ""))
                    found = self._named[user]
                    out |= found
                    if not found:
                        todo.append(user)
        return out

    def find(self, pid, name):
        """Codes of the characters that a changed package shows on."""
        out = self.named(name) or self.used_by(pid)
        m = not out and _GROUP_FOLDER.search(name)
        return self.group(m[1].lower()) if m else out

    def group(self, code):
        """The characters that wear the shared female (cf0) or male (cm0) body."""
        if code not in self._groups:
            folder = "/shared/female_body/" if code == "cf0" else "/shared/male_body/"
            found = set().union(*(self.used_by(p) for p, n in self.names.items() if folder in n))
            self._groups[code] = found - self.group("cf0") if code == "cm0" else found
        return self._groups[code]


def codes(game, container, entries, names=None):
    """Sorted codes of the characters that a mod changes."""
    names, out = names if names is not None else container.package_names(), set()
    for pid in entries:
        out |= game.index.find(pid, names.get(pid) or game.names.get(pid, ""))
    return sorted(out)
