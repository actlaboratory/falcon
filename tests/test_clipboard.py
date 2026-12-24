# -*- coding: utf-8 -*-
# Falcon clipboard tests
# Note: All comments except these top lines will be written in Japanese.

"""
クリップボードに入れる Shell IDList Array のテストです。実際のクリップボードには触りません。
実行: python -m unittest discover -s tests -p "test_*.py"
"""

import os
import struct
import sys
import tempfile
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
# clipboardHelper が falconHelper.dll を読み込めるようにする（falcon.py と同じ。カレントディレクトリは自動では探されない）
os.add_dll_directory(_ROOT)

from win32com.shell import shell  # noqa: E402

import clipboard  # noqa: E402


def _read_paths(data):
    """Shell IDList Array のデータを読み、各項目のパスの一覧を返す"""
    count = struct.unpack_from("<I", data)[0]
    offsets = struct.unpack_from("<%dI" % (count + 1), data, 4)
    ends = offsets[1:] + (len(data),)
    blocks = [data[start:end] for start, end in zip(offsets, ends)]
    assert blocks[0] == b"\0\0"
    return [os.fsdecode(shell.SHGetPathFromIDListW(shell.StringAsPIDL(block))) for block in blocks[1:]]


class ShellIdListTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        # 短い名前（8.3形式）のままだと、シェルが返すパスと一致しない
        self.root = os.path.realpath(directory.name)
        self.folder = os.path.join(self.root, "フォルダ")
        os.mkdir(self.folder)
        self.files = [os.path.join(self.root, "a b.txt"), os.path.join(self.folder, "日本語.txt")]
        for path in self.files:
            open(path, "w").close()

    def test_items_in_different_folders(self):
        """親フォルダの違うファイルとフォルダを、順番どおりに入れられる"""
        paths = [self.files[0], self.folder, self.files[1]]
        self.assertEqual(_read_paths(clipboard.make_shell_id_list(paths)), paths)

    def test_drive_root(self):
        """ドライブのルートと、その直下の項目を入れられる"""
        drive = os.path.splitdrive(os.environ["SystemRoot"])[0] + "\\"
        paths = [drive, os.path.realpath(os.environ["SystemRoot"])]
        result = _read_paths(clipboard.make_shell_id_list(paths))
        self.assertEqual([p.lower() for p in result], [p.lower() for p in paths])

    def test_unsupported_item(self):
        """シェルで扱えない項目があれば、一部だけを入れずに None を返す"""
        self.assertIsNone(clipboard.make_shell_id_list([self.files[0], self.files[0] + ":stream"]))
        self.assertIsNone(clipboard.make_shell_id_list([os.path.join(self.root, "missing.txt")]))
        self.assertIsNone(clipboard.make_shell_id_list([]))


if __name__ == "__main__":
    unittest.main()
