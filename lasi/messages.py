"""Thông báo tiếng Việt cho các mã lỗi của codex_oauth / codex_image."""
VI = {
    "codex.oauth.login": "Kết nối ChatGPT bằng mã",
    "codex.oauth.disconnect": "Ngắt tài khoản ChatGPT đang dùng",
    "codex.oauth.connected": "Đã kết nối ChatGPT. Trả lời Facebook và viết mô tả dùng hạn mức của các tài khoản này.",
    "codex.oauth.pending": "Mở trang cấp quyền, nhập mã bên dưới và chấp thuận. Đang chờ xác nhận…",
    "codex.oauth.open": "Mở trang cấp quyền OpenAI",
    "codex.oauth.shared": "Có nhiều tài khoản thì tự xoay vòng khi một tài khoản hết hạn mức.",
    "codex.oauth.storage_error": "Không đọc được thông tin đăng nhập. Ngắt kết nối rồi đăng nhập lại.",
    "codex.oauth.network_error": "Không kết nối được OpenAI. Kiểm tra mạng rồi thử lại.",
    "codex.oauth.invalid_response": "OpenAI trả về phản hồi không hợp lệ.",
    "codex.oauth.login_failed": "Đăng nhập OpenAI thất bại. Kiểm tra tài khoản đã bật đăng nhập bằng mã thiết bị chưa.",
    "codex.oauth.expired": "Mã cấp quyền đã hết hạn. Bắt đầu đăng nhập lại.",
    "codex.oauth.changed": "Tài khoản đã thay đổi hoặc đăng nhập bị hủy. Hãy bắt đầu lại.",
    "codex.oauth.not_connected": "Chưa kết nối tài khoản ChatGPT nào (trang Cài đặt).",
    "codex.oauth.reconnect": "Phiên ChatGPT không còn hợp lệ. Ngắt kết nối rồi đăng nhập lại.",
    "codex.oauth.incomplete": "OpenAI chưa trả lời xong.",
    "codex.oauth.timeout": "Yêu cầu ChatGPT quá thời gian chờ.",
    "codex.oauth.empty": "ChatGPT không trả về văn bản.",
    "codex.oauth.rate_limit": "Tài khoản ChatGPT đã hết hạn mức.",
    "codex.oauth.http_error": "OpenAI trả về HTTP {status}.",
    "codex.image.model_required": "Chưa chọn model vẽ ảnh Codex.",
    "codex.image.invalid_timeout": "Thời gian chờ ảnh phải là số dương.",
    "codex.image.invalid_result": "Codex không trả về ảnh hợp lệ.",
    "codex.image.uncertain": "Yêu cầu bị quá thời gian hoặc lỗi mạng.",
    "codex.image.save_failed": "Không lưu được ảnh Codex.",
    "Cancel": "Hủy",
}


def tr(key: str) -> str:
    return VI.get(key, key)


def describe(error) -> str:
    """Lỗi CodexError / CodexImageError -> câu tiếng Việt."""
    key = getattr(error, "key", "")
    params = getattr(error, "params", {}) or {}
    text = VI.get(key) or str(error) or key
    try:
        text = text.format(**params)
    except (KeyError, IndexError, ValueError):
        pass
    detail = params.get("detail") or params.get("message")
    if detail and str(detail) not in text:
        text = f"{text.rstrip('.')} ({detail})"
    return text
