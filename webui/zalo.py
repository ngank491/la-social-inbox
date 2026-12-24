# LA Social Inbox — phần Zalo của trang "Trả lời tự động": AI soạn trả lời cho Zalo cá nhân, bạn duyệt rồi gửi (hoặc cho tự gửi từng người).
import base64
import datetime
import re
from zoneinfo import ZoneInfo

import streamlit as st

from lasi import zalo

VN = ZoneInfo("Asia/Ho_Chi_Minh")
STATE = {"connected": ":green-badge[Đã kết nối]", "connecting": ":orange-badge[Đang kết nối]",
         "disconnected": ":red-badge[Chưa kết nối]", "qr": ":orange-badge[Chờ quét mã]",
         "scanned": ":orange-badge[Chờ xác nhận trên điện thoại]"}


def _esc(text) -> str:
    """Tên, tin nhắn do người lạ gửi: không để thành markdown (liên kết, ảnh tải từ ngoài…)."""
    return re.sub(r"([\\`*_{}\[\]()#+\-.!|<>~:$&])", r"\\\1", str(text or "")).replace("\n", "  \n")


def _do(ok: str, action: str, **body) -> bool:
    try:
        zalo.do(action, **body)
    except zalo.ZaloError as e:
        st.toast(_esc(e), icon=":material/error:")
        return False
    if ok:
        st.toast(ok)
    return True


def _set_mode(contact_id: str, key: str) -> None:
    _do("", "mode", contactId=contact_id, mode=st.session_state[key])


def _set_new_mode(key: str) -> None:
    _do("", "newmode", mode=st.session_state[key])


def _connection(s: dict) -> None:
    z = s["zalo"]
    c1, c2 = st.columns([4, 1.6], vertical_alignment="center")
    c1.markdown(STATE.get(z["state"], "") + (f" {_esc(z['detail'])}" if z.get("detail") else ""))
    if z["state"] == "connected":
        paused = s["paused"]
        if c2.button("Bật lại AI" if paused else "Tạm dừng AI", key="z_pause", width="stretch",
                     type="primary" if paused else "secondary"):
            _do("", "pause", paused=not paused)
            st.rerun(scope="fragment")
        if paused:
            st.warning("AI đang tạm dừng: không soạn và không gửi gì.", icon=":material/pause_circle:")
        return
    if z["state"] == "disconnected":
        with st.container(border=True):
            st.warning("Zalo **không có API chính thức** cho tài khoản cá nhân. Phần này dùng thư viện không chính thức "
                       "(zca-js), Zalo có thể khóa tài khoản. Nên thử bằng tài khoản phụ, đừng nhắn hàng loạt.",
                       icon=":material/warning:")
            st.caption("Mở Zalo Web / Zalo PC cùng lúc có thể làm phần mềm mất kết nối.")
            b1, b2 = st.columns(2)
            if z.get("hasSession") and b1.button("Kết nối lại", key="z_connect", type="primary", width="stretch"):
                _do("", "connect")
                st.rerun(scope="fragment")
            if b2.button("Đăng nhập bằng mã QR", key="z_qr", width="stretch"):
                _do("", "qr")
                st.rerun(scope="fragment")
    if z["state"] == "qr" and z.get("qr"):
        st.image(base64.b64decode(z["qr"].split(",")[-1]), width=260, caption="Zalo trên điện thoại → Quét mã QR")


def _draft(d: dict) -> None:
    with st.container(border=True):
        st.markdown(f"**{_esc(d['name'])}**")
        for m in d["context"]:
            with st.chat_message("user" if m["role"] == "them" else "assistant",
                                 avatar=":material/person:" if m["role"] == "them" else ":material/reply:"):
                st.markdown(_esc(m["text"]))
        if d["status"] == "sending":
            st.caption("Đang gửi…")
            return
        if d["needsHuman"]:
            st.warning(f"Cần bạn quyết định: {_esc(d['reason'])}", icon=":material/support_agent:")
        elif d["reason"]:
            st.caption(f"AI: {_esc(d['reason'])}")
        if d["error"]:
            st.error(_esc(d["error"]))
        text = st.text_area("Câu trả lời", d["text"], key=f"z_text_{d['id']}", max_chars=2000, height=90)
        b1, b2, b3, _ = st.columns([1, 1.2, 1, 2])
        if b1.button("Gửi", key=f"z_send_{d['id']}", type="primary", width="stretch"):
            _do("Đã gửi.", "send", id=d["id"], text=text)
            st.rerun(scope="fragment")
        if b2.button("Soạn lại", key=f"z_again_{d['id']}", width="stretch"):
            _do("AI đang soạn lại…", "compose", contactId=d["contactId"])
            st.rerun(scope="fragment")
        if b3.button("Bỏ qua", key=f"z_skip_{d['id']}", width="stretch"):
            _do("", "discard", id=d["id"])
            st.rerun(scope="fragment")


def _contact(c: dict) -> None:
    cid = c["id"]
    with st.container(border=True):
        st.markdown(f"**{_esc(c['name'])}**")
        key = f"z_mode_{cid}_{c['mode']}"         # đổi ở nơi khác thì ô chọn cũng đổi theo
        st.selectbox("Chế độ", list(zalo.MODES), index=list(zalo.MODES).index(c["mode"]), format_func=zalo.MODES.get,
                     key=key, label_visibility="collapsed", on_change=_set_mode, args=(cid, key))
        if c["writing"]:
            st.caption("AI đang soạn…")
        if c["humanPause"]:
            st.caption("Bạn vừa trả lời tay nên AI tạm không tự gửi (30 phút).")
        if c["error"]:
            st.error(_esc(c["error"]))
            if st.button("Thử lại", key=f"z_retry_{cid}"):
                _do("", "compose", contactId=cid)
                st.rerun(scope="fragment")
        with st.expander("Hướng dẫn riêng" + (" ✓" if c["note"] else "")):
            note = st.text_area("Ưu tiên hơn hướng dẫn chung", c["note"], key=f"z_note_{cid}", max_chars=4000,
                                placeholder="Ví dụ: Sếp của tôi, xưng em. Hỏi tiến độ thì nói sẽ báo trước 17h.")
            if st.button("Lưu", key=f"z_save_{cid}"):
                _do("Đã lưu hướng dẫn riêng.", "note", contactId=cid, note=note)
                st.rerun(scope="fragment")
        with st.expander("Xóa dữ liệu"):
            st.caption("Tắt người này và xóa hẳn nội dung chat, nháp, hướng dẫn riêng đã lưu ở đây. Tin trên Zalo giữ nguyên.")
            if st.button("Xóa hẳn", key=f"z_del_{cid}"):
                _do("Đã xóa.", "forget", contactId=cid)
                st.session_state.pop(f"z_note_{cid}", None)
                st.rerun(scope="fragment")


@st.fragment(run_every=3)
def live() -> None:
    try:
        s = zalo.state()
    except zalo.ZaloError as e:
        st.error(f"{_esc(e)} Trang sẽ tự kết nối lại.")
        return
    if s["demo"]:
        st.info("Chế độ xem thử: dữ liệu và AI đều là giả, không gửi gì tới Zalo.")
    _connection(s)
    left, right = st.columns([2, 1], gap="medium")
    with left:
        st.subheader(f"Tin chờ duyệt ({len(s['drafts'])})")
        if not s["drafts"]:
            st.caption("Chưa có tin nào chờ duyệt. Khi người đã bật nhắn tới, bản nháp sẽ hiện ở đây.")
        for d in s["drafts"]:
            _draft(d)
        with st.expander(f"Đã gửi gần đây ({len(s['sent'])})"):
            if not s["sent"]:
                st.caption("Chưa gửi tin nào.")
            for m in s["sent"]:
                badge = ":green-badge[AI tự gửi]" if m["auto"] else ":blue-badge[Bạn duyệt]"
                at = datetime.datetime.fromtimestamp(m["at"] / 1000, VN).strftime("%H:%M %d/%m")
                st.markdown(f"{badge} **{_esc(m['name'])}** · {at}  \n{_esc(m['text'])}")
    with right:
        st.subheader("Người nhắn tin")
        key = f"z_new_{s['newMode']}"
        st.selectbox("Người mới nhắn tới lần đầu", list(zalo.MODES), index=list(zalo.MODES).index(s["newMode"]),
                     format_func=zalo.MODES.get, key=key, on_change=_set_new_mode, args=(key,),
                     help="Chỉ áp dụng cho người chưa có trong danh sách dưới đây. Người bạn chủ động nhắn trước cũng theo chế độ này; AI chờ 30 phút sau tin của bạn.")
        if s["newMode"] == "auto":
            st.warning("AI sẽ tự trả lời **mọi người chưa có trong danh sách**, kể cả bạn bè, người thân. Chỉ nên dùng với "
                       "tài khoản Zalo bán hàng.", icon=":material/warning:")
        st.caption("Người ở chế độ Tắt: phần mềm không lưu nội dung và không gửi cho AI. Bỏ qua tin nhóm.")
        for c in s["contacts"]:
            _contact(c)
        st.caption(f"Đã gọi AI {s['aiCalls']}/{s['aiCallsMax']} lần trong 24 giờ.")


def render() -> None:
    st.caption("AI soạn trả lời tin nhắn **Zalo cá nhân**, dùng AI ở trang **Cài đặt AI**. **Duyệt nháp**: bạn xem, sửa rồi bấm "
               "gửi. **Tự động gửi**: AI tự trả lời, trừ khi cần bạn quyết định (tiền bạc, hẹn gặp, thiếu thông tin…). Nội dung "
               "chat của người đã bật được gửi tới hãng AI bạn chọn.")
    try:
        first = zalo.state()
    except zalo.NotRunning:
        st.warning("Bộ kết nối Zalo chưa chạy. Nếu vừa mở phần mềm, chờ vài giây rồi tải lại trang.", icon=":material/hourglass:")
        st.caption("Chạy từ mã nguồn / máy chủ Linux: cần Node.js 22.13 trở lên, chạy `npm ci --omit=dev` trong thư mục `zalo` rồi "
                   "bật dịch vụ `la-social-zalo` (xem README).")
        return
    except zalo.ZaloError as e:
        st.error(_esc(e))
        return

    live()

    st.subheader("Hướng dẫn trả lời chung")
    with st.form("z_guide"):
        st.caption("Áp dụng cho mọi người. AI có thể nhắc lại nội dung này, nên chỉ ghi điều được phép nói ra.")
        guide = st.text_area("Hướng dẫn", first["guide"], height=260, max_chars=20000, label_visibility="collapsed")
        if st.form_submit_button("Lưu hướng dẫn", type="primary"):
            _do("Đã lưu hướng dẫn chung.", "guide", text=guide)

    with st.form("z_try"):
        st.markdown("**Thử câu trả lời** (không gửi cho ai, tính là một lần gọi AI)")
        names = {"": "Người bất kỳ", **{c["id"]: c["name"] for c in first["contacts"]}}
        who = st.selectbox("Giả sử người nhắn là", list(names), format_func=names.get)
        q = st.text_input("Tin nhắn", placeholder="Ví dụ: Mai mấy giờ bạn làm việc?", max_chars=2000)
        if st.form_submit_button("Thử") and q.strip():
            with st.spinner("AI đang soạn…"):
                try:
                    r = zalo.do("try", text=q, contactId=who)
                    st.markdown(f"> {_esc(r['text']) or '(trống)'}")
                    st.caption(("Sẽ chờ bạn quyết định: " if r["needsHuman"] else "AI: ") + _esc(r["reason"]))
                except zalo.ZaloError as e:
                    st.error(_esc(e))

    with st.expander("Đăng xuất Zalo"):
        st.caption("Xóa phiên đăng nhập trên máy này. Muốn dùng lại phải quét mã QR.")
        if st.button("Đăng xuất"):
            _do("Đã đăng xuất.", "logout")
