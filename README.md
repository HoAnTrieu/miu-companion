# Miu Companion

**Bạn đồng hành IoT nói tiếng Việt, chạy trong mạng nội bộ.** Miu dùng ESP32 để nghe và phát lời đáp, đo nhiệt độ/độ ẩm, hiển thị biểu cảm OLED và nhận lệnh điều khiển. Dashboard hiển thị số đo thật, biểu đồ giờ/ngày/tháng và xuất CSV. Server hỗ trợ Windows/WSL để phát triển và Armbian ARM64 để chạy với thiết bị thật.

![Dashboard Miu chạy trên Armbian, hiển thị lịch sử nhiệt độ và độ ẩm từ ESP32](docs/assets/miu-dashboard.png)

*Ảnh dashboard chụp từ hệ thống thật trên Armbian. Lịch sử hội thoại không xuất hiện trong ảnh.*

## Hệ thống hoạt động thế nào?

```mermaid
flowchart LR
    Browser["Dashboard / trình duyệt"]
    Board["ESP32 · DHT11 + OLED + nút D4 + mic / loa"]
    subgraph LAN["Armbian · LAN của Miu"]
        Web["Gateway Python"]
        Broker["Mosquitto"]
        Routes["Node-RED"]
        History[("SQLite · lịch sử / phiên")]
        TTS["VieNeu · TTS nội bộ"]
    end
    AI["Groq · chép lời / hội thoại"]
    Browser <-->|HTTP 8091| Web
    Board <-->|Ghi âm / lời đáp HTTP 8091| Web
    Board <-->|Trạng thái / lệnh MQTT| Broker
    Broker <-->|Lệnh / ingest| Web
    Broker <-->|Kiểm tra và định tuyến| Routes
    Web -->|Lưu / đọc| History
    Web -->|Tạo WAV| TTS
    Web -->|HTTPS khi dùng AI| AI
```

Nhấn **D4 lần một** để nghe, **lần hai** để gửi. ESP32 gửi audio μ-law 8 kHz và phát lời đáp μ-law 16 kHz. MQTT dùng cho lệnh và trạng thái. Miu không dùng mẫu giả thay số đo thật khi DHT11 mất kết nối.

## Sơ đồ nguyên lý nối module

![Sơ đồ nguyên lý ESP32, nguồn, OLED, DHT11, mic, loa, IR, servo và nút D4](docs/assets/miu-wiring.svg)

Sơ đồ này là **sơ đồ nối dây cấp module**, gồm tín hiệu GPIO, đường cấp nguồn và mass chung. Xem [bảng chân và quy tắc nạp](PINOUT_AND_FLASH_RULES.md) trước khi đấu. Cấp 5 V riêng cho servo, dùng GND chung; không nối OUT− của loa xuống GND.

## Chạy nhanh trên máy tính

Cần Docker và Docker Compose hỗ trợ build context bổ sung. Môi trường lab khởi động với simulator; chạy được mà không cần ESP32 hay Groq key. Broker MQTT lab cho phép kết nối ẩn danh và mặc định chỉ mở ở loopback. Khi dùng thiết bị thật, chọn cấu hình broker có xác thực ở phần Armbian.

```bash
git clone https://github.com/HoAnTrieu/miu-companion.git
cd miu-companion/IOT_server_docker/companion-lab
cp .env.example .env
# Mở .env và đặt MIU_INITIAL_ADMIN_PASSWORD dài ít nhất 12 ký tự.
docker compose up -d --build
```

Trên PowerShell, dùng `Copy-Item .env.example .env`. Mở [http://127.0.0.1:8091/](http://127.0.0.1:8091/) và đăng nhập `admin` bằng mật khẩu vừa đặt. Mật khẩu khởi tạo chỉ dùng khi database chưa có tài khoản; lần sau dùng mật khẩu đã lưu. Có thể thêm Groq key trong **Cài đặt & dữ liệu**. Bật VieNeu bằng `docker compose --profile voice up -d --build tts` khi cần giọng TTS nội bộ.

## ESP32 và Armbian

1. Chuẩn bị ESP32 Dev Module, đấu theo [sơ đồ nối dây](PINOUT_AND_FLASH_RULES.md), cài board core và thư viện theo [hướng dẫn firmware](ESP32-khung-code/final-code/README.md).
2. Sao chép `LocalProvisioning.example.h` thành `LocalProvisioning.h` rồi đặt mật khẩu AP thiết lập của bạn. Biên dịch với `arduino-cli compile -j 1 --fqbn esp32:esp32:esp32 ESP32-khung-code/final-code` từ gốc repo. Khi nạp thật, kiểm tra cổng và xác nhận BOOT cho từng lần.
3. Trên Armbian, dùng [hướng dẫn triển khai](TAI_LIEU_BAO_CAO/06-trien-khai-van-hanh-khoi-phuc.md): AP và MQTT xác thực, mạng Docker `smartroom`, flow Node-RED live và bí mật broker do người vận hành tạo cục bộ. `compose.armbian.yaml` là cấu hình tích hợp với stack đó, không tự tạo broker/AP.
4. Với ESP32 mới, vào AP `Miu-Setup` để nhập Wi‑Fi và tài khoản MQTT. Sau lần thiết lập đầu, dùng [app COM](companion_control_gui/README.md) để thử Wi‑Fi/IP máy chủ trước khi lưu. Địa chỉ AP Armbian ví dụ là `192.168.50.1`; điều chỉnh `MIU_AP_IP` nếu mạng của bạn khác.

## Mã nguồn và tài liệu

| Phần | Vị trí |
| --- | --- |
| Firmware ESP32 | [`ESP32-khung-code/final-code`](ESP32-khung-code/final-code/) |
| Backend, dashboard, Compose và Node-RED | [`IOT_server_docker/companion-lab`](IOT_server_docker/companion-lab/) |
| App Serial/COM | [`companion_control_gui`](companion_control_gui/) |
| Kiến trúc, vận hành, giao thức và bằng chứng | [Tài liệu kỹ thuật](TAI_LIEU_BAO_CAO/README.md) |

Kiểm tra Python: chạy `python -m unittest -q` trong `IOT_server_docker/companion-lab` sau khi cài `paho-mqtt` và `cryptography`; chạy `python -m unittest discover -s tests -q` trong `companion_control_gui` sau khi cài `pyserial`.

## Trạng thái nghiệm thu

Trên Armbian đã kiểm tra số đo thật, lịch sử/CSV, Wi‑Fi lưu qua reset ESP32 và hai lượt D4 đọc đủ nhiệt độ lẫn độ ẩm. Chưa nghiệm thu tải dài hạn hoặc AP sau khi reboot Armbian. [Audit DNA](TAI_LIEU_BAO_CAO/08-dna-quyet-dinh-va-rui-ro.md) ghi rõ đường API Room còn lệch với Node‑RED; dòng DHT định kỳ và D4 đã nghiệm thu không phụ thuộc đường lệnh Room. Bản nguồn công khai yêu cầu thông tin khởi tạo do người dùng đặt; cấu hình và dữ liệu vận hành không nằm trong repo.
