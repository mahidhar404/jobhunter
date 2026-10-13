#!/usr/bin/env python3
"""Hot-path rationale + contracts for OmniDex Generate resume → paste/Play.

Production path:
  Start / Generate resume
    → http_jobs._prewarm_openclaw_browser_async(url=)
    → fill_engine.run_tailor_then_fill
    → scripts/tailor_resume.py (wait CDP HTTP → JD box → paste → Play)

Timing notes (why this is not the old stacked wait):
  * Warm CDP: ensure_partyrock_browser_direct returns already_running
    immediately — no schtasks /IT, no 45s poll, no extra /json/new tab.
    Script overhead after that is connect + JD-box poll (sub-second to
    low single-digit seconds if the PartyRock app tab is already painted).
  * Cold CDP: kick is fire-and-forget (PS1 -NoWait / Popen). Generate does
    not wait READY_WAIT~25s or schtasks~45s. tailor_resume polls
    /json/version every 100ms and pastes as soon as the JD placeholder
    exists. Click-to-Play is dominated by Chrome + page load only.
  * Web role keep-warm starts Chrome when the dashboard starts so normal
    Generate clicks never hit cold start. Refresh must not stop :18800.
  * Never wipe C:\\Users\\yoges\\AppData\\Local\\JobHunter\\ChromePartyRock.
"""
from __future__ import annotations

import ast
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "dashboard"))

import chrome_for_testing as cft  # noqa: E402
import tailor_resume as tr  # noqa: E402


def _src(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


class TitlesecSanitizerTests(unittest.TestCase):
    def test_known_corruption_becomes_titlesec_after_code(self) -> None:
        bad = r"\titleformat{\section}{}{}{0pt}{\MakeUppercase}(\vspace{1pt}\titlerule))"
        out = tr.sanitize_titlesec_corruption(bad)
        self.assertIn(r"\MakeUppercase}[\vspace{1pt}\titlerule]", out)
        self.assertNotIn(r"\MakeUppercase}(\vspace{1pt}\titlerule))", out)

    def test_fix_known_latex_bugs_runs_sanitizer(self) -> None:
        body = (
            r"\section{Skills}" + "\n"
            r"{\MakeUppercase}(\vspace{1pt}\titlerule))"
        )
        out = tr.fix_known_latex_bugs(body)
        self.assertIn(tr.TITLESEC_FIXED, out)

    def test_fix_known_latex_bugs_deletes_em_en_dashes(self) -> None:
        # Spaced Unicode dashes -> remove + collapse spaces.
        body = "Led team — shipped A – B − C"
        out = tr.fix_known_latex_bugs(body)
        self.assertNotIn("—", out)
        self.assertNotIn("–", out)
        self.assertNotIn("−", out)
        self.assertNotIn("-", out)  # must delete, not hyphenate
        self.assertEqual(out, "Led team shipped A B C")

    def test_fix_known_latex_bugs_glued_em_en_leave_space(self) -> None:
        body = "abc—cde and X---Y and A--B"
        out = tr.fix_known_latex_bugs(body)
        self.assertEqual(out, "abc cde and X Y and A B")

    def test_fix_known_latex_bugs_preserves_ascii_hyphen(self) -> None:
        body = "co-op and abc-cde stay"
        out = tr.fix_known_latex_bugs(body)
        self.assertEqual(out, body)

    def test_fix_known_latex_bugs_keeps_multiline_braces(self) -> None:
        body = "\\textbf{\n Wrapped\n}"
        out = tr.fix_known_latex_bugs(body)
        self.assertIn("\\textbf{", out)
        self.assertIn("}", out)
        self.assertEqual(out.count("{"), out.count("}"))

    def test_fix_known_latex_bugs_preserves_tabular_ampersand(self) -> None:
        body = "\\begin{tabular}{ll}\nA & B \\\\\n\\end{tabular}"
        out = tr.fix_known_latex_bugs(body)
        self.assertIn("A & B", out)
        self.assertNotIn(r"A \& B", out)

    def test_fix_known_latex_bugs_escapes_bare_ampersand(self) -> None:
        # NAIC 2026-09-21: skill headers with bare & failed tectonic.
        body = r"\textbf{Cloud & Infrastructure:} \mbox{AWS}"
        out = tr.fix_known_latex_bugs(body)
        self.assertIn(r"Cloud \& Infrastructure:", out)
        self.assertNotIn("Cloud & Infrastructure:", out)
        # Already-escaped stays single-escaped.
        body2 = r"Cloud \& Infrastructure:"
        out2 = tr.fix_known_latex_bugs(body2)
        self.assertEqual(out2.count(r"\&"), 1)

    def test_fix_known_latex_bugs_strips_company_line_break(self) -> None:
        # Inframark 2026-09-22: PartyRock put \\ after company/location, which
        # stacked with \vspace{2pt} + itemize topsep=4pt as a large gap before
        # the first bullet. Role/date \\ must stay.
        body = (
            r"\textbf{Controls \& HMI Software Engineer}"
            r" \hfill \textit{Jan 2025 - Present}\\" + "\n"
            r"\textbf{Siemens} \hfill Kingsport, TN\\" + "\n"
            r"\vspace{2pt}" + "\n"
            r"\begin{itemize}" + "\n"
            r"\item First bullet." + "\n"
            r"\end{itemize}"
        )
        out = tr.fix_known_latex_bugs(body)
        self.assertIn(
            r"\textbf{Controls \& HMI Software Engineer}"
            r" \hfill \textit{Jan 2025 - Present}\\",
            out,
        )
        self.assertIn(r"\textbf{Siemens} \hfill Kingsport, TN" + "\n", out)
        self.assertNotIn(r"\textbf{Siemens} \hfill Kingsport, TN\\", out)
        # Also heal when \\ sits directly above itemize (no vspace).
        body2 = (
            r"\textbf{Title} \hfill \textit{Jan 2024 - Dec 2024}\\" + "\n"
            r"\textbf{Acme} | City, ST\\" + "\n"
            r"\begin{itemize}" + "\n"
            r"\item Bullet." + "\n"
            r"\end{itemize}"
        )
        out2 = tr.fix_known_latex_bugs(body2)
        self.assertIn(r"\textbf{Title} \hfill \textit{Jan 2024 - Dec 2024}\\", out2)
        self.assertNotIn(r"\textbf{Acme} | City, ST\\", out2)
        self.assertIn(r"\textbf{Acme} | City, ST" + "\n", out2)

    def test_paren_brace_corruption_variant(self) -> None:
        # Google 2026-09-09 real failure: Missing \begin{document} at titleformat
        bad = r"\titleformat{\section}{\large\bfseries}{}{0pt}{\MakeUppercase}(\vspace{1pt}\titlerule)}"
        out = tr.sanitize_titlesec_corruption(bad)
        self.assertIn(tr.TITLESEC_FIXED, out)
        self.assertNotIn(r"}(\vspace{1pt}\titlerule)}", out)

    def test_bare_paren_corruption_variant(self) -> None:
        bad = r"\titleformat{\section}{}{}{0pt}{\MakeUppercase}(\vspace{1pt}\titlerule)"
        out = tr.sanitize_titlesec_corruption(bad)
        self.assertIn(tr.TITLESEC_FIXED, out)


class TailorHotPathTests(unittest.TestCase):
    def test_no_fixed_ready_wait_before_paste(self) -> None:
        src = _src("scripts/tailor_resume.py")
        main = src.split("def main", 1)[1]
        self.assertNotIn("page.wait_for_timeout(2000)", main)
        self.assertNotIn("READY_WAIT_S", src)
        self.assertIn("wait_for_partyrock_ui", src)
        self.assertIn("wait_for_cdp_http", main)
        self.assertIn("PASTE_PLAY_MARKER", main)
        self.assertIn("PASTE_PLAY_STARTED", src)
        self.assertIn("paste_jd_and_resolve_play", src)
        self.assertIn("opening a fresh PartyRock app tab", src)
        self.assertIn("force_new=True", src)

    def test_wait_for_cdp_returns_immediately_when_ready(self) -> None:
        class _Resp:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        t0 = time.monotonic()
        with mock.patch("urllib.request.urlopen", return_value=_Resp()):
            ok = tr.wait_for_cdp_http("http://127.0.0.1:18800", timeout_s=5.0)
        self.assertTrue(ok)
        self.assertLess(time.monotonic() - t0, 0.5)

    def test_wait_for_ui_returns_on_first_jd_box(self) -> None:
        page = mock.MagicMock()
        box = mock.MagicMock()
        box.count.return_value = 1
        with mock.patch.object(tr, "ensure_desktop_viewport"), mock.patch.object(
            tr, "dismiss_partyrock_overlays"
        ), mock.patch.object(tr, "find_jd_box", return_value=box) as find:
            t0 = time.monotonic()
            got = tr.wait_for_partyrock_ui(page, timeout_s=5.0)
        self.assertIs(got, box)
        self.assertEqual(find.call_count, 1)
        self.assertLess(time.monotonic() - t0, 0.5)


class ChromeEnsureHotPathTests(unittest.TestCase):
    def test_already_running_skips_schtasks(self) -> None:
        with mock.patch.object(cft, "resolve_partyrock_browser", return_value=Path("/tmp/chrome")), \
             mock.patch.object(cft, "partyrock_user_data_dir", return_value=Path("/tmp/profile")), \
             mock.patch.object(cft, "cdp_port_open", return_value=True), \
             mock.patch.object(cft, "is_windows_partyrock_host", return_value=True), \
             mock.patch.object(cft, "launch_partyrock_interactive_windows") as launch:
            t0 = time.monotonic()
            out = cft.ensure_partyrock_browser_direct(
                url="https://partyrock.aws/u/yo68749/real"
            )
            elapsed = time.monotonic() - t0
        self.assertTrue(out["ok"])
        self.assertEqual(out["via"], "already_running")
        launch.assert_not_called()
        self.assertLess(elapsed, 0.5)

    def test_nowait_kick_does_not_block_on_45s(self) -> None:
        launched = {"ok": True, "via": "schtasks_it_nowait", "started": True}
        with mock.patch.object(cft, "resolve_partyrock_browser", return_value=Path("/tmp/chrome")), \
             mock.patch.object(cft, "partyrock_user_data_dir", return_value=Path("/tmp/profile")), \
             mock.patch.object(cft, "cdp_port_open", return_value=False), \
             mock.patch.object(cft, "is_windows_partyrock_host", return_value=True), \
             mock.patch.object(
                 cft, "launch_partyrock_interactive_windows", return_value=launched
             ) as launch:
            t0 = time.monotonic()
            out = cft.ensure_partyrock_browser_direct(
                url="https://partyrock.example.test/",
                wait_for_cdp=False,
                wait_s=45.0,
            )
            elapsed = time.monotonic() - t0
        self.assertTrue(out["ok"])
        self.assertLess(elapsed, 0.5)
        launch.assert_called_once()
        self.assertFalse(launch.call_args.kwargs.get("wait_for_cdp"))

    def test_launch_skips_ps1_when_cdp_up(self) -> None:
        with mock.patch.object(cft, "cdp_port_open", return_value=True), \
             mock.patch.object(cft, "subprocess") as sp:
            out = cft.launch_partyrock_interactive_windows(
                url="https://partyrock.aws/", wait_s=45.0
            )
        self.assertEqual(out["via"], "already_running")
        sp.run.assert_not_called()
        sp.Popen.assert_not_called()

    def test_never_wipe_chromepartyrock_in_ensure(self) -> None:
        src = _src("scripts/chrome_for_testing.py")
        ensure = src.split("def ensure_partyrock_browser_direct(", 1)[1].split(
            "\ndef ensure_openclaw_partyrock_browser", 1
        )[0]
        self.assertNotIn("rmtree", ensure)
        self.assertIn("Never wipes the profile directory", src)
        self.assertIn("already_running", ensure)
        self.assertIn("wait_for_cdp", ensure)

    def test_ps1_has_nowait_and_no_fixed_eight_second_sleep(self) -> None:
        ps1 = _src("scripts/open_partyrock_windows.ps1")
        self.assertIn("[switch]$NoWait", ps1)
        self.assertIn("CDP_LAUNCHED", ps1)
        self.assertNotIn("Start-Sleep -Seconds 8", ps1)
        self.assertIn("ChromePartyRock", ps1)
        self.assertIn("NEVER wipe", ps1)
        # Executable body (skip comment lines) must stay ASCII — em/en dashes
        # break older Windows PowerShell parsers.
        body = "\n".join(
            ln for ln in ps1.splitlines() if not ln.lstrip().startswith("#")
        )
        self.assertNotIn("\u2014", body)
        self.assertNotIn("\u2013", body)
        self.assertIn("NoWait - Python/tailor_resume", ps1)


class DashboardHotPathSourceTests(unittest.TestCase):
    def test_generate_does_not_block_on_required_ensure(self) -> None:
        src = _src("dashboard/fill_engine.py")
        body = src.split("def _run_tailor_then_fill_body", 1)[1]
        chunk = body.split("def run_agent_message", 1)[0]
        self.assertIn("wait_for_cdp=False", chunk)
        self.assertIn("sweep_idle=False", chunk)
        self.assertNotIn("_ensure_openclaw_managed_browser(required=True)", chunk)

    def test_prewarm_signature_accepts_url(self) -> None:
        src = _src("dashboard/fill_engine.py")
        self.assertIn("def _prewarm_openclaw_browser_async(url: str | None = None", src)
        self.assertIn("def start_partyrock_keepwarm", src)
        self.assertIn("wait_for_cdp=False", src)

    def test_web_start_keepwarms_partyrock(self) -> None:
        src = _src("dashboard/server.py")
        self.assertIn("start_partyrock_keepwarm()", src)
        self.assertNotIn(
            "Do NOT start OpenClaw/PartyRock CDP or Chrome-for-Testing here",
            src,
        )

    def test_refresh_still_skips_partyrock_stop(self) -> None:
        lifecycle = _src("dashboard/test_ui_lifecycle.py")
        self.assertIn("Refresh must not bounce the PartyRock CDP browser", lifecycle)
        self.assertIn('stop_openclaw": False', lifecycle)

    def test_classify_paste_play_updates_status(self) -> None:
        src = _src("dashboard/fill_engine.py")
        classify = src.split("def _classify_pipeline_stdout_line", 1)[1].split(
            "def ingest_pipeline_stdout_line", 1
        )[0]
        ingest = src.split("def ingest_pipeline_stdout_line", 1)[1].split(
            "def pipeline_milestone", 1
        )[0]
        self.assertIn("paste_play_started", classify)
        self.assertIn("status_detail=detail", ingest)
        self.assertIn("Play running", classify)

    def test_tectonic_writes_pdf_beside_tex(self) -> None:
        src = _src("dashboard/fill_engine.py")
        self.assertIn('"-o", str(resume_tex.parent)', src)

    def test_http_start_prewarms_with_url(self) -> None:
        src = _src("dashboard/http_jobs.py")
        self.assertIn("_prewarm_openclaw_browser_async(url=pr_url)", src)
        self.assertIn("_fill_pipeline_live", src)
        self.assertIn("preclaimed", src)

    def test_force_partyrock_logs_leftover_resume(self) -> None:
        src = _src("dashboard/fill_engine.py")
        self.assertIn("Leftover resume on disk — force_partyrock", src)

    def test_fill_engine_defines_start_lock(self) -> None:
        src = _src("dashboard/fill_engine.py")
        self.assertIn("import threading", src)
        self.assertIn("_openclaw_browser_start_lock = threading.Lock()", src)
        import fill_engine as fe

        self.assertTrue(hasattr(fe, "_openclaw_browser_start_lock"))
        with fe._openclaw_browser_start_lock:
            pass

    def test_signal_term_does_not_stop_partyrock(self) -> None:
        src = _src("dashboard/server.py")
        self.assertIn("def _should_stop_partyrock_on_exit", src)
        self.assertIn('low.startswith("signal ")', src)
        self.assertIn("stop_openclaw_browser=_should_stop_partyrock_on_exit", src)

    def test_ensure_accepts_url_kwarg(self) -> None:
        src = _src("dashboard/fill_engine.py")
        tree = ast.parse(src)
        fn = next(
            n
            for n in tree.body
            if isinstance(n, ast.FunctionDef) and n.name == "_ensure_openclaw_managed_browser"
        )
        names = [a.arg for a in fn.args.args] + [a.arg for a in fn.args.kwonlyargs]
        self.assertIn("url", names)
        self.assertIn("wait_for_cdp", names)
        self.assertIn("sweep_idle", names)


class KickAliasTests(unittest.TestCase):
    def test_kick_uses_nowait(self) -> None:
        with mock.patch.object(
            cft,
            "ensure_partyrock_browser_direct",
            return_value={"ok": True, "via": "schtasks_it_nowait"},
        ) as ens:
            out = cft.kick_partyrock_browser(url="https://partyrock.example.test/")
        self.assertTrue(out["ok"])
        self.assertFalse(ens.call_args.kwargs.get("wait_for_cdp"))
        self.assertEqual(ens.call_args.kwargs.get("wait_s"), 0.0)


class PartyRockOriginalLatexTests(unittest.TestCase):
    """Working resume.tex + resume_original.tex; fit must not clobber original."""

    def test_original_tex_path_naming(self) -> None:
        self.assertEqual(
            tr.original_tex_path(Path("resumes/job/resume.tex")),
            Path("resumes/job/resume_original.tex"),
        )

    def test_write_creates_both_and_fit_does_not_clobber_original(self) -> None:
        import tempfile

        from fit_resume_pages import apply_step

        initial = (
            "\\documentclass{article}\n"
            "\\usepackage[margin=0.75in]{geometry}\n"
            "\\usepackage{setspace}\n"
            "\\setstretch{1.10}\n"
            "\\begin{document}OriginalPartyRockBody\\end{document}\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            job_dir = Path(tmp)
            out = job_dir / "resume.tex"
            original = tr.write_partyrock_latex(out, initial)
            self.assertEqual(original, job_dir / "resume_original.tex")
            self.assertTrue(out.is_file())
            self.assertTrue(original.is_file())
            self.assertEqual(out.read_text(encoding="utf-8"), initial)
            self.assertEqual(original.read_text(encoding="utf-8"), initial)

            # Simulate fit_resume_pages rewriting only the working file.
            fitted = apply_step(initial, 0.5, 0.95)
            out.write_text(fitted, encoding="utf-8")
            self.assertEqual(out.read_text(encoding="utf-8"), fitted)
            self.assertEqual(original.read_text(encoding="utf-8"), initial)
            self.assertNotEqual(fitted, initial)

    def test_regen_refreshes_original(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "resume.tex"
            tr.write_partyrock_latex(out, "first\n")
            tr.write_partyrock_latex(out, "second\n")
            self.assertEqual(out.read_text(encoding="utf-8"), "second\n")
            self.assertEqual(
                tr.original_tex_path(out).read_text(encoding="utf-8"),
                "second\n",
            )

    def test_fit_and_compile_paths_do_not_write_original(self) -> None:
        fit_src = _src("scripts/fit_resume_pages.py")
        compile_src = _src("dashboard/fill_engine.py")
        compile_fn = compile_src.split("def _compile_resume_latex", 1)[1].split(
            "\ndef ", 1
        )[0]
        self.assertNotIn("write_partyrock_latex", fit_src)
        self.assertNotIn("_original", fit_src)
        self.assertNotIn("write_partyrock_latex", compile_fn)
        self.assertNotIn("_original", compile_fn)
        self.assertIn("write_partyrock_latex", _src("scripts/tailor_resume.py"))


if __name__ == "__main__":
    unittest.main()
