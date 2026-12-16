// Règle UCP : 5 éléments ou moins -> graphique circulaire ; plus de 5 -> histogramme horizontal trié.
// Les éléments à zéro ne comptent pas. Même règle que static/js/graphiques.js (écrans Django).
import { Chart as ChartJS, ArcElement, BarElement, CategoryScale, LinearScale, Tooltip, Legend } from "chart.js";
import { Bar, Doughnut } from "react-chartjs-2";
import { PALETTE } from "../format.js";

ChartJS.register(ArcElement, BarElement, CategoryScale, LinearScale, Tooltip, Legend);

const fmt = (v, unite) =>
  unite === "USD" ? v.toLocaleString("fr-FR", { maximumFractionDigits: 0 }) + " USD"
    : v.toLocaleString("fr-FR", { maximumFractionDigits: 1 }) + (unite ? " " + unite : "");

const etiquettesParts = {
  id: "etiquettesParts",
  afterDatasetsDraw(chart) {
    const { ctx } = chart, data = chart.data.datasets[0].data, total = data.reduce((a, b) => a + b, 0);
    ctx.save(); ctx.font = "600 12px system-ui, sans-serif"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
    chart.getDatasetMeta(0).data.forEach((arc, i) => {
      const part = data[i] / total; if (part < 0.06) return;
      const p = arc.tooltipPosition(), t = Math.round(part * 100) + " %";
      ctx.fillStyle = "#fff"; ctx.strokeStyle = "rgba(0,0,0,.35)"; ctx.lineWidth = 3;
      ctx.strokeText(t, p.x, p.y); ctx.fillText(t, p.x, p.y);
    });
    ctx.restore();
  },
};

const etiquettesBarres = {
  id: "etiquettesBarres",
  afterDatasetsDraw(chart, _, opts) {
    const { ctx } = chart; ctx.save();
    ctx.font = "12px system-ui, sans-serif"; ctx.fillStyle = "#191919"; ctx.textBaseline = "middle";
    chart.getDatasetMeta(0).data.forEach((bar, i) => ctx.fillText(fmt(chart.data.datasets[0].data[i], opts.unite), bar.x + 6, bar.y));
    ctx.restore();
  },
};

export default function Repartition({ libelles, valeurs, unite = "", hauteur = 240, label }) {
  const el = libelles.map((l, i) => ({ l, v: Number(valeurs[i]) || 0 })).filter((x) => x.v > 0);
  if (!el.length) return <p className="small text-muted">Aucune donnée.</p>;
  const total = el.reduce((a, x) => a + x.v, 0);
  const bulle = (v, l) => `${l} : ${fmt(v, unite)} (${Math.round((v / total) * 100)} %)`;
  if (el.length <= 5) {
    const data = { labels: el.map((x) => x.l), datasets: [{ data: el.map((x) => x.v), backgroundColor: PALETTE.slice(0, el.length), borderColor: "#fff", borderWidth: 2 }] };
    const options = {
      maintainAspectRatio: false, cutout: "50%",
      plugins: {
        legend: { position: "right", labels: { boxWidth: 12, color: "#191919",
          generateLabels: (ch) => ch.data.labels.map((l, i) => ({ text: `${l} — ${fmt(ch.data.datasets[0].data[i], unite)}`, fillStyle: PALETTE[i], strokeStyle: PALETTE[i], index: i })) } },
        tooltip: { callbacks: { label: (c) => bulle(c.parsed, c.label) } },
      },
    };
    return <div style={{ height: hauteur }}><Doughnut data={data} options={options} plugins={[etiquettesParts]} aria-label={label} role="img" /></div>;
  }
  el.sort((a, b) => b.v - a.v);
  const data = { labels: el.map((x) => (x.l.length > 40 ? x.l.slice(0, 39) + "…" : x.l)), datasets: [{ data: el.map((x) => x.v), backgroundColor: PALETTE[0], borderRadius: 4, barPercentage: 0.75 }] };
  const options = {
    indexAxis: "y", maintainAspectRatio: false, layout: { padding: { right: 80 } },
    scales: { x: { beginAtZero: true, grid: { color: "#eee" }, ticks: { color: "#666", callback: (v) => Number(v).toLocaleString("fr-FR") } }, y: { grid: { display: false }, ticks: { color: "#191919" } } },
    plugins: { legend: { display: false }, etiquettesBarres: { unite },
      tooltip: { callbacks: { title: (it) => el[it[0].dataIndex].l, label: (c) => bulle(c.parsed.x, el[c.dataIndex].l) } } },
  };
  return <div style={{ height: Math.max(160, el.length * 28 + 40) }}><Bar data={data} options={options} plugins={[etiquettesBarres]} aria-label={label} role="img" /></div>;
}
