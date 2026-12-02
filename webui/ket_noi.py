# LA Social Inbox — trang "Kết nối tài khoản": Facebook Fanpage (đăng video + tự trả lời), YouTube, TikTok bằng ứng dụng
# nhà phát triển của chính bạn, kiểu "dán link" (lasi.social).
import datetime
from zoneinfo import ZoneInfo

import streamlit as st

from lasi import social

VN = ZoneInfo("Asia/Ho_Chi_Minh")
ORDER = ["facebook", "youtube", "tiktok"]          # Facebook trước: mục đích chính của phần mềm


def _when(ts):
    return datetime.datetime.fromtimestamp(ts, VN).strftime("%d/%m %H:%M") if ts else ""


st.title("Kết nối tài khoản")
accs = social.accounts()

GUIDE = {
    "youtube": """1. Vào [Google Cloud Console](https://console.cloud.google.com/) → tạo project → **APIs & Services → Library**
   → bật **YouTube Data API v3**.
2. **Google Auth Platform → Branding / Audience** (trước đây là *OAuth consent screen*): chọn *External*, điền tên ứng dụng.
   Ở **Audience → Test users** bấm *Add users*, thêm **đúng Gmail sở hữu kênh YouTube** — thiếu bước này Google báo
   *"chưa hoàn tất quy trình xác minh… Lỗi 403: access_denied"*. Nên bấm luôn **Publish app** (chuyển sang *In production*):
   ở chế độ *Testing* Google tự hủy đăng nhập sau **7 ngày**. Khi đăng nhập thấy cảnh báo *"Google chưa xác minh ứng dụng
   này"*, bấm **Nâng cao → Đi tới … (không an toàn)** — đó là ứng dụng của chính bạn.
3. **Credentials → Create credentials → OAuth client ID**, loại **Desktop app** → chép *Client ID* và *Client secret* vào đây.
4. Bấm **Tạo link đăng nhập**, đăng nhập Google, cho phép. Trình duyệt chuyển tới `http://localhost:8765/?code=…` và báo
   *không mở được trang* — **bình thường**: chép nguyên địa chỉ trên thanh địa chỉ, dán vào ô bên dưới.

⚠️ Google: dự án chưa qua **xét duyệt (audit)** chỉ đăng được video **Riêng tư**; hạn mức mặc định khoảng 6 video / ngày.
Muốn đăng công khai tự động, nộp đơn *YouTube API Services – Audit and Quota Extension* (miễn phí, vài tuần).""",
    "facebook": """1. Vào [Meta for Developers](https://developers.facebook.com/apps/) → **Create app** (loại *Business*). Bạn là
   quản trị viên của app thì dùng được ngay quyền đăng lên **Fanpage của mình** mà không cần Meta duyệt.
   ⚠️ Dùng **app riêng cho LA Social Inbox** (không dùng chung app với phần mềm khác): mỗi app chỉ trỏ webhook về một nơi.
2. Thêm sản phẩm **Facebook Login for Business** và **Messenger**; ở *Settings → Valid OAuth Redirect URIs* thêm
   `https://localhost/`. Vào **Configurations → Create configuration**: loại *User access token*, chọn quyền
   `pages_show_list`, `pages_read_engagement`, `pages_read_user_content`, `pages_manage_engagement`, `pages_messaging`
   (tự trả lời bình luận + tin nhắn) và `pages_manage_posts`, `publish_video` (đăng video), chọn Fanpage → chép
   **Configuration ID** vào ô bên dưới.
3. **App settings → Basic**: chép *App ID* và *App Secret* vào đây.
4. Bấm **Tạo link đăng nhập**, chọn Fanpage, cho phép → trình duyệt tới `https://localhost/?code=…` (báo lỗi là bình thường)
   → dán nguyên địa chỉ vào ô bên dưới. **Cách khác:** mở [Graph API Explorer](https://developers.facebook.com/tools/explorer/),
   chọn app này, thêm các quyền ở bước 2, bấm *Generate Access Token*, dán token vào ô "Dán token".

Chỉ dùng được với **Trang (Fanpage)**, không dùng được với trang cá nhân (Facebook không cho). App còn ở chế độ
**Development** thì bài đăng và câu trả lời **chỉ người có vai trò trong app thấy** — chuyển app sang **Live** (điền chính
sách quyền riêng tư, xóa dữ liệu, biểu tượng, danh mục) trước khi dùng thật.""",
    "tiktok": """1. Vào [TikTok for Developers](https://developers.tiktok.com/apps/) → tạo app → thêm **Login Kit** và **Content
   Posting API**; bật quyền `user.info.basic`, `video.upload` (và `video.publish` nếu đăng thẳng).
2. Ở Login Kit khai báo **Redirect URI** dạng `https://…` trên tên miền của bạn (ví dụ `https://linhanhdigital.com/tiktok`
   — trang không cần tồn tại) và nhập đúng địa chỉ đó vào đây. Chép *Client key* và *Client secret*.
3. Bấm **Tạo link đăng nhập**, đăng nhập TikTok, cho phép → chép nguyên địa chỉ trình duyệt chuyển tới, dán vào ô bên dưới.

⚠️ TikTok: app **chưa qua xét duyệt** chỉ đăng thẳng được ở chế độ **Chỉ mình tôi**. Chế độ **hộp nháp** (mặc định) gửi video
vào app TikTok để bạn bấm đăng — dùng được ngay sau khi app được duyệt quyền `video.upload`.""",
}


st.caption("Mỗi nền tảng cần một **ứng dụng nhà phát triển** của chính bạn (miễn phí). Thông tin ứng dụng và token "
           "lưu trên server LA Social Inbox (data/state/social.json, chỉ phần mềm đọc được).")
for plat in ORDER:
    a = social.app(plat)
    mine = [x for x in accs if x["platform"] == plat]
    with st.expander(f"{social.ICONS[plat]} **{social.PLATFORMS[plat]}** — {len(mine)} tài khoản",
                     expanded=not accs):
        for x in mine:
            c1, c2, c3 = st.columns([5, 1.2, 1], vertical_alignment="center")
            bad = x.get("status") == "needs_login"
            c1.markdown((":red-badge[Cần kết nối lại] " if bad else ":green-badge[Đã kết nối] ") + f"**{x['name']}**")
            c1.caption(f"Kết nối lúc {_when(x.get('connected_at'))}" + (f" · {x.get('detail')}" if x.get("detail") else ""))
            if c2.button("Kiểm tra", key=f"ac_{x['id']}", icon=":material/fact_check:", width="stretch"):
                try:
                    st.toast(social.check(x["id"]))
                except social.SocialError as e:
                    st.error(str(e))
            if c3.button("Gỡ", key=f"ar_{x['id']}", icon=":material/link_off:", width="stretch"):
                social.remove(x["id"])
                st.rerun()
        if plat in ("youtube", "tiktok"):
            from lasi import settings as _settings
            ai_lab = st.checkbox(
                "Gắn nhãn nội dung AI / tổng hợp khi đăng (video dùng giọng đọc AI, ảnh AI)", key=f"ai_label_{plat}",
                value=bool(_settings.load().get("yt_synthetic", False)),
                help="YouTube: “Nội dung thay đổi / tổng hợp” (containsSyntheticMedia). TikTok: “Creator labeled as "
                     "AI-generated” (is_aigc) — chỉ áp dụng khi đăng thẳng; gửi vào hộp nháp thì bật “Nội dung do AI "
                     "tạo” trong app TikTok lúc bấm đăng. Dùng chung cho cả hai nền tảng.")
            if ai_lab != bool(_settings.load().get("yt_synthetic", False)):
                _settings.save({"yt_synthetic": ai_lab})
        if plat == "youtube":
            from lasi import settings as _settings
            nat = st.checkbox("Tải video lên YouTube trước và để **YouTube tự công khai đúng giờ hẹn** (bài Công khai)",
                              value=social.native_default(), key="yt_native",
                              help="Video, thumbnail, tiêu đề, mô tả được tải lên ở chế độ Riêng tư kèm giờ công khai "
                                   "(YouTube Studio hiện “Đã lên lịch”). Server tắt hay mạng rớt đúng giờ đăng vẫn "
                                   "không trễ. Tắt: phần mềm tự đăng Công khai đúng giờ như trước. Áp dụng cho bài "
                                   "đặt lịch từ giờ.")
            if nat != social.native_default():
                _settings.save({"yt_native": nat})
            if nat:
                lead = st.number_input("Tải lên trước giờ hẹn tối đa (ngày)", 0.5, 30.0,
                                       float(social.upload_lead() / 86400), 0.5, key="yt_lead",
                                       help="Bài hẹn xa hơn sẽ chờ tới khi còn bấy nhiêu ngày mới tải lên "
                                            "(để kịp sửa tiêu đề / mô tả trong phần mềm).")
                if abs(lead * 86400 - social.upload_lead()) > 1:
                    _settings.save({"yt_upload_lead_days": lead})
        st.markdown(GUIDE[plat])
        with st.form(f"app_{plat}", border=True):
            k1, k2 = st.columns(2)
            id_key = "client_key" if plat == "tiktok" else "client_id"
            cid = k1.text_input({"youtube": "Client ID", "facebook": "App ID", "tiktok": "Client key"}[plat],
                                value=a.get(id_key, ""))
            sec = k2.text_input({"facebook": "App Secret"}.get(plat, "Client secret"), type="password",
                                placeholder="(đã lưu — để trống nếu không đổi)" if a.get("client_secret") else "")
            redir = st.text_input("Redirect URI", value=a.get("redirect_uri", ""),
                                  disabled=plat == "youtube",
                                  help="Phải trùng đúng địa chỉ đã khai báo trong ứng dụng của nền tảng.")
            mode = cfg = None
            if plat == "facebook":
                cfg = st.text_input("Configuration ID (Facebook Login for Business)", value=a.get("config_id", ""),
                                    help="App kiểu Business dùng Facebook Login for Business: vào app → Facebook "
                                 "Login for Business → Configurations → Create configuration (User access "
                                 "token; các quyền ở bước 2; chọn Fanpage) rồi chép Configuration ID vào "
                                 "đây. App Facebook Login thường thì để trống.")
            if plat == "tiktok":
                mode = st.radio("Cách đăng TikTok", list(social.TT_MODES), format_func=social.TT_MODES.get,
                                index=list(social.TT_MODES).index(a.get("mode") or "inbox"))
            if st.form_submit_button("Lưu thông tin ứng dụng", icon=":material/save:"):
                fields = {id_key: cid, "client_secret": sec}
                if plat != "youtube":
                    fields["redirect_uri"] = redir
                if mode:
                    fields["mode"] = mode
                if cfg is not None:
                    fields["config_id"] = cfg
                social.save_app(plat, **fields)
                st.success("Đã lưu.")
                st.rerun()
        b1, b2 = st.columns([1, 2], vertical_alignment="bottom")
        if b1.button("Tạo link đăng nhập", key=f"au_{plat}", icon=":material/login:", width="stretch"):
            try:
                st.session_state[f"auth_url_{plat}"] = social.auth_url(plat)
            except social.SocialError as e:
                st.error(str(e))
        if st.session_state.get(f"auth_url_{plat}"):
            b2.link_button(f"Mở trang đăng nhập {social.PLATFORMS[plat]}", st.session_state[f"auth_url_{plat}"],
                           icon=":material/open_in_new:", width="stretch")
        with st.form(f"done_{plat}", border=False, clear_on_submit=True):
            pasted = st.text_input("Dán địa chỉ trình duyệt chuyển tới sau khi đăng nhập (có chứa code=…)")
            token = st.text_input("Hoặc dán token người dùng (từ Graph API Explorer)", type="password") \
                if plat == "facebook" else ""
            if st.form_submit_button("Hoàn tất kết nối", type="primary", icon=":material/link:"):
                try:
                    if token and token.strip():
                        names = social.facebook_from_token(token)
                    else:
                        names = social.finish_auth(plat, pasted)
                    st.session_state.pop(f"auth_url_{plat}", None)
                    st.session_state.conn_msg = f"Đã kết nối: {', '.join(names)}"
                    st.rerun()
                except social.SocialError as e:
                    st.error(str(e))
if st.session_state.get("conn_msg"):
    st.success(st.session_state.pop("conn_msg"))

