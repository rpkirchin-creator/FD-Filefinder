"""Headless tests for the FileFinder search backend (no GTK needed)."""

import os
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from filefinder import backend


class ResolveToolsTests(unittest.TestCase):
    def test_fd_uses_fdfind_when_fd_is_an_unrelated_program(self):
        paths = {"fd": "/usr/bin/fd", "fdfind": "/usr/bin/fdfind"}
        with patch("filefinder.backend.shutil.which", side_effect=paths.get), \
             patch("filefinder.backend._is_fd", side_effect=lambda path: path == "/usr/bin/fdfind"):
            tools = backend.resolve_tools()
        self.assertEqual(tools["fd"], ("/usr/bin/fdfind",))
        self.assertEqual(tools["fdfind"], ("/usr/bin/fdfind",))
        command = backend.build_commands("fd", "notes", "/tmp", tools)[0]
        self.assertEqual(command.steps[0][0], "/usr/bin/fdfind")

    def test_real_fd_is_preferred_over_fdfind(self):
        paths = {"fd": "/usr/bin/fd", "fdfind": "/usr/bin/fdfind"}
        with patch("filefinder.backend.shutil.which", side_effect=paths.get), \
             patch("filefinder.backend._is_fd", return_value=True):
            tools = backend.resolve_tools()
        self.assertEqual(tools["fd"], ("/usr/bin/fd",))


class BuildCommandsTests(unittest.TestCase):
    def test_fd_query_is_passed_after_option_terminator(self):
        cmds = backend.build_commands("fd", "-notes", "/tmp/x", {"fd": ("/usr/bin/fdfind",)})
        self.assertEqual(cmds[0].steps[0], ("/usr/bin/fdfind", "-H", "-F", "-i", "--", "-notes", "/tmp/x"))

    def test_fd_without_query_lists_everything(self):
        cmds = backend.build_commands("fd", "", "/tmp/x")
        self.assertEqual(cmds[0].steps[0], ("fd", "-H", ".", "/tmp/x"))

    def test_rg_escapes_glob_metacharacters_in_filename_search(self):
        cmds = backend.build_commands("rg", "a[b]*", "/tmp/x", {"rg": ("rg",)})
        self.assertEqual(cmds[0].steps[0][-3:-1], ("--iglob", r"*a\[b\]\**"))

    def test_rg_content_search_hidden_when_query_empty(self):
        labels = [c.label for c in backend.build_commands("rg", "", "/tmp/x")]
        self.assertEqual(labels, ["Filenames contain"])

    def test_fzf_pipes_listing_into_filter(self):
        cmd = backend.build_commands("fzf", "readme", "/tmp/x")[0]
        self.assertEqual(cmd.steps[1][-1], "--filter=readme")
        self.assertIn(" | ", cmd.display)

    def test_fsearch_passes_query_and_launches_only(self):
        cmds = backend.build_commands("fsearch", "invoice", "~", {"fsearch": ("fsearch",)})
        self.assertEqual(cmds[0].steps[0], ("fsearch", "--search=invoice"))
        self.assertTrue(all(c.launch_only for c in cmds))

    def test_fdfind_engine_uses_fdfind_binary(self):
        cmds = backend.build_commands("fdfind", "notes", "/tmp/x", {"fdfind": ("/usr/bin/fdfind",)})
        self.assertEqual(cmds[0].steps[0][0], "/usr/bin/fdfind")

    def test_fzf_uses_fdfind_when_plain_fd_is_missing(self):
        tools = {"fdfind": ("/usr/bin/fdfind",), "fzf": ("/usr/bin/fzf",)}
        cmd = backend.build_commands("fzf", "notes", "/tmp/x", tools)[0]
        self.assertEqual(cmd.steps[0][0], "/usr/bin/fdfind")


class SearchJobTests(unittest.TestCase):
    def _start(self, job):
        result = {}
        thread = threading.Thread(target=lambda: result.update(value=job.run()), daemon=True)
        thread.start()
        return thread, result

    def test_stop_ends_a_running_search(self):
        job = backend.SearchJob(backend.SearchCommand("Slow", "", (("sleep", "30"),)))
        thread, result = self._start(job)
        time.sleep(0.2)
        job.stop()
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertTrue(result["value"].stopped)

    def test_pause_holds_output_until_resume(self):
        job = backend.SearchJob(backend.SearchCommand("Echo", "", (("sh", "-c", "sleep 0.3; echo done"),)))
        job.pause()
        thread, result = self._start(job)
        time.sleep(0.8)
        self.assertTrue(thread.is_alive())
        job.resume()
        thread.join(5)
        self.assertEqual(result["value"].paths, ["done"])

    def test_live_results_arrive_before_search_stops(self):
        script = "import sys, time; print('first', flush=True); time.sleep(30)"
        job = backend.SearchJob(backend.SearchCommand("Slow", "", ((sys.executable, "-c", script),)))
        received = []
        ready = threading.Event()
        result = {}

        def on_paths(paths):
            received.extend(paths)
            ready.set()

        thread = threading.Thread(target=lambda: result.update(value=job.run(on_paths=on_paths)))
        thread.start()
        try:
            self.assertTrue(ready.wait(5), "no live results received")
            self.assertTrue(thread.is_alive())
            self.assertEqual(received, ["first"])
        finally:
            job.stop()
            thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertTrue(result["value"].stopped)
        self.assertEqual(result["value"].paths, ["first"])

    def test_live_results_respect_limit_and_drain_stderr(self):
        script = (
            "import os; os.write(2, b'e' * 200000); "
            "os.write(1, b'first\\n\\nsecond\\nthird\\nlast')"
        )
        command = backend.SearchCommand("Output", "", ((sys.executable, "-c", script),))
        batches = []
        result = backend.SearchJob(command).run(limit=2, on_paths=batches.append)
        self.assertEqual(result.paths, ["first", "second"])
        self.assertEqual([path for batch in batches for path in batch], result.paths)
        self.assertTrue(result.truncated)

    def test_live_results_decode_split_utf8_and_unterminated_line(self):
        script = (
            "import os, time; os.write(1, b'\\xc3'); time.sleep(0.1); "
            "os.write(1, b'\\xa9\\nlast')"
        )
        command = backend.SearchCommand("Output", "", ((sys.executable, "-c", script),))
        batches = []
        result = backend.SearchJob(command).run(on_paths=batches.append)
        self.assertEqual(result.paths, ["é", "last"])
        self.assertEqual([path for batch in batches for path in batch], result.paths)

    def test_live_results_cap_at_five_thousand(self):
        script = "for i in range(5001): print(i)"
        command = backend.SearchCommand("Output", "", ((sys.executable, "-c", script),))
        batches = []
        result = backend.SearchJob(command).run(on_paths=batches.append)
        self.assertEqual(len(result.paths), 5000)
        self.assertEqual(result.paths[-1], "4999")
        self.assertEqual([path for batch in batches for path in batch], result.paths)
        self.assertTrue(result.truncated)

    def test_live_results_report_command_error(self):
        script = "import sys; print('search failed', file=sys.stderr); sys.exit(2)"
        command = backend.SearchCommand("Fail", "", ((sys.executable, "-c", script),))
        result = backend.SearchJob(command).run(on_paths=lambda paths: None)
        self.assertEqual(result.error, "search failed")


class ParseAndRunTests(unittest.TestCase):
    def test_parse_output_caps_results(self):
        paths, truncated = backend.parse_output("a\nb\n\nc\n", limit=2)
        self.assertEqual(paths, ["a", "b"])
        self.assertTrue(truncated)

    def test_missing_program_reports_error_instead_of_raising(self):
        cmd = backend.SearchCommand("Missing", "", (("filefinder-no-such-tool",),))
        result = backend.run_search(cmd)
        self.assertEqual(result.paths, [])
        self.assertIn("filefinder-no-such-tool", result.error)

    def test_fd_and_fzf_pipeline_finds_matching_file(self):
        tools = backend.resolve_tools()
        if "fd" not in tools or "fzf" not in tools:
            self.skipTest("fd and fzf are required")
        with tempfile.TemporaryDirectory() as tmp:
            open(os.path.join(tmp, "quarterly-report.txt"), "w").close()
            open(os.path.join(tmp, "unrelated.log"), "w").close()
            cmd = backend.build_commands("fzf", "quarterly", tmp, tools)[0]
            result = backend.run_search(cmd)
        self.assertEqual([os.path.basename(p) for p in result.paths], ["quarterly-report.txt"])
        self.assertIsNone(result.error)


if __name__ == "__main__":
    unittest.main()
