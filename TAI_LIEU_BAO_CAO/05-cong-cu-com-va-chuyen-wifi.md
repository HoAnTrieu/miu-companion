# 05 — Công cụ COM và quy trình chuyển/rollback Wi‑Fi

**Nguồn chính:** [`companion_control_gui/README.md`](../companion_control_gui/README.md) · [`app.py`](../companion_control_gui/app.py) · [`serial_controller.py`](../companion_control_gui/serial_controller.py) · [`serial_protocol.py`](../companion_control_gui/serial_protocol.py) · [`Provisioning.cpp`](../ESP32-khung-code/final-code/Provisioning.cpp) · [`NetworkPolicy.h`](../ESP32-khung-code/final-code/NetworkPolicy.h) · `docs/superpowers/plans/2026-12-10-miu-wifi-com.md`

> Trong lượt thử Armbian, ESP32 đã join AP, Save Wi‑Fi qua COM6 và reset. Post-reset đã được xác minh: SQLite ghi boot ID `BOOT-A` → `BOOT-B`, dashboard online MQTT/DHT, D4 nghe đủ hai số. Windows đã vào trực tiếp `192.168.50.1:8091` và đăng nhập/đọc state live; Armbian chưa reboot và AP vẫn `autoconnect=off`. Chương này vẫn là runbook, không phải bằng chứng rollback/kiểm thử dài hạn đã hoàn tất.

## 1. Công cụ Companion Control GUI

### 1.1. Chức năng

Ứng dụng Windows nhỏ, dùng Tkinter + pyserial:

- Chọn cổng COM (hiện là **COM6**), kết nối 115200 baud.
- Đọc snapshot cấu hình ESP32; chỉ mở điều khiển sau khi nhận dòng `SETTINGS` hợp lệ.
- Bật/tắt năm module: DHT11, Mic INMP441, nhận IR, OLED, phát IR.
- Thử lời chào/âm báo bằng lệnh thủ công.
- Thử servo từng trục hoặc cả hai, 60–120°; đọc uptime/reset reason; ngắt PWM.
- Serial console chỉ đọc; ô lệnh thủ công gửi một dòng tùy ý.
- Tab **Wi‑Fi qua COM** để thử/lưu/hoàn tác cấu hình mạng.

Ứng dụng không ghi cài đặt vào máy tính; cấu hình nằm trên ESP32.

### 1.2. Cài đặt và chạy

```powershell
py -m pip install pyserial
py app.py
```

Chỉ một ứng dụng được giữ cổng COM tại một thời điểm. Đóng Serial Monitor/Arduino IDE trước khi kết nối. Nếu cổng bận, đóng chương trình kia rồi thử lại.

### 1.3. Kiểm thử GUI

```powershell
py -m unittest discover -s tests -v
```

Các bài test dùng cổng giả, không truy cập thiết bị thật. Theo kế hoạch COM, bộ GUI đã đạt **15/15** và có smoke Tk; đây là lần ghi nhận trước cutover, không chạy lại trong đợt tài liệu này.

Nguồn: [`companion_control_gui/README.md`](../companion_control_gui/README.md), [GUI tests](../companion_control_gui/tests/test_serial_controller.py).

## 2. Giao thức Serial

### 2.1. Dòng trạng thái

Firmware phát các dòng máy:

```text
SETTINGS {"dht":true,"mic":true,"ir_rx":true,"oled":true,"ir_tx":true}
SERVO: s1=90 s2=90 uptime_ms=... reset_reason=... brownout=0
WIFI_CONFIG ready 192.168.50.123 192.168.50.1
```

`WIFI_CONFIG` chỉ chứa:

- `state` (một trong `current`, `trying`, `ready`, `saved`, `restored`, `timeout`, `not_ready`, `save_failed`, `voice_busy`, `invalid`, `trial_active`, `mqtt_missing`).
- IPv4 local.
- IPv4 broker.

Không chứa SSID, mật khẩu Wi‑Fi hay mật khẩu MQTT.

### 2.2. Lệnh Wi‑Fi

```text
wifi status
wifi try <IPv4>\t<SSID>\t<password>
wifi save
wifi cancel
```

- Trường được phân tách bằng **tab**.
- IPv4 phải là literal hợp lệ, không bắt đầu bằng 0.
- SSID 1–32 byte; mật khẩu Wi‑Fi 8–63 byte; không chứa ký tự điều khiển/tab.
- Lệnh `wifi try` chứa mật khẩu trên dây serial; GUI che ô nhập và **che log** (`wifi try [ẩn thông tin Wi-Fi]`).
- Không đưa mật khẩu vào lịch sử shell, tài liệu hay chat.

Nguồn: [`serial_protocol.py`](../companion_control_gui/serial_protocol.py), [`Provisioning.cpp`](../ESP32-khung-code/final-code/Provisioning.cpp).

## 3. Trạng thái thử/lưu/hoàn tác

### 3.1. Máy trạng thái

```text
idle
  │ nhập SSID/mật khẩu/IP broker, bấm Thử
  ▼
trying
  │ Wi-Fi + MQTT chưa sẵn sàng
  ├── quá 45 giây và chưa từng ready ──► tự quay về cấu hình cũ (timeout)
  ├── connected + MQTT ──► ready
  │                          ├── bấm Lưu lâu dài ──► saved
  │                          ├── bấm Quay lại ──► restored
  │                          └── quá 180 giây ──► tự quay về (timeout)
  └── bấm Quay lại ──► restored
```

### 3.2. Quy tắc thời gian

| Tình huống | Thời hạn | Hành vi |
| --- | --- | --- |
| Chưa từng ready | **45 giây** | Tự khôi phục cấu hình cũ |
| Đã từng ready | **180 giây** (3 phút) | Đủ để thử D4 trước khi lưu |
| Đang voice busy | Hoãn khôi phục | Không cắt ngang thu/phát |
| Reboot trước khi lưu | — | Dùng cấu hình cũ |
| `wifi save` khi chưa ready/hết hạn | — | Trả `not_ready`, không lưu |

### 3.3. Điều kiện lưu

`wifi save` chỉ thành công khi:

- Đang có trial active.
- Wi‑Fi connected.
- MQTT connected.
- Chưa hết hạn trial.
- Ghi NVS thành công.

Nếu lưu thất bại, trial vẫn còn; có thể đọc trạng thái và thử lại.

### 3.4. Điều kiện từ chối

- Thiếu tài khoản/mật khẩu MQTT đã lưu → `mqtt_missing`.
- Đang có trial khác → `trial_active`.
- Đang voice busy → `voice_busy`.
- Cấu hình sai → `invalid`.
- Chưa từng ready → `not_ready`.

Nguồn: [`NetworkPolicy.h`](../ESP32-khung-code/final-code/NetworkPolicy.h), [`Provisioning.cpp`](../ESP32-khung-code/final-code/Provisioning.cpp), [`app.py`](../companion_control_gui/app.py).

## 4. Runbook chuyển ESP32 sang AP Armbian

### 4.1. Điều kiện tiên quyết

Chỉ bắt đầu khi tất cả đúng:

- [ ] AP `miu-gateway` đang hoạt động tại `192.168.50.1/24`; DHCP thực tế `.10–.254`, lease `60m`, dnsmasq listen `192.168.50.1`.
- [ ] Web `http://192.168.50.1:8091/` trả dashboard; đăng nhập được.
- [ ] Broker/Node-RED đang chạy; web báo MQTT connected.
- [ ] ACL/tài khoản MQTT mà ESP32 sẽ dùng đã được xác nhận tương thích. Nếu ESP32 đang giữ tài khoản không khớp `miu_device`/ACL, **dừng** và thống nhất cách cấp quyền hoặc dùng `Miu-Setup`.
- [ ] Có đường quản trị Ethernet/SSH để rollback nếu AP lỗi.
- [ ] Windows/WSL lab vẫn sẵn sàng làm phương án dự phòng.
- [ ] Không có lý do flash firmware; không flash trong bước này.

Lưu ý dải DHCP: cấu hình đang chạy là `--dhcp-range=192.168.50.10,192.168.50.254,60m` (dnsmasq listen `192.168.50.1`).

### 4.2. Các bước trên GUI

1. Cắm USB, mở `py app.py`, chọn **COM6**, bấm **Kết nối**.
2. Chờ GUI nhận `SETTINGS`; xác nhận đúng cấu hình hiện tại.
3. Mở tab **Wi‑Fi qua COM**.
4. Nhập:
   - **Tên Wi‑Fi:** `miu-gateway`
   - **Mật khẩu Wi‑Fi:** nhập trực tiếp vào ô bị che; không chép vào tài liệu.
   - **IPv4 máy chủ:** `192.168.50.1`
5. Bấm **Thử**. Không bấm **Lưu lâu dài** ngay.
6. Theo dõi `WIFI_CONFIG`:
   - `trying`: đang join/MQTT.
   - `ready`: đã có Wi‑Fi + MQTT; hiển thị IP local và broker.
   - `timeout`/`restored`: đã quay về cấu hình cũ.
7. Xác nhận IP local thuộc `192.168.50.0/24` (DHCP).
8. Mở dashboard Armbian (từ thiết bị trong AP) và kiểm tra:
   - ESP32 online/heartbeat.
   - DHT11 live hiện số thật.
   - Không có số giả khi mất mẫu.
9. **Thử D4 trong cửa sổ 3 phút**:
   - Nhấn D4, nói câu hỏi nhiệt độ/độ ẩm.
   - Nhấn lần hai để gửi.
   - Kiểm tra HTTP log, `playing`/`reply finished`, và nghe loa đọc **đủ hai số**.
   - Nếu STT/chat/TTS lỗi, xem đây là chưa đạt; không lưu chỉ vì Wi‑Fi/MQTT ready.
10. Chỉ khi Wi‑Fi + MQTT + DHT + D4 đều đạt: bấm **Lưu lâu dài**.
11. Xác nhận `WIFI_CONFIG saved`.
12. Kiểm tra thêm một lượt D4 độc lập, lịch sử/CSV qua ít nhất một chu kỳ lưu 60 giây.
13. Kiểm tra log/ô nhập không lộ mật khẩu.

### 4.3. Nếu thất bại

- **Không bấm Lưu.**
- Chờ tự động quay về (45 giây nếu chưa từng ready; 180 giây nếu đã ready) hoặc bấm **Quay lại**.
- Xác nhận ESP32 về mạng cũ và MQTT hoạt động.
- Nếu đã lỡ lưu cấu hình mới và cần quay lại Windows: dùng COM để thử/lưu lại hotspot Windows với tài khoản MQTT tương thích; nếu không còn COM, dùng `Miu-Setup`.
- Không reboot Armbian để "thử lại" nếu chưa được duyệt.

### 4.4. Sau khi lưu

- Không cần flash lại; firmware không thay đổi trong đợt này.
- Người dùng đã reset **ESP32** sau khi lưu; SQLite ghi boot ID `BOOT-A` → `BOOT-B`, dashboard online MQTT/DHT, D4 nghe đủ hai số sau reset.
- Không reboot Armbian trong đợt này; AP đang `autoconnect=off`, nên chưa có bằng chứng AP tự lên sau reboot.
- Ghi lại IP DHCP, thời điểm, log `WIFI_CONFIG`, kết quả D4 và CSV vào biên bản.

## 5. Rollback

### 5.1. Rollback Wi‑Fi ESP32 về Windows hotspot

Điều kiện: còn truy cập COM6 hoặc AP `Miu-Setup`.

**Qua COM:**

1. Kết nối COM6.
2. Tab **Wi‑Fi qua COM**.
3. Nhập SSID hotspot Windows, mật khẩu hotspot, IPv4 server nhìn từ hotspot (ví dụ `192.168.137.1` khi dùng hotspot Windows).
4. **Thử**, chờ `ready`, kiểm tra DHT/MQTT.
5. **Lưu lâu dài**.
6. Xác nhận `saved`; dashboard Windows có telemetry.

**Qua Miu-Setup:**

- Nếu không còn cấu hình hợp lệ/không join được, ESP32 mở AP `Miu-Setup` tại `192.168.4.1`.
- Kết nối AP, mở trang cấu hình, nhập Wi‑Fi/MQTT.
- Đây là đường dành cho thiết bị mới hoặc mất cấu hình; lưu ngay, không có bước thử tạm như COM.

### 5.2. Rollback AP Armbian về Wi‑Fi client cũ

Chỉ làm khi có quyền và có Ethernet/Tailscale quản trị:

```bash
sudo nmcli connection down miu-ap || true
sudo nmcli connection modify \
  'netplan-wlan0-TripT Gaming Zone' \
  connection.autoconnect yes
sudo nmcli connection up 'netplan-wlan0-TripT Gaming Zone'
```

Xác nhận:

```bash
nmcli -f GENERAL.STATE,GENERAL.CONNECTION device show wlan0
ip -brief addr show wlan0
ip route
```

Kỳ vọng: `wlan0` nhận IP từ mạng Wi-Fi dự phòng; default route vẫn ưu tiên `eth0`.

Nguồn: [`ARMBIAN_MIU_WIFI_AP.md`](06-trien-khai-van-hanh-khoi-phuc.md).

### 5.3. Khôi phục AP sau rollback

```bash
sudo nmcli connection up miu-ap
nmcli -f GENERAL.STATE,GENERAL.CONNECTION device show wlan0
ip -brief addr show wlan0
```

Không bật `autoconnect=yes` cho AP nếu chưa được duyệt; giữ Wi‑Fi client làm phương án dự phòng.

## 6. Ma trận lỗi thường gặp

| Triệu chứng | Nguyên nhân có thể | Xử lý |
| --- | --- | --- |
| `not_ready` khi bấm Lưu | Chưa connected/MQTT hoặc hết hạn | Đọc trạng thái, thử lại; không lưu mù |
| `timeout` | Sai SSID/mật khẩu, AP không phát, DHCP lỗi | Kiểm tra AP, nhập lại; ESP32 tự về cấu hình cũ |
| `mqtt_missing` | Chưa có tài khoản/mật khẩu MQTT trên thiết bị | Dùng `Miu-Setup` hoặc cấu hình trước |
| `voice_busy` | Đang thu/phát | Chờ xong rồi thử lại |
| `trial_active` | Đang có trial khác | Đọc trạng thái, chờ hết hạn hoặc Quay lại |
| `invalid` | IPv4/SSID/mật khẩu sai định dạng | Sửa theo 1–32/8–63/IPv4 |
| Wi‑Fi ready nhưng không có DHT | MQTT/ACL/topic sai, ESP32 chưa gửi state | Kiểm tra broker log, ACL, topic; không kết luận D4 đạt |
| D4 không phát lời | Groq/TTS/HTTP/loa lỗi | Xem log server + Serial; không lưu nếu chưa đạt |

## 7. Trạng thái tại bàn giao

| Hạng mục | Trạng thái |
| --- | --- |
| GUI COM6 | Đã chạy trên Windows; không chạy lại trong đợt tài liệu |
| Thử Wi‑Fi qua COM | Đã kiểm thử trước đó với hotspot Windows (hai SSID, DHCP `192.168.137.x`) |
| Rollback tự động | Đã kiểm thử với mạng không tồn tại; quay về và MQTT lại |
| Lưu cấu hình Windows | Đã lưu hotspot Windows; ESP32 nhận IP qua DHCP |
| Chuyển sang AP Armbian | **Đã Lưu lâu dài** bằng COM; người dùng đã xác nhận |
| Client Windows join AP | **Đã xác nhận**: vào trực tiếp `192.168.50.1:8091`, đăng nhập/đọc state live |
| ESP32 trên AP Armbian | Đã join, Save, reset; **post-reset verified** với boot ID `BOOT-A` → `BOOT-B` |
| Groq/TTS server-side trên Armbian | Đã đạt chat/STT/TTS 48.000 byte/19,22 giây |
| D4 trên Armbian | **Đã xác minh hai phiên**: nghe đủ hai số; reply 48.000/32.000 byte |
| Rollback Armbian | Quy trình có sẵn; **chưa chạy trên máy thật trong đợt này** |

Không dùng kết quả hotspot Windows hay TTS server-side để thay thế phép thử Armbian. D4/CSV, post-reset và Windows client trực tiếp đã đạt; **Armbian reboot/AP autoconnect, rollback, điện thoại/laptop khác và kiểm thử dài hạn vẫn chờ xác minh**.
