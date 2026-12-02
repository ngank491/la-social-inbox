# LA Social Inbox — trang "Đăng video": tải video từ máy lên, đặt lịch đăng lên YouTube / Facebook Fanpage / TikTok
# (lasi.social, bộ chạy la-social-poster).
import datetime
import os
from zoneinfo import ZoneInfo

import streamlit as st

from lasi import social, videos

VN = ZoneInfo("Asia/Ho_Chi_Minh")
CAPTION_PROMPT = """Bạn là người quản lý mạng xã hội. Viết TIÊU ĐỀ và MÔ TẢ đăng kèm một video (YouTube / Facebook / TikTok).
Tên video: {name}
Ghi chú của người đăng (nội dung video, sản phẩm, lời kêu gọi…): {note}

Yêu cầu: tiếng Việt tự nhiên, tiêu đề ≤ 90 ký tự hấp dẫn nhưng không giật tít, mô tả 2–4 câu + 3–6 hashtag liên quan ở cuối.
Không bịa giá, khuyến mãi hay số liệu không có trong ghi chú. Tránh "tốt nhất", "số 1", "100%", cam kết chữa bệnh.
Trả về đúng JSON: {{"title": "...", "caption": "..."}}"""


def _when(ts):
    return datetime.datetime.fromtimestamp(ts, VN).strftime("%d/%m %H:%M") if ts else ""


def _user():
    try:
        return st.context.headers.get("X-Auth-User") or None
    except Exception:  # noqa: BLE001
        return None


def _mb(n) -> str:
    return f"{(n or 0) / 1024 / 1024:.1f} MB"


def _shape(v: dict) -> str:
    if not v.get("w"):
        return ""
    kind = "dọc" if v["h"] > v["w"] else ("vuông" if v["h"] == v["w"] else "ngang")
    return f"{v['w']}×{v['h']} ({kind}) · {v.get('duration', 0):.0f} giây"


def _fits(v: dict, shorts: bool, reels: bool) -> bool:
    if not v.get("w"):
        return True
    ok = True
    if shorts:
        ok &= v["h"] >= v["w"] and v.get("duration", 0) <= 180
    if reels:
        ok &= v["h"] > v["w"] and 3 <= v.get("duration", 0) <= 90
    return ok


st.title("Đăng video")
st.markdown("Tải video từ máy lên rồi đăng lên **Facebook Fanpage**, **YouTube**, **TikTok** bằng API chính thức: đăng ngay "
            "hoặc hẹn giờ. Bộ chạy nền kiểm tra lịch mỗi phút.")

accs = social.accounts()
ok_accs = [a for a in accs if a.get("status") != "needs_login"]
posts = social.listing(limit=1000)
by_video: dict[str, list[dict]] = {}
for p in posts:
    if p["status"] != "canceled":
        by_video.setdefault(os.path.realpath(p["video"]), []).append(p)

tab_new, tab_list, tab_lib = st.tabs([":material/schedule_send: Đặt lịch đăng", ":material/event_note: Lịch đăng & đã đăng",
                                      ":material/video_library: Video đã tải lên"])

# ---------------------------------------------------------------- đặt lịch
with tab_new:
    if not ok_accs:
        st.info("Chưa có tài khoản nào dùng được. Mở trang **Kết nối tài khoản** để kết nối Facebook Fanpage, YouTube "
                "hoặc TikTok.")
    if "post_n" not in st.session_state:
        st.session_state.post_n = 0
    n = st.session_state.post_n

    with st.expander("Tải video mới lên", icon=":material/upload:", expanded=not videos.all_videos()):
        with st.form(f"up_{n}", clear_on_submit=True):
            files = st.file_uploader("Chọn video (mp4, mov, webm…; tối đa 1 GB mỗi file)", type=list(videos.EXTS),
                                     accept_multiple_files=True)
            if st.form_submit_button("Tải lên", type="primary", icon=":material/upload:") and files:
                with st.spinner("Đang lưu video lên server…"):
                    for f in files:
                        videos.save(f, f.name)
                st.toast(f"Đã tải lên {len(files)} video.")
                st.rerun()

    lib = videos.all_videos()
    chosen = []
    if not lib:
        st.caption("Chưa có video nào. Tải video lên ở ô trên.")
    else:
        rows = [{"Video": v["name"], "Khung": _shape(v) or "—", "Dung lượng": _mb(v.get("size")),
                 "Tải lên": _when(v["uploaded_at"]),
                 "Đã đăng": social.posted_line(by_video.get(os.path.realpath(v["path"]), [])).replace("](", " (")[:200]
                 or "—"} for v in lib]
        import hashlib
        # Streamlit giữ ô đã chọn theo SỐ DÒNG: danh sách đổi (video mới chen lên đầu) thì đổi khóa bảng để bỏ chọn
        ids_key = hashlib.sha1(",".join(v["id"] for v in lib).encode()).hexdigest()[:10]
        st.caption(f"{len(lib)} video · bấm ô đầu dòng để chọn (chọn được nhiều video)")
        pick = st.dataframe(rows, hide_index=True, width="stretch", on_select="rerun", selection_mode="multi-row",
                            key=f"post_pick_{n}_{ids_key}", height=260)
        chosen = [lib[i] for i in (pick.selection.rows if pick and pick.selection else []) if i < len(lib)]

    if chosen and ok_accs:
        st.markdown(f"**Đã chọn {len(chosen)} video**")
        targets = st.multiselect("Đăng lên tài khoản", [a["id"] for a in ok_accs],
                                 format_func=lambda i: next(social.label(a) for a in ok_accs if a["id"] == i),
                                 key=f"post_acc_{n}")
        plats = {a["platform"] for a in ok_accs if a["id"] in targets}
        yt_fmt = fb_fmt = None
        if "youtube" in plats or "facebook" in plats:
            f1, f2 = st.columns(2)
            if "facebook" in plats:
                fb_fmt = f1.radio("Đăng lên Facebook dạng", list(social.FB_FORMATS), format_func=social.FB_FORMATS.get,
                                  horizontal=True, key=f"post_fbf_{n}",
                                  help="Reels cần video dọc dài 3–90 giây; video không đủ điều kiện sẽ đăng dạng video thường.")
            if "youtube" in plats:
                yt_fmt = f2.radio("Đăng lên YouTube dạng", list(social.YT_FORMATS), format_func=social.YT_FORMATS.get,
                                  horizontal=True, key=f"post_ytf_{n}",
                                  help="Shorts: thêm #Shorts. YouTube chỉ xếp vào Shorts video dọc / vuông dài tối đa 3 phút.")
            bad = [v["name"] for v in chosen if not _fits(v, yt_fmt == "shorts", fb_fmt == "reels")]
            if bad:
                st.caption(":orange[Video ngang hoặc dài quá nên không vào được Shorts / Reels, sẽ đăng dạng video "
                           "thường: " + ", ".join(bad[:5]) + ("…" if len(bad) > 5 else "") + "]")
        c1, c2 = st.columns(2)
        yt_priv = c1.selectbox("Chế độ trên YouTube", list(social.YT_PRIVACY), format_func=social.YT_PRIVACY.get,
                               key=f"post_ytp_{n}") if "youtube" in plats else None
        tt_mode = social.app("tiktok").get("mode") or "inbox"
        tt_priv = None
        if "tiktok" in plats:
            if tt_mode == "direct":
                tt_priv = c2.selectbox("Chế độ trên TikTok", list(social.TT_PRIVACY), format_func=social.TT_PRIVACY.get,
                                       key=f"post_ttp_{n}",
                                       help="Ứng dụng TikTok chưa qua xét duyệt chỉ đăng được “Chỉ mình tôi”.")
            else:
                c2.caption("TikTok: video được gửi vào **hộp nháp** trong app TikTok; bạn mở app để bấm đăng.")

        when = st.radio("Thời gian đăng", ["now", "at", "spread"], horizontal=True, key=f"post_when_{n}",
                        format_func={"now": "Đăng ngay", "at": "Hẹn giờ", "spread": "Rải đều nhiều video"}.get)
        now_vn = datetime.datetime.now(VN)
        start = now_vn
        gap = 0.0
        if when != "now":
            d1, d2, d3 = st.columns(3)
            day = d1.date_input("Ngày", value=now_vn.date(), min_value=now_vn.date(), format="DD/MM/YYYY",
                                key=f"post_day_{n}")
            tm = d2.time_input("Giờ", value=(now_vn + datetime.timedelta(hours=1)).replace(minute=0).time(),
                               step=300, key=f"post_tm_{n}")
            start = datetime.datetime.combine(day, tm, VN)
            if when == "spread":
                gap = d3.number_input("Cách nhau (giờ)", 0.5, 72.0, 3.0, 0.5, key=f"post_gap_{n}",
                                      help="Video thứ nhất đăng lúc giờ đã chọn, video sau cách video trước bấy nhiêu giờ.")
            if start < now_vn - datetime.timedelta(minutes=1):
                st.warning("Giờ đã chọn đã qua — bài sẽ được đăng ngay.")

        texts = {}
        for k, v in enumerate(chosen):
            with st.container(border=True):
                lt = start + datetime.timedelta(hours=gap * k) if when == "spread" else start
                st.markdown(f"**{v['name']}**" + (f" — :blue[{lt.strftime('%d/%m %H:%M')}]" if when != "now" else "")
                            + (f"  \n:gray[{_shape(v)}]" if _shape(v) else ""))
                ver = st.session_state.get(f"ai_ver_{v['id']}", 0)
                ai_txt = st.session_state.get(f"ai_txt_{v['id']}") or {}
                title = st.text_input("Tiêu đề", value=ai_txt.get("title") or v["name"], max_chars=100,
                                      key=f"post_title_{n}_{v['id']}_{ver}")
                caption = st.text_area("Mô tả + hashtag", value=ai_txt.get("caption", ""), height=110,
                                       key=f"post_cap_{n}_{v['id']}_{ver}")
                with st.popover("Viết tiêu đề, mô tả bằng AI", icon=":material/auto_awesome:"):
                    note = st.text_area("Video nói về gì? (sản phẩm, dịch vụ, ưu đãi, lời kêu gọi…)",
                                        key=f"ai_note_{v['id']}")
                    if st.button("Viết", key=f"ai_go_{n}_{v['id']}", type="primary"):
                        from lasi import ai
                        with st.spinner("AI đang viết…"):
                            try:
                                data, _ = ai.ask(CAPTION_PROMPT.format(name=v["name"], note=note.strip() or "(không có)"))
                                st.session_state[f"ai_txt_{v['id']}"] = {"title": str(data.get("title") or "")[:100],
                                                                        "caption": str(data.get("caption") or "")}
                                st.session_state[f"ai_ver_{v['id']}"] = ver + 1
                                st.rerun()
                            except Exception as e:  # noqa: BLE001
                                st.error(f"AI chưa viết được: {e}")
                texts[v["id"]] = {"title": title, "caption": caption}

        total = len(chosen) * len(targets)
        if st.button(f"Đặt lịch {total} bài đăng" if total else "Đặt lịch đăng", type="primary",
                     icon=":material/schedule_send:", disabled=not targets):
            jobs = []
            for k, v in enumerate(chosen):
                t = texts[v["id"]]
                if not t["title"].strip():
                    st.error(f"Video “{v['name']}” chưa có tiêu đề.")
                    st.stop()
                at = start + datetime.timedelta(hours=gap * k) if when == "spread" else start
                for acc_id in targets:
                    plat = next(a["platform"] for a in ok_accs if a["id"] == acc_id)
                    jobs.append({"video": v["path"], "video_name": v["name"], "account_id": acc_id,
                                 "title": t["title"].strip(), "caption": t["caption"].strip(),
                                 "privacy": yt_priv if plat == "youtube" else (tt_priv if plat == "tiktok" else None),
                                 "fmt": yt_fmt if plat == "youtube" else (fb_fmt if plat == "facebook" else None),
                                 "run_at": int(at.timestamp())})
            try:
                social.schedule(jobs, _user())
                for v in chosen:
                    st.session_state.pop(f"ai_txt_{v['id']}", None)
                st.session_state.post_n += 1
                st.session_state.post_msg = (f"Đã đặt lịch {len(jobs)} bài đăng"
                                             + (" — đang đăng ngay." if when == "now" else f", bắt đầu {start:%d/%m %H:%M}."))
                st.rerun()
            except social.SocialError as e:
                st.error(str(e))
    elif chosen:
        st.warning("Kết nối ít nhất một tài khoản ở trang Kết nối tài khoản để đăng.")
    if st.session_state.get("post_msg"):
        st.success(st.session_state.pop("post_msg"))


# ---------------------------------------------------------------- lịch đăng + lịch sử
with tab_list:
    @st.fragment(run_every=20)
    def post_lists():
        pending = social.listing(("scheduled", "posting", "uploaded"))
        st.subheader(f"Sắp đăng ({len(pending)})")
        if not pending:
            st.caption("Không có bài nào đang chờ đăng.")
        for p in pending:
            with st.container(border=True):
                c1, c2 = st.columns([6, 1.2], vertical_alignment="center")
                if p["status"] == "posting":
                    badge = ":orange-badge[:material/upload: Đang tải lên]"
                elif p["status"] == "uploaded":
                    badge = f":violet-badge[:material/cloud_done: Đã lên YouTube · công khai {_when(p['run_at'])}]"
                else:
                    badge = f":blue-badge[:material/schedule: {_when(p['run_at'])}]"
                c1.markdown(f"{badge} {social.ICONS.get(p['platform'], '')} **{social.PLATFORMS[p['platform']]} · "
                            f"{p['account_name']}** — {p['title']}")
                fmt = {**social.YT_FORMATS, **social.FB_FORMATS}.get(p.get("fmt") or "", "")
                c1.caption(f"Video: {p['video_name'] or os.path.basename(p['video'])}" + (f" · {fmt}" if fmt else "")
                           + (f" · {social.YT_PRIVACY.get(p['privacy'], social.TT_PRIVACY.get(p['privacy'], ''))}"
                              if p.get("privacy") else "") + (f" · đặt bởi {p['added_by']}" if p.get("added_by") else ""))
                if p["status"] == "scheduled" and p.get("error"):
                    c1.caption(f":orange[{p['error']}]")
                if p["status"] in ("scheduled", "uploaded") and c2.button(
                        "Hủy", key=f"pc_{p['id']}", icon=":material/close:", width="stretch",
                        help="Bài đã tải lên YouTube: bỏ hẹn giờ, video ở lại chế độ Riêng tư (không xóa)."
                        if p["status"] == "uploaded" else None):
                    try:
                        social.cancel(p["id"])
                        st.rerun()
                    except social.SocialError as e:
                        st.error(str(e))
        hist = social.listing(("done", "error", "canceled"), 60)
        st.subheader("Đã đăng / lỗi")
        if not hist:
            st.caption("Chưa có bài nào.")
        for p in hist:
            with st.container(border=True):
                c1, c2 = st.columns([6, 1.2], vertical_alignment="center")
                if p["status"] == "done":
                    badge = f":green-badge[:material/check_circle: Đã đăng {_when(p['posted_at'])}]"
                elif p["status"] == "error":
                    badge = ":red-badge[:material/error: Lỗi]"
                else:
                    badge = ":gray-badge[Đã hủy]"
                c1.markdown(f"{badge} {social.ICONS.get(p['platform'], '')} **{social.PLATFORMS[p['platform']]} · "
                            f"{p['account_name']}** — {p['title']}")
                extra = [f"Video: {p['video_name'] or ''}"]
                if p.get("note"):
                    extra.append(p["note"])
                if p.get("url"):
                    extra.append(f"[Mở bài đăng]({p['url']})")
                c1.markdown(":gray[" + " · ".join(extra) + "]")
                if p["status"] == "error":
                    c1.caption(p.get("error") or "")
                if p["status"] in ("error", "canceled") and os.path.exists(p["video"]) and c2.button(
                        "Đăng lại", key=f"pr_{p['id']}", icon=":material/refresh:", width="stretch"):
                    try:
                        social.retry(p["id"])
                        st.rerun()
                    except social.SocialError as e:
                        st.error(str(e))

    post_lists()


# ---------------------------------------------------------------- video đã tải lên
with tab_lib:
    lib = videos.all_videos()
    used = sum(v.get("size", 0) for v in lib)
    st.caption(f"{len(lib)} video · {_mb(used)} trên server (data/videos). Xóa video đã đăng xong để giải phóng chỗ.")
    for v in lib:
        mine = by_video.get(os.path.realpath(v["path"]), [])
        waiting = [p for p in mine if p["status"] in ("scheduled", "posting")]
        with st.container(border=True):
            c1, c2, c3 = st.columns([5, 1.3, 1], vertical_alignment="center")
            c1.markdown(f"**{v['name']}**  \n:gray[{_shape(v)} · {_mb(v.get('size'))} · tải lên {_when(v['uploaded_at'])}]")
            if mine:
                c1.markdown(social.posted_line(mine))
            with c2.popover("Đổi tên", icon=":material/edit:"):
                nn = st.text_input("Tên mới", v["name"], key=f"rn_{v['id']}")
                if st.button("Lưu", key=f"rns_{v['id']}"):
                    videos.rename(v["id"], nn)
                    st.rerun()
            if c3.button("Xóa", key=f"rm_{v['id']}", icon=":material/delete:", width="stretch", disabled=bool(waiting),
                         help="Còn bài đang chờ đăng — hủy bài trước." if waiting else "Xóa file video khỏi server."):
                videos.remove(v["id"])
                st.rerun()
