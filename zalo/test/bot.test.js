import assert from 'node:assert/strict';
import test from 'node:test';
import { setTimeout as sleep } from 'node:timers/promises';
import { Bot } from '../src/bot.js';
import { Store } from '../src/store.js';

function setup({ mode = 'draft', write, send, config = {} } = {}) {
	const store = new Store(':memory:');
	const sent = [];
	const calls = [];
	let n = 0;
	const bot = new Bot({
		store,
		config: { debounceMs: 15, maxAiCallsPerDay: 50, maxAutoPerContactHour: 10, maxAutoPerHour: 30, humanPauseMs: 60_000, ...config },
		writer: {
			write: async (input) => {
				calls.push(input);
				return write ? write(input) : { needsHuman: false, reason: 'ok', text: `trả lời ${calls.length}` };
			},
		},
		transport: {
			send: async (id, text) => {
				if (send) await send(id, text);
				sent.push([id, text]);
				return [`s${n++}`];
			},
		},
	});
	store.touchContact('a', 'An', Date.now());
	store.setMode('a', mode);
	let m = 0;
	const receive = (text, extra = {}) =>
		bot.onMessage({ contactId: 'a', name: 'An', text, isSelf: false, zaloId: `m${m++}`, at: Date.now(), ...extra });
	return { bot, store, sent, calls, receive };
}

test('người mới mặc định Tắt: không lưu nội dung, không gọi AI', async () => {
	const { bot, store, calls, receive } = setup();
	receive('bí mật', { contactId: 'la', name: 'Lạ' });
	await sleep(50);
	assert.equal(store.contact('la').mode, 'off');
	assert.equal(store.history('la').length, 0);
	assert.equal(calls.length, 0);
	assert.equal(bot.state().contacts.length, 2);
});

test('chế độ nháp: gom tin liên tiếp, không tự gửi, chỉ gửi khi duyệt', async () => {
	const { bot, store, sent, calls, receive } = setup();
	receive('một');
	receive('hai');
	await sleep(60);
	assert.equal(calls.length, 1);
	assert.deepEqual(calls[0].history.map((h) => h.text), ['một', 'hai']);
	assert.equal(sent.length, 0);
	const [draft] = bot.state().drafts;
	await bot.send(draft.id, 'đã sửa');
	assert.deepEqual(sent, [['a', 'đã sửa']]);
	assert.equal(bot.state().drafts.length, 0);
	assert.equal(store.lastMessage('a').text, 'đã sửa');
});

test('bấm Gửi hai lần chỉ gửi một tin', async () => {
	const { bot, sent, receive } = setup({ send: () => sleep(20) });
	receive('x');
	await sleep(50);
	const { id } = bot.state().drafts[0];
	const results = await Promise.allSettled([bot.send(id, 't'), bot.send(id, 't')]);
	assert.deepEqual(results.map((r) => r.status).sort(), ['fulfilled', 'rejected']);
	assert.equal(sent.length, 1);
});

test('tin trùng id không được xử lý lại', async () => {
	const { calls, receive } = setup();
	receive('x', { zaloId: 'same' });
	await sleep(40);
	receive('x', { zaloId: 'same' });
	await sleep(40);
	assert.equal(calls.length, 1);
});

test('có tin mới trong lúc AI soạn: bỏ kết quả cũ, soạn lại', async () => {
	const { bot, calls, receive } = setup({ write: async ({ history }) => (await sleep(40), { needsHuman: false, reason: '', text: `cho ${history.length} tin` }) });
	receive('một');
	await sleep(30);
	receive('hai');
	await sleep(110);
	assert.equal(calls.length, 2);
	assert.deepEqual(bot.state().drafts.map((d) => d.text), ['cho 2 tin']);
});

test('tự động: gửi luôn, và tin dội lại của bot không bị coi là bạn gõ tay', async () => {
	const { bot, store, sent, receive } = setup({ mode: 'auto' });
	receive('chào');
	await sleep(50);
	assert.deepEqual(sent, [['a', 'trả lời 1']]);
	bot.onMessage({ contactId: 'a', name: '', text: 'trả lời 1', isSelf: true, zaloId: 's0', at: Date.now() });
	assert.equal(store.contact('a').paused_until, 0);
	assert.equal(store.history('a').length, 2);
});

test('tự động: tin dội lại đến trước khi lệnh gửi xong', async () => {
	let bot;
	const s = setup({ mode: 'auto', send: async (id, text) => bot.onMessage({ contactId: id, name: '', text, isSelf: true, zaloId: 's0', at: Date.now() }) });
	bot = s.bot;
	s.receive('chào');
	await sleep(50);
	assert.equal(s.store.contact('a').paused_until, 0);
	assert.equal(s.store.history('a').length, 2);
});

test('tự động: không gửi khi AI cần người, có ảnh, hoặc đang tạm dừng', async () => {
	const human = setup({ mode: 'auto', write: () => ({ needsHuman: true, reason: 'tiền', text: 'gợi ý' }) });
	human.receive('vay tiền');
	const media = setup({ mode: 'auto' });
	media.receive('[Đã gửi ảnh]', { media: true });
	const paused = setup({ mode: 'auto' });
	paused.bot.setPaused(true);
	paused.receive('x');
	await sleep(60);
	for (const s of [human, media, paused]) assert.equal(s.sent.length, 0);
	assert.equal(human.bot.state().drafts[0].needsHuman, true);
	assert.equal(media.bot.state().drafts.length, 1);
	assert.equal(paused.calls.length, 0);
});

test('bạn trả lời tay: hủy nháp và ngừng tự động', async () => {
	const { bot, sent, receive } = setup({ mode: 'auto', write: async () => (await sleep(30), { needsHuman: false, reason: '', text: 'bot' }) });
	receive('hỏi');
	await sleep(25);
	bot.onMessage({ contactId: 'a', name: '', text: 'tôi tự trả lời', isSelf: true, zaloId: 'h1', at: Date.now() });
	await sleep(50);
	assert.equal(sent.length, 0);
	assert.equal(bot.state().drafts.length, 0);
	receive('hỏi tiếp');
	await sleep(80);
	assert.equal(sent.length, 0);
	assert.equal(bot.state().drafts.length, 1);
});

test('giới hạn tin tự động mỗi giờ và giới hạn gọi AI', async () => {
	const auto = setup({ mode: 'auto', config: { maxAutoPerContactHour: 1 } });
	auto.receive('1');
	await sleep(40);
	auto.receive('2');
	await sleep(40);
	assert.equal(auto.sent.length, 1);
	assert.equal(auto.bot.state().drafts.length, 1);
	const ai = setup({ config: { maxAiCallsPerDay: 0 } });
	ai.receive('1');
	await sleep(40);
	assert.equal(ai.calls.length, 0);
	assert.match(ai.bot.state().contacts[0].error, /lần gọi AI trong 24 giờ/);
});

test('gửi lỗi: giữ nháp kèm lỗi, không tự gửi lại', async () => {
	let tries = 0;
	const { bot, receive } = setup({ mode: 'auto', send: () => { tries++; throw new Error('mất mạng'); } });
	receive('x');
	await sleep(80);
	assert.equal(tries, 1);
	assert.match(bot.state().drafts[0].error, /mất mạng/);
});

test('chạy lại: chỉ soạn nháp cho tin cũ, kể cả chế độ tự động; bỏ qua tin đã bỏ', async () => {
	const { bot, store, sent, calls } = setup({ mode: 'auto' });
	store.addMessage({ contactId: 'a', zaloId: 'old', role: 'them', text: 'cũ', at: Date.now() - 1000 });
	bot.resume();
	await sleep(50);
	assert.equal(sent.length, 0);
	bot.discard(bot.state().drafts[0].id);
	bot.resume();
	await sleep(50);
	assert.equal(calls.length, 1);
});

test('tắt hoặc xóa dữ liệu một người trong lúc AI đang soạn', async () => {
	const { bot, store, receive } = setup({ write: async () => (await sleep(30), { needsHuman: false, reason: '', text: 'x' }) });
	receive('x');
	await sleep(25);
	bot.forget('a');
	await sleep(50);
	assert.equal(bot.state().drafts.length, 0);
	assert.equal(store.history('a').length, 0);
	assert.equal(store.contact('a').mode, 'off');
});
