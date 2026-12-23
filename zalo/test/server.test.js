import assert from 'node:assert/strict';
import fs from 'node:fs';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { Bot } from '../src/bot.js';
import { DemoConnection, DemoWriter } from '../src/demo.js';
import { Guide } from '../src/guide.js';
import { createServer } from '../src/server.js';
import { Store } from '../src/store.js';
import { PythonWriter } from '../src/writer.js';

const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'lasi-zalo-'));
const guide = new Guide(path.join(dir, 'g.md'));
const connection = new DemoConnection({});
const config = { debounceMs: 1, maxAiCallsPerDay: 9, maxAutoPerContactHour: 9, maxAutoPerHour: 9, humanPauseMs: 1 };
const bot = new Bot({ store: new Store(':memory:'), writer: new DemoWriter(), transport: connection, config });
const server = createServer({ bot, connection, guide });
await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
test.after(() => {
	server.close();
	server.closeAllConnections();
	fs.rmSync(dir, { recursive: true });
});

function request(method, url, body, headers = { 'x-lasi-zalo': '1' }) {
	return new Promise((resolve, reject) => {
		const req = http.request({ host: '127.0.0.1', port: server.address().port, method, path: url, headers }, (res) => {
			let data = '';
			res.on('data', (c) => (data += c)).on('end', () => resolve({ status: res.statusCode, data: JSON.parse(data) }));
		});
		req.on('error', reject).end(body && JSON.stringify(body));
	});
}

test('chặn yêu cầu từ trang web lạ', async () => {
	assert.equal((await request('GET', '/api/state', null, {})).status, 403);
	assert.equal((await request('GET', '/api/state', null, { 'x-lasi-zalo': '1', host: 'evil.example' })).status, 403);
	assert.equal((await request('POST', '/api/constructor', {})).status, 404);
});

test('hướng dẫn chung, hướng dẫn riêng, chế độ và thử câu trả lời', async () => {
	assert.equal((await request('POST', '/api/guide', { text: 'Tôi là Lan' })).status, 200);
	assert.equal((await request('POST', '/api/guide', { text: 'x'.repeat(20_001) })).status, 400);
	assert.equal((await request('GET', '/api/state')).data.guide, 'Tôi là Lan');
	bot.store.touchContact('a', 'An', Date.now());
	assert.equal((await request('POST', '/api/note', { contactId: 'a', note: 'Gọi là sếp' })).status, 200);
	assert.equal((await request('POST', '/api/mode', { contactId: 'a', mode: 'sai' })).status, 400);
	const { result } = (await request('POST', '/api/try', { text: 'mấy giờ', contactId: 'a' })).data;
	assert.match(result.reason, /Gọi là sếp/);
	assert.equal(bot.store.history('a').length, 0);
});

test('PythonWriter: gửi dữ liệu qua stdin, đọc kết quả và lỗi', async () => {
	const run = (code) =>
		new PythonWriter({ python: process.execPath, cwd: dir, readGuide: () => 'HD', args: ['-e', code] }).write({
			history: [{ role: 'them', text: 'chào "bạn"\n', id: 1 }],
			contact: { note: 'N' },
		});
	const echo = `let s='';process.stdin.on('data',c=>s+=c).on('end',()=>{const d=JSON.parse(s);console.log(JSON.stringify({needsHuman:false,reason:d.guide+d.note,text:d.history[0].text}))})`;
	assert.deepEqual(await run(echo), { needsHuman: false, reason: 'HDN', text: 'chào "bạn"\n' });
	await assert.rejects(run(`console.log('{"error":"hết lượt"}')`), /hết lượt/);
	await assert.rejects(run('process.exit(1)'), /dừng giữa chừng/);
});
