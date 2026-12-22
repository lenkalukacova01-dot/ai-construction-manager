# GPS most (Teltonika TCP a MQTT)

Zariadenia, ktoré vedia HTTPS, a Traccar posielajú údaje priamo na `https://<aplikácia>/api/gps/ingest`. Most treba iba pre:

- **Teltonika** cez TCP (Codec 8 a Codec 8 Extended),
- **MQTT** broker (JSON správy, predvolená téma `gps/<id zariadenia>/position`).

Beží na vlastnom serveri s verejnou IP adresou, lebo Vercel nevie držať trvalé TCP ani MQTT spojenie.

## Spustenie

1. V aplikácii: Vozový park → GPS zariadenia → vytvorte bránu (typ TCP alebo MQTT) a skopírujte token.
2. Pridajte zariadenia s ich IMEI (pri MQTT s ID z témy) a priraďte ich k vozidlám.
3. Spustite most:

```bash
docker build -t acm-gps-bridge tools/gps-bridge
docker run -d --restart unless-stopped -p 5027:5027 \
  -e INGEST_URL=https://<aplikácia>/api/gps/ingest -e INGEST_TOKEN=gps_… -e TCP_PORT=5027 acm-gps-bridge
```

| Premenná | Význam |
|---|---|
| `INGEST_URL`, `INGEST_TOKEN` | adresa príjmu a token brány (povinné) |
| `TCP_PORT` | port pre Teltonika, napr. 5027 |
| `MQTT_HOST`, `MQTT_PORT` (8883), `MQTT_TOPIC`, `MQTT_USERNAME`, `MQTT_PASSWORD`, `MQTT_TLS` (1) | pripojenie na broker |
| `IO_MAP` | doplnenie IO prvkov podľa modelu, napr. `{"84":["fuel_liters",0.1]}`; polia: `fuel_liters`, `fuel_pct`, `engine_hours`, `odometer_km` |

Čísla IO prvkov pre palivo a motohodiny sa líšia podľa modelu a nastavenia CAN/OBD. Overte ich v dokumentácii zariadenia
([Teltonika Codec](https://wiki.teltonika-gps.com/view/Codec)). Predvolene sa čítajú iba 16 (tachometer v metroch), 239 (zapaľovanie) a 240 (pohyb).

Protokol Teltonika cez TCP nie je šifrovaný a zariadenie sa preukazuje iba číslom IMEI. Port preto otvorte iba pre APN alebo adresy
operátora a SIM karty používajte v súkromnom APN, ak je to možné.

## Traccar

```xml
<entry key='forward.enable'>true</entry>
<entry key='forward.type'>json</entry>
<entry key='forward.url'>https://&lt;aplikácia&gt;/api/gps/ingest</entry>
<entry key='forward.header'>Authorization: Bearer gps_…</entry>
<entry key='forward.retry.enable'>true</entry>
```
