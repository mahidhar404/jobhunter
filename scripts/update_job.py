#!/usr/bin/env python3
"""Update one job's fields without an agent turn rewriting the whole store.

Usage:
  python3 update_job.py JOB_ID [--status S] [--status-detail D] \
      [--question Q] [--clear-question] [--pending-command C] \
      [--clear-pending-command] [--resume-path P] [--date-posted D] \
      [--company C] [--title T] [--location L] [--job-description D]

Only the fields you pass get changed; everything else stays as-is.
Always sets updated_at to now. This is for status/progress updates during
a turn (including filling in company/title/location/job_description for
a manually-added job) - it does NOT touch qa_log, which is the
dashboard's own answer-flow bookkeeping, not something a turn should
write directly.

When SQLite is enabled, plain field updates patch a single row. Resume
publish still uses the locked RMW path (needs sibling file_id scan).
"""
import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from jobs_db import get_job, upsert_job, use_jobs_db  # noqa: E402
from jobs_lock import locked_jobs_for_write  # noqa: E402
from multi_opening import apply_multi_opening_flag
from resume_publish import publish_resume_to_by_company
from text_normalize import stamp_company_key

ROOT = Path(__file__).resolve().parent.parent


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _collect_fields(args: argparse.Namespace) -> dict:
    fields: dict = {}
    if args.status is not None:
        fields["status"] = args.status
    if args.status_detail is not None:
        fields["status_detail"] = args.status_detail
    if args.question is not None:
        fields["question"] = args.question
    if args.clear_question:
        fields["question"] = None
    if args.pending_command is not None:
        fields["pending_command"] = args.pending_command
    if args.clear_pending_command:
        fields["pending_command"] = None
    if args.date_posted is not None:
        fields["date_posted"] = args.date_posted
    if args.company is not None:
        fields["company"] = args.company
    if args.title is not None:
        fields["title"] = args.title
    if args.location is not None:
        fields["location"] = args.location
    if args.job_description is not None:
        fields["job_description"] = args.job_description
    return fields


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("job_id")
    parser.add_argument("--status", default=None)
    parser.add_argument("--status-detail", default=None)
    parser.add_argument("--question", default=None)
    parser.add_argument("--clear-question", action="store_true")
    parser.add_argument("--pending-command", default=None)
    parser.add_argument("--clear-pending-command", action="store_true")
    parser.add_argument("--resume-path", default=None)
    parser.add_argument("--date-posted", default=None)
    parser.add_argument("--company", default=None)
    parser.add_argument("--title", default=None)
    parser.add_argument("--location", default=None)
    parser.add_argument("--job-description", default=None)
    args = parser.parse_args()

    # Fast path: single-row SQLite upsert (no resume publish side effects).
    if use_jobs_db() and args.resume_path is None:
        fields = _collect_fields(args)
        job = get_job(args.job_id)
        if job is None:
            print(f"no job found with id {args.job_id!r}", file=sys.stderr)
            sys.exit(1)
        job.update(fields)
        if args.company is not None:
            stamp_company_key(job)
        if (
            args.title is not None
            or args.job_description is not None
            or "multi_opening" not in job
        ):
            apply_multi_opening_flag(job)
        job["updated_at"] = now_iso()
        upsert_job(job)
        print(f"updated {args.job_id}: status={job.get('status')!r}")
        return

    with locked_jobs_for_write() as data:
        job = next((j for j in data["jobs"] if j["id"] == args.job_id), None)
        if job is None:
            print(f"no job found with id {args.job_id!r}", file=sys.stderr)
            sys.exit(1)

        if args.status is not None:
            job["status"] = args.status
        if args.status_detail is not None:
            job["status_detail"] = args.status_detail
        if args.question is not None:
            job["question"] = args.question
        if args.clear_question:
            job["question"] = None
        if args.pending_command is not None:
            job["pending_command"] = args.pending_command
        if args.clear_pending_command:
            job["pending_command"] = None
        if args.resume_path is not None:
            job["resume_path"] = args.resume_path
            pdf = Path(args.resume_path)
            if not pdf.is_absolute():
                pdf = ROOT / pdf
            if pdf.is_file() and pdf.suffix.lower() == ".pdf":
                existing_ids = {j["file_id"] for j in data["jobs"] if j.get("file_id")}
                try:
                    publish_resume_to_by_company(
                        job,
                        pdf,
                        existing_file_ids=existing_ids,
                        root=ROOT,
                    )
                except Exception as e:
                    print(f"warn: by_company publish failed: {e}", file=sys.stderr)
                try:
                    # Mac Desktop: Company (Title YYYY-MM-DD).pdf via SSH
                    # (separate from resumes/by_company Company_resume_#####).
                    from sync_resumes_to_mac_desktop import enqueue_background

                    enqueue_background(args.job_id)
                except Exception as e:
                    print(f"warn: mac desktop resume sync enqueue failed: {e}", file=sys.stderr)
        if args.date_posted is not None:
            job["date_posted"] = args.date_posted
        if args.company is not None:
            job["company"] = args.company
            stamp_company_key(job)
        if args.title is not None:
            job["title"] = args.title
        if args.location is not None:
            job["location"] = args.location
        if args.job_description is not None:
            job["job_description"] = args.job_description
        # Recompute when title or JD text may have changed (also picks up
        # resumes/<id>/jd_full.txt if present).
        if (
            args.title is not None
            or args.job_description is not None
            or "multi_opening" not in job
        ):
            apply_multi_opening_flag(job)
        job["updated_at"] = now_iso()
        status_for_print = job.get("status")

    print(f"updated {args.job_id}: status={status_for_print!r}")


if __name__ == "__main__":
    main()
