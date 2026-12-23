import { spawn } from 'node:child_process';

const TIMEOUT = 300_000; // lasi.ai có thể thử lần lượt nhiều AI

/** Nhờ lasi.zalo_ai (Python) soạn câu trả lời, theo đúng trang Cài đặt AI của phần mềm. */
export class PythonWriter {
	constructor({ python, cwd, readGuide, args = ['-m', 'lasi.zalo_ai'] }) {
		Object.assign(this, { python, cwd, readGuide, args });
	}

	write({ history, contact, now = new Date() }) {
		const input = JSON.stringify({
			history: history.map(({ role, text }) => ({ role, text })),
			note: contact?.note ?? '',
			guide: this.readGuide(),
			now: now.toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh', dateStyle: 'full', timeStyle: 'short' }),
		});
		return new Promise((resolve, reject) => {
			const child = spawn(this.python, this.args, {
				cwd: this.cwd,
				env: { ...process.env, PYTHONUTF8: '1' },
				stdio: ['pipe', 'pipe', 'inherit'],
				timeout: TIMEOUT,
				windowsHide: true,
			});
			let output = '';
			child.stdout.setEncoding('utf8').on('data', (chunk) => (output += chunk));
			child.stdin.on('error', () => {}); // tiến trình con dừng sớm: lỗi được báo ở 'close'
			child.on('error', () => reject(new Error('Không chạy được phần AI của phần mềm.')));
			child.on('close', () => {
				let result;
				try {
					result = JSON.parse(output);
				} catch {
					return reject(new Error('Phần AI dừng giữa chừng hoặc quá lâu. Hãy thử lại.'));
				}
				if (result.error) reject(new Error(result.error));
				else resolve(result);
			});
			child.stdin.end(input);
		});
	}
}
