# 02 — Phần cứng, pinout, nguồn và firmware ESP32

**Nguồn chuẩn:** [Sơ đồ module và bảng chân](../PINOUT_AND_FLASH_RULES.md) · [`final-code/README.md`](../ESP32-khung-code/final-code/README.md) · [sketch tích hợp](../ESP32-khung-code/final-code/final-code.ino)

> Nguyên tắc: chỉ ghi nhận đấu nối đã được người dùng xác nhận hoặc đã có log/đo đạc. Không tự suy diễn chân còn trống. Không đánh dấu module "hoàn tất" chỉ vì firmware biên dịch hoặc nạp thành công.

## 1. Cấu hình phần cứng hiện tại

| Hạng mục | Giá trị |
| --- | --- |
| Board | ESP32 Companion + board mở rộng GPIO (mỗi cụm S/V/G) |
| Nguồn board | USB-C; jack DC chưa dùng |
| Cổng nạp hiện tại | **COM6** (USB-SERIAL CH340; trước đây COM5) |
| Cảm biến nhiệt/ẩm | DHT11 module 3 chân |
| Hiển thị | OLED 1.3" I²C V2.2, địa chỉ `0x3C` |
| Ampli/loa | MAX98357A + loa 8 Ω |
| Mic | INMP441, I²S RX riêng |
| IR | Receiver + Transmitter V1.2.1 |
| Servo | MG90S pan + SG90 tilt, nguồn 5 V riêng |
| Nút | Listen push button, active-low, GPIO4 → GND |

Nguồn: [`PINOUT_AND_FLASH_RULES.md`](../PINOUT_AND_FLASH_RULES.md), [`final-code/README.md`](../ESP32-khung-code/final-code/README.md).

## 2. Bảng chân đã khóa

| GPIO / nguồn | Thiết bị | Tín hiệu | Trạng thái |
| --- | --- | --- | --- |
| GPIO21 | OLED 1.3" I²C | SDA | Đã đấu; bus thấy `0x3C`, người dùng xác nhận hiển thị |
| GPIO22 | OLED 1.3" I²C | SCL | Đã đấu; khóa |
| GPIO26 | MAX98357A | BCLK/BCK | I²S TX; đã nghe câu chào/lời đáp ở bản trước |
| GPIO25 | MAX98357A | LRC/WS | I²S TX; khóa |
| GPIO27 | MAX98357A | DIN | I²S TX; khóa |
| GPIO32 | INMP441 | SCK/BCLK | I²S RX riêng; đã xác nhận RMS/Peak tăng theo tiếng người |
| GPIO33 | INMP441 | WS/LRCL | I²S RX riêng; khóa |
| GPIO35 | INMP441 | SD/DOUT | Chỉ input; khóa |
| GPIO13 | DHT11 | DATA | Đã nghiệm thu: log 615 giây, 300 mẫu, 0 lỗi |
| GPIO16 | IR Receiver | S | Thu NEC; đã khóa |
| GPIO17 | IR Transmitter V1.2.1 | DAT | Phát gần/~1 m; AC chưa ổn định |
| GPIO23 | MG90S pan | PWM 50 Hz | Đã nghiệm thu cùng nguồn 5 V riêng |
| GPIO14 | SG90 tilt | PWM 50 Hz | Đã nghiệm thu cùng nguồn 5 V riêng |
| GPIO4 | Nút listen | Input pull-up, nhấn nối GND | Được `final-code` dùng cho D4; sổ chân gốc còn ghi "reserved/not physically connected", cần cập nhật sau xác nhận vật lý. Không nối GPIO0 |

Nguồn: [`PINOUT_AND_FLASH_RULES.md`](../PINOUT_AND_FLASH_RULES.md).

**Các chân còn lại không được coi là trống.** Trước khi thêm module mới phải kiểm tra board thực tế, xác nhận chưa dùng và cập nhật sổ chân.

### 2.1. Nguồn và chống sụt áp

- Hai servo dùng **nguồn 5 V ổn áp riêng, khuyến nghị ≥ 3 A**; không lấy từ 3V3, VIN hay USB của ESP32.
- **Chỉ nối chung GND** giữa nguồn servo và ESP32; không nối +5 V servo vào chân 5 V/VIN của ESP32.
- Khuyến nghị cầu chì/polyfuse 2–3 A, tụ 470–1000 µF + 100 nF tại điểm chia nguồn. Đây là khuyến nghị thiết kế, chưa xác nhận đã lắp đủ.
- MAX98357A dùng **VIN 5 V riêng**; loa 8 Ω nối OUT+/OUT−, không nối OUT− vào GND.
- Hàng V của board mở rộng vẫn để **3.3 V**; không đổi jumper.
- Đã đo dưới tải: VIN ampli khoảng 4,82–4,83 V; hàng V 3,211–3,215 V. Chưa đo dòng đỉnh, nhiệt, xung sụt áp nhanh hoặc kiểm thử 30 phút.

Bằng chứng cũ: khi servo lấy nguồn từ ESP32, log COM6 ghi hai lần brownout lúc chạy đồng thời; sau khi chuyển sang 5 V riêng, người dùng xác nhận hai servo quay đồng thời, uptime tăng, ESP32 không reset. Đây là bằng chứng chức năng, chưa phải nghiệm thu nguồn dài hạn.

Nguồn: [sơ đồ nối module và cấp nguồn](../PINOUT_AND_FLASH_RULES.md).

## 3. Quy tắc nạp firmware

1. **Trước mỗi lần flash**, báo người dùng giữ nút **BOOT** và chờ xác nhận cho đúng lần nạp đó. Xác nhận của lần trước không có hiệu lực cho lần sau.
2. Chỉ chạy lệnh nạp sau khi người dùng xác nhận đã sẵn sàng; báo khi có thể thả nút.
3. Nếu gặp `Wrong boot mode detected (0x13)`, giữ BOOT trong lúc nhấn-thả EN/RESET rồi xác nhận lại trước khi nạp.
4. Sau khi nạp, xác minh hash bằng esptool; không đánh dấu thành công chỉ vì lệnh upload trả về.
5. Không flash trong đợt chuyển máy chủ Armbian. Các bài smoke chỉ dùng DHT11 và D4; không phát IR hoặc kích servo để thử.

Lệnh biên dịch một luồng (giữ CPU thấp):

```bash
arduino-cli compile -j 1 --fqbn esp32:esp32:esp32 --warnings none ESP32-khung-code/final-code
arduino-cli upload -p COM6 --fqbn esp32:esp32:esp32 ESP32-khung-code/final-code
```

Kết quả biên dịch gần nhất được ghi trong báo cáo: **94% flash, 18% static RAM** (khoảng 1,23 MB flash, 61.476 byte RAM tĩnh). Đây là số đo tại bản firmware đã nạp, không phải bảo đảm cho mọi bản sửa sau.

Nguồn: [`PINOUT_AND_FLASH_RULES.md`](../PINOUT_AND_FLASH_RULES.md), [`docs/miu-iot-report.md`](07-kiem-thu-va-gioi-han.md).

## 4. Kiến trúc firmware

### 4.1. Tệp và trách nhiệm

| Tệp | Trách nhiệm |
| --- | --- |
| [`final-code.ino`](../ESP32-khung-code/final-code/final-code.ino) | Khởi tạo, loop, nút D4, settings, IR command, servo, OLED, audio cue |
| [`Dht11Sensor.*`](../ESP32-khung-code/final-code/Dht11Sensor.h) | Đọc DHT11 GPIO13, cache, validity, chu kỳ tối thiểu 2 giây |
| [`Dht11Policy.h`](../ESP32-khung-code/final-code/Dht11Policy.h) | Chính sách hợp lệ/giới hạn giá trị |
| [`MqttTransport.*`](../ESP32-khung-code/final-code/MqttTransport.cpp) | Kết nối MQTT, publish state/result, nhận command |
| [`Provisioning.*`](../ESP32-khung-code/final-code/Provisioning.cpp) | Wi‑Fi STA/AP setup, NVS, lệnh `wifi` qua COM, trial/rollback |
| [`NetworkPolicy.h`](../ESP32-khung-code/final-code/NetworkPolicy.h) | Kiểm tra IPv4, thời hạn trial, chính sách reconnect |
| [`VoiceRecorder.*`](../ESP32-khung-code/final-code/VoiceRecorder.cpp) | Buffer 8 giây μ-law, upload HTTP một lần |
| [`VoiceBuffer.h`](../ESP32-khung-code/final-code/VoiceBuffer.h) | Bộ đệm giới hạn, downsample/encode |
| [`ReplyPlayer.*`](../ESP32-khung-code/final-code/ReplyPlayer.cpp) | Poll/tải lời đáp, không phát một phần |
| [`ReplyAudio.h`](../ESP32-khung-code/final-code/ReplyAudio.h) | Bộ đệm khối 4 KiB, tối đa 48.000 byte |
| [`ReplyPolicy.h`](../ESP32-khung-code/final-code/ReplyPolicy.h) | Session 32 hex, body 1.600–48.000, cửa sổ poll 35 giây |
| [`AudioPlayer.*`](../ESP32-khung-code/final-code/oled_amply/AudioPlayer.cpp) | I²S TX 16 kHz, decode μ-law, cue/greeting/reply |
| [`ServoTest.*`](../ESP32-khung-code/final-code/ServoTest.cpp), [`ServoPolicy.h`](../ESP32-khung-code/final-code/ServoPolicy.h) | PWM 50 Hz, giới hạn 60–120°, nhịp 1°/25 ms |
| [`IrController.*`](../ESP32-khung-code/final-code/IrController.cpp) | Thu/phát IR, slot đã học, gate TX |
| [`SettingsStore.*`](../ESP32-khung-code/final-code/SettingsStore.cpp) | Năm toggle lưu NVS |

### 4.2. Thứ tự khởi tạo và loop

Thứ tự khởi tạo có chủ đích:

1. Serial 115200, nút GPIO4 `INPUT_PULLUP`.
2. Nạp settings đã lưu trước khi bật OLED/IR TX.
3. Cấp phát buffer voice 8 giây **trước** khi Wi‑Fi và các thành phần khác chiếm heap.
4. Khởi tạo I²S TX trước, rồi I²S RX; quét I²C OLED; DHT11; IR.
5. Kết nối Wi‑Fi/MQTT; nếu không có cấu hình hợp lệ thì mở AP `Miu-Setup` tại `192.168.4.1`.

Trong loop, thứ tự ưu tiên thực tế:

- Xử lý nút D4 trước các tác vụ mạng nặng.
- Đọc mic không chặn; DHT11 tối đa một lần/2 giây.
- MQTT update không chặn; **không reconnect đồng bộ khi đang nghe hoặc đang upload** để không bỏ lỡ thao tác D4.
- OLED/IR/servo được phục vụ theo nhịp riêng.

Đây là kết quả sửa lỗi từng thấy reconnect MQTT chặn loop 3–4 giây và làm mất lượt D4. Chính sách nằm trong [`NetworkPolicy.h`](../ESP32-khung-code/final-code/NetworkPolicy.h) và được kiểm thử bởi [`network_reconnect_policy_test.cpp`](../ESP32-khung-code/final-code/tests/network_reconnect_policy_test.cpp).

### 4.3. Năm toggle cấu hình

Firmware lưu NVS năm mục độc lập:

```text
dht, mic, ir_rx, oled, ir_tx
```

- `settings get` trả dòng máy `SETTINGS {...}`.
- `settings set <key> on|off` lưu ngay.
- `dht off` dừng cả việc đọc DHT, không chỉ ẩn hiển thị.
- `ir_tx off` chặn phát IR; `ir_rx off` không nhận.
- `oled off` tắt màn hình thật (blank), không chỉ bỏ vẽ.
- Toggle có hiệu lực ngay và còn sau khi mở lại cổng/reboot.

Nguồn: [`SettingsStore.cpp`](../ESP32-khung-code/final-code/SettingsStore.cpp), [`SettingsPolicy.h`](../ESP32-khung-code/final-code/SettingsPolicy.h), [`companion_control_gui/README.md`](../companion_control_gui/README.md).

## 5. Hành vi chính của firmware

### 5.1. DHT11

- Chân GPIO13; module VCC 3.3 V, GND chung, thường có pull-up 10 kΩ.
- Chu kỳ đọc tối thiểu 2 giây; giữ cache và chất lượng `valid`/`stale`/`no-data`.
- Chỉ publish `temperature_c`, `humidity_pct`, `sampled_uptime_ms` khi mẫu còn mới dưới 7 giây.
- Log nghiệm thu: 300 mẫu hợp lệ trong 615 giây, 0 lỗi; nhiệt độ 27,6→28,0 °C; độ ẩm 61→66 %RH.
- Người dùng đã xác nhận số đo thay đổi khi đưa tay lại gần mà không chạm dây.

### 5.2. OLED và biểu cảm

- SH1106 128×64 tại `0x3C` (chấp nhận `0x3D` nếu tìm thấy).
- Sáu biểu cảm: `normal`, `blink`, `happy`, `surprised`, `sleepy`, `alert`.
- Mạch face dùng chung profile với web qua [`FaceProfile.inc`](../ESP32-khung-code/oled-face/oled_face/FaceProfile.inc).
- Toggle OLED tắt/sáng đã được người dùng xác nhận trên phần cứng.

### 5.3. Servo

- Pan MG90S GPIO23; tilt SG90 GPIO14; PWM 50 Hz.
- Giới hạn phần mềm 60–120°; lệnh ngoài khoảng bị từ chối.
- Mỗi nhịp 25 ms, một trục đi 1°, luân phiên pan/tilt.
- PWM tắt khi boot; có lệnh `servo off`; GUI có nút **Ngắt PWM** (không ngắt nguồn 5 V).
- Chưa có encoder nên không thể khẳng định góc cơ khí thực tế; phần mềm không thay thế nguồn 5 V đủ dòng.

### 5.4. IR

- RX GPIO16, TX GPIO17; VCC ~3,3 V; không dùng UART.
- Học slot 1–4; phát lại NEC đã học; không tự phát khi boot mặc định.
- TV thật nhận Volume+/Power ở gần, Power khoảng 1 m; thử 2 m thất bại.
- Máy lạnh Nagakawa đời mới: thư viện có lúc giải mã `TCL112AC`; loopback không ổn định, máy không nhận lệnh Tắt ở 10–20 cm. Thử AC tạm dừng; `auto boot: disabled` đã lưu và xác minh.
- Mỗi lần flash tiếp theo vẫn phải xin xác nhận BOOT.

### 5.5. Audio và D4

- I²S TX: BCLK 26, LRC 25, DIN 27; I²S RX: SCK 32, WS 33, SD 35; hai controller riêng.
- Boot có **một câu chào tiếng Việt duy nhất** sau khoảng 1,5 giây; không autoplay lặp.
- Nút D4: nhấn lần một bắt đầu nghe sau start cue; nhấn lần hai dừng, phát stop cue và upload. Đang upload thì lần nhấn mới bị từ chối và phát error cue.
- Mic 16 kHz → downsample 8 kHz → μ-law, tối đa 64.000 byte/8 giây.
- Lời đáp tải trong worker HTTP; loop chính phát I²S; chỉ phát khi đã tải đủ body và đúng session.
- Mức PCM đầu ra được nhân `2/3` cho cue, lời chào và lời đáp theo yêu cầu người dùng; giảm mức loa không chứng minh hoặc loại trừ nguyên nhân tụt áp.
- Bản flash thứ tám chia bộ đệm lời đáp thành khối 4 KiB, chỉ phát sau khi tải đủ; kiểm thử native đạt ở 48.000 byte.

Nguồn: [`final-code.ino`](../ESP32-khung-code/final-code/final-code.ino), [`VoiceRecorder.cpp`](../ESP32-khung-code/final-code/VoiceRecorder.cpp), [`ReplyPlayer.cpp`](../ESP32-khung-code/final-code/ReplyPlayer.cpp), [`ReplyAudio.h`](../ESP32-khung-code/final-code/ReplyAudio.h), [`docs/miu-iot-report.md`](07-kiem-thu-va-gioi-han.md).

## 6. Provisioning Wi‑Fi/MQTT

### 6.1. Hai đường cấu hình

| Đường | Dùng khi nào | Đặc điểm |
| --- | --- | --- |
| AP `Miu-Setup` tại `192.168.4.1` | Thiết bị mới hoặc chưa có cấu hình hợp lệ | Nhập SSID/mật khẩu Wi‑Fi, IP/cổng broker, user/password MQTT; lưu NVS |
| **Wi‑Fi qua COM** | Thiết bị đã từng cấu hình MQTT | Chỉ thay SSID/mật khẩu Wi‑Fi + IP broker; giữ tài khoản MQTT; có thử/hoàn tác |

### 6.2. Cấu hình được lưu

`MiuNetworkConfig` gồm:

```text
ssid, wifiPassword, localIp, gateway, subnet, dns,
brokerIp, brokerPort, mqttUser, mqttPassword
```

- DHCP mặc định; static IP cần đủ IP/gateway/subnet, DNS có thể để trống.
- Không có khóa Groq trên thiết bị.
- AP setup chỉ để cấu hình, không phơi credential ở nơi khác.

### 6.3. Trial Wi‑Fi qua COM

- Lệnh: `wifi try <IPv4>\t<SSID>\t<password>`; `wifi save`; `wifi cancel`; `wifi status`.
- Trong trial, giữ `previousConfig_`; reset DHCP; thử join mạng mới và MQTT.
- Nếu sau **45 giây** chưa từng ready, tự quay về cấu hình cũ.
- Nếu đã từng ready, cửa sổ trial kéo dài **180 giây** (3 phút) để người dùng thử D4 rồi quyết định lưu.
- `wifi save` chỉ thành công khi đang trial, Wi‑Fi + MQTT connected và chưa hết hạn.
- `wifi cancel` khôi phục cấu hình cũ; reboot trước khi lưu cũng dùng cấu hình cũ.
- Lệnh bị từ chối khi đang voice busy; GUI không cho nhập khi đang thử.

Chi tiết quy trình và rollback ở chương [`05`](05-cong-cu-com-va-chuyen-wifi.md).

## 7. Trạng thái phần cứng và firmware tại mốc bàn giao

| Hạng mục | Trạng thái | Bằng chứng |
| --- | --- | --- |
| OLED | Đã chạy | Bus `0x3C`, người dùng xác nhận hiển thị/tắt-sáng |
| DHT11 | Đã nghiệm thu chức năng | 300 mẫu/615 giây, 0 lỗi; người dùng xác nhận phản ứng |
| MAX98357A/loa | Đã có tiếng, chưa dài hạn | Câu chào, lời đáp "chào anh" một lượt; D4 hai số trên Windows |
| INMP441 | Đã xác nhận tín hiệu | RMS/Peak tăng theo tiếng người |
| IR TV | Đạt gần | NEC loopback, TV nhận lệnh ~1 m; 2 m thất bại |
| IR AC | Chưa đạt ổn định | Nagakawa không nhận lệnh Tắt; đã tạm dừng |
| Servo | Đạt chức năng, chưa đo tải | Hai servo quay đồng thời với 5 V riêng, không reset |
| Wi‑Fi/MQTT | Đã chạy trên Windows hotspot | ESP32 nhận IP động, dashboard có telemetry |
| Wi‑Fi AP Armbian | **Đã Save + reset, post-reset verified** | Save qua COM6; boot ID `BOOT-A` → `BOOT-B`; dashboard online MQTT/DHT sau reset |
| DHT live Armbian | Đã có mẫu thật | 29,8 °C / 76 %RH, tuổi mẫu 528 ms; tươi lại sau reset |
| D4 trên Armbian | **Đã xác minh hai phiên** | Nghe đủ hai số; reply 48.000 byte phiên đầu, 32.000 byte/200 phiên sau |

### 7.1. Bằng chứng D4 trên Windows

- Bản flash thứ tư: upload đủ 56.640 byte, nhận `202`, tải `200` 10.400 byte, Serial ghi `playing ... complete samples`/`reply finished`; người dùng nghe "chào anh".
- Bản flash thứ tám: người dùng xác nhận nghe đủ **cả nhiệt độ và độ ẩm**; Serial ghi năm clip 23.520–39.200 byte phát hết.
- Trên Windows chưa xác nhận clip đúng 48.000 byte; trên Armbian đã có clip D4 đúng 48.000 byte.
- Các lượt upload 6–8 giây từng bị cắt giữa chừng (`408`), và ping tới ESP32 từng mất gói; nguyên nhân đường truyền chưa chốt. Không đánh đồng lỗi upload với lỗi phát lời đáp.

Đây là bằng chứng trên môi trường **Windows/WSL + hotspot Windows**, không phải Armbian/AP.

### 7.2. Bằng chứng D4 trên Armbian

- ESP32 ở AP Armbian; server ghi DHT11 hợp lệ **29,8 °C / 76 %RH** với tuổi mẫu **528 ms**.
- D4 phiên đầu: người dùng nghe đủ **cả nhiệt độ và độ ẩm**; reply HTTP **48.000 byte, 200**.
- Series 1 giờ có **5 bucket** lần đầu; CSV có **5 dòng valid**; sau xác minh thứ hai, **hour/day/month trả 9/1/1 điểm thật**.
- Người dùng **Save Wi‑Fi qua COM6** và reset ESP32; SQLite ghi hai boot ID thật **`BOOT-A` → `BOOT-B`**.
- Sau reset: dashboard AP online, MQTT/DHT mới; người dùng nghe đủ hai số **sau reset**.
- D4 phiên hai: upload **38.400 byte → 202**, reply **32.000 byte HTTP 200 ~13 giây**.
- Không thay đổi firmware trong đợt này; không flash lại.
- **Armbian không bị reboot**; AP vẫn `autoconnect=off`.

Đây là bằng chứng trên **Armbian/AP**, hai phiên và một lần reset ESP32; chưa phải kiểm thử dài hạn hoặc reboot Armbian.

## 8. Giới hạn cần nhớ

- Không có encoder servo; không đo dòng/điện áp dài hạn.
- Chưa kiểm thử 30–60 phút mic/loa, SD wear, nhiệt, mất điện đột ngột.
- Armbian chưa được reboot; AP đang `autoconnect=off`, nên chưa có bằng chứng AP tự lên sau reboot.
- IR AC chưa ổn định; không suy ra máy lạnh đã nhận lệnh.
- Firmware hiện đang chạy là bản đã flash trước đó; **không thay đổi firmware trong đợt Armbian**. Không flash lại nếu chưa có xác nhận BOOT mới và lý do rõ ràng.
