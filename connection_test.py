# -*- coding: utf-8 -*-
# Falcon connection test
# Note: All comments except these top lines will be written in Japanese.

"""
FTP・FTPS・SFTP の接続テスト（tests/test_remote_*.py）を、falcon から実行する処理です（ヘルプメニュー）。
開発時（exe でないとき）だけ使えます。テスト用のパッケージ（requirements-test.txt）と tests フォルダは exe に含めないためです。

テストは tests/remote_test_runner.py を別のプロセスで実行します。
テストは remote_storage の状態（資格情報・接続の使い回し・証明書など）を差し替えるので、
falcon の中で実行すると、表示中のサーバーの一覧や実行中の転送に影響するためです。中止したときはプロセスを終わらせます。
"""

import importlib.util
import json
import logging
import os
import subprocess
import sys
import time

import background_wait
import globalVars

log = logging.getLogger("falcon.connection_test")

_ROOT = os.path.dirname(os.path.abspath(__file__))
RUNNER_PATH = os.path.join(_ROOT, "tests", "remote_test_runner.py")
# tests/remote_test_runner.py と同じ値
RESULT_MARKER = "FALCON_TEST_RESULT:"
STATUS_SUCCESS = "success"
STATUS_FAILURE = "failure"
STATUS_ERROR = "error"
STATUS_SKIPPED = "skipped"
# テストに必要なパッケージ。pyOpenSSL がない場合は FTPS のテストだけを飛ばすので、ここには含めない
REQUIRED_PACKAGES = ("pyftpdlib",)
# テスト全体を待つ上限（秒）
_TIMEOUT = 600
# 中止されたかを調べる間隔（秒）
_POLL_INTERVAL = 0.2


class RunError(Exception):
    """テストを実行できなかった。メッセージは利用者に見せる文章、output はテストのプロセスの出力"""

    def __init__(self, message, output=""):
        super().__init__(message)
        self.output = output


class TestRecord:
    """1つのテストの結果"""

    def __init__(self, test_id, status, detail="", seconds=0.0):
        # 「test_remote_ftp.TestFtpOperations.test_download」の形の名前
        self.test_id = test_id
        self.status = status
        # 失敗・エラーではトレースバック、スキップでは理由
        self.detail = detail
        self.seconds = seconds


class TestReport:
    """接続テスト全体の結果"""

    def __init__(self, records, seconds):
        self.records = records
        self.seconds = seconds

    def count(self, *statuses):
        return sum(1 for record in self.records if record.status in statuses)

    def get_failed(self):
        """失敗・エラーになったテスト"""
        return [record for record in self.records if record.status in (STATUS_FAILURE, STATUS_ERROR)]

    def is_success(self):
        return bool(self.records) and not self.get_failed()


def is_available():
    """falcon から接続テストを実行できるか（開発時で、tests フォルダがあるか）"""
    return not globalVars.app.is_frozen() and os.path.isfile(RUNNER_PATH)


def get_missing_packages():
    """インストールされていない、テストに必要なパッケージの名前"""
    return [name for name in REQUIRED_PACKAGES if importlib.util.find_spec(name) is None]


def run(task):
    """
    (別スレッド)テストのプロセスを実行し、終わるまで待って TestReport を返す。background_wait.run から呼ぶ。
    中止された場合はプロセスを終わらせて background_wait.Canceled を投げる。
    """
    log.info("start the connection test: %s" % RUNNER_PATH)
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.Popen(
        [sys.executable, "-X", "utf8", RUNNER_PATH], cwd=_ROOT, env=env,
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    deadline = time.monotonic() + _TIMEOUT
    while True:
        try:
            # 出力が多くても止まらないよう、communicate で読みながら待つ（TimeoutExpired の後に続けて呼んでよい）
            stdout, stderr = proc.communicate(timeout=_POLL_INTERVAL)
            break
        except subprocess.TimeoutExpired:
            pass
        try:
            task.check_canceled()
        except background_wait.Canceled:
            log.info("the connection test is canceled")
            _kill(proc)
            raise
        if time.monotonic() > deadline:
            log.warning("the connection test timed out (%d seconds)" % _TIMEOUT)
            _kill(proc)
            raise RunError(_("接続テストが %(seconds)d 秒以内に終わらなかったため、中止しました。") % {"seconds": _TIMEOUT})
    stdout = stdout.decode("utf-8", "replace")
    stderr = stderr.decode("utf-8", "replace")
    report = parse_output(stdout)
    if report is None:
        log.error("cannot read the result of the connection test (exit code %s): %s" % (proc.returncode, stderr[-2000:]))
        raise RunError(_("接続テストの結果を取得できませんでした。"), (stdout + "\n" + stderr).strip())
    log.info("the connection test finished: %d tests, %d failures, %d errors, %d skipped (%.1fs)" % (
        len(report.records), report.count(STATUS_FAILURE), report.count(STATUS_ERROR), report.count(STATUS_SKIPPED),
        report.seconds))
    for record in report.get_failed():
        log.warning("connection test %s: %s" % (record.status, record.test_id))
    return report


def _kill(proc):
    try:
        proc.kill()
        proc.communicate(timeout=10)
    except (OSError, subprocess.TimeoutExpired) as err:
        log.warning("Cannot stop the test process: %s" % err)


def parse_output(stdout):
    """テストのプロセスの出力から TestReport を作る。結果の行がなければ None"""
    for line in reversed(stdout.splitlines()):
        if not line.startswith(RESULT_MARKER):
            continue
        try:
            data = json.loads(line[len(RESULT_MARKER):])
            records = [TestRecord(item["id"], item["status"], item.get("detail", ""), item.get("seconds", 0.0))
                       for item in data["tests"]]
            return TestReport(records, data.get("seconds", 0.0))
        except (ValueError, KeyError, TypeError) as err:
            log.error("Cannot parse the result of the connection test: %s" % err)
            return None
    return None


def get_status_name(status):
    return {
        STATUS_SUCCESS: _("成功"),
        STATUS_FAILURE: _("失敗"),
        STATUS_ERROR: _("エラー"),
        STATUS_SKIPPED: _("スキップ"),
    }.get(status, status)


def format_summary(report):
    """結果のまとめを1行の文章にする"""
    if not report.records:
        return _("実行できるテストがありませんでした。")
    if report.is_success():
        head = _("すべてのテストに成功しました。")
    else:
        head = _("失敗したテストがあります。")
    return head + _("%(total)d件中、成功 %(success)d件、失敗 %(failed)d件、スキップ %(skipped)d件（%(seconds).1f秒）") % {
        "total": len(report.records), "success": report.count(STATUS_SUCCESS),
        "failed": report.count(STATUS_FAILURE, STATUS_ERROR), "skipped": report.count(STATUS_SKIPPED),
        "seconds": report.seconds}


def format_details(report):
    """結果の詳細を、画面に表示する複数行の文章にする。失敗したテストを先に、内容とともに並べる"""
    lines = [format_summary(report), ""]
    failed = report.get_failed()
    if failed:
        lines.append(_("■ 失敗したテスト"))
        for record in failed:
            lines.append("[%s] %s" % (get_status_name(record.status), record.test_id))
            # トレースバックはテストのプロセスが出したものなので、翻訳しない
            lines.extend("    " + line for line in record.detail.rstrip().splitlines())
            lines.append("")
    lines.append(_("■ すべてのテスト"))
    for record in report.records:
        line = "[%s] %s" % (get_status_name(record.status), record.test_id)
        if record.status == STATUS_SKIPPED and record.detail:
            line += ": " + record.detail
        else:
            line += _("（%(seconds).2f秒）") % {"seconds": record.seconds}
        lines.append(line)
    return "\n".join(lines)
