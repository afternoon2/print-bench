import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent


class RunLauncherTests(unittest.TestCase):
    def test_symlinked_launcher_serves_mcp(self):
        with tempfile.TemporaryDirectory() as tmp:
            link = Path(tmp) / "printbench-mcp"
            os.symlink(REPO / "mcp" / "run", link)
            r = subprocess.run(
                [str(link)],
                input='{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}\n',
                capture_output=True, text=True,
                env={**os.environ, "PRINTBENCH_PYTHON": sys.executable})
        self.assertEqual(r.returncode, 0, r.stderr)
        reply = json.loads(r.stdout)
        self.assertEqual(reply["result"]["serverInfo"]["name"], "printbench-freecad")


if __name__ == "__main__":
    unittest.main()
