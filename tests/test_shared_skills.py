import unittest
from contextlib import nullcontext
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from freehand import session
from freehand.runtime import auth


class TestSharedSkills(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name).resolve()
        self.shared = self.home / ".agents" / "skills"
        self.shared.mkdir(parents=True)
        self.managed = self.home / ".freehand" / "skills"
        for target, attribute, path in ((Path, "home", self.home), (auth, "home", self.managed.parent)):
            mocked = patch.object(target, attribute, autospec=True, return_value=path)
            mocked.start()
            self.addCleanup(mocked.stop)

    def test_metadata_reads_stop_at_byte_limit(self) -> None:
        skill = self.shared / "notes" / "SKILL.md"
        skill.parent.mkdir()
        skill.touch()
        for content in (b"name: " + b"x" * 100_000, "# café\n".encode() * 12_000):
            with self.subTest(prefix=content[:10]):
                source = BytesIO(b"---\ndescription: Notes\n" + content + b"\nname: late\n")
                with patch.object(Path, "open", return_value=nullcontext(source)):
                    result = session.skills(self.home, project=False)
                self.assertEqual(64 * 1024, source.tell())
                self.assertEqual("notes", result[0]["name"])
                self.assertEqual("Notes", result[0]["description"])

    def test_metadata_reads_stop_after_closing_delimiter(self) -> None:
        skill = self.shared / "notes" / "SKILL.md"
        skill.parent.mkdir()
        skill.touch()
        header = "---\r\nname: digest\r\n---\r\n".encode("utf-8-sig")
        source = BytesIO(header + b"x" * 100_000)
        with patch.object(Path, "open", return_value=nullcontext(source)):
            result = session.skills(self.home, project=False)
        self.assertEqual(len(header), source.tell())
        self.assertEqual("digest", result[0]["name"])

    def test_linked_skill__keeps_alias_and_skips_broken_links(self) -> None:
        library = self.home / "library"
        library.mkdir()
        (library / "SKILL.md").write_text("---\ndescription: Shared notes\n---\n", encoding="utf-8")
        alias = self.shared / "notes"
        try:
            alias.symlink_to(library, target_is_directory=True)
            (self.shared / "missing").symlink_to(self.home / "absent", target_is_directory=True)
            (self.shared / "loop").symlink_to(self.shared / "loop", target_is_directory=True)
        except OSError as exc:
            self.skipTest(f"Directory symlinks unavailable: {exc}")
        skills = session.skills(self.home, project=False)
        self.assertEqual([("notes", str(alias / "SKILL.md"))], [(s["name"], s["path"]) for s in skills])

    def test_trusted_home_keeps_managed_skill_precedence(self) -> None:
        for root in (self.shared, self.managed):
            skill = root / "notes" / "SKILL.md"
            skill.parent.mkdir(parents=True)
            skill.write_text("---\nname: release-notes\n---\n", encoding="utf-8")
        with patch.object(session, "git_root", autospec=True, return_value=None):
            skills = session.skills(self.home, project=True)
        self.assertEqual([str(self.managed / "notes" / "SKILL.md")], [s["path"] for s in skills])

    def test_custom_profile_excludes_personal_roots_even_in_a_trusted_home(self) -> None:
        custom = self.home / "custom"
        with patch.object(auth, "home", return_value=custom):
            self._check_custom_profile(custom)

    def _check_custom_profile(self, custom: Path) -> None:
        for root, name in [(self.shared, "shared-only"), (self.managed, "default-only"),
                           (custom / "skills", "profile-only")]:
            skill = root / name / "SKILL.md"
            skill.parent.mkdir(parents=True)
            skill.write_text("---\ndescription: Personal skill\n---\n", encoding="utf-8")
        for project in (False, True):
            skills = session.skills(self.home, project=project)
            self.assertEqual(["profile-only"], [s["name"] for s in skills])
            block = session.context_block(self.home, project=project)
            self.assertNotIn("shared-only", block)
            self.assertNotIn("default-only", block)
            self.assertIn("profile-only", block)
