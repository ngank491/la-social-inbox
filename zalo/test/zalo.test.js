import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { LoginQRCallbackEventType as QR, ThreadType, UserMessage, GroupMessage } from 'zca-js';
import { normalizeMessage, ZaloConnection } from '../src/zalo.js';

const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'zalo-bot-'));
test.after(() => fs.rmSync(dir, { recursive: true }));
const raw = (extra) => ({ uidFrom: '9', idTo: '1', dName: 'An', msgId: '5', ts: '1700000000000', msgType: 'webchat', content: 'chào', ...extra });

function fakeApi() {
	const listener = new EventEmitter();
	Object.assign(listener, { start() { this.started = true; }, stop() { this.stopped = true; }, ctx: { settings: { features: { socket: { close_and_retry_codes: [1006, 3000] } } } } });
	return { listener, getCookie: () => ({ toJSON: () => ({ cookies: [{ key: 'k', value: 'mới' }] }) }), sendMessage: async (m, id, type) => { assert.equal(type, ThreadType.User); return { message: { msgId: 77 }, attachment: [] }; } };
}

test('đổi tin nhắn thật của zca-js', () => {
	const m = normalizeMessage(new UserMessage('1', raw()));
	assert.deepEqual([m.contactId, m.name, m.text, m.isSelf, m.media, m.zaloId], ['9', 'An', 'chào', false, false, '5']);
	const self = normalizeMessage(new UserMessage('1', raw({ uidFrom: '0', idTo: '9' })));
	assert.deepEqual([self.contactId, self.isSelf], ['9', true]);
	const photo = normalizeMessage(new UserMessage('1', raw({ msgType: 'chat.photo', content: { title: '', href: 'x' } })));
	assert.deepEqual([photo.text, photo.media], ['[Đã gửi ảnh]', true]);
	assert.equal(normalizeMessage(new GroupMessage('1', raw())), null);
});

test('QR -> kết nối -> lưu phiên -> nhận/gửi -> nhường Zalo Web', async () => {
	const api = fakeApi();
	const received = [];
	const sessionFile = path.join(dir, 's.json');
	const seen = [];
	const c = new ZaloConnection({
		sessionFile,
		onMessage: (m) => received.push(m),
		createZalo: () => ({
			loginQR: async (_o, cb) => {
				cb({ type: QR.QRCodeGenerated, data: { image: 'AAA' }, actions: {} });
				seen.push(c.status.qr);
				cb({ type: QR.GotLoginInfo, data: { cookie: [], imei: 'i', userAgent: 'u' }, actions: null });
				return api;
			},
		}),
	});
	await c.loginWithQR();
	assert.deepEqual(seen, ['AAA']);
	await assert.rejects(c.send('9', 'x'), /chưa kết nối/);
	api.listener.emit('connected');
	assert.equal(c.status.state, 'connected');
	assert.equal(JSON.parse(fs.readFileSync(sessionFile)).cookie[0].value, 'mới');
	api.listener.emit('message', new UserMessage('1', raw()));
	assert.equal(received.length, 1);
	assert.deepEqual(await c.send('9', 'x'), ['77']);
	assert.deepEqual(api.listener.ctx.settings.features.socket.close_and_retry_codes, [1006]);
	api.listener.emit('closed', 3000, '');
	assert.match(c.status.detail, /Zalo Web/);
	assert.equal(c.retryTimer?._destroyed ?? true, true);
});

test('mất mạng thì hẹn nối lại; đăng xuất thì xóa phiên và bỏ đăng nhập đến muộn', async () => {
	const sessionFile = path.join(dir, 't.json');
	fs.writeFileSync(sessionFile, '{"cookie":[],"imei":"i","userAgent":"u"}');
	const api = fakeApi();
	let release;
	const c = new ZaloConnection({ sessionFile, onMessage() {}, createZalo: () => ({ login: () => new Promise((r) => (release = () => r(api))) }) });
	const first = c.connect();
	release();
	await first;
	api.listener.emit('closed', 1006, '');
	assert.match(c.status.detail, /Tự thử lại/);
	const second = c.connect();
	c.logout();
	release();
	await second;
	assert.equal(c.api, undefined);
	assert.equal(fs.existsSync(sessionFile), false);
});
