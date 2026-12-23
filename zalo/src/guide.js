import fs from 'node:fs';

const TEMPLATE = `## Tôi là ai
(Ví dụ: Tôi tên ..., làm ở bộ phận ...)

## Cách xưng hô, giọng văn
Thân thiện, ngắn gọn, xưng "mình", gọi "bạn" nếu chưa rõ tuổi. Theo cách xưng hô đã có trong đoạn chat.

## Thông tin được phép trả lời
(Ví dụ: Giờ làm việc 8h-17h, thứ Hai đến thứ Bảy.)

## Luôn để tôi tự trả lời
- Chuyện tiền bạc, vay mượn, chuyển khoản, mã OTP
- Hẹn gặp, cam kết thời hạn, giá cả
- Chuyện gia đình, sức khỏe, việc khẩn cấp
`;

/** Hướng dẫn trả lời chung, lưu thành file văn bản. */
export class Guide {
	constructor(file) {
		this.file = file;
	}
	read() {
		return fs.existsSync(this.file) ? fs.readFileSync(this.file, 'utf8') : TEMPLATE;
	}
	save(text) {
		fs.writeFileSync(`${this.file}.tmp`, text);
		fs.renameSync(`${this.file}.tmp`, this.file);
	}
}
