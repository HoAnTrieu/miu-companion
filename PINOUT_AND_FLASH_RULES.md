# Pinout và quy tắc nạp firmware

![Sơ đồ nối module với ESP32](docs/assets/miu-wiring.svg)

| Module | GPIO ESP32 | Nguồn và lưu ý |
| --- | --- | --- |
| OLED SH1106 | SDA 21, SCL 22 | 3,3 V, GND, địa chỉ I²C `0x3C` |
| Mic INMP441 | BCLK 32, WS 33, DOUT 35 | 3,3 V; GND và L/R nối GND. GPIO35 chỉ nhận tín hiệu |
| Ampli MAX98357A | BCLK 26, WS 25, DIN 27 | VIN 5 V, GND; loa 8 Ω nối OUT+ và OUT−, không nối một cực loa vào GND |
| DHT11 | DATA 13 | Module 3,3 V, GND |
| IR thu | OUT 16 | Module 3,3 V, GND |
| IR phát V1.2.1 | DAT 17 | Module 3,3 V, GND; TV đã thử ở gần, điều hòa chưa nghiệm thu |
| Servo MG90S | PWM 23 | Nguồn 5 V riêng, GND chung với ESP32 |
| Servo SG90 | PWM 14 | Cùng nguồn 5 V riêng cho servo; servo giới hạn 60–120° |
| Nút D4 | GPIO4 | Nút thường hở nối xuống GND; pull-up nội, dùng để nghe/gửi |

Giữ hàng V của board mở rộng ở **3,3 V**. ESP32 dùng nguồn USB, không cấp dòng servo từ ESP32. Không mắc chung hai đường dương của nguồn servo và ESP32. Kiểm tra nhãn chân trên từng module, ngắt nguồn trước khi đấu dây, và không coi chân ngoài bảng là chân rảnh.

Tạo `LocalProvisioning.h` từ [mẫu](ESP32-khung-code/final-code/LocalProvisioning.example.h), đặt mật khẩu riêng cho AP thiết lập, rồi biên dịch. **Biên dịch không nạp board.** Khi nạp thật, kiểm tra đúng cổng USB và xác nhận giữ BOOT cho đúng lần nạp trước khi bắt đầu. Không đưa `LocalProvisioning.h` lên Git.
