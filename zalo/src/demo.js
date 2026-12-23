/** Zalo giả và AI giả để xem thử giao diện: không gửi gì ra ngoài. */
export class DemoConnection {
	constructor({ onMessage }) {
		this.onMessage = onMessage;
		this.status = { state: 'connected', detail: 'Chế độ demo, không nối Zalo thật' };
		this.count = 0;
	}
	hasSession() {
		return true;
	}
	async connect() {}
	async loginWithQR() {}
	disconnect() {}
	logout() {}
	async send(contactId, text) {
		console.log(`[demo] Gửi tới ${contactId}: ${text}`);
		return [`demo-sent-${Date.now()}-${this.count++}`];
	}
	receive(contactId, name, text, media = false) {
		this.onMessage({ contactId, name, text, media, isSelf: false, zaloId: `demo-${Date.now()}-${this.count++}`, at: Date.now() });
	}
}

export class DemoWriter {
	async write({ history, contact }) {
		await new Promise((resolve) => setTimeout(resolve, 600));
		const last = history.at(-1).text;
		if (/tiền|chuyển khoản|vay/i.test(last)) {
			return { needsHuman: true, reason: 'Liên quan tiền bạc, cần bạn quyết định.', text: 'Để mình xem lại rồi báo bạn nhé.' };
		}
		if (contact?.note) return { needsHuman: false, reason: `Theo hướng dẫn riêng: ${contact.note}`, text: 'Dạ mai em làm từ 8h đến 17h ạ!' };
		return { needsHuman: false, reason: 'Có trong hướng dẫn trả lời.', text: 'Dạ mình làm việc từ 8h đến 17h, thứ Hai đến thứ Bảy nhé!' };
	}
}

export function seedDemo(bot, connection) {
	for (const [id, name] of [['1', 'Anh Minh'], ['2', 'Chị Lan'], ['3', 'Người lạ']]) bot.store.touchContact(id, name, Date.now());
	bot.setMode('1', 'draft');
	bot.setMode('2', 'draft');
	connection.receive('1', 'Anh Minh', 'Em ơi');
	connection.receive('1', 'Anh Minh', 'Mai bên em làm việc mấy giờ thế?');
	connection.receive('2', 'Chị Lan', 'Em chuyển khoản giúp chị 5 triệu được không?');
	connection.receive('3', 'Người lạ', 'Chào bạn');
}
