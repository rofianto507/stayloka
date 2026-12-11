"""Aturan bisnis API TV (/stayloka/api/tv/*), dipanggil controller.

- TV tidak login Odoo. Rute berjalan sebagai pengguna publik; semua akses data di sini memakai sudo,
  jadi setiap metode memeriksa token sendiri dan hanya mengembalikan data milik TV itu.
- Token dikirim TV lewat header Authorization: Bearer <token>. Yang disimpan hanya hash-nya.
- Database dipilih TV lewat header X-Odoo-Database (server berisi beberapa database).
"""
import re
import secrets
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, MissingError, UserError

from .perintah import HASIL_MAKS, STATUS_TERBUKA
from .tv import KODE_BERLAKU, hash_token

# Pendaftaran baru per alamat IP dalam jendela waktu (satu hotel bisa memasang banyak TV sekaligus)
BATAS_DAFTAR_IP = 30
JENDELA_DAFTAR = timedelta(minutes=15)
PANJANG_ISIAN = {'device_id': 128, 'model': 64, 'versi_app': 32}
AWALAN = '/stayloka/api/tv'
POLA_SHA1 = re.compile(r'[0-9a-f]{40}')
LAYANAN = {'aktif': 'aktif', 'tenggang': 'aktif', 'ditangguhkan': 'ditangguhkan', 'berhenti': 'berhenti',
           'draf': 'ditangguhkan'}


class TokenTidakSah(Exception):
    """Token kosong, salah, atau milik TV yang sudah dihapus. Controller menjawab 401."""


class TerlaluSering(UserError):
    """Batas permintaan terlampaui. Controller menjawab 429."""


def bentuk_media(data):
    """Rujukan gambar internal (model/id/field) diganti alamat unduhan untuk TV."""
    if isinstance(data, dict):
        if 'rujukan' in data and 'sha1' in data:
            return {'sha1': data['sha1'], 'url': '%s/media/%s' % (AWALAN, data['sha1'])}
        return {kunci: bentuk_media(nilai) for kunci, nilai in data.items()}
    if isinstance(data, list):
        return [bentuk_media(nilai) for nilai in data]
    return data


def waktu(nilai):
    return nilai.strftime('%Y-%m-%dT%H:%M:%SZ') if nilai else None


def teks(nilai, nama):
    if nilai is None:
        return False
    if not isinstance(nilai, str):
        raise UserError('Isian %s harus berupa teks.' % nama)
    nilai = nilai.strip()
    if len(nilai) > PANJANG_ISIAN[nama]:
        raise UserError('Isian %s terlalu panjang.' % nama)
    return nilai or False


class Api(models.AbstractModel):
    _name = 'stayloka.api'
    _description = 'API TV Stayloka'

    @api.model
    def _tv(self, token):
        tv = self.env['stayloka.tv']._dari_token(token)
        if not tv:
            raise TokenTidakSah()
        return tv

    @api.model
    def daftar(self, isian, ip):
        """TV baru (atau TV yang dilepas) meminta token dan kode pasangan."""
        isian = isian if isinstance(isian, dict) else {}
        Tv = self.env['stayloka.tv'].sudo()
        sekarang = fields.Datetime.now()
        if ip and Tv.search_count([('ip_daftar', '=', ip),
                                   ('create_date', '>=', sekarang - JENDELA_DAFTAR)]) >= BATAS_DAFTAR_IP:
            raise TerlaluSering('Terlalu banyak pendaftaran TV dari jaringan ini. Coba lagi beberapa menit lagi.')
        token = secrets.token_urlsafe(32)
        tv = Tv.create({
            'token_hash': hash_token(token),
            'kode_pasangan': Tv._kode_baru(),
            'kode_berlaku': sekarang + KODE_BERLAKU,
            'device_id': teks(isian.get('device_id'), 'device_id'),
            'model_perangkat': teks(isian.get('model'), 'model'),
            'versi_app': teks(isian.get('versi_app'), 'versi_app'),
            'ip_daftar': ip or False,
            'ip_terakhir': ip or False,
            'terakhir_terlihat': sekarang,
        })
        # Token hanya dikirim sekali, di jawaban ini. Server tidak bisa menampilkannya lagi.
        return {'token': token, 'kode_pasangan': tv.kode_pasangan, 'kode_berlaku': waktu(tv.kode_berlaku)}

    @api.model
    def status(self, token, ip, versi_app=None):
        """Keadaan TV. Dipanggil berkala; sekaligus mencatat TV terlihat (online)."""
        tv = self._tv(token)
        if tv.status_pasang == 'dilepas':
            # Token lama tidak berlaku lagi untuk tayang; TV harus mendaftar ulang
            return {'status_pasang': 'dilepas'}
        nilai = {'terakhir_terlihat': fields.Datetime.now(), 'ip_terakhir': ip or False}
        versi = teks(versi_app, 'versi_app')
        if versi:
            nilai['versi_app'] = versi
        tv.write(nilai)
        if tv.status_pasang == 'menunggu':
            tv._perbarui_kode()
            return {'status_pasang': 'menunggu', 'kode_pasangan': tv.kode_pasangan,
                    'kode_berlaku': waktu(tv.kode_berlaku)}
        return self._data_terpasang(tv)

    @api.model
    def _data_terpasang(self, tv):
        properti = tv.properti_id
        return {
            'status_pasang': 'terpasang',
            'properti': {'kode': properti.kode, 'nama': properti.name},
            'kamar': {'nomor': tv.kamar_id.nomor},
            'layanan': LAYANAN[properti.status],
            'versi_terbit': properti._publikasi_terakhir().versi or 0,
            # Langsung dari draf branding: ganti PIN tidak perlu terbit ulang
            'pin_setelan': properti.sudo().branding_ids[:1].pin_tv or None,
        }

    @api.model
    def detak(self, token, ip, isian):
        """Sinyal berkala TV (mis. tiap 60 detik). Sama dengan status, ditambah perintah yang belum selesai."""
        isian = isian if isinstance(isian, dict) else {}
        hasil = self.status(token, ip, isian.get('versi_app'))
        if hasil['status_pasang'] != 'terpasang':
            return hasil
        tv = self._tv(token)
        versi_konten = isian.get('versi_konten')
        if versi_konten is not None:
            if isinstance(versi_konten, bool) or not isinstance(versi_konten, int) or versi_konten < 0:
                raise UserError('Isian versi_konten harus bilangan bulat 0 atau lebih.')
            if versi_konten != tv.versi_terpasang:
                tv.versi_terpasang = versi_konten
        # Pesan yang sudah basi dibatalkan dulu, jadi tidak pernah sampai ke TV
        self.env['stayloka.tv.perintah']._batalkan_kedaluwarsa(tv)
        # Perintah tetap dikirim saat layanan ditangguhkan: hapus data tamu tidak boleh tertahan
        perintah = self.env['stayloka.tv.perintah'].sudo().search(
            [('tv_id', '=', tv.id), ('status', 'in', STATUS_TERBUKA)], order='id')
        perintah.filtered(lambda p: p.status == 'antre').write(
            {'status': 'terkirim', 'waktu_kirim': fields.Datetime.now()})
        # permintaan: null bila kamar kosong, jadi TV tahu tombol Layanan Kamar tidak bisa dipakai
        # bahasa_tamu: null bila kamar kosong; TV memakai bahasa bawaan properti
        # cuaca: null bila kode wilayah belum diisi atau datanya kedaluwarsa
        return dict(hasil, perintah=perintah._data_api(),
                    bahasa_tamu=tv.kamar_id.sudo().inap_aktif_id.bahasa_tamu or None,
                    permintaan=self.env['stayloka.permintaan']._data_tv(tv),
                    cuaca=tv.properti_id.sudo().branding_ids[:1]._cuaca_tv())

    @api.model
    def minta_layanan(self, token, isian):
        """Tamu meminta layanan dari TV. Meminta ulang yang belum selesai mengembalikan permintaan itu."""
        tv = self._tv_terpasang(token)
        if LAYANAN[tv.properti_id.status] != 'aktif':
            raise AccessError('Layanan tidak aktif.')
        isian = isian if isinstance(isian, dict) else {}
        layanan_id = isian.get('layanan_id')
        if isinstance(layanan_id, bool) or not isinstance(layanan_id, int) or layanan_id <= 0:
            raise UserError('Isian layanan_id harus bilangan bulat.')
        return self.env['stayloka.permintaan']._dari_tv(tv, layanan_id)._data_api()[0]

    @api.model
    def _tv_terpasang(self, token):
        tv = self._tv(token)
        if tv.status_pasang != 'terpasang':
            raise AccessError('TV belum terpasang.')
        return tv

    @api.model
    def konfigurasi(self, token, versi=None):
        """Konfigurasi versi terbit terakhir. Bila TV sudah memegang versi itu, cukup {"berubah": false}.

        Layanan ditangguhkan/berhenti: tanpa konfigurasi; TV menampilkan layar penangguhan."""
        tv = self._tv_terpasang(token)
        if versi in (None, ''):
            versi_tv = None
        else:
            try:
                versi_tv = int(versi)
            except (TypeError, ValueError):
                raise UserError('Parameter versi harus angka.') from None
        properti = tv.properti_id
        dasar = {
            'layanan': LAYANAN[properti.status],
            'properti': {'kode': properti.kode, 'nama': properti.name},
            'kamar': {'nomor': tv.kamar_id.nomor},
        }
        if dasar['layanan'] != 'aktif':
            return dict(dasar, versi=None, berubah=False, konfigurasi=None)
        pub = properti._publikasi_terakhir()
        terbaru = pub.versi or 0
        # Belum pernah terbit: tidak ada yang bisa dikirim, TV menampilkan layar bawaan
        berubah = bool(pub) and versi_tv != terbaru
        return dict(dasar, versi=terbaru, berubah=berubah,
                    konfigurasi=bentuk_media(pub.data) if berubah else None)

    @api.model
    def media(self, token, sha1):
        """Berkas gambar milik versi terbit properti TV ini: (isi, mimetype)."""
        tv = self._tv_terpasang(token)
        properti = tv.properti_id
        if LAYANAN[properti.status] != 'aktif':
            raise AccessError('Layanan tidak aktif.')
        if not isinstance(sha1, str) or not POLA_SHA1.fullmatch(sha1):
            raise MissingError('Gambar tidak ditemukan.')
        lampiran = self.env['ir.attachment'].sudo().search([
            ('res_model', '=', 'stayloka.publikasi'), ('res_id', 'in', properti.sudo().publikasi_ids.ids),
            ('checksum', '=', sha1)], limit=1)
        if not lampiran:
            raise MissingError('Gambar tidak ditemukan.')
        isi = lampiran.raw
        if isi[4:8] == b'ftyp':  # video latar (hanya MP4 yang diterima saat unggah)
            return isi, 'video/mp4'
        return isi, lampiran.mimetype or 'application/octet-stream'

    @api.model
    def lapor_perintah(self, token, perintah_id, isian):
        """Hasil perintah dari TV. Laporan ulang atas perintah yang sudah ditutup diabaikan."""
        tv = self._tv(token)
        isian = isian if isinstance(isian, dict) else {}
        berhasil = isian.get('berhasil')
        if not isinstance(berhasil, bool):
            raise UserError('Isian berhasil harus true atau false.')
        pesan = isian.get('pesan')
        if pesan is not None and not isinstance(pesan, str):
            raise UserError('Isian pesan harus berupa teks.')
        perintah = self.env['stayloka.tv.perintah'].sudo().search(
            [('id', '=', perintah_id), ('tv_id', '=', tv.id)])
        if not perintah or tv.status_pasang != 'terpasang':
            raise MissingError('Perintah tidak ditemukan.')
        if perintah.status in STATUS_TERBUKA:
            perintah.write({'status': 'selesai' if berhasil else 'gagal',
                            'waktu_selesai': fields.Datetime.now(),
                            'hasil': (pesan or '').strip()[:HASIL_MAKS] or False})
            if perintah.inap_id:
                perintah.inap_id._terima_laporan(perintah, berhasil)
        return {'id': perintah.id, 'status': perintah.status}
