import hashlib
import json
import os
import plistlib
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

XCWT = Path(__file__).resolve().parent.parent / "bin/xcwt"
FAKE_TOOLS = {
    "xcrun": """
        if [ "$2" = list ]; then cat "$HOME/devices.json"; else echo "$@" >> "$HOME/simctl.log"; fi
    """,
    "mise": """
        state="$HOME/trusted"; touch "$state"
        if [ "$2" = --show ]; then
          if grep -qx "$PWD" "$state"; then echo "$PWD: trusted"; else echo "$PWD: untrusted"; fi
        else dirname "$2" >> "$state"; fi
    """,
    "memory_pressure": 'echo "System-wide memory free percentage: ${FREE_MEMORY:-90}%"',
    "pgrep": 'if [ -e "$HOME/other-build" ]; then rm "$HOME/other-build"; echo 123; else exit 1; fi',
    "xcodebuild": """
        echo "$@" > "$HOME/xcodebuild.log"
        if [ -n "$BUILD_FAILS" ]; then echo "/app/A.swift:1:1: error: broken code"; exit 65; fi
        echo "note: 9 hits / 10 cacheable tasks (90%)"
    """,
}


class XcwtTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.home)
        tools = self.home / "tools"
        tools.mkdir()
        for name, script in FAKE_TOOLS.items():
            (tools / name).write_text(f"#!/bin/sh\n{script}\n")
            (tools / name).chmod(0o755)
        (self.home / "devices.json").write_text('{"devices": {}}')
        self.env = {
            "HOME": str(self.home), "USER": "tester", "LOGNAME": "tester",
            "PATH": f"{tools}:{os.environ['PATH']}", "GIT_CONFIG_GLOBAL": "/dev/null",
        }
        self.xcode_data = self.home / "Library/Developer/Xcode/DerivedData"
        self.main = self.home / "Demo"
        self.main.mkdir()
        self.git("init", "-q", "-b", "main", ".")
        self.write(".gitignore", "DerivedData/\nxcuserdata/\nLocal.xcconfig\nmise.local.toml\n")
        self.write("Demo.xcodeproj/project.pbxproj", "")
        self.write(".husky/pre-push", "#!/bin/sh\n")
        self.commit("first")
        self.git("branch", "old")
        self.write(".xcwt.json", json.dumps(
            {"container": "Demo.xcodeproj", "scheme": "Demo", "simulators": "demo {name}-{hash} "}))
        self.write(".worktreeinclude", "Local.xcconfig\nmise.local.toml\n")
        self.commit("config")
        self.write("Local.xcconfig", "TOKEN = 1\n")
        self.write("mise.local.toml", "[env]\n")
        self.write("DerivedData/big.bin", "big")

    def write(self, path, text):
        target = self.main / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)

    def git(self, *arguments, cwd=None):
        return subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *arguments],
            cwd=cwd or self.main, env=self.env, check=True, capture_output=True, text=True,
        ).stdout.strip()

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def add_worktree(self, name="tree", start="main"):
        tree = self.home / "anywhere" / name
        self.git("worktree", "add", "-q", "--detach", str(tree), start)
        return tree

    def xcwt(self, *arguments, cwd, **env):
        return subprocess.run([XCWT, *arguments], cwd=cwd, env={**self.env, **env}, capture_output=True, text=True)

    def set_up(self, tree, **env):
        result = self.xcwt("setup", cwd=tree, **env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stderr

    def add_packages(self, folder):
        packages = folder / "SourcePackages"
        packages.mkdir(parents=True)
        artifact = {"path": "/old/place/SourcePackages/artifacts/Kit/Kit.xcframework"}
        (packages / "workspace-state.json").write_text(json.dumps({"object": {"artifacts": [artifact]}}))

    def test_ignores_the_python_of_the_project(self):
        python = self.home / "tools/python3"
        python.write_text("#!/bin/sh\nexit 1\n")
        python.chmod(0o755)
        self.set_up(self.add_worktree(), PYTHONHOME="/nowhere", PYTHONPATH="/nowhere")

    def test_copies_only_the_included_files(self):
        tree = self.add_worktree()
        self.set_up(tree)
        self.assertEqual((tree / "Local.xcconfig").read_text(), "TOKEN = 1\n")
        self.assertFalse((tree / "DerivedData/big.bin").exists())

    def test_copies_no_ignored_file_without_an_include_file(self):
        (self.main / ".worktreeinclude").unlink()
        tree = self.add_worktree(start="old")
        self.set_up(tree)
        self.assertFalse((tree / "Local.xcconfig").exists())
        self.assertFalse((tree / "DerivedData/big.bin").exists())

    def include(self, patterns, ignored, **files):
        self.write(".gitignore", f"DerivedData/\nxcuserdata/\n{ignored}")
        self.write(".worktreeinclude", patterns)
        self.commit("patterns")
        for path, text in files.pop("files").items():
            self.write(path, text)
        tree = self.add_worktree()
        self.set_up(tree)
        return tree

    def test_uses_the_pattern_rules_of_git(self):
        tree = self.include("*.local\n!skip.local\n# note.local\nüber.txt\n/top.txt\n", "*.local\nüber.txt\ntop.txt\n", files={
            "a.local": "a", "deep/b.local": "b", "skip.local": "s", "über.txt": "u", "top.txt": "t", "deep/top.txt": "t"})
        found = {path for path in ("a.local", "deep/b.local", "skip.local", "über.txt", "top.txt", "deep/top.txt")
                 if (tree / path).exists()}
        self.assertEqual(found, {"a.local", "deep/b.local", "über.txt", "top.txt"})

    def test_copies_an_included_folder_and_one_file_of_an_ignored_folder(self):
        tree = self.include("tools/\nsecrets/dev/key.json\n", "tools/\nsecrets/\n", files={
            "tools/a/run": "a", "secrets/dev/key.json": "k", "secrets/prod.json": "p"})
        self.assertEqual((tree / "tools/a/run").read_text(), "a")
        self.assertEqual((tree / "secrets/dev/key.json").read_text(), "k")
        self.assertFalse((tree / "secrets/prod.json").exists())

    def test_does_not_search_in_an_ignored_folder_that_no_pattern_names(self):
        tree = self.include("*.local\n", "*.local\n", files={"DerivedData/x.local": "x"})
        self.assertFalse((tree / "DerivedData/x.local").exists())

    def test_copies_no_file_that_git_does_not_ignore(self):
        tree = self.include("draft.txt\n", "", files={"draft.txt": "mine"})
        self.assertFalse((tree / "draft.txt").exists())

    def test_keeps_a_file_that_the_worktree_already_has(self):
        tree = self.add_worktree()
        (tree / "Local.xcconfig").write_text("other")
        self.set_up(tree)
        self.assertEqual((tree / "Local.xcconfig").read_text(), "other")

    def test_copies_a_link_as_a_link(self):
        (self.main / "Local.xcconfig").unlink()
        (self.main / "Local.xcconfig").symlink_to("/nowhere/shared.xcconfig")
        tree = self.add_worktree()
        self.set_up(tree)
        self.assertEqual(os.readlink(tree / "Local.xcconfig"), "/nowhere/shared.xcconfig")

    def test_keeps_derived_data_in_the_worktree_and_the_other_user_settings(self):
        tree = self.add_worktree()
        path = tree / "Demo.xcodeproj/project.xcworkspace/xcuserdata/tester.xcuserdatad/WorkspaceSettings.xcsettings"
        path.parent.mkdir(parents=True)
        path.write_bytes(plistlib.dumps({"LiveSourceIssuesEnabled": True}))
        self.set_up(tree)
        settings = plistlib.loads(path.read_bytes())
        self.assertEqual(settings["DerivedDataLocationStyle"], "WorkspaceRelativePath")
        self.assertTrue(settings["LiveSourceIssuesEnabled"])

    def test_shares_the_cache_and_removal_keeps_it(self):
        tree = self.add_worktree()
        self.set_up(tree)
        cache = self.xcode_data / "CompilationCache.noindex"
        (tree / "DerivedData/CompilationCache.noindex/entry").write_text("cached")
        self.git("worktree", "remove", str(tree))
        self.assertFalse(tree.exists())
        self.assertEqual((cache / "entry").read_text(), "cached")

    def test_clones_the_packages_and_repairs_the_artifact_paths(self):
        self.add_packages(self.main / "DerivedData")
        tree = self.add_worktree()
        self.set_up(tree)
        packages = tree / "DerivedData/Demo/SourcePackages"
        state = json.loads((packages / "workspace-state.json").read_text())
        self.assertEqual(state["object"]["artifacts"][0]["path"], f"{packages}/artifacts/Kit/Kit.xcframework")

    def test_does_not_clone_packages_of_another_clone_with_the_same_name(self):
        folder = self.xcode_data / "Demo-abc"
        self.add_packages(folder)
        (folder / "info.plist").write_bytes(plistlib.dumps({"WorkspacePath": "/other/Demo/Demo.xcodeproj"}))
        tree = self.add_worktree()
        self.set_up(tree)
        self.assertFalse((tree / "DerivedData/Demo/SourcePackages").exists())

    def test_trusts_the_copied_mise_file_only_if_the_main_clone_trusts_it(self):
        first = self.add_worktree("first")
        self.set_up(first)
        (self.home / "trusted").write_text(f"{self.main}\n")
        second = self.add_worktree("second")
        self.set_up(second)
        trusted = (self.home / "trusted").read_text().split()
        self.assertNotIn(str(first), trusted)
        self.assertIn(str(second), trusted)

    def test_second_setup_changes_nothing(self):
        tree = self.add_worktree()
        self.assertRegex(self.set_up(tree), "The worktree is ready .*local files")
        self.assertEqual(self.set_up(tree), "")

    def test_main_clone_does_not_change(self):
        self.assertEqual(self.set_up(self.main), "")
        self.assertFalse((self.main / "DerivedData/CompilationCache.noindex").exists())
        self.assertFalse((self.main / "Demo.xcodeproj/project.xcworkspace").exists())

    def test_old_branch_uses_the_config_of_the_main_clone(self):
        tree = self.add_worktree(start="old")
        self.set_up(tree)
        self.assertTrue((tree / "Local.xcconfig").exists())

    def test_setup_works_with_the_git_variables_of_a_hook(self):
        tree = self.add_worktree()
        self.set_up(tree, GIT_DIR=str(self.main / ".git"), GIT_WORK_TREE=str(self.main))
        self.assertTrue((tree / "Local.xcconfig").exists())

    def test_makes_an_absolute_hooks_path_relative(self):
        self.git("config", "core.hooksPath", str(self.main / ".husky"))
        self.set_up(self.add_worktree())
        self.assertEqual(self.git("config", "core.hooksPath"), ".husky")

    def test_keeps_an_absolute_hooks_path_that_the_branch_does_not_have(self):
        path = str(self.main / ".husky/_")
        self.git("config", "core.hooksPath", path)
        self.set_up(self.add_worktree())
        self.assertEqual(self.git("config", "core.hooksPath"), path)

    def test_clean_deletes_only_the_data_of_removed_worktrees(self):
        removed, kept = self.add_worktree("removed"), self.add_worktree("kept")
        self.set_up(removed)
        prefix = {
            tree: f"demo {tree.name}-{hashlib.sha256(str(tree).encode()).hexdigest()[:4]}"
            for tree in (removed, kept)
        }
        names = [f"{prefix[removed]} iPhone 17", f"{prefix[kept]} iPhone 17", "iPhone 17"]
        devices = [{"name": name, "udid": f"UDID-{index}"} for index, name in enumerate(names)]
        (self.home / "devices.json").write_text(json.dumps({"devices": {"iOS": devices}}))
        for tree in (removed, kept):
            folder = self.xcode_data / f"Demo-{tree.name}"
            folder.mkdir()
            (folder / "info.plist").write_bytes(plistlib.dumps({"WorkspacePath": f"{tree}/Demo.xcodeproj"}))
        self.git("worktree", "remove", "--force", str(removed))

        self.assertIn("Cleaned 1 removed worktree(s)", self.xcwt("clean", cwd=self.main).stderr)
        self.assertEqual((self.home / "simctl.log").read_text(), "simctl shutdown UDID-0\nsimctl delete UDID-0\n")
        self.assertFalse((self.xcode_data / "Demo-removed").exists())
        self.assertTrue((self.xcode_data / "Demo-kept").exists())
        self.assertIn("nothing to clean", self.xcwt("clean", cwd=self.main).stderr)

    def test_clean_keeps_all_simulators_without_a_name_pattern(self):
        self.write(".xcwt.json", '{"container": "Demo.xcodeproj", "scheme": "Demo"}')
        self.commit("no pattern")
        tree = self.add_worktree()
        self.set_up(tree)
        self.git("worktree", "remove", "--force", str(tree))
        self.assertIn("0 simulator(s)", self.xcwt("clean", cwd=self.main).stderr)
        self.assertFalse((self.home / "simctl.log").exists())

    def test_clean_refuses_a_pattern_that_can_match_other_worktrees(self):
        tree = self.add_worktree()
        self.set_up(tree)
        self.write(".xcwt.json", '{"container": "Demo.xcodeproj", "scheme": "Demo", "simulators": "iPhone"}')
        self.git("worktree", "remove", "--force", str(tree))
        result = self.xcwt("clean", cwd=self.main)
        self.assertEqual(result.returncode, 1)
        self.assertFalse((self.home / "simctl.log").exists())

    def test_puts_derived_data_next_to_a_project_in_a_subfolder(self):
        self.write("ios/App.xcodeproj/project.pbxproj", "")
        self.write(".xcwt.json", '{"container": "ios/App.xcodeproj", "scheme": "App"}')
        self.commit("subfolder")
        tree = self.add_worktree()
        self.set_up(tree)
        self.assertTrue((tree / "ios/DerivedData/CompilationCache.noindex").is_symlink())
        self.assertFalse((tree / "DerivedData").exists())

    def init_repo(self, *arguments):
        result = self.xcwt("init", *arguments, cwd=self.main)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stderr

    def make_new_app(self):
        for name in (".xcwt.json", ".worktreeinclude"):
            (self.main / name).unlink()
        self.write("Demo.xcodeproj/xcshareddata/xcschemes/Demo.xcscheme", "")
        self.write("Demo.xcodeproj/xcshareddata/xcschemes/Widget.xcscheme", "")

    def test_init_makes_a_repo_that_prepares_a_new_worktree(self):
        self.make_new_app()
        output = self.init_repo()
        self.assertIn("lists 2 ignored file(s)", output)
        self.assertEqual(json.loads((self.main / ".xcwt.json").read_text()),
                         {"container": "Demo.xcodeproj", "scheme": "Demo"})
        include = self.main / ".worktreeinclude"
        include.write_text(include.read_text().replace("# Local.xcconfig", "Local.xcconfig"))
        self.commit("add xcwt")
        self.env["PATH"] = f"{XCWT.parent}:{self.env['PATH']}"
        tree = self.add_worktree()
        self.assertTrue((tree / "Local.xcconfig").exists())
        self.assertFalse((tree / "mise.local.toml").exists())
        self.assertEqual(self.git("status", "--porcelain", cwd=tree), "")

    def test_second_init_changes_nothing(self):
        self.make_new_app()
        self.init_repo()
        self.commit("add xcwt")
        self.assertNotIn("✓", self.init_repo())
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_init_keeps_the_other_hooks(self):
        self.write(".husky/post-checkout", "#!/bin/sh\necho mine")
        self.write(".claude/settings.json", '{"model": "é", "hooks": {"SessionStart": [{"hooks": []}], "Stop": []}}')
        self.init_repo()
        self.assertTrue((self.main / ".husky/post-checkout").read_text().startswith("#!/bin/sh\necho mine\n#"))
        settings = json.loads((self.main / ".claude/settings.json").read_text())
        self.assertEqual((settings["model"], settings["hooks"]["Stop"]), ("é", []))
        self.assertEqual(len(settings["hooks"]["SessionStart"]), 2)

    def test_init_does_not_disable_active_git_hooks(self):
        self.write(".git/hooks/pre-commit", "#!/bin/sh\n")
        self.assertIn("active hooks (pre-commit)", self.init_repo())
        self.assertNotIn("hookspath", self.git("config", "--list").lower())

    def test_init_can_leave_the_agent_hooks_unchanged(self):
        self.init_repo("--no-agent-hooks")
        self.assertFalse((self.main / ".claude").exists())
        self.assertFalse((self.main / ".codex").exists())

    def test_init_asks_for_a_scheme_that_it_can_not_select(self):
        self.make_new_app()
        (self.main / "Demo.xcodeproj/xcshareddata/xcschemes/Demo.xcscheme").rename(
            self.main / "Demo.xcodeproj/xcshareddata/xcschemes/Other.xcscheme")
        result = self.xcwt("init", cwd=self.main)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Found: Other, Widget. Run: xcwt init --scheme", result.stderr)
        self.assertFalse((self.main / ".xcwt.json").exists())
        self.init_repo("--scheme", "Other")

    def test_init_does_not_replace_a_script_of_the_app(self):
        self.write("bin/setup-worktree", "echo mine")
        result = self.xcwt("init", cwd=self.main)
        self.assertEqual(result.returncode, 1)
        self.assertEqual((self.main / "bin/setup-worktree").read_text(), "echo mine")
        self.assertEqual(self.git("status", "--porcelain"), "?? bin/")

    def test_build_sets_up_the_worktree_and_reports_the_cache(self):
        tree = self.add_worktree()
        result = self.xcwt("build", "EXTRA=1", cwd=tree)
        self.assertIn("9 hits / 10 cacheable tasks", result.stderr)
        self.assertTrue((tree / "Local.xcconfig").exists())
        command = (self.home / "xcodebuild.log").read_text()
        self.assertIn("-project Demo.xcodeproj -scheme Demo", command)
        self.assertIn(f"SWIFT_OTHER_PREFIX_MAPPINGS={tree}=/^root", command)
        self.assertTrue(command.strip().endswith("EXTRA=1"))

    def test_build_waits_for_a_different_xcodebuild(self):
        (self.home / "other-build").touch()
        result = self.xcwt("build", cwd=self.add_worktree())
        self.assertIn("A different xcodebuild is active", result.stderr)
        self.assertIn("✓ Build", result.stderr)

    def test_build_failure_shows_the_errors(self):
        result = self.xcwt("build", cwd=self.add_worktree(), BUILD_FAILS="1")
        self.assertEqual(result.returncode, 1)
        self.assertIn("A.swift:1:1: error: broken code", result.stderr)

    def test_build_stops_if_memory_is_low(self):
        result = self.xcwt("build", cwd=self.add_worktree(), FREE_MEMORY="20")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Free memory is 20%", result.stderr)
        self.assertFalse((self.home / "xcodebuild.log").exists())


if __name__ == "__main__":
    unittest.main()
