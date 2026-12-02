# LA Social Inbox — Cài đặt → Khóa API: "AI trả phí" (lasi.paid_llm). Nhập API key OpenAI / Claude / Gemini / DeepSeek /
# OpenRouter / xAI / API tương thích OpenAI, chọn thứ tự và cách dùng cùng ChatGPT đăng nhập + Gemini miễn phí.
import streamlit as st

from lasi import paid_llm, settings


def render() -> None:
    s = settings.load()
    items = paid_llm.entries(s)
    with st.container(border=True):
        st.markdown("**AI trả phí (API key)** — viết kịch bản, mô tả, trợ lý chat, trả lời Facebook…  \n"
                    ":gray[Dùng khi bạn mua gói API của OpenAI, Anthropic Claude, Google Gemini, DeepSeek, OpenRouter, "
                    "xAI hoặc dịch vụ tương thích OpenAI. Key lưu trong config.toml trên server (chỉ phần mềm đọc được). "
                    "Không ảnh hưởng vẽ ảnh và giọng đọc.]")
        cur = s.get("paid_llm_mode") or "off"
        m = st.radio("Cách dùng", list(paid_llm.MODES), format_func=paid_llm.MODES.get,
                     index=list(paid_llm.MODES).index(cur) if cur in paid_llm.MODES else 0, key="paid_mode")
        if m != cur:
            settings.save({"paid_llm_mode": m})
            st.toast("Đã đổi cách dùng AI trả phí.")
            st.rerun()
        if m != "off" and not any(e.get("enabled") for e in items):
            st.warning("Chưa có key nào đang bật — phần mềm vẫn dùng ChatGPT đăng nhập / Gemini miễn phí.")

        for i, e in enumerate(items):
            c1, c2, c3, c4, c5, c6 = st.columns([4.2, 1, 0.9, 0.9, 0.9, 0.9], vertical_alignment="center")
            c1.markdown(f"{i + 1}. **{paid_llm.name(e)}**  \n:gray[{paid_llm.PROVIDERS[e['provider']][0]} · model "
                        f"`{e['model']}` · key `{paid_llm.mask(e['key'])}`]")
            on = c2.toggle("Bật", e.get("enabled", True), key=f"pl_on_{e['id']}")
            if on != e.get("enabled", True):
                items[i]["enabled"] = on
                paid_llm.save_entries(items)
                st.rerun()
            if c3.button("Thử", key=f"pl_test_{e['id']}", help="Gửi một câu rất ngắn để kiểm tra key + model"):
                with st.spinner("Đang thử…"):
                    try:
                        st.session_state[f"pl_res_{e['id']}"] = ("ok", paid_llm.test(e))
                    except Exception as ex:  # noqa: BLE001
                        st.session_state[f"pl_res_{e['id']}"] = ("err", str(ex)[:300])
            if c4.button("Lên", key=f"pl_up_{e['id']}", disabled=i == 0, icon=":material/arrow_upward:",
                         help="Thử trước"):
                items[i - 1], items[i] = items[i], items[i - 1]
                paid_llm.save_entries(items)
                st.rerun()
            if c5.button("Xuống", key=f"pl_dn_{e['id']}", disabled=i == len(items) - 1,
                         icon=":material/arrow_downward:"):
                items[i + 1], items[i] = items[i], items[i + 1]
                paid_llm.save_entries(items)
                st.rerun()
            if c6.button("Xóa", key=f"pl_del_{e['id']}", icon=":material/delete:"):
                paid_llm.save_entries([x for x in items if x["id"] != e["id"]])
                st.rerun()
            res = st.session_state.get(f"pl_res_{e['id']}")
            if res:
                (st.success if res[0] == "ok" else st.error)(
                    ("Dùng được — AI trả lời: " if res[0] == "ok" else "Lỗi: ") + res[1])
            with st.popover(f"Đổi model ({e['model']})", icon=":material/tune:"):
                if st.button("Lấy danh sách model của key", key=f"pl_lm_{e['id']}"):
                    try:
                        st.session_state[f"pl_models_{e['id']}"] = paid_llm.list_models(e["provider"], e["key"],
                                                                                        e.get("base", ""))
                    except Exception as ex:  # noqa: BLE001
                        st.error(f"Không lấy được danh sách: {str(ex)[:200]}")
                found = st.session_state.get(f"pl_models_{e['id']}") or []
                if found:
                    pick = st.selectbox(f"{len(found)} model", found, key=f"pl_pick_{e['id']}",
                                        index=found.index(e["model"]) if e["model"] in found else 0)
                else:
                    pick = st.text_input("Tên model", value=e["model"], key=f"pl_txt_{e['id']}")
                if st.button("Lưu model", key=f"pl_sm_{e['id']}", type="primary") and pick:
                    paid_llm.set_model(e["id"], pick)
                    st.session_state.pop(f"pl_res_{e['id']}", None)
                    st.rerun()

        with st.expander("Thêm API key", icon=":material/add:", expanded=not items):
            prov = st.selectbox("Nhà cung cấp", list(paid_llm.PROVIDERS),
                                format_func=lambda p: paid_llm.PROVIDERS[p][0], key="pl_prov")
            label, base_def, model_def, _img = paid_llm.PROVIDERS[prov]
            if prov in paid_llm.KEY_PAGES:
                st.caption(f"Lấy key ở [{paid_llm.KEY_PAGES[prov]}]({paid_llm.KEY_PAGES[prov]}) (cần nạp tiền / bật "
                           "thanh toán ở trang đó).")
            with st.form("pl_add", clear_on_submit=True):
                key = st.text_input("API key", type="password")
                f1, f2 = st.columns(2)
                model = f1.text_input("Model", placeholder=model_def or "để trống = tự lấy model đầu tiên của key",
                                      help="Để trống = dùng model gợi ý (hoặc model đầu tiên key dùng được). Sau khi "
                                           "thêm, bấm “Đổi model” để chọn trong danh sách model của key.")
                name = f2.text_input("Tên gợi nhớ (không bắt buộc)", max_chars=60, placeholder="VD: OpenAI công ty")
                base = st.text_input("Địa chỉ API", value=base_def, placeholder="https://…/v1",
                                     disabled=prov in ("anthropic", "gemini"),
                                     help="Chỉ cần với dịch vụ tương thích OpenAI.")
                if st.form_submit_button("Thêm key", type="primary", icon=":material/add:"):
                    try:
                        paid_llm.add_entry(prov, key, model, "" if prov in ("anthropic", "gemini") else base, name)
                        if (s.get("paid_llm_mode") or "off") == "off":
                            settings.save({"paid_llm_mode": "fallback"})
                        st.toast("Đã thêm key. Bấm “Thử” để kiểm tra.")
                        st.rerun()
                    except paid_llm.PaidError as ex:
                        st.error(str(ex))
