"""Most pre GPS zariadenia, ktoré nevedia posielať HTTPS: Teltonika TCP (Codec 8 / 8 Extended) a MQTT.

Beží na vlastnom serveri (VPS, NAS, Raspberry Pi), lebo Vercel nevie držať otvorené TCP ani MQTT spojenie.
Údaje posiela do aplikácie na /api/gps/ingest s tokenom brány. Zariadeniu potvrdí prijatie až po uložení v aplikácii,
takže pri výpadku siete pošle zariadenie tie isté záznamy znova; opakovanie aplikácia rozpozná a nezdvojí.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import struct
import urllib.error
import urllib.request
from datetime import UTC, datetime
from typing import Any

log = logging.getLogger("gps-bridge")
MAX_PACKET = 64 * 1024


class PacketError(ValueError):
    pass


def crc16(data: bytes) -> int:
    """CRC-16/IBM (polynóm 0xA001), ako ho používa protokol Teltonika."""
    crc = 0
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


# Význam IO prvkov: id -> (pole aplikácie, násobok). 16, 239 a 240 platia pre bežné modely FMx; palivo a motohodiny závisia
# od modelu a nastavenia CAN/OBD, preto sa dopĺňajú v IO_MAP podľa dokumentácie konkrétneho zariadenia.
DEFAULT_IO: dict[int, tuple[str, float]] = {16: ("odometer_km", 0.001), 239: ("ignition", 1), 240: ("motion", 1)}


def load_io_map(raw: str | None) -> dict[int, tuple[str, float]]:
    out = dict(DEFAULT_IO)
    for k, v in (json.loads(raw) if raw else {}).items():
        out[int(k)] = (str(v[0]), float(v[1]))
    return out


def parse_avl(data: bytes, io_map: dict[int, tuple[str, float]] | None = None) -> list[dict[str, Any]]:
    """Dekóduje dátové pole AVL (od codec id po druhý počet záznamov) na záznamy pre aplikáciu."""
    io_map = io_map or DEFAULT_IO
    pos = 0

    def take(fmt: str) -> Any:
        nonlocal pos
        size = struct.calcsize(">" + fmt)
        if pos + size > len(data):
            raise PacketError("Paket je neúplný.")
        v = struct.unpack_from(">" + fmt, data, pos)[0]
        pos += size
        return v

    codec = take("B")
    if codec not in (0x08, 0x8E):
        raise PacketError(f"Nepodporovaný kodek 0x{codec:02X}.")
    ext = codec == 0x8E
    num = "H" if ext else "B"
    count, out = take("B"), []
    for _ in range(count):
        ts, _priority = take("Q"), take("B")
        lng, lat = take("i") / 1e7, take("i") / 1e7
        _alt, angle, sats, speed = take("h"), take("H"), take("B"), take("H")
        take(num)            # id udalosti
        take(num)            # celkový počet IO
        io: dict[int, int] = {}
        for fmt in ("b", "h", "i", "q"):
            for _ in range(take(num)):
                key = take(num)
                io[key] = take(fmt)
        if ext:
            for _ in range(take("H")):
                take("H")
                size = take("H")
                if pos + size > len(data):
                    raise PacketError("Paket je neúplný.")
                pos += size
        rec: dict[str, Any] = {"recorded_at": datetime.fromtimestamp(ts / 1000, UTC).isoformat(), "lat": lat, "lng": lng, "heading": angle}
        rec["speed_kmh"] = speed
        for key, (field, factor) in io_map.items():
            if key in io:
                rec[field] = bool(io[key]) if field in ("ignition", "motion") else round(io[key] * factor, 3)
        rec["_fix"] = sats > 0 and not (lat == 0 and lng == 0)
        out.append(rec)
    if take("B") != count:
        raise PacketError("Počet záznamov nesedí.")
    return out


class Sender:
    def __init__(self, url: str, token: str):
        if not url.startswith("https://") and not url.startswith(("http://localhost", "http://127.0.0.1")):
            raise SystemExit("INGEST_URL musí používať https://.")
        self.url, self.token = url, token

    def _post(self, body: bytes) -> dict[str, Any]:
        req = urllib.request.Request(self.url, data=body, method="POST",  # noqa: S310 – adresa je overená v konštruktore
                                     headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310
            return json.loads(r.read())

    async def send(self, device_id: str, positions: list[dict[str, Any]]) -> dict[str, Any] | None:
        """None = neuložené, zariadenie má poslať znova. Chyba 4xx okrem 401/408/429 sa opakovaním nenapraví."""
        body = json.dumps({"device_id": device_id, "positions": positions}).encode()
        try:
            return await asyncio.to_thread(self._post, body)
        except urllib.error.HTTPError as e:
            log.error("Aplikácia odmietla údaje %s: HTTP %s %s", device_id, e.code, e.read()[:300].decode(errors="replace"))
            return {} if 400 <= e.code < 500 and e.code not in (401, 403, 408, 429) else None
        except (OSError, ValueError) as e:
            log.warning("Aplikácia je nedostupná (%s), zariadenie pošle údaje znova.", e)
            return None


async def handle_device(reader: asyncio.StreamReader, writer: asyncio.StreamWriter, sender: Sender, io_map: dict[int, tuple[str, float]],
                        timeout: float = 600) -> None:
    peer = writer.get_extra_info("peername")
    imei = "?"
    try:
        size = struct.unpack(">H", await asyncio.wait_for(reader.readexactly(2), 30))[0]
        raw = await asyncio.wait_for(reader.readexactly(size), 30) if size == 15 else b""
        if not raw.isdigit():
            writer.write(b"\x00")
            await writer.drain()
            return
        imei = raw.decode()
        writer.write(b"\x01")
        await writer.drain()
        while True:
            head = await asyncio.wait_for(reader.readexactly(8), timeout)
            zero, length = struct.unpack(">II", head)
            if zero != 0 or not 0 < length <= MAX_PACKET:
                raise PacketError("Neplatná hlavička paketu.")
            data = await asyncio.wait_for(reader.readexactly(length), 60)
            crc = struct.unpack(">I", await asyncio.wait_for(reader.readexactly(4), 60))[0]
            if crc != crc16(data):
                log.warning("%s: chybný kontrolný súčet, žiadam opakovanie.", imei)
                writer.write(struct.pack(">I", 0))
                await writer.drain()
                continue
            records = parse_avl(data, io_map)
            good = [{k: v for k, v in r.items() if k != "_fix"} for r in records if r["_fix"]]
            res = await sender.send(imei, good) if good else {}
            writer.write(struct.pack(">I", len(records) if res is not None else 0))
            await writer.drain()
            log.info("%s: %s záznamov, výsledok %s", imei, len(records), res)
    except (asyncio.IncompleteReadError, TimeoutError, ConnectionError):
        pass
    except PacketError as e:
        log.warning("%s (%s): %s", imei, peer, e)
    finally:
        writer.close()


def mqtt_message(topic: str, payload: bytes, pattern: str) -> tuple[str, list[dict[str, Any]]]:
    """ID zariadenia je v JSON (device_id) alebo na mieste znaku + v téme, napr. gps/+/position."""
    body = json.loads(payload)
    items = body if isinstance(body, list) else body.get("positions", [body])
    device = body.get("device_id") if isinstance(body, dict) else None
    if not device:
        device = next((t for t, p in zip(topic.split("/"), pattern.split("/"), strict=False) if p == "+"), None)
    if not device or not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
        raise ValueError("Správa neobsahuje zariadenie alebo polohu.")
    return str(device), [{k: v for k, v in i.items() if k != "device_id"} for i in items]


def start_mqtt(sender: Sender, loop: asyncio.AbstractEventLoop) -> Any:
    import paho.mqtt.client as mqtt

    pattern = os.environ.get("MQTT_TOPIC", "gps/+/position")
    # QoS 1 + ručné potvrdenie: broker si správu ponechá, kým ju aplikácia neuloží.
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=os.environ.get("MQTT_CLIENT_ID", "acm-gps-bridge"),
                         clean_session=False, manual_ack=True)
    if os.environ.get("MQTT_USERNAME"):
        client.username_pw_set(os.environ["MQTT_USERNAME"], os.environ.get("MQTT_PASSWORD"))
    if os.environ.get("MQTT_TLS", "1") == "1":
        client.tls_set()

    async def forward(device: str, positions: list[dict[str, Any]], mid: int, qos: int) -> None:
        delay = 5
        while await sender.send(device, positions) is None:
            await asyncio.sleep(delay)
            delay = min(delay * 2, 300)
        client.ack(mid, qos)

    def on_message(_c: Any, _u: Any, msg: Any) -> None:
        try:
            device, positions = mqtt_message(msg.topic, msg.payload, pattern)
        except (ValueError, AttributeError) as e:
            log.warning("MQTT %s: %s", msg.topic, e)
            client.ack(msg.mid, msg.qos)
            return
        asyncio.run_coroutine_threadsafe(forward(device, positions, msg.mid, msg.qos), loop)

    client.on_connect = lambda c, *_: c.subscribe(pattern, qos=1)
    client.on_message = on_message
    client.connect_async(os.environ["MQTT_HOST"], int(os.environ.get("MQTT_PORT", "8883")))
    client.loop_start()
    log.info("MQTT: %s, téma %s", os.environ["MQTT_HOST"], pattern)
    return client


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    sender = Sender(os.environ["INGEST_URL"], os.environ["INGEST_TOKEN"])
    io_map = load_io_map(os.environ.get("IO_MAP"))
    tasks = []
    if os.environ.get("TCP_PORT"):
        server = await asyncio.start_server(lambda r, w: handle_device(r, w, sender, io_map), "0.0.0.0", int(os.environ["TCP_PORT"]))  # noqa: S104
        log.info("Teltonika TCP počúva na porte %s", os.environ["TCP_PORT"])
        tasks.append(server.serve_forever())
    if os.environ.get("MQTT_HOST"):
        start_mqtt(sender, asyncio.get_running_loop())
        tasks.append(asyncio.Event().wait())
    if not tasks:
        raise SystemExit("Nastavte TCP_PORT alebo MQTT_HOST.")
    await asyncio.gather(*tasks)


if __name__ == "__main__":
    asyncio.run(main())
