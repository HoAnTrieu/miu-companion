# 07 — Kiểm thử, bằng chứng và các giới hạn còn lại

**Nguồn chính:** thư mục [`companion-lab/`](../IOT_server_docker/companion-lab/) · [GUI tests](../companion_control_gui/tests/test_serial_controller.py) · [`ESP32-khung-code/final-code/tests`](../ESP32-khung-code/final-code/tests) · `docs/miu-iot-report.md` · kế hoạch [`2026-12-11-miu-armbian-cutover.md`](06-trien-khai-van-hanh-khoi-phuc.md)

## 1. Phạm vi kiểm thử

Hệ thống có năm nhóm kiểm thử:

| Nhóm | Công cụ | Phạm vi |
| --- | --- | --- |
| Python backend | `unittest` | Auth/CSRF, telemetry, history, audio HTTP, MQTT config, codec, flow ingest, relay |
| JS dashboard | Node + browser | Logic chart/auth, live/stale, smoke desktop/mobile |
| Native C++ | `g++ -std=c++17` | Buffer lời đáp, policy, servo, reconnect, voice recorder |
| GUI Windows | `unittest` với cổng giả | Serial protocol, settings, Wi‑Fi command/status |
| Firmware | `arduino-cli compile -j 1` | Biên dịch, không thay thế kiểm thử phần cứng |

**90/90 là số bài Python**, không phải tổng số bài của toàn dự án. Các nhóm JS/C++/GUI có số lượng riêng.

## 2. Python backend: 90/90

Tại mốc cutover, bộ Python đạt **90/90**. Đếm theo tệp:

| Tệp | Số bài | Nội dung chính |
| --- | ---: | --- |
| [`test_lab.py`](../IOT_server_docker/companion-lab/test_lab.py) | 20 | API, trạng thái, lệnh, routing |
| [`test_live_audio_http.py`](../IOT_server_docker/companion-lab/test_live_audio_http.py) | 15 | Upload/reply audio live, byte/timeout |
| [`test_device.py`](../IOT_server_docker/companion-lab/test_device.py) | 9 | Thiết bị, capability, trạng thái |
| [`test_live_speech.py`](../IOT_server_docker/companion-lab/test_live_speech.py) | 7 | Speech/TTS live, giới hạn |
| [`test_telemetry_ingest.py`](../IOT_server_docker/companion-lab/test_telemetry_ingest.py) | 6 | Ingest DHT, nguồn/chất lượng |
| [`test_telemetry_store.py`](../IOT_server_docker/companion-lab/test_telemetry_store.py) | 6 | Schema, dedupe, retention, series |
| [`test_auth_store.py`](../IOT_server_docker/companion-lab/test_auth_store.py) | 4 | PBKDF2, session, Fernet |
| [`test_flow_ingest.py`](../IOT_server_docker/companion-lab/test_flow_ingest.py) | 4 | Flow/ingest |
| [`test_auth_http.py`](../IOT_server_docker/companion-lab/test_auth_http.py) | 3 | Login/CSRF/rate limit |
| [`test_history_http.py`](../IOT_server_docker/companion-lab/test_history_http.py) | 3 | Series/CSV route |
| [`test_history_series.py`](../IOT_server_docker/companion-lab/test_history_series.py) | 3 | Tổng hợp giờ/ngày/tháng |
| [`test_mqtt_config.py`](../IOT_server_docker/companion-lab/test_mqtt_config.py) | 3 | MQTT user/password file/live-only |
| [`test_speech_codec.py`](../IOT_server_docker/companion-lab/test_speech_codec.py) | 3 | WAV → μ-law |
| [`test_live_probe.py`](../IOT_server_docker/companion-lab/test_live_probe.py) | 2 | Probe broker |
| [`test_windows_groq_relay.py`](../IOT_server_docker/companion-lab/test_windows_groq_relay.py) | 2 | Relay TLS |
| [`test_tts_smoke.py`](../IOT_server_docker/companion-lab/test_tts_smoke.py) | 0 | Script smoke độc lập, không tự chạy |
| **Tổng** | **90** | |

### 2.1. Điểm đáng chú ý của bộ test

- `test_mqtt_config.py` xác nhận thứ tự `username_pw_set` trước `connect_async`, đúng tập topic live-only và không đổi hành vi lab khi không có auth.
- `test_live_audio_http.py` kiểm tra byte/timeout, session, body thiếu, content-type, âm thanh quá nhỏ.
- `test_telemetry_store.py` kiểm tra 1 mẫu/60 giây, retention 396 ngày, series bucket, CSV rỗng.
- `test_auth_http.py` kiểm tra CSRF/Origin/rate limit, kể cả request song song.
- `test_speech_codec.py` kiểm tra resample 24→16 kHz và giới hạn byte.

### 2.2. Cách chạy

```bash
cd IOT_server_docker/companion-lab
python -m unittest -q
```

`test_tts_smoke.py` chỉ chạy khi worker TTS đang bật; không nằm trong `unittest discover`.

## 3. JS dashboard và browser

Các tệp:

- [`test_dashboard_auth.js`](../IOT_server_docker/companion-lab/test_dashboard_auth.js)
- [`test_dashboard_history.js`](../IOT_server_docker/companion-lab/test_dashboard_history.js)
- [`test_dashboard_live.js`](../IOT_server_docker/companion-lab/test_dashboard_live.js)
- [`test_dashboard_prod_readonly.js`](../IOT_server_docker/companion-lab/test_dashboard_prod_readonly.js)
- [`test_dashboard_smoke.js`](../IOT_server_docker/companion-lab/test_dashboard_smoke.js)
- [`test_dashboard_telemetry.js`](../IOT_server_docker/companion-lab/test_dashboard_telemetry.js)
- [`test_live_audio_dashboard.js`](../IOT_server_docker/companion-lab/test_live_audio_dashboard.js)

Đã có lúc chạy:

- Logic chart/auth và live/stale trên `8091`.
- Browser smoke desktop 1360 px/mobile 390 px trên instance tách biệt `8092` trước cutover; sau đó kiểm tra đăng nhập/live trên `8091`.
- Ảnh smoke lưu tạm `miu-desktop.png`, `miu-mobile.png`.

**Không chạy lại trong đợt tài liệu này.** Không dùng kết quả browser mock để thay thế bằng chứng thiết bị.

## 4. Native C++ và firmware

### 4.1. Native

Các tệp trong [`final-code/tests`](../ESP32-khung-code/final-code/tests):

| Tệp | Nội dung |
| --- | --- |
| [`reply_buffer_test.cpp`](../ESP32-khung-code/final-code/tests/reply_buffer_test.cpp) | Chia khối, giới hạn 48.000 byte |
| [`reply_policy_test.cpp`](../ESP32-khung-code/final-code/tests/reply_policy_test.cpp) | Body/session/poll |
| [`reply_audio_test.cpp`](../ESP32-khung-code/final-code/tests/reply_audio_test.cpp) | Bộ đệm lời đáp |
| [`servo_step_test.cpp`](../ESP32-khung-code/final-code/tests/servo_step_test.cpp) | 1°/25 ms, 60–120° |
| [`voice_recorder_test.cpp`](../ESP32-khung-code/final-code/tests/voice_recorder_test.cpp) | Vòng đời recorder |
| [`network_reconnect_policy_test.cpp`](../ESP32-khung-code/final-code/tests/network_reconnect_policy_test.cpp) | Không reconnect khi nghe/upload |

Báo cáo ghi **6/6 đạt**. Một số mốc trước chỉ có 5 bài; con số thay đổi khi thêm test, không phải mâu thuẫn.

Ngoài ra có test Python cho policy firmware:

- [`ir_explicit_only_test.py`](../ESP32-khung-code/final-code/tests/ir_explicit_only_test.py)
- [`voice_recorder_lifecycle_test.py`](../ESP32-khung-code/final-code/tests/voice_recorder_lifecycle_test.py)

### 4.2. Biên dịch firmware

```bash
arduino-cli compile -j 1 --fqbn esp32:esp32:esp32 --warnings none ESP32-khung-code/final-code
```

Kết quả gần nhất: **thành công**, flash khoảng 94%, static RAM 18%. Biên dịch không chứng minh phần cứng, audio hay mạng hoạt động.

### 4.3. Flash

- Tám lần flash có xác nhận BOOT riêng; hash được xác minh.
- Một lần ban đầu sai boot mode `0x13`, không ghi flash.
- Không flash trong đợt Armbian.
- Mọi lần flash tiếp theo cần xác nhận BOOT mới.

## 5. GUI Windows

```powershell
cd companion_control_gui
py -m unittest discover -s tests -v
```

Theo kế hoạch COM: **15/15** test GUI và smoke Tk đạt; test dùng cổng giả. Các tệp chính:

- [`test_serial_controller.py`](../companion_control_gui/tests/test_serial_controller.py)
- [`test_servo_protocol.py`](../companion_control_gui/tests/test_servo_protocol.py)

Không chạy lại trong đợt tài liệu; không truy cập COM thật.

## 6. Kiểm chứng cutover Armbian

Đây là các phép thử **không nằm trong bộ unit test** và đã được ghi nhận trong đợt cutover (agent/người vận hành):

| Phép thử | Kết quả | Giới hạn |
| --- | --- | --- |
| SSH đúng máy | Đạt | X96 Max+ ARM64, qua `eth0` |
| AP/DHCP | Đạt | `miu-gateway`, `192.168.50.1/24`; dnsmasq `.10–.254`, 60m |
| Windows browser 8091 | Đạt | Vào trực tiếp `192.168.50.1:8091`, đăng nhập/đọc state live |
| Web 8091 từ host | Đạt | Host Armbian; không phải bằng chứng duy nhất |
| Login/logout | Đạt | HTTP |
| MQTT web | Đạt | Broker xác thực |
| ACL topic ngoài phạm vi | Bị từ chối | Đạt |
| Node-RED thêm 1 tab và 6 node, giữ 13 đối tượng cũ | Đạt | Không ghi đè |
| DHT route/state/ingest | Đạt trong phạm vi kiểm tra | MQTT trực tiếp xác nhận `routed` của nhánh Room; `state → ingest` xác nhận bằng mẫu định kỳ thật |
| DHT live | Đạt | 29,8 °C/76 %RH, tuổi 528 ms |
| Lịch sử/CSV | Đạt | Lần đầu 5 bucket/5 dòng; hour/day/month 9/1/1 điểm thật |
| D4/loa | Đạt hai phiên | Nghe đủ hai số; reply 48.000 byte phiên đầu, 32.000 byte/200 phiên sau |
| Save Wi‑Fi + reset | **Post-reset verified** | Boot ID `BOOT-A` → `BOOT-B`; MQTT/DHT mới sau reset |
| Broker HUP | Đạt | Không restart |
| VieNeu ARM mẫu | Đạt | WAV 24 kHz; hai mốc 3,35 s/17,94 s |
| Windows vào dashboard | Đạt | Trực tiếp `192.168.50.1:8091`; không cần tunnel |
| Tailscale | Đạt giới hạn | `IP Tailscale của máy chủ, cổng 22` SSH mở; `:8091` đóng/không bind |
| Groq chat/STT | Đạt server-side | Chat dashboard; STT “Xin chào Miu.” |
| TTS server-side | Đạt | `generate_speech` 48.000 byte/19,22 giây; D4 đã phát clip |
| Python | 90/90 | Tại cutover |

## 7. Giới hạn và việc còn lại

### 7.1. Chưa xác minh end-to-end

| # | Hạng mục | Mức độ | Bằng chứng cần có |
| ---: | --- | --- | --- |
| 1 | Điện thoại/laptop khác join AP và mở dashboard | Trung bình | Thiết bị khác join `miu-gateway`, đăng nhập, tải JS/CSS; Windows đã trực tiếp |
| 2 | Reboot Armbian toàn bộ (web/broker/TTS/AP) | Trung bình | Dịch vụ tự lên; AP `autoconnect=off` phải bật thủ công |
| 3 | D4 lặp/dài hạn sau reset | Trung bình | Nhiều lượt nghe đủ hai số; Serial `playing`/`reply finished` |
| 4 | Lịch sử/CSV dài hơn 9/1/1 điểm | Trung bình | Chạy qua nhiều chu kỳ 60 giây/ngày; kiểm tra retention |
| 5 | Độ trễ/RAM STT/chat/TTS dưới hội thoại thật | Trung bình | Log thời gian, không OOM; TTS 19,22 giây chỉ là mốc đầu |
| 6 | Ổn định upload D4/HTTP | Trung bình | Tỷ lệ thành công, không 408/cắt gói |
| 7 | Rollback Wi‑Fi Armbian | Cao | Thử có kiểm soát, quay lại hotspot/Windows |
| 8 | AP sau reboot Armbian | Trung bình | `autoconnect=off`; bật thủ công, kiểm tra DHCP |
| 9 | HTTPS + quyền micro trên điện thoại | Trung bình | Reverse proxy/cert, mic trình duyệt |
| 10 | Xác thực thiết bị cho endpoint audio | Trung bình | Device token/mTLS; hiện chỉ LAN |
| 11 | Firewall/Node-RED editor auth | Trung bình | Kiểm tra lại; khảo sát cũ ghi firewall chưa bật/adminAuth bị comment |
| 12 | Servo dòng/điện áp dài hạn | Trung bình | Đo tải, nhiệt, không brownout |
| 13 | IR AC ổn định | Thấp | Máy lạnh nhận lệnh; hiện chưa |
| 14 | Chuyển lịch sử Windows → Armbian | Thấp | Quy trình riêng, kiểm tra nguồn/khóa |
| 15 | Kiểm thử 30–60 phút mic/loa/SD/nhiệt | Trung bình | Log dài, không reset |
| 16 | Audio lặp sau reset/nhiều chu kỳ | Thấp | Đã có hai phiên; cần lặp dài hơn |

### 7.2. Giới hạn thiết kế

- HTTP, chưa HTTPS; cookie chưa `Secure`; micro trình duyệt chỉ trên localhost/HTTPS.
- Tài khoản demo yếu; phải đổi trước khi chia sẻ mạng.
- Endpoint ghi âm/reply không xác thực thiết bị.
- MQTT lab `allow_anonymous true`; không dùng cho LAN.
- Không có encoder servo; không thể khẳng định góc cơ khí.
- Giảm âm lượng PCM không thay thế nguồn servo đủ dòng.
- Không phải git repo; rollback dựa trên pre-image/backup, không có commit.
- VieNeu chỉ một job; giới hạn 1 CPU/768 MiB; số đo ARM mới là mẫu.

### 7.3. Rủi ro vận hành

- AP `autoconnect=off`: reboot Armbian có thể làm mất AP cho tới khi bật thủ công.
- Web bind IP AP: nếu AP đổi IP, port mapping không còn đúng.
- Broker HUP sai cấu hình có thể làm rơi client; luôn có pre-image.
- Node-RED import sai có thể ghi đè flow cũ; luôn import tab mới và backup.
- Volume Armbian tách biệt: không có lịch sử Windows; CSV mới sẽ trống cho tới khi có mẫu.
- Xóa nhầm file Fernet làm mất khả năng giải mã Groq key.

## 8. Đính chính các tuyên bố lịch sử

| Tuyên bố cũ | Đính chính |
| --- | --- |
| "AP Wi‑Fi Armbian chưa triển khai" | AP đã dựng trên X96 Max+; Windows đã vào trực tiếp `192.168.50.1:8091`; SSH dùng được qua Tailscale; Miu không bind `:8091` ở đó |
| "Máy N5 Max, Wi‑Fi RTL8822BS" | Máy hiện tại là AMedia X96 Max+; tài liệu N5 Max là khảo sát lịch sử/khác máy |
| "Chưa có ESP32 nào từng kết nối broker" | Sai với mốc hiện tại: ESP32 đã join broker Armbian, Save, reset; SQLite ghi boot ID `BOOT-A` → `BOOT-B` |
| "Loa chưa đọc được, không tính là đạt" | Trên Windows và Armbian, người dùng đã nghe đủ hai số; Armbian có hai phiên D4 |
| "Web/TTS chỉ chạy Windows/WSL" | Web đã chạy Armbian; TTS chạy nội bộ trên ARM; STT/TTS server-side đã đạt |
| "Groq/TTS chưa từng chạy trên Armbian" | Groq chat, STT “Xin chào Miu.” và TTS 48.000 byte/19,22 giây đã đạt; D4 đã phát clip qua loa |
| "D4, DHT live và CSV Armbian chưa xác minh" | DHT 29,8 °C/76 %RH (528 ms), D4 hai phiên, hour/day/month 9/1/1 điểm, CSV 5 dòng valid |
| "Wi‑Fi Armbian chưa lưu" | Đã Save qua COM6, reset; boot ID `BOOT-A` → `BOOT-B`; dashboard online lại. Armbian chưa reboot |
| "DHCP 192.168.50.100–200" | Hiện trạng là dnsmasq `--dhcp-range=192.168.50.10,192.168.50.254,60m`, listen `192.168.50.1`; hướng dẫn AP đã cập nhật theo dải thực tế |
| "Broker lab anonymous là đủ" | Chỉ lab; Armbian dùng xác thực + ACL |
| "90 bài kiểm thử là toàn bộ dự án" | 90 là Python; JS/C++/GUI/firmware có bộ riêng |

## 9. Điều kiện nghiệm thu đề xuất

Chỉ đánh dấu **cutover vận hành** hoàn tất khi tất cả đúng; nghiệm thu phần cứng/DHT/D4/post-reset đã đóng.

- [x] Windows client mở trực tiếp dashboard, đăng nhập/đọc state live; không cần tunnel.
- [ ] Điện thoại/laptop khác mở dashboard, đăng nhập.
- [x] ESP32 join AP, MQTT xác thực; post-reset verified với boot ID `BOOT-A` → `BOOT-B`.
- [x] DHT live hiện số thật; SQLite có mẫu; hour/day/month 9/1/1 điểm, CSV 5 dòng valid.
- [x] Groq key nhập trên Armbian; chat/STT server-side đã chạy.
- [x] D4 hai phiên; loa đọc đủ hai số; reply 48.000/32.000 byte.
- [x] TTS nội bộ tạo 48.000 byte; D4 đã phát clip; không publish cổng.
- [x] `WIFI_CONFIG saved`; Save qua COM6 + reset xác nhận.
- [x] Post-reset connectivity; DHT/MQTT tiếp tục sau reset.
- [ ] D4/CSV lặp/dài hạn; CSV qua nhiều ngày.
- [ ] Armbian reboot/AP `autoconnect=off`; kiểm tra AP tự lên.
- [ ] Rollback Wi‑Fi đã thử hoặc có kế hoạch được duyệt.
- [ ] Không có secret trong tài liệu/log.
- [ ] Các mục chưa xác minh trong chương này được cập nhật bằng bằng chứng mới, không chỉ bằng tuyên bố.

Ghi chú: nghiệm thu phần cứng/DHT/D4/post-reset và Windows client trực tiếp đã đạt; thiết bị khác, Armbian reboot/AP autoconnect, rollback và kiểm thử dài hạn vẫn quyết định.

## 10. Kiểm tra bộ tài liệu

Bộ tài liệu đã được kiểm tra:

- Chỉ có tệp `.md` trong `TAI_LIEU_BAO_CAO/`.
- `README.md` liên kết đúng bảy chương.
- Liên kết bằng chứng là đường dẫn tương đối và trỏ tới tệp tồn tại.
- Không chứa mật khẩu, khóa Groq, token hay nội dung file bí mật.
- Các mục chưa xác minh được ghi rõ, không diễn đạt như thành công.

## 11. Kết luận đóng tài liệu

Nghiệm thu phần cứng Armbian đã hoàn tất với chuỗi:

```text
DHT11 → ESP32 → MQTT → Node-RED ingest → SQLite → dashboard/CSV
D4 → HTTP upload → 202 → TTS/reply → HTTP 200 → loa ESP32
```

Bằng chứng đóng:

- DHT11 valid 29,8 °C/76 %RH, tuổi mẫu 528 ms; hour/day/month 9/1/1 điểm; CSV 5 dòng.
- Save Wi‑Fi qua COM6, reset ESP32; boot ID `BOOT-A` → `BOOT-B`.
- Sau reset: AP dashboard online, MQTT/DHT mới, nghe đủ hai số.
- D4 phiên đầu reply 48.000 byte/200; phiên hai upload 38.400 byte/202, reply 32.000 byte/200 ~13 giây.
- AP DHCP thực tế `.10–.254`, lease `60m`, dnsmasq listen `192.168.50.1`.
- Windows vào trực tiếp `192.168.50.1:8091`, đăng nhập/đọc state live; SSH dùng được qua Tailscale; Miu không bind `:8091` ở đó.
- Không thay đổi firmware; **Armbian không reboot**, AP `autoconnect=off`.

Các mục còn mở: điện thoại/laptop khác, Armbian reboot/AP tự lên, rollback, HTTPS và kiểm thử lặp/dài hạn.
