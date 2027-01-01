"""Exercise the portable entry points without a GUI or serial devices."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("check_lab", ROOT / "windows" / "check.py")
check_lab = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_lab)


class PortableEntryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="气味 迁移_", dir=ROOT / "tests")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for name in ("app", "config/profiles", "windows"):
            (self.root / name).mkdir(parents=True)
        (self.root / "app" / "workbench.py").touch()
        (self.root / "config" / "config.json").write_text("{}", encoding="utf-8")
        (self.root / "run.py").write_text(
            "import json, sys\nprint(json.dumps(sys.argv[1:]))\n", encoding="utf-8")

    def copy_clean_checkout(self):
        config = self.root / "config/config.json"
        config.unlink()
        for path in ("run.py", "app/profiles.py", "app/release_profiles.py", "app/storage.py", "app/protocol.py",
                     "config/defaults.json", "config/profiles/original.json", "config/profiles/demo20.json"):
            shutil.copyfile(ROOT/path, self.root/path)
        return config

    def offline(self, *args):
        return subprocess.run([sys.executable, "-B", "-X", "utf8", *args], cwd=self.root,
                              capture_output=True, encoding="utf-8", errors="replace", timeout=30)

    def test_clean_start_initializes_once_but_imports_do_not(self):
        config = self.copy_clean_checkout()
        result = self.offline("-c", "import sys, run; sys.path.insert(0, 'app'); import profiles, protocol")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(config.exists())
        result = self.offline("run.py", "list")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("* original", result.stdout)
        self.assertIn("demo20", result.stdout)
        self.assertIn("预实验 V1.0", result.stdout)
        saved = json.loads(config.read_bytes())
        self.assertEqual(saved, json.loads((self.root/"config/defaults.json").read_bytes()))
        self.assertEqual((saved["active_profile"], saved["batch"]), ("original", "I"))
        self.assertFalse(saved["execute_hardware"] or saved["delay_calibrated"] or saved["mapping_confirmed"])
        self.assertIsNone(saved["port"])
        saved.update(port="COM55", active_profile="demo20")
        before = json.dumps(saved).encode("utf-8")
        config.write_bytes(before)
        result = self.offline("run.py", "list")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("* demo20", result.stdout)
        self.assertEqual(config.read_bytes(), before)

    def test_environment_check_can_be_first_launch(self):
        config = self.copy_clean_checkout()
        check_lab.check_paths(self.root)
        self.assertTrue(config.is_file())
        before = config.stat().st_mtime_ns
        check_lab.check_paths(self.root)
        self.assertEqual(config.stat().st_mtime_ns, before)

    def test_update_dispatch_does_not_initialize_local_settings(self):
        config = self.copy_clean_checkout()
        (self.root/"windows/update.py").write_text("import sys\nprint(sys.argv[1:])", encoding="utf-8")
        result = self.offline("run.py", "update", "--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--help", result.stdout)
        self.assertFalse(config.exists())

    def test_path_probe_leaves_results_and_new_package_unchanged(self):
        (self.root / "data").mkdir()
        saved = self.root / "data" / "原始记录.csv"
        saved.write_bytes(b"sample")
        files = set(self.root.rglob("*"))
        check_lab.check_paths(self.root)
        self.assertEqual(set(self.root.rglob("*")), files)
        self.assertEqual(saved.read_bytes(), b"sample")

    def test_missing_profile_folder_fails(self):
        (self.root / "config" / "profiles").rename(self.root / "wrong")
        with self.assertRaises(FileNotFoundError):
            check_lab.check_paths(self.root)

    @unittest.skipUnless(os.name == "nt", "Windows shell only")
    def test_graphical_shortcut_is_local_windowless_and_repairable(self):
        sys.path.insert(0, str(ROOT / "app"))
        self.addCleanup(sys.path.pop, 0)
        from desktop_entry import ensure_launcher
        import pythoncom
        from win32com.shell import shell
        shutil.copyfile(ROOT / "windows/launch.cmd", self.root / "windows/launch.cmd")
        target = ensure_launcher(self.root)
        self.assertEqual(target.name, "气味评分实验.lnk")
        before = target.stat().st_mtime_ns
        self.assertEqual(ensure_launcher(self.root).stat().st_mtime_ns, before)
        ensure_launcher(self.root, repair=True)
        link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None,
                                          pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink)
        link.QueryInterface(pythoncom.IID_IPersistFile).Load(str(target))
        self.assertEqual(Path(link.GetPath(0)[0]).name.lower(), "pythonw.exe")
        self.assertEqual(Path(link.GetWorkingDirectory()), self.root.resolve())
        self.assertEqual(link.GetArguments(), f'-E -s -B -X utf8 "{self.root.resolve() / "run.py"}" console')
        self.assertTrue(Path(link.GetIconLocation()[0]).is_file())

    def test_protocol_errors_are_reported(self):
        (self.root / "run.py").write_text(
            "import sys\nif '--plan' in sys.argv: sys.exit('bad profile')", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "bad profile"):
            check_lab.check_protocol(self.root)

    def launch(self, *args, python=sys.executable):
        script = self.root / "windows" / "launch.cmd"
        shutil.copyfile(ROOT / "windows" / "launch.cmd", script)
        return subprocess.run(
            [str(script), *args], env=dict(os.environ, ODOR_PYTHON=python),
            cwd=ROOT / "tests", capture_output=True, encoding="utf-8", errors="replace", timeout=30)

    @unittest.skipUnless(os.name == "nt", "Windows cmd only")
    def test_cmd_preserves_arguments_and_dispatches_self_check(self):
        args = ["dimensions", "--participant", "中文 编号", "--plan"]
        result = self.launch(*args)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), args)
        (self.root / "windows" / "check.py").write_text("raise SystemExit(9)", encoding="utf-8")
        self.assertEqual(self.launch("--check").returncode, 9)

    @unittest.skipUnless(os.name == "nt", "Windows cmd only")
    def test_cmd_invalid_override_is_not_ignored(self):
        result = self.launch(python=str(self.root / "missing.exe"))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ODOR_PYTHON", result.stdout)
