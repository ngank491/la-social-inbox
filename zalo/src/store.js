import fs from 'node:fs';
import path from 'node:path';
import { DatabaseSync } from 'node:sqlite';

export const MODES = ['off', 'draft', 'auto'];

export class Store {
	constructor(file) {
		if (file !== ':memory:') fs.mkdirSync(path.dirname(file), { recursive: true });
		this.db = new DatabaseSync(file);
		this.db.exec(`
			CREATE TABLE IF NOT EXISTS contacts (
				id TEXT PRIMARY KEY, name TEXT NOT NULL, mode TEXT NOT NULL DEFAULT 'off',
				paused_until INTEGER NOT NULL DEFAULT 0, last_at INTEGER NOT NULL
			);
			CREATE TABLE IF NOT EXISTS messages (
				id INTEGER PRIMARY KEY, contact_id TEXT NOT NULL, zalo_id TEXT UNIQUE,
				role TEXT NOT NULL CHECK (role IN ('them','me')),
				text TEXT NOT NULL, media INTEGER NOT NULL DEFAULT 0, at INTEGER NOT NULL
			);
			CREATE INDEX IF NOT EXISTS messages_contact ON messages(contact_id, id);
			CREATE TABLE IF NOT EXISTS drafts (
				id INTEGER PRIMARY KEY, contact_id TEXT NOT NULL, text TEXT NOT NULL,
				needs_human INTEGER NOT NULL, reason TEXT NOT NULL,
				status TEXT NOT NULL DEFAULT 'pending', auto INTEGER NOT NULL DEFAULT 0,
				error TEXT, at INTEGER NOT NULL
			);
			CREATE INDEX IF NOT EXISTS drafts_status ON drafts(status, at);
			CREATE TABLE IF NOT EXISTS ai_calls (at INTEGER NOT NULL);
			CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
		`);
		const columns = this.db.prepare('PRAGMA table_info(contacts)').all();
		if (!columns.some((c) => c.name === 'note')) this.db.exec(`ALTER TABLE contacts ADD COLUMN note TEXT NOT NULL DEFAULT ''`);
		// Tắt máy giữa lúc gửi: không biết tin đã đi chưa nên không được tự gửi lại.
		this.db
			.prepare(`UPDATE drafts SET status='failed', error=? WHERE status='sending'`)
			.run('Chương trình dừng giữa lúc gửi. Hãy kiểm tra trên Zalo trước khi gửi lại.');
	}

	/** mode chỉ áp dụng khi đây là người chưa có trong danh sách. */
	touchContact(id, name, at, mode = 'off') {
		this.db
			.prepare(
				`INSERT INTO contacts(id, name, last_at, mode) VALUES(?, ?, ?, ?)
				 ON CONFLICT(id) DO UPDATE SET last_at = max(last_at, excluded.last_at),
				 name = CASE WHEN ? THEN excluded.name ELSE name END`,
			)
			.run(id, name || `Người dùng ${id}`, at, mode, name ? 1 : 0);
	}
	contact(id) {
		return this.db.prepare('SELECT * FROM contacts WHERE id=?').get(id);
	}
	contacts(limit = 200) {
		return this.db.prepare('SELECT * FROM contacts ORDER BY last_at DESC LIMIT ?').all(limit);
	}
	setMode(id, mode) {
		if (!MODES.includes(mode)) throw new Error('Chế độ không hợp lệ');
		return this.db.prepare('UPDATE contacts SET mode=?, paused_until=0 WHERE id=?').run(mode, id).changes > 0;
	}
	setNote(id, note) {
		return this.db.prepare('UPDATE contacts SET note=? WHERE id=?').run(note, id).changes > 0;
	}
	pauseContact(id, until) {
		this.db.prepare('UPDATE contacts SET paused_until=? WHERE id=?').run(until, id);
	}

	/** Trả về false nếu tin này đã được lưu trước đó. */
	addMessage({ contactId, zaloId = null, role, text, media = false, at }) {
		return (
			this.db
				.prepare(
					'INSERT OR IGNORE INTO messages(contact_id, zalo_id, role, text, media, at) VALUES(?,?,?,?,?,?)',
				)
				.run(contactId, zaloId, role, text, media ? 1 : 0, at).changes > 0
		);
	}
	history(contactId, limit = 30) {
		return this.db
			.prepare('SELECT * FROM messages WHERE contact_id=? ORDER BY id DESC LIMIT ?')
			.all(contactId, limit)
			.reverse();
	}
	lastMessage(contactId) {
		return this.db.prepare('SELECT * FROM messages WHERE contact_id=? ORDER BY id DESC LIMIT 1').get(contactId);
	}

	addDraft({ contactId, text, needsHuman, reason, at }) {
		return Number(
			this.db
				.prepare('INSERT INTO drafts(contact_id, text, needs_human, reason, at) VALUES(?,?,?,?,?)')
				.run(contactId, text, needsHuman ? 1 : 0, reason, at).lastInsertRowid,
		);
	}
	draft(id) {
		return this.db.prepare('SELECT * FROM drafts WHERE id=?').get(id);
	}
	openDrafts() {
		return this.db
			.prepare(`SELECT * FROM drafts WHERE status IN ('pending','sending','failed') ORDER BY at DESC`)
			.all();
	}
	messagesSince(at) {
		return this.db.prepare('SELECT id, contact_id contactId, role, text, at FROM messages WHERE at>=? ORDER BY id').all(at);
	}
	draftsSince(at) {
		return this.db
			.prepare('SELECT id, contact_id contactId, text, needs_human needsHuman, reason, status, error, at FROM drafts WHERE at>=? ORDER BY id')
			.all(at);
	}
	recentSent(limit = 30) {
		return this.db
			.prepare(
				`SELECT d.id, d.text, d.auto, d.at, c.name FROM drafts d JOIN contacts c ON c.id=d.contact_id
				 WHERE d.status='sent' ORDER BY d.at DESC, d.id DESC LIMIT ?`,
			)
			.all(limit);
	}
	hasOpenDraft(contactId) {
		return !!this.db
			.prepare(`SELECT 1 FROM drafts WHERE contact_id=? AND status IN ('pending','sending','failed')`)
			.get(contactId);
	}
	/** Đã có nháp được gửi hoặc bị bỏ qua kể từ thời điểm này. */
	handledSince(contactId, at) {
		return !!this.db
			.prepare(`SELECT 1 FROM drafts WHERE contact_id=? AND status IN ('sent','discarded') AND at>=?`)
			.get(contactId, at);
	}
	supersedeDrafts(contactId) {
		this.db
			.prepare(`UPDATE drafts SET status='superseded' WHERE contact_id=? AND status IN ('pending','failed')`)
			.run(contactId);
	}
	/** Giữ quyền gửi một bản nháp; chỉ một lời gọi thành công, tránh gửi trùng. */
	claimDraft(id, text, auto) {
		return (
			this.db
				.prepare(
					`UPDATE drafts SET status='sending', text=?, auto=?, error=NULL WHERE id=? AND status IN ('pending','failed')`,
				)
				.run(text, auto ? 1 : 0, id).changes > 0
		);
	}
	finishDraft(id, status, { error = null, at } = {}) {
		this.db.prepare('UPDATE drafts SET status=?, error=?, at=coalesce(?, at) WHERE id=?').run(status, error, at ?? null, id);
	}
	discardDraft(id) {
		return (
			this.db.prepare(`UPDATE drafts SET status='discarded' WHERE id=? AND status IN ('pending','failed')`).run(id)
				.changes > 0
		);
	}
	addAiCall(at) {
		this.db.prepare('INSERT INTO ai_calls(at) VALUES(?)').run(at);
	}
	aiCallCount(since) {
		return this.db.prepare('SELECT count(*) n FROM ai_calls WHERE at>=?').get(since).n;
	}
	getSetting(key) {
		return this.db.prepare('SELECT value FROM settings WHERE key=?').get(key)?.value;
	}
	setSetting(key, value) {
		this.db.prepare('INSERT OR REPLACE INTO settings(key, value) VALUES(?,?)').run(key, String(value));
	}
	/** Xóa hẳn nội dung chat, nháp và hướng dẫn riêng của một người. */
	forget(contactId) {
		this.setNote(contactId, '');
		this.db.prepare('DELETE FROM messages WHERE contact_id=?').run(contactId);
		this.db.prepare('DELETE FROM drafts WHERE contact_id=?').run(contactId);
	}
	close() {
		this.db.close();
	}
}
