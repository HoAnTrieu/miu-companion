# 03 — DHT11, MQTT/Node-RED và HTTP audio (D4, Groq, VieNeu)

**Nguồn chính:** [`lab.py`](../IOT_server_docker/companion-lab/lab.py) · [`telemetry_store.py`](../IOT_server_docker/companion-lab/telemetry_store.py) · [`flows.armbian.json`](../IOT_server_docker/companion-lab/flows.armbian.json) · [`flows.json`](../IOT_server_docker/companion-lab/flows.json) · [`MqttTransport.cpp`](../ESP32-khung-code/final-code/MqttTransport.cpp) · [`VoiceRecorder.cpp`](../ESP32-khung-code/final-code/VoiceRecorder.cpp) · [`ReplyPlayer.cpp`](../ESP32-khung-code/final-code/ReplyPlayer.cpp) · [`speech_codec.py`](../IOT_server_docker/companion-lab/speech_codec.py) · [`voice.py`](../IOT_server_docker/companion-lab/voice.py)

## 1. Đường DHT11 trên Armbian

### 1.1. Yêu cầu dữ liệu

DHT11 chỉ được ghi là dữ liệu thật khi đồng thời thỏa:

- `source = "live"`, `quality = "valid"`, `device_id = "miu-body-01"`.
- Nhiệt độ 0–50 °C; độ ẩm 10–95 %RH; loại NaN/∞.
- Có `boot_id` và cặp `uptime_ms`/`sampled_uptime_ms` hợp lệ.
- Tuổi mẫu `uptime_ms - sampled_uptime_ms < 7000` ms tại thời điểm Node-RED nhận.
- Message không phải retained.

Dữ liệu lab dùng `source = "mock"`, `quality = "synthetic"`; hai nguồn không được trộn trong cùng bảng.

### 1.2. Node-RED kiểm tra và chuyển ingest

Flow Armbian có một tab riêng với **6 node** dùng cấu hình broker đã có:

| Node | Vai trò |
| --- | --- |
| `mqtt-broker` (dùng lại) | Kết nối broker `mosquitto:1883`, protocol v4 |
| `ESP32 state` | Subscribe `miu/v1/live/miu-body-01/state`, QoS 1, JSON |
| `Validate DHT11` | Bỏ retain/sai schema/sai nguồn/mẫu cũ; đổi topic sang `ingest` |
| `Body request` | Subscribe `miu/v1/live/miu-body-01/request` |
| `Room request` | Subscribe `miu/v1/live/room-01/request` |
| `Route verified request` | Kiểm tra hạn, đúng topic, allowlist; tạo `routed` + `command` |
| `Miu live topics` | Publish QoS 1, không retain |

Đoạn kiểm tra DHT11 trong function:

```js
if (msg.retain || !s || s.v !== 1 || s.device_id !== 'miu-body-01' ||
    s.source !== 'live' || typeof s.boot_id !== 'string') return null;
const d = s.dht;
if (!d || d.quality !== 'valid' || !Number.isSafeInteger(s.uptime_ms) ||
    !Number.isSafeInteger(d.sampled_uptime_ms) || d.sampled_uptime_ms < 0 ||
    s.uptime_ms < d.sampled_uptime_ms || s.uptime_ms - d.sampled_uptime_ms >= 7000 ||
    !Number.isFinite(d.temperature_c) || !Number.isFinite(d.humidity_pct)) return null;
msg.topic = 'miu/v1/live/miu-body-01/ingest';
return msg;
```

Nguồn: [`flows.armbian.json`](../IOT_server_docker/companion-lab/flows.armbian.json).

### 1.3. Gateway kiểm tra lần hai

Gateway nhận `ingest` và **không tin tuyệt đối** vào Node-RED:

- Kiểm tra lại `v`, `device_id`, `source`, `dht.quality`.
- Tính `sample_ms = received_ms - age_ms`, không dùng đồng hồ ESP32 làm epoch.
- Gọi `record_sample("live", ..., "valid")`.
- `record_sample` từ chối nếu nguồn/chất lượng không khớp, giá trị ngoài khoảng hoặc metadata sai.
- Live ghi tối đa **1 mẫu/60 giây/thiết bị**; mẫu đến sớm hơn bị bỏ qua.
- Giữ **396 ngày** (13 tháng); xóa mẫu cũ theo `sampled_ms`.

Nguồn: [`telemetry_store.py`](../IOT_server_docker/companion-lab/telemetry_store.py).

### 1.4. Vì sao có hai lớp kiểm tra

- Node-RED có thể bị sửa flow hoặc nhận message lạ.
- Gateway có thể chạy với flow lab hoặc flow Armbian.
- Kiểm tra tuổi mẫu ở cả hai nơi giúp không ghi mẫu cũ sau khi ESP32 mất heartbeat.
- Không có nội suy: nếu không có mẫu mới, dashboard hiển thị `stale`/`no-data`, không kéo dài giá trị cũ.

## 2. Broker xác thực và ACL trên Armbian

### 2.1. Hiện trạng

- Broker hiện có của dự án `smartroom` vẫn được giữ; không thay bằng broker lab.
- Cấu hình broker nằm trong **`/srv/docker/smartroom/mosquitto/config`**.
- Cấu hình đã bổ sung tài khoản **`miu-web`** và **`miu_device`** cùng ACL giới hạn topic.
- Cấu hình được nạp lại bằng **SIGHUP**, không restart toàn bộ broker.
- Web dùng `miu-web`; ESP32 dự kiến dùng `miu_device` khi cutover Wi‑Fi.
- Node-RED dùng kết nối broker hiện có (không tạo broker mới).

Không có mật khẩu nào trong tài liệu này. File mật khẩu/secret nằm ngoài repo và không được sao chép vào tài liệu.

### 2.2. Quyền của các tài khoản sau cutover

| Tài khoản | Được publish | Được subscribe |
| --- | --- | --- |
| `miu-web` | `request` của `miu-body-01` và `room-01` | `state`, `ingest`, `routed`, `result` của `miu-body-01`; `routed`, `result` của `room-01` |
| `miu_device` | `state`, `result`, `availability` của thiết bị | `command` của chính thiết bị |
| Node-RED (tài khoản `smartroom` hiện có) | Giữ quyền cũ; flow Miu dùng `ingest`, `routed`, `command` | Giữ quyền cũ; flow Miu dùng `request`, `state` |

Đây là phạm vi tối thiểu để web không đọc/publish được topic ngoài vai trò của mình. Khi cutover, phải xác nhận tài khoản MQTT đang lưu trên ESP32 tương thích với ACL này; nếu không, dừng và thống nhất cách cấp quyền hoặc dùng `Miu-Setup`.

### 2.3. Nạp lại bằng HUP

Trình tự vận hành an toàn (không in secret):

```bash
cd /srv/docker/smartroom
# Sao lưu pre-image các file cấu hình thuộc phạm vi trước khi sửa.
# Sửa cấu hình trong mosquitto/config (không dán mật khẩu vào shell history).
docker kill -s HUP smartroom-mosquitto
docker logs --tail=50 smartroom-mosquitto
```

Kiểm tra sau HUP:

- Broker vẫn listen `1883`.
- Node-RED vẫn kết nối và nhận request/state.
- Web báo MQTT connected.
- Tài khoản ngoài phạm vi bị từ chối.

Nếu HUP không ăn cấu hình hoặc broker báo lỗi, dừng và khôi phục pre-image; không restart mù.

### 2.4. Đã kiểm chứng trong cutover

| Phép thử | Kết quả | Ghi chú |
| --- | --- | --- |
| Web kết nối broker bằng `miu-web` | Đạt | Web báo MQTT connected |
| Publish vào topic ngoài phạm vi của web | Bị từ chối | Xác nhận ACL có hiệu lực |
| Yêu cầu DHT thử trực tiếp qua MQTT | Đạt định tuyến | Publish đúng topic Room và nhận `routed`; không kiểm tra handler DHT |
| DHT state/ingest + SQLite | Đạt | 29,8 °C/76 %RH, tuổi 528 ms; hour/day/month 9/1/1 điểm, CSV 5 dòng valid |
| Save Wi‑Fi + reset ESP32 | Đạt | Boot ID `BOOT-A` → `BOOT-B`; MQTT/DHT mới sau reset |
| Broker nạp cấu hình bằng HUP | Đạt | Không thay thế broker/flow cũ |
| Node-RED thêm flow Miu | 1 tab và 6 node mới, 13 đối tượng cũ giữ nguyên | Không ghi đè toàn bộ |

**Chưa kiểm chứng:** Armbian reboot/AP `autoconnect=off`, điện thoại/laptop khác, rollback và kiểm thử lặp/dài hạn.

## 3. Node-RED: lab và Armbian

### 3.1. Flow lab

[`flows.json`](../IOT_server_docker/companion-lab/flows.json) chứa cả flow lab và các node live dùng trong giai đoạn Windows:

- Lab: `miu-body-sim`, `room-sim`, topic `smartroom/lab/companion/...`.
- Live: `miu/v1/live/miu-body-01/...`, validate DHT, route Body/Room.
- Debug trace để đối chiếu ID/ACK.

Flow lab cho phép simulator và ESP32 thật cùng tồn tại nhưng tách topic; không dùng chung client ID.

### 3.2. Flow Armbian

[`flows.armbian.json`](../IOT_server_docker/companion-lab/flows.armbian.json) chỉ chứa phần live tối thiểu:

- Không nhập node lab/simulator.
- Không ghi credential vào JSON; broker dùng tên `mosquitto` trong mạng Docker.
- ID flow được đặt tiền tố `miu-armbian-` để tránh xung đột với flow cũ.
- Chỉ một output publish cho cả `routed` và `command`; mỗi message có topic riêng.

Flow này được thiết kế để **bổ sung** vào Node-RED hiện có, không thay thế 13 đối tượng cũ.

### 3.3. Vì sao route Room về Body

`room-01` là vai trò logic của cùng board vật lý. Firmware chỉ nhận command có `device_id = miu-body-01`. Node-RED vì vậy:

- Với request `room-01`, tạo `routed` trên topic `room-01/routed`.
- Chuyển command vật lý sang `miu/v1/live/miu-body-01/command`, giữ nguyên `id`/`action`.

ESP32 đăng ký `miu-body-01/command`, không đăng ký `room-01/command`. Nhánh Room của flow đã được thử bằng MQTT trực tiếp. Gateway HTTP hiện publish yêu cầu Room sang `miu-body-01/request`, nơi allowlist không nhận action Room; firmware cũng không có handler MQTT cho `dht.sample`. Kết quả test định tuyến không phải xác nhận lệnh Room đã thực thi. DHT11 trên dashboard lấy mẫu từ ESP32 gửi định kỳ nên không phụ thuộc đường lệnh này.

## 4. HTTP audio: D4 end-to-end

### 4.1. Trạng thái phiên

Gateway giữ **một phiên audio gần nhất** cho `miu-body-01`:

| Trạng thái | Ý nghĩa |
| --- | --- |
| `waiting` | Chưa có bản ghi |
| `recording` | Dashboard quan sát thấy thiết bị đang thu (nếu có) |
| `processing` | Đã nhận upload, đang STT/chat/TTS |
| `processed` | Có transcript/reply; `speech_status` là `pending`/`ready`/`error` |
| `error` | Lỗi xử lý; có `error` |

- Mỗi lượt có `id` 32 hex; upload trả `X-Miu-Session`.
- Gateway chỉ giữ lời đáp của phiên mới nhất; phiên cũ trả `404`, không phát lại.
- Dashboard bỏ qua kết quả cũ khi mới tải trang (`firstLiveAudioPoll`), tránh tự đọc lại lượt trước.

### 4.2. Upload từ ESP32

```http
POST /api/v1/audio/live/miu-body-01/recording HTTP/1.1
Host: <broker-ip>
Content-Type: audio/basic
Content-Length: <bytes>
Connection: close
```

- Không cookie admin; chỉ giới hạn kích thước/thời gian.
- Body 2.800–64.000 byte μ-law 8 kHz.
- Gateway đặt timeout đọc 8 giây; body thiếu/không đủ trả `400`; quá hạn trả `408`.
- Thành công: `202` + `X-Miu-Session: <32 hex>` + JSON `{"status":"processing","id":"..."}`.
- Firmware chỉ chấp nhận `202` và session đúng 32 hex; nếu sai, giải phóng buffer, không tạo transcript giả.

### 4.3. Xử lý phía gateway

1. Decode G.711 μ-law → PCM16 8 kHz.
2. Chuẩn hóa DC/RMS; nếu RMS < 80 hoặc peak < 250 → `422` "âm thanh quá nhỏ/im lặng".
3. Nếu < 2.800 byte → `422` "quá ngắn hoặc vượt 8 giây".
4. Nếu chưa có Groq key → `error` "GROQ_API_KEY chưa được cấu hình."
5. Groq STT (`whisper-large-v3-turbo`) → transcript.
6. Nếu câu hỏi về nhiệt độ/độ ẩm và có mẫu live mới:
   - Trả lời trực tiếp từ mẫu DHT11, nêu rõ là số đo thật.
   - Tạo câu đọc ngắn: cả hai số, chỉ nhiệt độ hoặc chỉ độ ẩm tùy câu hỏi.
7. Nếu là lệnh servo rõ ràng: gửi `servo.set` qua live route, chờ kết quả.
8. Nếu là lệnh IR qua STT: **từ chối**, yêu cầu xác nhận thủ công trên dashboard để tránh phát nhầm.
9. Còn lại: Groq chat `openai/gpt-oss-120b`, kèm ngữ cảnh DHT nếu phù hợp.

Nguồn: [`lab.py`](../IOT_server_docker/companion-lab/lab.py).

### 4.4. TTS và giới hạn cho loa

- VieNeu chạy `v3nano`, tổng hợp WAV mono 24 kHz.
- Worker chỉ nhận **một job tại một thời điểm**; nếu bận trả `429`.
- Giới hạn text 1.000 ký tự; body tối đa 8 KiB; WAV tối đa 8 MiB.
- Web giữ **toàn văn** câu trả lời; loa chỉ đọc một đoạn ngắn:
  - Nếu là đọc số đo DHT: chọn câu ngắn ưu tiên đủ hai số.
  - Nếu câu trả lời dài: chọn tối đa hai câu trọn ý hoặc đoạn ≤ 72 ký tự.
  - Server có thể tăng tốc tối đa 20% để vừa 48.000 byte mà không cắt từ.
- `wav_to_mulaw_16k` chấp nhận WAV 16/24 kHz PCM16 mono, tối đa 20 giây; resample về 16 kHz; mã hóa μ-law.
- Nếu đoạn đọc vượt 48.000 byte, thử ứng viên ngắn hơn; nếu vẫn vượt, `speech_status = error`.
- Không phát một phần; không phát nếu body thiếu; không phát session cũ.

Nguồn: [`voice.py`](../IOT_server_docker/companion-lab/voice.py), [`speech_codec.py`](../IOT_server_docker/companion-lab/speech_codec.py), [`lab.py`](../IOT_server_docker/companion-lab/lab.py), [`ReplyPlayer.cpp`](../ESP32-khung-code/final-code/ReplyPlayer.cpp).

### 4.5. Tải và phát trên ESP32

- Firmware poll `GET /api/v1/audio/live/miu-body-01/device/reply/<32hex>` trong cửa sổ **35 giây**, nghỉ 600 ms.
- Mỗi lần connect tối đa 2,5 giây; nếu lỗi TCP thì thử lại trong cửa sổ.
- Chỉ nhận `200`, `Content-Type: audio/basic`, `Content-Length` 1.600–48.000.
- Tải vào các khối 4 KiB; nếu nhận thiếu, xóa buffer, không phát.
- Loop chính phát I²S 16 kHz; Serial ghi `playing <bytes> complete samples` và `reply finished`.
- Trên Armbian, D4 phiên đầu tải clip **48.000 byte HTTP 200**; phiên hai upload **38.400 byte → 202**, tải reply **32.000 byte HTTP 200 ~13 giây**. Người dùng nghe đủ hai số, kể cả sau reset. Chưa kiểm thử dài hạn.
- Nếu lỗi/không đủ, phát error cue; dashboard hiển thị `speech_status=error`.

### 4.6. Groq trên Windows và Armbian

- Backend gọi `https://api.groq.com/openai/v1/...` bằng TLS.
- Windows/WSL từng không kết nối trực tiếp được; khi đó dùng `windows_groq_relay.py` chỉ chuyển TLS tới `api.groq.com:443`, không cần Groq key.
- Relay chỉ nhận từ IP WSL đã chỉ định; sau reboot Windows phải mở lại.
- Trên Armbian **không dùng relay Windows**. Groq chat qua dashboard ARM đã đạt và dashboard STT đã chép mẫu WAV VieNeu thành **“Xin chào Miu.”**.
- Các phép thử trên chứng minh TLS/API/key hoạt động ở đường server-side; **không chứng minh loa ESP32**.

Nguồn: [`companion-lab/README.md`](../IOT_server_docker/companion-lab/README.md), [`windows_groq_relay.py`](../IOT_server_docker/companion-lab/windows_groq_relay.py), [`lab.py`](../IOT_server_docker/companion-lab/lab.py).

## 5. VieNeu trên ARM64

### 5.1. Trạng thái đã kiểm chứng

- VieNeu được chạy trên Armbian ARM64 (không phải WSL x86).
- Tổng hợp được mẫu WAV tiếng Việt **24 kHz**.
- Số đo ghi nhận: **3,35 giây** và **17,94 giây** (theo biên bản cutover; repo không có log chi tiết để tách rõ độ dài mẫu và thời gian tổng hợp).
- `generate_speech` trong web ARM đã gọi TTS và tạo **48.000 byte tương thích ESP32 trong 19,22 giây** với câu test cố định.
- Worker không publish cổng; chỉ web gọi `http://tts:8001` trong mạng Compose.
- Giới hạn 1 CPU, 768 MiB; model cache trong volume riêng.

### 5.2. Chưa kiểm chứng

- Chưa kiểm thử D4 dài hạn/nhiều lượt hơn; đã có hai phiên, một sau reset.
- Chưa đo độ trễ/RAM khi chạy đồng thời web + broker + Node-RED + TTS dưới tải hội thoại thật.
- Chưa xác nhận nút **Nghe thử** trên điện thoại/laptop khác; Windows đã vào dashboard trực tiếp và đọc state live.
- Chưa kiểm thử Armbian reboot/AP `autoconnect=off`, rollback và độ ổn định 30–60 phút.

Số đo WSL/x86 trong tài liệu cũ chỉ dùng để sàng lọc, không dùng dự báo ARM64.

## 6. Tổng hợp trạng thái DHT/MQTT/audio tại bàn giao

| Hạng mục | Trạng thái | Bằng chứng |
| --- | --- | --- |
| Broker xác thực + ACL | Đã cấu hình và kiểm tra | Cutover; topic ngoài phạm vi bị từ chối |
| Node-RED flow Miu | Đã thêm 1 tab và 6 node, giữ 13 đối tượng cũ | `flows.armbian.json`; biên bản cutover |
| DHT request route | Đã kiểm tra tuyến | Dùng MQTT trực tiếp đúng topic Room; DHT live được xác nhận độc lập qua mẫu định kỳ |
| DHT state/ingest trên Armbian | **Đã có** | 29,8 °C/76 %RH, tuổi 528 ms; mới sau reset |
| CSV/lịch sử Armbian | **Đã có mẫu** | hour/day/month 9/1/1 điểm; CSV 5 dòng valid |
| Web MQTT | Đã kết nối | Cutover |
| Save Wi‑Fi + reset ESP32 | **Đã xác minh** | Boot ID `BOOT-A` → `BOOT-B`; online lại sau reset |
| Groq STT/chat Armbian | **Đã kiểm chứng server-side** | Chat qua dashboard; STT “Xin chào Miu.” |
| VieNeu ARM | Đã tổng hợp mẫu + TTS server-side | WAV 24 kHz; `generate_speech` 48.000 byte/19,22 giây |
| D4 end-to-end Armbian | **Đã xác minh hai phiên** | Phiên đầu reply 48.000 byte; phiên sau upload 38.400 → reply 32.000 byte/200 ~13 giây |

## 7. Giới hạn bảo mật của đường audio

- `POST /recording` và `GET /device/reply/<session>` **không yêu cầu cookie admin**.
- Ghi âm chỉ giới hạn kích thước/thời gian; reply dựa vào session 32 hex.
- Đây là ingress LAN chưa xác thực thiết bị. Nếu LAN không còn tin cậy, cần device token hoặc mTLS.
- Dashboard HTTP không mã hóa; cookie chưa có `Secure`; micro trình duyệt chỉ cấp quyền trên `localhost`/HTTPS.
- Không mở `8091` ra Internet; không dùng lại broker anonymous của lab.
