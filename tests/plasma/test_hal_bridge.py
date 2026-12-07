"""Tests for hal_bridge.py — verify the bridge delegates correctly."""

from unittest.mock import patch

from monokrom.plasma.hal_bridge import HALBridge


class TestHALBridgeInit:
    def test_init_with_explicit_deps(self):
        mock_cnchal = MockCnchal()
        mock_mdi_fn = lambda x: None
        mock_cmd = MockCmd()
        bridge = HALBridge(cnchal=mock_cnchal, issue_mdi_fn=mock_mdi_fn, cmd=mock_cmd)
        assert bridge._cnchal is mock_cnchal
        assert bridge._issue_mdi is mock_mdi_fn
        assert bridge._cmd is mock_cmd

    def test_init_without_deps_allows_injection_later(self):
        # No lazy defaults — constructor is intentionally simple
        bridge = HALBridge()
        assert bridge._cnchal is None
        assert bridge._issue_mdi is None
        assert bridge._cmd is None


class MockCnchal:
    """A minimal mock that records set_p calls and returns stored values."""

    def __init__(self):
        self.pins = {}
        self.set_p_calls = []

    def get_value(self, pin_name):
        return self.pins.get(pin_name)

    def set_p(self, pin_name, value):
        self.pins[pin_name] = value
        self.set_p_calls.append((pin_name, value))


class MockCmd:
    def __init__(self):
        self.wait_complete_calls = 0

    def wait_complete(self):
        self.wait_complete_calls += 1


class FalsyMockCnchal(MockCnchal):
    """Valid dependency that must not be ignored just because it is falsy."""

    def __bool__(self):
        return False


class FalsyMockCmd(MockCmd):
    """Valid command dependency that must not be ignored."""

    def __bool__(self):
        return False


class FalsyMdi:
    """Valid callable dependency that must not be ignored."""

    def __init__(self):
        self.calls = []

    def __bool__(self):
        return False

    def __call__(self, gcode):
        self.calls.append(gcode)
        return True


class TestHALBridgeGetValue:
    def test_get_value_delegates_to_cnchal(self):
        cnchal = MockCnchal()
        cnchal.pins['axis.x.eoffset'] = 42
        bridge = HALBridge(cnchal=cnchal)
        assert bridge.get_value('axis.x.eoffset') == 42

    def test_get_value_returns_none_for_unknown_pin(self):
        cnchal = MockCnchal()
        bridge = HALBridge(cnchal=cnchal)
        result = bridge.get_value('nonexistent.pin')
        assert result is None

    def test_get_value_uses_falsy_injected_cnchal(self):
        cnchal = FalsyMockCnchal()
        cnchal.pins['axis.x.eoffset'] = 7
        bridge = HALBridge(cnchal=cnchal)
        assert bridge.get_value('axis.x.eoffset') == 7


class TestHALBridgeSetP:
    def test_set_p_delegates_to_cnchal(self):
        cnchal = MockCnchal()
        bridge = HALBridge(cnchal=cnchal)
        bridge.set_p('plasmac.x-offset', '100')
        assert cnchal.pins['plasmac.x-offset'] == '100'
        assert cnchal.set_p_calls == [('plasmac.x-offset', '100')]

    def test_set_p_uses_falsy_injected_cnchal(self):
        cnchal = FalsyMockCnchal()
        bridge = HALBridge(cnchal=cnchal)
        bridge.set_p('plasmac.x-offset', '25')
        assert cnchal.pins['plasmac.x-offset'] == '25'


class TestHALBridgeSendMdi:
    def test_send_mdi_delegates_to_issue_mdi(self):
        received = []

        def capture(gcode):
            received.append(gcode)

        bridge = HALBridge(issue_mdi_fn=capture)
        bridge.send_mdi('G0 X10 Y20')
        assert received == ['G0 X10 Y20']

    def test_send_mdi_uses_falsy_injected_callable(self):
        issue_mdi_fn = FalsyMdi()
        bridge = HALBridge(issue_mdi_fn=issue_mdi_fn)
        assert bridge.send_mdi('G0 X10 Y20') is True
        assert issue_mdi_fn.calls == ['G0 X10 Y20']


class TestHALBridgeWaitComplete:
    def test_wait_complete_calls_cmd(self):
        cmd = MockCmd()
        bridge = HALBridge(cmd=cmd)
        bridge.wait_complete()
        assert cmd.wait_complete_calls == 1

    def test_wait_complete_called_multiple_times(self):
        cmd = MockCmd()
        bridge = HALBridge(cmd=cmd)
        bridge.wait_complete()
        bridge.wait_complete()
        bridge.wait_complete()
        assert cmd.wait_complete_calls == 3

    def test_wait_complete_uses_falsy_injected_cmd(self):
        cmd = FalsyMockCmd()
        bridge = HALBridge(cmd=cmd)
        bridge.wait_complete()
        assert cmd.wait_complete_calls == 1

    def test_wait_complete_falls_back_to_default_cmd(self):
        cmd = MockCmd()
        with patch("monokrom.plasma.hal_bridge._default_cmd", return_value=cmd):
            HALBridge().wait_complete()
        assert cmd.wait_complete_calls == 1


class TestHALBridgeSetOffset:
    def test_set_offset_calls_set_p_with_correct_pin(self):
        cnchal = MockCnchal()
        bridge = HALBridge(cnchal=cnchal)
        bridge.set_offset('x', 123)
        assert cnchal.pins['axis.x.eoffset'] == '123'

    def test_set_offset_formats_as_string(self):
        cnchal = MockCnchal()
        bridge = HALBridge(cnchal=cnchal)
        bridge.set_offset('y', 45.678)
        assert cnchal.pins['axis.y.eoffset'] == '45.678'


class TestHALBridgeGetEoffset:
    def test_get_eoffset_calls_get_value_with_correct_pin(self):
        cnchal = MockCnchal()
        cnchal.pins['axis.z.eoffset'] = 99
        bridge = HALBridge(cnchal=cnchal)
        result = bridge.get_eoffset('z')
        assert result == 99


class TestHALBridgeSetOffsets:
    def test_set_offsets_resets_both(self):
        cnchal = MockCnchal()
        bridge = HALBridge(cnchal=cnchal)
        bridge.set_offsets(0, 0)
        assert cnchal.pins['plasmac.x-offset'] == '0'
        assert cnchal.pins['plasmac.y-offset'] == '0'

    def test_set_offsets_custom_values(self):
        cnchal = MockCnchal()
        bridge = HALBridge(cnchal=cnchal)
        bridge.set_offsets(50, -30)
        assert cnchal.pins['plasmac.x-offset'] == '50'
        assert cnchal.pins['plasmac.y-offset'] == '-30'

    def test_set_offsets_formats_integers(self):
        cnchal = MockCnchal()
        bridge = HALBridge(cnchal=cnchal)
        bridge.set_offsets(100, 200)
        assert cnchal.pins['plasmac.x-offset'] == '100'
        assert cnchal.pins['plasmac.y-offset'] == '200'


class TestHALBridgeCheckError:
    def test_check_error_returns_interpreter_errcode(self):
        mock_stat = MockStat()
        mock_status = MockStatus(mock_stat)

        with patch("qtpyvcp.plugins.getPlugin", return_value=mock_status):
            bridge = HALBridge()
            result = bridge.check_error()
            assert result == 0

    def test_check_error_returns_error_code(self):
        mock_stat = MockStat()
        mock_stat._errcode = 5
        mock_status = MockStatus(mock_stat)

        with patch("qtpyvcp.plugins.getPlugin", return_value=mock_status):
            bridge = HALBridge()
            result = bridge.check_error()
            assert result == 5


class TestHALBridgeSendMdiReturn:
    def test_send_mdi_returns_true_when_queued(self):
        bridge = HALBridge(issue_mdi_fn=lambda x: True)
        result = bridge.send_mdi('G0 X10 Y20')
        assert result is True

    def test_send_mdi_returns_false_when_not_ready(self):
        bridge = HALBridge(issue_mdi_fn=lambda x: False)
        result = bridge.send_mdi('G0 X10 Y20')
        assert result is False


class MockStat:
    """Mock LinuxCNC status object."""
    def __init__(self):
        self._errcode = 0

    def poll(self):
        pass

    @property
    def interpreter_errcode(self):
        return self._errcode


class MockStatus:
    """Mock status plugin."""
    def __init__(self, stat):
        self.stat = stat
