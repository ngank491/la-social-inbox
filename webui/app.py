"""LA Social Inbox — giao diện web (Streamlit).  streamlit run webui/app.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # gói lasi + webui

import streamlit as st  # noqa: E402

from lasi import costs  # noqa: E402

costs.set_context(source="giao diện")

st.set_page_config(page_title="LA Social Inbox", page_icon="💬", layout="wide")
here = Path(__file__).resolve().parent
nav = st.navigation([
    st.Page(str(here / "tra_loi.py"), title="Trả lời Facebook", icon=":material/forum:", default=True),
    st.Page(str(here / "dang_video.py"), title="Đăng video", icon=":material/schedule_send:"),
    st.Page(str(here / "ket_noi.py"), title="Kết nối tài khoản", icon=":material/link:"),
    st.Page(str(here / "cai_dat.py"), title="Cài đặt AI", icon=":material/smart_toy:"),
], position="top")
_user = st.context.headers.get("X-Auth-User")
if _user:  # đăng nhập qua cổng xác thực (Caddy forward_auth đặt X-Auth-User)
    with st.sidebar:
        st.markdown(f"Đăng nhập: **{_user}**  \n[Tài khoản & 2FA](/auth/account) · [Đăng xuất](/auth/logout)")
nav.run()
