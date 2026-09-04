"""Compatibility shim — jobs GET detail lives in http_jobs.py."""

from __future__ import annotations

from http_jobs import try_handle_detail_get as try_handle_get

__all__ = ["try_handle_get"]
