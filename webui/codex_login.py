"""Đăng nhập tài khoản ChatGPT (mã thiết bị), nhiều tài khoản xoay vòng.
Dựa trên mã của MoneyPrinterTurbo (MIT License, Copyright (c) 2024 Harry) — xem THIRD-PARTY-NOTICES.md.

Several ChatGPT accounts. Signing in again adds an
account; image/text generation rotates to the next account when one reaches
its usage limit. This panel lists the accounts with their status.
"""

import time

import streamlit as st

from lasi import codex_oauth

FLOW_KEY = "openai_codex_login_flow"


def _render_accounts(tr):  # noqa: C901
    try:
        accounts = codex_oauth.list_accounts()
    except codex_oauth.CodexError as error:
        st.error(tr(error.key).format(**error.params))
        return []
    if not accounts:
        return accounts
    now = time.time()
    ready = sum(1 for a in accounts if a["cooldown_until"] <= now)
    st.markdown(f"**Tài khoản ChatGPT đã kết nối: {len(accounts)}** · sẵn sàng: {ready} · "
                "khi một tài khoản hết hạn mức sẽ tự chuyển sang tài khoản tiếp theo.")
    for acc in accounts:
        with st.container(border=True):
            c1, c2, c3 = st.columns([5, 1.3, 1], vertical_alignment="center")
            badge = ":green-badge[Đang dùng]" if acc["active"] else ":gray-badge[Dự phòng]"
            if acc["cooldown_until"] > now:
                until = time.strftime("%H:%M %d/%m", time.localtime(acc["cooldown_until"]))
                badge += f" :orange-badge[Hết hạn mức đến {until}]"
            if acc.get("needs_login"):
                badge += " :red-badge[Cần đăng nhập lại]"
            if acc.get("no_image"):
                badge += " :gray-badge[Gói không vẽ được ảnh]"
            plan = f" · gói {acc['plan']}" if acc.get("plan") else ""
            c1.markdown(f"{badge} **{acc['label']}**{plan}")
            u = acc.get("usage") or {}
            if "primary_used" in u:
                win = u.get("primary_window") or 0
                span = (f"{win / 1440:.0f} ngày" if win >= 1440 else f"{win / 60:.0f} giờ") if win else "chu kỳ"
                reset = (" · đặt lại " + time.strftime("%H:%M %d/%m", time.localtime(u["primary_reset_at"]))
                         if u.get("primary_reset_at") else "")
                c1.progress(min(1.0, u["primary_used"] / 100),
                            text=f"Đã dùng {u['primary_used']:.0f}% hạn mức {span}{reset}")
                if u.get("secondary_window"):
                    c1.caption(f"Hạn mức thứ hai: đã dùng {u.get('secondary_used', 0):.0f}% "
                               f"trong {u['secondary_window'] / 60:.0f} giờ")
                c1.caption("Cập nhật lúc " + time.strftime("%H:%M %d/%m", time.localtime(u["at"])))
            elif not acc.get("needs_login"):
                c1.caption("Chưa có số liệu hạn mức — hiện sau lần dùng tiếp theo.")
            notes = []
            if acc.get("no_image") and acc["last_error"] and acc["cooldown_until"] <= now:
                notes.append(acc["last_error"])
            if acc["last_used"]:
                notes.append("dùng lần cuối " + time.strftime("%H:%M %d/%m", time.localtime(acc["last_used"])))
            if acc["last_error"] and acc["cooldown_until"] > now:
                notes.append("lỗi: " + acc["last_error"])
            if notes:
                c1.caption(" · ".join(notes))
            aid = acc["account_id"]
            if acc["cooldown_until"] > now or acc.get("no_image") or acc.get("needs_login"):
                if c2.button("Thử lại ngay", key=f"codex_clear_{aid}",
                             help="Bỏ trạng thái hết hạn mức / cần đăng nhập lại / không tạo được ảnh. "
                                  "Tài khoản hết phiên thì nên bấm “Thêm tài khoản ChatGPT khác” và đăng nhập lại đúng tài khoản đó."):
                    codex_oauth.clear_cooldown(aid)
                    st.rerun()
            elif not acc["active"]:
                if c2.button("Dùng", key=f"codex_use_{aid}"):
                    codex_oauth.activate(aid)
                    st.rerun()
            if c3.button("Xóa", key=f"codex_rm_{aid}"):
                codex_oauth.remove_account(aid)
                st.rerun()
    return accounts


@st.fragment(run_every="2s")
def render_codex_login(tr):
    st.caption(tr("codex.oauth.shared"))
    flow = st.session_state.get(FLOW_KEY)
    if flow:
        try:
            if flow["generation"] != codex_oauth.authorization_generation():
                raise codex_oauth.CodexError("codex.oauth.changed")
            if time.time() >= flow["expires_at"]:
                raise codex_oauth.CodexError("codex.oauth.expired")
            if time.time() >= flow["next_poll_at"]:
                completed = codex_oauth.poll_login(flow)
                flow["next_poll_at"] = time.time() + flow["interval"]
                if completed:
                    st.session_state.pop(FLOW_KEY, None)
                    st.rerun()
        except codex_oauth.CodexError as error:
            st.session_state.pop(FLOW_KEY, None)
            st.error(tr(error.key).format(**error.params))
            flow = None
    accounts = _render_accounts(tr)
    if flow:
        st.info(tr("codex.oauth.pending")
                + ("\n\nĐăng nhập bằng **một tài khoản ChatGPT khác** để thêm vào danh sách xoay vòng."
                   if accounts else ""))
        if st.button(tr("Cancel"), key="codex_disconnect"):
            st.session_state.pop(FLOW_KEY, None)
            st.rerun()
        st.code(flow["user_code"], language=None)
        st.link_button(tr("codex.oauth.open"), codex_oauth.VERIFY_URL)
        return
    if accounts:
        st.success(tr("codex.oauth.connected"))
        if st.button(tr("codex.oauth.disconnect"), key="codex_disconnect",
                     help="Ngắt tài khoản đang dùng; tài khoản dự phòng tiếp theo (nếu có) sẽ thay thế."):
            codex_oauth.disconnect()
            st.rerun()
    label = "Thêm tài khoản ChatGPT khác" if accounts else tr("codex.oauth.login")
    if st.button(label, key="codex_login", type="secondary" if accounts else "primary",
                 icon=":material/person_add:"):
        try:
            flow = codex_oauth.request_device_code()
            flow["next_poll_at"] = time.time() + flow["interval"]
            st.session_state[FLOW_KEY] = flow
            st.rerun()
        except codex_oauth.CodexError as error:
            st.error(tr(error.key).format(**error.params))
