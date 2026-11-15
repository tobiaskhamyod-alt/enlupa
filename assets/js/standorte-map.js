// Enlupa — Standortkarte mit Pinnadeln (Leaflet + OpenStreetMap, kein API-Key).
// Die Stationen stehen als Liste im HTML (data-lat / data-lng je Eintrag); dieses
// Skript baut daraus die Pins. Ohne JavaScript bleibt die Adressliste mit den
// Routen-Links stehen. Leaflet wird erst geladen, wenn die Karte in Sichtweite kommt.
(function () {
  var roots = document.querySelectorAll("[data-st-map]");
  if (!roots.length) return;

  var LEAFLET_SRC = "assets/js/vendor/leaflet/leaflet.js";
  var TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
  var ATTRIBUTION = '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>-Mitwirkende';
  var PIN_BODY = '<path class="st-pin__body" d="M15 1.5C7.8 1.5 2 7.2 2 14.2 2 23.4 15 36.5 15 36.5S28 23.4 28 14.2C28 7.2 22.2 1.5 15 1.5z"/>';
  var PIN =
    '<svg viewBox="0 0 30 38" aria-hidden="true">' + PIN_BODY +
      '<path class="st-pin__bolt" transform="translate(5.4 4.4) scale(.8)" d="M13 4 5 13.5h5.2L9 20l8-9.5h-5.2L13 4z"/>' +
    '</svg>';
  // Liegen Pins in der aktuellen Zoomstufe näher als GROUP_PX beieinander (die
  // Stationen stehen teils nur ein paar Meter auseinander), werden sie zu einem
  // Sammel-Pin mit Anzahl zusammengefasst; ein Klick darauf zoomt die Gruppe auf.
  var GROUP_PX = 14;
  function groupPin(n) {
    return '<svg viewBox="0 0 30 38" aria-hidden="true">' + PIN_BODY +
      '<text class="st-pin__num" x="15" y="19.2" text-anchor="middle">' + n + '</text></svg>';
  }

  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var leafletLoading = null;

  function loadLeaflet() {
    if (window.L) return Promise.resolve();
    if (!leafletLoading) {
      leafletLoading = new Promise(function (resolve, reject) {
        var s = document.createElement("script");
        s.src = LEAFLET_SRC;
        s.onload = resolve;
        s.onerror = reject;
        document.head.appendChild(s);
      });
    }
    return leafletLoading;
  }

  function popupContent(st) {
    var box = document.createElement("div");
    box.className = "st-popup";
    var name = document.createElement("strong");
    name.textContent = st.name;
    var addr = document.createElement("span");
    addr.textContent = st.address;
    box.appendChild(name);
    box.appendChild(addr);
    if (st.route) {
      var a = document.createElement("a");
      a.href = st.route;
      a.target = "_blank";
      a.rel = "noopener";
      a.textContent = "Route in Google Maps";
      box.appendChild(a);
    }
    return box;
  }

  function build(root) {
    var L = window.L;
    var canvas = root.querySelector(".map-combined__canvas");
    var items = Array.prototype.slice.call(root.querySelectorAll("[data-lat][data-lng]"));
    if (!canvas || !items.length) return;

    var stations = items.map(function (el) {
      var route = el.querySelector("a[href]");
      var addr = el.querySelector("p");
      var pick = el.querySelector(".map-combined__pick");
      return {
        el: el,
        pick: pick,
        name: (pick || el.querySelector("h3")).textContent.trim(),
        address: addr ? addr.textContent.trim() : "",
        route: route ? route.href : "",
        latlng: L.latLng(parseFloat(el.getAttribute("data-lat")), parseFloat(el.getAttribute("data-lng")))
      };
    });

    var map = L.map(canvas, {
      scrollWheelZoom: false,          // Seite scrollt normal weiter; Zoom per Rad erst nach Klick in die Karte
      dragging: !L.Browser.mobile,     // am Handy: ein Finger scrollt die Seite, zwei Finger bewegen die Karte
      zoomControl: true,
      attributionControl: true
    });
    map.attributionControl.setPrefix('<a href="https://leafletjs.com" target="_blank" rel="noopener">Leaflet</a>');
    L.tileLayer(TILES, { maxZoom: 19, attribution: ATTRIBUTION }).addTo(map);

    var bounds = L.latLngBounds(stations.map(function (s) { return s.latlng; }));
    function showAll(animate) {
      map.fitBounds(bounds, {
        paddingTopLeft: [40, 60], paddingBottomRight: [40, 30],
        maxZoom: 17, animate: !!animate && !reduce
      });
    }

    var active = -1;
    var pending = -1;   // Station, deren Popup nach dem Hinfliegen geöffnet werden soll
    function setActive(i) {
      active = i;
      stations.forEach(function (s, n) {
        var on = n === i;
        s.el.classList.toggle("is-active", on);
        if (s.pick) s.pick.setAttribute("aria-pressed", on ? "true" : "false");
        var pin = s.marker.getElement();
        if (pin) pin.classList.toggle("is-active", on);
        s.marker.setZIndexOffset(on ? 1000 : 0);
      });
    }

    var groupLayer = L.layerGroup().addTo(map);
    function regroup() {
      groupLayer.clearLayers();
      var pts = stations.map(function (s) { return map.latLngToLayerPoint(s.latlng); });
      var seen = [];
      stations.forEach(function (s, i) {
        if (seen[i]) return;
        var group = [i];
        seen[i] = true;
        for (var k = 0; k < group.length; k++) {
          for (var j = 0; j < stations.length; j++) {
            if (!seen[j] && pts[group[k]].distanceTo(pts[j]) < GROUP_PX) { seen[j] = true; group.push(j); }
          }
        }
        if (group.length === 1) {
          if (!map.hasLayer(s.marker)) s.marker.addTo(map);
          return;
        }
        var members = group.map(function (n) { return stations[n]; });
        var memberBounds = L.latLngBounds(members.map(function (m) { return m.latlng; }));
        members.forEach(function (m) { if (map.hasLayer(m.marker)) m.marker.remove(); });
        L.marker(memberBounds.getCenter(), {
          icon: L.divIcon({ className: "st-pin st-pin--group", html: groupPin(group.length), iconSize: [30, 38], iconAnchor: [15, 37] }),
          title: group.length + " Stationen: " + members.map(function (m) { return m.name; }).join(", "),
          alt: group.length + " Enlupa-Stationen, zum Vergrößern auswählen",
          zIndexOffset: 500
        }).on("click", function () {
          map.fitBounds(memberBounds, { padding: [70, 70], maxZoom: 19, animate: !reduce });
        }).addTo(groupLayer);
      });
      setActive(active);
    }
    map.on("moveend", function () {
      if (pending < 0) return;
      var s = stations[pending];
      if (!map.hasLayer(s.marker)) return;
      if (map.latLngToContainerPoint(s.latlng).distanceTo(map.getSize().divideBy(2)) > 4) return;
      pending = -1;
      s.marker.openPopup();
    });

    stations.forEach(function (s, i) {
      s.marker = L.marker(s.latlng, {
        icon: L.divIcon({ className: "st-pin", html: PIN, iconSize: [30, 38], iconAnchor: [15, 37], popupAnchor: [0, -34] }),
        title: s.name,
        alt: "Enlupa-Station: " + s.name,
        riseOnHover: true
      }).addTo(map);
      s.marker.bindPopup(popupContent(s), { closeButton: false, maxWidth: 240, autoPanPadding: [24, 24] });
      s.marker.on("popupopen", function () { setActive(i); });
      s.marker.on("popupclose", function () { if (active === i) setActive(-1); });

      function focusStation() {
        var zoom = Math.max(map.getZoom(), 18);
        map.closePopup();
        pending = i;
        if (reduce) map.setView(s.latlng, zoom, { animate: false });
        else map.flyTo(s.latlng, zoom, { duration: 0.8 });
        var r = canvas.getBoundingClientRect();
        if (r.top < 70 || r.bottom > window.innerHeight) {
          canvas.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "nearest" });
        }
      }
      if (s.pick) s.pick.addEventListener("click", focusStation);

      s.el.addEventListener("mouseenter", function () {
        var pin = s.marker.getElement();
        if (pin) pin.classList.add("is-hover");
      });
      s.el.addEventListener("mouseleave", function () {
        var pin = s.marker.getElement();
        if (pin) pin.classList.remove("is-hover");
      });
    });

    var reset = root.querySelector("[data-st-map-reset]");
    if (reset) {
      reset.addEventListener("click", function () {
        pending = -1;
        map.closePopup();
        showAll(true);
      });
    }

    map.on("click", function () { map.scrollWheelZoom.enable(); });
    canvas.addEventListener("mouseleave", function () { map.scrollWheelZoom.disable(); });

    showAll(false);
    // Erst nach dem ersten Kartenaufbau gruppieren: vorher hängen die Pins noch nicht in der Karte.
    regroup();
    map.on("zoomend", regroup);
    root.classList.add("is-ready");
    // Falls die Karte während einer Einblend-Animation aufgebaut wurde: Größe nachmessen.
    setTimeout(function () {
      if (pending >= 0 || active >= 0) return;   // Nutzer hat schon etwas ausgewählt
      map.invalidateSize();
      showAll(false);
      regroup();
    }, 900);
  }

  function init(root) {
    // Nur ein fehlgeschlagenes Laden von Leaflet blendet die Karte aus; Fehler
    // beim Aufbau sollen in der Konsole sichtbar bleiben.
    loadLeaflet().then(function () { build(root); }, function () {
      root.classList.add("is-nomap");
    });
  }

  if (!("IntersectionObserver" in window)) {
    Array.prototype.forEach.call(roots, init);
    return;
  }
  var io = new IntersectionObserver(function (entries) {
    entries.forEach(function (e) {
      if (!e.isIntersecting) return;
      io.unobserve(e.target);
      init(e.target);
    });
  }, { rootMargin: "500px 0px" });
  Array.prototype.forEach.call(roots, function (r) { io.observe(r); });
})();
