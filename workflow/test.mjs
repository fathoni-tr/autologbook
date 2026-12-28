// node workflow/test.mjs: tes kode di dalam workflow tanpa n8n
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const load = (f) => JSON.parse(readFileSync(new URL(f, import.meta.url), 'utf8'));
const [bot, api] = [load('1-bot-telegram.json'), load('2-api-agent.json')];
const code = (wf, name) => wf.nodes.find((n) => n.name === name).parameters.jsCode;
const first = (json) => ({ first: () => ({ json }) });

const cfg = { chat_id: '42', timezone: 'Asia/Jakarta' };
const parse = (u, c = cfg) => new Function('$', '$input', code(bot, 'Parse update'))((n) => first(n === 'Pengaturan' ? c : u), first({}))[0].json;
const msg = (m, chat = 42) => parse({ message: { message_id: 7, chat: { id: chat }, ...m } });
const tap = (data, text) => parse({ callback_query: { id: 'q', data, message: { message_id: 9, chat: { id: 42 }, text } } });
const now = new Date().toLocaleDateString('en-CA', { timeZone: cfg.timezone });
const year = now.slice(0, 4);

// Hanya chat terdaftar yang dilayani, /start menampilkan Chat ID
assert.equal(msg({ text: 'halo' }, 1).action, 'ignore');
assert.match(msg({ text: '/start' }, 1).reply, /Chat ID kamu: 1 \(BELUM/);
assert.equal(parse({ message: { message_id: 1, chat: { id: 1 }, text: 'x' } }, { ...cfg, chat_id: '' }).action, 'ignore');

// Caption lengkap
const p = msg({ photo: [{ file_id: 'a' }, { file_id: 'b' }], caption: `tgl 9/9/${year} | 09:00-15:00 | rapat mentor` });
assert.deepEqual([p.action, p.file_id, p.tanggal, p.jam_masuk, p.jam_pulang, p.kegiatan], ['photo', 'b', `09/09/${year}`, '09:00', '15:00', 'Rapat mentor']);
assert.equal(msg({ text: 'tgl 31/2 rapat' }).action, 'reply');

// Panel: isi, ubah lewat tombol, simpan
const panel = msg({ text: 'belajar n8n' });
assert.ok(panel.text.includes(now.split('-').reverse().join('/')));
const jam = tap('jm:set:0900-1500', panel.text);
assert.deepEqual([jam.action, jam.jam_masuk, jam.jam_pulang], ['cb_main', '09:00', '15:00']);
const save = tap('ok', jam.text);
assert.deepEqual([save.action, save.key, save.kegiatan, save.jam_masuk], ['cb_save', 't7', 'Belajar n8n', '09:00']);
const ask = tap('kg:type', panel.text);
assert.match(msg({ text: 'ikut rapat', reply_to_message: { text: ask.text } }).text, /Kegiatan: Ikut rapat/);
assert.deepEqual([tap('r:t7', 'x').mode, tap('a:t7', 'x').mode, tap('c:t7', 'x').status], ['replace', 'append', 'cancelled']);

// Antrean: album digabung, urut waktu, tabel kosong aman
const pull = (rows) => new Function('$input', code(api, 'Susun entri'))({ all: () => rows.map((json) => ({ json })) })[0].json.entries;
assert.deepEqual(pull([{}]), []);
const row = (id, group_key, message_id, x = {}) => ({ id, group_key, message_id, received_ms: id, ...x });
const e = pull([row(3, 't9', 9), row(2, 'm1', 2, { file_id: 'f2' }), row(1, 'm1', 1, { file_id: 'f1', kegiatan: 'x' })]);
assert.deepEqual(e.map((x) => [x.group_key, x.file_ids]), [['m1', ['f1', 'f2']], ['t9', []]]);

// Pesan hasil aman untuk mode HTML Telegram
const note = new Function('$input', code(api, 'Susun pesan'))(first({ status: 'conflict', note: 'a_b <x> & y', chat_id: '42', group_key: 'm1' }))[0].json;
assert.equal(note.text, '⚠️ a_b &lt;x&gt; &amp; y\n\nMau diapakan?');

console.log('semua tes workflow lolos');
