# LA Social Inbox — trang "Giới thiệu": phiên bản, tính năng, dữ liệu, đơn vị phát triển, lưu ý.
from pathlib import Path

import streamlit as st

from lasi import update
from lasi.version import VERSION

REPO = "https://github.com/ngank491/la-social-inbox"
LOGO = str(Path(__file__).resolve().parent / "assets" / "logo-linh-anh-digital.png")

with st.container(border=True):
    c1, c2 = st.columns([1, 6], gap="medium")
    c1.image(LOGO, width=100)
    with c2:
        st.title("LA Social Inbox", anchor=False)
        st.caption(f"Phiên bản {VERSION} · Windows 10/11 và máy chủ Linux · Phát triển bởi Linh Anh Digital")
        st.markdown("AI trả lời bình luận, tin nhắn Fanpage Facebook và Zalo cá nhân, đăng video lên Facebook / YouTube / TikTok "
                    "trong một phần mềm giao diện tiếng Việt. Miễn phí, mã nguồn mở, chạy trên máy của bạn.")
        new = update.available()
        if new:
            st.markdown(f":green-badge[Có bản mới {new['version']}]")
        with st.container(horizontal=True):
            st.page_link("cap_nhat.py", label="Kiểm tra bản mới", icon=":material/system_update_alt:")
            st.page_link(REPO, label="Mã nguồn trên GitHub", icon=":material/code:")
            st.page_link(f"{REPO}/releases", label="Có gì mới", icon=":material/new_releases:")

st.subheader("Tính năng", anchor=False)
st.markdown("""
- 💬 **Trả lời Facebook**: AI trả lời bình luận và tin nhắn Messenger theo thông tin doanh nghiệp, tự nhường khi nhân viên trả lời.
- 📱 **Zalo**: AI soạn trả lời cho Zalo cá nhân, bạn duyệt rồi gửi hoặc cho tự gửi theo từng người.
- 🔔 **Thông báo**: báo qua Telegram, Zalo khi khách để lại số điện thoại hoặc cần người tư vấn; tổng hợp khách mỗi ngày.
- 🎬 **Đăng video**: đặt lịch lên Facebook, YouTube, TikTok; AI viết tiêu đề và mô tả.
- 🤖 **Chọn AI**: tài khoản ChatGPT, key Gemini hoặc key AI trả phí (OpenAI, Claude, DeepSeek…), có theo dõi chi phí.
- 🔄 **Cập nhật**: báo khi có bản mới; trên Windows tải và cài ngay trong phần mềm.
""")

st.subheader("Bắt đầu nhanh", anchor=False)
st.markdown("""
1. **Cài đặt AI**: đăng nhập ChatGPT hoặc thêm key, rồi bấm **Thử AI**.
2. **Kết nối tài khoản**: kết nối Fanpage; với Zalo thì quét mã QR ở trang **Trả lời tự động**, mục Zalo.
3. Viết thông tin và hướng dẫn cho AI, dùng ô thử câu trả lời để kiểm tra.
4. Bật trả lời cho từng Fanpage, từng người. Giữ phần mềm chạy để AI trả lời và đăng bài đúng giờ.
""")

st.subheader("Đơn vị phát triển", anchor=False)
with st.container(border=True):
    st.markdown("#### Linh Anh Digital\n*“Xây nền tảng số – Mở lối tăng trưởng.”*")
    st.markdown("LA Social Inbox được Linh Anh Digital lên ý tưởng và phát triển, với mong muốn giúp cửa hàng và doanh nghiệp Việt "
                "trả lời khách nhanh hơn bằng AI. Linh Anh Digital đồng hành cùng cá nhân và doanh nghiệp trong **thiết kế "
                "website**, **SEO** và **Digital Marketing**, ứng dụng công nghệ và AI để giải quyết bài toán thực tế.")
    st.markdown("🌐 [linhanhdigital.com](https://linhanhdigital.com) &emsp; 📞 [0328 083 886](tel:0328083886) &emsp; "
                "💬 [Zalo](https://zalo.me/0328083886) &emsp; ✉️ [hotro@linhanhdigital.com](mailto:hotro@linhanhdigital.com) &emsp; "
                "📘 [Facebook](https://www.facebook.com/linhanhdigital/) &emsp; "
                "🎵 [TikTok](https://www.tiktok.com/@linhanhdigital)")
    st.caption("📍 Kim Ngọc 1, Bắc Tiên Hưng, Hưng Yên · 🕗 Thứ Hai – Thứ Bảy, 8:00 – 17:30")

st.subheader("Lưu ý", anchor=False)
st.caption("Câu trả lời do AI soạn có thể sai, bạn nên kiểm tra trước khi bật tự gửi. Kết nối, cài đặt và lịch sử được lưu trên máy "
           "chạy phần mềm. Nội dung cần trả lời được gửi tới hãng AI bạn chọn; phần mềm cũng kết nối Facebook, YouTube, TikTok, "
           "Zalo khi bạn dùng các phần đó, và GitHub để kiểm tra bản mới. Zalo cá nhân dùng thư viện không chính thức, Zalo có "
           "thể khóa tài khoản.")
st.caption(f"Mã nguồn theo [giấy phép MIT]({REPO}/blob/main/LICENSE) · "
           f"[Phần mềm của bên thứ ba]({REPO}/blob/main/THIRD-PARTY-NOTICES.md)")
