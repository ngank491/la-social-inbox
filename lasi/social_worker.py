"""Bộ chạy đăng video (systemd la-social-poster: mỗi phút + khi có lịch mới).

    python -m lasi.social_worker
"""
import sys

from loguru import logger

from lasi import costs, social


def main() -> int:
    logger.remove()
    logger.add(sys.stderr, format="{time:HH:mm:ss} {level: <7} {message}", level="INFO")
    costs.set_context(source="đăng bài")
    n = social.run_due()
    if n:
        logger.info(f"đã xử lý {n} bài đăng")
    return 0


if __name__ == "__main__":
    sys.exit(main())
