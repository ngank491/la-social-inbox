import http from 'node:http';

export const MAX_GUIDE = 20_000;

async function readJson(req) {
	let body = '';
	for await (const chunk of req) {
		body += chunk;
		if (body.length > 100_000) throw new Error('Nội dung quá dài.');
	}
	return body ? JSON.parse(body) : {};
}

/** API nội bộ cho trang Zalo của giao diện (lasi/zalo.py), chỉ mở ở 127.0.0.1. */
export function createServer({ bot, connection, guide, demo = false }) {
	const actions = {
		send: ({ id, text }) => bot.send(Number(id), String(text ?? '')),
		discard: ({ id }) => bot.discard(Number(id)),
		compose: ({ contactId }) => {
			const contact = bot.store.contact(String(contactId));
			if (!contact || contact.mode === 'off') throw new Error('Hãy bật người này trước.');
			if (bot.paused) throw new Error('Zalo đang tạm dừng AI.');
			void bot.compose(contact.id, { allowAuto: false }); // bạn đang xem nên luôn chờ duyệt
		},
		mode: ({ contactId, mode }) => bot.setMode(String(contactId), mode),
		newmode: ({ mode }) => bot.setNewMode(mode),
		notifyto: ({ contactId }) => bot.setNotifyTo(String(contactId ?? '')),
		notice: ({ contactId, text }) => bot.sendNotice(String(contactId), String(text ?? '')),
		report: ({ since }) => bot.report(Number(since) || 0),
		forget: ({ contactId }) => bot.forget(String(contactId)),
		note: ({ contactId, note }) => bot.setNote(String(contactId), String(note ?? '')),
		try: ({ text, contactId }) => bot.tryReply(String(text ?? ''), contactId ? String(contactId) : undefined),
		guide: ({ text }) => {
			if (typeof text !== 'string') throw new Error('Thiếu nội dung hướng dẫn.');
			if (text.length > MAX_GUIDE) throw new Error(`Hướng dẫn dài quá ${MAX_GUIDE} ký tự.`);
			guide.save(text);
		},
		pause: ({ paused }) => bot.setPaused(paused === true),
		connect: () => void connection.connect(),
		qr: () => void connection.loginWithQR(),
		logout: () => connection.logout(),
	};

	const server = http.createServer(async (req, res) => {
		const json = (status, data) => {
			res.writeHead(status, { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' });
			res.end(JSON.stringify(data));
		};
		try {
			// Chặn trang web lạ trong trình duyệt gọi vào đây (DNS rebinding, CSRF).
			if (req.headers.host !== `127.0.0.1:${server.address().port}` || req.headers['x-lasi-zalo'] !== '1') {
				return json(403, { error: 'Không được phép.' });
			}
			const { pathname } = new URL(req.url, 'http://127.0.0.1');
			if (req.method === 'GET' && pathname === '/api/state') {
				return json(200, { demo, guide: guide.read(), zalo: { ...connection.status, hasSession: connection.hasSession() }, ...bot.state() });
			}
			const action = pathname.match(/^\/api\/([a-z]+)$/)?.[1];
			if (req.method === 'POST' && Object.hasOwn(actions, action ?? '')) {
				return json(200, { result: (await actions[action](await readJson(req))) ?? null });
			}
			return json(404, { error: 'Không tìm thấy.' });
		} catch (error) {
			return json(400, { error: error.message });
		}
	});
	return server;
}
