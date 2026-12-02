"""Task 21: aturan interaksi dari kebijakan, waktu resep, tarif satuan, total tagihan."""
from decimal import Decimal
from uuid import uuid4

from django.apps import apps

from pasien.services.medication_safety import (
    PESAN_ATURAN_KOSONG, aturan_interaksi, evaluate_prescription, status_aturan_interaksi,
)
from pasien.services.resep_tagihan import ringkasan_resep
from pasien.tests_clinical_expansion import PrescriptionTest

REGIMEN = {'schema_version': 1, 'frequency': 'FIXED', 'times_per_day': '2', 'dose': '1',
           'dose_unit': 'tablet', 'duration_days': '3', 'route': 'PO', 'timing': 'PC'}


class ResepKelengkapanTest(PrescriptionTest):
    def _draft(self, *produk):
        from pasien.services.igd_actions import perform_action
        apps.get_model('pasien', 'PharmacyServiceGrant').objects.get_or_create(
            user=self.user, unit=self.unit)
        return perform_action(self.visit.pk, self.user, 'prescription_save', {
            'serving_unit_id': self.unit.pk,
            'lines': [{'product_id': p.pk, 'regimen': dict(REGIMEN), 'kind': 'OBAT'} for p in produk],
        }, 0, str(uuid4()))

    def _resep(self, hasil):
        return apps.get_model('pasien', 'ResepElektronik').objects.get(pk=hasil['prescription_id'])

    def _kebijakan(self, aturan):
        Policy = apps.get_model('klinis', 'MedicationPolicy')
        Policy.objects.update(active=False)
        return Policy.objects.create(
            version=f'QA-{uuid4().hex[:6]}', source='sintetis uji', rules={'interactions': aturan},
            active=True, reviewed_by=self.user)

    def test_interaksi_sesuai_aturan_dilaporkan(self):
        a = self.product(code='A-QA', ingredient='zat-a')
        b = self.product(code='B-QA', ingredient='zat-b')
        self._kebijakan([
            {'a': 'zat-a', 'b': 'zat-b', 'message': 'A dan B saling mempengaruhi (aturan uji).', 'blocking': False},
            {'a': 'zat-a', 'b': 'zat-c', 'message': 'A dan C dilarang (aturan uji).', 'blocking': True},
        ])
        temuan = evaluate_prescription(self._resep(self._draft(a, b)))
        interaksi = [t for t in temuan if t['code'].startswith('INTERACTION')]
        self.assertEqual(len(interaksi), 1)
        self.assertEqual(interaksi[0]['message'], 'A dan B saling mempengaruhi (aturan uji).')
        self.assertFalse(interaksi[0]['blocking'])
        self.assertTrue(interaksi[0]['requires_ack'])

    def test_interaksi_blocking_menahan(self):
        a = self.product(code='A-QA', ingredient='zat-a')
        c = self.product(code='C-QA', ingredient='zat-c')
        self._kebijakan([{'a': 'zat-a', 'b': 'zat-c', 'message': 'Dilarang (aturan uji).', 'blocking': True}])
        temuan = evaluate_prescription(self._resep(self._draft(a, c)))
        interaksi = [t for t in temuan if t['code'].startswith('INTERACTION')]
        self.assertTrue(interaksi and interaksi[0]['blocking'])

    def test_pasangan_tanpa_aturan_tidak_dilaporkan(self):
        a = self.product(code='A-QA', ingredient='zat-a')
        b = self.product(code='B-QA', ingredient='zat-b')
        self._kebijakan([{'a': 'zat-a', 'b': 'zat-x', 'message': 'Bukan pasangan ini.', 'blocking': False}])
        temuan = evaluate_prescription(self._resep(self._draft(a, b)))
        self.assertFalse([t for t in temuan if t['code'].startswith('INTERACTION')])

    def test_tanpa_aturan_ada_keterangan(self):
        apps.get_model('klinis', 'MedicationPolicy').objects.update(active=False)
        self.assertEqual(status_aturan_interaksi()['pesan'], PESAN_ATURAN_KOSONG)
        self.assertEqual(PESAN_ATURAN_KOSONG, 'Aturan interaksi obat belum diisi')
        self._kebijakan([])
        self.assertEqual(status_aturan_interaksi()['pesan'], PESAN_ATURAN_KOSONG)
        self._kebijakan([{'a': 'zat-a'}, 'bukan dict', {'a': 'x', 'b': 'y', 'message': '', 'blocking': False}])
        self.assertEqual(aturan_interaksi(), [])
        self._kebijakan([{'a': 'zat-a', 'b': 'zat-b', 'message': 'Sah.', 'blocking': False}])
        self.assertTrue(status_aturan_interaksi()['terisi'])
        self.assertEqual(status_aturan_interaksi()['pesan'], '')

    def test_total_resep_sama_dengan_tagihan(self):
        from pasien.services.igd_actions import perform_action
        from pasien.services.prescriptions import transition_prescription
        hasil = self._draft(self.product(code='A-QA', ingredient='zat-a'))
        rx = self._resep(hasil)
        self.visit.skrining_alergi_status = 'TIDAK_ADA'
        self.visit.save(update_fields=['skrining_alergi_status'])
        perform_action(self.visit.pk, self.user, 'prescription_submit',
                       {'prescription_id': rx.pk, 'acknowledgements': []}, hasil['version'], str(uuid4()))
        rx.refresh_from_db()
        self.user.profile.profesi = 'APOTEKER'
        self.user.profile.save(update_fields=['profesi'])
        transition_prescription(self.user, rx.pk, 'dispensing', rx.version, str(uuid4()))
        rx.refresh_from_db()
        transition_prescription(self.user, rx.pk, 'selesai', rx.version, str(uuid4()))
        ringkas = ringkasan_resep(self.visit)[0]
        tagihan = sum(b.subtotal for b in self.visit.billing.filter(sumber='FARMASI'))
        self.assertEqual(ringkas['total_tagihan'], tagihan)
        self.assertEqual(ringkas['total_resep'], ringkas['total_tagihan'])
        self.assertEqual(ringkas['baris'][0]['tarif_satuan'], Decimal('1000'))
        self.assertEqual(ringkas['total_tagihan'], Decimal('6000.00'))
        self.assertTrue(ringkas['baris'][0]['ditagih'])
        self.assertIsNotNone(ringkas['waktu_order'])
        self.assertIsNotNone(ringkas['waktu_serah_terima'])

    def test_resep_belum_selesai_belum_ditagih_dan_belum_diserahkan(self):
        self._draft(self.product(code='A-QA', ingredient='zat-a'))
        ringkas = ringkasan_resep(self.visit)[0]
        self.assertIsNone(ringkas['waktu_serah_terima'])
        self.assertEqual(ringkas['total_tagihan'], Decimal('0.00'))
        self.assertFalse(ringkas['baris'][0]['ditagih'])
