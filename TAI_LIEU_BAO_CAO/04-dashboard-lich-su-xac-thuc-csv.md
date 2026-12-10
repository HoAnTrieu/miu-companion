# 04 — Dashboard, lịch sử SQLite, xác thực, CSV và giao diện

**Nguồn chính:** [`web/index.html`](../IOT_server_docker/companion-lab/web/index.html) · [`web/app.js`](../IOT_server_docker/companion-lab/web/app.js) · [`web/dashboard.js`](../IOT_server_docker/companion-lab/web/dashboard.js) · [`web/auth.js`](../IOT_server_docker/companion-lab/web/auth.js) · [`web/style.css`](../IOT_server_docker/companion-lab/web/style.css) · [`auth_store.py`](../IOT_server_docker/companion-lab/auth_store.py) · [`telemetry_store.py`](../IOT_server_docker/companion-lab/telemetry_store.py) · [`lab.py`](../IOT_server_docker/companion-lab/lab.py)

## 1. Mô hình giao diện

Dashboard là một trang duy nhất, tiếng Việt, chặn toàn bộ nội dung sau màn đăng nhập.

```text
Đăng nhập
  └── Trang chính
        ├── Tab "Tổng quan"
        │     ├── Biểu đồ DHT11 1 giờ / 1 ngày / 30 ngày
        │     ├── Miu miniature (canvas 128×64) + trạng thái
        │     ├── Nói chuyện với Miu (chat/mic)
        │     ├── Thiết bị thật (online, DHT, IR, trace)
        │     └── Điều khiển servo/face thật
        └── Tab "Cài đặt & dữ liệu"
              ├── Đổi mật khẩu
              ├── Lưu Groq key
              ├── Chọn giọng VieNeu + nghe thử
              └── Tải CSV theo khoảng ngày
```

### 1.1. Thành phần chính

| Thành phần | Hành vi |
| --- | --- |
| Login gate | Chặn `#page`; đăng nhập thành công mới tải dữ liệu |
| Header | Trạng thái kết nối, nút đăng xuất |
| Tab | `Tổng quan` / `Cài đặt & dữ liệu`, có `aria-current` |
| History chart | SVG hai đường nhiệt độ/độ ẩm, chọn 1 giờ/1 ngày/30 ngày |
| Live readout | Chỉ hiện số khi ESP32 online và mẫu DHT còn mới |
| Chat | Gợi ý câu hỏi, mic trình duyệt, chép lời để sửa, đọc câu trả lời |
| Device bench | Face, servo 60–120°, trạng thái node, nhật ký truyền |
| Settings | Đổi mật khẩu, Groq key, giọng đọc, CSV |

### 1.2. Nguyên tắc hiển thị

- Không hiển thị dữ liệu giả lập trong giao diện live.
- Không nội suy giá trị khi mất mẫu; biểu đồ ngắt đoạn.
- Nhãn nguồn rõ: **DHT11 thật**, **ESP32 · Wi‑Fi**, `fresh`/`stale`/`no-data`.
- Không báo "đã áp dụng" trước khi có `result` từ thiết bị.
- Khi TTS lỗi, vẫn giữ toàn văn câu trả lời; không giả vờ loa đã đọc.
- Khi mở lại dashboard, không tự phát lại kết quả D4 cũ.

## 2. Xác thực và phiên

### 2.1. Tài khoản

- Một tài khoản admin cục bộ.
- Mật khẩu băm **PBKDF2-HMAC-SHA256, 600.000 vòng**, salt 16 byte riêng từng tài khoản.
- Tài khoản demo mặc định có mật khẩu yếu đã được ghi trong README cũ; **không phù hợp cho LAN chia sẻ**. Phải đổi trước khi cho người khác vào mạng.
- Mật khẩu mới tối thiểu **12 ký tự**; đổi mật khẩu xóa toàn bộ session.

### 2.2. Session và cookie

| Thuộc tính | Giá trị |
| --- | --- |
| Cookie | `miu_session` |
| Cờ | `HttpOnly`, `SameSite=Strict`, `Path=/`, `Max-Age=43200` |
| Thời hạn | 12 giờ |
| Token | 32 byte ngẫu nhiên; server chỉ lưu SHA-256 |
| CSRF | Token riêng, lưu cùng session |
| `Secure` | **Chưa có** vì lab chạy HTTP; phải thêm khi lên HTTPS |

### 2.3. Bảo vệ mutation

Mọi `POST` (trừ login và endpoint ghi âm thiết bị) yêu cầu:

1. Cookie session hợp lệ.
2. Header `X-CSRF-Token` khớp CSRF server.
3. `Origin` đúng `http://Host` hoặc `https://Host`.

Sai/thiếu → `403`; chưa đăng nhập → `401`.

### 2.4. Chống dò mật khẩu

- Giới hạn **5 lần/5 phút/IP**.
- Kiểm tra đồng thời có khóa để request song song không vượt hạn mức.
- Đăng nhập sai không tiết lộ tài khoản có tồn tại hay không (vẫn chạy KDF).

### 2.5. Khóa Groq

- Key chỉ được lưu qua dashboard hoặc biến môi trường.
- Key được mã hóa bằng **Fernet**; khóa Fernet nằm trong file riêng cạnh SQLite, quyền owner-only `0600`.
- API chỉ trả `configured: true/false`, không trả key.
- File khóa mặc định có tên dạng `miu.fernet-key` (suy ra từ đường dẫn SQLite).
- Sao lưu phải gồm **cả** SQLite và file khóa; mất một trong hai thì không giải mã được key.
- Không ghi key ra log/response/trang.

Nguồn: [`auth_store.py`](../IOT_server_docker/companion-lab/auth_store.py), [`auth.js`](../IOT_server_docker/companion-lab/web/auth.js).

## 3. SQLite: schema và lịch sử

### 3.1. Bảng `samples`

```sql
CREATE TABLE samples (
  environment TEXT NOT NULL,
  device_id TEXT NOT NULL,
  boot_id TEXT NOT NULL,
  sampled_ms INTEGER NOT NULL,
  temperature_c REAL NOT NULL,
  humidity_pct REAL NOT NULL,
  quality TEXT NOT NULL,
  PRIMARY KEY (environment, device_id, boot_id, sampled_ms)
);
```

- `environment` chỉ `lab` hoặc `live`.
- `quality` chỉ `synthetic` hoặc `valid`.
- Live bắt buộc `quality=valid`; lab bắt buộc `quality=synthetic`.
- Giá trị hợp lệ: 0–50 °C, 10–95 %RH.
- Khóa chính chống ghi trùng cùng mẫu.

### 3.2. Ghi mẫu và lưu trữ

- Live ghi tối đa **1 mẫu/60 giây/thiết bị**.
- Giữ **396 ngày** (13 tháng).
- Xóa mẫu cũ theo `sampled_ms` trong cùng giao dịch ghi.
- SQLite timeout 3 giây; không giữ kết nối lâu.

### 3.3. Đọc lịch sử

| Hàm/route | Giới hạn |
| --- | --- |
| `recent_samples` | Tối đa 100 dòng |
| `history` | Tối đa 31 ngày, 50.000 dòng |
| `series("hour")` | Cửa sổ 1 giờ, bucket 60 giây |
| `series("day")` | Cửa sổ 1 ngày, bucket 1 giờ |
| `series("month")` | Cửa sổ 30 ngày, bucket 1 ngày |
| Series trả về | Tối đa 800 điểm |

`series()` dùng `AVG()` theo bucket; không tạo điểm cho khoảng trống.

### 3.4. Độ mới của mẫu

Có hai ngưỡng khác nhau, cần phân biệt:

- **Live readout trên thiết bị:** dùng `uptime_ms - sampled_uptime_ms`; mẫu phải dưới **7 giây** và heartbeat dưới 7 giây.
- **Mẫu đã lưu gần nhất:** `latest_reading()` đánh dấu `fresh` nếu tuổi dưới **15 giây**, ngược lại `stale`.

Vì vậy một mẫu lưu có thể còn trong biểu đồ nhưng không còn được hiển thị như số đo trực tiếp.

## 4. API lịch sử và CSV

### 4.1. Chuỗi thời gian

```http
GET /api/v1/telemetry/live/miu-body-01/series?period=hour|day|month
```

Trả:

```json
{
  "source": "live",
  "period": "day",
  "points": [
    {"sampled_ms": 1765500000000, "temperature_c": 28.4, "humidity_pct": 64, "count": 1}
  ]
}
```

- Chỉ đọc `environment=live`.
- Có thể truyền `now_ms` để kiểm thử xác định.
- `period` sai/thiếu → mặc định `day`; giá trị lạ bị từ chối ở store.

### 4.2. CSV

```http
GET /api/v1/telemetry/live/miu-body-01/export.csv?from_ms=<ms>&to_ms=<ms>
```

- Chỉ đọc live.
- Khoảng tối đa 31 ngày; mặc định 1 ngày gần nhất nếu thiếu tham số.
- Header: `sampled_ms,temperature_c,humidity_pct,quality`.
- UTF-8 BOM (`utf-8-sig`) để Excel mở đúng tiếng Việt.
- Khoảng rỗng vẫn trả file hợp lệ (chỉ header).
- `Content-Disposition: attachment; filename="miu-dht11.csv"`.

Trên UI, người dùng chọn **Từ ngày/Đến ngày**; nếu thiếu hoặc quá 31 ngày, UI báo lỗi trước khi gọi server.

### 4.3. Bảo vệ dữ liệu

- Các route telemetry yêu cầu đăng nhập.
- Không có route public trả toàn bộ lịch sử.
- CSV không chứa transcript, audio hay khóa.

## 5. Biểu đồ và trạng thái giao diện

### 5.1. Biểu đồ SVG

[`dashboard.js`](../IOT_server_docker/companion-lab/web/dashboard.js) vẽ hai đường:

- Nhiệt độ: màu amber.
- Độ ẩm: màu seafoam/signal.

Cách tính:

- Trục X theo `sampled_ms`, chia đều theo khoảng thời gian thực.
- Trục Y theo min/max của từng chuỗi, có đệm 1 đơn vị.
- `lineSegments()` tạo đoạn mới nếu khoảng cách giữa hai điểm > 2 bucket, nên khoảng trống dữ liệu bị ngắt.
- Không nội suy, không làm mượt giả.

Khi không có điểm:

- Hiển thị "Chưa có mẫu DHT11 thật trong khoảng này."
- Không vẽ đường giả.

### 5.2. Nhãn và trạng thái

- `history-freshness`: "Mẫu lưu theo phút · ESP32 trực tuyến" hoặc "Mẫu lưu gần nhất · ESP32 ngoại tuyến".
- `live-status`: chỉ hiện số khi thiết bị online và mẫu mới.
- `transport`: mô tả MQTT/heartbeat; phân biệt "chưa từng nhận heartbeat" và "không gửi heartbeat N giây".
- `ai-mode`: "Groq · GPT-OSS 120B" hoặc "Chưa cấu hình Groq".

### 5.3. Điều khiển thiết bị

- Face: sáu biểu cảm.
- Servo: pan MG90S, tilt SG90, range 60–120°.
- Nút gửi chỉ báo kết quả sau `applied`/`rejected` từ thiết bị.
- Có cảnh báo nguồn servo 5 V riêng/GND chung.
- Không tự gửi lệnh servo khi mở trang/kết nối.

### 5.4. Chat và giọng nói

- Chat văn bản qua `/api/chat`.
- Mic trình duyệt qua `MediaRecorder`, gửi `/api/transcribe`.
- Nút **Chép lời để sửa** đưa transcript vào ô nhập.
- **Đọc câu trả lời** dùng `/api/tts`; nếu VieNeu lỗi, có thể fallback giọng trình duyệt.
- Nút dừng tiếng hủy request/audio hiện tại.
- D4 từ ESP32 được poll mỗi giây qua `/api/v1/audio/live/miu-body-01`; khi có kết quả mới, hiện transcript/reply và **không** tự đọc lại bằng trình duyệt (tránh đọc trùng).
- Khi `speech_status=ready`, UI chỉ báo giọng đọc đã sẵn sàng trên server; **không** tuyên bố loa ESP32 đã phát.

### 5.5. Cài đặt giọng

- Ba preset: Trúc Ly (mặc định), Mai Anh, Ái Hân.
- Lưu lựa chọn trong trình duyệt.
- **Nghe thử** gọi `/api/tts`; nếu worker TTS chưa bật, UI báo dùng giọng trình duyệt.
- Worker VieNeu là profile tùy chọn; không bật mặc định vì giới hạn CPU/RAM.

## 6. Thiết kế hình ảnh và khả năng tiếp cận

### 6.1. Hướng hình ảnh

- Nền tối, bảng điều khiển tối, điểm nhấn seafoam; số đo dùng amber.
- Miu là nhân vật nhỏ, biểu cảm; phần còn lại là công cụ, không dùng card giống nhau tràn lan.
- Chart và nhân vật là cặp biểu đạt chính; không gradient/trang trí thừa.
- Font hệ thống, không tải font ngoài (phù hợp AP offline).

Palette thực tế trong CSS: `--base`, `--panel`, `--line`, `--text`, `--muted`, `--signal`, `--gold`, `--alert`. CSS có lớp override cuối để chốt palette tối.

### 6.2. Responsive và accessibility

- Breakpoint **740 px**: main/stage/node-statuses chuyển một cột.
- `:focus-visible` có outline rõ.
- `prefers-reduced-motion: reduce` giảm animation.
- Nhãn form, `aria-label`, `role=status`, `aria-live` cho trace.
- Nút có `aria-pressed`/`aria-current` khi chọn tab/khoảng thời gian.
- Không phụ thuộc màu đơn thuần: trạng thái có chữ.

Nguồn: [`style.css`](../IOT_server_docker/companion-lab/web/style.css), [`index.html`](../IOT_server_docker/companion-lab/web/index.html).

## 7. Trạng thái triển khai dashboard

### 7.1. Đã kiểm chứng trên Armbian

- Web phục vụ tại `http://192.168.50.1:8091/`.
- HTTP từ **chính host Armbian** thành công.
- Đăng nhập và đăng xuất qua HTTP thành công.
- Trang được bind chỉ trên IP AP, không phải `0.0.0.0`.
- Web kết nối MQTT và API trả trạng thái tương ứng.
- Windows đã vào **trực tiếp** `http://192.168.50.1:8091/`, đăng nhập và đọc state live; không cần tunnel SSH.
- Dashboard chỉ publish tại IP AP; Tailscale `IP Tailscale của máy chủ, cổng 22` mở cho SSH nhưng `:8091` đóng/không bind.
- Groq chat qua dashboard ARM đạt; STT chép mẫu WAV VieNeu thành **“Xin chào Miu.”**.
- `generate_speech` trong web ARM gọi TTS và tạo **48.000 byte trong 19,22 giây** với câu test cố định.
- DHT11 live: **29,8 °C / 76 %RH**, tuổi mẫu **528 ms**.
- Lịch sử 1 giờ: **5 bucket** lần đầu; sau xác minh thứ hai, **hour/day/month trả 9/1/1 điểm thật**; CSV **5 dòng valid**.
- D4 phiên đầu: nghe đủ hai số qua loa ESP32; reply HTTP **48.000 byte, 200**.
- Người dùng **Save Wi‑Fi qua COM6** và reset ESP32; SQLite ghi hai boot ID thật **`BOOT-A` → `BOOT-B`**.
- Sau reset: dashboard AP online, MQTT/DHT mới; người dùng nghe đủ hai số sau reset.
- D4 phiên hai: upload **38.400 byte → 202**, reply **32.000 byte HTTP 200 ~13 giây**.
- **Armbian không bị reboot**; AP vẫn `autoconnect=off`.

### 7.2. Chưa xác minh

- Chưa mở dashboard bằng trình duyệt trên **điện thoại/laptop khác**; Windows đã vào trực tiếp AP và đọc state live.
- Chưa reboot Armbian/kiểm tra AP sau reboot; AP đang `autoconnect=off`.
- Chưa kiểm thử rollback Wi‑Fi trên máy thật.
- Chưa kiểm thử D4/CSV dài hạn 30–60 phút/nhiều ngày sau reset.
- Chưa kiểm tra mic trình duyệt trên điện thoại (cần HTTPS hoặc localhost).

### 7.3. Dữ liệu hiện có trên Armbian

Lượt thử phần cứng đã tạo dữ liệu thật:

- `state`/`ingest` live hoạt động; mẫu DHT11 hợp lệ 29,8 °C/76 %RH, tuổi 528 ms.
- Series 1 giờ có 5 bucket lần đầu; CSV 5 dòng valid; sau xác minh thứ hai, hour/day/month trả 9/1/1 điểm.
- SQLite ghi hai boot ID thật `BOOT-A` → `BOOT-B`, chứng minh reset và phiên mới.
- Sau reset, dashboard online, MQTT/DHT mới; `state`/ingest tiếp tục.
- Đây vẫn là cửa sổ ngắn, không phải bảo đảm retention 396 ngày hoặc CSV nhiều ngày.
- Armbian chưa reboot; chưa kiểm tra AP tự lên.
- Dashboard hiển thị số thật; không bịa số khi thiếu mẫu.

## 8. Vận hành dữ liệu và sao lưu

- SQLite mặc định: `/app/data/miu.sqlite3` trong container; volume `telemetry_data`.
- File khóa Fernet nằm cùng volume.
- Sao lưu định kỳ phải gồm cả hai; kiểm tra phục hồi bằng cách mở dashboard và xác nhận `configured` + lịch sử.
- Không copy SQLite/Fernet từ Windows sang Armbian; nếu cần chuyển lịch sử cũ, phải xin phạm vi riêng và có quy trình kiểm tra nguồn.
- Dữ liệu Armbian **tách biệt** với Windows; đây là lựa chọn có chủ đích để không mang secret/key cũ sang.

## 9. Giới hạn đã biết

- HTTP, chưa HTTPS; cookie chưa `Secure`.
- Tài khoản demo yếu; phải đổi.
- Endpoint audio thiết bị chưa xác thực thiết bị.
- Chưa có phân quyền nhiều người dùng.
- Chưa có audit log đầy đủ cho mọi thao tác quản trị.
- Chưa kiểm thử dài hạn với nhiều client đồng thời.
- Chưa có cơ chế chuyển lịch sử Windows → Armbian.
