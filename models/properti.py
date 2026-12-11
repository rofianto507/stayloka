"""Properti mitra (hotel, villa, dan sejenisnya). Satu properti = satu penyewa (tenant).

- Dibuat dan diaktifkan oleh Pengelola Stayloka. Owner dan staf hanya membaca properti miliknya.
- Status hanya bisa diubah lewat metode (tombol atau cron), tidak lewat write langsung.
- Siklus: Draf -> Aktif -> (lewat tanggal berakhir) Masa Tenggang -> (lewat N hari) Ditangguhkan.
  Perpanjang mengembalikan ke Aktif. Berhenti adalah status akhir.
- Ditangguhkan: owner tetap bisa login dan membaca; TV menampilkan layar penangguhan (tahap D/F).
"""
import re
from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from .layanan import LAYANAN_BAWAAN
from .publikasi import SKEMA

JENIS = [
    ('hotel', 'Hotel'),
    ('villa', 'Villa'),
    ('guesthouse', 'Guest House / Homestay'),
    ('apartemen', 'Apartemen'),
    ('lainnya', 'Lainnya'),
]
STATUS = [
    ('draf', 'Draf'),
    ('aktif', 'Aktif'),
    ('tenggang', 'Masa Tenggang'),
    ('ditangguhkan', 'Ditangguhkan'),
    ('berhenti', 'Berhenti'),
]
# Kode dipakai di URL dan log perangkat, jadi dibatasi huruf besar, angka, dan tanda hubung
POLA_KODE = re.compile(r'[A-Z0-9][A-Z0-9-]{2,19}')
KONTEKS_STATUS = 'stayloka_ubah_status'

# Status yang mengikuti tanggal berakhir (diatur cron dan perpanjangan)
STATUS_BERLANGGANAN = ('aktif', 'tenggang', 'ditangguhkan')
PARAM_TENGGANG = 'stayloka.hari_tenggang'
TENGGANG_BAWAAN = 7
# Pengingat jatuh tempo ke pengelola, dari yang paling mendesak
PENGINGAT = [('h7', 7), ('h30', 30)]
AKTIVITAS_TAGIH = 'stayloka.mail_act_tagih'
TZ_BAWAAN = 'Asia/Jakarta'
# Terbit ke TV diizinkan saat Aktif dan Masa Tenggang (keputusan pemilik, tahap C)
STATUS_BOLEH_TERBIT = ('aktif', 'tenggang')
PESAN_TIDAK_TERBIT = {
    'draf': 'Properti belum aktif. Konfigurasi bisa diterbitkan setelah Stayloka mengaktifkan layanan.',
    'ditangguhkan': 'Layanan properti ini sedang ditangguhkan, jadi perubahan belum bisa diterbitkan ke TV. '
                    'Hubungi Stayloka untuk memperpanjang langganan.',
    'berhenti': 'Properti ini sudah berhenti berlangganan, jadi tidak bisa menerbitkan ke TV.',
}


class Properti(models.Model):
    _name = 'stayloka.properti'
    _description = 'Properti Mitra'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'name'
    _rec_names_search = ['name', 'kode']

    name = fields.Char('Nama Properti', required=True, tracking=True)
    kode = fields.Char('Kode', required=True, copy=False, index=True, tracking=True,
                       help='Huruf besar, angka, dan tanda hubung; 3 sampai 20 karakter. Contoh: HTL-MALIOBORO')
    jenis = fields.Selection(JENIS, string='Jenis', required=True, default='hotel')
    alamat = fields.Text('Alamat')
    kota = fields.Char('Kota')
    kontak_nama = fields.Char('Nama Kontak')
    telepon = fields.Char('Telepon')
    email = fields.Char('Email')

    # ── Langganan (diisi Pengelola Stayloka) ──────────────────────────────
    paket_id = fields.Many2one('stayloka.paket', string='Paket', tracking=True, ondelete='restrict')
    kuota_tv = fields.Integer('Kuota TV', tracking=True)
    tanggal_mulai = fields.Date('Mulai Aktif', tracking=True, default=fields.Date.context_today)
    tanggal_berakhir = fields.Date('Berakhir', tracking=True, copy=False)
    uji_coba = fields.Boolean('Uji Coba', related='paket_id.uji_coba',
                              help='Properti dengan paket uji coba. Berubah sendiri saat diperpanjang ke paket berbayar.')
    sisa_hari = fields.Integer('Sisa Hari', compute='_compute_sisa_hari')
    batas_tenggang = fields.Date('Batas Masa Tenggang', compute='_compute_batas_tenggang',
                                 help='Lewat tanggal ini properti otomatis ditangguhkan.')
    status = fields.Selection(STATUS, string='Status', required=True, default='draf', readonly=True,
                              copy=False, tracking=True, index=True)
    langganan_ids = fields.One2many('stayloka.langganan', 'properti_id', string='Riwayat Langganan')
    # Tahap pengingat jatuh tempo yang sudah dibuat untuk tanggal berakhir saat ini
    pengingat = fields.Selection([('h30', 'H-30'), ('h7', 'H-7')], string='Pengingat Terakhir',
                                 readonly=True, copy=False)

    # ── Hasil survei sebelum pemasangan ───────────────────────────────────
    survei_jumlah_tv = fields.Integer('Jumlah TV (survei)')
    survei_tv = fields.Text('Merek dan Tipe TV')
    survei_jaringan = fields.Text('Jaringan')
    survei_siaran = fields.Text('Sumber Siaran')
    catatan = fields.Text('Catatan')

    akun_ids = fields.One2many('res.users', 'stayloka_properti_id', string='Akun Mitra',
                               context={'active_test': False})
    branding_ids = fields.One2many('stayloka.branding', 'properti_id', string='Branding')
    kamar_ids = fields.One2many('stayloka.kamar', 'properti_id', string='Kamar')
    jumlah_kamar = fields.Integer('Jumlah Kamar', compute='_compute_jumlah_kamar')
    publikasi_ids = fields.One2many('stayloka.publikasi', 'properti_id', string='Riwayat Terbit')
    versi_terbit = fields.Integer('Versi Terbit', compute='_compute_terbit')
    perlu_terbit = fields.Boolean('Ada Perubahan Belum Terbit', compute='_compute_terbit')
    jumlah_akun = fields.Integer('Jumlah Akun', compute='_compute_jumlah_akun')
    tv_ids = fields.One2many('stayloka.tv', 'properti_id', string='TV')
    jumlah_tv = fields.Integer('TV Terpasang', compute='_compute_jumlah_tv')
    active = fields.Boolean('Aktif', default=True, tracking=True)

    _kode_unik = models.Constraint('unique(kode)', 'Kode properti sudah dipakai.')
    _kuota_tidak_negatif = models.Constraint('CHECK(kuota_tv >= 0)', 'Kuota TV tidak boleh negatif.')

    # ── Compute dan onchange ──────────────────────────────────────────────
    @api.depends('tanggal_berakhir')
    def _compute_sisa_hari(self):
        hari_ini = fields.Date.context_today(self)
        for rec in self:
            rec.sisa_hari = (rec.tanggal_berakhir - hari_ini).days if rec.tanggal_berakhir else 0

    @api.depends('tanggal_berakhir')
    def _compute_batas_tenggang(self):
        tenggang = self._hari_tenggang()
        for rec in self:
            rec.batas_tenggang = rec.tanggal_berakhir + timedelta(days=tenggang) if rec.tanggal_berakhir else False

    @api.depends('akun_ids')
    def _compute_jumlah_akun(self):
        for rec in self:
            rec.jumlah_akun = len(rec.akun_ids)

    def _compute_terbit(self):
        # Tanpa depends: snapshot dibandingkan ulang setiap kali dibaca (hanya dipakai di form)
        for rec in self:
            terakhir = rec._publikasi_terakhir()
            rec.versi_terbit = terakhir.versi
            rec.perlu_terbit = (rec.status in STATUS_BOLEH_TERBIT
                                and (not terakhir or terakhir.data != rec._snapshot()))

    @api.depends('kamar_ids')
    def _compute_jumlah_kamar(self):
        # sudo: dihitung juga untuk peran yang tidak membaca kamar
        for rec in self:
            rec.jumlah_kamar = len(rec.sudo().kamar_ids)

    @api.depends('tv_ids.status_pasang')
    def _compute_jumlah_tv(self):
        for rec in self:
            rec.jumlah_tv = rec._hitung_tv_terpasang() if rec.id else 0

    def _hitung_tv_terpasang(self):
        # Query langsung (sudo): dipakai untuk cek kuota, jadi tidak boleh bergantung cache atau hak baca
        self.ensure_one()
        return self.env['stayloka.tv'].sudo().search_count(
            [('properti_id', '=', self.id), ('status_pasang', '=', 'terpasang')])

    @api.onchange('paket_id', 'tanggal_mulai')
    def _onchange_paket(self):
        if not self.paket_id:
            return
        if not self.kuota_tv:
            self.kuota_tv = self.paket_id.kuota_tv
        if self.tanggal_mulai and not self.tanggal_berakhir:
            self.tanggal_berakhir = self.tanggal_mulai + relativedelta(months=self.paket_id.durasi_bulan, days=-1)

    # ── Validasi ──────────────────────────────────────────────────────────
    @api.constrains('kode')
    def _check_kode(self):
        for rec in self:
            if not POLA_KODE.fullmatch(rec.kode or ''):
                raise ValidationError('Kode "%s" harus 3-20 karakter: huruf besar, angka, atau tanda hubung.'
                                      % (rec.kode or ''))

    @api.constrains('tanggal_mulai', 'tanggal_berakhir')
    def _check_tanggal(self):
        for rec in self:
            if rec.tanggal_mulai and rec.tanggal_berakhir and rec.tanggal_berakhir < rec.tanggal_mulai:
                raise ValidationError('Tanggal berakhir tidak boleh sebelum tanggal mulai.')

    @api.model
    def _rapikan(self, vals):
        if isinstance(vals.get('kode'), str):
            vals['kode'] = re.sub(r'\s+', '-', vals['kode'].strip()).upper()
        for kunci in ('name', 'kota', 'kontak_nama', 'telepon', 'email'):
            if isinstance(vals.get(kunci), str):
                vals[kunci] = vals[kunci].strip()
        return vals

    def _tolak_ubah_status(self, vals):
        if 'status' in vals and not self.env.context.get(KONTEKS_STATUS):
            raise UserError('Status properti hanya bisa diubah lewat tombol.')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('status', 'draf') != 'draf':
                self._tolak_ubah_status(vals)
        records = super().create([self._rapikan(dict(vals)) for vals in vals_list])
        records._pastikan_branding()
        records._pastikan_layanan()
        return records

    def write(self, vals):
        self._tolak_ubah_status(vals)
        vals = self._rapikan(dict(vals))
        if 'tanggal_berakhir' in vals:
            # Tanggal berakhir baru = jadwal pengingat baru
            vals.setdefault('pengingat', False)
        return super().write(vals)

    # ── Status ────────────────────────────────────────────────────────────
    def _ubah_status(self, status):
        # Hak tulis diperiksa dengan akun pemanggil; hanya Pengelola Stayloka yang punya
        self.check_access('write')
        self.with_context(**{KONTEKS_STATUS: True}).write({'status': status})

    def action_aktifkan(self):
        for rec in self:
            if rec.status != 'draf':
                raise UserError('%s: hanya properti berstatus Draf yang bisa diaktifkan.' % rec.name)
            kurang = [label for label, ada in (
                ('paket', rec.paket_id), ('kuota TV', rec.kuota_tv > 0),
                ('tanggal mulai', rec.tanggal_mulai), ('tanggal berakhir', rec.tanggal_berakhir)) if not ada]
            if kurang:
                raise UserError('%s belum bisa diaktifkan. Lengkapi: %s.' % (rec.name, ', '.join(kurang)))
        self._ubah_status('aktif')
        # Periode pertama dicatat sebagai tagihan, dengan nominal bawaan dari paket.
        # Uji coba gratis, jadi tidak ada tagihan; periode berbayar dimulai saat diperpanjang.
        self.env['stayloka.langganan'].create([{
            'properti_id': rec.id,
            'paket_id': rec.paket_id.id,
            'kuota_tv': rec.kuota_tv,
            'tanggal_mulai': rec.tanggal_mulai,
            'tanggal_berakhir': rec.tanggal_berakhir,
            'currency_id': rec.paket_id.currency_id.id,
            'nominal': rec.paket_id.harga,
        } for rec in self if not rec.uji_coba])
        # Tanggal berakhir yang sudah lewat langsung mengikuti siklus
        self._sesuaikan_status()

    def action_perpanjang(self):
        self.ensure_one()
        self.check_access('write')
        if self.status not in STATUS_BERLANGGANAN:
            raise UserError('Hanya properti Aktif, Masa Tenggang, atau Ditangguhkan yang bisa diperpanjang.')
        return {
            'type': 'ir.actions.act_window',
            'name': 'Perpanjang Langganan',
            'res_model': 'stayloka.perpanjang',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_properti_id': self.id},
        }

    # ── Siklus langganan ──────────────────────────────────────────────────
    @api.model
    def _hari_tenggang(self):
        nilai = self.env['ir.config_parameter'].sudo().get_param(PARAM_TENGGANG, TENGGANG_BAWAAN)
        try:
            return max(int(nilai), 0)
        except (TypeError, ValueError):
            return TENGGANG_BAWAAN

    def _status_seharusnya(self, hari_ini, tenggang):
        self.ensure_one()
        if self.tanggal_berakhir >= hari_ini:
            return 'aktif'
        if hari_ini <= self.tanggal_berakhir + timedelta(days=tenggang):
            return 'tenggang'
        return 'ditangguhkan'

    def _sesuaikan_status(self):
        """Samakan status dengan tanggal berakhir. Draf dan Berhenti tidak disentuh."""
        hari_ini = fields.Date.context_today(self)
        tenggang = self._hari_tenggang()
        for rec in self:
            if rec.status not in STATUS_BERLANGGANAN or not rec.tanggal_berakhir:
                continue
            baru = rec._status_seharusnya(hari_ini, tenggang)
            if baru != rec.status:
                rec._ubah_status(baru)

    @api.model
    def _penerima_pengingat(self):
        grup = self.env.ref('stayloka.group_pengelola')
        return grup.sudo().all_user_ids.filtered(lambda u: u.active and not u.share)

    def _kirim_pengingat(self):
        """Aktivitas "Tagih perpanjangan" untuk pengelola pada H-30 dan H-7, sekali per tahap."""
        hari_ini = fields.Date.context_today(self)
        penerima = self._penerima_pengingat()
        if not penerima:
            return
        for rec in self:
            if rec.status != 'aktif' or not rec.tanggal_berakhir:
                continue
            sisa = (rec.tanggal_berakhir - hari_ini).days
            tahap = next((kode for kode, hari in PENGINGAT if sisa <= hari), False)
            # h7 sudah mencakup h30; tahap yang sama tidak diulang
            if not tahap or rec.pengingat == tahap or rec.pengingat == 'h7':
                continue
            # Uji coba hanya singkat: pengingat H-30 akan berbunyi sejak hari pertama, jadi hanya H-7
            if rec.uji_coba and tahap != 'h7':
                continue
            akhir = rec.tanggal_berakhir.strftime('%d-%m-%Y')
            if rec.uji_coba:
                summary = 'Tindak lanjut uji coba %s (%d hari lagi)' % (rec.name, sisa)
                note = 'Uji coba %s berakhir %s. Hubungi calon mitra; bila setuju, catat lewat tombol Perpanjang.' % (
                    rec.name, akhir)
            else:
                summary = 'Tagih perpanjangan %s (%d hari lagi)' % (rec.name, sisa)
                note = 'Langganan %s berakhir %s. Hubungi mitra, lalu catat lewat tombol Perpanjang.' % (
                    rec.name, akhir)
            for user in penerima:
                rec.activity_schedule(
                    AKTIVITAS_TAGIH, date_deadline=rec.tanggal_berakhir, user_id=user.id,
                    summary=summary, note=note)
            rec.pengingat = tahap

    def _tutup_pengingat(self, catatan):
        self.activity_feedback([AKTIVITAS_TAGIH], feedback=catatan)

    @api.model
    def _cron_siklus_langganan(self):
        # Cron berjalan sebagai __system__ yang zona waktunya bisa kosong (UTC);
        # "hari ini" harus mengikuti zona waktu Indonesia
        if not self.env.context.get('tz'):
            tz = self.env.ref('base.user_admin', raise_if_not_found=False).tz or TZ_BAWAAN
            self = self.with_context(tz=tz)
        properti = self.search([('status', 'in', STATUS_BERLANGGANAN)])
        properti._sesuaikan_status()
        properti._kirim_pengingat()

    def action_berhentikan(self):
        for rec in self:
            if rec.status == 'berhenti':
                raise UserError('%s sudah berhenti berlangganan.' % rec.name)
        self._ubah_status('berhenti')

    def action_buat_akun(self):
        self.ensure_one()
        pengelola = self.env.user.has_group('stayloka.group_pengelola')
        peran = 'group_admin_properti' if pengelola else 'group_staf'
        if not self.env['stayloka.buat.akun']._boleh_membuat(self, peran):
            raise AccessError('Anda tidak berwenang membuat akun untuk properti ini.')
        return {
            'type': 'ir.actions.act_window',
            'name': 'Buat Akun Mitra' if pengelola else 'Buat Akun Staf',
            'res_model': 'stayloka.buat.akun',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_properti_id': self.id, 'default_peran': peran},
        }

    # ── Terbit ke TV ──────────────────────────────────────────────────────
    def _publikasi_terakhir(self):
        # Query eksplisit: urutan cache One2many tidak dijamin mengikuti _order dalam satu transaksi
        self.ensure_one()
        return self.env['stayloka.publikasi'].sudo().search(
            [('properti_id', '=', self.id)], order='versi desc', limit=1)

    def _media(self, record, nama_field):
        """Rujukan gambar untuk snapshot: lokasi + sha1 attachment, atau None bila kosong."""
        if not record:
            return None
        lampiran = self.env['ir.attachment'].sudo().search([
            ('res_model', '=', record._name), ('res_id', '=', record.id), ('res_field', '=', nama_field)], limit=1)
        if not lampiran:
            return None
        return {'rujukan': '%s/%d/%s' % (record._name, record.id, nama_field), 'sha1': lampiran.checksum}

    def _snapshot(self):
        """Konfigurasi TV saat ini (draf) dalam bentuk JSON. Hanya data aktif."""
        self.ensure_one()
        p = self.sudo().with_context(active_test=True)
        env = p.env
        b = p.branding_ids[:1]
        cari = lambda model, *domain: env[model].search([('properti_id', '=', p.id), *domain])
        # Latar video hanya memakai gambar pertama (cadangan)
        slide = [] if b.jenis_latar == 'video' else [
            self._media(g, 'gambar') for g in cari('stayloka.branding.gambar', ('branding_id', '=', b.id))]
        tanggal = lambda d: d.isoformat() if d else None
        layanan = cari('stayloka.layanan')
        # Teks Inggris hanya dikirim bila diisi, supaya snapshot yang sudah terbit tidak dianggap berubah
        inggris = lambda rec, **isian: {kunci: rec[nama].strip() for kunci, nama in isian.items()
                                        if (rec[nama] or '').strip()}
        return {
            'skema': SKEMA,
            'properti': {'kode': p.kode, 'nama': p.name, 'jenis': p.jenis},
            'branding': {
                'warna_utama': b.warna_utama or None,
                'warna_aksen': b.warna_aksen or None,
                'salam_sambutan': b.salam_sambutan or None,
                'bahasa': b.bahasa or None,
                'zona_waktu': b.zona_waktu or None,
                'wifi_nama': b.wifi_nama or None,
                'wifi_sandi': b.wifi_sandi or None,
                'logo': self._media(b, 'logo'),
                'gambar_latar': self._media(b, 'gambar_latar'),
                'latar_jenis': b.jenis_latar or 'gambar',
                'latar_video': self._media(b, 'video_latar') if b.jenis_latar == 'video' else None,
                # Hanya bila diisi, supaya properti tanpa alamat tidak dianggap berubah
                **({'alamat': b.alamat_tv} if b.alamat_tv else {}),
                **({'teks_berjalan': b.teks_berjalan.strip()} if (b.teks_berjalan or '').strip() else {}),
                **inggris(b, salam_sambutan_en='salam_sambutan_en', teks_berjalan_en='teks_berjalan_en'),
                **({'latar_slide': [self._media(b, 'gambar_latar'), *slide]} if slide else {}),
            },
            'kamar': [{'id': k.id, 'nomor': k.nomor, 'lantai': k.lantai or None, 'tipe': k.tipe_id.name or None}
                      for k in cari('stayloka.kamar')],
            # simpan_akun hanya dikirim bila dimatikan: snapshot yang sudah terbit tidak dianggap berubah
            'kanal': [{'id': k.id, 'nomor': k.nomor, 'nama': k.name, 'sumber': k.sumber, 'nilai': k.nilai or '',
                       'logo': self._media(k, 'logo'),
                       **({'simpan_akun': False} if k.sumber == 'aplikasi' and not k.simpan_akun else {})}
                      for k in cari('stayloka.kanal')],
            'kategori': [{'id': k.id, 'nama': k.name, **inggris(k, nama_en='nama_en')}
                         for k in cari('stayloka.konten.kategori')],
            'konten': [{'id': k.id, 'kategori_id': k.kategori_id.id, 'judul': k.judul, 'isi': k.isi or None,
                        'gambar': self._media(k, 'gambar'), 'tayang_mulai': tanggal(k.tayang_mulai),
                        'tayang_selesai': tanggal(k.tayang_selesai),
                        **({'tautan': k.tautan} if k.tautan else {}),
                        **inggris(k, judul_en='judul_en', isi_en='isi_en')}
                       for k in cari('stayloka.konten', ('kategori_id.active', '=', True))],
            # Hanya bila ada: tanpa layanan aktif, TV tidak menampilkan tombol Layanan Kamar
            **({'layanan_kamar': [{'id': l.id, 'nama': l.name, 'nama_en': l.nama_en or None, 'ikon': l.ikon or 'lainnya'}
                                  for l in layanan]}
               if layanan else {}),
        }

    def _cek_pemilik_atau_pengelola(self, pesan):
        """Owner properti ini (bukan properti lain) atau Pengelola Stayloka; selain itu AccessError."""
        self.ensure_one()
        user = self.env.user
        if self.env.su:
            raise AccessError('Tindakan ini dilakukan lewat akun pengguna, bukan sudo.')
        pemilik = user.has_group('stayloka.group_admin_properti') and user.stayloka_properti_id == self
        if not (pemilik or user.has_group('stayloka.group_pengelola')):
            raise AccessError(pesan)

    def _cek_kelola_tv(self):
        self._cek_pemilik_atau_pengelola('Anda tidak berwenang memasang atau melepas TV properti ini.')

    def action_terbitkan(self):
        self.ensure_one()
        user = self.env.user
        self._cek_pemilik_atau_pengelola('Anda tidak berwenang menerbitkan konfigurasi properti ini.')
        properti = self.sudo()
        if properti.status not in STATUS_BOLEH_TERBIT:
            raise UserError(PESAN_TIDAK_TERBIT[properti.status])
        data = self._snapshot()
        terakhir = self._publikasi_terakhir()
        if terakhir and terakhir.data == data:
            raise UserError('Tidak ada perubahan sejak versi %d. TV sudah menampilkan konfigurasi terbaru.'
                            % terakhir.versi)
        versi = (terakhir.versi or 0) + 1
        ringkasan = '%d kanal, %d konten, %d kamar' % (len(data['kanal']), len(data['konten']), len(data['kamar']))
        self.env['stayloka.publikasi'].sudo().create({
            'properti_id': self.id, 'versi': versi, 'data': data, 'ringkasan': ringkasan,
            'diterbitkan_oleh': user.id,
        })._simpan_media()
        properti.message_post(body='Versi %d diterbitkan ke TV (%s).' % (versi, ringkasan))
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Versi %d diterbitkan' % versi,
                'message': 'TV di %s akan memperbarui tampilan dalam beberapa menit.' % properti.name,
                'type': 'success',
                'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'},
            },
        }

    # ── Branding ──────────────────────────────────────────────────────────
    def _pastikan_branding(self):
        """Setiap properti punya tepat satu branding. Idempoten (dipanggil juga saat upgrade)."""
        tanpa = self.sudo().with_context(active_test=False).filtered(lambda p: not p.branding_ids)
        self.env['stayloka.branding'].sudo().create([{'properti_id': p.id} for p in tanpa])

    @api.model
    def _pastikan_branding_semua(self):
        self.sudo().with_context(active_test=False).search([])._pastikan_branding()

    # ── Layanan kamar ─────────────────────────────────────────────────────
    def _pastikan_layanan(self):
        """Isi layanan bawaan untuk properti yang belum punya satu pun (yang diarsipkan ikut dihitung)."""
        Layanan = self.env['stayloka.layanan'].sudo().with_context(active_test=False)
        for properti in self:
            if not Layanan.search_count([('properti_id', '=', properti.id)]):
                Layanan.create([{'properti_id': properti.id, 'name': nama, 'nama_en': nama_en, 'sequence': urutan * 10}
                                for urutan, (nama, nama_en) in enumerate(LAYANAN_BAWAAN, 1)])

    @api.model
    def _pastikan_layanan_semua(self):
        self.sudo().with_context(active_test=False).search([])._pastikan_layanan()

    def action_buka_kamar(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Kamar %s' % self.name,
            'res_model': 'stayloka.kamar',
            'view_mode': 'list,form',
            'domain': [('properti_id', '=', self.id)],
            'context': {'default_properti_id': self.id},
        }

    # ── TV ────────────────────────────────────────────────────────────────
    def action_pasang_tv(self):
        self.ensure_one()
        self._cek_kelola_tv()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Pasang TV',
            'res_model': 'stayloka.pasang.tv',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_properti_id': self.id},
        }

    def action_buka_tv(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'TV %s' % self.name,
            'res_model': 'stayloka.tv',
            'view_mode': 'list,form',
            'domain': [('properti_id', '=', self.id)],
            'context': {'search_default_f_terpasang': 1},
        }

    def action_buka_branding(self):
        self.ensure_one()
        branding = self.branding_ids[:1]
        branding.check_access('read')
        return {
            'type': 'ir.actions.act_window',
            'name': 'Branding',
            'res_model': 'stayloka.branding',
            'view_mode': 'form',
            'res_id': branding.id,
        }
