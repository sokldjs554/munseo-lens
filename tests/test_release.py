"""Exercise packaging with isolated Git refs, real downloads and a fresh clone."""
import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from scripts.build_release import build


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


def write(repo, name, payload):
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload if isinstance(payload, bytes) else payload.encode())


class ReleaseTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.repo = self.temp / "source"
        self.repo.mkdir()
        self.out = self.temp / "site"
        git(self.repo, "init", "--quiet", "--initial-branch=main")
        git(self.repo, "config", "user.email", "build@example.invalid")
        git(self.repo, "config", "user.name", "Release Test")
        self.runtime = b"pinned-runtime"
        self.pin = {"bytes": len(self.runtime), "sha256": hashlib.sha256(self.runtime).hexdigest()}
        inputs = {
            ".gitignore": "demo/live/vendor/\ndemo/local/\n",
            "README.md": "# Readme\n\n[Test ref](experiments/unseen_forms/result.json)",
            "REPORT.md": "# Report\n\n[Model](models/layout.onnx)",
            "demo/index.html": '<a href="live/">Review</a>',
            "demo/live/index.html": '<a href="../release.json">Release</a>',
            "demo/compare.html": "<p>Comparison</p>",
            "demo/release.json": '{"schema_version":1,"development":true}',
            "demo/live/assets.json": json.dumps({"engine.wasm": self.pin}),
            "demo/live/vendor/engine.wasm": self.runtime,
            "models/layout.onnx": b"frozen-weights",
            "experiments/unseen_forms/result.json": '{"correct":2,"fields":3}',
        }
        for name, content in inputs.items():
            write(self.repo, name, content)
        self.commit("base")
        git(self.repo, "tag", "v1.0.0")
        write(self.repo, "demo/live/app.js", "const version = 2;\n")
        self.commit("release")
        self.tag = "v2.0.0"
        git(self.repo, "tag", "-a", self.tag, "-m", "version two")
        self.revision = git(self.repo, "rev-parse", "HEAD")

    def commit(self, message):
        git(self.repo, "add", ".")
        git(self.repo, "commit", "--quiet", "-m", message)

    def test_downloads_and_served_bytes_come_from_the_selected_tag(self):
        # Make HEAD, unstaged files, untracked files, ignored assets and local
        # tags disagree with the input to make accidental worktree copies visible.
        git(self.repo, "switch", "--quiet", "-c", "unpublished-draft")
        write(self.repo, "demo/branch.txt", "development branch")
        self.commit("draft")
        git(self.repo, "tag", "v3.0.0")
        write(self.repo, "demo/live/app.js", "dirty")
        write(self.repo, "demo/notes.txt", "untracked")
        write(self.repo, "demo/local/credentials.txt", "ignored")
        write(self.repo, "demo/live/vendor/surplus.bin", "unpinned")

        self.assertEqual(build(self.out, self.tag, root=self.repo), self.revision)
        release = json.loads((self.out / "release.json").read_text())
        self.assertEqual((release["tag"], release["commit"], release["branch"]),
                         (self.tag, self.revision, "main"))
        self.assertNotIn("development", release)
        files = release["files"]
        all_public = {p.relative_to(self.out).as_posix() for p in self.out.rglob("*") if p.is_file()}
        self.assertEqual(set(files), all_public - {"release.json"})
        for name, record in files.items():
            data = (self.out / name).read_bytes()
            self.assertEqual(record, {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)})
        self.assertTrue({"munseo-lens.zip", "munseo-lens.bundle", "live/vendor/engine.wasm",
                         "models/layout.onnx", "experiments/unseen_forms/result.json"} <= files.keys())
        self.assertEqual(files["live/vendor/engine.wasm"], self.pin)
        self.assertEqual((self.out / "live/app.js").read_text(), "const version = 2;\n")
        self.assertFalse({"branch.txt", "notes.txt", "local/credentials.txt", "live/vendor/surplus.bin"} & files.keys())

        with ZipFile(self.out / "munseo-lens.zip") as archive:
            members = {p.filename.removeprefix("munseo-lens/") for p in archive.infolist() if not p.is_dir()}
            self.assertEqual(members, set(git(self.repo, "ls-tree", "-r", "--name-only", self.tag).splitlines()))
            self.assertEqual(archive.read("munseo-lens/demo/live/app.js"), b"const version = 2;\n")

        bundle = self.out / "munseo-lens.bundle"
        clone = self.temp / "clone"
        git(self.temp, "clone", "--quiet", str(bundle), str(clone))
        self.assertEqual(git(clone, "symbolic-ref", "--short", "HEAD"), "main")
        self.assertEqual(git(clone, "rev-parse", "HEAD"), self.revision)
        self.assertEqual(git(clone, "cat-file", "-t", self.tag), "tag")
        self.assertEqual(git(clone, "rev-parse", self.tag + "^{commit}"), self.revision)
        self.assertEqual(git(clone, "tag").splitlines(), ["v1.0.0", self.tag])
        self.assertNotIn("unpublished-draft", git(clone, "branch", "--all"))
        self.assertEqual(git(clone, "status", "--porcelain"), "")
        self.assertTrue((clone / "REPORT.md").is_file())

        write(clone, "demo/live/vendor/engine.wasm", self.runtime)
        rebuilt = self.temp / "rebuilt"
        build(rebuilt, self.tag, root=clone)
        self.assertEqual((self.out / "release.json").read_bytes(), (rebuilt / "release.json").read_bytes())

    def test_invalid_dependency_does_not_leave_a_partial_release(self):
        self.out.mkdir()
        write(self.repo, "demo/live/vendor/engine.wasm", b"wrong bytes")
        with self.assertRaisesRegex(ValueError, "dependency differs"):
            build(self.out, self.tag, root=self.repo)
        self.assertEqual(list(self.out.iterdir()), [])

    def test_tracked_target_must_also_be_accessible_in_published_site(self):
        write(self.repo, "scratch.txt", "source-only")
        write(self.repo, "README.md", "# Readme\n\n[Link](scratch.txt)")
        self.commit("broken publish link")
        git(self.repo, "tag", "v2.1.0")
        with self.assertRaisesRegex(ValueError, "Unpublished link in README.html: /scratch.txt"):
            build(self.out, "v2.1.0", root=self.repo)
        self.assertFalse(self.out.exists())

    def test_branch_or_commit_hash_cannot_impersonate_a_release_tag(self):
        for non_tag in ("main", self.revision):
            with self.subTest(ref=non_tag), self.assertRaises(subprocess.CalledProcessError):
                build(self.out, non_tag, root=self.repo)
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
