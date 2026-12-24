/* Grafik dasbor kapasitas dan analisis Tahap 3. Data dari json_script; tabel di halaman tetap
 * sumber lengkap. Bila Chart.js tidak termuat, bingkai grafik tetap tersembunyi. */
(function () {
    'use strict';

    if (!window.Chart) { return; }
    function bacaData(id) {
        var el = document.getElementById(id);
        return el ? JSON.parse(el.textContent) : null;
    }
    var data = bacaData('data-grafik-kapasitas') || { grafik: [] };
    var tanpaGerak = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    var GARIS_PITA = '#6B7280';

    function angka(nilai) {
        return Number(nilai).toLocaleString('id-ID', { maximumFractionDigits: 2 });
    }

    /* Area pita Depkes di belakang data, dengan tepi putus-putus agar terlihat di atas putih. */
    function pitaDepkes(pita, warna) {
        return {
            id: 'pitaDepkes',
            beforeDatasetsDraw: function (chart) {
                var area = chart.chartArea, y = chart.scales.y, ctx = chart.ctx;
                var atas = y.getPixelForValue(pita[1]), bawah = y.getPixelForValue(pita[0]);
                ctx.save();
                ctx.fillStyle = warna;
                ctx.fillRect(area.left, atas, area.right - area.left, bawah - atas);
                ctx.strokeStyle = GARIS_PITA;
                ctx.lineWidth = 1;
                ctx.setLineDash([6, 4]);
                [atas, bawah].forEach(function (garis) {
                    ctx.beginPath();
                    ctx.moveTo(area.left, garis);
                    ctx.lineTo(area.right, garis);
                    ctx.stroke();
                });
                ctx.restore();
            }
        };
    }

    data.grafik.forEach(function (g) {
        var kanvas = document.querySelector('canvas[data-grafik="' + g.kunci + '"]');
        if (!kanvas) { return; }
        var gaya = getComputedStyle(kanvas);
        var navy = gaya.getPropertyValue('--pmkp-navy').trim();
        /* Jumlah dan frekuensi sebagai batang; rasio berpita sebagai garis. */
        var garis = Boolean(g.pita);
        var satuan = g.satuan ? (g.satuan === '%' ? '%' : ' ' + g.satuan) : '';
        kanvas.parentElement.hidden = false;
        new window.Chart(kanvas, {
            type: garis ? 'line' : 'bar',
            data: {
                labels: data.label,
                datasets: [{
                    data: g.nilai,
                    borderColor: navy,
                    backgroundColor: navy,
                    borderWidth: garis ? 2 : 0,
                    pointRadius: 4,
                    pointHoverRadius: 6,
                    spanGaps: false,
                    maxBarThickness: 24,
                    borderRadius: 4
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                animation: tanpaGerak ? false : {},
                interaction: { mode: 'index', intersect: false },
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        displayColors: false,
                        callbacks: {
                            title: function (butir) {
                                var i = butir[0].dataIndex;
                                return data.label[i] + (data.catatan[i] ? ' ' + data.catatan[i] : '');
                            },
                            label: function (butir) { return angka(butir.parsed.y) + satuan; }
                        }
                    }
                },
                scales: {
                    x: { grid: { display: false } },
                    y: {
                        beginAtZero: true,
                        suggestedMax: g.pita ? g.pita[1] * 1.15 : undefined,
                        ticks: {
                            precision: g.kunci === 'tt' || g.kunci === 'volume_kunjungan' ? 0 : undefined,
                            callback: angka
                        }
                    }
                }
            },
            plugins: g.pita ? [pitaDepkes(g.pita, gaya.getPropertyValue('--pmkp-kuning-muda').trim())] : []
        });
    });

    /* Tahap 3: run chart, p-chart, histogram, Pareto. Garis median dan batas dibedakan oleh pola
     * putus-putus, titik yang ditandai oleh bentuk segitiga; warna bukan satu-satunya pembeda. */
    var MERAH = '#B91C1C';

    function seriGrafik(g, s, navy) {
        var garis = (s.tipe || (g.jenis ? 'bar' : 'line')) === 'line';
        var set = {
            type: garis ? 'line' : 'bar',
            label: s.nama,
            data: s.data,
            borderColor: navy,
            backgroundColor: navy,
            borderWidth: garis ? 2 : 0,
            spanGaps: false,
            maxBarThickness: 32,
            borderRadius: 4,
            order: garis ? 0 : 1
        };
        if (s.gaya) {
            set.borderColor = set.backgroundColor = s.gaya === 'batas' ? MERAH : GARIS_PITA;
            set.borderDash = s.gaya === 'batas' ? [6, 4] : [2, 3];
            /* Tanda garis per bulan: batas tetap tampak pada bulan yang terpencil. */
            set.pointStyle = 'line';
            set.pointRadius = function (ctx) {
                var i = ctx.dataIndex;
                return s.data[i - 1] == null && s.data[i + 1] == null ? 8 : 0;
            };
            set.pointBorderWidth = 2;
            set.stepped = s.gaya === 'batas' ? 'middle' : false;
        } else if (garis) {
            var ditandai = function (ctx) { return (s.tanda || []).indexOf(ctx.dataIndex) !== -1; };
            set.pointStyle = function (ctx) { return ditandai(ctx) ? 'triangle' : 'circle'; };
            set.pointRadius = function (ctx) { return ditandai(ctx) ? 8 : 4; };
            set.pointBackgroundColor = function (ctx) { return ditandai(ctx) ? MERAH : navy; };
            set.pointBorderColor = function (ctx) { return ditandai(ctx) ? MERAH : navy; };
        }
        if (g.jenis === 'pareto' && garis) {
            set.borderColor = set.backgroundColor = GARIS_PITA;
            set.pointBackgroundColor = set.pointBorderColor = GARIS_PITA;
        }
        return set;
    }

    var analisis = bacaData('data-grafik-analisis') || { grafik: [] };
    analisis.grafik.forEach(function (g) {
        var kanvas = document.querySelector('canvas[data-grafik="' + g.kunci + '"]');
        if (!kanvas) { return; }
        var navy = getComputedStyle(kanvas).getPropertyValue('--pmkp-navy').trim();
        var satuan = g.satuan ? (g.satuan === '%' ? '%' : ' ' + g.satuan) : '';
        var skala = {
            x: { grid: { display: false } },
            y: { beginAtZero: true, ticks: { callback: angka } }
        };
        if (g.jenis) { skala.y.ticks.precision = 0; }
        if (g.jenis === 'pareto') {
            /* Sumbu kanan hanya menuliskan ulang skala kiri sebagai persen dari total. */
            skala.y.max = g.total;
            skala.persen = {
                position: 'right', min: 0, max: 100, grid: { display: false },
                ticks: { callback: function (v) { return v + '%'; } }
            };
        }
        kanvas.parentElement.hidden = false;
        new window.Chart(kanvas, {
            data: {
                labels: g.label,
                datasets: g.seri.map(function (s) { return seriGrafik(g, s, navy); })
            },
            type: g.jenis ? 'bar' : 'line',
            options: {
                responsive: true,
                maintainAspectRatio: false,
                animation: tanpaGerak ? false : {},
                interaction: { mode: 'index', intersect: false },
                plugins: {
                    legend: { display: g.seri.length > 1, labels: { usePointStyle: true } },
                    tooltip: {
                        callbacks: {
                            title: function (butir) {
                                var i = butir[0].dataIndex;
                                var catatan = g.catatan && g.catatan[i];
                                return g.label[i] + (catatan ? ' ' + catatan : '');
                            },
                            label: function (butir) {
                                return butir.dataset.label + ': ' + angka(butir.parsed.y) + satuan;
                            }
                        }
                    }
                },
                scales: skala
            }
        });
    });
})();
