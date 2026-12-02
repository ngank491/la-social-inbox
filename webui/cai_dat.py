# LA Social Inbox — trang "Cài đặt AI": tài khoản ChatGPT (đăng nhập bằng mã), key Gemini, key AI trả phí, thứ tự dùng
# AI.
import datetime
import time
from zoneinfo import ZoneInfo

import streamlit as st

from lasi import ai, costs, gemini_usage, messages, settings
from webui.codex_login import render_codex_login
from webui.paid_llm_ui import render as paid_llm_settings

VN = ZoneInfo("Asia/Ho_Chi_Minh")


def _clock(ts):
    return datetime.datetime.fromtimestamp(ts, VN).strftime("%H:%M %d/%m")


st.title("Cài đặt AI")
st.caption("AI dùng để **trả lời bình luận / tin nhắn Facebook** và **viết tiêu đề, mô tả** khi đăng video. Có thể dùng "
           "tài khoản ChatGPT (đăng nhập, không tốn tiền API), key Gemini (gói miễn phí của Google) và / hoặc key AI trả "
           "phí. Khóa lưu trong config.toml trên server, chỉ phần mềm đọc được.")
s = settings.load()
t_order, t_gpt, t_gem, t_paid, t_cost = st.tabs(["Thứ tự dùng AI", "ChatGPT", "Gemini", "AI trả phí (API key)",
                                                 "Chi phí AI"])

with t_order:
    cur = ai.order()
    st.markdown("Phần mềm thử lần lượt từng AI; AI trước hết lượt / lỗi thì sang AI sau.")
    opts = {"chatgpt,gemini": "ChatGPT → Gemini", "gemini,chatgpt": "Gemini → ChatGPT", "chatgpt": "Chỉ ChatGPT",
            "gemini": "Chỉ Gemini"}
    key = ",".join(cur)
    pick = st.radio("Thứ tự", list(opts), format_func=opts.get, index=list(opts).index(key) if key in opts else 0)
    if pick != key:
        settings.save({"ai_order": pick.split(",")})
        st.toast("Đã lưu thứ tự.")
        st.rerun()
    mode = s.get("paid_llm_mode") or "off"
    st.caption("Key AI trả phí: " + {"off": "không dùng", "first": "dùng **trước** ChatGPT / Gemini",
                                     "fallback": "dùng khi ChatGPT / Gemini lỗi", "only": "**chỉ** dùng key trả phí"}
               .get(mode, mode) + " — đổi ở tab “AI trả phí (API key)”.")
    have = []
    try:
        from lasi import codex_oauth
        if codex_oauth.list_accounts():
            have.append("ChatGPT")
    except Exception:  # noqa: BLE001
        pass
    if settings.gemini_keys(s):
        have.append("Gemini")
    if not have and mode == "off":
        st.warning("Chưa có AI nào: đăng nhập ChatGPT, thêm key Gemini hoặc key AI trả phí ở các tab bên cạnh.",
                   icon=":material/warning:")
    else:
        st.success("Đang có: " + ", ".join(have + (["key trả phí"] if mode != "off" else [])),
                   icon=":material/check_circle:")
    if st.button("Thử AI", icon=":material/science:", help="Gửi một câu rất ngắn theo đúng thứ tự trên"):
        with st.spinner("Đang hỏi AI…"):
            try:
                data, used = ai.ask('Trả về đúng JSON: {"ok": true, "loi_chao": "một câu chào ngắn tiếng Việt"}')
                st.success(f"{ai.NAMES.get(used, used)} trả lời: {data.get('loi_chao') or data}")
            except Exception as e:  # noqa: BLE001
                st.error(str(e))

with t_gpt:
    st.caption("Đăng nhập bằng mã: bấm nút, mở trang OpenAI, nhập mã hiện ra. Có thể thêm nhiều tài khoản, hết hạn mức tự "
               "chuyển tài khoản sau.")
    render_codex_login(messages.tr)

with t_gem:
    keys = settings.gemini_keys(s)
    st.caption("Lấy key ở [aistudio.google.com/apikey](https://aistudio.google.com/apikey). Google không báo hạn mức còn "
               "lại; dưới đây là số lần phần mềm đã gọi hôm nay (đặt lại lúc "
               f"{_clock(gemini_usage.next_reset())}).")
    for n, k in enumerate(keys, 1):
        u = gemini_usage.today(k)
        ok, lim = u.get("ok", {}), u.get("limited", {})
        with st.container(border=True):
            c1, c3, c4, c2 = st.columns([2.2, 3, 1, 1], vertical_alignment="bottom")
            c1.markdown(f"Key {n}: `{gemini_usage.mask(k)}`")
            c1.caption(f"Hôm nay: {ok.get('text', 0)} lần" + (f" (+{lim['text']} bị từ chối)" if lim.get("text") else ""))
            new_label = c3.text_input("Tên", value=gemini_usage.label(k), key=f"gk_label_{n}", max_chars=60,
                                      placeholder="Tài khoản / project", label_visibility="collapsed")
            if c4.button("Lưu tên", key=f"gk_save_{n}"):
                gemini_usage.set_label(k, new_label)
                st.rerun()
            if c2.button("Xóa", key=f"gk_del_{n}"):
                settings.save({"gemini_api_key": ",".join(x for x in keys if x != k)})
                st.rerun()
            if u.get("last_error") and u.get("last_limited", 0) > time.time() - 6 * 3600:
                st.caption("Lỗi gần nhất " + _clock(u["last_limited"]) + ": " + u["last_error"][:140])
    with st.form("gem_add", clear_on_submit=True):
        new_keys = st.text_area("Thêm key (mỗi dòng một key)", height=70, placeholder="AIza… hoặc AQ.…")
        new_label = st.text_input("Tên cho key mới (không bắt buộc)", max_chars=60)
        if st.form_submit_button("Thêm key", icon=":material/add:"):
            add = [k for k in settings.gemini_keys({"gemini_api_key": new_keys}) if k not in keys]
            if add:
                settings.save({"gemini_api_key": ",".join(keys + add)})
                for i, k in enumerate(add, 1):
                    if new_label.strip():
                        gemini_usage.set_label(k, new_label.strip() + (f" #{i}" if len(add) > 1 else ""))
                st.toast(f"Đã thêm {len(add)} key.")
                st.rerun()
    with st.expander("Model Gemini"):
        m1, m2 = st.columns(2)
        gm = m1.text_input("Model chính", s["gemini_model_name"])
        gf = m2.text_input("Model dự phòng (khi model chính hết lượt)", s["gemini_fallback_model_name"])
        if st.button("Lưu model") and gm.strip():
            settings.save({"gemini_model_name": gm.strip(), "gemini_fallback_model_name": gf.strip() or gm.strip()})
            st.rerun()

with t_paid:
    paid_llm_settings()

with t_cost:
    st.caption("Mỗi lượt gọi AI ghi một dòng. ChatGPT đăng nhập và Gemini miễn phí = 0 đồng; cột ước tính là nếu dùng "
               "Gemini trả phí.")
    for name, label in (("today", "Hôm nay"), ("7d", "7 ngày"), ("month", "Tháng này")):
        try:
            d1, d2 = costs.period(name)
            tot = costs.summary(d1, d2)["total"]
            st.markdown(f"**{label}:** {tot['n']} lượt · trả thật {costs.vnd(tot['cost'])} · "
                        f"ước tính nếu dùng Gemini trả phí {costs.vnd(tot['est'])}")
        except Exception as e:  # noqa: BLE001
            st.caption(f"{label}: chưa có số liệu ({str(e)[:80]})")
