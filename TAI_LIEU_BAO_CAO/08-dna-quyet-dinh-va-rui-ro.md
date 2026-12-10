# 08 — DNA dự án: quyết định thiết kế, điểm lệch và rủi ro

Chương này tổng hợp những quy ước có ích từ bản DNA khảo sát sau khi đối chiếu với mã nguồn, cấu hình và bằng chứng triển khai. Đọc chương này trước khi thay đổi luồng dữ liệu hoặc triển khai.

## 1. Những gì cần giữ khi thay đổi

| Quyết định | Hệ quả khi sửa |
| --- | --- |
| Miu chạy trong LAN, với Groq là phụ thuộc bên ngoài | Mất đường tới Groq không làm dashboard, MQTT hoặc lịch sử ngừng chạy. STT/chat qua Groq không dùng được; VieNeu chạy nội bộ và cần có mô hình sẵn. Xác minh kết nối ngoài và TTS riêng khi chẩn đoán. |
| Một ESP32 vật lý, hai vai trò logic Body và Room | `miu-body-01` là danh tính phần cứng; Room không phải board thứ hai. Kiểm tra riêng hợp đồng API, topic request, allowlist Node‑RED và handler firmware. |
| `state` và `ingest` có nhiệm vụ khác nhau | Số trực tiếp lấy từ `state` hợp lệ gần nhất; lịch sử chỉ ghi từ `ingest`, tối đa một mẫu/phút. Không lấy mẫu SQLite làm số trực tiếp hoặc trộn `mock` với `live`. |
| Lệnh và audio đi hai đường | MQTT truyền trạng thái và lệnh `v: 1`; HTTP truyền bản ghi và lời đáp D4. Khi thay giới hạn byte hoặc thời gian chờ, đối chiếu gateway, codec và firmware cùng lúc. |
| Hai xác nhận cho một lệnh thiết bị | `routed` chứng minh Node‑RED nhận và chuyển; `result.status=applied` mới là xác nhận phần mềm thiết bị đã xử lý. `504` không cho biết chắc phần cứng có thực thi hay chưa. Không gửi lại IR tự động. |
| Khóa chân phần cứng và xác nhận BOOT theo từng lần flash | Dùng [sổ chân](../PINOUT_AND_FLASH_RULES.md) và [chương firmware](02-phan-cung-pinout-firmware.md). Biên dịch thành công không chứng minh board đã chạy hay người dùng đã nghe loa. |

## 2. Điểm lệch đã xác minh từ bản DNA

| Điểm lệch | Kết luận audit |
| --- | --- |
| Có nhánh Node‑RED cho Room nên HTTP Room đã hoạt động end-to-end | **Chưa đúng.** [`execute_live`](../IOT_server_docker/companion-lab/lab.py) đang đổi mọi lệnh live sang danh tính và topic request của Body. [`flows.armbian.json`](../IOT_server_docker/companion-lab/flows.armbian.json) từ chối action Room trên topic Body. Kiểm thử cutover đã publish MQTT **trực tiếp** vào topic Room để chứng minh nhánh định tuyến; không đi qua HTTP và không chứng minh firmware thực thi `dht.sample`. Đã tái hiện điểm lệch bằng phép thử cục bộ, không gửi lệnh lên ESP32. |
| Có tên action trong API/flow là firmware đã hỗ trợ | [`device_protocol.py`](../IOT_server_docker/companion-lab/device_protocol.py) kiểm tra tham số trước khi publish; không chấp nhận `ir.list`, `audio.play` hoặc `audio.stop`. Handler trong [`final-code.ino`](../ESP32-khung-code/final-code/final-code.ino) cũng không thực thi `dht.sample` hay `ir.list` qua MQTT. DHT tự gửi số đo định kỳ, D4 dùng HTTP. |
| `504` là chắc chắn chưa thực thi; lệnh muộn có audit log riêng | [`lab.py`](../IOT_server_docker/companion-lab/lab.py) đợi tối đa 5,5 giây; live trả `unconfirmed` nếu thiếu một trong hai xác nhận. Sau khi trả kết quả, gateway bỏ mục chờ. Không có nhật ký audit bền cho lệnh đến muộn. Firmware chỉ nhớ kết quả lệnh gần nhất trong RAM. |
| Key trong `.env` chắc chắn còn hiệu lực | Audit chỉ xác nhận `.env` của lab có giá trị `GROQ_API_KEY` đúng dạng key. Không in, thử hay sao chép giá trị; không biết key còn hiệu lực không. Gateway ưu tiên key lưu trong SQLite/Fernet rồi mới dùng biến môi trường; Compose Armbian không khai báo biến key Groq. |

## 3. Rủi ro vận hành cần phân biệt

- **Bí mật và bản sao lưu:** giữ SQLite và khóa Fernet cùng phạm vi sao lưu đã mã hóa; không đưa `.env`, cấu hình MQTT, mật khẩu provisioning hoặc khóa vào bộ tài liệu. Nếu nghi `.env` đã bị chia sẻ, thu hồi và thay key tương ứng. Việc chuyển key vào dashboard không tự thu hồi key cũ.
- **Dashboard và Node‑RED là hai ranh giới khác nhau:** đăng nhập dashboard không bảo vệ editor/API quản trị Node‑RED. Trong đợt triển khai, API quản trị Node‑RED từ máy chủ phản hồi mà không cần token; cần kiểm tra và giới hạn quyền trước khi mở cho người khác. Dashboard Miu vẫn phục vụ HTTP trên AP; cổng audio thiết bị chưa xác thực danh tính ESP32.
- **Sau khi mất điện:** đã kiểm tra lưu Wi‑Fi và reset ESP32. Chưa reboot Armbian, và AP đang `autoconnect=no`. Nếu dashboard mất sau khi box khởi động lại, quản trị qua Ethernet hoặc SSH trước khi thay cấu hình AP.
- **Hai lượt D4 thành công không phải kiểm thử tải:** đã nghe cả hai số và xác nhận các clip trên Armbian; chưa đo độ ổn định nhiều lượt trong thời gian dài hoặc khi TTS tranh tài nguyên với các dịch vụ khác.

## 4. Đọc tiếp theo công việc

- **Bảo trì backend:** [hợp đồng API](01-kien-truc-va-giao-thuc.md#6-hợp-đồng-http) → [MQTT và HTTP audio](03-mqtt-nodered-va-http-audio.md) → [xác thực và dữ liệu](04-dashboard-lich-su-xac-thuc-csv.md).
- **Đấu lại hoặc đổi Wi‑Fi ESP32:** [pinout/firmware](02-phan-cung-pinout-firmware.md) → [runbook COM](05-cong-cu-com-va-chuyen-wifi.md).
- **Trực vận hành hoặc chuẩn bị nghiệm thu:** [triển khai và khôi phục](06-trien-khai-van-hanh-khoi-phuc.md) → [bằng chứng kiểm thử và giới hạn](07-kiem-thu-va-gioi-han.md). Tách rõ hành vi xác minh trong mã, phép thử cục bộ và kết quả thật trên Armbian.
