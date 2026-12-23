# LA Social Inbox — trang "Cập nhật": phiên bản đang dùng, bản mới trên GitHub Releases, tải và cài (bản Windows).
import datetime
from zoneinfo import ZoneInfo

import streamlit as st

from lasi import update
from lasi.version import VERSION

VN = ZoneInfo("Asia/Ho_Chi_Minh")

st.title("Cập nhật")
st.markdown(f"Phiên bản đang dùng: **{VERSION}**")
if st.button("Kiểm tra ngay", icon=":material/refresh:"):
    with st.spinner("Đang hỏi GitHub…"):
        try:
            update.check()
        except update.UpdateError:
            pass                                  # lỗi đã được ghi, hiện ở dưới
info = update.status()
if info["checked"]:
    st.caption("Kiểm tra gần nhất: " + datetime.datetime.fromtimestamp(info["checked"], VN).strftime("%H:%M %d/%m/%Y")
               + ". Phần mềm tự kiểm tra mỗi 6 giờ khi mở giao diện.")
if info["error"]:
    st.warning(f"Lần kiểm tra vừa rồi chưa được: {info['error']}.", icon=":material/warning:")

rel = update.available()
if not rel:
    if info["checked"] and not info["error"]:
        st.success("Bạn đang dùng bản mới nhất.", icon=":material/check_circle:")
    st.stop()

with st.container(border=True):
    st.subheader(f"Có bản mới {rel['version']}")
    st.markdown(f"[Xem trên GitHub]({rel['page']})")
    if rel["notes"]:
        with st.expander("Có gì mới", expanded=True):
            st.markdown(rel["notes"])
    if not update.can_install():
        st.markdown("Cập nhật trên máy chủ Linux (dữ liệu và cài đặt được giữ nguyên):")
        st.code("cd /opt/la-social-inbox\nsudo -u lasi git pull --ff-only\n"
                "sudo -u lasi venv/bin/pip install -r requirements.txt\n"
                "# nếu dùng Zalo: sudo -u lasi sh -c 'cd zalo && npm ci --omit=dev --ignore-scripts' && sudo systemctl restart la-social-zalo\n"
                "sudo systemctl restart la-social-inbox la-social-fbhook", language="bash")
    elif not rel["asset"]:
        st.warning("Bản này chưa có file cài Windows hợp lệ. Hãy xem trên GitHub.", icon=":material/warning:")
    else:
        st.caption("Phần mềm sẽ tải file cài, chờ việc đang làm (vd. đăng video) xong rồi **tắt và mở trình cài đặt**. AI "
                   "ngừng trả lời cho tới khi bạn cài xong và mở lại. Dữ liệu và cài đặt được giữ nguyên.")
        if st.button(f"Tải và cài ({rel['asset']['size'] / 1e6:.0f} MB)", type="primary", icon=":material/download:"):
            bar = st.progress(0.0, "Đang tải…")
            try:
                update.download(rel, lambda p: bar.progress(min(p, 1.0), f"Đang tải… {p:.0%}"))
                update.request_install(rel)
                bar.empty()
                st.success("Đã tải xong. Trình cài đặt sẽ tự mở, làm theo các bước rồi chọn “Mở LA Social Inbox ngay”. "
                           "Trang này sẽ mất kết nối, bạn có thể đóng lại.", icon=":material/check_circle:")
            except update.UpdateError as e:
                bar.empty()
                st.error(str(e))
