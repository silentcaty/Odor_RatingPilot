"""Startup-only timeout recovery. All ports and time are simulated."""
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
from hardware import STARTUP_RETRY_S, STARTUP_SETTLE_S, ValveController
import experiment
from experiment import Session
from test_protocol import FakeUI


class FakeTimeout(IOError):
    pass


class StartupSerialTests(unittest.TestCase):
    def setup_controller(self, writes):
        clock = [0.0]
        waits = []
        def wait(seconds):
            waits.append(seconds)
            clock[0] += seconds
        wire = Mock()
        actions = iter(writes)
        write_times = []
        def write(data):
            write_times.append(clock[0])
            action = next(actions, 1)
            if isinstance(action, BaseException):
                raise action
            return action
        wire.write.side_effect = write
        factory = Mock(return_value=wire)
        serial = types.SimpleNamespace(Serial=factory, SerialTimeoutException=FakeTimeout)
        controller = ValveController(True, "FAKE_STARTUP", lambda: clock[0], wait)
        self.addCleanup(controller.shutdown)
        return controller, wire, serial, waits, write_times

    def sent(self, wire):
        return [call.args[0] for call in wire.write.call_args_list]

    def test_first_real_write_is_delayed_before_not_only_after_startup_close(self):
        controller, wire, serial, waits, write_times = self.setup_controller([1])
        with patch.dict(sys.modules, {"serial": serial}):
            controller.connect()
        self.assertEqual(waits, [STARTUP_SETTLE_S, .1])
        self.assertEqual(write_times, [STARTUP_SETTLE_S])
        self.assertEqual(self.sent(wire), [b"\x6f"])
        self.assertEqual(controller.startup_all_close_attempts, 1)
        self.assertFalse(controller.startup_recovered)

    def test_one_startup_timeout_recovers_and_clean_air_is_opened_only_once(self):
        controller, wire, serial, waits, write_times = self.setup_controller([FakeTimeout("Write timeout"), 1, 1])
        with patch.dict(sys.modules, {"serial": serial}), redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            controller.connect()
            controller.select_air(12)
        self.assertEqual(self.sent(wire), [b"\x6f", b"\x6f", b"\x12"])
        self.assertGreaterEqual(write_times[1]-write_times[0], STARTUP_RETRY_S)
        self.assertEqual([event["status"] for event in controller.events], ["failed", "written", "written"])
        self.assertEqual(controller.startup_all_close_attempts, 2)
        self.assertTrue(controller.startup_recovered)
        self.assertEqual(controller.active_channel, 12)
        with tempfile.TemporaryDirectory() as folder:
            session = Session(Path(folder)/"run", {}, {"clean_air_channel": 12}, [], [], 1)
            session.save(controller)
            data = json.loads((session.folder/"session.json").read_text(encoding="utf-8"))
            self.assertEqual(data["startup_all_close_attempts"], 2)
            self.assertTrue(data["startup_recovered"])
            self.assertEqual(len(data["commands"]), 3)

    def test_two_initialization_timeouts_abort_and_only_shutdown_allclose_follows(self):
        first, second = FakeTimeout("first"), FakeTimeout("second")
        controller, wire, serial, _, _ = self.setup_controller([first, second, 1])
        with patch.dict(sys.modules, {"serial": serial}), redirect_stderr(io.StringIO()), \
                self.assertRaises(FakeTimeout) as caught:
            controller.connect()
        self.assertIs(caught.exception, second)
        self.assertIn("无法确认阀门状态", controller.startup_error)
        self.assertNotIn("退出时全关写入也失败", controller.startup_error)
        self.assertIsNone(controller.shutdown_error)
        self.assertEqual(controller.startup_all_close_attempts, 2)
        self.assertFalse(controller.startup_recovered)
        self.assertEqual(self.sent(wire), [b"\x6f", b"\x6f", b"\x6f"])
        self.assertFalse(controller._connected)
        self.assertIsNone(controller.device)
        wire.close.assert_called_once()

    def test_batch_ii_startup_failure_saves_original_and_separate_cleanup_result(self):
        for configure in (True, False):
            with self.subTest(configure=configure), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                (root/"profiles").mkdir()
                shutil.copyfile(ROOT/"config/profiles/demo20.json", root/"profiles/demo20.json")
                cfg = json.loads((ROOT/"config/defaults.json").read_text(encoding="utf-8-sig"))
                cfg.update(active_profile="demo20", port="MOCK_PORT", fullscreen=True)
                config = root/"config.json"
                config.write_text(json.dumps(cfg), encoding="utf-8")
                wire = Mock()
                wire.write.side_effect = [FakeTimeout(msg) for msg in ("first", "second", "cleanup")]
                serial = types.SimpleNamespace(Serial=Mock(return_value=wire), SerialTimeoutException=FakeTimeout)
                if configure:
                    serial.Serial.side_effect = OSError("Cannot configure port, WinError 31")
                ui = FakeUI()
                ui.refresh_hz, ui.close = 60, Mock()
                err, out = io.StringIO(), io.StringIO()
                with patch.dict(sys.modules, serial=serial, psychopy=types.SimpleNamespace(__version__="offline")), \
                        patch.object(experiment, "PsychoPyUI", return_value=ui), \
                        redirect_stdout(out), redirect_stderr(err), \
                        self.assertRaises(ConnectionError if configure else FakeTimeout):
                    experiment.main("dimensions", ["--config", str(config), "--batch", "II", "--execute",
                                    "--confirm-mapping", "--confirm-delay", "--participant", "TEST",
                                    "--output", str(root/"run")])
                saved = json.loads((root/"run/session.json").read_text(encoding="utf-8"))
                self.assertEqual((saved["status"], saved["batch"], saved["attempted_port"]),
                                 ("error", "II", "MOCK_PORT"))
                self.assertEqual((saved["trials"], saved["responses"]), ([], []))
                self.assertIn("仪器启动失败：" + saved["startup_error"], err.getvalue())
                self.assertNotIn("本批已完成", out.getvalue())
                self.assertEqual(serial.Serial.call_count, 1)
                ui.close.assert_called_once()
                if configure:
                    self.assertIn("本次未发送阀门指令", saved["startup_error"])
                    self.assertNotIn("shutdown_error", saved)
                    self.assertEqual(saved["commands"], [])
                    wire.write.assert_not_called()
                else:
                    self.assertIn("退出时全关写入也失败", saved["startup_error"])
                    self.assertIn("second", saved["error"])
                    self.assertIn("cleanup", saved["shutdown_error"])
                    self.assertEqual(self.sent(wire), [b"\x6f"] * 3)
                    self.assertEqual([c["status"] for c in saved["commands"]], ["failed"] * 3)
                    wire.close.assert_called_once()

    def test_non_timeout_error_has_no_initialization_retry(self):
        original = OSError("USB disconnected")
        controller, wire, serial, waits, _ = self.setup_controller([original, 1])
        with patch.dict(sys.modules, {"serial": serial}), self.assertRaises(OSError) as caught:
            controller.connect()
        self.assertIs(caught.exception, original)
        self.assertEqual(controller.startup_all_close_attempts, 1)
        self.assertNotIn(STARTUP_RETRY_S, waits)
        self.assertEqual(self.sent(wire), [b"\x6f", b"\x6f"])  # Second is exit recovery.

    def test_odor_open_timeout_is_not_retried(self):
        controller, wire, serial, _, _ = self.setup_controller([1, FakeTimeout("odor write timeout"), 1])
        with patch.dict(sys.modules, {"serial": serial}):
            controller.connect()
            with self.assertRaises(FakeTimeout):
                controller.open_channel(1)
        self.assertEqual(self.sent(wire), [b"\x6f", b"\x01"])
        self.assertFalse(controller.state_known)
        self.assertFalse(controller.startup_recovered)
        controller.shutdown()
        self.assertEqual(self.sent(wire), [b"\x6f", b"\x01", b"\x6f"])

    def test_simulation_does_not_import_serial_or_add_real_startup_delay(self):
        waits = []
        controller = ValveController(False, now=lambda: 0, wait=waits.append)
        with patch.dict(sys.modules, {"serial": None}):
            controller.connect()
        self.addCleanup(controller.shutdown)
        self.assertEqual(waits, [.1])
        self.assertFalse(controller.startup_recovered)
        self.assertEqual(controller.startup_all_close_attempts, 1)


if __name__ == "__main__":
    unittest.main()
