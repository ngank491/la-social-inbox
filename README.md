# LA Social Inbox

Phần mềm kết nối **Fanpage Facebook** để **AI tự trả lời bình luận và tin nhắn Messenger**, kèm trang **đăng video** lên
Facebook / YouTube / TikTok. Giao diện web tiếng Việt (Streamlit), chạy trên máy chủ Linux của bạn.

## Tính năng

| Trang | Làm gì |
|---|---|
| Trả lời Facebook | Bật tự trả lời từng Fanpage; thông tin doanh nghiệp + kiến thức cho AI; nhật ký; danh sách việc "Cần nhân viên"; thử câu trả lời của AI (không gửi); webhook |
| Đăng video | Tải video từ máy lên, đặt lịch hoặc rải đều, AI viết tiêu đề + mô tả từ ghi chú, lịch đăng, đăng lại |
| Kết nối tài khoản | Dùng ứng dụng nhà phát triển của chính bạn cho Facebook, YouTube, TikTok (đăng nhập kiểu "dán link") |
| Cài đặt AI | Thứ tự dùng AI: ChatGPT đăng nhập bằng mã (nhiều tài khoản xoay vòng), key Gemini, key AI trả phí (OpenAI, Claude, Gemini, DeepSeek, OpenRouter, xAI, API tương thích OpenAI); theo dõi chi phí |

**Tự dừng khi người thật trả lời:** nếu nhân viên của Page trả lời một hội thoại / chuỗi bình luận, AI nhường hội thoại đó
trong một số giờ (mặc định 12). Phần mềm nhớ mọi câu AI đã gửi để phân biệt với câu của người thật, bỏ qua thông báo hệ
thống của Meta, lời chào quảng cáo và trả lời tự động của Business Suite.

Chỉ dùng **API chính thức** (Graph API, YouTube Data API v3, TikTok Content Posting API).

## Thành phần

- `lasi/` — lõi: `fb_inbox.py` (đọc + trả lời), `fb_webhook.py` (webhook Messenger), `social.py` + `social_worker.py`
  (kết nối, đăng video), `llm.py` / `paid_llm.py` / `codex_oauth.py` (AI), `settings.py`, `db.py`.
- `webui/` — giao diện Streamlit (`webui/app.py`).
- `deploy/` — mẫu unit systemd và site Caddy.
- `data/` (tạo khi chạy, không vào git): `state/social.json` (ứng dụng + token), `state/fb_inbox.json` (cấu hình page,
  nhật ký), `auth/` (phiên ChatGPT), `videos/` (video tải lên), `inbox.db` (lịch đăng, chi phí AI).
- `config.toml` (không vào git): key API, thứ tự AI, URL webhook — sửa ở trang Cài đặt AI.

## Cài đặt

Cần Python 3.11+.

```bash
sudo useradd -r -m -d /opt/la-social-inbox lasi
sudo -u lasi git clone https://github.com/ngank491/la-social-inbox.git /opt/la-social-inbox
cd /opt/la-social-inbox
sudo -u lasi python3 -m venv venv
sudo -u lasi venv/bin/pip install -r requirements.txt
sudo cp deploy/systemd/* /etc/systemd/system/ && sudo systemctl daemon-reload
sudo systemctl enable --now la-social-inbox la-social-fbhook la-social-fbinbox.timer la-social-fbinbox.path \
    la-social-poster.timer la-social-poster.path
```

Thư mục gốc mặc định `/opt/la-social-inbox`, đổi bằng biến môi trường `LASI_HOME` (sửa luôn đường dẫn trong unit systemd).

| Unit | Việc |
|---|---|
| `la-social-inbox.service` | Giao diện web, 127.0.0.1:8504 |
| `la-social-fbinbox.service` + `.timer` (2 phút) + `.path` | Đọc + trả lời bình luận / tin nhắn |
| `la-social-fbhook.service` | Webhook Messenger 127.0.0.1:8100 (`/fb/webhook`) |
| `la-social-poster.service` + `.timer` (mỗi phút) + `.path` | Đăng bài đến giờ |

Giao diện không tự có đăng nhập: đặt sau reverse proxy có xác thực. `deploy/caddy/example.caddy` là ví dụ Caddy chỉ cho
mạng LAN, dùng `forward_auth` tới một cổng đăng nhập của bạn (phần mềm hiện tên người dùng từ header `X-Auth-User`).

## Bắt đầu dùng

1. Tạo **app Facebook** (loại Business, thêm Facebook Login for Business + Messenger) — trang **Kết nối tài khoản** có
   hướng dẫn từng bước. Nhập App ID / App Secret / Configuration ID, kết nối Fanpage. Chuyển app sang **Live** trước khi
   dùng thật.
2. Trang **Cài đặt AI**: đăng nhập ChatGPT bằng mã, hoặc thêm key Gemini / key AI trả phí.
3. Trang **Trả lời Facebook**: nhập thông tin doanh nghiệp, kiến thức cho AI, bật tự trả lời cho page.
4. (Không bắt buộc) Webhook: không có webhook phần mềm vẫn kiểm tra mỗi 2 phút. Cần webhook để trả lời tức thì và để nhận
   hội thoại từ quảng cáo. Mở một địa chỉ HTTPS qua reverse proxy → 127.0.0.1:8100, chỉ đường dẫn `/fb/webhook`, rồi nhập
   URL ở trang Trả lời Facebook.

> Mỗi app Facebook chỉ trỏ webhook về **một** địa chỉ, và một Fanpage chỉ nên bật tự trả lời ở **một** phần mềm (nếu không
> khách nhận hai câu trả lời).

Chạy thử một lượt (đọc + AI viết, không gửi):

```bash
cd /opt/la-social-inbox
sudo -u lasi env LASI_HOME=/opt/la-social-inbox venv/bin/python -m lasi.fb_inbox --dry
```

## Giấy phép

MIT License — xem `LICENSE`.

`lasi/codex_oauth.py` và `webui/codex_login.py` dựa trên mã của MoneyPrinterTurbo (MIT License, xem
`LICENSE-MoneyPrinterTurbo`).
