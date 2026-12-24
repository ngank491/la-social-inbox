/**
 * Kết nối Zalo cá nhân cho LA Social Inbox. Do lasi.win_app (Windows) hoặc la-social-zalo.service (Linux) chạy.
 * Dữ liệu: <LASI_HOME>/data/zalo. Xem thử với dữ liệu giả, không nối Zalo: thêm --demo.
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { Bot } from './bot.js';
import { DemoConnection, DemoWriter, seedDemo } from './demo.js';
import { Guide } from './guide.js';
import { createServer } from './server.js';
import { Store } from './store.js';
import { PythonWriter } from './writer.js';
import { ZaloConnection } from './zalo.js';

const APP = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const demo = process.argv.includes('--demo');
const port = Number(process.env.LASI_ZALO_PORT) || 8796;
if (!demo && !process.env.LASI_HOME) {
	console.error('Zalo: thiếu biến môi trường LASI_HOME.');
	process.exit(1);
}
const dataDir = demo ? fs.mkdtempSync(path.join(os.tmpdir(), 'lasi-zalo-')) : path.join(process.env.LASI_HOME, 'data', 'zalo');
fs.mkdirSync(dataDir, { recursive: true, mode: 0o700 });

const config = {
	debounceMs: demo ? 1000 : 8000, // gom các tin nhắn liên tiếp
	maxAiCallsPerDay: 200, // chốt chặn duy nhất nếu AI và một bot khác trả lời qua lại mãi
	aiRetryMs: [2 * 60_000, 10 * 60_000], // AI lỗi (mất mạng, hết lượt tạm thời) thì soạn lại
	humanPauseMs: 30 * 60_000, // bạn tự trả lời thì AI nhường
};
const guide = new Guide(path.join(dataDir, 'huong-dan.md'));

const store = new Store(demo ? ':memory:' : path.join(dataDir, 'bot.db'));

let bot;
const onMessage = (message) => bot.onMessage(message);
const connection = demo
	? new DemoConnection({ onMessage })
	: new ZaloConnection({ sessionFile: path.join(dataDir, 'phien-zalo.json'), onMessage });
const writer = demo
	? new DemoWriter()
	: new PythonWriter({ python: process.env.LASI_PYTHON || 'python3', cwd: APP, readGuide: () => guide.read() });
bot = new Bot({ store, writer, transport: connection, config });

const server = createServer({ bot, connection, guide, demo });
server.on('error', (error) => {
	console.error(error.code === 'EADDRINUSE' ? `Zalo: cổng ${port} đang được dùng.` : error.message);
	process.exit(1);
});
server.listen(port, '127.0.0.1', () => {
	// Chỉ nối Zalo khi đã giữ được cổng, để không có hai tiến trình cùng trả lời.
	if (demo) seedDemo(bot, connection);
	else {
		bot.resume();
		void connection.connect();
	}
});

function shutdown() {
	bot.stop();
	connection.disconnect();
	server.close();
	server.closeAllConnections();
	setTimeout(() => process.exit(0), 300);
}
process.on('SIGINT', shutdown);
process.on('SIGTERM', shutdown);
