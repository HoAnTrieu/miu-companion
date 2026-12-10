# 06 — Triển khai, vận hành và khôi phục (Windows/Armbian)

**Nguồn chính:** [`compose.yaml`](../IOT_server_docker/companion-lab/compose.yaml) · [`compose.armbian.yaml`](../IOT_server_docker/companion-lab/compose.armbian.yaml) · [`companion-lab/README.md`](../IOT_server_docker/companion-lab/README.md) · `ARMBIAN_MIU_WIFI_AP.md` · `IOT_server_docker/README.md` (khảo sát lịch sử) · kế hoạch `2026-12-11-miu-armbian-cutover.md`

> Tài liệu vận hành không chứa mật khẩu. Khi cần nhập secret, nhập trực tiếp trên máy đích hoặc qua dashboard; không dán vào chat, tài liệu, lệnh shell lưu lại hay file trong repo.

## 1. Hai môi trường

| Tiêu chí | Windows/WSL lab | Armbian X96 Max+ |
| --- | --- | --- |
| Mục đích | Phát triển, thử thiết bị thật, fallback | Máy chủ LAN/AP chính |
| Web | `127.0.0.1:8091` mặc định trong bản GitHub | `192.168.50.1:8091` mặc định trong bản GitHub |
| Broker | Lab `:1883`, anonymous | Broker hiện có, xác thực + ACL |
| Node-RED | `127.0.0.1:1891` | `:1880`, flow hiện có + flow Miu |
| Dữ liệu | Volume Windows/WSL | Volume riêng trên Armbian |
| TTS | Profile `voice`, container riêng | Container `tts`, không publish cổng |
| ESP32 | Hotspot Windows `Miu-IoT` | Đã Save + reset; **post-reset verified** qua boot ID `BOOT-A` → `BOOT-B` |
| Groq | Key trong SQLite/Fernet Windows | Đã nhập trên Armbian; không copy |

Không dùng chung dữ liệu/secret giữa hai môi trường. Không copy `.env`, SQLite, file khóa Fernet hay secret từ Windows sang Armbian.

## 2. Vận hành Windows/WSL

### 2.1. Khởi động lab

Từ WSL:

```bash
cd IOT_server_docker/companion-lab
cp .env.example .env
# Đặt MIU_INITIAL_ADMIN_PASSWORD (ít nhất 12 ký tự) trong .env trước lần đầu.
docker compose up --build
```

Từ PowerShell:

```powershell
# Từ thư mục IOT_server_docker/companion-lab, sau khi đã tạo và cấu hình .env:
wsl.exe -d Ubuntu-24.04 -- docker compose up --build
```

Đường dẫn WSL thay đổi theo máy; dùng đúng mount hiện tại.

Địa chỉ:

- Web: `http://localhost:8091`
- Node-RED lab: `http://localhost:1891`
- MQTT: `1883`
- Dữ liệu: volume `telemetry_data` → `/app/data/miu.sqlite3`

### 2.2. TTS tùy chọn

```bash
docker compose --profile voice up -d tts
docker compose --profile voice logs --tail=20 tts
```

Chờ log `VieNeu Nano ready on port 8001`. Nếu lab đã chạy không có profile `voice`, worker TTS không chạy và UI báo dùng giọng trình duyệt. Không bỏ profile để "sửa lỗi"; bật đúng worker.

### 2.3. Groq relay trên Windows/WSL

Chỉ dùng khi WSL không kết nối trực tiếp được tới Groq:

```powershell
$route = (wsl.exe -d Ubuntu-24.04 -- ip -j -4 route get 1.1.1.1 | ConvertFrom-Json)[0]
python .\windows_groq_relay.py --listen $route.gateway --allow $route.prefsrc
```

Đặt `MIU_GROQ_HTTPS_PROXY=http://<gateway-WSL>:18137` trong `.env`, rồi:

```bash
docker compose up -d --no-deps web
```

Relay chỉ chuyển TLS tới `api.groq.com:443`, không cần Groq key. Sau reboot Windows phải mở lại relay; nếu gateway WSL đổi, cập nhật `.env`.

### 2.4. Hotspot Windows

- SSID dùng trong giai đoạn Windows: `Miu-IoT`, 2,4 GHz, tắt tự động tắt khi không có thiết bị.
- Server nhìn từ hotspot: `192.168.137.1`.
- ESP32 đã lưu cấu hình và nhận địa chỉ qua DHCP của hotspot.
- Đây là môi trường thử dự phòng, tách biệt với AP Armbian đang chạy.

### 2.5. Kiểm tra nhanh

```bash
docker compose ps
docker compose logs --tail=100 web
docker compose logs --tail=100 nodered
curl -s http://127.0.0.1:8091/api/v1/auth/session
```

Không in cookie/secret ra terminal chia sẻ.

### 2.6. Sao lưu lab

Phải lấy **cả**:

- SQLite `miu.sqlite3`.
- File khóa `miu.fernet-key`.

Mất một trong hai thì không giải mã được Groq key. Nên dừng web hoặc dùng SQLite backup nhất quán trước khi copy.

## 3. Vận hành Armbian

### 3.1. Truy cập và kiểm tra nền

```bash
ssh <tai-khoan-quan-tri>@<dia-chi-Ethernet-Armbian>

hostnamectl
uname -m
ip -brief addr show eth0
ip route
```

Kỳ vọng:

- Máy AMedia X96 Max+, ARM64.
- `eth0` có địa chỉ ở mạng quản trị và giữ default route.
- SSH dùng được qua Tailscale; dashboard không bind `:8091` ở đó.
- Không tắt `eth0` khi đang quản trị từ xa.

### 3.2. Kiểm tra AP

```bash
nmcli -f GENERAL.STATE,GENERAL.CONNECTION device show wlan0
ip -brief addr show wlan0
ip route
ip neigh show dev wlan0
ss -lunp | grep -E ':(53|67)\b' || true
```

Kỳ vọng:

```text
GENERAL.STATE:       100 (connected)
GENERAL.CONNECTION:  miu-ap
IP4.ADDRESS[1]:      192.168.50.1/24
```

- DHCP thực tế: tiến trình dnsmasq `--dhcp-range=192.168.50.10,192.168.50.254,60m`, listen trên `192.168.50.1`.
- DNS AP: `192.168.50.1`.
- IPv6 tắt.
- `autoconnect=off` tại bàn giao.

Nếu AP chưa lên:

```bash
sudo nmcli connection up miu-ap
```

Chỉ làm khi đã có đường Ethernet/Tailscale quản trị và đã được duyệt.

### 3.3. Kiểm tra release và dịch vụ

Release riêng nằm tại **`/srv/docker/miu-armbian`**; dữ liệu Armbian tách biệt với Windows.

```bash
cd /srv/docker/miu-armbian
ls -la
docker compose -f <file-compose-cua-release> ps
docker compose -f <file-compose-cua-release> logs --tail=100 web
docker compose -f <file-compose-cua-release> logs --tail=100 tts
```

Trong repo, file tương ứng là [`compose.armbian.yaml`](../IOT_server_docker/companion-lab/compose.armbian.yaml); tên file trong release phải được kiểm tra trước khi chạy.

**Clone mới của bản GitHub:** từ `IOT_server_docker/companion-lab`, tạo `.env` từ `.env.example` và đặt `MIU_INITIAL_ADMIN_PASSWORD`, `MIU_AP_IP` nếu cần. Tạo tệp `private/miu-mqtt-password` ở gốc repo, chỉ chứa mật khẩu của tài khoản broker `miu-web`; cấp quyền đọc cho UID chạy container web (`65534`) và giữ tệp ngoài Git. Broker phải có địa chỉ `mosquitto` trên mạng Docker `smartroom`. Sau khi AP, broker, ACL và flow đã sẵn sàng, chạy `docker compose -f compose.armbian.yaml --profile voice up -d --build`. Nếu không dùng loa hội thoại thì có thể bỏ profile `voice`.

Kỳ vọng:

- Web `Up`, bind `192.168.50.1:8091->8000`.
- Nếu profile `voice` được bật: TTS `Up` nhưng **không có port publish**.
- Web tham gia `smartroom` + mạng nội bộ; TTS chỉ mạng nội bộ.
- `MIU_LIVE_ENABLED=true`, `MIU_MQTT_LIVE_ONLY=true`.

Kiểm tra HTTP từ chính host:

```bash
curl -sS -o /dev/null -w '%{http_code}\n' http://192.168.50.1:8091/
```

Windows đã vào **trực tiếp** `http://192.168.50.1:8091/`, đăng nhập và đọc state live; **không cần tunnel SSH**. Không dùng host `curl` thay cho kiểm tra trình duyệt; Tailscale `:8091` đóng/không bind là chủ đích LAN-only.

### 3.4. Broker và ACL

Cấu hình broker: **`/srv/docker/smartroom/mosquitto/config`**.

- Giữ broker/Node-RED hiện có; không thay bằng Compose lab.
- Đã thêm `miu-web`, `miu_device` và ACL giới hạn topic.
- Với hệ thống mới, tạo tài khoản riêng và cấp quyền theo [bảng MQTT ACL](03-mqtt-nodered-va-http-audio.md#22-quyền-của-các-tài-khoản-sau-cutover).
- Nạp lại bằng HUP:

```bash
cd /srv/docker/smartroom
docker kill -s HUP smartroom-mosquitto
docker logs --tail=80 smartroom-mosquitto
```

- Không restart toàn bộ stack nếu chỉ đổi ACL.
- Kiểm tra web vẫn MQTT connected, Node-RED vẫn publish/nhận, tài khoản ngoài phạm vi bị từ chối.
- Nếu broker báo lỗi cấu hình, khôi phục pre-image và HUP lại; không để lỗi kéo dài.

Không in `passwd`, `acl` hay secret ra terminal/log tài liệu.

### 3.5. Node-RED

- Node-RED hiện có tại `:1880`; flow cũ phải được giữ.
- Import [`flows.armbian.json`](../IOT_server_docker/companion-lab/flows.armbian.json) thành **tab mới**, không chọn chế độ ghi đè toàn bộ.
- Kiểm tra ID không xung đột (`miu-armbian-*`).
- Chọn cấu hình MQTT đã xác thực hoặc nhập thông tin tài khoản Node-RED trong cấu hình broker của tab mới. Bản JSON chỉ chứa tên và địa chỉ broker.
- Deploy; kiểm tra 1 tab và 6 node mới, đồng thời giữ đủ 13 đối tượng cũ.
- Kiểm tra kết nối broker, subscribe `state`/`request`, publish `ingest`/`routed`/`command`.
- Không đưa credential vào flow JSON.

Sau deploy, thử route DHT:

- Với CLI MQTT được cấp quyền, publish request `dht.sample` trực tiếp vào topic `miu/v1/live/room-01/request` để kiểm tra Node-RED trả `routed`; đây chỉ là kiểm tra định tuyến, không phải lệnh đọc DHT đã được ESP32 thực thi. API HTTP Room đang lệch hợp đồng (xem [audit](08-dna-quyet-dinh-va-rui-ro.md)).
- Kỳ vọng: `routed` và `command` tới `miu-body-01`.
- Nếu không có ESP32, không có `result`; đây là đúng, không phải lỗi.

### 3.6. Tài nguyên

Tại thời điểm khảo sát trước cutover: Compose đã chạy, còn khoảng **52 GB đĩa** và **2,5 GB RAM** khả dụng. Đây là số đo thời điểm, không phải cam kết hiện tại.

Theo dõi:

```bash
free -h
df -h /srv
docker stats --no-stream
```

VieNeu giới hạn 1 CPU/768 MiB; nếu thiếu RAM, web/TTS có thể bị OOM. Không tăng tải đồng thời khi chưa đo.

### 3.7. Sao lưu Armbian

| Thành phần | Nội dung | Ghi chú |
| --- | --- | --- |
| Web data | `miu.sqlite3` + `miu.fernet-key` | Phải cùng nhau |
| Compose/release | file Compose, Dockerfile, context | Không chứa secret |
| Broker | config + data | Không in passwd/ACL |
| Node-RED | `flows.json`, `flows_cred.json` | `flows_cred` chứa secret; bảo vệ |
| AP | `nmcli` profile/export | Không chứa mật khẩu trong tài liệu |

Khuyến nghị:

- Dừng web hoặc dùng backup SQLite nhất quán trước khi copy.
- Lưu backup ngoài máy, mã hóa nếu có secret.
- Không tự xóa backup sau cutover.
- Kiểm tra phục hồi định kỳ, không chỉ kiểm tra file tồn tại.

### 3.8. Reboot và tự khởi động

- Docker service và container `restart: unless-stopped` tự lên.
- **AP `autoconnect=off`**: sau reboot phải `nmcli connection up miu-ap` nếu muốn AP.
- Không reboot Armbian trong đợt cutover nếu chưa được duyệt.
- Nếu cần reboot, giữ Ethernet quản trị và kiểm tra lại web/broker/Node-RED/TTS sau khi lên.

## 4. Biên bản cutover tại mốc bàn giao

### 4.1. Đã kiểm chứng

| Hạng mục | Kết quả | Ghi chú |
| --- | --- | --- |
| SSH/đúng máy | Đạt | AMedia X96 Max+ ARM64, quản trị qua `eth0` |
| AP | Đạt | `miu-gateway` `192.168.50.1/24`; DHCP `.10–.254`, 60m, dnsmasq |
| Web 8091 | Đạt | Bind AP IP; HTTP host Armbian; Windows browser trực tiếp |
| Đăng nhập/đăng xuất | Đạt | Qua HTTP/Windows browser |
| MQTT web | Đạt | Broker xác thực |
| ACL | Đạt | Topic ngoài phạm vi bị từ chối |
| Node-RED | Đạt | 1 tab và 6 node mới, 13 đối tượng cũ giữ nguyên |
| DHT route/state/ingest | Đạt trong phạm vi kiểm tra | MQTT trực tiếp xác nhận `routed` của nhánh Room; `state → ingest` xác nhận bằng mẫu định kỳ thật |
| DHT live Armbian | Đạt | 29,8 °C/76 %RH, tuổi 528 ms |
| Lịch sử/CSV | Đạt | Lần đầu 5 bucket/5 dòng; sau xác minh hour/day/month 9/1/1 điểm |
| D4/loa Armbian | Đạt hai phiên | Nghe đủ hai số; reply 48.000 byte phiên đầu, 32.000 byte/200 phiên sau |
| Save Wi‑Fi + reset ESP32 | **Post-reset verified** | Boot ID `BOOT-A` → `BOOT-B`; MQTT/DHT mới sau reset |
| Broker HUP | Đạt | Không thay broker |
| VieNeu ARM | Đạt mẫu | WAV 24 kHz; hai mốc 3,35 s/17,94 s |
| Windows vào dashboard | Đạt | Trực tiếp `192.168.50.1:8091`, đăng nhập/đọc state live |
| Tailscale | Đạt giới hạn | `IP Tailscale của máy chủ, cổng 22` SSH mở; `:8091` đóng/không bind |
| Groq chat/STT | Đạt server-side | Chat qua dashboard; STT “Xin chào Miu.” |
| TTS server-side | Đạt | `generate_speech` tạo 48.000 byte/19,22 giây; D4 đã phát clip |
| Python suite | **90/90** | Tại cutover |

### 4.2. Chưa xác minh

| Hạng mục | Vì sao | Cần gì để đạt |
| --- | --- | --- |
| Điện thoại/laptop khác | Windows đã vào trực tiếp; thiết bị khác chưa thử | Thiết bị khác join `miu-gateway`, mở 8091 |
| D4/CSV dài hạn | Đã có hai phiên/9/1/1 điểm | Nhiều lượt/ngày; log `playing`/`reply finished` |
| Rollback Wi‑Fi | Chưa chạy trên máy thật | Thử có kiểm soát |
| Reboot Armbian/AP | Armbian chưa reboot; AP `autoconnect=off` | Kế hoạch bảo trì, kiểm tra AP tự lên |
| HTTPS/mic điện thoại | Chưa có | Reverse proxy/cert |

### 4.3. Truy cập dashboard hiện tại

```text
Windows browser → http://192.168.50.1:8091/ → Armbian web (LAN/AP)
IP quản trị Tailscale → SSH :22 (chỉ quản trị)
Tailscale :8091 → đóng/không bind (chủ đích)
```

- Windows đã vào trực tiếp, đăng nhập và đọc state live; **không cần tunnel SSH**.
- Dashboard cố ý chỉ publish tại địa chỉ AP `192.168.50.1:8091`; không bind `0.0.0.0`, không publish qua Tailscale/Internet.
- `IP Tailscale của máy chủ, cổng 22` dùng cho SSH quản trị; `:8091` không mở trên Tailscale.
- Tunnel SSH tạm trước đây đã ngừng dùng; không cấu hình DNS/bookmark/reverse proxy cho tunnel này.
- Điện thoại/laptop khác vẫn cần kiểm tra riêng nếu muốn xác nhận đa thiết bị.

## 5. Kịch bản khôi phục

### 5.1. Web không truy cập được

1. Kiểm tra container: `docker compose ... ps`, `logs web`.
2. Kiểm tra bind: phải là `192.168.50.1:8091`, không phải `0.0.0.0`.
3. Kiểm tra AP/IP: `ip -brief addr show wlan0`.
4. Kiểm tra firewall/route; không mở 8091 ra Internet.
5. Nếu image lỗi, quay lại image/release trước; giữ volume.

### 5.2. Broker/ACL sai

1. Khôi phục pre-image cấu hình broker.
2. HUP lại.
3. Kiểm tra Node-RED/web/ESP32 cũ.
4. Nếu không chắc, tạm dừng flow Miu, không đổi mật khẩu toàn bộ.

### 5.3. Node-RED flow lỗi

1. Disable tab Miu hoặc deploy lại flow cũ.
2. Giữ 13 đối tượng cũ.
3. Kiểm tra lại route/ingest trước khi bật lại.
4. Không xóa flow cũ để "dọn".

### 5.4. AP lỗi

1. SSH qua địa chỉ Ethernet quản trị.
2. `nmcli connection up miu-ap`.
3. Nếu vẫn lỗi, rollback Wi‑Fi client theo `ARMBIAN_MIU_WIFI_AP.md`.
4. Giữ Ethernet/Tailscale làm đường quản trị.

### 5.5. ESP32 mất kết nối sau cutover

1. Không flash.
2. Kiểm tra DHCP/AP, broker, ACL, tài khoản MQTT.
3. Dùng COM để đọc `wifi status`; nếu cần, **Quay lại** hoặc lưu lại hotspot Windows.
4. Nếu không còn COM, dùng `Miu-Setup`.
5. Chỉ lưu cấu hình mới sau khi Wi‑Fi + MQTT + DHT + D4 đạt.

### 5.6. Mất SQLite hoặc khóa Fernet

- Có cả hai: phục hồi cùng nhau, kiểm tra `configured` và lịch sử.
- Mất khóa Fernet: không giải mã được key cũ; phải nhập lại Groq key.
- Mất SQLite: mất lịch sử; không thể tái tạo từ dashboard.
- Không trộn DB của Windows với khóa của Armbian.

### 5.7. Quay lại Windows lab

- Giữ Windows/WSL stack và hotspot làm phương án dự phòng.
- Nếu ESP32 đã lưu AP Armbian, dùng COM để thử/lưu lại hotspot Windows với tài khoản MQTT tương thích.
- Xác nhận dashboard Windows có telemetry trước khi kết thúc rollback.

## 6. Checklist trước khi tuyên bố "Armbian hoàn tất"

Ghi chú: các mục `[x]` đã đạt trên phần cứng Armbian và Windows client; thiết bị khác, Armbian reboot/AP autoconnect, rollback và kiểm thử dài hạn vẫn quyết định.

- [x] Windows client mở trực tiếp `http://192.168.50.1:8091/`, đăng nhập/đọc state live; không cần tunnel.
- [ ] Điện thoại/laptop khác mở dashboard và đăng nhập.
- [x] ESP32 join AP, nhận DHCP `192.168.50.x`, Save qua COM6.
- [x] MQTT `state`/heartbeat lên web; DHT live 29,8 °C/76 %RH, tuổi 528 ms.
- [x] SQLite có mẫu; hour/day/month 9/1/1 điểm thật.
- [x] CSV tải được, có header và 5 dòng valid thật.
- [x] Groq key đã nhập; chat/STT server-side đã chạy.
- [x] D4 hai phiên: nghe đủ hai số; reply 48.000/32.000 byte.
- [x] TTS server-side tạo 48.000 byte; D4 đã phát clip; không publish cổng.
- [x] `WIFI_CONFIG saved`; post-reset verified qua boot ID `BOOT-A` → `BOOT-B`.
- [x] Post-reset: ESP32 nối lại AP/MQTT, DHT tiếp tục.
- [ ] D4/CSV lặp dài hạn 30–60 phút/nhiều ngày.
- [ ] Armbian reboot/AP `autoconnect=off`; kiểm tra AP tự lên.
- [ ] Rollback Wi‑Fi đã thử hoặc có kế hoạch được duyệt.
- [ ] Không có secret trong tài liệu/log.
