"""bin/index_prefix.sh finds the bowtie2 index prefix in an unzipped index (SCRUM3-44).

On 11 December the full run on Batch failed: the old lookup took the first *.1.bt2 file that
find listed, which was GRCh38_noalt_as.rev.1.bt2, so bowtie2 got the prefix GRCh38_noalt_as.rev.
"""
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "bin" / "index_prefix.sh"
INDEX = ["1.bt2", "2.bt2", "3.bt2", "4.bt2", "rev.1.bt2", "rev.2.bt2"]


def lookup(files):
    """Create empty files under a temporary folder and run the script on it."""
    with tempfile.TemporaryDirectory() as d:
        for f in files:
            (Path(d) / f).parent.mkdir(parents=True, exist_ok=True)
            (Path(d) / f).touch()
        r = subprocess.run(["bash", str(SCRIPT), d], capture_output=True, text=True)
        return r.returncode, r.stdout.strip().replace(d + "/", ""), r.stderr


class TestIndexPrefix(unittest.TestCase):
    def test_grch38_zip_layout(self):
        self.assertEqual(lookup([f"GRCh38_noalt_as.{s}" for s in INDEX])[:2], (0, "GRCh38_noalt_as"))

    def test_rev_file_is_never_the_prefix(self):
        # The old lookup returned "only.rev" here, whatever the file order: this case always catches it.
        code, out, err = lookup(["only.rev.1.bt2", "only.rev.2.bt2"])
        self.assertNotEqual(code, 0)
        self.assertIn("no <prefix>.1.bt2", err)

    def test_index_in_a_subfolder(self):
        self.assertEqual(lookup([f"GRCh38_noalt_as/GRCh38_noalt_as.{s}" for s in INDEX])[:2],
                         (0, "GRCh38_noalt_as/GRCh38_noalt_as"))

    def test_large_index(self):
        self.assertEqual(lookup(["big.1.bt2l", "big.rev.1.bt2l", "big.2.bt2l"])[:2], (0, "big"))

    def test_space_in_name(self):
        self.assertEqual(lookup(["my index.1.bt2", "my index.rev.1.bt2"])[:2], (0, "my index"))

    def test_two_indexes_are_refused(self):
        code, _, err = lookup(["a.1.bt2", "a.rev.1.bt2", "b.1.bt2", "b.rev.1.bt2"])
        self.assertNotEqual(code, 0)
        self.assertIn("more than one", err)

    def test_empty_folder_is_refused(self):
        self.assertNotEqual(lookup(["README.txt"])[0], 0)


if __name__ == "__main__":
    unittest.main()
