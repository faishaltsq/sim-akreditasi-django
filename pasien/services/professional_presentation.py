"""Snapshot-only readers and bounded presentation data for step 9."""
import re

from django.conf import settings
from copy import deepcopy
from django.core.exceptions import PermissionDenied
from django.utils import timezone
from .professional_cppt import FIELDS,note_snapshot,verification_state_at,VERIFICATION_LABELS
from .professional_billing import professional_billing_summary
from pasien.workflow_schemas import KELUHAN_CPPT_LABELS,KEPATUHAN_TERAPI_LABELS
from pasien.anatomy_markers import BEDAH_KIND_LABELS,BEDAH_SIDE_LABELS,KIND_LABELS,SIDE_LABELS

LABELS={'subjektif':'S: Subjektif','objektif':'O: Objektif','asesmen':'A: Asesmen','plan':'P: Rencana','asesmen_gizi':'Asesmen gizi','diagnosis_gizi':'Diagnosis gizi','intervensi':'Intervensi','monitoring':'Monitoring','evaluasi':'Evaluasi','kondisi_psikospiritual':'Kondisi psikospiritual','pendampingan':'Pendampingan','respon_pasien':'Respons pasien'}


def snapshot_professional_care(visit):
    notes=[]
    for note in visit.cppt.order_by('pk').prefetch_related('care_revisions__verification'):
        entry=note_snapshot(note)
        revision=next((r for r in note.care_revisions.all() if r.version==note.version),None)
        verification=getattr(revision,'verification',None) if revision else None
        entry.update(author_name=note.nama_ppa,profession=note.profesi,
                     verification={'verifier_id':verification.verifier_id,'verifier_name':verification.verifier_name,'at':verification.performed_at.isoformat(),'digest':verification.digest,'assignment_id':verification.assignment_id,'assignment_snapshot':verification.assignment_snapshot} if verification else None,
                     historical_unattributed=note.status=='LEGACY' and note.verifikasi_dpjp)
        notes.append(entry)
    return {'notes':notes,'billing':professional_billing_summary(visit),
            'actions':list(visit.tindakan_asesmen.order_by('pk').values('id','nama','execution_status','quantity','professional_service_id','professional_snapshot','price_snapshot','financial_status','execution_cppt_id','billing_item_id','performed_at','recorded_at')),
            'charges':list(visit.billing.order_by('pk').values('id','nama_item','kuantitas','harga_satuan','is_void','professional_price_snapshot')),
            'voids':list(visit.billing.filter(void_record__isnull=False).values('id','void_record__amount','void_record__reason','void_record__actor_id','void_record__created_at'))}


def professional_panel_context(visit,workflow,actor,revision=None):
    from pasien.models import PenugasanDpjpEpisode
    from sdm.services.professional_care import has_grant
    from .igd_assessment_workflow import RAJAL_JANTUNG_SERVICE_LINE, resolve_service_line
    from .professional_execution import _professional_rollout
    from .professional_cppt import verification_state,VERIFICATION_LABELS
    enabled=_professional_rollout(visit,workflow)
    historical=bool(workflow and workflow.status=='FINAL' and revision)
    data=deepcopy(revision.snapshot.get('professional_care',{})) if historical else snapshot_professional_care(visit)
    if historical and 'professional_care' not in revision.snapshot:
        data={'actions':deepcopy(revision.snapshot.get('actions',[])),'notes':[{'id':row.get('id'),'format_code':'SOAP','status':'LEGACY','version':None,'author_name':row.get('nama_ppa',''),
                       'actual_at':row.get('tanggal'),'recorded_at':None,'author_id':row.get('created_by_id'),'professional_snapshot':{},
                       'content':{key:row.get(key,'') for key in FIELDS['SOAP']},'verification':None,'historical_unattributed':bool(row.get('verifikasi_dpjp'))}
                      for row in revision.snapshot.get('cppt',[])]}
    show=historical or enabled or bool(data.get('actions') and any(row.get('professional_service_id') for row in data['actions'])) or any(note.get('status')!='LEGACY' for note in data.get('notes',[]))
    # F6.1: jalur RAJAL_JANTUNG ikut dapat menulis CPPT profesional. Episode
    # rawat jalan lain tetap tertutup karena ``_writable`` menolaknya.
    # F6.1: ``resolve_service_line`` sudah mengenali unit POLI-JANTUNG tanpa
    # workflow, sehingga episode baru tetap dihitung jalur jantung di sini.
    line=resolve_service_line(visit,workflow)
    rajal_line=visit.jenis_kunjungan=='RAJAL' and line in (RAJAL_JANTUNG_SERVICE_LINE,'RAJAL_BEDAH')
    writable_visit=visit.jenis_kunjungan=='IGD' or rajal_line
    editable=enabled and writable_visit and visit.status not in {'PULANG','RUJUK','MENINGGAL','BATAL'} and not historical and actor.profile.role!='ASESOR'
    if line=='RAJAL_BEDAH':
        from .poli_rbac import alasan_cppt_hanya_baca
        editable=editable and not alasan_cppt_hanya_baca(actor,visit,workflow)
    today=timezone.localdate()
    dpjp=editable and PenugasanDpjpEpisode.objects.filter(visit=visit,doctor=actor,unit_id=visit.unit_kerja_id,is_active=True,valid_from__lte=today,valid_until__gte=today).exists()
    for note in data.get('notes',[]):
        reasons=note.get('content',{}).get('unavailable_reasons',{})
        note['fields']=[{'key':key,'label':LABELS[key],'value':note.get('content',{}).get(key) or ('Tidak tercatat: '+reasons[key] if reasons.get(key) else 'Belum tercatat')} for key in FIELDS.get(note.get('format_code'),FIELDS['SOAP'])]
        note['can_edit']=editable and note.get('author_id')==actor.pk and note.get('status')!='LEGACY'
        note['can_verify']=bool(dpjp and note.get('status')=='SIGNED' and not note.get('verification'))
        # F6.5: status kepatuhan 24 jam dihitung dari verifikasi_due_at vs
        # performed_at — tidak ada kolom status di basis data.
        _state = _note_proxy(note)
        note['verification_state']=verification_state_at(_state['due'], _state['performed_at'])
        note['verification_state_label']=VERIFICATION_LABELS.get(note['verification_state'],'')
        note['chips']=[{'code':code,'label':KELUHAN_CPPT_LABELS.get(code,code)} for code in note.get('content',{}).get('keluhan_chips',[])]
        note['kepatuhan_label']=KEPATUHAN_TERAPI_LABELS.get(note.get('content',{}).get('kepatuhan_terapi',''),'')
        note['kepatuhan_obat']=note.get('content',{}).get('kepatuhan_obat',{})
        note['has_tte']=bool(note.get('ttd_hash'))
    # Poli Bedah membatalkan tagihan lewat panel tindakannya sendiri.
    can_void=bool(editable and line!='RAJAL_BEDAH' and has_grant(actor,visit,'VOID_UNPAID_CHARGE',at=timezone.now()))
    return {'professional_show':show,'professional_enabled':enabled,'professional_can_edit':editable,
            'professional_data':data,'professional_notes':data.get('notes',[]),'professional_totals':data.get('billing'),
            'professional_can_void':can_void,'professional_note_formats':[{'code':code,'fields':[{'key':key,'label':LABELS[key]} for key in fields]} for code,fields in FIELDS.items()]}


def _note_proxy(note):
    """Nilai pembanding untuk ``verification_state_at`` dari catatan snapshot."""
    from django.utils.dateparse import parse_datetime

    due = note.get('verifikasi_due_at')
    at = (note.get('verification') or {}).get('at')
    return {
        'due': parse_datetime(due) if isinstance(due, str) else due,
        'performed_at': parse_datetime(at) if isinstance(at, str) else at,
    }


# ── F6.2–F6.8: data Langkah 9 (CPPT multiprofesi & billing) ───────────────────
#
# Seluruh daftar di bawah berasal dari matriks (``workflow_schemas``), katalog
# (``KasusTindakan`` kelompok episode), atau rekam episode itu sendiri. Tidak
# ada keluhan, status kepatuhan, kode tindakan, atau ambang yang dikarang di
# sini; yang tidak tersedia dinyatakan tidak tersedia.

#: Kolom TTV yang ditampilkan O otomatis (matriks S9-L1-11).
CPPT_VITAL_KEYS = (
    ('ttv_sistole', 'TD sistolik'), ('ttv_diastole', 'TD diastolik'),
    ('ttv_nadi', 'Nadi'), ('ttv_rr', 'RR'), ('ttv_suhu', 'Suhu'),
    ('ttv_spo2', 'SpO₂'), ('berat_badan', 'BB'),
)


def latest_vitals(visit, workflow=None):
    """TTV terbaru episode + MAP terhitung (S9-L1-11).

    Jalur RAJAL_JANTUNG menyimpan TTV di ``draft_payload`` langkah 4 (ADR-9),
    bukan kolom ``KunjunganPasien``. Jalur IGD memakai kolom model. Sumbernya
    dipilih dari jalur layanan, bukan ditebak dari nilai yang kebetulan ada.
    """
    from pasien.models import hitung_map

    if workflow is not None and workflow.service_line == 'RAJAL_JANTUNG':
        step4 = (workflow.draft_payload or {}).get('4') or {}
        values = {key: step4.get(key) for key, _label in CPPT_VITAL_KEYS}
        source = 'draft_payload.4'
    else:
        values = {key: getattr(visit, key, None) for key, _label in CPPT_VITAL_KEYS}
        source = 'kunjungan'
    rows = [
        {'key': key, 'label': label, 'value': values.get(key)}
        for key, label in CPPT_VITAL_KEYS if values.get(key) not in (None, '')
    ]
    return {
        'rows': rows,
        'source': source,
        'source_label': ('Langkah 4 (Tanda-Tanda Vital)' if source == 'draft_payload.4'
                         else 'data kunjungan'),
        'map': hitung_map(values.get('ttv_sistole'), values.get('ttv_diastole')),
        'measured_at': (workflow.updated_at.isoformat()
                        if source == 'draft_payload.4' and workflow.updated_at else None),
    }


def recent_investigations(visit, limit=3):
    """Tiga hasil penunjang terakhir yang sudah selesai (S9-L1-13)."""
    rows = (
        visit.order_penunjang
        .filter(status='SELESAI')
        .order_by('-created_at', '-pk')
        .values('id', 'nama_pemeriksaan', 'jenis', 'hasil_pemeriksaan',
                'interpretasi', 'lvef', 'is_critical_value', 'created_at')[:limit]
    )
    return [
        {**row, 'created_at': row['created_at'].isoformat() if row['created_at'] else None}
        for row in rows
    ]


def marked_anatomy(visit):
    """Penanda anatomi bertanda milik episode (S9-L1-14, langkah 6)."""
    return list(visit.penanda_anatomi or [])


_GAMBAR_TUBUH = (('FRONT', 'img/poli/tubuh-depan.svg'), ('BACK', 'img/poli/tubuh-belakang.svg'))


def anatomi_bedah(workflow):
    """Penanda anatomi Langkah 6 kunjungan ini untuk dibaca di bagian O CPPT; None bila kosong."""
    draf = getattr(workflow, 'draft_payload', None) or {}
    penanda = [m for m in (draf.get('6') or {}).get('penanda_anatomi') or [] if isinstance(m, dict)]
    if not penanda:
        return None
    baris = [{
        'nomor': nomor, 'label': m.get('label') or '',
        'jenis': BEDAH_KIND_LABELS.get(m.get('kind'), m.get('kind') or ''),
        'sisi_label': BEDAH_SIDE_LABELS.get(m.get('side'), m.get('side') or ''),
    } for nomor, m in enumerate(penanda, 1)]
    gambar = []
    for sisi, berkas in _GAMBAR_TUBUH:
        # Persen ditulis sebagai teks supaya tanda desimal tidak mengikuti bahasa layar.
        titik = [{'nomor': nomor, 'left': f'{m["x"] * 100:.2f}', 'top': f'{m["y"] * 100:.2f}'}
                 for nomor, m in enumerate(penanda, 1)
                 if m.get('side') == sisi and all(isinstance(m.get(k), (int, float)) for k in ('x', 'y'))]
        if titik:
            gambar.append({'label': BEDAH_SIDE_LABELS[sisi], 'berkas': berkas, 'titik': titik})
    return {'penanda': baris, 'gambar': gambar}


def cppt_objective_default(visit, workflow=None):
    """Teks awal komponen O — bukan input manual (F6.2).

    Dibangun dari tiga sumber yang sudah tercatat: TTV terbaru + MAP, ringkasan
    hasil penunjang terakhir, dan penanda anatomi. Bagian yang belum ada
    disebut apa adanya, bukan dikosongkan tanpa keterangan.
    """
    vitals = latest_vitals(visit, workflow)
    lines = []
    if vitals['rows']:
        parts = [f'{row["label"]} {row["value"]}' for row in vitals['rows']]
        if vitals['map'] is not None:
            parts.append(f'MAP {vitals["map"]} mmHg')
        lines.append('TTV terbaru: ' + '; '.join(parts) + '.')
    else:
        lines.append('TTV terbaru belum tercatat.')
    results = recent_investigations(visit)
    if results:
        lines.append('Penunjang terakhir:')
        for row in results:
            summary = (row['interpretasi'] or row['hasil_pemeriksaan'] or '').strip()
            suffix = f': {summary}' if summary else ', hasil belum diinterpretasi'
            critical = ' [NILAI KRITIS]' if row['is_critical_value'] else ''
            lvef = f' (LVEF {row["lvef"]}%)' if row['lvef'] is not None else ''
            lines.append(f'- {row["nama_pemeriksaan"]}{lvef}{suffix}{critical}')
    else:
        lines.append('Belum ada hasil penunjang selesai.')
    markers = marked_anatomy(visit)
    if markers:
        # Kode dan koordinat tetap tersimpan di penanda; teks catatan memakai
        # nama yang dibaca manusia.
        lines.append('Penanda anatomi: ' + '; '.join(
            f'{marker.get("label") or KIND_LABELS.get(marker.get("kind"), "Penanda")} '
            f'({SIDE_LABELS.get(marker.get("side"), marker.get("side") or "-")})'
            for marker in markers
        ) + '.')
    else:
        lines.append('Belum ada penanda anatomi bertanda.')
    return '\n'.join(lines)


def active_drugs(visit):
    """Obat aktif pasien untuk penandaan kepatuhan (S9-L1-10).

    Definisi yang dipakai adalah definisi rencana F8.4: obat aktif = baris
    resep dari resep **terakhir berstatus SELESAI**. Bila belum ada resep
    selesai, daftar kosong dan panel menyebut sebabnya — formularium yang belum
    diaktifkan tidak ditambal dengan obat karangan.
    """
    resep = (
        visit.resep_list
        .filter(status='SELESAI')
        .prefetch_related('items')
        .order_by('-tanggal_resep', '-pk')
        .first()
    )
    if resep is None:
        return {'resep': None, 'items': [], 'reason': 'Belum ada resep berstatus selesai untuk episode ini.'}
    return {
        'resep': resep,
        'items': [
            {'id': item.pk, 'nama': item.nama_obat, 'dosis': item.dosis,
             'aturan_pakai': item.aturan_pakai}
            for item in resep.items.order_by('pk')
        ],
        'reason': '',
    }


def step9_context(visit, workflow, actor, revision=None):
    """Data Langkah 9: O otomatis, chip S, kepatuhan, tindakan, TTE, panel kanan."""
    from pasien.asesmen_tindakan import tindakan_poli_options
    from pasien.workflow_schemas import (
        KELUHAN_CPPT_CHOICES, KELUHAN_CPPT_LABELS,
        KEPATUHAN_TERAPI_CHOICES, KEPATUHAN_TERAPI_LABELS,
    )
    from .cppt_isian_awal import header_cppt, isian_awal
    from .cppt_panduan import fokus_per_profesi
    from .igd_assessment_workflow import resolve_service_line
    from pasien.poli_frasa import FRASA_CEPAT
    from .poli_rbac import DPJP, alasan_hanya_baca, resolve_role

    panel = professional_panel_context(visit, workflow, actor, revision)
    role = resolve_role(actor, visit)
    drugs = active_drugs(visit)
    # Sejalan dengan banner dan tombol Langkah 9 pada poli_workflow: satu fungsi
    # yang sama memutuskan boleh isi dan menjelaskan sebabnya.
    can_fill = not alasan_hanya_baca(actor, visit, 9, workflow)
    services = [
        {**row, 'profesi': profesi_cppt(row, actor)} for row in actor_services(actor, visit)
    ]
    konteks = {
        **panel,
        'cppt_vitals': latest_vitals(visit, workflow),
        'cppt_objective_default': cppt_objective_default(visit, workflow),
        'cppt_investigations': recent_investigations(visit),
        'cppt_markers': marked_anatomy(visit),
        'cppt_header': header_cppt(actor, visit),
        'cppt_fokus_profesi': fokus_per_profesi(),
        'frasa_cepat': FRASA_CEPAT,
        'dikte_aktif': bool(getattr(settings, 'POLI_DIKTE_ENABLED', False)),
        'cppt_isian': isian_awal(visit, workflow),
        'keluhan_choices': [
            {'code': code, 'label': KELUHAN_CPPT_LABELS[code]}
            for code in KELUHAN_CPPT_CHOICES
        ],
        'kepatuhan_choices': [
            {'code': code, 'label': KEPATUHAN_TERAPI_LABELS[code]}
            for code in KEPATUHAN_TERAPI_CHOICES
        ],
        'active_drugs': drugs['items'],
        'active_drugs_reason': drugs['reason'],
        'active_resep_id': drugs['resep'].pk if drugs['resep'] else None,
        'tindakan_options': tindakan_poli_options(visit),
        'tindakan_lines': list(
            visit.tindakan_asesmen.order_by('pk').values(
                'id', 'kode', 'nama', 'execution_status', 'execution_team',
                'quantity', 'tarif_acuan', 'financial_status', 'billing_item_id',
                'standard_item__code', 'ep_status',
            )
        ),
        'pelaksana_choices': [
            {'code': 'DOKTER', 'label': 'Dokter'},
            {'code': 'PERAWAT', 'label': 'Perawat'},
            {'code': 'NAKES_LAIN', 'label': 'Nakes Lain'},
        ],
        'pelaksana_unavailable': [],
        'can_fill_step9': can_fill,
        'can_verify_step9': role == DPJP,
        'cppt_services': services,
        'cppt_profesi_options': [
            {'code': code, 'label': label} for code, label in PROFESI_CPPT
            if any(row['profesi'] == code for row in services)
        ],
        'right_panel': right_panel_context(visit, workflow),
    }
    if resolve_service_line(visit, workflow) == 'RAJAL_BEDAH':
        from klinis.services.ai_bedah_draf import konteks_layar

        konteks.update(_cppt_bedah(visit, workflow, actor, services, panel['professional_notes']))
        konteks['draf_ai'] = konteks_layar(actor, visit, workflow)
    return konteks


# ── CPPT Poli Bedah ──────────────────────────────────────────────────────────

_PROFESI_AKUN = {'DOKTER_UMUM': 'DOKTER', 'DOKTER_SPESIALIS': 'DOKTER', 'DOKTER_GIGI': 'DOKTER',
                 'PERAWAT': 'PERAWAT', 'BIDAN': 'PERAWAT', 'APOTEKER': 'APOTEKER',
                 'NUTRISIONIS': 'NUTRISIONIS', 'FISIOTERAPIS': 'FISIOTERAPIS'}


def _cppt_bedah(visit, workflow, actor, services, notes):
    """Konteks tambahan CPPT Bedah: frasa, isian menurut profesi, addendum, dan ringkasan."""
    from pasien.poli_frasa import FRASA_BEDAH
    from .cppt_isian_awal import isian_formulir
    from .cppt_panduan import FOKUS_BEDAH
    from .professional_cppt import tim_asuhan

    dari_layanan = {row['profesi'] for row in services}
    akun = getattr(getattr(actor, 'profile', None), 'profesi', '')
    profesi = dari_layanan.pop() if len(dari_layanan) == 1 else _PROFESI_AKUN.get(akun, 'NAKES_LAIN')
    lengkapi_catatan_bedah(notes)
    # Layanan gizi boleh memilih ADIME (bawaan) atau SOAP.
    for row in services:
        row['beralih'] = row['profesi'] == 'NUTRISIONIS' or row['note_format'] == 'ADIME'
    menunggu = sum(1 for n in notes if n.get('status') == 'SIGNED' and not n.get('verification'))
    draf = sum(1 for n in notes if n.get('status') == 'DRAFT')
    ringkas = [f'{len(notes)} catatan'] if notes else []
    if menunggu:
        ringkas.append(f'{menunggu} menunggu verifikasi DPJP')
    if draf:
        ringkas.append(f'{draf} draft')
    if notes:
        ringkas.append(f'terakhir oleh {notes[-1].get("author_name") or "tidak tercatat"}')
    return {
        'frasa_cepat': FRASA_BEDAH,
        'cppt_isian': isian_formulir(visit, workflow, profesi),
        'bedah_cppt': {
            'profesi': profesi, 'fokus': FOKUS_BEDAH, 'ringkas': ', '.join(ringkas),
            'tim_asuhan': tim_asuhan(visit, actor),
            'ada_beralih': any(row['beralih'] for row in services),
            'ada_spiritual': any(row['note_format'] == 'SPIRITUAL' for row in services),
            'anatomi': anatomi_bedah(workflow),
            'profesi_options': [{'code': kode, 'label': label} for kode, label in PROFESI_CPPT
                                if any(row['profesi'] == kode for row in services)],
        },
    }


def _waktu(nilai):
    """Stempel waktu server dalam format setempat; kosong bila belum ada."""
    from django.utils.dateparse import parse_datetime

    nilai = parse_datetime(nilai) if isinstance(nilai, str) else nilai
    return f'{timezone.localtime(nilai):%d/%m/%Y %H:%M} WIB' if nilai else ''


def lengkapi_catatan_bedah(notes):
    """Waktu server, blok addendum, dan isian koreksi tiap catatan CPPT (mengubah di tempat).

    Catatan asal (revisi pertama) tetap tampil utuh; tiap revisi sesudahnya menjadi satu blok
    addendum berisi bagian yang berubah, alasan, pengoreksi, dan waktunya.
    """
    from pasien.models import CPPT, CpptRevision

    riwayat = {}
    for revisi in (CpptRevision.objects.filter(note_id__in=[n['id'] for n in notes if n.get('id')])
                   .select_related('author').order_by('note_id', 'version')):
        riwayat.setdefault(revisi.note_id, []).append(revisi)
    for note in notes:
        sampai = [r for r in riwayat.get(note.get('id'), []) if r.version <= (note.get('version') or 0)]
        kunci = FIELDS.get(note.get('format_code'), FIELDS['SOAP'])
        isi = note.get('content') or {}
        note['profesi_label'] = dict(CPPT.PROFESI).get(note.get('profession'), note.get('profession') or '')
        note['waktu_dibuat'] = _waktu(note.get('recorded_at') or note.get('actual_at'))
        note['waktu_ttd'] = _waktu(sampai[0].signed_at) if sampai else ''
        note['waktu_verifikasi'] = _waktu((note.get('verification') or {}).get('at'))
        note['addendum'] = []
        for nomor, (lama, baru) in enumerate(zip(sampai, sampai[1:]), 1):
            sebelum, sesudah = lama.snapshot.get('content') or {}, baru.snapshot.get('content') or {}
            note['addendum'].append({
                'nomor': nomor, 'alasan': baru.reason, 'waktu': _waktu(baru.signed_at),
                'oleh': baru.author.get_full_name() or baru.author.get_username(),
                'isian': [{'label': LABELS[k], 'value': sesudah.get(k) or 'Dikosongkan'}
                          for k in kunci if sebelum.get(k) != sesudah.get(k)],
            })
        if note['addendum']:
            asal = sampai[0].snapshot.get('content') or {}
            note['fields'] = [{'key': k, 'label': LABELS[k], 'value': asal.get(k) or 'Belum tercatat'}
                              for k in kunci]
        note['bisa_addendum'] = bool(note.get('can_edit') and note.get('status') == 'SIGNED')
        note['dom_id'] = f'cppt-isi-{note.get("id")}'
        note['isian_addendum'] = [{'key': k, 'label': LABELS[k], 'value': isi.get(k) or ''} for k in kunci]


def regulasi_tertaut():
    """Berkas "Regulasi & SOP" panel kanan Langkah 9; dipakai juga oleh pratinjau berkas."""
    from akreditasi.models import EvidenceFile

    return (EvidenceFile.objects
            .filter(requirement__category_type='R', status='VALID')
            .select_related('requirement__standard_item')
            .order_by('requirement__standard_item__code', 'requirement_id', '-uploaded_at'))


def right_panel_context(visit, workflow):
    """Panel kanan (S9-L2-03): regulasi, consent, brosur, unggahan pendukung.

    Regulasi dibaca dari perpustakaan bukti akreditasi yang **sudah ada**:
    ``EvidenceFile`` dengan ``EvidenceReq.category_type='R'`` (SK, Pedoman,
    SPO) berstatus ``VALID``. Tidak ada perpustakaan dokumen baru yang dibuat
    untuk ini.
    """
    regulations = [
        {
            'id': doc.pk,
            'file_name': doc.file_name,
            'version': doc.version,
            'uploaded_at': doc.uploaded_at.isoformat() if doc.uploaded_at else None,
            'requirement__title': doc.requirement.title,
            'requirement__standard_item__code': doc.requirement.standard_item.code,
            # Kosong bila berkas belum ada: lebih baik teks daripada tautan mati.
            'url': doc.get_download_url if (doc.file_url or doc.file) else '',
        }
        for doc in regulasi_tertaut()
    ]
    from .poli_rencana import nilai_rencana

    from pasien.poli_tindakan_schema import ringkas_rencana

    values = nilai_rencana(workflow.draft_payload) if workflow else {}
    rencana = ringkas_rencana(values.get('rencana_tindakan') or [])
    hasil = {
        'rencana_tindakan': rencana,
        'perlu_consent': any(
            row.get('kategori') == 'INVASIF' for row in (values.get('rencana_tindakan') or [])
            if isinstance(row, dict)),
        'regulations': regulations,
        'consent_actions': list(
            visit.tindakan_asesmen.order_by('pk').values('id', 'kode', 'nama')
        ),
        'consent_patient': {
            'nama': visit.pasien.nama_lengkap,
            'no_rm': visit.pasien.no_rm,
            # Nilai mentah: field ini hanya dirender (``|date``), dan bentuk
            # ``date``/``str`` keduanya harus lolos tanpa konversi khusus.
            'tanggal_lahir': visit.pasien.tanggal_lahir,
            'alamat': visit.pasien.alamat or '',
        },
        'edukasi_codes': values.get('edukasi') or [],
        'attachments': list(
            visit.lampiran_asesmen.order_by('-diunggah_pada').values(
                'id', 'nama_asli', 'jenis', 'ukuran', 'diunggah_pada'),
        ),
        'upload_limits': {'max_bytes': 10 * 1024 * 1024,
                          'extensions': ['.pdf', '.png', '.jpg', '.jpeg']},
    }
    from .igd_assessment_workflow import resolve_service_line

    if resolve_service_line(visit, workflow) == 'RAJAL_BEDAH':
        hasil.update(_panel_bedah(visit, workflow, regulations))
    return hasil


# ── Panel kanan Poli Bedah ───────────────────────────────────────────────────

#: Kata nama tindakan yang terlalu umum untuk mencocokkan judul regulasi.
_KATA_UMUM = {'tindakan', 'bedah', 'sederhana', 'sedang', 'kompleks', 'tidak', 'tambahan', 'ganti',
              'partial', 'total', 'perawatan'}


def _kata(teks):
    return set(re.findall(r'[a-z0-9]+', (teks or '').lower()))


def _kata_tindakan(nama):
    return {k for k in _kata(nama) if len(k) >= 4 and k not in _KATA_UMUM}


def _panel_bedah(visit, workflow, regulations):
    """Panel kanan mengikuti tindakan tercatat, klasifikasi, dan topik edukasi; hanya membaca."""
    from django.urls import reverse
    from pasien.models import LampiranAsesmen
    from pasien.schemas_bedah import LABELS as LABEL_BEDAH
    from pasien.tindakan_models import TindakanPoliMaster
    from .poli_bedah_alur import dokumen_pemicu, klasifikasi_urgensi

    tercatat = {t.master_id: t.master.nama
                for t in visit.tindakan_bedah_poli.select_related('master')
                if not t.master.tanpa_tindakan}
    dicari = set().union(*(_kata_tindakan(nama) for nama in tercatat.values()))
    for doc in regulations:
        doc['kata_judul'] = ' '.join(sorted(_kata(f"{doc['requirement__title']} {doc['file_name']}")))
    # Urutan asal dipertahankan untuk skor yang sama.
    regulations.sort(key=lambda doc: -len(dicari & set(doc['kata_judul'].split())))
    masters = [{
        'kode': m.kode, 'nama': m.nama, 'tujuan': m.tujuan, 'risiko': m.risiko,
        'komplikasi': m.komplikasi, 'alternatif': m.alternatif, 'invasif': m.invasif,
        'tercatat': m.pk in tercatat, 'kata': ' '.join(sorted(_kata_tindakan(m.nama))),
    } for m in TindakanPoliMaster.objects.filter(aktif=True, tanpa_tindakan=False)]
    klasifikasi = klasifikasi_urgensi(workflow)
    isi9 = ((getattr(workflow, 'draft_payload', None) or {}).get('9')) or {}
    topik = LABEL_BEDAH['edukasi_topik_bedah']
    fase = dict(LampiranAsesmen.FASE)
    return {
        'klasifikasi_label': LABEL_BEDAH['klasifikasi_urgensi_bedah'].get(klasifikasi, ''),
        'tindakan_tercatat': list(tercatat.values()),
        'masters': masters,
        'consent_tersimpan': [{
            'label': (f'{"Penolakan" if rekam.penolakan else "Persetujuan"} '
                      f'{rekam.isi.get("tindakan", "")}, '
                      f'{timezone.localtime(rekam.diberikan_at):%d/%m/%Y %H:%M}'),
            'url': f'{reverse("pasien:poli_consent_cetak", args=[visit.pk])}?rekam={rekam.pk}',
        } for rekam in visit.consent_tindakan.order_by('-pk')],
        'edukasi_topik': [topik.get(k, k) for k in isi9.get('edukasi_topik_bedah') or []],
        'dokumen': [{'label': d['label'], 'url': reverse(d['route'], args=[visit.pk])}
                    for d in dokumen_pemicu(visit, workflow)],
        'attachments': [{
            'id': f.pk, 'judul': f.judul or f.nama_asli, 'fase': f.fase,
            'fase_label': fase.get(f.fase, 'Tanpa fase'), 'ukuran': f.ukuran,
            'diunggah_pada': f.diunggah_pada,
        } for f in visit.lampiran_asesmen.order_by('-diunggah_pada', '-pk')],
        'fase_choices': LampiranAsesmen.FASE,
    }


#: Enam pilihan profesi pada formulir CPPT (Task 15). Dokter dan perawat
#: diturunkan dari ``LayananProfesional.group``; PPA lain dari format catatan
#: dan profesi akun, karena layanan tidak menyimpan profesinya sendiri.
PROFESI_CPPT = (
    ('DOKTER', 'Dokter (DPJP / Dokter Ruangan)'),
    ('PERAWAT', 'Perawat / Ners'),
    ('APOTEKER', 'Apoteker'),
    ('NUTRISIONIS', 'Nutrisionis / Dietisien'),
    ('FISIOTERAPIS', 'Fisioterapis'),
    ('NAKES_LAIN', 'Nakes Lain sesuai SPK/RKK'),
)


def profesi_cppt(service, actor):
    """Kode salah satu dari enam profesi CPPT untuk satu layanan."""
    group = service.get('group')
    if group == 'MEDICAL':
        return 'DOKTER'
    if group == 'NURSING':
        return 'PERAWAT'
    if service.get('note_format') == 'ADIME':
        return 'NUTRISIONIS'
    profesi = getattr(getattr(actor, 'profile', None), 'profesi', '') or ''
    return profesi if profesi in ('APOTEKER', 'NUTRISIONIS', 'FISIOTERAPIS') else 'NAKES_LAIN'


def actor_services(actor, visit):
    """Layanan profesional yang dapat dipakai akun ini pada episode ini.

    Filter sama dengan pemilih layanan IGD (``professional_views.
    igd_professional_catalogue``): pemetaan kewenangan untuk jenjang pegawai
    terverifikasi, ditambah grant layanan pendukung. Kewenangan efektif tetap
    diperiksa ulang oleh ``resolve_professional_context`` saat menyimpan.
    """
    from django.db.models import Q
    from klinis.models import LayananProfesional, ProfessionalCareGrant
    from sdm.models import Pegawai

    grades = list(
        Pegawai.objects
        .filter(akun=actor, status='AKTIF', akun__is_active=True,
                jenjang_master__isnull=False)
        .values_list('jenjang_master_id', flat=True)[:2]
    )
    support = ProfessionalCareGrant.objects.filter(
        user=actor, unit_id=visit.unit_kerja_id, capability='SUPPORT_SERVICE', is_active=True,
    ).values('service_id')
    if not grades and not support:
        return []
    return list(
        LayananProfesional.objects
        .filter(
            Q(authority_mappings__catalog_item__jenjang_id__in=grades,
              authority_mappings__is_active=True) | Q(pk__in=support),
            is_active=True, reviewed_by__isnull=False, reviewed_at__isnull=False,
        )
        .exclude(source_version='')
        .distinct().order_by('code')
        .values('id', 'code', 'name', 'group', 'note_format')
    )
