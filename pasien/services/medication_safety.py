from collections import Counter
from decimal import Decimal
from klinis.models import MedicationPolicy


def active_policy():
    return MedicationPolicy.objects.filter(active=True).order_by('-pk').first()


PESAN_ATURAN_KOSONG = 'Aturan interaksi obat belum diisi'


def aturan_interaksi(policy=None):
    """Aturan interaksi yang sah dari kebijakan aktif.

    Bentuk: ``[{"a": kode_zat, "b": kode_zat, "message": str, "blocking": bool}]``.
    Tidak ada aturan bawaan: baris yang bentuknya salah dilewati, bukan ditebak.
    """
    policy = policy or active_policy()
    mentah = (policy.rules or {}).get('interactions') if policy else None
    aturan = []
    for row in mentah if isinstance(mentah, list) else []:
        if (isinstance(row, dict) and isinstance(row.get('a'), str) and row['a'].strip()
                and isinstance(row.get('b'), str) and row['b'].strip()
                and isinstance(row.get('message'), str) and row['message'].strip()
                and isinstance(row.get('blocking', False), bool)):
            aturan.append({'a': row['a'].strip(), 'b': row['b'].strip(),
                           'message': row['message'].strip(), 'blocking': row.get('blocking', False)})
    return aturan


def status_aturan_interaksi(policy=None):
    """Keterangan untuk layar: aturan terisi atau belum diisi."""
    jumlah = len(aturan_interaksi(policy))
    return {'terisi': bool(jumlah), 'jumlah': jumlah,
            'pesan': '' if jumlah else PESAN_ATURAN_KOSONG}


def current_catalogue_risks(prescription):
    products={}
    for row in prescription.items.select_related('product__generik__kelas').prefetch_related('components__produk__generik__kelas'):
        for product in [row.product,*[part.produk for part in row.components.all()]]:
            if product:
                products[product.pk]={'id':product.pk,'flags':product.flags,
                    'active':bool(product.active and product.reviewed_by_id and product.source_version and product.generik.active and product.generik.kelas.active),
                    'pregnancy_class':product.pregnancy_class,
                    'ingredients':list(product.ingredients.order_by('ingredient_code').values('ingredient_code','strength','unit'))}
    return [products[pk] for pk in sorted(products)]


def evaluate_prescription(prescription, policy=None):
    policy=policy or active_policy()
    visit=prescription.kunjungan
    rows=list(prescription.items.select_related('product__generik__kelas').all())
    findings=[]; ingredients=[]; classes=[]; semua_zat=set()
    current={product['id']:product for product in current_catalogue_risks(prescription)}
    def add(code,message,blocking=False,review=False):
        if not any(r['code']==code and r['message']==message for r in findings):
            findings.append({'code':code,'message':message,'blocking':blocking,'requires_ack':review})
    allergies=list(visit.pasien.structured_allergies.filter(active=True))
    if (visit.skrining_alergi_status!='TIDAK_ADA' or visit.pasien.alergi_obat.strip() or visit.alergi_asesmen.strip()) and not allergies:
        add('ALLERGY_UNRESOLVED','Riwayat alergi belum dipetakan; tinjauan klinis diperlukan.',review=True)
    for row in rows:
        snap=row.product_snapshot
        component_snapshots=[part['product'] for part in snap.get('components',[])] if row.kind=='RACIKAN' else [snap]
        flags=set(snap.get('flags',[]))
        for source in component_snapshots:
            live=current.get(source.get('id'),{})
            if not live.get('active'):
                add('CATALOGUE_UNAVAILABLE','Produk/komponen tidak aktif atau belum dipetakan; tinjau resep.',blocking=True)
            signature=lambda items:{(item['ingredient_code'],Decimal(str(item['strength'])),item['unit']) for item in items}
            if signature(live.get('ingredients',[]))!=signature(source.get('ingredients',[])):
                add('CATALOGUE_CHANGED','Komposisi/kekuatan master berubah; simpan ulang draft setelah review.',blocking=True)
            flags.update(live.get('flags',[]))
        codes={part['ingredient_code'] for part in snap.get('ingredients',[])}
        for source in component_snapshots:
            semua_zat.update(part['ingredient_code'] for part in source.get('ingredients',[]))
        ingredients.extend(codes); cls=snap.get('class_code'); therapy_classes={source.get('class_code') for source in component_snapshots}
        classes.extend(therapy_classes)
        if any((a.ingredient_code and a.ingredient_code in codes) or
               (a.therapy_class_code and a.therapy_class_code in therapy_classes) for a in allergies):
            add('ALLERGY','Produk sesuai riwayat alergi terstruktur.',blocking=True)
        for flag in flags:
            if flag=='PPRA':
                add('PPRA','Produk memerlukan persetujuan PPRA.',blocking=True)
            else:
                add('RISK_'+flag,'Risiko produk: '+flag,review=True)
        if policy and any(source.get('kode') in policy.rules.get('ppra_products',[]) for source in component_snapshots):
            add('PPRA','Produk dibatasi kebijakan PPRA '+policy.version,blocking=True)
    for rule in aturan_interaksi(policy):
        if rule['a'] != rule['b'] and rule['a'] in semua_zat and rule['b'] in semua_zat:
            add('INTERACTION:'+':'.join(sorted((rule['a'],rule['b']))), rule['message'],
                blocking=rule['blocking'], review=not rule['blocking'])
    if any(n>1 for n in Counter(ingredients).values()):
        add('DUPLICATE_INGREDIENT','Zat aktif berulang pada resep ini.',review=True)
    if any(cls and n>1 for cls,n in Counter(classes).items()):
        add('THERAPY_OVERLAP','Kelas terapi berulang; verifikasi tujuan kombinasi.',review=True)
    # F3.3 (matriks §9a): status kehamilan/menyusui dari draft langkah 3.
    # AMBIGU-17(a): kelas kontraindikasi dibaca dari master terkini, bukan dari
    # snapshot resep, supaya resep yang dibuat sebelum kolom itu ada tetap
    # dievaluasi dengan pemetaan yang berlaku. Snapshot hanya dipakai bila
    # master belum memetakan produknya.
    from .pregnancy_safety import pregnancy_findings
    snapshots=[]
    for row in rows:
        snapshot=row.product_snapshot
        live_class=current.get(snapshot.get('id'),{}).get('pregnancy_class')
        if live_class:
            snapshot={**snapshot,'pregnancy_class':live_class}
        snapshots.append(snapshot)
    for finding in pregnancy_findings(visit, snapshots):
        add(finding['code'], finding['message'], blocking=finding['blocking'],
            review=finding['requires_ack'])
    return findings
