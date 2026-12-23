# Mã của bên thứ ba

LA Social Inbox phát hành theo MIT License (xem `LICENSE`). Phần lớn mã do dự án tự viết. Các mục dưới đây là mã hoặc
phần mềm của bên thứ ba có trong dự án / bản cài đặt, kèm giấy phép gốc.

## MoneyPrinterTurbo

Chỉ áp dụng cho hai file: `lasi/codex_oauth.py` (đăng nhập ChatGPT bằng mã thiết bị, gọi Codex Responses) và
`webui/codex_login.py` (khung đăng nhập). Hai file đã được sửa (nhiều tài khoản xoay vòng). Nguồn:
https://github.com/harry0703/MoneyPrinterTurbo

```
MIT License

Copyright (c) 2024 Harry

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Bản cài đặt Windows

`LA-Social-Inbox-Setup.exe` đóng gói kèm (không có trong mã nguồn):

- Python (bản nhúng cho Windows) — Python Software Foundation License, https://www.python.org
- Các thư viện trong `requirements.txt` và thư viện phụ thuộc của chúng — mỗi thư viện giữ giấy phép riêng (file giấy
  phép nằm trong thư mục `*.dist-info` của thư viện sau khi cài).
- `node.exe` (Node.js) — MIT và các giấy phép đi kèm, xem `bin/Node-LICENSE.txt`, https://nodejs.org — để chạy phần Zalo.
- `zca-js` (MIT, https://github.com/RFS-ADRENO/zca-js) và thư viện phụ thuộc — giấy phép nằm trong thư mục của từng thư viện ở
  `app/zalo/node_modules`.
- `ffprobe.exe` từ FFmpeg (bản LGPL) — GNU LGPL 2.1 trở lên, https://ffmpeg.org — để đọc kích thước / thời lượng video.
