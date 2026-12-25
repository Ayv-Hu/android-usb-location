const AMapTiles =
  "https://webrd0{s}.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scale=1&style=8&x={x}&y={y}&z={z}";
const OSMTiles = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";

const PI = Math.PI;
const AXIS = 6378245.0;
const EE = 0.00669342162296594323;

function outOfChina(longitude, latitude) {
  return (
    longitude < 72.004 ||
    longitude > 137.8347 ||
    latitude < 0.8293 ||
    latitude > 55.8271
  );
}

function transformLatitude(x, y) {
  let result =
    -100.0 +
    2.0 * x +
    3.0 * y +
    0.2 * y * y +
    0.1 * x * y +
    0.2 * Math.sqrt(Math.abs(x));
  result +=
    ((20.0 * Math.sin(6.0 * x * PI) + 20.0 * Math.sin(2.0 * x * PI)) *
      2.0) /
    3.0;
  result +=
    ((20.0 * Math.sin(y * PI) + 40.0 * Math.sin((y / 3.0) * PI)) * 2.0) /
    3.0;
  result +=
    ((160.0 * Math.sin((y / 12.0) * PI) +
      320 * Math.sin((y * PI) / 30.0)) *
      2.0) /
    3.0;
  return result;
}

function transformLongitude(x, y) {
  let result =
    300.0 +
    x +
    2.0 * y +
    0.1 * x * x +
    0.1 * x * y +
    0.1 * Math.sqrt(Math.abs(x));
  result +=
    ((20.0 * Math.sin(6.0 * x * PI) + 20.0 * Math.sin(2.0 * x * PI)) *
      2.0) /
    3.0;
  result +=
    ((20.0 * Math.sin(x * PI) + 40.0 * Math.sin((x / 3.0) * PI)) * 2.0) /
    3.0;
  result +=
    ((150.0 * Math.sin((x / 12.0) * PI) +
      300.0 * Math.sin((x / 30.0) * PI)) *
      2.0) /
    3.0;
  return result;
}

function wgs84ToGcj02(longitude, latitude) {
  if (outOfChina(longitude, latitude)) {
    return { longitude, latitude };
  }
  let deltaLatitude = transformLatitude(longitude - 105.0, latitude - 35.0);
  let deltaLongitude = transformLongitude(longitude - 105.0, latitude - 35.0);
  const radLatitude = (latitude / 180.0) * PI;
  let magic = Math.sin(radLatitude);
  magic = 1 - EE * magic * magic;
  const sqrtMagic = Math.sqrt(magic);
  deltaLatitude =
    (deltaLatitude * 180.0) /
    (((AXIS * (1 - EE)) / (magic * sqrtMagic)) * PI);
  deltaLongitude =
    (deltaLongitude * 180.0) /
    ((AXIS / sqrtMagic) * Math.cos(radLatitude) * PI);
  return {
    longitude: longitude + deltaLongitude,
    latitude: latitude + deltaLatitude,
  };
}

function gcj02ToWgs84(longitude, latitude) {
  if (outOfChina(longitude, latitude)) {
    return { longitude, latitude };
  }
  let wgsLongitude = longitude;
  let wgsLatitude = latitude;
  for (let index = 0; index < 20; index += 1) {
    const converted = wgs84ToGcj02(wgsLongitude, wgsLatitude);
    const errorLongitude = converted.longitude - longitude;
    const errorLatitude = converted.latitude - latitude;
    wgsLongitude -= errorLongitude;
    wgsLatitude -= errorLatitude;
    if (Math.abs(errorLongitude) + Math.abs(errorLatitude) < 1e-13) {
      break;
    }
  }
  return { longitude: wgsLongitude, latitude: wgsLatitude };
}

const map = L.map("map", {
  zoomControl: true,
  attributionControl: true,
  preferCanvas: true,
}).setView([35.8617, 104.1954], 5);

const layers = {
  gcj02: L.tileLayer(AMapTiles, {
    subdomains: ["1", "2", "3", "4"],
    maxZoom: 18,
    minZoom: 3,
    attribution: "地图数据 © 高德地图 · GCJ-02 底图",
  }),
  wgs84: L.tileLayer(OSMTiles, {
    maxZoom: 19,
    minZoom: 3,
    attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> · WGS-84 底图',
  }),
};

let activeLayer = "gcj02";
let selected;
let ready = false;
let searching = false;

const coordinateText = document.querySelector("#coordinate-text");
const coordinateSystemBadge = document.querySelector("#coordinate-system-badge");
const searchInput = document.querySelector("#search-input");
const searchStatus = document.querySelector("#search-status");
const confirmButton = document.querySelector("#confirm-button");
const copyButton = document.querySelector("#copy-button");

function centerPoint() {
  const center = map.getCenter();
  return {
    longitude: Number(center.lng.toFixed(8)),
    latitude: Number(center.lat.toFixed(8)),
    coordinateSystem: activeLayer,
  };
}

function refreshCoordinate() {
  selected = centerPoint();
  coordinateText.textContent = `${selected.longitude.toFixed(7)}, ${selected.latitude.toFixed(7)}`;
  coordinateSystemBadge.textContent =
    activeLayer === "gcj02" ? "GCJ-02" : "WGS-84";
}

function setLayer(layerName, point) {
  if (!layers[layerName]) {
    return;
  }
  activeLayer = layerName;
  Object.values(layers).forEach((layer) => map.removeLayer(layer));
  layers[layerName].addTo(map);
  document.querySelectorAll(".layer").forEach((button) => {
    button.classList.toggle("active", button.dataset.layer === layerName);
  });
  if (point) {
    map.setView([point.latitude, point.longitude], map.getZoom());
  }
  refreshCoordinate();
}

function switchLayer(layerName) {
  if (layerName === activeLayer) {
    return;
  }
  const current = centerPoint();
  const converted =
    activeLayer === "gcj02" && layerName === "wgs84"
      ? gcj02ToWgs84(current.longitude, current.latitude)
      : wgs84ToGcj02(current.longitude, current.latitude);
  setLayer(layerName, converted);
}

map.on("move", refreshCoordinate);
map.on("zoomend", refreshCoordinate);

document.querySelectorAll(".layer").forEach((button) => {
  button.addEventListener("click", () => switchLayer(button.dataset.layer));
});

function showSearchStatus(message) {
  searchStatus.textContent = message;
  searchStatus.classList.toggle("visible", Boolean(message));
}

async function jumpToCoordinate(raw) {
  const parts = raw
    .replace(/[，\s]+/g, ",")
    .split(",")
    .filter(Boolean);
  if (parts.length !== 2) {
    return false;
  }
  const longitude = Number(parts[0]);
  const latitude = Number(parts[1]);
  if (
    !Number.isFinite(longitude) ||
    !Number.isFinite(latitude) ||
    longitude < -180 ||
    longitude > 180 ||
    latitude < -90 ||
    latitude > 90
  ) {
    return false;
  }
  map.setView([latitude, longitude], Math.max(map.getZoom(), 16));
  refreshCoordinate();
  return true;
}

async function searchPlace() {
  const query = searchInput.value.trim();
  if (!query || searching) {
    return;
  }
  if (await jumpToCoordinate(query)) {
    showSearchStatus("已按输入坐标跳转");
    return;
  }
  searching = true;
  showSearchStatus("正在搜索…");
  try {
    const endpoint = new URL("/search", window.location.origin);
    endpoint.searchParams.set("q", query);
    const response = await fetch(endpoint, {
      headers: { Accept: "application/json" },
      signal: AbortSignal.timeout(12000),
    });
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }
    const result = await response.json();
    if (!result.found) {
      showSearchStatus("没有找到该地点，请尝试输入主要地标名称，例如“广东理工学院”");
      return;
    }
    const wgsPoint = {
      longitude: Number(result.longitude),
      latitude: Number(result.latitude),
    };
    const point =
      activeLayer === "gcj02"
        ? wgs84ToGcj02(wgsPoint.longitude, wgsPoint.latitude)
        : wgsPoint;
    map.setView([point.latitude, point.longitude], 16);
    refreshCoordinate();
    showSearchStatus(result.displayName || result.name || "已找到地点");
  } catch (error) {
    showSearchStatus("在线搜索暂不可用；可以直接输入“经度,纬度”后跳转");
  } finally {
    searching = false;
  }
}

document.querySelector("#search-button").addEventListener("click", searchPlace);
searchInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    event.preventDefault();
    searchPlace();
  }
});

copyButton.addEventListener("click", async () => {
  const text = `${selected.longitude},${selected.latitude}`;
  try {
    await navigator.clipboard.writeText(text);
    copyButton.textContent = "已复制";
    setTimeout(() => {
      copyButton.textContent = "复制";
    }, 1200);
  } catch (_) {
    showSearchStatus(text);
  }
});

confirmButton.addEventListener("click", async () => {
  confirmButton.disabled = true;
  try {
    const response = await fetch("/select", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(centerPoint()),
    });
    if (!response.ok) {
      throw new Error("save failed");
    }
    confirmButton.textContent = "已回填";
    showSearchStatus("坐标已回填，可以关闭此页面并返回 WMPF 定位工具");
    setTimeout(() => {
      try {
        window.close();
      } catch (_) {}
    }, 650);
  } catch (_) {
    confirmButton.disabled = false;
    showSearchStatus("回填失败，请返回控制台重新打开地图选点");
  }
});

document.querySelector("#cancel-button").addEventListener("click", async () => {
  try {
    await fetch("/cancel", { method: "POST" });
  } finally {
    window.close();
  }
});

async function initialize() {
  try {
    const response = await fetch("/config");
    const config = await response.json();
    activeLayer =
      config.coordinateSystem === "wgs84" ? "wgs84" : "gcj02";
    const hasCoordinate =
      config.longitude !== null &&
      config.longitude !== undefined &&
      String(config.longitude).trim() !== "" &&
      config.latitude !== null &&
      config.latitude !== undefined &&
      String(config.latitude).trim() !== "";
    const valid =
      hasCoordinate &&
      Number.isFinite(Number(config.longitude)) &&
      Number.isFinite(Number(config.latitude));
    const point = valid
      ? {
          longitude: Number(config.longitude),
          latitude: Number(config.latitude),
        }
      : { longitude: 104.1954, latitude: 35.8617 };
    setLayer(activeLayer, point);
    map.setView(
      [point.latitude, point.longitude],
      valid ? 16 : 5,
      { animate: false }
    );
    refreshCoordinate();
    confirmButton.disabled = false;
    ready = true;
  } catch (_) {
    setLayer("gcj02", { longitude: 104.1954, latitude: 35.8617 });
    refreshCoordinate();
    confirmButton.disabled = false;
    ready = true;
  }
}

initialize();
