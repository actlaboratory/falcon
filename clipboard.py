# -*- coding: utf-8 -*-
# Falcon clipboard utility
# Copyright (C) 2019 Yukio Nozawa <personal@nyanchangames.com>
import logging
import os
import struct

import pythoncom
from win32com.shell import shell

import clipboardHelper

log = logging.getLogger("falcon.clipboard")

COPY = 1
MOVE = 2

# エクスプローラーが入れている、項目の ID（PIDL）の一覧の形式名（CFSTR_SHELLIDLIST）。
# Windows の「ファイルを開く」ダイアログのファイル名欄は、CF_HDROP だけでは貼り付けられず、この形式を必要とする
_SHELL_ID_LIST_FORMAT = "Shell IDList Array"


def make_shell_id_list(paths):
    """
    paths を表す Shell IDList Array（CIDA 構造体）のデータを作る。

    検索結果のように親フォルダが違う項目が混ざることがあるため、親はデスクトップとし、各項目を絶対 PIDL で入れる。
    副ストリームなど、シェルで扱えない項目が1つでもあれば None を返す（一部だけが貼り付けられるのを防ぐため）。
    """
    # 先頭は親フォルダ（デスクトップ）を表す空の PIDL
    id_lists = [b"\0\0"]
    # 絶対パスを毎回解析すると遅いので、親フォルダは使い回す
    parents = {}
    try:
        for path in paths:
            directory, name = os.path.split(path)
            if name == "":
                id_lists.append(shell.PIDLAsString(shell.SHParseDisplayName(path, 0)[0]))
                continue
            if directory not in parents:
                pidl = shell.SHParseDisplayName(directory, 0)[0]
                folder = shell.SHGetDesktopFolder().BindToObject(pidl, None, shell.IID_IShellFolder)
                parents[directory] = (pidl, folder)
            pidl, folder = parents[directory]
            id_lists.append(shell.PIDLAsString(pidl + folder.ParseDisplayName(0, None, name)[1]))
    except pythoncom.com_error as e:
        log.warning("cannot make shell id list: %s" % (e,))
        return None
    if len(id_lists) == 1:
        return None
    # CIDA: 項目数（親を除く）、親と各項目の位置、PIDL の本体の順に並べる
    offset = 4 + 4 * len(id_lists)
    offsets = []
    for id_list in id_lists:
        offsets.append(offset)
        offset += len(id_list)
    return struct.pack("<%dI" % (1 + len(offsets)), len(id_lists) - 1, *offsets) + b"".join(id_lists)


class ClipboardFile(object):
    def __init__(self):
        self.lst = None
        self.operation = COPY
        self.bytes = 0
        self._paths = []

    def SetFileList(self, lst):
        self._paths = list(lst)
        self.byte = bytearray(struct.pack('iiiii', 20, 0, 0, 0, 1))
        for elem in lst:
            a = bytearray(elem.encode('UTF-16'))
            a.append(0)
            a.append(0)
            del(a[0:2])
            self.byte += a
        # end for
        self.byte.append(0)
        self.byte.append(0)

    def SetOperation(self, op):
        self.operation = op

    def GetFileList(self):
        with clipboardHelper.Clipboard() as c:
            lst = c.get_dropped_files()
        # end
        return lst

    def GetOperation(self):
        with clipboardHelper.Clipboard() as c:
            fmt = c.register_format("Preferred DropEffect")
            buf = c.get_data(fmt)
            op = struct.unpack('i', buf)[0]
        # end with
        return op
    # end getOperation

    def SendToClipboard(self):
        # 時間がかかることがあるので、クリップボードを開く前に作っておく
        shell_id_list = make_shell_id_list(self._paths)
        with clipboardHelper.Clipboard() as c:
            c.empty()
            c.set_data(
                clipboardHelper.ClipboardFormats.drop_handle,
                bytes(
                    self.byte))
            fmt = c.register_format("Preferred DropEffect")
            c.set_data(fmt, struct.pack('i', self.operation))
            if shell_id_list is not None:
                c.set_data(c.register_format(_SHELL_ID_LIST_FORMAT), shell_id_list)
        # end with
    # end def

    def ReceiveFromClipboard(self):
        with clipboardHelper.Clipboard() as c:
            s = c.get_dropped_files()
        # end with
