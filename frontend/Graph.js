// Tekent de grafiek met Chart.js: CT-metingen (zwart), nieuwste voorspelling (groen)
// en eerdere voorspellingen (lichtgrijs).

// Eén voorspellijn: start bij de CT-meting waarop hij is gebaseerd en loopt door.
function forecastLine(report, toWeek) {
  const scan = report.measurements.at(-1);
  return [scan, ...report.treatment_optimization.trajectory]
    .map(point => ({x: toWeek(point.day), y: point.sld_mm}));
}

function dataset(label, data, color, extra = {}) {
  return {label, data, borderColor: color, backgroundColor: color,
    borderWidth: 3, pointRadius: 0, pointHoverRadius: 5, ...extra};
}

function drawChart(data, toWeek) {
  const latest = data.latest_forecast;
  const measured = (latest.all_measurements || latest.measurements).map(point => ({x: toWeek(point.day), y: point.sld_mm}));
  const earlier = data.forecast_history.map(report =>
    dataset('Eerdere voorspellingen', forecastLine(report, toWeek), '#c9ced6', {borderWidth: 2, order: 3}));

  const canvas = document.getElementById('grafiek');
  Chart.getChart(canvas)?.destroy();

  new Chart(canvas, {
    type: 'line',
    data: {datasets: [
      dataset('Gemeten tumorverloop (CT-scans)', measured, '#222222', {pointRadius: 5, order: 1}),
      dataset('Nieuwste voorspelling', forecastLine(latest, toWeek), '#16a34a', {order: 2}),
      ...earlier
    ]},
    options: {
      responsive: true,
      maintainAspectRatio: false,
      parsing: false,
      interaction: {mode: 'nearest', intersect: false},
      scales: {
        x: {type: 'linear', min: 0, title: {display: true, text: 'Tijd (weken)'}},
        y: {min: 0, title: {display: true, text: 'Tumorgrootte SLD (mm)'}}
      },
      plugins: {
        // Alle grijze lijnen delen één vermelding in de legenda.
        legend: {
          labels: {filter: (item, chart) =>
            chart.datasets.findIndex(set => set.label === item.text) === item.datasetIndex},
          onClick: () => {}
        },
        tooltip: {callbacks: {
          title: items => items.length ? `Week ${items[0].parsed.x.toFixed(1)}` : '',
          label: item => `${item.dataset.label}: ${item.parsed.y.toFixed(1)} mm`
        }}
      }
    }
  });
}
