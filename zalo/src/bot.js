const HOUR = 3_600_000;
const DAY = 24 * HOUR;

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
		this.store.touchContact(contactId, name, at);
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
		if (!contact || contact.mode === 'off') return;
		if (!this.store.addMessage({ contactId, zaloId, role: 'me', text, at })) return;
		// Bạn đã tự trả lời: bỏ nháp cũ và nhường cuộc trò chuyện cho bạn.
		this.cancel(contactId);
		this.store.supersedeDrafts(contactId);
		this.store.pauseContact(contactId, now + this.config.humanPauseMs);
	}

	cancel(contactId) {
		clearTimeout(this.timers.get(contactId));
		this.timers.delete(contactId);
		this.writing.delete(contactId);
	}

	schedule(contactId, options) {
		this.cancel(contactId);
		if (this.paused) return;
		this.timers.set(
			contactId,
			setTimeout(() => {
				this.timers.delete(contactId);
				void this.compose(contactId, options);
			}, this.config.debounceMs),
		);
	}

	async callAi(history, contact) {
		const now = this.clock();
		if (this.store.aiCallCount(now - DAY) >= this.config.maxAiCallsPerDay) {
			throw new Error(`Đã đủ ${this.config.maxAiCallsPerDay} lần gọi AI trong 24 giờ.`);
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

	async compose(contactId, { allowAuto = true } = {}) {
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
			if (isCurrent()) this.errors.set(contactId, this.explainError(error));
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
		if (this.store.autoCount(now - HOUR, contactId) >= this.config.maxAutoPerContactHour) return 'Đủ giới hạn mỗi người';
		if (this.store.autoCount(now - HOUR) >= this.config.maxAutoPerHour) return 'Đủ giới hạn chung';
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

	setMode(contactId, mode) {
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
			aiCalls: this.store.aiCallCount(now - DAY),
			aiCallsMax: this.config.maxAiCallsPerDay,
			contacts: contacts.map((c) => ({
				id: c.id,
				name: c.name,
				mode: c.mode,
				note: c.note,
				lastAt: c.last_at,
				humanPause: c.mode === 'auto' && c.paused_until > now,
				writing: this.timers.has(c.id) || this.writing.has(c.id),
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
		};
	}

	stop() {
		for (const id of [...this.timers.keys(), ...this.writing.keys()]) this.cancel(id);
	}
}
