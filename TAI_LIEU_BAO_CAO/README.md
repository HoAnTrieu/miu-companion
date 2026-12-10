# Tài liệu kỹ thuật dự án Miu IoT

**Mốc biên soạn:** 2026-12-11, sau đợt chuyển dịch vụ lên Armbian.

**Phạm vi:** firmware ESP32, gateway Python, MQTT/Node-RED, dashboard, công cụ COM và vận hành Windows/Armbian.
**Đối tượng đọc:** người triển khai, người bảo trì và người nghiệm thu hệ thống

> Bộ tài liệu này chỉ dùng Markdown và chỉ nằm trong thư mục `TAI_LIEU_BAO_CAO/`. Mọi liên kết bằng chứng đều là đường dẫn tương đối tới mã nguồn, cấu hình, kế hoạch hoặc báo cáo trong repository. Không có giá trị mật khẩu, khóa Groq, token hay nội dung file bí mật nào trong tài liệu.

## 1. Tóm tắt điều hành

Miu là hệ thống IoT nội bộ gồm bốn phần:

| Phần | Vai trò | Trạng thái tại mốc |
| --- | --- | --- |
| ESP32 Companion | Đọc DHT11, OLED, hai servo, IR thu/phát, mic INMP441, loa MAX98357A, nút D4 | Chuỗi D4/DHT/CSV trên AP Armbian đã nghiệm thu; Save Wi‑Fi + reset đã xác minh qua hai boot ID; còn kiểm thử Armbian reboot/AP autoconnect và lặp dài hạn |
| Gateway Python | HTTP dashboard/API, xác thực, SQLite, Groq STT/chat, điều phối VieNeu, MQTT client | Image web đã triển khai trên Armbian; Groq chat/STT/TTS server-side đã kiểm chứng; SQLite có hai boot ID thật |
| MQTT + Node-RED | Đường trạng thái/lệnh; kiểm tra hạn, allowlist, chuyển DHT đã xác thực vào SQLite | Broker/Node-RED hiện có đã mở rộng; DHT live/ingest hoạt động trước và sau reset ESP32 |
| Dashboard | Một trang, hai tab; lịch sử DHT11, điều khiển thiết bị, chat, CSV | Phục vụ tại `http://192.168.50.1:8091/`; hour/day/month trả 9/1/1 điểm thật; CSV 5 dòng valid |

**Máy chủ đã nghiệm thu:** AMedia X96 Max+ chạy Armbian ARM64. Ethernet dùng để quản trị; AP riêng có gateway ví dụ `192.168.50.1/24`.

**Kết luận trạng thái:** nghiệm thu phần cứng Armbian (DHT → MQTT/Node-RED → SQLite → dashboard → D4/loa, kể cả sau reset) đã hoàn tất. Windows đã vào dashboard trực tiếp và đọc state live; các mục còn lại — điện thoại/laptop khác, reboot Armbian/AP `autoconnect=off`, HTTPS, rollback và kiểm thử lặp/dài hạn — chưa xác minh.

**Cập nhật cuối:** người dùng đã Save Wi‑Fi qua COM6 và reset ESP32; SQLite ghi hai boot ID thật **`BOOT-A` → `BOOT-B`**, dashboard AP online với MQTT/DHT mới sau reset, người dùng nghe đủ hai số sau reset. Hai phiên D4: phiên đầu reply **48.000 byte HTTP 200**; phiên sau upload **38.400 byte → 202**, reply **32.000 byte HTTP 200 trong ~13 giây**. **Armbian không bị reboot**; AP vẫn `autoconnect=off`.

### 1.1. Đã kiểm chứng trong đợt chuyển Armbian

Các mục dưới đây là kết quả do agent triển khai ghi nhận trực tiếp trên Armbian tại thời điểm cutover. Chúng không thay thế cho việc kiểm tra lại bằng trình duyệt trên thiết bị khác.

- SSH qua địa chỉ Ethernet quản trị đã cấu hình, xác nhận đúng máy AMedia X96 Max+ ARM64.
- AP `miu-gateway` phát tại `192.168.50.1/24`; DHCP thực tế `192.168.50.10–254`, lease `60m`, do tiến trình dnsmasq đang listen trên `192.168.50.1`.
- Web Miu chạy bằng Docker Compose tại `192.168.50.1:8091`, chỉ bind trên IP AP.
- Gọi HTTP dashboard **từ chính host Armbian** thành công; đăng nhập và đăng xuất qua HTTP thành công.
- Web kết nối được MQTT tới broker hiện có bằng tài khoản `miu-web`.
- Bản tin thử `dht.sample` gửi trực tiếp vào topic Room nhận `routed` từ Node‑RED. Riêng luồng mẫu định kỳ `state → ingest` cho số đo thật 29,8 °C/76 %RH.
- Thử publish bằng tài khoản web tới topic ngoài phạm vi và broker từ chối, xác nhận ACL có tác dụng.
- Broker được bổ sung tài khoản `miu-web` và `miu_device` với ACL giới hạn topic; cấu hình được nạp lại bằng SIGHUP, không thay thế broker.
- Node-RED được thêm 1 tab và 6 node; 13 đối tượng flow cũ được giữ nguyên.
- VieNeu trên ARM64 tạo đoạn WAV tiếng Việt 24 kHz dài 3,35 giây trong 17,94 giây.
- Dashboard ARM: **Windows đã vào trực tiếp** `http://192.168.50.1:8091/`, đăng nhập và đọc state live; **không cần tunnel SSH**. Tailscale `IP Tailscale của máy chủ, cổng 22` mở, nhưng `:8091` đóng/không bind ở đó.
- Dashboard chỉ publish tại địa chỉ AP `192.168.50.1:8091` theo phạm vi LAN; không bind `0.0.0.0`, không publish qua Tailscale/Internet.
- Groq chat qua dashboard ARM đạt; dashboard STT chép mẫu WAV VieNeu thành **“Xin chào Miu.”**.
- `generate_speech` trong web ARM gọi TTS và tạo **48.000 byte tương thích ESP32 trong 19,22 giây** với câu test cố định.
- Lượt thử phần cứng Armbian: ESP32 ở AP, server ghi mẫu DHT11 hợp lệ **29,8 °C / 76 %RH** với tuổi mẫu **528 ms**.
- D4 phiên đầu trên Armbian: người dùng nghe đủ **cả nhiệt độ và độ ẩm** qua loa ESP32; reply HTTP **48.000 byte, 200**.
- Người dùng đã **Save Wi‑Fi qua COM6** và **reset ESP32**. Armbian SQLite ghi hai boot ID thật liên tiếp **`BOOT-A` → `BOOT-B`**; dashboard AP online với MQTT/DHT mới sau reset; người dùng nghe đủ hai số **sau reset**.
- Phiên D4 thứ hai: upload đủ **38.400 byte → 202**, reply **32.000 byte HTTP 200 trong ~13 giây**.
- Lịch sử/CSV Armbian: lần đầu series 1 giờ **5 bucket**, CSV **5 dòng valid**; sau xác minh thứ hai, các endpoint **hour/day/month trả 9/1/1 điểm thật**.
- Không thay đổi firmware trong đợt này; không flash lại.
- **Armbian không bị reboot**; AP vẫn `autoconnect=off`.
- Bộ kiểm thử Python tại mốc cutover: **90/90 đạt**.

### 1.2. Chưa xác minh tại thời điểm bàn giao

Các mục sau **không được hiểu là đã thành công**. Chúng cần người vận hành có mặt, thiết bị thật hoặc quyết định cấu hình bền vững:

- Điện thoại/laptop khác chưa được kiểm tra; Windows đã vào trực tiếp `192.168.50.1:8091` và đọc state live.
- SSH quản trị dùng được qua Tailscale `IP Tailscale của máy chủ, cổng 22`; dashboard Miu `:8091` không bind vào IP Tailscale.
- Chưa reboot **Armbian** và chưa kiểm tra AP sau reboot; AP đang để `autoconnect=off`.
- Chưa kiểm thử rollback Wi‑Fi trên máy thật.
- Chưa kiểm thử D4/CSV lặp dài hạn (30–60 phút, nhiều ngày) sau reset.
- Chưa kiểm thử HTTPS, quyền micro trên điện thoại, xác thực thiết bị ở endpoint audio.

### 1.3. Các điểm cần đính chính so với tài liệu cũ

| Tuyên bố cũ | Thực tế tại mốc này | Nguồn đính chính |
| --- | --- | --- |
| Máy chủ là Magicsee N5 Max, chưa có AP, AP chỉ là kế hoạch | Máy đang dùng là AMedia X96 Max+; AP `miu-gateway` đã được dựng và đã có client thật nhận DHCP trong lần kiểm tra trước | [`ARMBIAN_MIU_WIFI_AP.md`](06-trien-khai-van-hanh-khoi-phuc.md), kế hoạch cutover |
| Armbian chỉ là client Wi‑Fi, chưa từng có ESP32, chưa có AP | Armbian hiện có AP riêng, web 8091, broker/Node-RED mở rộng và release riêng; ESP32 đã join AP, Save và reset (boot ID `BOOT-A` → `BOOT-B`) | Kế hoạch cutover, cấu hình Compose/flow trong repo |
| Lượt D4 hai số trên Windows chưa được tính là đạt | Người dùng đã xác nhận nghe đủ **cả nhiệt độ và độ ẩm** trên loa sau bản flash chia khối; đây là bằng chứng Windows, không phải Armbian | [`docs/miu-iot-report.md`](07-kiem-thu-va-gioi-han.md), ledger dashboard |
| Web/TTS chỉ chạy trên Windows/WSL | Web đã được triển khai trên Armbian; VieNeu chạy nội bộ, không publish cổng; STT/TTS server-side đã kiểm chứng | [`compose.armbian.yaml`](../IOT_server_docker/companion-lab/compose.armbian.yaml) |
| Groq/TTS chưa từng chạy trên Armbian | Groq chat qua dashboard ARM, STT mẫu “Xin chào Miu.” và TTS 48.000 byte/19,22 giây đã đạt; loa đã phát qua D4 | Biên bản cutover; [`lab.py`](../IOT_server_docker/companion-lab/lab.py) |
| D4, DHT live và CSV Armbian chưa xác minh | Đã có DHT11 hợp lệ 29,8 °C/76 %RH (tuổi 528 ms), D4 hai phiên nghe đủ hai số, reply 48.000/32.000 byte; hour/day/month 9/1/1 điểm thật, CSV 5 dòng valid | Biên bản cutover |
| Wi‑Fi Armbian chưa lưu / chưa cutover | Đã Save qua COM6, reset ESP32; SQLite ghi hai boot ID thật, dashboard online MQTT/DHT sau reset. **Armbian chưa reboot**; AP `autoconnect=off` | Biên bản cutover, [`05`](05-cong-cu-com-va-chuyen-wifi.md) |
| Broker lab cho phép ẩn danh là cấu hình dùng được cho LAN | Broker Armbian dùng xác thực và ACL; cấu hình lab `allow_anonymous true` chỉ dành cho lab | [`mosquitto.conf` lab](../IOT_server_docker/companion-lab/mosquitto.conf), kế hoạch cutover |

### 1.4. Kết luận nghiệm thu phần cứng

Chuỗi phần cứng trên AP Armbian đã được nghiệm thu:

```text
DHT11 → ESP32 → MQTT → Node-RED ingest → SQLite → dashboard/CSV
D4 → HTTP upload → 202 → TTS/reply → HTTP 200 → loa ESP32
```

Bằng chứng chính:

- DHT11 hợp lệ **29,8 °C / 76 %RH**, tuổi mẫu **528 ms**.
- Lịch sử 1 giờ **5 bucket** lần đầu; sau xác minh thứ hai, **hour/day/month trả 9/1/1 điểm thật**; CSV **5 dòng valid**.
- AP dùng dnsmasq với `--dhcp-range=192.168.50.10,192.168.50.254,60m`, listen `192.168.50.1`.
- D4 phiên đầu: reply **48.000 byte HTTP 200**, nghe đủ hai số.
- Save Wi‑Fi qua COM6, reset ESP32; boot ID **`BOOT-A` → `BOOT-B`**.
- Sau reset: AP dashboard online, MQTT/DHT mới, nghe đủ hai số.
- D4 phiên hai: upload **38.400 byte → 202**, reply **32.000 byte HTTP 200 ~13 giây**.

Giới hạn còn lại: **Armbian không bị reboot** và AP đang `autoconnect=off`; điện thoại/laptop khác, rollback, HTTPS và kiểm thử lặp/dài hạn chưa xác minh. Không thay đổi firmware.

## 2. Mục lục

| Chương | Nội dung | Tệp |
| --- | --- | --- |
| 1 | Kiến trúc, luồng công việc và hợp đồng giao thức | [`01-kien-truc-va-giao-thuc.md`](01-kien-truc-va-giao-thuc.md) |
| 2 | Phần cứng, pinout, nguồn và firmware ESP32 | [`02-phan-cung-pinout-firmware.md`](02-phan-cung-pinout-firmware.md) |
| 3 | DHT11, MQTT/Node-RED, HTTP D4, Groq và VieNeu | [`03-mqtt-nodered-va-http-audio.md`](03-mqtt-nodered-va-http-audio.md) |
| 4 | Dashboard, lịch sử SQLite, xác thực, CSV và giao diện | [`04-dashboard-lich-su-xac-thuc-csv.md`](04-dashboard-lich-su-xac-thuc-csv.md) |
| 5 | Công cụ COM và quy trình chuyển/rollback Wi‑Fi | [`05-cong-cu-com-va-chuyen-wifi.md`](05-cong-cu-com-va-chuyen-wifi.md) |
| 6 | Triển khai, vận hành và khôi phục trên Windows/Armbian | [`06-trien-khai-van-hanh-khoi-phuc.md`](06-trien-khai-van-hanh-khoi-phuc.md) |
| 7 | Kiểm thử, bằng chứng và các giới hạn còn lại | [`07-kiem-thu-va-gioi-han.md`](07-kiem-thu-va-gioi-han.md) |
| 8 | DNA dự án: quyết định cần giữ, các điểm lệch đã audit và rủi ro vận hành | [`08-dna-quyet-dinh-va-rui-ro.md`](08-dna-quyet-dinh-va-rui-ro.md) |

### 2.1. Cách đọc trạng thái bằng chứng

Tài liệu dùng ba nhãn:

- **Đã kiểm chứng (repo):** có mã, cấu hình, kiểm thử hoặc tài liệu trong repository chứng minh.
- **Đã kiểm chứng (cutover):** agent triển khai đã ghi nhận trực tiếp trên Armbian trong đợt chuyển; không phải lúc nào cũng tái lập được chỉ từ repo.
- **Chưa xác minh:** chưa có phép thử trên đúng thiết bị/môi trường, hoặc cần người vận hành quyết định. Không dùng các mục này để tuyên bố hoàn tất.

### 2.2. Thứ tự ưu tiên nguồn

Khi có xung đột, đọc theo thứ tự:

1. Mã nguồn, cấu hình và kiểm thử hiện hành trong repository.
2. [`ARMBIAN_MIU_WIFI_AP.md`](06-trien-khai-van-hanh-khoi-phuc.md) cho trạng thái AP đã nghiệm thu.
3. [`docs/miu-iot-report.md`](07-kiem-thu-va-gioi-han.md) như **báo cáo lịch sử** của giai đoạn Windows/WSL; phần Armbian/N5 Max trong báo cáo đã bị thay thế bởi đợt cutover.
4. [`docs/superpowers/plans/2026-12-11-miu-armbian-cutover.md`](06-trien-khai-van-hanh-khoi-phuc.md) cho phạm vi, rủi ro và tiêu chí nghiệm thu.
5. Các tài liệu khảo sát cũ như `IOT_server_docker/README.md` và `Armbian_N5Max_SD.md`: chỉ dùng làm bối cảnh lịch sử, không dùng địa chỉ IP/trạng thái dịch vụ của chúng cho máy X96 Max+ hiện tại.

## 3. Bản đồ bằng chứng nhanh

| Nội dung | Tệp chính |
| --- | --- |
| HTTP server, API, audio, MQTT client | [`lab.py`](../IOT_server_docker/companion-lab/lab.py) |
| Xác thực, session, Fernet | [`auth_store.py`](../IOT_server_docker/companion-lab/auth_store.py) |
| SQLite telemetry, tổng hợp giờ/ngày/tháng | [`telemetry_store.py`](../IOT_server_docker/companion-lab/telemetry_store.py) |
| Codec WAV 24/16 kHz → μ-law | [`speech_codec.py`](../IOT_server_docker/companion-lab/speech_codec.py) |
| Worker VieNeu | [`voice.py`](../IOT_server_docker/companion-lab/voice.py) |
| Dashboard | [`web/index.html`](../IOT_server_docker/companion-lab/web/index.html), [`web/app.js`](../IOT_server_docker/companion-lab/web/app.js), [`web/dashboard.js`](../IOT_server_docker/companion-lab/web/dashboard.js), [`web/auth.js`](../IOT_server_docker/companion-lab/web/auth.js), [`web/style.css`](../IOT_server_docker/companion-lab/web/style.css) |
| Compose Windows/lab | [`compose.yaml`](../IOT_server_docker/companion-lab/compose.yaml) |
| Compose Armbian | [`compose.armbian.yaml`](../IOT_server_docker/companion-lab/compose.armbian.yaml) |
| Node-RED lab | [`flows.json`](../IOT_server_docker/companion-lab/flows.json) |
| Node-RED Armbian | [`flows.armbian.json`](../IOT_server_docker/companion-lab/flows.armbian.json) |
| Firmware tích hợp | [`final-code.ino`](../ESP32-khung-code/final-code/final-code.ino) |
| MQTT phía ESP32 | [`MqttTransport.cpp`](../ESP32-khung-code/final-code/MqttTransport.cpp) |
| Wi‑Fi/NVS/provisioning | [`Provisioning.cpp`](../ESP32-khung-code/final-code/Provisioning.cpp), [`NetworkPolicy.h`](../ESP32-khung-code/final-code/NetworkPolicy.h) |
| D4 upload và phát lời đáp | [`VoiceRecorder.cpp`](../ESP32-khung-code/final-code/VoiceRecorder.cpp), [`ReplyPlayer.cpp`](../ESP32-khung-code/final-code/ReplyPlayer.cpp), [`ReplyAudio.h`](../ESP32-khung-code/final-code/ReplyAudio.h) |
| Pinout và quy tắc flash | [Sơ đồ module, bảng chân và quy tắc nạp](../PINOUT_AND_FLASH_RULES.md) |
| Công cụ COM | [`companion_control_gui/README.md`](../companion_control_gui/README.md), [`app.py`](../companion_control_gui/app.py), [`serial_controller.py`](../companion_control_gui/serial_controller.py), [`serial_protocol.py`](../companion_control_gui/serial_protocol.py) |
| Thiết kế dashboard/voice | [`specs/2026-12-10-miu-lan-dashboard-design.md`](04-dashboard-lich-su-xac-thuc-csv.md), [`specs/2026-12-10-miu-voice-transport-design.md`](03-mqtt-nodered-va-http-audio.md) |

## 4. Quy tắc an toàn khi vận hành

1. **Không flash ESP32** nếu chưa có xác nhận giữ nút BOOT cho đúng lần nạp đó; xem [`PINOUT_AND_FLASH_RULES.md`](../PINOUT_AND_FLASH_RULES.md).
2. **Không ghi mật khẩu Wi‑Fi, mật khẩu MQTT, khóa Groq hoặc token** vào tài liệu, chat, log hay lệnh shell lưu lại.
3. Không dùng lại cấu hình broker lab `allow_anonymous true` cho LAN thật.
4. Không copy `.env`, file khóa Fernet, SQLite hay secret từ Windows sang Armbian; dữ liệu Armbian có volume riêng và Groq key được nhập trên dashboard Armbian.
5. Không tắt `eth0` khi đang quản trị từ xa; AP `miu-gateway` là mạng riêng, không thay thế đường quản trị Ethernet.
6. Không tuyên bố **Armbian reboot/AP autoconnect**, điện thoại/laptop khác, HTTPS, rollback hay độ ổn định dài hạn đã đạt nếu chưa có phép thử tương ứng. D4/CSV hai phiên không đồng nghĩa với vận hành bền vững.

## 5. Kiểm tra tài liệu

- Tất cả tệp bàn giao là Markdown.
- Mục lục trên liên kết tới đúng tám chương; bản DNA khảo sát được giữ riêng làm tài liệu đối chiếu.
- Liên kết bằng chứng dùng đường dẫn tương đối, không dùng đường dẫn tuyệt đối của máy soạn thảo.
- Không có giá trị bí mật trong bất kỳ tệp nào.
- Các mục chưa xác minh được ghi rõ trong chương 7 và trong phần 1.2 ở trên.
