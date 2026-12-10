# 01 — Kiến trúc, luồng công việc và giao thức

**Nguồn chính:** [`lab.py`](../IOT_server_docker/companion-lab/lab.py) · [`MqttTransport.cpp`](../ESP32-khung-code/final-code/MqttTransport.cpp) · [`flows.armbian.json`](../IOT_server_docker/companion-lab/flows.armbian.json) · `MIU_SYSTEM_DESIGN.md` · [`compose.armbian.yaml`](../IOT_server_docker/companion-lab/compose.armbian.yaml)

## 1. Mục tiêu và phạm vi

Miu là hệ thống IoT nội bộ, ưu tiên LAN, gồm một board ESP32 Companion thật và một gateway Python. Thiết kế tách rõ ba đường:

- **MQTT** chỉ mang trạng thái thiết bị và lệnh điều khiển.
- **HTTP** mang audio hai chiều giữa ESP32 và gateway.
- **Groq/VieNeu** chỉ chạy ở backend; khóa Groq không đi xuống trình duyệt hay thiết bị.

Một board ESP32 đảm nhiệm hai **vai trò logic**:

| Vai trò | Năng lực |
| --- | --- |
| `miu-body-01` | OLED, servo pan/tilt, mic, loa, trạng thái chung, nút D4 |
| `room-01` | DHT11, IR thu/phát, học/phát mã |

Trong firmware hiện tại, DHT11 và IR **vẫn nằm trên cùng board** với Body; không có board Room thứ hai. Khi nhận request đúng topic Room, Node-RED chuyển command về danh tính vật lý `miu-body-01`. Đường HTTP Room đang lệch với allowlist của flow; xem [kết quả audit](08-dna-quyet-dinh-va-rui-ro.md#2-điểm-lệch-đã-xác-minh-từ-bản-dna).

## 2. Sơ đồ tổng thể

### 2.1. Môi trường lab Windows/WSL

```text
Trình duyệt (localhost/LAN)
   │ HTTP dashboard :8091
   ▼
Gateway Python (container web)
   ├── SQLite + Fernet key (volume telemetry_data)
   ├── Groq STT/chat (key mã hóa trong SQLite)
   ├── VieNeu TTS (profile voice, container riêng)
   └── MQTT client
         │
         ▼
   Mosquitto lab ─── Node-RED lab ─── ESP32 thật
     :1883             :1891             │
     allow_anonymous   flow lab + live    ├── OLED, servo, mic, loa
                                           ├── DHT11, IR
                                           └── HTTP audio tới web :8091
```

- Web Windows bind `0.0.0.0:8091:8000`.
- Node-RED lab chỉ bind `127.0.0.1:1891`.
- Broker lab dùng `mosquitto.conf` cho phép ẩn danh; **chỉ dùng cho lab**, không dùng cho LAN thật.
- ESP32 trong giai đoạn Windows dùng hotspot `Miu-IoT`; địa chỉ server nhìn từ hotspot là `192.168.137.1`.

Nguồn: [`compose.yaml`](../IOT_server_docker/companion-lab/compose.yaml), [`mosquitto.conf`](../IOT_server_docker/companion-lab/mosquitto.conf), [`companion-lab/README.md`](../IOT_server_docker/companion-lab/README.md).

### 2.2. Môi trường Armbian/AP

```text
Internet / mạng nhà
        │
     eth0                (quản trị, SSH, default route)
        │
Armbian X96 Max+ ARM64
  ├── Docker network smartroom
  │     ├── Mosquitto xác thực :1883
  │     ├── Node-RED :1880
  │     └── miu-armbian-web (web Miu)
  ├── tts (VieNeu) — chỉ trong mạng nội bộ Compose, không publish cổng
  └── wlan0 AP: miu-gateway 192.168.50.1/24
        │ DHCP 192.168.50.10–254, 60m (dnsmasq thực tế)
        ▼
   ESP32 / laptop / điện thoại
```

- Web chỉ publish `192.168.50.1:8091:8000`; không bind `0.0.0.0`, không mở ra Internet. Tailscale `IP Tailscale của máy chủ, cổng 22` mở cho SSH; `:8091` đóng/không bind trên Tailscale.
- Web tham gia cả mạng `default` (để gọi `tts`) và mạng ngoài `smartroom` (để gọi broker).
- VieNeu **internal only**: không có `ports:`, chỉ web gọi `http://tts:8001`.
- AP do NetworkManager quản lý; tiến trình dnsmasq thực tế cấp DHCP `.10–.254`, lease `60m` và listen `192.168.50.1`; `autoconnect=off` tại bàn giao.

Nguồn: [`compose.armbian.yaml`](../IOT_server_docker/companion-lab/compose.armbian.yaml), [`ARMBIAN_MIU_WIFI_AP.md`](06-trien-khai-van-hanh-khoi-phuc.md), kế hoạch [`2026-12-11-miu-armbian-cutover.md`](06-trien-khai-van-hanh-khoi-phuc.md).

## 3. Thành phần và trách nhiệm

| Thành phần | Trách nhiệm | Không làm |
| --- | --- | --- |
| ESP32 firmware | Đọc DHT11, vẽ OLED, điều khiển servo, IR, thu/phát audio, MQTT state/result, provisioning Wi‑Fi | Không gọi Groq, không giữ khóa Groq, không tự phát IR khi chưa có lệnh |
| Gateway web | API, xác thực, SQLite, gọi Groq, điều phối VieNeu, MQTT client, phục vụ dashboard | Không lưu audio thô lâu dài; không trả khóa Groq về trình duyệt |
| Mosquitto | Broker có xác thực, ACL theo tài khoản | Không cho anonymous trên Armbian |
| Node-RED | Kiểm tra hạn/allowlist, chuyển request thành command, chuyển state DHT hợp lệ thành ingest | Không tự tạo lệnh thiết bị ngoài request; không thay đổi flow cũ khi thêm flow Miu |
| VieNeu | Tổng hợp WAV tiếng Việt từ văn bản, một job tại một thời điểm | Không publish cổng ra ngoài; không giữ khóa Groq |
| Dashboard | Hiển thị số đo thật, lịch sử, điều khiển, chat, CSV | Không trộn dữ liệu lab với live, không hiển thị số giả khi thiếu mẫu |

## 4. Các luồng công việc chính

### 4.1. DHT11: từ cảm biến tới biểu đồ và CSV

```text
ESP32 DHT11 (GPIO13)
  │ đọc tối đa 1 lần/2 giây, cache + quality
  ▼
MQTT state: miu/v1/live/miu-body-01/state  (2 giây/lần)
  │ v=1, device_id, source=live, boot_id, uptime_ms,
  │ dht.quality=valid|stale|no-data, sampled_uptime_ms
  ▼
Node-RED "Validate DHT11"
  │ bỏ retain, sai schema, sai source, tuổi >= 7000 ms
  ▼
MQTT ingest: miu/v1/live/miu-body-01/ingest
  ▼
Gateway (miu-web) nhận ingest
  │ kiểm tra lại schema/tuổi; tính sampled_ms = received_ms - age
  ▼
SQLite bảng samples (live/valid)
  │ tối đa 1 mẫu/60 giây/thiết bị; giữ 396 ngày
  ├── GET /api/v1/telemetry/live/miu-body-01/series
  ├── GET /api/v1/telemetry/live/miu-body-01/export.csv
  └── Dashboard SVG + CSV
```

Điểm quan trọng:

- **Hai lớp kiểm tra độc lập:** Node-RED và gateway đều kiểm tra tuổi mẫu. Gateway không tin dữ liệu chỉ vì đã qua Node-RED.
- **Không trộn nguồn:** `environment=live` bắt buộc `quality=valid`; `environment=lab` bắt buộc `quality=synthetic`.
- **Không nội suy:** biểu đồ nối các điểm thật; khoảng trống làm đứt đoạn.
- **Tuổi mẫu:** firmware coi DHT còn mới dưới 7 giây; dashboard coi thiết bị offline nếu quá 7 giây không có heartbeat.
- **Ghi giảm tải thẻ SD:** tối đa một mẫu mỗi 60 giây mỗi thiết bị.

Nguồn: [`MqttTransport.cpp`](../ESP32-khung-code/final-code/MqttTransport.cpp), [`telemetry_store.py`](../IOT_server_docker/companion-lab/telemetry_store.py), [`flows.armbian.json`](../IOT_server_docker/companion-lab/flows.armbian.json), [`dashboard.js`](../IOT_server_docker/companion-lab/web/dashboard.js).

### 4.2. Lệnh điều khiển: browser → ESP32 → xác nhận

```text
Browser
  │ POST /api/v1/devices/miu-body-01/commands {action, params}
  ▼
Gateway
  │ tạo envelope v=1, id, sent_ms, expires_ms (<= 10 giây)
  │ publish request QoS 1, không retain
  ▼
Mosquitto
  ▼
Node-RED
  │ kiểm tra retain, v, id, expires_ms > Date.now()
  │ allowlist theo device_id + action
  │ publish routed + command
  ▼
ESP32
  │ kiểm tra v, device_id, id, cặp sent/expires <= 10 giây
  │ chống trùng id gần nhất; thực thi; publish result
  ▼
Gateway nhận routed + result
  │ 200 applied / 409 rejected / 504 unconfirmed / 503 offline
  ▼
Browser chỉ báo "đã áp dụng" sau result
```

- `routed` chỉ có nghĩa Node-RED đã chuyển, **không** có nghĩa thiết bị đã thực thi.
- Sơ đồ trên minh họa request Body. Không suy rộng sang API Room: gateway hiện publish action Room vào topic request của Body và flow từ chối.
- Firmware không so sánh đồng hồ epoch với `millis()`; nó chỉ kiểm tra phong bì `sent_ms < expires_ms` và hiệu ≤ 10 giây. Việc hết hạn theo epoch do Node-RED/gateway quyết định.
- Lệnh trùng `id` trong cửa sổ gần nhất được trả lại kết quả đã lưu, không thực thi lần hai.
- Lệnh IR không tự retry sau timeout; thao tác IR thật cần xác nhận thủ công trên dashboard.

Nguồn: [`MqttTransport.cpp`](../ESP32-khung-code/final-code/MqttTransport.cpp), [`flows.armbian.json`](../IOT_server_docker/companion-lab/flows.armbian.json), [`lab.py`](../IOT_server_docker/companion-lab/lab.py).

### 4.3. D4: nút → HTTP → Groq → VieNeu → loa

```text
Nhấn D4 lần 1
  │ hủy lời đáp đang phát; phát start cue
  ▼
Mic I2S 16 kHz
  │ downsample 8 kHz, G.711 μ-law, tối đa 64.000 byte = 8 giây
  ▼
Nhấn D4 lần 2 (hoặc đủ 8 giây)
  │ dừng mic, phát stop cue, giao buffer cho worker HTTP
  ▼
POST /api/v1/audio/live/miu-body-01/recording
  │ Content-Type: audio/basic; 2.800–64.000 byte
  ▼
Gateway: decode μ-law → PCM16 8 kHz → kiểm tra độ dài/im lặng
  │ Groq Whisper STT → transcript
  │ nếu hỏi DHT: trả lời trực tiếp từ mẫu live mới nhất
  │ nếu hội thoại: Groq chat (GPT-OSS 120B)
  ▼
VieNeu TTS (WAV 24 kHz mono) → μ-law 16 kHz, tối đa 48.000 byte
  ▼
ESP32 poll GET /api/v1/audio/live/miu-body-01/device/reply/<32hex>
  │ 202 = chờ; 200 audio/basic = tải đủ; 503 = lỗi
  │ tải vào các khối 4 KiB, chỉ phát khi đủ và đúng session
  ▼
I2S TX 16 kHz → MAX98357A → loa 8 Ω
```

Các giới hạn cứng:

| Tham số | Giá trị | Nguồn |
| --- | --- | --- |
| Bản ghi tối đa | 64.000 byte μ-law 8 kHz (8 giây) | `MAX_LIVE_MULAW = 8000 * 8` |
| Bản ghi tối thiểu | 2.800 byte | `lab.py` |
| Lời đáp tối đa | 48.000 byte μ-law 16 kHz | `MAX_DEVICE_SPEECH_BYTES`, `ReplyAudio::kMaxBytes` |
| Lời đáp tối thiểu | 1.600 byte | `ReplyPolicy.h` |
| Poll lời đáp | tối đa 35 giây, nghỉ 600 ms | `ReplyPolicy.h` |
| Kết nối poll | tối đa 2,5 giây/lần | `ReplyPolicy.h` |
| Upload | connect 3 giây, đọc 4 giây | `VoiceRecorder.cpp` |
| Khối bộ đệm phát | 4 KiB/khối | `ReplyAudio.h` |

Không phát một phần nếu body thiếu; không phát session cũ; không phát khi đang nghe. Lỗi TTS trả `503`; firmware phát cue lỗi sau khi poll thất bại.

Nguồn: [`final-code.ino`](../ESP32-khung-code/final-code/final-code.ino), [`VoiceRecorder.cpp`](../ESP32-khung-code/final-code/VoiceRecorder.cpp), [`ReplyPlayer.cpp`](../ESP32-khung-code/final-code/ReplyPlayer.cpp), [`ReplyPolicy.h`](../ESP32-khung-code/final-code/ReplyPolicy.h), [`speech_codec.py`](../IOT_server_docker/companion-lab/speech_codec.py), [`voice.py`](../IOT_server_docker/companion-lab/voice.py).

### 4.4. Khởi động và provisioning

```text
Boot ESP32
  ├── nạp settings từ NVS (dht, mic, ir_rx, oled, ir_tx)
  ├── khởi tạo I2S TX trước, rồi I2S RX
  ├── quét I2C OLED 0x3C/0x3D
  ├── DHT11 GPIO13
  ├── nếu có cấu hình Wi‑Fi đã lưu: join như STA
  └── nếu không join được sau thời gian chờ: mở AP cấu hình Miu-Setup 192.168.4.1
```

- Provisioning web lưu SSID/mật khẩu Wi‑Fi, IPv4 broker, cổng, tài khoản/mật khẩu MQTT vào NVS namespace `miu_net`.
- DHCP là mặc định; static IP cần nhập đủ IP/gateway/subnet.
- Sau khi join mạng, thiết bị có mDNS `miu.local` (theo README firmware).
- Nút D4 vẫn hoạt động khi HTTP/TTS đang xử lý; lượt thu mới hủy bản phát cũ.

Nguồn: [`Provisioning.cpp`](../ESP32-khung-code/final-code/Provisioning.cpp), [`final-code/README.md`](../ESP32-khung-code/final-code/README.md).

## 5. Hợp đồng MQTT

### 5.1. Tiền tố và topic

Tiền tố live:

```text
miu/v1/live/miu-body-01/
miu/v1/live/room-01/        (vai trò logic, cùng board vật lý)
```

| Hậu tố | Chiều | Nội dung |
| --- | --- | --- |
| `request` | Gateway → broker | Envelope lệnh |
| `routed` | Node-RED → gateway | Xác nhận đã chuyển, kèm `node_red_at` |
| `command` | Node-RED → ESP32 | Lệnh đã qua allowlist/hạn |
| `result` | ESP32 → gateway | `applied`/`rejected`, `boot_id`, mã lỗi |
| `state` | ESP32 → gateway | Heartbeat + DHT + face + servo + audio + IR + capabilities |
| `ingest` | Node-RED → gateway | Chỉ DHT live hợp lệ mới được ghi SQLite |
| `availability` | ESP32 → broker | Last Will/online; gateway vẫn tính độ mới theo heartbeat |

Lab dùng tiền tố `smartroom/lab/companion/{miu-body-sim|room-sim}/...`; flow Armbian chỉ nhận `miu/v1/live/...`, không nhận node lab/simulator.

### 5.2. Envelope lệnh

Ví dụ (không chứa bí mật):

```json
{
  "v": 1,
  "device_id": "miu-body-01",
  "id": "6f1c2a9e",
  "action": "servo.set",
  "params": {"pan_angle": 80, "tilt_angle": 105},
  "sent_ms": 1765500000000,
  "expires_ms": 1765500005000
}
```

Quy tắc:

- `v` phải bằng `1`; `id` là chuỗi; `expires_ms > sent_ms`; hiệu tối đa 10 giây.
- `device_id` phải khớp topic và danh tính thiết bị.
- QoS 1, không retain cho request/command/result/routed.
- `state` được publish định kỳ 2 giây; `availability` retained để Last Will hoạt động.
- Gateway coi thiết bị offline sau 7 giây không có heartbeat.

### 5.3. Allowlist của Node-RED

Flow Armbian dùng một node function trung tâm:

| Thiết bị | Action được chuyển |
| --- | --- |
| `miu-body-01` | `face.set`, `servo.set`, `audio.error` |
| `room-01` | `dht.sample`, `ir.learn`, `ir.list`, `ir.replay` |

Node-RED từ chối request hết hạn, sai `device_id`, sai topic hoặc action ngoài allowlist. Với `room-01`, Node-RED chuyển command về `miu/v1/live/miu-body-01/command` vì chỉ có một board vật lý.

Nguồn: [`flows.armbian.json`](../IOT_server_docker/companion-lab/flows.armbian.json).

## 6. Hợp đồng HTTP

### 6.1. Bảng endpoint

| Method + path | Ai gọi | Xác thực | Nội dung |
| --- | --- | --- | --- |
| `POST /api/v1/auth/login` | Browser | Không | Trả session cookie + CSRF |
| `GET /api/v1/auth/session` | Browser | Cookie (nếu có) | `authenticated`, `csrf` |
| `POST /api/v1/auth/logout` | Browser | Cookie + CSRF | Hủy session |
| `POST /api/v1/auth/password` | Browser | Cookie + CSRF | Đổi mật khẩu, xóa mọi session |
| `POST /api/v1/audio/live/miu-body-01/recording` | ESP32 | **Không cookie** | Upload μ-law 8 kHz, 2.800–64.000 byte; `202` + `X-Miu-Session` |
| `GET /api/v1/audio/live/miu-body-01` | Dashboard | Có | Trạng thái phiên, transcript, reply, `speech_status` |
| `GET /api/v1/audio/live/miu-body-01/device/reply/<32hex>` | ESP32 | **Không cookie**, session 32 hex | `202` chờ, `200 audio/basic`, `503` lỗi |
| `GET /api/v1/telemetry/live/miu-body-01` | Dashboard | Có | Mẫu mới nhất + trạng thái fresh/stale/no-data |
| `GET /api/v1/telemetry/live/miu-body-01/series?period=hour\|day\|month` | Dashboard | Có | Chuỗi tổng hợp, tối đa 800 điểm |
| `GET /api/v1/telemetry/live/miu-body-01/export.csv?from_ms=&to_ms=` | Dashboard | Có | CSV UTF-8 BOM, tối đa 31 ngày |
| `GET /api/v1/devices` | Dashboard | Có | Danh sách vai trò/khả năng/online |
| `GET /api/v1/devices/{id}/state` | Dashboard | Có | Snapshot thiết bị |
| `POST /api/v1/devices/{id}/commands` | Dashboard | Có + CSRF | Gửi lệnh live |
| `GET /api/v1/settings/groq` | Dashboard | Có | Chỉ `configured: true/false` |
| `POST /api/v1/settings/groq` | Dashboard | Có + CSRF | Lưu khóa Groq đã mã hóa |
| `POST /api/chat` | Dashboard | Có + CSRF | Chat văn bản |
| `POST /api/transcribe` | Dashboard | Có + CSRF | STT cho mic trình duyệt |
| `POST /api/tts` | Dashboard | Có + CSRF | TTS cho giọng trình duyệt |

Ghi chú: endpoint ghi âm thiết bị và tải lời đáp **không yêu cầu cookie admin** — đây là giới hạn bảo mật đã biết, chỉ phù hợp LAN tin cậy. Endpoint ghi âm giới hạn kích thước/thời gian; endpoint reply dựa vào session 32 ký tự hex.

### 6.2. Mã trạng thái lệnh

| Mã | Ý nghĩa |
| --- | --- |
| `200 applied` | Thiết bị đã áp dụng, có `routed` + `result` |
| `400` | Lệnh/params không hợp lệ |
| `409 rejected` | Thiết bị từ chối |
| `503` | Gateway/thiết bị offline hoặc chưa cấu hình |
| `504 unconfirmed` | Chưa nhận đủ `routed` + `result` trong 5,5 giây |

Timeout **không** bảo đảm trạng thái chưa đổi; phải đọc lại `state` trước khi thao tác tiếp.

## 7. Ranh giới lab và live

| Khía cạnh | Lab Windows | Armbian/AP |
| --- | --- | --- |
| MQTT | Broker lab, `allow_anonymous true` | Broker xác thực, ACL |
| Topic | `smartroom/lab/companion/...` + live | Chỉ `miu/v1/live/...` |
| Web | `0.0.0.0:8091` | `192.168.50.1:8091` |
| Node-RED | `127.0.0.1:1891`, flow lab/live | `:1880`, flow Miu 1 tab và 6 node |
| Dữ liệu | Volume Windows/WSL | Volume riêng trên Armbian |
| Groq key | Trong SQLite/Fernet Windows | Đã nhập trên Armbian; không copy |
| Trạng thái | Đã có D4 thật, số đo DHT | D4/DHT/CSV + post-reset đã nghiệm thu; STT/TTS server-side đã có; Armbian reboot/AP autoconnect chưa thử |

Không dùng chung client ID MQTT giữa simulator và board thật; không bridge vòng lặp giữa topic cũ `smartroom/esp32_01/...` và topic live.

## 8. Trạng thái kiến trúc tại mốc bàn giao

- **Đã kiểm chứng (cutover):** web 8091 trên AP, Windows vào trực tiếp và đăng nhập/đọc state live, login/logout host, MQTT web, DHT live 29,8 °C/76 %RH (tuổi 528 ms), Node-RED nhận mẫu định kỳ và trả `routed` cho bản tin thử Room gửi trực tiếp qua MQTT, ACL, broker HUP, bổ sung 1 tab và 6 node (13 đối tượng cũ được giữ nguyên), D4 hai phiên (reply 48.000 byte phiên đầu; upload 38.400 byte/202, reply 32.000 byte/200 ~13 giây phiên hai), hour/day/month 9/1/1 điểm thật, CSV 5 dòng valid, Save Wi‑Fi + reset với boot ID `BOOT-A` → `BOOT-B`, MQTT/DHT mới sau reset, Groq chat, STT “Xin chào Miu.”, TTS server-side 48.000 byte/19,22 giây. DHCP AP thực tế: `.10–.254`, lease `60m`; SSH `:22` dùng được qua Tailscale, dashboard `:8091` không bind ở đó.
- **Đã kiểm chứng (repo):** hợp đồng topic/HTTP, giới hạn byte, kiểm tra tuổi mẫu, allowlist, kích thước buffer.
- **Chưa xác minh:** Armbian reboot/AP `autoconnect=off`, điện thoại/laptop khác, rollback Wi‑Fi, HTTPS và kiểm thử lặp/dài hạn.

Xem thêm chương [`03`](03-mqtt-nodered-va-http-audio.md) cho chi tiết DHT/Node-RED/audio và chương [`06`](06-trien-khai-van-hanh-khoi-phuc.md) cho vận hành.
