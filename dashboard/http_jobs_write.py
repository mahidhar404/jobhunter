"""Compatibility shim — job mutations live in http_jobs.py."""

from __future__ import annotations

from http_jobs import (
    JOB_ACTION_POST,
    try_handle_delete,
    try_handle_resume_upload,
    try_handle_write_get as try_handle_get,
    try_handle_write_post as try_handle_post,
)

__all__ = [
    "JOB_ACTION_POST",
    "try_handle_delete",
    "try_handle_get",
    "try_handle_post",
    "try_handle_resume_upload",
]
