# Companion Lab

> Chế độ live lấy số đo từ **ESP32 thật** (`miu-body-01`). Các phần ghi rõ *lab mô phỏng* dùng thiết bị ảo riêng.
> Đã xác nhận Wi‑Fi AP Armbian, số đo thật và lời đáp trên loa ESP32. Chưa kiểm tra AP sau reboot Armbian hoặc độ ổn định dài hạn.

## Vận hành bản Miu LAN hiện tại

- Lab mặc định chỉ mở tại `http://127.0.0.1:8091/`. Sao chép `.env.example` thành `.env`, đặt `MIU_INITIAL_ADMIN_PASSWORD` ít nhất 12 ký tự trước lần khởi tạo đầu tiên, rồi đăng nhập `admin`.
  Thay đổi mật khẩu ở tab **Cài đặt & dữ liệu**. HTTP LAN không mã hóa;
  không mở cổng 8091 ra Internet.
- Groq key nhập trong tab cài đặt, được mã hóa vào SQLite trong volume `telemetry_data`;
  tệp `miu.fernet-key` cùng volume là thành phần bắt buộc của bản sao lưu.
  Sao lưu cả SQLite lẫn tệp này, không gửi key qua chat hoặc đưa vào mã nguồn.
- Chỉ bật `MIU_LIVE_ENABLED=true` khi chạy cùng broker/Node-RED và ESP32 thật.
  Dữ liệu `lab` giả lập không được hiển thị như mẫu thật. API duy trì 396 ngày
  với tối đa một mẫu/phút; tab cài đặt tải CSV theo khoảng tối đa 31 ngày.
- Bật VieNeu tùy chọn với `docker compose --profile voice up -d tts`; kiểm tra
  log `VieNeu Nano ready`. Web gọi TTS, đổi WAV mono 24 kHz thành μ-law 16 kHz.
  Firmware mới tải bản trả lời hoàn chỉnh trong worker HTTP rồi loop phát I2S;
  nếu không đủ RAM hay HTTP lỗi, bản phát bị từ chối, không phát một phần.
  Một lượt trên Armbian ARM64 tạo clip 48.000 byte trong 19,22 giây; chưa đo tải dài hạn.
- ESP32 nhấn GPIO4 lần đầu để nghe, lần nữa để gửi; mic tối đa 8 giây.
  Không flash lại nếu chưa có xác nhận BOOT mới cho **lần flash đó**.
  Biên dịch một luồng: `arduino-cli compile -j 1 --fqbn esp32:esp32:esp32 ESP32-khung-code/final-code`.
- Servo chỉ đặt mục tiêu trong 60–120°, mỗi nhịp 25 ms một trục đi 1°.
  **Nguồn 5 V riêng cho servo và GND chung** vẫn bắt buộc; phần mềm không
  ngăn được sụt áp nếu nguồn cấp thiếu. IR chỉ phát khi có lệnh rõ ràng.
- Khi chuyển sang Wi‑Fi do Armbian phát: kiểm tra DHCP/AP, broker, Node-RED và web qua IP LAN,
  rồi thử và lưu cấu hình ESP32 qua [app COM](../../companion_control_gui/README.md).
  Xem [hướng dẫn Armbian](../../TAI_LIEU_BAO_CAO/06-trien-khai-van-hanh-khoi-phuc.md).

Chi tiết và bằng chứng: [báo cáo Miu IoT](../../TAI_LIEU_BAO_CAO/07-kiem-thu-va-gioi-han.md).

### Đường kết nối Groq trên Windows/WSL

Chỉ khi WSL không kết nối trực tiếp được tới Groq, chạy từ PowerShell trong
thư mục `companion-lab`:

```powershell
$route = (wsl.exe -d Ubuntu-24.04 -- ip -j -4 route get 1.1.1.1 | ConvertFrom-Json)[0]
python .\windows_groq_relay.py --listen $route.gateway --allow $route.prefsrc
```

Giữ tiến trình trên chạy và đặt `MIU_GROQ_HTTPS_PROXY` trong `.env` thành
`http://<gateway-WSL>:18137`; sau đó chạy `docker compose up -d --no-deps web`
từ WSL. Relay chỉ nhận từ IP WSL đã chỉ định và chỉ chuyển TLS
tới `api.groq.com:443`. Nó không cần Groq key. Trên Armbian hoặc khi WSL kết
nối trực tiếp lại được, bỏ biến này. Sau khi Windows khởi động lại, cần mở
lại relay; nếu gateway WSL đổi, cập nhật `.env` trước khi tạo lại web.

## Lưu trữ hướng dẫn giai đoạn lab cũ

Lab chạy **hai thiết bị MQTT giả lập độc lập**: `miu-body-sim` có heartbeat,
trạng thái OLED và servo; `room-sim` tự lấy mẫu DHT11 và nhận mã IR khi bấm thử.
Tắt Room không làm Miu Body offline, và ngược lại. Trình duyệt
hiển thị trạng thái do thiết bị báo, cùng biểu cảm đang nghe, nghĩ, nói của
phiên trò chuyện. Mic và loa là của laptop. Không điều khiển ESP32 thật.
Groq được gọi từ backend; lịch sử gửi mỗi lượt bị giới hạn để chừa khoảng an toàn
dưới giới hạn ngữ cảnh 8k token. Khi Groq kết thúc lượt vì hết giới hạn sinh,
Miu lưu ghi chú truyện ngắn cùng đoạn cuối và chờ người dùng bấm **Tiếp tục câu chuyện**;
không tự gọi thêm lượt hay tự phát sinh tải CPU/TTS nền. Đây là trạng thái trong
phiên trình duyệt, chưa lưu bền qua tải lại trang.
Miu chớp mắt, liếc nhẹ, chú ý khi nghe và đổi nét mặt theo ngữ cảnh. Web vẽ
trên canvas 128×64 bằng [bộ dáng và nhịp OLED dùng chung](../../ESP32-khung-code/oled-face/oled_face/FaceProfile.inc).
`POST /api/chat` trả tên nét mặt ở `reaction.mood`; app có thể dùng cùng tên
qua lệnh Serial `face react <mood>` của firmware tích hợp.
Nét mặt tự trở về biểu cảm đang đặt và không tự phát lệnh servo. Lab chỉ điều
khiển simulator.

## Đo tài nguyên VieNeu-TTS trước khi chạy trên TV box

Trên trang Miu, mở **Cài đặt giọng Miu** để chọn **Trúc Ly** (mặc định),
**Mai Anh** hoặc **Ái Hân**, rồi bấm **Nghe thử**. Lựa chọn được lưu trong
trình duyệt và áp dụng cho các câu trả lời sau đó.

Để bật VieNeu Nano trong lab, dùng `docker compose --profile voice up --build`
thay cho lệnh chạy thường. **Nếu lab đã chạy bằng `docker compose up` thông
thường, worker `tts` sẽ không chạy và giao diện sẽ báo dùng giọng trình duyệt.**
Chỉ cần bật riêng worker, không cần khởi động lại web/Node-RED/simulator:

```sh
docker compose --profile voice up -d tts
docker compose --profile voice ps tts
docker compose --profile voice logs --tail=20 tts
```

Nếu gọi từ PowerShell trên laptop này, thêm `wsl.exe -d Ubuntu-24.04 --`
trước mỗi lệnh. Chờ log `VieNeu Nano ready on port 8001`, mở
<http://localhost:8091>, chọn **Cài đặt giọng Miu → Nghe thử**. Khi WSL hoặc
container dừng, chạy lại lệnh bật worker trước khi thử. Không bỏ profile
`voice` chỉ để sửa thông báo lỗi: worker được giữ tùy chọn vì giới hạn CPU/RAM.
Lần đầu worker tải model vào volume `voice_models`.
Worker chỉ nhận một lượt tổng hợp tại một thời điểm, có giới hạn 1 CPU và
768 MiB; gateway không nạp model vào tiến trình web. Bản đọc dài được chia tại
dấu câu hoặc khoảng trắng, tối đa 300 ký tự mỗi đoạn; ghép tối đa hai câu trọn
vẹn hoặc các vế câu có dấu chấm phẩy vào một lượt tổng hợp để giảm số lần chờ.
Trong khi phát WAV
hiện tại, gateway tạo trước WAV kế tiếp; worker vẫn chỉ tổng hợp một lượt tại
một thời điểm. Miu nghỉ khoảng 250 ms sau câu, ngắn hơn sau vế có dấu phẩy/chấm phẩy.
Phần chữ luôn hiện
đầy đủ. Khi
VieNeu lỗi hoặc chưa sẵn sàng, Miu thử đọc phần còn lại bằng giọng trình duyệt. Dùng
`docker compose --profile voice stats` để theo dõi riêng container `tts` và
gateway trong lúc nghe thử.

`bench_vieneu.py` chạy Nano và xuất ba WAV giọng Ái Hân; không cần bật hoặc
thay đổi gateway. Chuẩn bị môi trường Python riêng có `vieneu==3.8.7`.
Lượt đầu có thể tải model; đo lại với cache sẵn để tách thời gian tải khỏi
thời gian tổng hợp. Ví dụ trên Linux/WSL, từ thư mục lab:

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 taskset -c 0 python bench_vieneu.py /tmp/miu-voice --fast
```

CPU `100%` tương đương dùng hết một CPU logic. Script in thời gian khởi động,
thời gian tạo từng WAV, CPU trung bình/đỉnh mẫu và RAM đỉnh của tiến trình.
`--fast` dùng chế độ 8 bước. Báo cáo Linux của tiến trình TTS và `docker stats`
của các container lab là hai phép đo riêng.

Mốc thử trên laptop Ryzen 5 3550H/WSL x86-64, model đã có trong cache:
5 container lab dùng khoảng 176–177 MiB RAM khi rảnh. Tiến trình Nano chạy
riêng với `--fast` đạt đỉnh khoảng 491–494 MiB RAM. Với 1 CPU logic, hai
câu hội thoại mất 2,7–2,9 giây và câu có số mất 6,9 giây; với 2 CPU logic
thời gian lần lượt là 1,9–2,3 giây và 4,2 giây.

Trên Magicsee N5 Max 4 GB, đo khi các dịch vụ IoT vẫn hoạt động: lấy mốc CPU/RAM
trước khi chạy TTS, rồi đo lúc tải model, trong chuỗi hội thoại liên tiếp và
sau khi dừng phát. Theo dõi cả RAM còn dùng được, swap và tình trạng thiết bị
offline/ACK chậm. Thử một yêu cầu TTS mỗi lần và giới hạn một CPU logic trước.
Giữ giọng đọc của trình duyệt nếu độ trễ hoặc tải ảnh hưởng tới lab. Số đo WSL
x86 chỉ dùng để sàng lọc; chưa xác nhận hiệu năng trên ARM64.

Đo so sánh sau khi model đã nạp (WSL2/x86, không phải Magicsee ARM64), cùng
hai câu tiếng Việt (158 ký tự riêng, 159 ghép), giọng Trúc Ly:
hai request một câu/lượt lần lượt mất 12.18 giây tổng; một request ghép hai câu
mất 9.31 giây, giảm khoảng 24% thời gian và một lượt round-trip tổng hợp.
CPU xấp xỉ 100% của một lõi trong cả hai phép đo. RAM container tại cuối đo
659.4 MiB, đỉnh cgroup 660.3 MiB trên giới hạn 768 MiB; không ghi nhận OOM.
Đây là một mẫu kiểm tra trên WSL2/x86, không phải dự báo độ trễ hay RAM trên
TV box ARM64.

## Chạy trên laptop

### Telemetry đã lưu và kiểm thử MQTT an toàn

Lab ghi mẫu DHT11 giả lập qua **Room MQTT → Node-RED → topic ingest → SQLite** vào
volume `telemetry_data`. `GET /api/v1/telemetry/lab/room-sim` trả mẫu và trạng thái
`fresh`/`stale`/`no-data`; giao diện gắn nhãn mẫu giả lập, không nhận là cảm biến
vật lý. Thử broker mà **không đụng lệnh thiết bị**:

```sh
python live_probe.py --host <IP-broker>
```

Broker xác thực dùng biến môi trường `MIU_MQTT_USER` và `MIU_MQTT_PASSWORD`
trong phiên chạy, không đặt vào lệnh, URL hoặc tài liệu. Probe chỉ publish
không-retain tại `miu/v1/probe/<nonce>/telemetry`; broker round-trip **không**
chứng minh Node-RED đã lưu dữ liệu. Phép thử này thuộc môi trường lab.

Trong thư mục này, chạy `docker compose up --build` từ WSL và giữ cửa sổ
terminal mở. Nếu đang đứng tại đây trong PowerShell, chạy
`wsl.exe -d Ubuntu-24.04 -- docker compose up --build`. Trên laptop này,
WSL có thể tự dừng khi chỉ còn các container chạy nền.

- Web: <http://localhost:8091>
- Node-RED editor của lab: <http://localhost:1891>
- Broker lab bind `127.0.0.1:1883` mặc định; topic theo node dùng tiền tố
  `smartroom/lab/companion/{miu-body-sim|room-sim}/`.

Mở web, xác nhận hai thẻ **Miu Body** và **Room** đều trực tuyến. Bấm **Gửi mẫu DHT11** và **Gửi mã IR**, rồi đối chiếu mã mẫu trong
**Nhật ký truyền** với Debug trong Node-RED. Bấm câu hỏi gợi ý và **Gửi**.
Để thử, bấm **Nói với bé**, nói “Chào bé, nhìn sang trái đi” và bấm **Dừng ghi**.
Có thể gõ y nguyên câu đó nếu chưa có Groq key. Các câu lệnh hướng nhìn rõ ràng
(trái/phải/giữa/lên/xuống) được xử lý bằng danh sách lệnh xác định; hội thoại
thông thường vẫn qua Groq. Trình duyệt đọc câu trả lời khi có giọng phù hợp,
và luôn hiển thị bản chữ.

### Lệnh giọng nói trong lab

Lệnh rõ ràng có thể gõ vào ô chat hoặc nói qua mic sau khi Groq chép lời:

- `Bé nhìn sang trái/phải/giữa`, `ngẩng lên`, `cúi xuống`: điều khiển pan/tilt
  của **Miu Body giả lập** trong giới hạn 60–120°.
- Bấm **Gửi mã IR** trước, sau đó nói `học remote tivi vào slot 2`; nói
  `bật tivi bằng mã slot 2` để phát lại mã NEC đã học trong **Room giả lập**.
  Lab/API dùng slot 1–4; chưa có mã thì lệnh bị từ chối. Giao diện Serial firmware còn có slot 0.
- `đừng quay trái`, câu hỏi như `bé đang nhìn trái à?`, hoặc mã IR không có
  slot sẽ không kích hoạt thiết bị. Lệnh chỉ được báo “đã” sau khi Node-RED
  chuyển và simulator trả `applied`.

Đây là hành vi mô phỏng: không phát IR thật, không quay servo thật và không
đụng topic live/ESP32. Muốn thử lại từ đầu, bấm **Gửi mã IR** để tạo một frame
giả mới rồi học vào slot khác hoặc ghi đè slot cũ.

## Thử OLED và servo

Trong mục **Bàn thử kỹ thuật**, chọn một trong sáu biểu cảm đang dùng
trên Companion. Chỉnh pan (MG90S) và tilt (SG90) trong khoảng 60–120° rồi bấm gửi.
Hình mô phỏng đổi theo trạng thái báo từ bé; giá trị trên thanh trượt là góc
đang soạn. Không có phép đo vị trí servo hoặc lệnh xuống ESP32 thật.

## Hợp đồng API v1

Các bước tiếp theo cho stack giả lập, simulator riêng, API `/api/v1/devices` và
chiến lược chuyển sang hai vai trò ESP32 được ghi trong
[tài liệu kiến trúc và giao thức](../../TAI_LIEU_BAO_CAO/01-kien-truc-va-giao-thuc.md).

| HTTP API của lab | Dữ liệu gửi |
| --- | --- |
| `GET /api/v1/device/state` | Đọc `online` và `device`: `source`, `boot_id`, `revision`, `uptime_ms`, `face`, `servo`, `dht`, `ir` |
| `POST /api/v1/device/commands` | `{"action":"face.set","params":{"expression":"happy"}}` |
| `POST /api/v1/device/commands` | `{"action":"servo.set","params":{"pan_angle":80,"tilt_angle":105}}` — có thể gửi riêng một trục |
| `POST /api/v1/device/commands` | `{"action":"dht.sample","params":{}}` hoặc `{"action":"ir.receive","params":{}}` |

Gateway gắn `v: 1`, `device_id`, `id`, `sent_ms` và `expires_ms`
rồi gửi `{device_id}/request`. Node-RED kiểm tra loại lệnh theo node, trả
`{device_id}/routed` theo cùng `id` và chuyển lệnh vào `{device_id}/command`.
Simulator trả `{device_id}/result` và phát `{device_id}/state`; các topic
lệnh và phản hồi dùng QoS 1 và không retain. Cùng một `id` trong bộ nhớ đệm của
thiết bị không áp dụng hai lần. Lệnh quá hạn bị từ chối.

- `200 applied`: nhận cả `node_red_at` và kết quả thiết bị, kèm `state`.
- `400`: lệnh hoặc tham số không hợp lệ; `409 rejected`: thiết bị từ chối.
- `503`: gateway hoặc thiết bị offline; `504`: chờ quá hạn. Phản hồi `routed`
  nghĩa là Node-RED đã chuyển nhưng chưa có kết quả; `unconfirmed` nghĩa là
  chưa thấy xác nhận chuyển lệnh. Timeout không đảm bảo trạng thái chưa đổi;
  đọc lại `device/state` trước khi thao tác tiếp.

`GET /api/v1/devices` liệt kê vai trò, khả năng và online riêng; đọc snapshot tại
`GET /api/v1/devices/{id}/state`. Thiết bị báo trạng thái mỗi 2 giây; gateway coi node offline nếu quá 7 giây
không thấy heartbeat. Mẫu DHT11 cập nhật định kỳ; góc `applied` là mục tiêu đã
áp dụng trong mô phỏng, không phải phản hồi đo góc cơ khí. Endpoint `/api/mock/*`
cũ vẫn hỗ trợ để thử tương thích.

## Bật Groq khi có key

Tạo `.env` ngay trong thư mục này và đặt `GROQ_API_KEY` vào đó. Chạy lại
`docker compose up --build` để cập nhật backend. Key không được đưa xuống trình duyệt
và `.env` không được đóng gói vào image. Sau khi dừng ghi, app chép lời qua
Groq rồi tự gửi vào hội thoại. Nút **Chép lời để sửa** cho phép đưa bản chép
vào ô nhập để sửa và gửi lại. Bản ghi vẫn có thể nghe lại trong trình duyệt.
Chat dùng `openai/gpt-oss-120b`; nếu không có key, web ghi rõ **AI phản hồi mẫu**.

## Trước khi chuyển sang Armbian

Giữ topic lab tách với ESP32 thật. Dùng broker đã xác thực và flow riêng trên
Node-RED có sẵn, thay vì bê cấu hình broker cho phép kết nối ẩn danh từ lab.
Phục vụ web qua HTTPS khi mở từ laptop sang máy khác để trình duyệt cấp quyền
mic. Sau khi thử mock đạt, chuyển từng nguồn dữ liệu sang thiết bị thật và hiển
thị tuổi của mẫu, trạng thái offline và xác nhận từ thiết bị.
