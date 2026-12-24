import { MODES } from './store.js';

const DAY = 24 * 3_600_000;

/**
 * Lõi xử lý: nhận tin -> gom tin -> AI soạn nháp -> chờ duyệt (hoặc tự gửi).
 * transport: { send(contactId, text) => Promise<string[]> } trả về các id tin đã gửi.
 */
export class Bot {
	constructor({ store, writer, transport, config, explainError = (e) => e.message, clock = Date.now }) {
		Object.assign(this, { store, writer, transport, config, explainError, clock });
		this.timers = new Map();
		this.writing = new Map(); // contactId -> token của lượt soạn mới nhất
		this.errors = new Map(); // contactId -> lỗi soạn gần nhất
		this.echoes = []; // tin bot vừa gửi, để không nhầm với tin bạn gõ tay
	}

	get paused() {
		return this.store.getSetting('paused') === '1';
	}
	setPaused(value) {
		this.store.setSetting('paused', value ? '1' : '0');
		if (value) for (const id of [...this.timers.keys(), ...this.writing.keys()]) this.cancel(id);
		else this.resume();
	}

	/** Chế độ cho người lần đầu nhắn tới (chưa có trong danh sách). */
	get newMode() {
		return this.store.getSetting('new_mode') ?? 'off';
	}
	setNewMode(mode) {
		if (!MODES.includes(mode)) throw new Error('Chế độ không hợp lệ');
		this.store.setSetting('new_mode', mode);
	}

	/** Soạn cho những tin chưa có câu trả lời, ví dụ sau khi khởi động lại. */
	resume() {
		for (const contact of this.store.contacts()) {
			if (contact.mode === 'off' || this.store.hasOpenDraft(contact.id)) continue;
			const last = this.store.lastMessage(contact.id);
			if (last?.role !== 'them' || this.clock() - last.at > DAY) continue;
			if (this.store.handledSince(contact.id, last.at)) continue; // bạn đã bỏ qua nháp cho tin này
			this.schedule(contact.id, { allowAuto: false }); // tin cũ: chỉ soạn nháp, không tự gửi
		}
	}

	onMessage({ contactId, name, text, media = false, isSelf, zaloId, at }) {
		if (isSelf) return this.onOwnMessage({ contactId, text, zaloId, at });
		this.store.touchContact(contactId, name, at, this.newMode);
		// Người chưa được bật: không lưu nội dung, không gửi gì cho AI.
		if (this.store.contact(contactId).mode === 'off') return;
		if (!this.store.addMessage({ contactId, zaloId, role: 'them', text, media, at })) return;
		this.store.supersedeDrafts(contactId);
		this.schedule(contactId);
	}

	onOwnMessage({ contactId, text, zaloId, at }) {
		const now = this.clock();
		this.echoes = this.echoes.filter((e) => now - e.at < 120_000);
		const echo = this.echoes.findIndex((e) => e.contactId === contactId && (e.ids.includes(zaloId) || e.text === text));
		if (echo >= 0) {
			this.echoes.splice(echo, 1);
			return;
		}
		const contact = this.store.contact(contactId);
		// Bạn chủ động nhắn trước: cũng theo chế độ cho người mới, nhưng AI nhường bạn như khi bạn trả lời tay.
		if (!contact && this.newMode !== 'off') this.store.touchContact(contactId, '', at, this.newMode);
		if ((contact?.mode ?? this.newMode) === 'off') return;
		if (!this.store.addMessage({ contactId, zaloId, role: 'me', text, at })) return;
		// Bạn đã tự trả lời: bỏ nháp cũ và nhường cuộc trò chuyện cho bạn.
		this.cancel(contactId);
		this.errors.delete(contactId);
		this.store.supersedeDrafts(contactId);
		this.store.pauseContact(contactId, now + this.config.humanPauseMs);
	}

	cancel(contactId) {
		clearTimeout(this.timers.get(contactId));
		this.timers.delete(contactId);
		this.writing.delete(contactId);
	}

	schedule(contactId, options, delay = this.config.debounceMs) {
		this.cancel(contactId);
		if (this.paused) return;
		this.timers.set(
			contactId,
			setTimeout(() => {
				this.timers.delete(contactId);
				void this.compose(contactId, options);
			}, delay),
		);
	}

	async callAi(history, contact) {
		const now = this.clock();
		if (this.store.aiCallCount(now - DAY) >= this.config.maxAiCallsPerDay) {
			throw Object.assign(new Error(`Đã đủ ${this.config.maxAiCallsPerDay} lần gọi AI trong 24 giờ.`), { noRetry: true });
		}
		this.store.addAiCall(now);
		return this.writer.write({ history, contact: contact && { name: contact.name, note: contact.note }, now: new Date(now) });
	}

	/** Thử một câu hỏi, không lưu và không gửi. note: hướng dẫn riêng đang sửa dở. */
	async tryReply(text, contactId, note) {
		if (!text.trim()) throw new Error('Hãy nhập một tin nhắn để thử.');
		const contact = contactId ? this.store.contact(contactId) : undefined;
		try {
			return await this.callAi([{ role: 'them', text: text.slice(0, 2000) }], contact && { ...contact, note: note ?? contact.note });
		} catch (error) {
			throw new Error(this.explainError(error));
		}
	}

	setNote(contactId, note) {
		if (note.length > 4000) throw new Error('Hướng dẫn riêng dài quá 4000 ký tự.');
		if (!this.store.setNote(contactId, note.trim())) throw new Error('Không tìm thấy người này.');
	}

	async compose(contactId, { allowAuto = true, attempt = 0 } = {}) {
		this.cancel(contactId);
		this.errors.delete(contactId);
		const token = Symbol();
		this.writing.set(contactId, token);
		const isCurrent = () => this.writing.get(contactId) === token;
		try {
			const history = this.store.history(contactId);
			const result = await this.callAi(history, this.store.contact(contactId));
			// Trong lúc AI soạn có tin mới, bạn đã trả lời, hoặc đã tắt: bỏ kết quả.
			if (!isCurrent()) return;

			this.store.supersedeDrafts(contactId);
			const draftId = this.store.addDraft({ contactId, ...result, at: this.clock() });
			const blocked = this.autoBlockedReason(contactId, result, history);
			if (allowAuto && blocked === null) await this.send(draftId, result.text, { auto: true }).catch(() => {});
		} catch (error) {
			if (!isCurrent()) return;
			const delay = error.noRetry ? undefined : this.config.aiRetryMs?.[attempt];
			const again = delay !== undefined && !this.paused;
			this.errors.set(contactId, this.explainError(error) + (again ? ` Tự thử lại sau ${Math.ceil(delay / 60_000)} phút.` : ''));
			if (again) this.schedule(contactId, { allowAuto, attempt: attempt + 1 }, delay);
		} finally {
			if (isCurrent()) this.writing.delete(contactId);
		}
	}

	/** null = được phép tự gửi. */
	autoBlockedReason(contactId, result, history) {
		const now = this.clock();
		const contact = this.store.contact(contactId);
		if (contact.mode !== 'auto') return 'Chế độ duyệt nháp';
		if (this.paused) return 'Đang tạm dừng';
		if (contact.paused_until > now) return 'Bạn vừa trả lời tay';
		if (result.needsHuman) return 'AI cần bạn quyết định';
		const lastMine = history.findLastIndex((m) => m.role === 'me');
		if (history.slice(lastMine + 1).some((m) => m.media)) return 'Có ảnh/tệp AI không xem được';
		return null;
	}

	async send(draftId, text, { auto = false } = {}) {
		text = text.trim();
		if (!text) throw new Error('Tin nhắn đang trống.');
		const draft = this.store.draft(draftId);
		if (!draft || !this.store.claimDraft(draftId, text, auto)) {
			throw new Error('Bản nháp này không còn hiệu lực (đã gửi, đã bỏ, hoặc có tin mới).');
		}
		const contactId = draft.contact_id;
		const echo = { contactId, text, ids: [], at: this.clock() };
		this.echoes.push(echo);
		try {
			echo.ids = await this.transport.send(contactId, text);
		} catch (error) {
			this.store.finishDraft(draftId, 'failed', { error: `Gửi lỗi: ${error.message}` });
			throw error;
		}
		const at = this.clock();
		this.store.finishDraft(draftId, 'sent', { at });
		this.store.addMessage({ contactId, zaloId: echo.ids[0] ?? null, role: 'me', text, at });
	}

	discard(draftId) {
		return this.store.discardDraft(draftId);
	}

	/** Người nhận thông báo của lasi.notify ('' = không gửi qua Zalo). AI không trả lời người này. */
	get notifyTo() {
		return this.store.getSetting('notify_to') ?? '';
	}
	setNotifyTo(contactId) {
		if (contactId) this.setMode(contactId, 'off');
		this.store.setSetting('notify_to', contactId);
	}
	async sendNotice(contactId, text) {
		if (!contactId || contactId !== this.notifyTo) throw new Error('Người này không phải nơi nhận thông báo.');
		if (!text.trim()) throw new Error('Thông báo đang trống.');
		await this.transport.send(contactId, text);
	}

	/** Dữ liệu cho thông báo và tổng hợp ngày: người đang Tắt không có trong đây. */
	report(since) {
		const contacts = this.store.contacts(5000).filter((c) => c.mode !== 'off');
		const on = new Set(contacts.map((c) => c.id));
		return {
			contacts: contacts.map((c) => ({ id: c.id, name: c.name, mode: c.mode, pausedUntil: c.paused_until })),
			messages: this.store.messagesSince(since).filter((m) => on.has(m.contactId)),
			drafts: this.store
				.draftsSince(since)
				.filter((d) => on.has(d.contactId))
				.map((d) => ({ ...d, needsHuman: !!d.needsHuman })),
			// đã hết lượt tự thử lại
			errors: [...this.errors.keys()]
				.filter((id) => on.has(id) && !this.timers.has(id) && !this.writing.has(id))
				.map((id) => ({ contactId: id, error: this.errors.get(id), at: this.store.lastMessage(id)?.at ?? 0 })),
		};
	}

	setMode(contactId, mode) {
		if (mode !== 'off' && contactId === this.notifyTo) throw new Error('Người này đang nhận thông báo nên AI không trả lời. Đổi ở trang Thông báo trước.');
		if (!this.store.setMode(contactId, mode)) throw new Error('Không tìm thấy người này.');
		if (mode === 'off') {
			this.cancel(contactId);
			this.store.supersedeDrafts(contactId);
			this.errors.delete(contactId);
		}
	}

	forget(contactId) {
		this.setMode(contactId, 'off');
		this.store.forget(contactId);
	}

	state() {
		const now = this.clock();
		const contacts = this.store.contacts();
		const names = new Map(contacts.map((c) => [c.id, c.name]));
		return {
			paused: this.paused,
			newMode: this.newMode,
			aiCalls: this.store.aiCallCount(now - DAY),
			aiCallsMax: this.config.maxAiCallsPerDay,
			contacts: contacts.map((c) => ({
				id: c.id,
				name: c.name,
				mode: c.mode,
				note: c.note,
				lastAt: c.last_at,
				humanPause: c.mode === 'auto' && c.paused_until > now,
				writing: this.writing.has(c.id) || (this.timers.has(c.id) && !this.errors.has(c.id)),
				error: this.errors.get(c.id) ?? null,
			})),
			drafts: this.store.openDrafts().map((d) => ({
				id: d.id,
				contactId: d.contact_id,
				name: names.get(d.contact_id) ?? this.store.contact(d.contact_id)?.name,
				text: d.text,
				needsHuman: !!d.needs_human,
				reason: d.reason,
				status: d.status,
				error: d.error,
				at: d.at,
				context: this.store.history(d.contact_id, 6).map(({ role, text }) => ({ role, text })),
			})),
			sent: this.store.recentSent().map((d) => ({ id: d.id, name: d.name, text: d.text, auto: !!d.auto, at: d.at })),
		};
	}

	stop() {
		for (const id of [...this.timers.keys(), ...this.writing.keys()]) this.cancel(id);
	}
}
