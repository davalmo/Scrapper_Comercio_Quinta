const map = L.map("map").setView([11.244, -74.214], 16);

L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19,
  attribution: "&copy; OpenStreetMap"
}).addTo(map);

const COLORES = {
  gastronomia: "#ef4444",
  retail: "#10b981",
  servicios: "#3b82f6",
  otro: "#6b7280"
};

const layers = {
  gastronomia: L.layerGroup().addTo(map),
  retail: L.layerGroup().addTo(map),
  servicios: L.layerGroup().addTo(map),
  otro: L.layerGroup().addTo(map)
};

let comercios = [];

function icono(cat) {
  return L.divIcon({
    className: "marker-pin",
    html: `<div style="background:${COLORES[cat] || COLORES.otro};
                       width:18px;height:18px;border-radius:50%;
                       border:2px solid white;box-shadow:0 0 4px rgba(0,0,0,.4);"></div>`,
    iconSize: [18, 18],
    iconAnchor: [9, 9]
  });
}

function popupHtml(c) {
  return `
    <div class="popup-nombre">${c.nombre}</div>
    <div class="popup-direccion">${c.direccion || ""}</div>
    <div class="popup-coords">${c.latitud.toFixed(6)}, ${c.longitud.toFixed(6)}</div>
    ${c.telefono ? `<div>📞 ${c.telefono}</div>` : ""}
    ${c.horario ? `<div class="popup-horario">🕐 ${c.horario}</div>` : ""}
    ${c.sitio_web ? `<div><a href="${c.sitio_web}" target="_blank" rel="noopener">sitio web</a></div>` : ""}
    <div class="popup-links">
      <a href="${c.url_google_maps}" target="_blank" rel="noopener">Google Maps</a> ·
      <a href="${c.url_foursquare}" target="_blank" rel="noopener">Foursquare</a> ·
      <a href="${c.url_openstreetmap}" target="_blank" rel="noopener">OSM</a>
    </div>
  `;
}

function pintar() {
  Object.values(layers).forEach(l => l.clearLayers());
  comercios.forEach(c => {
    const cat = COLORES[c.categoria] ? c.categoria : "otro";
    const m = L.marker([c.latitud, c.longitud], { icon: icono(cat) })
      .bindPopup(popupHtml(c));
    layers[cat].addLayer(m);
  });
  document.getElementById("contador").textContent =
    `${comercios.length} comercios`;
}

document.querySelectorAll('#filtros input[type=checkbox]').forEach(chk => {
  chk.addEventListener("change", () => {
    const cat = chk.dataset.cat;
    if (chk.checked) layers[cat].addTo(map);
    else map.removeLayer(layers[cat]);
  });
});

fetch("/api/comercios")
  .then(r => r.json())
  .then(data => { comercios = data; pintar(); });
