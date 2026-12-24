# LA Social Inbox

Phần mềm kết nối **Fanpage Facebook** để **AI tự trả lời bình luận và tin nhắn Messenger**, kèm trang **đăng video** lên
Facebook / YouTube / TikTok. Giao diện web tiếng Việt (Streamlit), chạy trên **máy tính Windows** (có bản cài đặt) hoặc
**máy chủ Linux** của bạn. Trả lời được cả tin nhắn **Zalo cá nhân**.

Phát triển bởi [Linh Anh Digital](https://linhanhdigital.com).

## Tính năng

| Trang | Làm gì |
|---|---|
| Trả lời tự động → Facebook | Bật tự trả lời từng Fanpage; thông tin doanh nghiệp + kiến thức cho AI; nhật ký; danh sách việc "Cần nhân viên"; thử câu trả lời của AI (không gửi); webhook |
| Trả lời tự động → Zalo | AI trả lời tin nhắn Zalo cá nhân: duyệt nháp hoặc tự gửi từng người, chọn chế độ cho người mới, hướng dẫn chung + riêng, tin đã gửi gần đây, thử câu trả lời |
| Thông báo | Báo qua Telegram / Zalo khi khách để lại số điện thoại hoặc cần người tư vấn; tổng hợp khách mỗi ngày |
| Đăng video | Tải video từ máy lên, đặt lịch hoặc rải đều, AI viết tiêu đề + mô tả từ ghi chú, lịch đăng, đăng lại |
| Kết nối tài khoản | Dùng ứng dụng nhà phát triển của chính bạn cho Facebook, YouTube, TikTok (đăng nhập kiểu "dán link") |
| Cập nhật | Báo khi có bản phát hành mới trên GitHub; bản Windows tải và mở trình cài đặt ngay trong phần mềm |
| Giới thiệu | Phiên bản, tính năng, thông tin liên hệ Linh Anh Digital |
| Cài đặt AI | Thứ tự dùng AI: ChatGPT đăng nhập bằng mã (nhiều tài khoản xoay vòng), key Gemini, key AI trả phí (OpenAI, Claude, Gemini, DeepSeek, OpenRouter, xAI, API tương thích OpenAI); theo dõi chi phí |

**Tự dừng khi người thật trả lời:** nếu nhân viên của Page trả lời một hội thoại / chuỗi bình luận, AI nhường hội thoại đó
trong một số giờ (mặc định 12). Phần mềm nhớ mọi câu AI đã gửi để phân biệt với câu của người thật, bỏ qua thông báo hệ
thống của Meta, lời chào quảng cáo và trả lời tự động của Business Suite.

**Gửi lỗi thì tự thử lại:** mất mạng hoặc Facebook báo lỗi → gửi lại sau 2, 10, 30 và 60 phút, dùng đúng câu đã viết và
kiểm tra trước để không gửi trùng. Vẫn không được thì đánh dấu "Cần nhân viên".

Facebook, YouTube, TikTok chỉ dùng **API chính thức** (Graph API, YouTube Data API v3, TikTok Content Posting API).

**Zalo cá nhân thì không:** Zalo không có API chính thức cho tài khoản cá nhân, nên phần này dùng thư viện không chính thức
[zca-js](https://github.com/RFS-ADRENO/zca-js). **Zalo có thể khóa tài khoản**; nên thử bằng tài khoản phụ và không nhắn hàng
loạt. Phần này không kết nối gì cho tới khi bạn quét mã QR. Người mới mặc định ở chế độ Tắt (không lưu nội dung, không gửi cho AI);
đổi được ở ô **Người mới nhắn tới lần đầu**. AI lỗi thì tự soạn lại sau 2 và 10 phút.

### Thông báo cho bạn

Trang **Thông báo**: báo qua Telegram (bot của bạn) và / hoặc Zalo khi khách để lại số điện thoại hoặc cần người tư vấn trực tiếp,
và gửi bản tổng hợp khách mỗi ngày. Zalo: tài khoản đang kết nối nhắn cho một tài khoản khác của bạn; AI không trả lời tài khoản đó.

## Thành phần

- `lasi/` — lõi: `fb_inbox.py` (đọc + trả lời), `fb_webhook.py` (webhook Messenger), `social.py` + `social_worker.py`
  (kết nối, đăng video), `llm.py` / `paid_llm.py` / `codex_oauth.py` (AI), `settings.py`, `db.py`.
- `zalo/` — bộ kết nối Zalo cá nhân (Node.js, 127.0.0.1:8796); `lasi/zalo.py` (gọi từ giao diện), `lasi/zalo_ai.py` (AI soạn).
- `webui/` — giao diện Streamlit (`webui/app.py`).
- `deploy/` — mẫu unit systemd và site Caddy (Linux).
- `lasi/win_app.py` + `windows/` — trình khởi chạy và script dựng bản cài đặt Windows.
- `data/` (tạo khi chạy, không vào git): `state/social.json` (ứng dụng + token), `state/fb_inbox.json` (cấu hình page,
  nhật ký), `auth/` (phiên ChatGPT), `videos/` (video tải lên), `inbox.db` (lịch đăng, chi phí AI),
  `zalo/` (phiên đăng nhập Zalo + nội dung chat của người đã bật, không mã hóa).
- `config.toml` (không vào git): key API, thứ tự AI, URL webhook — sửa ở trang Cài đặt AI.

## Cài trên Windows

1. Tải `LA-Social-Inbox-Setup-<phiên bản>.exe` ở mục [Releases](https://github.com/ngank491/la-social-inbox/releases)
   (Windows 10/11 64-bit, không cần quyền quản trị, đã kèm Python).
2. Chạy file cài. Windows có thể hiện "Windows đã bảo vệ máy tính của bạn" vì file chưa ký số: bấm **Thông tin thêm →
   Vẫn chạy**.
3. Mở **LA Social Inbox** từ biểu tượng ngoài màn hình: một cửa sổ đen hiện ra và giao diện tự mở trong trình duyệt
   (http://127.0.0.1:8504).

**Giữ cửa sổ đó chạy** (thu nhỏ được) — AI chỉ tự trả lời (kiểm tra mỗi 2 phút) và đăng bài đúng giờ khi phần mềm đang
mở; đóng cửa sổ là tắt phần mềm. Nên để máy không tự ngủ nếu muốn trả lời cả ngày.

- Phần mềm cài vào `%LOCALAPPDATA%\Programs\LA Social Inbox`; dữ liệu (kết nối, cài đặt, video) ở
  `%LOCALAPPDATA%\LA Social Inbox` — cài bản mới hay gỡ cài đặt đều không mất dữ liệu.
- Giao diện chỉ mở được trên chính máy đó (127.0.0.1).
- Webhook (không bắt buộc) chỉ dùng được nếu bạn tự mở một địa chỉ HTTPS trỏ về cổng 8100 của máy.
- Tự dựng bản cài từ mã nguồn (trên Linux): `bash windows/build.sh` → `dist/` (cần `makensis`, xem đầu file).

### Cập nhật

Khi mở giao diện, phần mềm hỏi GitHub mỗi 6 giờ xem có bản phát hành mới không (không gửi dữ liệu của bạn). Có bản mới thì
hiện thông báo: bấm **Xem và cập nhật → Tải và cài**. File cài chỉ được chạy khi khớp mã SHA-256 GitHub công bố. Bản 1.0.0
chưa có chức năng này nên cần tải và cài bản mới bằng tay một lần.

Phát hành bản mới: tăng số trong `lasi/version.py`, đưa vào `main`, rồi trên GitHub vào **Actions → Bản cài Windows → Run
workflow**. GitHub chạy kiểm thử, dựng file cài, cài thử trên Windows và tạo **bản phát hành nháp** ở mục Releases. Tải về
thử, sửa phần mô tả rồi bấm **Publish release** — lúc đó phần mềm của người dùng mới báo có bản mới. (Làm tay: chạy `bash
windows/build.sh`, tạo release có tag `v<phiên bản>`, đính kèm đúng file `LA-Social-Inbox-Setup-<phiên bản>.exe`.)

## Cài trên máy chủ Linux

Cần Python 3.11+. Phần Zalo (không bắt buộc) cần thêm Node.js 22.13+.

```bash
sudo useradd -r -m -d /opt/la-social-inbox lasi
sudo -u lasi git clone https://github.com/ngank491/la-social-inbox.git /opt/la-social-inbox
cd /opt/la-social-inbox
sudo -u lasi python3 -m venv venv
sudo -u lasi venv/bin/pip install -r requirements.txt
sudo cp deploy/systemd/* /etc/systemd/system/ && sudo systemctl daemon-reload
sudo systemctl enable --now la-social-inbox la-social-fbhook la-social-fbinbox.timer la-social-fbinbox.path \
    la-social-poster.timer la-social-poster.path la-social-notify.timer
```

Thư mục gốc mặc định `/opt/la-social-inbox`, đổi bằng biến môi trường `LASI_HOME` (sửa luôn đường dẫn trong unit systemd).

Bật phần Zalo:

```bash
sudo -u lasi sh -c "cd /opt/la-social-inbox/zalo && npm ci --omit=dev --ignore-scripts"
sudo systemctl enable --now la-social-zalo
```

| Unit | Việc |
|---|---|
| `la-social-inbox.service` | Giao diện web, 127.0.0.1:8504 |
| `la-social-fbinbox.service` + `.timer` (2 phút) + `.path` | Đọc + trả lời bình luận / tin nhắn |
| `la-social-fbhook.service` | Webhook Messenger 127.0.0.1:8100 (`/fb/webhook`) |
| `la-social-zalo.service` | Bộ kết nối Zalo cá nhân 127.0.0.1:8796 |
| `la-social-poster.service` + `.timer` (mỗi phút) + `.path` | Đăng bài đến giờ |
| `la-social-notify.service` + `.timer` (mỗi phút) | Thông báo Telegram / Zalo, tổng hợp hằng ngày |

Giao diện không tự có đăng nhập: đặt sau reverse proxy có xác thực. `deploy/caddy/example.caddy` là ví dụ Caddy chỉ cho
mạng LAN, dùng `forward_auth` tới một cổng đăng nhập của bạn (phần mềm hiện tên người dùng từ header `X-Auth-User`).

## Bắt đầu dùng

1. Tạo **app Facebook** (loại Business, thêm Facebook Login for Business + Messenger) — trang **Kết nối tài khoản** có
   hướng dẫn từng bước. Nhập App ID / App Secret / Configuration ID, kết nối Fanpage. Chuyển app sang **Live** trước khi
   dùng thật.
2. Trang **Cài đặt AI**: đăng nhập ChatGPT bằng mã, hoặc thêm key Gemini / key AI trả phí.
3. Trang **Trả lời tự động → Facebook**: nhập thông tin doanh nghiệp, kiến thức cho AI, bật tự trả lời cho page.
4. (Không bắt buộc) Webhook: không có webhook phần mềm vẫn kiểm tra mỗi 2 phút. Cần webhook để trả lời tức thì và để nhận
   hội thoại từ quảng cáo. Mở một địa chỉ HTTPS qua reverse proxy → 127.0.0.1:8100, chỉ đường dẫn `/fb/webhook`, rồi nhập
   URL ở trang Trả lời tự động.

> Mỗi app Facebook chỉ trỏ webhook về **một** địa chỉ, và một Fanpage chỉ nên bật tự trả lời ở **một** phần mềm (nếu không
> khách nhận hai câu trả lời).

Chạy thử một lượt (đọc + AI viết, không gửi):

```bash
cd /opt/la-social-inbox
sudo -u lasi env LASI_HOME=/opt/la-social-inbox venv/bin/python -m lasi.fb_inbox --dry
```

Chạy kiểm thử (không gọi Facebook hay AI thật): `venv/bin/python -m unittest discover tests` và `cd zalo && npm test`

## Giấy phép

MIT License — xem `LICENSE`.

**Tên và logo LA Social Inbox / Linh Anh Digital** là dấu hiệu nhận diện của Linh Anh Digital, không thuộc giấy phép MIT:
không dùng để giới thiệu sản phẩm khác như thể do Linh Anh Digital làm ra.

Riêng phần đăng nhập ChatGPT (`lasi/codex_oauth.py`, `webui/codex_login.py`) dựa trên mã của một dự án MIT khác;
thông báo bản quyền gốc và danh sách phần mềm đóng gói trong bản cài Windows ở `THIRD-PARTY-NOTICES.md`.

---

Ý tưởng & phát triển: **Linh Anh Digital** · [linhanhdigital.com](https://linhanhdigital.com) · 📞 0328 083 886 · ✉️ hotro@linhanhdigital.com
