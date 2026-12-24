/* Grafik bulanan dasbor kapasitas. Data dari json_script; tabel di halaman tetap sumber lengkap.
 * Bila Chart.js tidak termuat, bingkai grafik tetap tersembunyi. */
(function () {
    'use strict';

    var sumber = document.getElementById('data-grafik-kapasitas');
    if (!sumber || !window.Chart) { return; }
    var data = JSON.parse(sumber.textContent);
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
})();
