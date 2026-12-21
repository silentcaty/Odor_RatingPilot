"""Bounds and port selection tests. No physical devices are enumerated or opened."""
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from hardware import ValveController
import respiration_probe


class PhysicalChannelTests(unittest.TestCase):
    def test_simulated_air_and_odor_markers_keep_physical_channel_identity(self):
        with patch.dict(sys.modules, {"serial": None}):
            device = ValveController(wait=lambda _: None)
            markers = []
            device.marker_sink = markers.append
            device.connect()
            device.select_air(12)
            device.switch_channel(1)
            device.switch_channel(12)
            device.shutdown()
        self.assertEqual([(m["event"], m["channel"]) for m in markers],
                         [("all_close", None), ("open", 12), ("close", 12), ("open", 1),
                          ("close", 1), ("open", 12), ("close", 12)])
        self.assertEqual([event["command_hex"] for event in markers],
                         ["0x6F", "0x12", "0x32", "0x01", "0x21", "0x12", "0x32"])
        for event in markers[1:]:
            self.assertEqual(event["status"], "simulated")
            self.assertEqual(event["bytes_written"], 0)

    def test_invalid_requests_cannot_write_or_interrupt_air(self):
        wire = Mock()
        wire.write.return_value = 1
        with patch.dict(sys.modules, {"serial": SimpleNamespace(Serial=Mock(return_value=wire))}):
            for execute in (False, True):
                device = ValveController(execute, "MOCK_ONLY", wait=lambda _: None)
                device.connect()
                device.select_air(12)
                wire.reset_mock()
                invalid = [True, 1.0, "1", 0] + list(range(13, 25))
                for channel in invalid:
                    for action in (device.open_channel, device.close_channel, device.switch_channel):
                        with self.subTest(execute=execute, channel=channel, action=action.__name__):
                            with self.assertRaises(ValueError):
                                action(channel)
                            self.assertEqual(device.active_channel, 12)
                            wire.write.assert_not_called()
                device.shutdown()


class ReceiveOnlyTests(unittest.TestCase):
    def test_explicit_or_unique_matching_port_only(self):
        other = SimpleNamespace(vid=0, pid=0, device="COM11")
        meter = SimpleNamespace(vid=0x1A86, pid=0x55D3, device="COM9")
        self.assertEqual(respiration_probe.resolve_port(" COM7 ", []), "COM7")
        self.assertEqual(respiration_probe.resolve_port(None, [meter, other]), "COM9")
        for ports in ([], [other], [meter, meter]):
            with self.assertRaisesRegex(ValueError, "--port"):
                respiration_probe.resolve_port(None, ports)

    def test_missing_match_stops_probe_before_serial_or_output(self):
        serial = SimpleNamespace(Serial=Mock())
        tools = SimpleNamespace(list_ports=SimpleNamespace(comports=Mock(return_value=[])))
        with tempfile.TemporaryDirectory() as folder, \
                patch.dict(sys.modules, {"serial": serial, "serial.tools": tools}), \
                patch.object(respiration_probe, "ROOT", Path(folder)), redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                respiration_probe.main([])
            serial.Serial.assert_not_called()
            self.assertEqual(list(Path(folder).iterdir()), [])
