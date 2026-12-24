"""LA Social Inbox — giao diện web (Streamlit).  streamlit run webui/app.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # gói lasi + webui

import streamlit as st  # noqa: E402

from lasi import costs, update  # noqa: E402

costs.set_context(source="giao diện")

st.set_page_config(page_title="LA Social Inbox", page_icon="💬", layout="wide")
here = Path(__file__).resolve().parent
_update_page = st.Page(str(here / "cap_nhat.py"), title="Cập nhật", icon=":material/system_update_alt:")
nav = st.navigation([
    st.Page(str(here / "tra_loi.py"), title="Trả lời tự động", icon=":material/forum:", default=True),
    st.Page(str(here / "thong_bao.py"), title="Thông báo", icon=":material/notifications:"),
    st.Page(str(here / "dang_video.py"), title="Đăng video", icon=":material/schedule_send:"),
    st.Page(str(here / "ket_noi.py"), title="Kết nối tài khoản", icon=":material/link:"),
    st.Page(str(here / "cai_dat.py"), title="Cài đặt AI", icon=":material/smart_toy:"),
    _update_page,
    st.Page(str(here / "gioi_thieu.py"), title="Giới thiệu", icon=":material/info:"),
], position="top")
_user = st.context.headers.get("X-Auth-User")
if _user:  # đăng nhập qua cổng xác thực (Caddy forward_auth đặt X-Auth-User)
    with st.sidebar:
        st.markdown(f"Đăng nhập: **{_user}**  \n[Tài khoản & 2FA](/auth/account) · [Đăng xuất](/auth/logout)")
update.check_in_background()
_new = update.available()
if _new and nav != _update_page:
    with st.container(border=True, horizontal=True, vertical_alignment="center"):
        st.markdown(f":material/system_update_alt: Có bản mới **{_new['version']}**.")
        st.page_link(_update_page, label="Xem và cập nhật")
_body = st.container()                            # vẽ cuối trang trước, vì trang có thể gọi st.stop()
st.caption("© 2026 LA Social Inbox · Ý tưởng & phát triển bởi [Linh Anh Digital](https://linhanhdigital.com)",
           text_alignment="center")
with _body:
    nav.run()
