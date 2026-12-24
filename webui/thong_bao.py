# LA Social Inbox — trang "Thông báo": báo qua Telegram / Zalo khi khách cần người thật, và bản tổng hợp hằng ngày (lasi.notify).
import datetime

import streamlit as st

from lasi import notify, zalo

st.title("Thông báo")
st.caption("Báo cho bạn khi khách trên Fanpage hoặc Zalo **để lại số điện thoại**, hoặc **cần người tư vấn trực tiếp** (xin số tài "
           "khoản, khiếu nại, hỏi điều AI không biết), và gửi bản **tổng hợp khách mỗi ngày**. Kiểm tra mỗi phút.")


def _err(e) -> None:
    st.error(str(e).replace("[", "\\[").replace("`", "'"))


d = notify.load()
ts = notify.targets(d)
if not ts:
    st.info("Chưa có nơi nhận. Thêm Telegram hoặc Zalo bên dưới để bắt đầu.", icon=":material/notifications_off:")
else:
    with st.container(border=True):
        st.markdown(f"**Nơi nhận ({len(ts)})**")
        for t in ts:
            s = d["status"].get(f"{t['p']}:{t['id']}")
            c1, c2 = st.columns([5, 1], vertical_alignment="center")
            c1.text(f"{notify.NAMES[t['p']]}: {t['name'] or t['id']}" + ("" if not s else " · gửi được" if s["ok"] else f" · lỗi: {s['error']}"))
            if c2.button("Gỡ", key=f"n_rm_{t['p']}_{t['id']}", width="stretch"):
                def _rm(x, t=t):
                    if t["p"] == "zalo":
                        x["zalo"] = {}
                    else:
                        x["telegram"]["chats"] = [c for c in x["telegram"]["chats"] if str(c["id"]) != t["id"]]
                    x["outbox"] = [o for o in x["outbox"] if (o["to"]["p"], o["to"]["id"]) != (t["p"], t["id"])]
                try:
                    if t["p"] == "zalo":
                        zalo.do("notifyto", contactId="")
                    notify.update(_rm)
                    st.rerun()
                except zalo.ZaloError as e:
                    _err(e)
        if d["outbox"]:
            st.caption(f"Còn {len(d['outbox'])} tin đang chờ gửi lại.")
        b1, b2, _ = st.columns([1, 1.6, 2])
        if b1.button("Gửi thử", icon=":material/send:", width="stretch"):
            for t in ts:
                try:
                    notify.send(t, "🔔 Tin thử từ LA Social Inbox: thông báo hoạt động.")
                    st.success(f"{notify.NAMES[t['p']]}: đã gửi")
                except notify.NotifyError as e:
                    _err(f"{notify.NAMES[t['p']]}: {e}")
        if b2.button("Gửi tổng hợp 24 giờ qua", icon=":material/summarize:", width="stretch"):
            with st.spinner("AI đang tóm tắt…"):
                try:
                    st.text(notify.digest_now())
                except Exception as e:  # noqa: BLE001
                    _err(str(e)[:200])

left, right = st.columns(2, gap="medium")
with left, st.container(border=True):
    st.subheader("Telegram")
    tg = d["telegram"]
    st.caption("Tạo bot miễn phí: nhắn **/newbot** cho [@BotFather](https://t.me/BotFather), chép token dán vào đây.")
    with st.form("n_tg"):
        token = st.text_input("Token bot" + (f" (đang dùng {tg['me']})" if tg["me"] else ""), type="password",
                              placeholder="để trống = giữ token đang lưu" if tg["token"] else "123456:ABC…")
        if st.form_submit_button("Lưu token") and token.strip():
            try:
                me = notify.telegram_check(token.strip())
                notify.update(lambda x: x["telegram"].update(token=token.strip(), me=me))
                st.rerun()
            except notify.NotifyError as e:
                _err(e)
    if tg["token"]:
        def _add(cid: str, name: str) -> None:
            def change(x):
                if all(str(c["id"]) != cid for c in x["telegram"]["chats"]):
                    x["telegram"]["chats"].append({"id": cid, "name": name})
            notify.update(change)

        st.caption(f"Nhắn một tin bất kỳ cho bot {tg['me']}, rồi bấm nút dưới.")
        if st.button("Tìm cuộc trò chuyện", icon=":material/search:"):
            try:
                st.session_state["n_found"] = notify.telegram_find(tg["token"])
                if not st.session_state["n_found"]:
                    st.warning("Chưa thấy tin nào. Hãy nhắn cho bot rồi thử lại.")
            except notify.NotifyError as e:
                _err(e)
        for c in st.session_state.get("n_found") or []:
            if st.button(f"Nhận thông báo tại: {c['name']}", key=f"n_add_{c['id']}"):
                _add(c["id"], c["name"])
                st.session_state.pop("n_found")
                st.rerun()
        with st.expander("Nhập Chat ID bằng tay"):
            with st.form("n_chat"):
                cid = st.text_input("Chat ID", placeholder="123456789")
                name = st.text_input("Tên gợi nhớ")
                if st.form_submit_button("Thêm") and cid.strip():
                    if cid.strip().lstrip("-").isdigit():
                        _add(cid.strip(), name.strip() or cid.strip())
                        st.rerun()
                    _err("Chat ID chỉ gồm số.")

with right, st.container(border=True):
    st.subheader("Zalo")
    st.caption("Tài khoản Zalo đang kết nối sẽ nhắn cho **một tài khoản Zalo khác** của bạn. Chưa có trong danh sách: dùng tài "
               "khoản đó nhắn một tin tới số đang kết nối, rồi tải lại trang.")
    try:
        cs = {c["id"]: c["name"] for c in zalo.state()["contacts"]}
        cur = d["zalo"].get("id") or ""
        ids = ["", *cs]
        with st.form("n_zalo"):
            who = st.selectbox("Người nhận", ids, index=ids.index(cur) if cur in ids else 0,
                               format_func=lambda i: cs.get(i, "Không gửi qua Zalo"))
            st.caption("AI sẽ **không trả lời** người này nữa, để tin thông báo không lẫn với tin khách.")
            if st.form_submit_button("Lưu người nhận"):
                zalo.do("notifyto", contactId=who)
                notify.update(lambda x: x.update(zalo={"id": who, "name": cs[who]} if who else {}))
                st.rerun()
    except zalo.ZaloError as e:
        _err(e)

with st.form("n_prefs"):
    st.subheader("Báo khi nào")
    p1, p2 = st.columns(2)
    phone = p1.toggle("Khách để lại số điện thoại", d["events"]["phone"])
    human = p1.toggle("Khách cần người tư vấn trực tiếp", d["events"]["human"],
                      help="Xin số tài khoản, khiếu nại, hỏi điều AI không biết, gửi ảnh AI không xem được, hoặc AI / Facebook đang lỗi.")
    on = p2.toggle("Tổng hợp khách mỗi ngày", d["daily"]["on"])
    at = p2.time_input("Giờ gửi tổng hợp", datetime.time.fromisoformat(d["daily"]["time"]), step=900)
    url = st.text_input("Địa chỉ mở phần mềm (kèm trong thông báo, có thể để trống)", d["app_url"], placeholder="http://192.168.0.10:8091")
    if st.form_submit_button("Lưu", type="primary", icon=":material/save:"):
        notify.update(lambda x: x.update(events={"phone": phone, "human": human}, app_url=url.strip()))
        notify.set_daily(on, at.strftime("%H:%M"))
        st.toast("Đã lưu.")
        st.rerun()
st.caption("Bản tổng hợp gồm khách AI đã trả lời trên Fanpage và mọi khách nhắn Zalo đang bật. Nội dung chat được gửi tới hãng AI bạn "
           "chọn để tóm tắt, và gửi qua Telegram / Zalo tới nơi nhận ở trên.")
