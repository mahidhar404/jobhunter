"""Compatibility shim — profile HTTP lives in http_settings.py."""

from __future__ import annotations

from http_settings import try_handle_profile_get as try_handle_get
from http_settings import try_handle_profile_post as try_handle_post

__all__ = ["try_handle_get", "try_handle_post"]
