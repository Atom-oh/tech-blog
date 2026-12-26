"""check-package.sh must never turn "could not read the package database" into "not installed"."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "assets/data/backdoored-package-locator/scripts/host/check-package.sh"


class CheckPackage(unittest.TestCase):
    def ask(self, **fakes):
        with tempfile.TemporaryDirectory() as d:
            for tool in ("grep", "cut", "sort", "paste"): Path(d, tool).symlink_to(shutil.which(tool))
            for name, body in fakes.items(): p = Path(d, name.replace("_", "-")); p.write_text("#!/bin/bash\n" + body); p.chmod(0o755)
            r = subprocess.run([shutil.which("bash"), str(SCRIPT), "anacron"], env={"PATH": d}, capture_output=True, text=True)
        j = json.loads(r.stdout); return j["status"], j["version"], r.returncode

    def test_dpkg(self):
        for line, want in (("installed 2.3-53", ("installed", "2.3-53", 0)), ("not-installed ", ("not-installed", "", 0)), ("config-files 2.3-53", ("not-installed", "", 0)), ("half-configured 2.3-53", ("half-configured", "2.3-53", 0))):
            self.assertEqual(self.ask(dpkg_query=f"echo '{line}'"), want)

    def test_dpkg_failure_is_unknown_unless_the_database_answers(self):
        self.assertEqual(self.ask(dpkg_query='[ "${@: -1}" = dpkg ]'), ("not-installed", "", 0))
        self.assertEqual(self.ask(dpkg_query="exit 1"), ("unknown", "", 3)); self.assertEqual(self.ask(dpkg_query="exit 2"), ("unknown", "", 3))

    def test_rpm_and_no_package_manager(self):
        self.assertEqual(self.ask(rpm='[ "$1" = -q ] && echo 0:2.3-1'), ("installed", "0:2.3-1", 0))
        self.assertEqual(self.ask(rpm='[ "${@: -1}" = rpm ]'), ("not-installed", "", 0))
        self.assertEqual(self.ask(rpm="exit 1"), ("unknown", "", 3)); self.assertEqual(self.ask(), ("unknown", "", 3))


if __name__ == "__main__":
    unittest.main()
