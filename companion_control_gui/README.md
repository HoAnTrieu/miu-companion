# Companion · Bảng điều khiển

Ứng dụng Windows nhỏ gọn để xem cấu hình ESP32 Companion, bật/tắt từng mô-đun,
thử lời chào/âm báo bằng tay và đọc log Serial. Cấu hình được firmware lưu trên
ESP32; ứng dụng không ghi cài đặt vào máy tính.

## Cài đặt và chạy

1. Cài Python 3.10 trở lên từ python.org và chọn **Add Python to PATH**.
2. Mở PowerShell trong thư mục này và cài pyserial:

   ```powershell
   py -m pip install pyserial
   ```

3. Chạy ứng dụng:

   ```powershell
   py app.py
   ```

Chọn cổng ESP32 (hiện là COM6) rồi nhấn **Kết nối**. Có thể nhấn **Quét
cổng** để cập nhật danh sách. Ứng dụng mở cổng ở 115200 baud, yêu cầu cấu hình
hiện tại từ ESP32 và chỉ mở điều khiển sau khi nhận được dòng `SETTINGS` hợp lệ.
Nếu thiết bị vừa khởi động hoặc phản hồi chậm, trạng thái sẽ là “stale”; dùng
**Đọc cấu hình** để thử lại hoặc kết nối lại.

## Điều khiển

- Năm trạng thái DHT11, Mic INMP441, nhận IR, OLED và phát IR phản ánh snapshot
  gần nhất ESP32 xác nhận. Nút không đổi trạng thái lạc quan; cần phản hồi từ
  thiết bị trước khi giao diện cập nhật.
- **Thử lời chào (g)** và **Thử âm báo (t)** chỉ gửi lệnh khi bạn bấm. Lời chào
  lúc khởi động vẫn do firmware phát một lần. Hai nút nằm trong tab
  **Loa và lệnh Serial**.
- Tab **Thử servo** cho phép gửi góc nguyên 60–120° riêng cho MG90S/SG90 hoặc
  gửi cả hai cùng lúc. Sau khi cấp 5 V riêng cho servo và nối chung GND,
  thử từng servo trước. **Đọc** hiển thị góc đã ra lệnh, uptime và lý do reset
  gần nhất. **Ngắt PWM** dừng tín hiệu điều khiển cả hai, không ngắt nguồn 5 V.
  GUI không gửi lệnh quay khi mở hoặc kết nối.
- Serial console chỉ đọc. Ô lệnh thủ công gửi một dòng tùy ý; hãy kiểm tra lệnh
  trước khi gửi. Phát lại IR hoặc bật chế độ tự động có thể tác động thiết bị
  bên ngoài. Ứng dụng không tự gửi lệnh IR.

## Đổi Wi-Fi qua COM

Sau khi nạp firmware hỗ trợ, kết nối COM và mở tab **Wi-Fi qua COM**.
Nhập tên mạng, mật khẩu và **IPv4 của máy chủ nhìn từ mạng mới**. Khi thử
hotspot Windows đang chạy máy chủ, dùng IP của card hotspot (máy thử:
`192.168.137.1`). Miu lấy IP qua DHCP và giữ cổng, tài khoản MQTT đã lưu.
Tab này dành cho Miu đã từng cấu hình MQTT; thiết bị mới vẫn dùng `Miu-Setup`.

- **Thử:** cấu hình mới chỉ chạy tạm. Miu tự quay về mạng cũ nếu sau 45 giây
  chưa kết nối được Wi-Fi và MQTT.
- **Lưu lâu dài:** chỉ bật sau khi Miu xác nhận đã nối cả Wi-Fi và MQTT.
  Có thể thử D4 trước khi lưu. Lượt thử tự hết hạn sau ba phút tính từ lúc bắt đầu.
- **Quay lại:** dùng lại cấu hình cũ. Khởi động lại trước khi lưu cũng dùng
  cấu hình cũ. Mật khẩu Wi-Fi được che trên ứng dụng và không hiện trong log.

## Cổng COM và an toàn

Chỉ một ứng dụng có thể giữ cổng COM tại một thời điểm. Đóng Serial Monitor,
Arduino IDE Serial Monitor hoặc ứng dụng khác đang dùng cổng trước khi kết nối.
Nếu cổng bận, ứng dụng sẽ báo lỗi; đóng chương trình kia rồi thử lại. Nút ngắt
kết nối đóng cổng một cách an toàn. Có thể rút cáp hoặc ngắt kết nối bất kỳ lúc
nào.

## Chạy kiểm thử giao diện/Serial

Trong PowerShell:

```powershell
py -m unittest discover -s tests -v
```

Các bài kiểm thử dùng cổng giả, không truy cập thiết bị thật hoặc cổng COM.
