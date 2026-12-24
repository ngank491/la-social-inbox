# LA Social Inbox — trang "Trả lời tự động": chọn kênh Facebook hoặc Zalo (webui/zalo.py). Phần Facebook: bật AI tự trả lời bình luận + tin nhắn Messenger cho từng Fanpage đã kết
# nối (lasi.fb_inbox, dịch vụ la-social-fbinbox mỗi 2 phút + khi webhook báo).
import datetime
from zoneinfo import ZoneInfo

import streamlit as st

from lasi import fb_inbox, fb_webhook, settings, social, zalo
from webui import zalo as zalo_ui

VN = ZoneInfo("Asia/Ho_Chi_Minh")
BADGE = {"đã trả lời": ":green-badge[Đã trả lời]", "bỏ qua": ":gray-badge[Bỏ qua]", "lỗi": ":red-badge[Lỗi]",
         "thử": ":blue-badge[Thử]"}


def _when(ts) -> str:
    return datetime.datetime.fromtimestamp(ts, VN).strftime("%H:%M %d/%m") if ts else ""


def _row(r: dict, acc_id: str, key: str) -> None:
    kind = "💬 Bình luận" if r["kind"] == "comment" else "✉️ Tin nhắn"
    flag = " :orange-badge[Cần nhân viên]" if r.get("handover") and not r.get("seen") else ""
    c1, c2 = st.columns([6, 1.2], vertical_alignment="top")
    c1.markdown(f"{BADGE.get(r['status'], r['status'])}{flag} {kind} · **{r.get('name') or 'Khách'}** · {_when(r['at'])}")
    c1.markdown(f"> {r['text'][:300]}")
    if r["status"] == "đã trả lời":
        c1.markdown(f"↪ {r['reply']}")
    elif r["status"] == "lỗi":
        c1.caption(f"↪ (chưa gửi được) {r['reply']} — {r.get('error', '')}")
        if r.get("next_try"):
            c1.caption(f"Đã thử {r['tries']} lần, tự gửi lại sau {_when(r['next_try'])}.")
    elif r.get("reason"):
        c1.caption(f"Lý do bỏ qua: {r['reason']}")
    if r.get("handover"):
        c1.caption(f"Vì sao cần nhân viên: {r.get('reason') or '—'}")
        if not r.get("seen") and c2.button("Đã xử lý", key=key, icon=":material/done:", width="stretch"):
            fb_inbox.mark_seen(acc_id, r["at"])
            st.rerun()


CHANNELS = {"facebook": ":material/thumb_up: Facebook", "zalo": ":material/chat: Zalo"}

st.title("Trả lời tự động")
if "kenh" not in st.session_state:
    st.session_state["kenh"] = "zalo" if st.query_params.get("kenh") == "zalo" else "facebook"
channel = st.segmented_control("Kênh", list(CHANNELS), format_func=CHANNELS.get, key="kenh", required=True,
                               label_visibility="collapsed")
st.query_params["kenh"] = channel
if channel == "zalo":
    zalo_ui.render()
    st.stop()

try:
    waiting = len(zalo.state()["drafts"])
except zalo.ZaloError:
    waiting = 0
if waiting:
    st.info(f"Zalo có **{waiting}** tin chờ bạn duyệt: chọn **Zalo** ở trên để xem.", icon=":material/chat:")
st.caption("AI đọc bình luận trên bài / Reels và tin nhắn Messenger của Fanpage **mỗi 2 phút** (và ngay khi có tin, nếu "
           "đã cài webhook), trả lời theo thông tin doanh nghiệp + phần kiến thức bạn nhập. Chỉ trả lời việc **mới sau lúc "
           "bật**. Khiếu nại / đòi gặp nhân viên / câu hỏi ngoài kiến thức: AI vẫn trả lời lịch sự và đánh dấu "
           ":orange-badge[Cần nhân viên] để bạn xử lý. Khi admin / người trực **tự trả lời** một hội thoại hay bình luận, "
           "AI **tạm nhường** hội thoại đó (mặc định 12 giờ).")

pages = social.accounts("facebook")
if not pages:
    st.info("Chưa kết nối Fanpage nào — vào trang **Kết nối tài khoản → Facebook**.")
    st.page_link("ket_noi.py", label="Mở trang Kết nối tài khoản", icon=":material/link:")
    st.stop()

need = [(a, r) for a in pages for r in fb_inbox.logs(a["id"], 300) if r.get("handover") and not r.get("seen")]
if need:
    with st.container(border=True):
        st.markdown(f"### :orange[:material/support_agent:] Cần nhân viên xử lý ({len(need)})")
        for a, r in need[:30]:
            st.markdown(f"**{a['name']}**")
            _row(r, a["id"], f"need_{a['id']}_{r['at']}")

with st.popover("Webhook Messenger (trả lời ngay, định tuyến cuộc trò chuyện)", icon=":material/webhook:"):
    st.markdown("Không bắt buộc: không có webhook thì phần mềm vẫn kiểm tra **mỗi 2 phút**. Cần webhook khi hội thoại "
                "bấm từ **quảng cáo** bị Hộp thư Meta giữ (lỗi *#10 another app is controlling this thread*) — phải chọn "
                "app trong **Business Suite → Hộp thư → Định tuyến cuộc trò chuyện**, mà app chỉ hiện ở đó khi có webhook.")
    st.markdown("⚠️ Mỗi app Facebook chỉ trỏ webhook về **một** địa chỉ: phần mềm này cần **app Facebook riêng** (không dùng "
                "chung app với phần mềm khác).")
    url = st.text_input("URL gọi lại (địa chỉ Internet trỏ về phần mềm này)", settings.load().get("fb_webhook_url", ""),
                        placeholder="https://…/fb/webhook",
                        help="Cần mở qua reverse proxy (HTTPS) → 127.0.0.1:8100 (chỉ đường dẫn /fb/webhook). "
                             "Nhờ quản trị máy chủ tạo địa chỉ này.")
    if url != settings.load().get("fb_webhook_url", "") and st.button("Lưu URL", key="wh_save"):
        settings.save({"fb_webhook_url": url.strip()})
        st.rerun()
    st.text_input("Mã xác minh (Verify token)", fb_webhook.verify_token(), disabled=True)
    st.caption("Dán URL + mã vào developers.facebook.com → app → **Messenger → Cài đặt API → Webhook** (đối tượng *Page*, "
               "chọn `messages`, `messaging_postbacks`, `feed`), rồi bấm nút dưới.")
    if st.button("Đăng ký các page đang bật với app", icon=":material/link:"):
        for a in pages:
            if fb_inbox.config(a["id"])["enabled"]:
                try:
                    fb_webhook.subscribe(a["id"])
                    st.success(f"{a['name']}: đã đăng ký")
                except Exception as e:  # noqa: BLE001
                    st.error(f"{a['name']}: {str(e)[:200]}")

for acc in pages:
    cfg = fb_inbox.config(acc["id"])
    bad = acc.get("status") == "needs_login"
    head = ("🟢 đang tự trả lời" if cfg["enabled"] else "⚪ đang tắt") + (" · :red[cần kết nối lại]" if bad else "")
    with st.expander(f"📘 **{acc['name']}** — {head}", expanded=len(pages) == 1 or cfg["enabled"]):
        with st.form(f"fbi_{acc['id']}"):
            c1, c2, c3 = st.columns(3)
            enabled = c1.toggle("Bật tự trả lời", cfg["enabled"])
            comments = c2.checkbox("Bình luận", cfg["comments"])
            messages = c3.checkbox("Tin nhắn Messenger", cfg["messages"])
            d1, d2 = st.columns(2)
            biz = d1.text_input("Tên doanh nghiệp / thương hiệu", cfg["biz_name"], placeholder=acc["name"])
            tag = d2.text_input("Mô tả ngắn (lĩnh vực)", cfg["tagline"], placeholder="VD: thiết kế website, SEO")
            d3, d4 = st.columns(2)
            phone = d3.text_input("Điện thoại / Zalo", cfg["phone"])
            web = d4.text_input("Website", cfg["website"])
            p1, p2 = st.columns([2, 1], vertical_alignment="bottom")
            pause_on = p1.toggle("Tự dừng khi người thật trả lời", cfg["pause_human"],
                                 help="Admin / người trực nhắn hoặc trả lời bình luận (không phải AI) → AI không trả lời "
                                      "hội thoại / chuỗi bình luận đó trong số giờ bên cạnh, tính từ lần người thật trả "
                                      "lời gần nhất. Lời chào tự động của quảng cáo và trả lời tự động của Business "
                                      "Suite (gửi ngay sau tin khách) không tính.")
            pause_h = p2.number_input("Nhường trong (giờ)", 0.5, 168.0, float(cfg["pause_hours"]), 0.5)
            know = st.text_area("Kiến thức cho AI (dịch vụ, giá tham khảo, giờ làm việc, địa chỉ, chính sách, câu hỏi hay gặp…)",
                                cfg["knowledge"], height=220, max_chars=8000,
                                help="AI chỉ dùng thông tin ở đây + thông tin doanh nghiệp, không tự bịa giá hay cam kết.")
            if st.form_submit_button("Lưu", type="primary", icon=":material/save:"):
                if enabled and not know.strip():
                    st.error("Nhập phần kiến thức trước khi bật — thiếu kiến thức AI sẽ chỉ trả lời chung chung.")
                else:
                    fb_inbox.save_config(acc["id"], enabled=enabled, comments=comments, messages=messages,
                                         biz_name=biz.strip(), tagline=tag.strip(), phone=phone.strip(),
                                         website=web.strip(), knowledge=know, pause_human=pause_on,
                                         pause_hours=pause_h)
                    st.toast("Đã lưu.")
                    st.rerun()
        if cfg["enabled"] and cfg.get("since"):
            st.caption("Trả lời việc mới từ " + datetime.datetime.fromtimestamp(cfg["since"], VN).strftime("%H:%M %d/%m/%Y"))

        held = fb_inbox.paused(acc["id"]) if cfg["pause_human"] else {}
        if held:
            st.markdown(f"**:violet[:material/pan_tool:] Đang nhường người thật ({len(held)})** — AI không trả lời các "
                        "hội thoại / bình luận này cho tới giờ ghi bên cạnh.")
            for hk, h in sorted(held.items(), key=lambda kv: -kv[1]["human_at"]):
                c1, c2 = st.columns([6, 1.2], vertical_alignment="center")
                kind = "✉️ Tin nhắn" if h["kind"] == "message" else "💬 Bình luận"
                c1.markdown(f"{kind} · **{h.get('name') or 'Khách'}** — người thật trả lời lúc {_when(h['human_at'])}, "
                            f"AI nghỉ tới {_when(h['until'])}  \n:gray[{h.get('text', '')[:160]}]")
                if c2.button("Bật lại AI", key=f"res_{acc['id']}_{hk}", icon=":material/play_arrow:", width="stretch",
                             help="AI trả lời lại hội thoại này ngay lượt sau (kể cả tin khách đang chờ)."):
                    fb_inbox.resume(acc["id"], hk)
                    st.rerun()

        with st.popover("Thử câu trả lời của AI (không gửi lên Facebook)", icon=":material/science:"):
            q = st.text_area("Khách hỏi", key=f"try_q_{acc['id']}", placeholder="VD: Bên mình làm website giá bao nhiêu?")
            kind = st.radio("Kiểu", ["message", "comment"], horizontal=True, key=f"try_k_{acc['id']}",
                            format_func={"message": "Tin nhắn", "comment": "Bình luận"}.get)
            if st.button("Thử", key=f"try_b_{acc['id']}", type="primary") and q.strip():
                item = ({"name": "Khách", "text": q, "history": [{"who": "khach", "text": q}]} if kind == "message"
                        else {"name": "Khách", "text": q, "post": "", "thread": []})
                with st.spinner("AI đang viết…"):
                    try:
                        res = fb_inbox.draft(kind, item, fb_inbox.config(acc["id"]), acc["name"])
                        if res["skip"]:
                            st.info(f"AI chọn bỏ qua: {res['reason']}")
                        else:
                            st.success(res["reply"])
                        if res["handover"]:
                            st.warning(f"Đánh dấu cần nhân viên: {res['reason']}")
                        st.caption(f"AI: {res['ai']}")
                    except Exception as e:  # noqa: BLE001
                        st.error(f"AI chưa trả lời được: {e}")

        rows = fb_inbox.logs(acc["id"], 50)
        st.markdown("**Nhật ký gần đây**")
        if not rows:
            st.caption("Chưa có bình luận / tin nhắn nào được xử lý.")
        for r in rows:
            with st.container(border=True):
                _row(r, acc["id"], f"log_{acc['id']}_{r['at']}")
