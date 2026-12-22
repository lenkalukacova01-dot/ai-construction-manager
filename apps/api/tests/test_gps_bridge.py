# ruff: noqa: E501
"""GPS most (tools/gps-bridge): dekódovanie Teltonika podľa príkladov z dokumentácie, TCP dialóg a MQTT správy."""
import asyncio
import importlib.util
import struct
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("gps_bridge", Path(__file__).resolve().parents[3] / "tools/gps-bridge/bridge.py")
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)

CODEC8 = bytes.fromhex("000000000000003608010000016B40D8EA30010000000000000000000000000000000105021503010101425E0F01F10000601A014E0000000000000000010000C7CF")
CODEC8E = bytes.fromhex("000000000000004A8E010000016B412CEE000100000000000000000000000000000000010005000100010100010011001D00010010015E2C880002000B0000"
                        "00003544C87A000E000000001DD7E06A00000100002994")
IMEI = bytes.fromhex("000F333536333037303432343431303133")


@pytest.mark.parametrize(("packet", "iso", "odo"), [(CODEC8, "2019-06-10T10:04:46+00:00", None), (CODEC8E, "2019-06-10T11:36:32+00:00", 22949.0)])
def test_documented_packets(packet, iso, odo):
    data = packet[8:-4]
    assert struct.unpack(">I", packet[4:8])[0] == len(data) and struct.unpack(">I", packet[-4:])[0] == bridge.crc16(data)
    rec = bridge.parse_avl(data)
    assert len(rec) == 1 and rec[0]["recorded_at"] == iso and not rec[0]["_fix"]
    assert rec[0].get("odometer_km") == (pytest.approx(odo, abs=1) if odo else None)
    with pytest.raises(bridge.PacketError):
        bridge.parse_avl(data[:20])


def _packet(lat: float, lng: float) -> bytes:
    rec = struct.pack(">QBiihHBH", 1_750_000_000_000, 0, int(lng * 1e7), int(lat * 1e7), 200, 90, 9, 52)
    io = struct.pack(">BB", 0, 3) + bytes([1, 239, 1]) + bytes([0]) + bytes([2, 16]) + struct.pack(">i", 125_430_200) + bytes([84]) + struct.pack(">i", 415) + bytes([0])
    data = b"\x08\x01" + rec + io + b"\x01"
    return struct.pack(">II", 0, len(data)) + data + struct.pack(">I", bridge.crc16(data))


class FakeSender:
    def __init__(self, results):
        self.results, self.sent = results, []

    async def send(self, device_id, positions):
        self.sent.append((device_id, positions))
        return self.results.pop(0)


async def test_tcp_dialog_acknowledges_only_after_store():
    sender = FakeSender([None, {"accepted": 1}])
    io_map = bridge.load_io_map('{"84": ["fuel_liters", 0.1]}')
    srv = await asyncio.start_server(lambda r, w: bridge.handle_device(r, w, sender, io_map), "127.0.0.1", 0)
    reader, writer = await asyncio.open_connection(*srv.sockets[0].getsockname()[:2])
    writer.write(IMEI)
    assert await reader.readexactly(1) == b"\x01"
    pkt = _packet(48.72, 21.25)
    writer.write(pkt)                       # aplikácia nedostupná → 0 potvrdených záznamov
    assert struct.unpack(">I", await reader.readexactly(4))[0] == 0
    writer.write(pkt[:-1] + bytes([pkt[-1] ^ 1]))   # poškodený prenos
    assert struct.unpack(">I", await reader.readexactly(4))[0] == 0
    writer.write(pkt)
    assert struct.unpack(">I", await reader.readexactly(4))[0] == 1
    writer.close()
    srv.close()
    dev, pos = sender.sent[-1]
    assert dev == "356307042441013" and len(sender.sent) == 2
    assert pos[0] == {"recorded_at": "2025-06-15T15:06:40+00:00", "lat": 48.72, "lng": 21.25, "heading": 90, "speed_kmh": 52, "odometer_km": 125430.2,
                      "ignition": True, "fuel_liters": 41.5}


async def test_tcp_rejects_bad_identity():
    srv = await asyncio.start_server(lambda r, w: bridge.handle_device(r, w, FakeSender([]), bridge.DEFAULT_IO), "127.0.0.1", 0)
    reader, writer = await asyncio.open_connection(*srv.sockets[0].getsockname()[:2])
    writer.write(b"\x00\x0f" + b"abcdefghijklmno")
    assert await reader.read() == b"\x00"
    writer.close()
    srv.close()


def test_mqtt_messages():
    assert bridge.mqtt_message("gps/AB12/position", b'{"lat": 1}', "gps/+/position") == ("AB12", [{"lat": 1}])
    assert bridge.mqtt_message("x", b'{"device_id": "D", "positions": [{"lat": 1}, {"lat": 2}]}', "x")[1] == [{"lat": 1}, {"lat": 2}]
    with pytest.raises(ValueError):
        bridge.mqtt_message("x", b'{"lat": 1}', "x")
    with pytest.raises(SystemExit):
        bridge.Sender("http://example.com/api", "t")
