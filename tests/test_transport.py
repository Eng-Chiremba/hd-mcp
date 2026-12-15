import json
import threading

import pytest

from hd_mcp.transport import HardwareError, SerialTransport


class FakeSerial:
    def __init__(self, replies):
        self.replies = list(replies)
        self.writes = []
        self.is_open = True

    def write(self, data):
        self.writes.append(data)

    def read_until(self, *args):
        return self.replies.pop(0) if self.replies else b""

    def close(self):
        self.is_open = False


def transport(replies):
    result = SerialTransport.__new__(SerialTransport)
    result._serial = FakeSerial(replies)
    result._lock = threading.Lock()
    result._sequence = 0
    result._timeout = 0.01
    return result


def test_boot_messages_and_stale_ids_do_not_become_result():
    link = transport(
        [
            b"booting\n",
            b"[]\n",
            b'{"id":99,"ok":true,"data":{}}\n',
            b'{"id":1,"ok":true,"data":{"armed":false}}\n',
        ]
    )
    assert link.request("status") == {"armed": False}
    assert json.loads(link._serial.writes[0]) == {"id": 1, "cmd": "status"}


@pytest.mark.parametrize(
    "reply,match",
    [
        (b'{"id":1,"ok":false,"error":"latched"}\n', "latched"),
        (b'{"id":1,"ok":true,"data":[]}\n', "Invalid response"),
        (b"x" * 513, "Oversized"),
        (b'{"id":1', "Timed out"),
    ],
)
def test_bad_response_is_bounded_error(reply, match):
    with pytest.raises(HardwareError, match=match):
        transport([reply]).request("status")


def test_timeout_does_not_replay_motion():
    link = transport([])
    with pytest.raises(HardwareError, match="state is unknown"):
        link.request("motor", duty=0.1, duration_ms=100)
    assert len(link._serial.writes) == 1


def test_oversized_command_never_written():
    link = transport([])
    with pytest.raises(HardwareError, match="frame size"):
        link.request("x" * 513)
    assert not link._serial.writes
