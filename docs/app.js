/* Simulador de crecida del río Paraguay en Asunción.
   Lee datos/indice.json y datos/umbral.png (umbral de conexión en decímetros sobre el cauce, 255 = no se alcanza). */
(function () {
  "use strict";

  var fmt = new Intl.NumberFormat("es-PY");
  var fmtM = function (v) { return v.toFixed(2).replace(".", ","); };
  var $ = function (id) { return document.getElementById(id); };

  var datos, umbral, ancho, alto, limites, s0, paso;
  var mapa, capaAgua, capaObs, capaBarrios, capaPuntos, fondoOsm, fondoS2;
  var lienzo = document.createElement("canvas");
  var altura = parseFloat($("altura").value);

  // ---------- utilidades ----------
  function limiteDm(h) { return Math.round((h - s0) / paso); }
  function contar(unidad, h) {
    var lim = limiteDm(h), n = 0, u = unidad.umbrales;
    for (var k in u) if (+k <= lim) n += u[k];
    return n;
  }
  function total(h) {
    var n = 0;
    for (var i = 0; i < datos.unidades.length; i++) n += contar(datos.unidades[i], h);
    return n;
  }
  function cargarImagen(src) {
    return new Promise(function (ok, mal) {
      var im = new Image(); im.onload = function () { ok(im); }; im.onerror = mal; im.src = src;
    });
  }
  function boundsLeaflet() { return [[limites[1], limites[0]], [limites[3], limites[2]]]; }

  // ---------- capa de agua simulada ----------
  function pintarAgua() {
    var lim = limiteDm(altura);
    var ctx = lienzo.getContext("2d");
    var img = ctx.createImageData(ancho, alto), px = img.data;
    for (var i = 0; i < umbral.length; i++) {
      var v = umbral[i];
      if (v === 255 || v > lim) continue;
      var prof = Math.min((lim - v) / 20, 1);          // 0..2 m de profundidad aproximada
      var j = i * 4;
      px[j] = 156 - 125 * prof; px[j + 1] = 200 - 105 * prof; px[j + 2] = 255 - 46 * prof; px[j + 3] = 175 + 50 * prof;
    }
    ctx.putImageData(img, 0, 0);
    capaAgua.setUrl(lienzo.toDataURL());
  }

  // ---------- capa de edificaciones (canvas propio) ----------
  var CapaPuntos = L.Layer.extend({
    onAdd: function (m) {
      this._m = m;
      this._c = L.DomUtil.create("canvas", "leaflet-zoom-hide");
      m.getPanes().overlayPane.appendChild(this._c);
      m.on("moveend zoomend resize", this.dibujar, this);
      this.dibujar();
    },
    onRemove: function (m) {
      L.DomUtil.remove(this._c);
      m.off("moveend zoomend resize", this.dibujar, this);
    },
    dibujar: function () {
      var m = this._m, c = this._c, t = m.getSize();
      var esq = m.containerPointToLayerPoint([0, 0]);
      L.DomUtil.setPosition(c, esq);
      c.width = t.x; c.height = t.y;
      var ctx = c.getContext("2d");
      ctx.clearRect(0, 0, t.x, t.y);
      if (m.getZoom() < 14) return;
      var lim = limiteDm(altura), filas = datos.puntos.filas, b = m.getBounds().pad(0.05);
      var r = m.getZoom() >= 16 ? 4 : 2.8;
      ctx.fillStyle = "#e2342b"; ctx.strokeStyle = "#ffffff"; ctx.lineWidth = 1.2;
      for (var i = 0; i < filas.length; i++) {
        var f = filas[i];
        if (f[2] > lim) break;                          // filas ordenadas por umbral
        if (!b.contains([f[1], f[0]])) continue;
        var p = m.latLngToContainerPoint([f[1], f[0]]);
        ctx.beginPath(); ctx.arc(p.x, p.y, r, 0, 6.2832); ctx.fill(); ctx.stroke();
      }
    }
  });

  // ---------- panel ----------
  function actualizar() {
    $("altura-txt").textContent = fmtM(altura);
    $("n-edif").textContent = fmt.format(total(altura));
    $("n-min").textContent = fmt.format(total(altura - 1));
    $("n-max").textContent = fmt.format(total(altura + 1));

    var nota = "";
    document.querySelectorAll(".chip").forEach(function (b) {
      var activo = Math.abs(+b.dataset.h - altura) < 0.001;
      b.classList.toggle("activo", activo);
      if (activo) nota = b.dataset.nota;
    });
    $("escenario-nota").textContent = nota;

    var orden = datos.unidades.map(function (u, i) { return { u: u, i: i, n: contar(u, altura) }; })
      .filter(function (x) { return x.n > 0; })
      .sort(function (a, b) { return b.n - a.n; }).slice(0, 12);
    var ol = $("lista-barrios"); ol.innerHTML = "";
    if (!orden.length) {
      var li = document.createElement("li"); li.className = "vacio";
      li.textContent = "Ninguna edificación alcanzada a esta altura."; ol.appendChild(li);
    }
    orden.forEach(function (x) {
      var li = document.createElement("li");
      li.innerHTML = '<span class="nom"></span><span class="n"></span>';
      li.querySelector(".nom").textContent = x.u.nombre;
      li.querySelector(".n").textContent = fmt.format(x.n);
      li.title = x.u.tipo === "barrio" ? "Barrio · " + fmt.format(x.u.total) + " edificaciones en total" : fmt.format(x.u.total) + " edificaciones en total";
      li.addEventListener("click", function () { irAUnidad(x.i); });
      ol.appendChild(li);
    });

    if (mapa.hasLayer(capaAgua)) pintarAgua();
    if (mapa.hasLayer(capaPuntos)) capaPuntos.dibujar();
    var u = new URL(location.href); u.searchParams.set("h", altura.toFixed(2));
    history.replaceState(null, "", u);
  }

  function irAUnidad(i) {
    var un = datos.unidades[i], lim = limiteDm(altura), pts = [];
    datos.puntos.filas.forEach(function (f) { if (f[3] === i && f[2] <= lim) pts.push([f[1], f[0]]); });
    if (pts.length) mapa.fitBounds(L.latLngBounds(pts).pad(0.3), { maxZoom: 16 });
    else if (un.anillos.length) mapa.fitBounds(L.polygon(un.anillos.map(function (a) { return a.map(function (p) { return [p[1], p[0]]; }); })).getBounds());
  }

  function fijarAltura(h) {
    altura = Math.max(3.5, Math.min(10.5, h));
    $("altura").value = altura;
    actualizar();
  }

  // ---------- consulta de un punto ----------
  function consultar(e) {
    var ll = e.latlng;
    var c = Math.floor((ll.lng - limites[0]) / (limites[2] - limites[0]) * ancho);
    var r = Math.floor((limites[3] - ll.lat) / (limites[3] - limites[1]) * alto);
    var html;
    if (c < 0 || r < 0 || c >= ancho || r >= alto) {
      html = "Fuera de la zona simulada.";
    } else {
      var v = umbral[r * ancho + c];
      var h = s0 + v * paso;
      if (v === 255 || h > 10.5) html = "Según el modelo, este punto <b>no se inunda</b> ni con el río a 10,5 m.";
      else if (v === 0) html = "Este punto es parte del cauce del río.";
      else html = "Según el modelo, el agua llega a este punto cuando el río alcanza <b>" + fmtM(h) +
        " m</b> en el Puerto de Asunción (margen ±1 m: " + fmtM(h - 1) + " a " + fmtM(h + 1) + " m)." +
        (h <= altura ? "<br>Con " + fmtM(altura) + " m quedaría bajo agua." : "<br>Con " + fmtM(altura) + " m quedaría seco.");
    }
    L.popup({ className: "popup", maxWidth: 260 }).setLatLng(ll).setContent(html).openOn(mapa);
  }

  // ---------- inicio ----------
  function iniciar() {
    limites = datos.limites; s0 = datos.modelo.s0_m; paso = datos.raster.paso_m;
    ancho = datos.raster.ancho; alto = datos.raster.alto;
    lienzo.width = ancho; lienzo.height = alto;

    $("f1").textContent = Math.round(datos.modelo.f1 * 100) + " %";
    $("s0").textContent = fmtM(s0);
    $("n-total").textContent = fmt.format(datos.modelo.edificaciones_total);
    $("generado").textContent = datos.generado;

    mapa = L.map("mapa", { zoomControl: true, minZoom: 10, maxZoom: 18, maxBounds: L.latLngBounds(boundsLeaflet()).pad(0.5) })
      .fitBounds([[-25.36, -57.70], [-25.20, -57.52]]);
    fondoOsm = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19, attribution: '© <a href="https://www.openstreetmap.org/copyright">colaboradores de OpenStreetMap</a>'
    }).addTo(mapa);
    fondoS2 = L.imageOverlay(datos.imagen.s2, boundsLeaflet(), { attribution: "Sentinel-2 13-dic-2026 (Copernicus)" });
    capaAgua = L.imageOverlay(lienzo.toDataURL(), boundsLeaflet(), { opacity: 0.85, attribution: "Simulación: Copernicus GLO-30" }).addTo(mapa);
    capaObs = L.imageOverlay(datos.imagen.agua_color, boundsLeaflet(), { opacity: 0.9 });
    capaPuntos = new CapaPuntos().addTo(mapa);
    capaBarrios = L.layerGroup(datos.unidades.filter(function (u) { return u.tipo === "barrio"; }).map(function (u) {
      return L.polygon(u.anillos.map(function (a) { return a.map(function (p) { return [p[1], p[0]]; }); }),
        { color: "#444", weight: 1, fill: false, interactive: false }).bindTooltip(u.nombre, { sticky: true });
    }));
    mapa.attributionControl.addAttribution("Edificaciones: Overture Maps");

    document.querySelectorAll('input[name="fondo"]').forEach(function (r) {
      r.addEventListener("change", function () {
        if (r.value === "s2") { mapa.removeLayer(fondoOsm); fondoS2.addTo(mapa); fondoS2.bringToBack(); }
        else { mapa.removeLayer(fondoS2); fondoOsm.addTo(mapa); }
      });
    });
    function alternar(id, capa, alActivar) {
      $(id).addEventListener("change", function (e) {
        if (e.target.checked) { capa.addTo(mapa); if (alActivar) alActivar(); } else mapa.removeLayer(capa);
      });
    }
    alternar("ver-agua", capaAgua, pintarAgua);
    alternar("ver-edif", capaPuntos);
    alternar("ver-obs", capaObs);
    alternar("ver-barrios", capaBarrios);

    var chips = $("escenarios");
    datos.escenarios.forEach(function (e) {
      var b = document.createElement("button");
      b.type = "button"; b.className = "chip" + (e.actual ? " actual" : "");
      b.dataset.h = e.altura_m; b.dataset.nota = e.nota;
      b.innerHTML = "<b></b> "; b.querySelector("b").textContent = fmtM(e.altura_m);
      b.appendChild(document.createTextNode(e.nombre));
      b.addEventListener("click", function () { fijarAltura(e.altura_m); });
      chips.appendChild(b);
    });

    var espera;
    $("altura").addEventListener("input", function (e) {
      altura = parseFloat(e.target.value);
      $("altura-txt").textContent = fmtM(altura);
      clearTimeout(espera); espera = setTimeout(actualizar, 40);
    });
    mapa.on("click", consultar);
    $("btn-info").addEventListener("click", function () { $("info").showModal(); });
    $("btn-ubicacion").addEventListener("click", function () {
      if (!navigator.geolocation) return;
      navigator.geolocation.getCurrentPosition(function (p) {
        var ll = L.latLng(p.coords.latitude, p.coords.longitude);
        mapa.setView(ll, 16); L.circleMarker(ll, { radius: 7, color: "#fff", weight: 2, fillColor: "#0a7d32", fillOpacity: 1 }).addTo(mapa);
        consultar({ latlng: ll });
      }, function () { alert("No se pudo obtener tu ubicación."); }, { enableHighAccuracy: true, timeout: 10000 });
    });

    var q = new URLSearchParams(location.search);
    var v = (q.get("v") || "").split(",").map(parseFloat);
    if (v.length === 3 && v.every(isFinite)) mapa.setView([v[0], v[1]], v[2]);
    if (q.get("fondo") === "s2") document.querySelector('input[name="fondo"][value="s2"]').click();
    var h = parseFloat(q.get("h"));
    var actual = datos.escenarios.filter(function (e) { return e.actual; })[0];
    fijarAltura(isFinite(h) ? h : (actual ? actual.altura_m : 6));
  }

  Promise.all([
    fetch("datos/indice.json").then(function (r) { return r.json(); }),
    cargarImagen("datos/umbral.png"),
    cargarImagen("datos/agua_13dic.png")
  ]).then(function (res) {
    datos = res[0];
    var c = document.createElement("canvas"); c.width = res[1].width; c.height = res[1].height;
    var ctx = c.getContext("2d"); ctx.drawImage(res[1], 0, 0);
    var rgba = ctx.getImageData(0, 0, c.width, c.height).data;
    umbral = new Uint8Array(c.width * c.height);
    for (var i = 0; i < umbral.length; i++) umbral[i] = rgba[i * 4];

    // agua observada: blanco -> magenta semitransparente
    var o = document.createElement("canvas"); o.width = res[2].width; o.height = res[2].height;
    var octx = o.getContext("2d"); octx.drawImage(res[2], 0, 0);
    var od = octx.getImageData(0, 0, o.width, o.height);
    for (var j = 0; j < od.data.length; j += 4) {
      var agua = od.data[j] > 127;
      od.data[j] = 214; od.data[j + 1] = 40; od.data[j + 2] = 160; od.data[j + 3] = agua ? 170 : 0;
    }
    octx.putImageData(od, 0, 0);
    datos.imagen.agua_color = o.toDataURL();
    iniciar();
  }).catch(function (err) {
    console.error(err);
    $("n-edif").textContent = "Error al cargar los datos";
  });
})();
