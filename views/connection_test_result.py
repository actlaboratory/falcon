# -*- coding: utf-8 -*-
# Falcon connection test result view
# Note: All comments except these top lines will be written in Japanese.

"""FTP・FTPS・SFTP の接続テストの結果を表示するウィンドウ"""

import viewkit
import wx

import connection_test


class ConnectionTestResultWindow(viewkit.SubWindow):
    """
    接続テストの結果を表示するウィンドウ。parameters は connection_test.TestReport。
    まとめを先頭に、失敗したテストの内容とすべてのテストの結果を、読み取り専用の複数行のテキストに並べる
    （スクリーンリーダーで1行ずつ読め、全体を選択してコピーもできるように）。
    """

    def __init__(self, parent, ctx, title, parameters):
        super().__init__(parent, ctx, title, parameters)
        creator = self.creator.makeChild(wx.VERTICAL, 10, style=wx.ALL, margin=20)
        creator.staticText(connection_test.format_summary(parameters))
        self.details, dummy = creator.inputbox(
            _("詳細"), default_value=connection_test.format_details(parameters), x=750,
            style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_DONTWRAP | wx.BORDER_RAISED)
        self.details.SetMinSize((750, 400))
        footer = self.creator.makeChild(style=wx.ALIGN_RIGHT | wx.ALL, margin=20)
        close_button = footer.closebutton(_("閉じる"))
        close_button.SetDefault()
        self.details.SetFocus()

    def result(self):
        return None
