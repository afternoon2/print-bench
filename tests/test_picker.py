import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from printbench import cli, picker
from printbench.picker import PickerCancelled, PickerUnavailable, pick_folder


class PickFolderTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        env = mock.patch.dict(os.environ, {"PATH": str(self.bin)})
        env.start()
        self.addCleanup(env.stop)
        for k in ("DISPLAY", "WAYLAND_DISPLAY"):
            os.environ.pop(k, None)

    def _fake(self, name, body):
        f = self.bin / name
        f.write_text("#!/bin/sh\n" + body + "\n", encoding="utf-8")
        f.chmod(0o755)

    def _platform(self, value):
        p = mock.patch.object(picker.sys, "platform", value)
        p.start()
        self.addCleanup(p.stop)

    def test_osascript_path_with_spaces(self):
        self._platform("darwin")
        self._fake("osascript", "printf '/Users/me/3D Prints ąę/\\n'")
        self.assertEqual(pick_folder("x"), "/Users/me/3D Prints ąę")

    def test_root_keeps_its_slash(self):
        self._platform("darwin")
        self._fake("osascript", "echo /")
        self.assertEqual(pick_folder("x"), "/")

    def test_cancel(self):
        self._platform("darwin")
        self._fake("osascript", "echo 'execution error: User canceled. (-128)' >&2; exit 1")
        with self.assertRaises(PickerCancelled):
            pick_folder("x")

    def test_osascript_other_failure(self):
        self._platform("darwin")
        self._fake("osascript", "echo 'boom' >&2; exit 1")
        with self.assertRaises(PickerUnavailable):
            pick_folder("x")

    def test_timeout_closes_the_dialog(self):
        self._platform("darwin")
        self._fake("osascript", "exec /bin/sleep 30")
        with self.assertRaises(PickerUnavailable) as cm:
            pick_folder("x", timeout=0.5)
        self.assertIn("timed out", str(cm.exception))

    def test_non_utf8_name(self):
        self._platform("darwin")
        self._fake("osascript", "printf '/tmp/caf\\351\\n'")
        with self.assertRaises(PickerUnavailable):
            pick_folder("x")

    def test_osascript_missing(self):
        self._platform("darwin")
        with self.assertRaises(PickerUnavailable):
            pick_folder("x")

    def test_zenity(self):
        self._platform("linux")
        self._fake("zenity", "echo /home/me/prints")
        with self.assertRaises(PickerUnavailable):
            pick_folder("x")  # no DISPLAY
        os.environ["DISPLAY"] = ":0"
        self.assertEqual(pick_folder("x"), "/home/me/prints")
        self._fake("zenity", "exit 1")
        with self.assertRaises(PickerCancelled):
            pick_folder("x")

    def test_prompt_is_escaped(self):
        self._platform("darwin")
        out = self.root / "arg"
        self._fake("osascript", f'printf "%s" "$2" > "{out}"; echo /tmp')
        pick_folder('a "b" \\c')
        self.assertIn('a \\"b\\" \\\\c', out.read_text(encoding="utf-8"))

    def _cli(self, error):
        err, out = io.StringIO(), io.StringIO()
        with mock.patch.object(cli, "pick_folder", side_effect=error), \
                contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
            rc = cli.main(["pick-folder"])
        return rc, err.getvalue()

    def test_cli_exit_codes(self):
        rc, err = self._cli(PickerCancelled("cancelled"))
        self.assertEqual((rc, err), (3, "error: cancelled\n"))
        rc, err = self._cli(PickerUnavailable("no folder picker available"))
        self.assertEqual((rc, err), (2, "error: no folder picker available\n"))

    def test_cli_prints_path(self):
        out = io.StringIO()
        with mock.patch.object(cli, "pick_folder", return_value="/a b") as m, \
                contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["pick-folder"]), 0)
        self.assertEqual(out.getvalue(), "/a b\n")
        m.assert_called_once_with("Choose the folder for your print-bench projects")


if __name__ == "__main__":
    unittest.main()
