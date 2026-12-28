# Autologbook
<img width="1600" height="692" alt=" 2026-12-28 at 15 44 16" src="https://github.com/user-attachments/assets/a16c57b5-da69-40e1-a93b-6ed33fc593b5" />


Isi logbook Word dari Telegram. Kirim foto dan kegiatan ke bot, atur tanggal dan jam lewat tombol, lalu tekan **Simpan**. Laptop Anda mengisi baris yang sesuai di file Word.

```
Telegram -> n8n (antrean) <- agent di laptop (tiap menit) -> Logbook.docx
```

File Word tetap di laptop. Kalau laptop mati, entri menunggu di antrean n8n sampai laptop menyala. Teks dan foto yang Anda kirim melewati Telegram dan n8n.

## Yang dibutuhkan

- n8n versi terbaru dengan fitur Data Table, dan alamat HTTPS yang bisa dijangkau Telegram
- Bot Telegram dari [@BotFather](https://t.me/BotFather)
- Laptop Windows, macOS, atau Linux dengan Python 3.10+

## 1. Bot Telegram di n8n

1. Salin isi [workflow/1-bot-telegram.json](workflow/1-bot-telegram.json), lalu tekan **Ctrl+V** di workflow n8n yang baru.
2. Jalankan **Siapkan Tabel** sekali. Tabel `autologbook_queue` akan dibuat.
3. Buat credential Telegram dari token BotFather, lalu pilih di semua node Telegram.
4. Aktifkan workflow dan kirim `/start` ke bot. Bot membalas dengan Chat ID Anda.
5. Isi Chat ID itu di node **Pengaturan**, sesuaikan `timezone`, lalu simpan dan publikasikan lagi. Chat lain akan diabaikan.

Opsional: untuk tombol **Perhalus AI**, aktifkan node **Perhalus caption**, pilih credential Google Gemini, dan isi `konteks_ai` di **Pengaturan**. Catatan kegiatan akan dikirim ke Google. Tanpa ini, tombolnya tidak mengubah apa pun.

## 2. API untuk laptop

1. Tempel [workflow/2-api-agent.json](workflow/2-api-agent.json) ke workflow baru.
2. Buat credential **Header Auth**. Name: `X-Agent-Token`, Value: token acak yang panjang, misalnya dari:

   ```bash
   python -c "import secrets; print(secrets.token_urlsafe(32))"
   ```

3. Pilih credential itu di kedua node Webhook, dan credential Telegram di node **Tanya konflik** dan **Kirim hasil**.
4. Aktifkan workflow.

## 3. Siapkan file Word

Sudah punya logbook? Pakai saja, selama tiap tanggal punya satu baris di tabel. Format `09/09/2026`, `9-9-2026`, dan `Rabu, 9 September 2026` dikenali.

Belum punya? Lihat [contohnya](template/Logbook-contoh.docx), atau buat untuk tanggal Anda sendiri setelah langkah 4:

```bash
cd agent
.venv/bin/python make_template.py 2027-01-04 2027-03-31 --jam 08:00-16:00 --libur
```

Di Windows, ganti `.venv/bin/python` dengan `.venv\Scripts\python`. Opsi `--libur` menandai Sabtu dan Minggu sebagai Libur.

## 4. Agent di laptop

Unduh repo ini, lalu jalankan installer dua kali. Yang pertama membuat `agent/config.yaml` untuk Anda isi, yang kedua memasang agent.

Windows (PowerShell):

```powershell
powershell -ExecutionPolicy Bypass -File install.ps1
```

macOS dan Linux:

```bash
bash install.sh
```

Isi `config.yaml`:

| Kolom | Isi |
|---|---|
| `bot_token` | Token BotFather, dipakai untuk mengunduh foto |
| `webhook_base` | Alamat n8n, misalnya `https://n8n.example.com` |
| `agent_token` | Sama dengan Value di credential Header Auth |
| `docx_path` | Lokasi file Word. Di Windows pakai `/`, misalnya `C:/Users/nama/Documents/Logbook.docx` |
| `columns` | Nomor kolom tabel dari kiri, mulai 1. Isi `0` kalau tidak ada |
| `table` | Tabel ke berapa di dokumen |

Di macOS, izinkan `cron` di **System Settings > Privacy & Security > Full Disk Access** kalau file Word ada di Desktop atau Documents.

## Cara pakai

- Kirim foto, boleh album, dengan atau tanpa caption. Bisa juga teks saja.
- Caption lengkap: `tgl 9/9 | 09:00-15:00 | Rapat mentor`
- Awali dengan `timpa` atau `tambah` untuk baris yang sudah terisi. Kalau tidak, bot akan bertanya.
- `/status` melihat antrean, `/undo` mengembalikan isian terakhir.

## Keamanan file Word

Agent mengedit salinan, memeriksa bahwa baris lain tidak berubah, membuat cadangan, baru mengganti file asli. 30 cadangan terakhir disimpan di `logbook_backup`. Kalau file sedang dibuka di Word, agent menunggu.

## Kalau bermasalah

- **Entri tidak masuk:** lihat `agent/agent.log`.
- **403 di log:** `agent_token` berbeda dengan credential Header Auth.
- **404 di log:** workflow API belum aktif.
- **"Tanggal tidak ada":** tambahkan baris tanggal itu di Word, atau cek nomor kolom `tanggal`.

**Jangan pernah membagikan `config.yaml`.** Isinya token bot dan token agent. File itu sudah masuk `.gitignore`.

## Pengembangan

```bash
node workflow/test.mjs
cd agent && .venv/bin/python -m unittest
```

## Lisensi

[MIT](LICENSE)
