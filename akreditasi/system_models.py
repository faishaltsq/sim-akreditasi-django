"""
Konfigurasi Sistem Terpusat — Singleton model untuk semua parameter
customizable RS (ambang kelulusan, risiko, KPS, branding, survey freeze).
"""
from django.db import models


class SystemConfig(models.Model):
    THEME_CHOICES = [
        ('teal', 'Teal Medis (Default RS MonsisKami)'),
        ('blue', 'Hospital Royal Blue'),
        ('emerald', 'Emerald Green Health'),
        ('navy', 'Dark Navy Slate'),
    ]

    # --- Standar Ambang Kelulusan KARS (%) ---
    threshold_paripurna = models.PositiveSmallIntegerField('Minimal Paripurna (%)', default=80)
    threshold_utama = models.PositiveSmallIntegerField('Minimal Utama (%)', default=70)
    threshold_madya = models.PositiveSmallIntegerField('Minimal Madya (%)', default=60)
    threshold_dasar = models.PositiveSmallIntegerField('Minimal Dasar (%)', default=20)

    # --- Mode Survei & Keamanan ---
    survey_freeze_mode = models.BooleanField(
        'Mode Kunci Survei (Read-Only Freeze)',
        default=False,
        help_text='Saat aktif, hanya Super Admin yang bisa mengedit. Seluruh staf & pokja beralih ke Mode Baca Saja.'
    )
    survey_freeze_message = models.CharField(
        'Pesan Banner Mode Survei',
        max_length=255,
        default='Sistem sedang dalam Mode Survei Akreditasi Lapangan. Penambahan/perubahan dokumen dinonaktifkan sementara.'
    )

    # --- Kredensial Nakes (KPS) ---
    kps_alert_days = models.PositiveIntegerField('Peringatan Expired STR/SIP (Hari)', default=90)
    allow_nakes_self_upload = models.BooleanField('Izinkan Nakes Unggah Dokumen Mandiri', default=True)

    # --- Berkas Bukti RDWOS ---
    max_upload_size_mb = models.PositiveIntegerField('Batas Maksimal Berkas (MB)', default=15)
    allowed_extensions = models.CharField('Ekstensi Berkas Diizinkan', max_length=150, default='pdf,docx,xlsx,jpg,png,jpeg')

    # --- Matriks Risiko & Insiden ---
    risk_threshold_sangat_tinggi = models.PositiveSmallIntegerField('Skor Sangat Tinggi (Merah)', default=20)
    risk_threshold_tinggi = models.PositiveSmallIntegerField('Skor Tinggi (Oranye)', default=15)
    risk_threshold_sedang = models.PositiveSmallIntegerField('Skor Sedang (Kuning)', default=10)
    risk_threshold_rendah = models.PositiveSmallIntegerField('Skor Rendah (Hijau)', default=5)

    # --- Tema & Branding ---
    theme_color = models.CharField('Warna Tema Sistem', max_length=20, choices=THEME_CHOICES, default='teal')
    kop_surat_text = models.TextField(
        'Teks Kop Surat Resmi', blank=True,
        default='PEMERINTAH DAERAH / YAYASAN KESEHATAN\nRS MONSISKAMI (TIPE B)\nJl. Kesehatan No. 1, Jakarta'
    )

    # --- Konfigurasi AI Asisten DeepSeek ---
    AI_MODEL_CHOICES = [
        ('deepseek-chat', 'DeepSeek-V3 Chat (Cepat & Ekonomis)'),
        ('deepseek-reasoner', 'DeepSeek-R1 Reasoner (Penalaran Klinis Mendalam)'),
    ]
    ai_enabled = models.BooleanField('Aktifkan Asisten AI DeepSeek', default=False)
    ai_enable_igd = models.BooleanField('AI: Saran Klinis IGD (opt-in)', default=False)
    ai_enable_poli = models.BooleanField('AI: Bantuan Poli Jantung (opt-in)', default=False)
    ai_enable_proker = models.BooleanField('AI: Bantuan Program Kerja Unit (opt-in)', default=False)
    ai_api_key = models.CharField(
        'DeepSeek API Key', max_length=200, blank=True,
        help_text='Dimulai dengan sk-... Disimpan terenkripsi, tidak pernah dikirim ke frontend.'
    )
    ai_model_name = models.CharField(
        'Model DeepSeek Default', max_length=50,
        choices=AI_MODEL_CHOICES, default='deepseek-chat'
    )
    ai_enable_risiko = models.BooleanField('AI: Modul Manajemen Risiko', default=True)
    ai_enable_pdca = models.BooleanField('AI: Modul Matriks PDCA', default=True)
    ai_enable_insiden = models.BooleanField('AI: Modul Laporan Insiden', default=True)
    ai_enable_rdwos = models.BooleanField('AI: Modul Dokumen Bukti RDWOS', default=True)
    ai_enable_ep_sync = models.BooleanField('AI: Sinkronisasi EP Indikator Mutu', default=True)
    ai_enable_kps = models.BooleanField('AI: Modul KPS / Kredensial Nakes', default=True)
    ai_enable_laporan = models.BooleanField('AI: Modul Laporan Mutu', default=True)
    ai_temperature = models.FloatField('Kreativitas AI (temperature 0.0–1.0)', default=0.3)
    ai_max_tokens = models.PositiveSmallIntegerField('Maksimal Token Output AI', default=2500)

    idle_lock_menit = models.PositiveSmallIntegerField(
        'Kunci layar idle RME Poli Bedah (menit)', default=10,
        help_text='Menit tanpa aktivitas sebelum layar RME Poli Bedah terkunci. 0 menonaktifkan.',
    )

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Konfigurasi Sistem'
        verbose_name_plural = 'Konfigurasi Sistem'

    def __str__(self):
        return f"Konfigurasi Sistem RS (Tema: {self.theme_color}, Freeze: {self.survey_freeze_mode})"

    @classmethod
    def get_solo(cls):
        import time
        cached = getattr(cls, '_solo_cache', None)
        if cached is not None and (time.monotonic() - cached[1]) <= cls._SOLO_TTL:
            return cached[0]
        obj, _ = cls.objects.get_or_create(id=1)
        cls._solo_cache = (obj, time.monotonic())
        return obj

    _SOLO_TTL = 10  # ponytail: stale ≤10s lintas worker proses. Turunkan ke 0
                    # kalau config harus selalu real-time (biaya: 1 query/panggilan).

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        type(self)._solo_cache = None  # invalidasi instan di proses ini

    def get_deepseek_api_key(self):
        """Ambil API Key dari database (SystemConfig) atau fallback ke environment variable."""
        import os
        if self.ai_api_key and self.ai_api_key.strip():
            return self.ai_api_key.strip()
        return os.environ.get('DEEPSEEK_API_KEY', '').strip()
