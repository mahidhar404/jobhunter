"""Fill worker dispatch decision — no real PII, dummy profile only."""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def _load_server():
    spec = importlib.util.spec_from_file_location("jh_fill_worker_srv", HERE / "server.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["jh_fill_worker_srv"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_fill_worker_not_configured_by_default():
    srv = _load_server()
    with mock.patch.dict(os.environ, {}, clear=False):
        os.environ.pop("JOBHUNTER_FILL_WORKER_URL", None)
        os.environ.pop("JOBHUNTER_FILL_WORKER_TOKEN", None)
        assert srv._fill_worker_configured() is False


def test_fill_worker_configured_when_url_and_token_set():
    srv = _load_server()
    with mock.patch.dict(
        os.environ,
        {
            "JOBHUNTER_FILL_WORKER_URL": "http://192.168.1.50:8791",
            "JOBHUNTER_FILL_WORKER_TOKEN": "test-shared-secret",
        },
        clear=False,
    ):
        assert srv._fill_worker_configured() is True
        assert srv._fill_worker_url() == "http://192.168.1.50:8791"


def test_fill_worker_requires_both_url_and_token():
    srv = _load_server()
    with mock.patch.dict(
        os.environ,
        {"JOBHUNTER_FILL_WORKER_URL": "http://127.0.0.1:8791"},
        clear=False,
    ):
        os.environ.pop("JOBHUNTER_FILL_WORKER_TOKEN", None)
        assert srv._fill_worker_configured() is False


if __name__ == "__main__":
    test_fill_worker_not_configured_by_default()
    test_fill_worker_configured_when_url_and_token_set()
    test_fill_worker_requires_both_url_and_token()
    print("ok")
