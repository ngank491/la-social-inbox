import fs from 'node:fs';
import path from 'node:path';
import { CloseReason, LoginQRCallbackEventType, ThreadType, Zalo } from 'zca-js';

const SESSION_TAKEN = [CloseReason.DuplicateConnection, CloseReason.KickConnection];

const KINDS = [
	[/photo|image/i, 'ảnh'],
	[/voice/i, 'ghi âm'],
	[/sticker/i, 'sticker'],
	[/video/i, 'video'],
	[/file/i, 'tệp'],
	[/location/i, 'vị trí'],
	[/link|recommended/i, 'liên kết'],
];

/** Chuyển tin của zca-js sang dạng bot dùng; trả về null nếu bỏ qua. */
export function normalizeMessage(message) {
	if (message.type !== ThreadType.User) return null; // bỏ qua tin nhóm
	const { data } = message;
	const isText = typeof data.content === 'string';
	const kind = KINDS.find(([pattern]) => pattern.test(data.msgType ?? ''))?.[1] ?? 'nội dung khác';
	const caption = !isText && typeof data.content?.title === 'string' ? data.content.title.trim() : '';
	const text = isText ? data.content : `[Đã gửi ${kind}]${caption ? ` ${caption}` : ''}`;
	if (!text.trim()) return null;
	return {
		contactId: String(message.threadId),
		name: message.isSelf ? '' : data.dName,
		text,
		media: !isText,
		isSelf: message.isSelf,
		zaloId: String(data.msgId),
		at: Number(data.ts) || Date.now(),
	};
}

export class ZaloConnection {
	constructor({ sessionFile, onMessage, createZalo = () => new Zalo({ selfListen: true, checkUpdate: false, logging: false }) }) {
		Object.assign(this, { sessionFile, onMessage, createZalo });
		this.status = { state: 'disconnected', detail: '' };
		this.failures = 0;
		this.attempt = 0; // tăng mỗi lần đăng nhập/ngắt, để bỏ kết quả đăng nhập đến muộn
	}

	hasSession() {
		return fs.existsSync(this.sessionFile);
	}
	saveSession(session) {
		fs.mkdirSync(path.dirname(this.sessionFile), { recursive: true });
		fs.writeFileSync(this.sessionFile, JSON.stringify(session), { mode: 0o600 });
	}

	/** Đăng nhập lại bằng phiên đã lưu. */
	async connect() {
		if (['connecting', 'connected', 'qr', 'scanned'].includes(this.status.state)) return;
		clearTimeout(this.retryTimer);
		if (!this.hasSession()) {
			this.status = { state: 'disconnected', detail: 'Chưa đăng nhập.' };
			return;
		}
		this.status = { state: 'connecting', detail: '' };
		const attempt = ++this.attempt;
		try {
			this.session = JSON.parse(fs.readFileSync(this.sessionFile, 'utf8'));
			const api = await this.createZalo().login(structuredClone(this.session));
			if (attempt === this.attempt) this.attach(api);
		} catch (error) {
			if (attempt !== this.attempt) return;
			this.retryLater(`Không đăng nhập lại được: ${error.message}. Nếu lặp lại nhiều lần, hãy quét mã QR mới.`);
		}
	}

	async loginWithQR() {
		if (['connecting', 'connected', 'qr', 'scanned'].includes(this.status.state)) return;
		clearTimeout(this.retryTimer);
		this.status = { state: 'connecting', detail: 'Đang lấy mã QR...' };
		const attempt = ++this.attempt;
		let session;
		try {
			const api = await this.createZalo().loginQR({}, (event) => {
				if (attempt !== this.attempt) return event.actions?.abort();
				switch (event.type) {
					case LoginQRCallbackEventType.QRCodeGenerated:
						this.status = { state: 'qr', detail: 'Mở Zalo trên điện thoại và quét mã này.', qr: event.data.image };
						break;
					case LoginQRCallbackEventType.QRCodeScanned:
						this.status = { state: 'scanned', detail: 'Đã quét. Hãy bấm xác nhận trên điện thoại.' };
						break;
					case LoginQRCallbackEventType.QRCodeExpired:
					case LoginQRCallbackEventType.QRCodeDeclined:
						event.actions.abort();
						break;
					case LoginQRCallbackEventType.GotLoginInfo:
						session = structuredClone(event.data);
						break;
				}
			});
			if (attempt !== this.attempt) return;
			this.session = session;
			this.saveSession(session);
			this.attach(api);
		} catch (error) {
			if (attempt !== this.attempt) return;
			const aborted = error.constructor?.name === 'ZaloApiLoginQRAborted';
			this.status = {
				state: 'disconnected',
				detail: aborted ? 'Mã QR hết hạn hoặc bị từ chối. Hãy lấy mã mới.' : `Đăng nhập lỗi: ${error.message}`,
			};
		}
	}

	attach(api) {
		this.api = api;
		const { listener } = api;
		// Không để thư viện tự giành lại phiên khi bạn mở Zalo Web.
		const socket = listener.ctx?.settings?.features?.socket;
		if (Array.isArray(socket?.close_and_retry_codes)) {
			socket.close_and_retry_codes = socket.close_and_retry_codes.filter((code) => !SESSION_TAKEN.includes(code));
		}
		listener.on('connected', () => {
			if (this.api !== api) return listener.stop();
			this.failures = 0;
			this.status = { state: 'connected', detail: '' };
			this.refreshSession();
		});
		listener.on('disconnected', () => {
			if (this.api === api) this.status = { state: 'connecting', detail: 'Mất kết nối, đang nối lại...' };
		});
		listener.on('error', (error) => console.error('[zalo]', error?.message ?? 'lỗi kết nối'));
		listener.on('message', (message) => {
			if (this.api !== api) return;
			try {
				const normalized = normalizeMessage(message);
				if (normalized) this.onMessage(normalized);
			} catch (error) {
				console.error('[zalo] Không xử lý được tin nhắn:', error.message);
			}
		});
		listener.on('closed', (code) => {
			if (this.api !== api) return;
			this.api = undefined;
			if (SESSION_TAKEN.includes(code)) {
				// Không tranh phiên với Zalo Web của bạn; chờ bạn bấm kết nối lại.
				this.status = {
					state: 'disconnected',
					detail: 'Zalo Web đang mở ở nơi khác hoặc phiên bị đăng xuất. Đóng Zalo Web rồi bấm Kết nối lại.',
				};
			} else {
				this.retryLater('Mất kết nối Zalo.');
			}
		});
		listener.start({ retryOnClose: true });
	}

	refreshSession() {
		try {
			const cookies = this.api.getCookie().toJSON().cookies;
			if (cookies?.length) this.saveSession({ ...this.session, cookie: cookies });
		} catch (error) {
			console.error('[zalo] Không cập nhật được phiên:', error.message);
		}
	}

	retryLater(detail) {
		const delay = Math.min(300_000, 15_000 * 2 ** this.failures++);
		this.status = { state: 'disconnected', detail: `${detail} Tự thử lại sau ${Math.round(delay / 1000)} giây.` };
		clearTimeout(this.retryTimer);
		this.retryTimer = setTimeout(() => this.connect(), delay);
	}

	async send(contactId, text) {
		if (!this.api || this.status.state !== 'connected') throw new Error('Zalo chưa kết nối.');
		const result = await this.api.sendMessage({ msg: text }, contactId, ThreadType.User);
		return [result.message, ...(result.attachment ?? [])].filter(Boolean).map((m) => String(m.msgId));
	}

	disconnect(detail = 'Đã ngắt.') {
		clearTimeout(this.retryTimer);
		this.attempt++;
		const { api } = this;
		this.api = undefined;
		api?.listener.stop();
		this.status = { state: 'disconnected', detail };
	}

	logout() {
		this.disconnect('Đã xóa phiên đăng nhập trên máy này.');
		fs.rmSync(this.sessionFile, { force: true });
	}
}
