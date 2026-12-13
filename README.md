![Stayloka: CMS TV kamar untuk hotel, villa, dan penginapan](docs/banner.png)

# Stayloka

CMS TV kamar untuk hotel, villa, dan penginapan, sebagai modul **Odoo 19**.

> Sambut tamu di setiap layar. · *Every stay, warmly welcomed.*

Pengelola Stayloka mengaktifkan properti mitra (paket, kuota TV, masa aktif). Mitra mengelola kamar, konten, kanal,
dan TV-nya sendiri dari satu panel. Staf front desk mencatat check-in dan check-out. TV kamar menjalankan aplikasi
Android TV yang mengikuti konten yang diterbitkan.

- Aplikasi TV (Flutter, Android TV): https://github.com/rofianto507/staylokaTv
- Dikembangkan oleh **Cv Sel Studio**. Lisensi **LGPL-3**.

## Yang bisa dilakukan

| Bagian | Keterangan |
|---|---|
| Multi-properti | Satu properti = satu penyewa. Data tiap properti terpisah lewat record rule; akun terikat ke satu properti. |
| Langganan | Paket, kuota TV, masa aktif, riwayat periode, perpanjangan, masa tenggang, penangguhan otomatis, dan pengingat jatuh tempo (H-30, H-7). Penagihan manual. |
| Uji coba | Wizard **Buat Uji Coba** membuat properti uji coba gratis untuk calon mitra dalam satu langkah. |
| Branding | Logo, warna, latar (gambar, video, atau slide), salam sambutan, bahasa, zona waktu, Wi-Fi, PIN setelan TV, teks berjalan. |
| Konten | Kanal TV (IPTV, tuner, HDMI, aplikasi), kategori dan konten informasi (foto, teks, tautan QR). |
| Terbit ke TV | Tombol **Terbitkan ke TV** membuat snapshot berversi. TV hanya mengikuti versi yang diterbitkan, gambarnya disalin supaya beku. |
| Perangkat TV | TV menampilkan kode pasangan; owner memasukkannya di CMS dan memilih kamar. Kuota TV, status online, lepas dan ganti TV, muat ulang jarak jauh. |
| Front desk | Status Kamar (kosong, terisi, perlu dicek), check-in dengan nama tamu, check-out, riwayat tamu. Data tamu di TV dihapus saat check-out. |
| Pesan resepsionis | Pesan pribadi ke satu kamar atau pengumuman ke semua TV, dengan batas 300 karakter dan masa berlaku 12 jam. |
| Layanan kamar | Tamu meminta layanan dari remote (handuk, air minum, dan lainnya); staf menandai Diproses lalu Selesai, dengan notifikasi berbunyi. |
| Dua bahasa | Indonesia dan Inggris untuk tamu; konten dan layanan punya padanan bahasa Inggris. |
| Cuaca | Prakiraan BMKG per kode wilayah ditampilkan di TV. |
| Dasbor | Dasbor pengelola, owner, dan staf dengan kartu, grafik, filter tanggal, dan filter mitra. |
| Halaman depan | Landing page di `/` (untuk pengunjung yang belum login), `/privasi`, dan `/ketentuan`. |
| Data demo | 3 paket, 7 properti dengan semua status, kamar, akun, kanal, konten, TV, dan tamu. |

## Tampilan CMS

Data di bawah adalah data demo (nama properti, tamu, dan isi teks hanyalah contoh rekaan).

**Dasbor pengelola** (semua mitra) dan **dasbor owner** (satu properti):

![Dasbor pengelola](docs/screenshots/cms-dasbor-pengelola.png)

![Dasbor owner](docs/screenshots/cms-dasbor-owner.png)

**Status Kamar** untuk front desk (check-in, check-out, kirim pesan, perlu dicek):

![Status Kamar](docs/screenshots/cms-status-kamar.png)

**Konten** dan **Kanal TV** yang diterbitkan ke TV kamar:

![Konten](docs/screenshots/cms-konten.jpg)

![Kanal TV](docs/screenshots/cms-kanal.png)

Hasilnya di TV kamar dapat dilihat di repo aplikasi: https://github.com/rofianto507/staylokaTv

Foto pada tangkapan layar Konten berlisensi bebas (CC0 atau CC BY 2.0); pencipta dan sumbernya ada di [docs/screenshots/SUMBER.md](docs/screenshots/SUMBER.md).

## Peran

Setiap akun punya tepat satu peran.

| Peran | Cakupan |
|---|---|
| **Pengelola Stayloka** | Semua properti dan paket; membuat properti, mengaktifkan, memberhentikan, dan membuat akun mitra. Pada data tamu dan perintah TV hanya membaca. |
| **Owner / Admin Properti** | Branding, kamar, kanal, konten, terbit ke TV, pasang dan lepas TV, check-in dan check-out, dan akun staf, hanya untuk propertinya. Tidak bisa mengubah paket, kuota, atau masa aktif. |
| **Staf Front Desk** | Check-in, check-out, pesan, dan layanan kamar propertinya; hanya membaca kamar dan TV. |

Properti yang ditangguhkan atau berhenti tidak bisa menerbitkan atau memasang TV; TV menampilkan layar layanan
ditangguhkan.

## Memasang

Kebutuhan: Odoo 19, dependensi `base`, `web`, dan `mail`. Tidak ada pustaka Python tambahan.

1. Salin atau `git clone` repo ini ke folder addons sebagai `stayloka`.
2. Perbarui daftar aplikasi, lalu pasang **Stayloka** (atau `-i stayloka`).
3. **Restart layanan Odoo.** Perubahan Python tidak terbaca tanpa restart.
4. Login sebagai pengelola (akun administrator Odoo mendapat peran ini), buat paket, lalu buat properti.
   Untuk mencoba cepat, pasang dengan data demo atau pakai wizard **Buat Uji Coba**.

Beberapa catatan:
- Server multi-database: pilih database dari domain (`dbfilter = ^%d$`). TV tidak mengirim nama database.
  Hanya untuk server lokal tanpa aturan itu, TV memakai header `X-Odoo-Database`.
- Landing page di `/` hanya tampil bila database sudah terpilih dan pengunjung belum login. Di lokal dengan banyak
  database, buka `http://localhost:8069/?db=<nama_database>`.
- Tidak ada server email keluar yang dikonfigurasi oleh modul ini.

## API untuk TV

Awalan `/stayloka/api/tv/`, JSON, autentikasi `Authorization: Bearer <token>` (token perangkat, hanya hash-nya
yang disimpan di server).

| Rute | Kegunaan |
|---|---|
| `POST /daftar` | TV baru mendaftar dan menerima token serta kode pasangan |
| `GET /status` | Status pemasangan dan layanan |
| `POST /detak` | Detak tiap 60 detik: status, cuaca, bahasa tamu, perintah, dan permintaan layanan |
| `POST /permintaan` | Permintaan layanan kamar dari tamu |
| `POST /perintah/<id>/selesai` | Laporan hasil perintah |
| `GET /konfigurasi?versi=N` | Snapshot versi terbit terakhir |
| `GET /media/<sha1>` | Gambar dan video versi terbit |

Kontrak lengkap dan contoh `curl`: [docs/API_TV.md](docs/API_TV.md).
Rancangan layar TV: [docs/RANCANGAN_TV.html](docs/RANCANGAN_TV.html).

## Menguji

Dari folder `server` Odoo (Git Bash), database `stayloka`:

```bash
MSYS_NO_PATHCONV=1 ../python/python.exe odoo-bin -c odoo.conf -d stayloka -u stayloka --test-enable --test-tags /stayloka --stop-after-init --http-port=8099 --max-cron-threads=0 --logfile=""
```

Tes ada di `tests/` (fondasi, langganan, CMS, TV, front desk, API, dasbor, pesan, layanan, bahasa, cuaca, uji coba,
halaman depan, dan lainnya). Log `bad query ... _unik` wajar: beberapa tes sengaja mencoba data ganda.

## Struktur

```
__manifest__.py
controllers/   tv.py (API TV), depan.py (landing, privasi, ketentuan)
models/        paket, properti, langganan, perpanjang, uji_coba, branding, kamar, kanal, konten, publikasi,
               tv, pasang_tv, inap, perintah, pesan, layanan, cuaca, api, dasbor, demo, res_users, res_groups
security/      grup, hak akses (ACL), record rule
views/         tampilan dan menu
data/, demo/   data awal, cron, dan data demo
static/        dasbor (OWL), SCSS, landing page (static/landing), ikon
docs/          API_TV.md, RANCANGAN_TV.html
tests/         tes per tahap dan fitur
```

## Brand

Logo "Jendela Nusantara"; warna Malam `#17224D`, Sambut `#FF6B4A`, Bata `#B93A1F`, Pelita `#FFC857`, Kabut `#F4F5FA`,
Batu `#4A5272`; huruf Plus Jakarta Sans (lisensi OFL, di `static/landing/fonts/`).

## Privasi dan keamanan

- Data tamu hanya **nama**, dipakai untuk sambutan, dan dihapus dari TV saat check-out.
- Token perangkat tidak disimpan polos (hash sha256); kode pasangan pendek, kedaluwarsa, dan dibatasi lajunya.
- Unggahan gambar dan video divalidasi isi berkasnya (bukan hanya ekstensi).
- Repositori ini publik: jangan memasukkan kata sandi, token, atau data pribadi ke dalamnya.
- Kebijakan privasi dan syarat layanan (draf) ada di `/privasi` dan `/ketentuan`.

## Kontak

Cv Sel Studio, https://selstudio.id
