# API TV Stayloka

Pegangan untuk aplikasi TV kamar (Flutter, Android TV). Server: modul Odoo `stayloka`.

Aturan bisnis ada di `models/api.py`, rute di `controllers/tv.py`. Bila dokumen ini berbeda dengan kode, kode yang benar. Perbarui dokumen ini setiap kali API berubah.

## Dasar

| Hal | Ketentuan |
|---|---|
| Awalan | `https://<server>/stayloka/api/tv` |
| Database | Server di internet memilih database dari nama domain (`dbfilter = ^%d$`, mis. `stayloka.selstudio.id` → `stayloka`) atau karena hanya punya satu database, jadi TV tidak mengirim apa pun. Server dengan beberapa database tanpa aturan itu (komputer pengembangan) butuh header **`X-Odoo-Database: <nama database>`** di setiap permintaan; tanpa itu jawabannya 404. |
| Autentikasi | Header **`Authorization: Bearer <token>`**. Token didapat sekali dari `/daftar`, simpan di penyimpanan aman perangkat. TV tidak memakai sesi atau cookie Odoo. |
| Format | JSON UTF-8. Badan POST: `Content-Type: application/json`, paling besar 4 KB. |
| Bentuk jawaban | Berhasil: `{"ok": true, "data": …}`. Gagal: `{"ok": false, "galat": "pesan untuk ditampilkan"}`. |
| Waktu | UTC, ISO 8601, contoh `2026-12-07T02:30:34Z`. |
| Cache | Jawaban JSON `Cache-Control: no-store`. Berkas media boleh disimpan selamanya (lihat `/media`). |

### Kode status HTTP

| Kode | Arti | Yang dilakukan TV |
|---|---|---|
| 200 | Berhasil | — |
| 400 | Isian salah (pesan di `galat`) | Perbaiki permintaan; jangan diulang terus |
| 401 | Token tidak dikenal | Hapus token, panggil `/daftar` lagi |
| 403 | TV belum terpasang/dilepas, atau layanan tidak aktif (media) | Panggil `/status` untuk tahu keadaannya |
| 404 | Data tidak ditemukan (perintah, media) | Abaikan; ambil ulang `/konfigurasi` |
| 409 | Bentrok sesaat | Ulangi beberapa detik kemudian |
| 429 | Terlalu banyak pendaftaran dari jaringan ini | Tunggu beberapa menit |
| 5xx / jaringan putus | Server bermasalah | Tetap tampilkan data terakhir, ulangi dengan jeda bertambah |

## Alur TV

```
mulai
  └─ punya token? ── tidak ──> POST /daftar ──> simpan token, tampilkan kode pasangan
        │                                          │
        ya                                         ▼
        ▼                               GET /status tiap 5 detik
  POST /detak tiap 60 detik  <── terpasang ──  (kode diganti otomatis bila kedaluwarsa)
        │
        ├─ layanan != "aktif"      → layar penangguhan (nama properti tetap boleh tampil)
        ├─ versi_terbit != versi konten di TV → GET /konfigurasi?versi=<versi di TV>
        ├─ perintah[]              → jalankan, lalu POST /perintah/<id>/selesai
        └─ status_pasang "dilepas" → hapus token dan data tamu, kembali ke /daftar
```

## Rute

### POST `/daftar`

Tanpa token. Dipanggil saat TV belum punya token atau setelah dilepas.

Badan (semua opsional):

```json
{"device_id": "a1b2c3d4", "model": "Android TV 43\"", "versi_app": "0.1.0"}
```

Batas panjang: `device_id` 128, `model` 64, `versi_app` 32 karakter.

Jawaban:

```json
{"ok": true, "data": {"token": "…43 karakter…", "kode_pasangan": "K7M2QX", "kode_berlaku": "2026-12-07T02:30:34Z"}}
```

- **Token hanya dikirim sekali.** Server menyimpan hash-nya saja dan tidak bisa menampilkannya lagi.
- Tampilkan `kode_pasangan` besar di layar. Hurufnya tanpa I, O, 0, dan 1, jadi tidak ada karakter yang tertukar.
- Owner atau pengelola memasukkan kode itu di Odoo (**Pasang TV**) dan memilih kamar.
- Paling banyak 30 pendaftaran per alamat IP per 15 menit (selebihnya 429).

### GET `/status`

Token wajib. Query opsional `versi_app`. Dipakai selama menunggu dipasang (mis. tiap 5 detik). Setiap panggilan juga dicatat sebagai "TV terlihat" (online).

| `status_pasang` | Isi `data` |
|---|---|
| `menunggu` | `kode_pasangan`, `kode_berlaku`. Kode diganti otomatis bila sudah kedaluwarsa (15 menit); selalu tampilkan kode dari jawaban terakhir. |
| `terpasang` | `properti {kode, nama}`, `kamar {nomor}`, `layanan` (`aktif` / `ditangguhkan` / `berhenti`), `versi_terbit` (0 = belum pernah terbit), `pin_setelan` (4-8 angka; TV memintanya sebelum membuka layar setelan) |
| `dilepas` | Tidak ada isi lain. Hapus token dan data tamu, lalu `/daftar` lagi. |

### POST `/detak`

Token wajib. Sinyal rutin, **tiap 60 detik**. TV dianggap offline bila tidak ada sinyal selama 5 menit.

Badan (opsional):

```json
{"versi_app": "0.1.0", "versi_konten": 3}
```

`versi_konten` adalah versi konfigurasi yang sedang ditampilkan TV (bilangan bulat ≥ 0, 0 = belum ada). Nilai ini terlihat di Odoo untuk memantau TV yang tertinggal.

Jawaban: sama dengan `/status`. Bila `terpasang`, ada tambahan `perintah`, `permintaan` (lihat `/permintaan`), `bahasa_tamu` (`id` / `en`; `null` bila kamar kosong, pakai `branding.bahasa`), dan `cuaca`.

`cuaca` adalah prakiraan BMKG untuk jam ini, atau `null` (kode wilayah belum diisi atau data kedaluwarsa; TV tidak menampilkan cuaca):

```json
{"suhu": 26, "teks": "Berawan", "teks_en": "Mostly Cloudy", "ikon": "berawan", "malam": false}
```

`ikon`: `cerah`, `cerah_berawan`, `berawan`, `hujan`, `petir`, `kabut`; kunci yang tidak dikenal ditampilkan sebagai `berawan`. `malam` = di luar pukul 06.00–18.00 waktu properti. TV wajib mencantumkan **BMKG** sebagai sumber di dekatnya.

Contoh jawaban:

```json
{"ok": true, "data": {
  "status_pasang": "terpasang", "properti": {"kode": "HTL-CONTOH", "nama": "Hotel Contoh"},
  "kamar": {"nomor": "101"}, "layanan": "aktif", "versi_terbit": 3,
  "perintah": [
    {"id": 41, "jenis": "sambut", "isi": {"inap_id": 17, "nama_tamu": "Budi Santoso", "kamar": "101"}},
    {"id": 42, "jenis": "hapus_tamu", "isi": {"inap_id": 16}},
    {"id": 43, "jenis": "muat_ulang", "isi": {}},
    {"id": 51, "jenis": "pesan", "isi": {"pesan_id": 9, "teks": "Tamu menunggu di lobi.", "kamar": "101"}}
  ]
}}
```

- Jalankan berurutan menurut `id`.
- **Perintah dikirim ulang** di setiap detak sampai dilaporkan. Simpan `id` yang sudah dijalankan; perintah yang sama tidak boleh dijalankan dua kali.
- Perintah tetap dikirim saat layanan ditangguhkan (penghapusan data tamu tidak boleh tertahan).

| Jenis | Yang dilakukan TV |
|---|---|
| `sambut` | Simpan nama tamu, tampilkan sambutan memakai `branding.salam_sambutan` (ganti `{nama_tamu}`). |
| `hapus_tamu` | Hapus semua data tamu `inap_id` itu: nama, riwayat tontonan, akun aplikasi yang sempat masuk (mis. YouTube), lalu kembali ke layar awal. Laporkan **gagal** bila ada yang tidak bisa dihapus. Kanal aplikasi dengan `simpan_akun: false` tidak dihitung: aplikasi itu tidak menyimpan akun tamu, jadi tidak menyebabkan laporan gagal. |
| `muat_ulang` | Ambil ulang `/konfigurasi` (tanpa `versi`) dan muat ulang tampilan. |
| `pesan` | Tampilkan `isi.teks` (paling banyak 300 karakter) di atas beranda sampai tamu menekan OK; pesan beruntun tampil satu per satu. Jangan disimpan ke penyimpanan TV. Laporkan **selesai** begitu pesan tampil (bukan saat dibaca). Tunda (jangan lapor) saat layar siaga atau layanan tidak aktif. Server membatalkan pesan yang tidak diterima dalam 12 jam, dan saat tamu check-out; `hapus_tamu` juga menghapus pesan yang belum dibaca. |

### POST `/permintaan`

Token wajib. Tamu meminta layanan kamar. `layanan_id` diambil dari `konfigurasi.layanan_kamar`.

```json
{"layanan_id": 3}
```

Jawaban: `{"ok": true, "data": {"id": 12, "layanan_id": 3, "status": "baru"}}`.

- Meminta layanan yang permintaannya belum selesai tidak membuat yang baru; jawabannya permintaan yang lama.
- Kamar belum check-in: 400. Layanan tidak ada atau sudah dinonaktifkan: 404. Layanan properti tidak aktif: 403.
- Bila gagal (termasuk jaringan putus), beri tahu tamu untuk menghubungi resepsionis. Jangan diantre untuk dikirim belakangan.

Status terbaru datang di jawaban `/detak`:

```json
"permintaan": [{"id": 12, "layanan_id": 3, "status": "diproses"}]
```

- `null` = kamar belum check-in: tombol Layanan Kamar tidak bisa dipakai. `[]` = terisi, belum ada permintaan.
- Berisi permintaan tamu yang sedang menginap, yang terakhir per layanan. `status`: `baru`, `diproses`, `selesai`. Yang dibatalkan tidak dikirim.

### POST `/perintah/<id>/selesai`

Token wajib. Laporan hasil satu perintah.

```json
{"berhasil": true, "pesan": "opsional, paling panjang 500 karakter"}
```

- `berhasil` wajib boolean.
- Untuk `hapus_tamu`, laporan gagal membuat kamar ditandai **"Perlu dicek"** di front desk. Tanda yang sama muncul bila TV tidak melapor dalam 10 menit.
- Perintah milik TV lain, atau TV yang sudah dilepas: 404.
- Laporan ulang atas perintah yang sudah ditutup tidak mengubah apa pun (jawaban tetap 200 dengan status terakhir).

Jawaban: `{"ok": true, "data": {"id": 41, "status": "selesai"}}`. Status yang mungkin: `selesai`, `gagal`, `batal` (sudah dibatalkan server, mis. tamu check-out sebelum sambutan sempat tampil).

### GET `/konfigurasi?versi=<N>`

Token wajib. `versi` adalah versi yang sudah dipegang TV (kosongkan untuk meminta versi terbaru).

```json
{"ok": true, "data": {
  "layanan": "aktif", "properti": {"kode": "HTL-CONTOH", "nama": "Hotel Contoh"}, "kamar": {"nomor": "101"},
  "versi": 3, "berubah": true, "konfigurasi": { … }
}}
```

| Keadaan | `versi` | `berubah` | `konfigurasi` |
|---|---|---|---|
| Layanan ditangguhkan / berhenti | `null` | `false` | `null`, tampilkan layar penangguhan |
| Belum pernah terbit | `0` | `false` | `null`, tampilkan layar bawaan |
| `versi` TV sama dengan versi terbit | N | `false` | `null`, tidak perlu apa-apa |
| Ada versi lain | N | `true` | snapshot lengkap |

TV belum terpasang atau sudah dilepas: 403.

Isi `konfigurasi` (skema 1):

```json
{
  "skema": 1,
  "properti": {"kode": "HTL-CONTOH", "nama": "Hotel Contoh", "jenis": "hotel"},
  "branding": {
    "warna_utama": "#17224D", "warna_aksen": "#FF6B4A",
    "salam_sambutan": "Selamat datang, {nama_tamu}", "bahasa": "id", "zona_waktu": "WIB",
    "wifi_nama": "Contoh-Guest", "wifi_sandi": "…",
    "logo": {"sha1": "…40 heksadesimal…", "url": "/stayloka/api/tv/media/…"},
    "gambar_latar": {"sha1": "…", "url": "…"},
    "latar_jenis": "gambar",
    "latar_video": null,
    "alamat": "Jl. Contoh No. 1, Kota"
  },
  "kamar": [{"id": 5, "nomor": "101", "lantai": "1", "tipe": "Deluxe"}],
  "kanal": [{"id": 9, "nomor": 1, "nama": "Info Hotel", "sumber": "aplikasi", "nilai": "id.contoh.info",
             "logo": {"sha1": "…", "url": "…"}}],
  "kategori": [{"id": 3, "nama": "Fasilitas"}],
  "konten": [{"id": 12, "kategori_id": 3, "judul": "Kolam Renang", "isi": "Buka 07.00-21.00",
              "gambar": null, "tayang_mulai": "2026-12-01", "tayang_selesai": null}],
  "layanan_kamar": [{"id": 3, "nama": "Handuk tambahan", "nama_en": "Extra towels", "ikon": "handuk"}]
}
```

- Nilai kosong selalu `null`. Kanal sudah urut `nomor`, kategori urut tampil, konten urut tampil di dalam kategorinya (kelompokkan per `kategori_id`, urutan daftar dipertahankan).
- `kanal.simpan_akun`: hanya ada (dan bernilai `false`) untuk kanal aplikasi yang tidak menyimpan akun tamu. Bila tidak ada, anggap `true`.
- `kanal.sumber` dan arti `nilai`:

  | `sumber` | `nilai` |
  |---|---|
  | `iptv` | URL stream (`http(s)`, `udp`, `rtp`, `rtsp`, `rtmp`) |
  | `tuner` | Tidak dipakai (bisa string kosong). TV membuka aplikasi siaran bawaannya |
  | `hdmi` | Nomor input HDMI `1`–`4` |
  | `aplikasi` | Nama paket Android (mis. `com.google.android.youtube.tv`) |

- **Latar belakang layar** (`branding`):
  - `latar_jenis` bernilai `gambar` atau `video`. Pada `gambar`, tampilkan `gambar_latar` dan abaikan `latar_video` (selalu `null`).
  - Pada `video`, `latar_video` berisi `{sha1, url}`: **MP4 (H.264), paling besar 25 MB**, selalu `video/mp4`. Putar berulang (loop) **tanpa suara**, dengan lapisan gelap tipis agar teks tetap terbaca.
  - `gambar_latar` **selalu ada** bila `latar_jenis` = `video`. Tampilkan sebagai cadangan selama video belum selesai diunduh dan bila video gagal diunduh atau diputar. Sediakan juga pengaturan di aplikasi untuk mematikan video pada TV yang lemah.
  - Unduh video lewat `/media` seperti gambar. Berkas dikirim utuh (tanpa dukungan `Range`) dan disimpan per `sha1`, jadi hanya diunduh ulang bila video diganti. Periksa `sha1` sebelum memutar.
  - Aplikasi lama yang tidak mengenal `latar_jenis` tetap berjalan: ia hanya memakai `gambar_latar`. Penambahan ini tidak mengubah `skema`.
  - **Slide gambar:** `latar_slide` hanya ada bila `latar_jenis` = `gambar` dan gambarnya lebih dari satu. Isinya daftar `{sha1, url}` berurutan (2–5), dengan gambar pertama sama dengan `gambar_latar`. TV menampilkannya bergantian: tiap gambar 8 detik, berganti memudar 1 detik, sama untuk semua properti. Aplikasi lama cukup memakai `gambar_latar`.
- `layanan_kamar` hanya ada bila properti punya layanan aktif; tanpa itu TV tidak menampilkan tombol Layanan Kamar. Urut tampil. Pakai `nama_en` bila `branding.bahasa` = `en` dan nilainya tidak `null`; selain itu `nama` (≤ 40 karakter). `ikon`: `handuk`, `bersih`, `minum`, `telepon`, `bantal`, `mandi`, `laundry`, `makan`, `kopi`, `perbaikan`, `taksi`, `lainnya`; kunci yang tidak dikenal aplikasi ditampilkan sebagai lonceng.
- **Dua bahasa:** `branding.salam_sambutan_en`, `branding.teks_berjalan_en`, `kategori.nama_en`, `konten.judul_en`, `konten.isi_en` hanya ada bila diisi. Saat bahasa tampilan `en`, pakai versi `_en`; bila tidak ada, pakai teks biasa. Bahasa tampilan = `bahasa_tamu` dari `/detak`, atau `branding.bahasa` bila `null`; tamu boleh menggantinya di TV selama ia menginap.
- `branding.teks_berjalan` (≤ 300 karakter) hanya ada bila diisi. TV menjalankannya di Beranda.
- `konten.tautan` (alamat `http(s)`, ≤ 300 karakter) hanya ada bila diisi. TV menampilkannya sebagai kode QR di halaman detail.
- `branding.alamat` (satu baris) hanya ada bila diisi. Tampil di bawah nama properti.
- `konten.isi` adalah **teks biasa**, bukan HTML.
- `tayang_mulai` / `tayang_selesai` (tanggal, zona waktu properti): **TV yang menyaring** konten di luar masa tayang setiap hari, tanpa perlu versi baru.
- `zona_waktu`: `WIB` (Asia/Jakarta), `WITA` (Asia/Makassar), `WIT` (Asia/Jayapura).
- Bila `skema` lebih besar dari yang dikenal aplikasi, tetap pakai konfigurasi lama dan laporkan agar aplikasi diperbarui.

### GET `/media/<sha1>`

Token wajib. Mengunduh gambar atau video latar yang dirujuk konfigurasi (`url` di objek media).

- Jawaban berupa berkas (`image/png`, `image/jpeg`, `image/webp`, atau `video/mp4` untuk video latar), bukan JSON.
- `sha1` adalah sidik isi berkas. Simpan berkas per `sha1`; **sha1 yang sama = berkas yang sama**, jadi tidak perlu diunduh ulang (`Cache-Control: immutable`). Periksa sha1 berkas yang diterima sebelum dipakai.
- Hanya gambar versi terbit properti TV itu sendiri. Gambar yang diganti owner tetapi belum diterbitkan tidak bisa diambil, dan gambar versi terbit tetap tersedia walaupun aslinya sudah diganti.
- Layanan tidak aktif: 403. Tidak ditemukan: 404 (galat dalam JSON).

## Data tamu di TV

- Satu-satunya data tamu dari server adalah **nama** (di perintah `sambut`).
- Setelah `hapus_tamu`, atau saat TV dilepas, tidak boleh ada jejak tamu yang tersisa.
- Jangan mencatat nama tamu ke log aplikasi.

## Mencoba dari terminal

```bash
curl -s -X POST http://localhost:8069/stayloka/api/tv/daftar -H "X-Odoo-Database: stayloka" \
     -H "Content-Type: application/json" -d '{"device_id":"uji"}'
# masukkan kode_pasangan di Odoo (Pasang TV), lalu:
curl -s -X POST http://localhost:8069/stayloka/api/tv/detak -H "X-Odoo-Database: stayloka" \
     -H "Authorization: Bearer <token>" -H "Content-Type: application/json" -d '{"versi_konten":0}'
curl -s "http://localhost:8069/stayloka/api/tv/konfigurasi?versi=0" -H "X-Odoo-Database: stayloka" \
     -H "Authorization: Bearer <token>"
```
