# -*- coding: utf-8 -*-
# Falcon remote connection test runner
# Note: All comments except these top lines will be written in Japanese.

"""
FTP・FTPS・SFTP の接続テスト（test_remote_*.py）を実行し、結果を JSON で標準出力に書きます。
falcon の「接続テストの実行」（connection_test.py）から、別のプロセスとして実行されます。
テストは remote_storage の状態（資格情報・接続の使い回しなど）を差し替えるため、falcon の中では実行しません。

出力の最後の RESULT_MARKER で始まる1行が結果（ASCII だけの JSON）:
    {"seconds": 全体の秒数, "tests": [{"id": テストの名前, "status": 結果, "detail": 失敗の内容, "seconds": 秒数}, ...]}
status は STATUSES のどれか。
"""

import json
import os
import sys
import time
import unittest

RESULT_MARKER = "FALCON_TEST_RESULT:"
PATTERN = "test_remote_*.py"

STATUS_SUCCESS = "success"
STATUS_FAILURE = "failure"
STATUS_ERROR = "error"
STATUS_SKIPPED = "skipped"
STATUSES = (STATUS_SUCCESS, STATUS_FAILURE, STATUS_ERROR, STATUS_SKIPPED)
# 同じテストに結果が2回届いたとき（後片付けでの失敗など）に、どちらを残すか。大きいほうを残す
_SEVERITY = {STATUS_SKIPPED: 0, STATUS_SUCCESS: 1, STATUS_FAILURE: 2, STATUS_ERROR: 3}


class RecordingResult(unittest.TestResult):
    """テストごとの結果と所要時間を記録する"""

    def __init__(self):
        super().__init__()
        self.records = []
        self._start = time.monotonic()

    def startTest(self, test):
        super().startTest(test)
        self._start = time.monotonic()

    def _record(self, test, status, detail=""):
        record = {"id": test.id(), "status": status, "detail": detail, "seconds": round(time.monotonic() - self._start, 3)}
        if self.records and self.records[-1]["id"] == record["id"]:
            # 後片付け（addCleanup）での失敗は、成功の後に届く
            if _SEVERITY[status] >= _SEVERITY[self.records[-1]["status"]]:
                self.records[-1] = record
            return
        self.records.append(record)

    def addSuccess(self, test):
        super().addSuccess(test)
        self._record(test, STATUS_SUCCESS)

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self._record(test, STATUS_FAILURE, self._exc_info_to_string(err, test))

    def addError(self, test, err):
        super().addError(test, err)
        self._record(test, STATUS_ERROR, self._exc_info_to_string(err, test))

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self._record(test, STATUS_SKIPPED, reason)

    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err)
        self._record(test, STATUS_SUCCESS)

    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test)
        self._record(test, STATUS_FAILURE, "unexpected success")


def run_tests():
    """接続テストを実行し、結果の dict を返す"""
    tests_dir = os.path.dirname(os.path.abspath(__file__))
    if tests_dir not in sys.path:
        sys.path.insert(0, tests_dir)
    start = time.monotonic()
    suite = unittest.defaultTestLoader.discover(tests_dir, pattern=PATTERN, top_level_dir=tests_dir)
    result = RecordingResult()
    suite.run(result)
    return {"seconds": round(time.monotonic() - start, 3), "tests": result.records}


def main():
    output = run_tests()
    # 文字コードに左右されないよう、ASCII だけの JSON にする
    sys.stdout.write("\n" + RESULT_MARKER + json.dumps(output, ensure_ascii=True) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
