# Miu final-code — hardware build

Sketch tích hợp cho **ESP32 Dev Module**. Tham khảo [bảng chân và nguồn](../../PINOUT_AND_FLASH_RULES.md) trước khi cấp điện. Chuẩn bị Arduino core Espressif ESP32 và các thư viện **U8g2**, **IRremoteESP8266**, **DHT sensor library** cùng **Adafruit Unified Sensor**, **PubSubClient** và **ArduinoJson 7**.

Sao chép `LocalProvisioning.example.h` thành `LocalProvisioning.h`, rồi đặt `MIU_SETUP_PASSWORD` thành mật khẩu riêng dài 8–63 byte cho AP thiết lập. Tệp cấu hình này được bỏ qua bởi Git. Firmware không in mật khẩu provisioning ra Serial.

| Signal | ESP32 GPIO |
|---|---:|
| Listen button | **GPIO4** |

Wire the momentary button between **GPIO4 and GND**. The firmware uses
`INPUT_PULLUP`: released is HIGH, pressed is LOW. **Nhấn lần một để nghe,
nhấn lần hai để gửi** (hoặc tự gửi sau 8 giây); thả nút không kết thúc thu.

Mic nén 8 kHz μ-law trong RAM rồi tải lên server qua HTTP; backend chép lời,
trò chuyện và tạo giọng VieNeu. Bản trả lời 16 kHz tải trong task riêng, phải
nhận **đủ** dữ liệu trước khi loop phát trên loa; không phát lại session cũ.
Nút D4 vẫn hoạt động khi HTTP/TTS đang xử lý; lượt thu tiếp theo hủy bản phát cũ.
Nếu không đủ RAM cho câu trả lời, loa báo lỗi, không phát dở một phần.

Existing wiring remains unchanged: OLED 21/22, amplifier 26/25/27, INMP441
32/33/35, IR 16/17, DHT11 13, and servos 23/14.
Hai trục servo đi luân phiên 1° mỗi nhịp 25 ms, trong 60–120°.
Servo cần **nguồn 5 V riêng và chung GND** với ESP32; chưa thử nghiệm dòng
và tình trạng sụt áp trên phần cứng với firmware mới.

## First-use Wi-Fi setup

On first boot, or when no valid saved network configuration exists, Miu starts
an access point:

- SSID: `Miu-Setup`
- Password: the value of `MIU_SETUP_PASSWORD` you set in `LocalProvisioning.h`
- Setup page: `http://192.168.4.1`
- mDNS name after joining the network: `http://miu.local/`

Enter the Wi-Fi SSID/password and MQTT broker IP, port, username and password.
DHCP is the default. The optional static-IP section requires Miu IP, gateway
and subnet together; DNS may be left blank to use the gateway. Credentials are
stored in ESP32 NVS namespace `miu_net`; they are not in the source code.

If saved Wi-Fi cannot connect, the firmware retries and opens the setup AP
after the configured delay. The AP is only for setup and does not expose MQTT
credentials anywhere else.

## Safety

- Do not connect the button to GPIO0; GPIO0 is the ESP32 boot strap.
- Power off the board before adding the button wire.
- Before **each** flash, ask for a fresh BOOT confirmation; a previous BOOT
  confirmation does not authorize the next flash.
- Compile using `arduino-cli compile -j 1 --fqbn esp32:esp32:esp32
  ESP32-khung-code/final-code` to keep CPU load low.
- Đường phát D4 đã được xác nhận trên hệ thống thử nghiệm Armbian. Bản nguồn công khai dùng tệp cài đặt provisioning riêng; không được tự nạp lại lên thiết bị đang chạy.
