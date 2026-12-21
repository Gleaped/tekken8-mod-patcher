import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from t8patcher import manage, movies
from t8patcher.manage import Manager, ManageError


def utf(rows):
    """A @UTF table where every column is a 32-bit number stored per row."""
    names = list(rows[0])
    strings = b"<NULL>\0table\0" + b"".join(n.encode() + b"\0" for n in names)
    offsets, at = {}, len(b"<NULL>\0table\0")
    for n in names:
        offsets[n], at = at, at + len(n) + 1
    columns = b"".join(bytes([0x54]) + struct.pack(">I", offsets[n]) for n in names)
    rows_at = 24 + len(columns)
    body = b"".join(struct.pack(">" + "I" * len(names), *(r[n] for n in names)) for r in rows)
    strings_at = rows_at + len(body)
    data_at = strings_at + len(strings)
    head = struct.pack(">HHIIIHHI", 1, rows_at, strings_at, data_at, 7, len(names), 4 * len(names), len(rows))
    table = head + columns + body + strings
    return b"@UTF" + struct.pack(">I", len(table)) + table


def chunk(sig, kind, payload, time=0):
    return sig + struct.pack(">IHHBBBBIIII", 24 + len(payload), 24, 0, 0, 0, 0, kind, time, 3000, 0, 0) + payload


def video(frames=100, group=13):
    def build(size):
        crid = chunk(b"CRID", 1, utf([{"filesize": size, "chno": 65535},
                                      {"filesize": size - 100, "chno": 0}]))
        header = chunk(b"@SFV", 1, utf([{"width": 64, "height": 32, "total_frames": frames}]))
        seek = chunk(b"@SFV", 3, utf([{"ofs_byte": 999, "ofs_frmid": f} for f in range(0, frames, group)]))
        end = chunk(b"@SFV", 2, b"#CONTENTS END   ===============\0")
        pictures = b"".join(chunk(b"@SFV", 0, bytes([n % 256]) * 50, n * 100) for n in range(frames))
        return crid + header + chunk(b"@SFV", 2, b"#HEADER END\0") + seek + pictures + end
    return build(len(build(100)))


class ShortenTest(unittest.TestCase):
    def test_keeps_only_the_first_picture(self):
        data = video()
        self.assertEqual(movies.describe(data), (100, (64, 32)))
        short = movies.shorten(data)
        self.assertEqual(movies.describe(short), (1, (64, 32)))
        self.assertTrue(movies.is_short(short))
        self.assertFalse(movies.is_short(data))
        self.assertEqual(movies.table(short, 0)[0]["filesize"][0], len(short))
        kinds = [(sig, kind) for _, sig, _, kind, _, _ in movies.chunks(short)]
        self.assertEqual(kinds[-1], (b"@SFV", 2))  # still ends properly
        self.assertEqual(sum(k == (b"@SFV", 0) for k in kinds), 1)

    def test_reads_files_without_loading_them_whole(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.usm"
            path.write_bytes(video(frames=200))
            self.assertEqual(movies.shorten_file(path), movies.shorten(video(frames=200)))
            self.assertEqual(movies.describe(movies.read_head(path))[0], 200)

    def test_refuses_what_it_cannot_read(self):
        with self.assertRaises(movies.MovieError):
            movies.shorten(video()[:-10])


class SkipTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "game/Polaris/Content/Paks").mkdir(parents=True)
        self.folder = root / "game" / movies.STARTUP
        self.folder.mkdir(parents=True)
        self.original = video(frames=300)
        for name in ("Logo.usm", "Opening.usm"):
            (self.folder / name).write_bytes(self.original)
        game = mock.Mock(folder=root / "game")
        self.manager = Manager(game, root / "state")
        p = mock.patch.object(manage.game_mod, "is_running", return_value=False)
        p.start()
        self.addCleanup(p.stop)

    def test_skip_then_undo(self):
        self.assertFalse(self.manager.skipping_videos())
        self.manager.skip_videos()
        self.assertTrue(self.manager.skipping_videos())
        self.assertLess((self.folder / "Logo.usm").stat().st_size, len(self.original))
        with self.assertRaises(ManageError):
            self.manager.skip_videos()
        self.manager.undo()
        self.assertEqual((self.folder / "Logo.usm").read_bytes(), self.original)
        self.assertFalse(self.manager.skipping_videos())

    def test_turn_back_on(self):
        self.manager.skip_videos()
        self.manager.skip_videos(False)
        self.assertEqual((self.folder / "Opening.usm").read_bytes(), self.original)
        self.assertFalse(self.manager.skipping_videos())
        self.manager.undo()
        self.assertTrue(self.manager.skipping_videos())
