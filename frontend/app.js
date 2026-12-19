const $ = (id) => document.getElementById(id);

const state = {
  stations: [],
  stationsByCode: {},
  trains: [],
  corridors: [],
  interchangeZonesPayload: null,
  crowdZonesPayload: null,
};

function badgeClass(value) {
  const v = String(value || "UNKNOWN").toUpperCase();
  if (v === "VERIFIED") return "verified";
  if (v === "REPORTED") return "reported";
  if (v === "SIMULATED") return "simulated";
  return "unknown";
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function extractErrorMessage(body, status) {
  if (body && body.error && body.error.message) {
    return `[${status} ${body.error.code || "ERROR"}] ${body.error.message}`;
  }
  if (body && typeof body.detail === "string") {
    return `[${status}] ${body.detail}`;
  }
  if (body && Array.isArray(body.detail)) {
    return `[${status}] ${body.detail.map((e) => e.msg || JSON.stringify(e)).join("; ")}`;
  }
  return `Request failed with status ${status}`;
}

async function fetchJson(url, options) {
  const res = await fetch(url, options);
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(extractErrorMessage(body, res.status));
    err.status = res.status;
    err.body = body;
    throw err;
  }
  return body;
}

function browserOffsetString() {
  const offset = -new Date().getTimezoneOffset();
  const sign = offset >= 0 ? "+" : "-";
  const abs = Math.abs(offset);
  const pad = (n) => String(n).padStart(2, "0");
  return `${sign}${pad(Math.floor(abs / 60))}:${pad(abs % 60)}`;
}

function toIsoWithSelectedOffset(datetimeLocalValue) {
  if (!datetimeLocalValue) {
    throw new Error("Enter valid departure, arrival, and evaluation timestamps.");
  }
  const selected = $("timezone-offset").value;
  const tz = selected === "LOCAL" ? browserOffsetString() : selected;
  return `${datetimeLocalValue}:00${tz}`;
}

function toLocalInputValue(isoString) {
  return String(isoString || "").slice(0, 16);
}

function crowdSessionId() {
  let id = sessionStorage.getItem("fog_mode_crowd_session");
  if (!id) {
    id = crypto.randomUUID
      ? crypto.randomUUID()
      : `session-${Date.now()}-${Math.random().toString(16).slice(2)}`;
    sessionStorage.setItem("fog_mode_crowd_session", id);
  }
  return id;
}

function populateStationSelect(selectEl, defaultCode) {
  selectEl.innerHTML = state.stations
    .map((s) => {
      const tag = s.layout_availability === "UNKNOWN" ? " [UNKNOWN layout]" : ` [${s.layout_availability}]`;
      return `<option value="${escapeHtml(s.station_code)}">${escapeHtml(s.station_code)} — ${escapeHtml(s.station_name)}${escapeHtml(tag)}</option>`;
    })
    .join("");
  if (defaultCode && state.stationsByCode[defaultCode]) {
    selectEl.value = defaultCode;
  }
}

function renderInterchangeMetadata() {
  const code = $("interchange").value;
  const meta = state.stationsByCode[code];
  const box = $("interchange-meta");
  if (!meta) {
    box.textContent = "No station metadata available.";
    return;
  }
  const coords =
    meta.latitude != null && meta.longitude != null
      ? `${meta.latitude.toFixed(4)}, ${meta.longitude.toFixed(4)}`
      : "Unavailable";
  box.innerHTML = `
    <div>
      <strong>${escapeHtml(meta.station_code)} — ${escapeHtml(meta.station_name)}</strong>
      <span class="muted">(${escapeHtml(meta.city || "")}${meta.state ? ", " + escapeHtml(meta.state) : ""} · Zone: ${escapeHtml(meta.railway_zone || "N/A")} · Coords: ${escapeHtml(coords)})</span>
    </div>
    <div class="meta-badges">
      <span class="badge ${badgeClass(meta.layout_availability)}">LAYOUT: ${escapeHtml(meta.layout_availability)}</span>
      <span class="badge ${badgeClass(meta.timetable_availability)}">TIMETABLE: ${escapeHtml(meta.timetable_availability)}</span>
      <span class="badge ${badgeClass(meta.live_feed_availability)}">LIVE FEED: ${escapeHtml(meta.live_feed_availability)}</span>
      <span class="badge ${badgeClass(meta.crowd_availability)}">CROWD: ${escapeHtml(meta.crowd_availability)}</span>
    </div>
    ${meta.data_notice ? `<div class="muted" style="margin-top:6px;font-size:11px;">${escapeHtml(meta.data_notice)}</div>` : ""}
  `;
}

function populateTrainDropdown(selectEl, originCode, destCode, preferredTrainNumber) {
  const matching = state.trains.filter(
    (t) => t.origin_code === originCode && t.destination_code === destCode
  );
  if (!matching.length) {
    selectEl.innerHTML = `<option value="">No SIMULATED timetable entries for ${escapeHtml(originCode)} → ${escapeHtml(destCode)} (enter manually)</option>`;
    return null;
  }
  selectEl.innerHTML =
    `<option value="">— Select SIMULATED service (${matching.length} available) —</option>` +
    matching
      .map(
        (t) =>
          `<option value="${escapeHtml(t.train_number)}">${escapeHtml(t.train_number)} · ${escapeHtml(t.name || "")} (${toLocalInputValue(t.departure).slice(11)} → ${toLocalInputValue(t.arrival).slice(11)}) [${escapeHtml(t.source)}]</option>`
      )
      .join("");

  const chosen =
    matching.find((t) => t.train_number === preferredTrainNumber) || matching[0];
  selectEl.value = chosen.train_number;
  return chosen;
}

function applyTrainSelection(train, numInputId, depInputId, arrInputId) {
  if (!train) return;
  $(numInputId).value = train.train_number;
  $(depInputId).value = toLocalInputValue(train.departure);
  $(arrInputId).value = toLocalInputValue(train.arrival);
}

function refreshTrainSelectors(preferred1, preferred2) {
  const origin = $("origin").value;
  const interchange = $("interchange").value;
  const destination = $("destination").value;
  $("leg1-corridor-label").textContent = `${origin} → ${interchange}`;
  $("leg2-corridor-label").textContent = `${interchange} → ${destination}`;

  const t1 = populateTrainDropdown($("train1-select"), origin, interchange, preferred1);
  if (t1) applyTrainSelection(t1, "train1", "depart1", "arrive1");

  const t2 = populateTrainDropdown($("train2-select"), interchange, destination, preferred2);
  if (t2) applyTrainSelection(t2, "train2", "depart2", "arrive2");
}

async function loadInterchangeZones(stationCode) {
  const startSel = $("start-zone");
  const endSel = $("end-zone");
  const noticeBox = $("layout-notice-box");
  const stepFree = $("step-free-only");

  startSel.disabled = true;
  endSel.disabled = true;
  startSel.innerHTML = `<option value="">Loading zones…</option>`;
  endSel.innerHTML = `<option value="">Loading zones…</option>`;

  try {
    const payload = await fetchJson(`/stations/${encodeURIComponent(stationCode)}/zones`);
    state.interchangeZonesPayload = payload;
    if (!payload.has_layout || !payload.zones.length) {
      startSel.innerHTML = `<option value="">UNKNOWN layout — no verified/simulated zones</option>`;
      endSel.innerHTML = `<option value="">UNKNOWN layout — no verified/simulated zones</option>`;
      stepFree.checked = false;
      stepFree.disabled = true;
      noticeBox.classList.remove("hidden");
      noticeBox.textContent =
        `${payload.station_code} layout is ${payload.layout_availability}. ` +
        `Evaluation will use the conservative 15.0-minute fallback (ESTIMATED, not a verified station route) and reduce confidence.`;
      return;
    }

    const opts = payload.zones
      .map(
        (z) =>
          `<option value="${escapeHtml(z.zone_id)}">${escapeHtml(z.display_name)} (${escapeHtml(z.zone_type)})</option>`
      )
      .join("");
    startSel.innerHTML = opts;
    endSel.innerHTML = opts;
    startSel.disabled = false;
    endSel.disabled = false;
    stepFree.disabled = false;

    const platforms = payload.zones.filter((z) => z.zone_type === "PLATFORM");
    if (platforms.length >= 2) {
      startSel.value = platforms[0].zone_id;
      endSel.value = platforms[platforms.length - 1].zone_id;
    }
    noticeBox.classList.add("hidden");
  } catch (err) {
    startSel.innerHTML = `<option value="">Failed to load zones</option>`;
    endSel.innerHTML = `<option value="">Failed to load zones</option>`;
    noticeBox.classList.remove("hidden");
    noticeBox.textContent = err.message;
  }
}

async function loadCrowdZones(stationCode) {
  const zoneSel = $("crowd-zone");
  const submitBtn = $("report-crowd-btn");
  const statusCard = $("crowd-current-status");

  zoneSel.disabled = true;
  submitBtn.disabled = true;
  zoneSel.innerHTML = `<option value="">Loading zones…</option>`;

  try {
    const payload = await fetchJson(`/crowd/zones/${encodeURIComponent(stationCode)}`);
    state.crowdZonesPayload = payload;

    if (!payload.has_layout || !payload.zones.length) {
      zoneSel.innerHTML = `<option value="">No zones (layout ${escapeHtml(payload.layout_availability)})</option>`;
      statusCard.innerHTML = `
        <span class="badge unknown">LAYOUT: ${escapeHtml(payload.layout_availability)}</span>
        <p style="margin:6px 0 0;">Crowd reporting is disabled for ${escapeHtml(payload.station_code)} because its station layout and zones are ${escapeHtml(payload.layout_availability)}.</p>
      `;
      return;
    }

    zoneSel.innerHTML = payload.zones
      .map(
        (z) =>
          `<option value="${escapeHtml(z.zone_id)}">${escapeHtml(z.display_name)} (${escapeHtml(z.zone_type)})</option>`
      )
      .join("");
    zoneSel.disabled = false;
    submitBtn.disabled = false;
    await refreshCrowdEstimate();
  } catch (err) {
    zoneSel.innerHTML = `<option value="">Unavailable</option>`;
    statusCard.textContent = err.message;
  }
}

async function refreshCrowdEstimate() {
  const stationCode = $("crowd-station").value;
  const zoneId = $("crowd-zone").value;
  const card = $("crowd-current-status");
  if (!stationCode || !zoneId) return;

  card.textContent = "Checking recent passenger reports…";
  try {
    const data = await fetchJson(
      `/crowd/estimate/${encodeURIComponent(stationCode)}/${encodeURIComponent(zoneId)}`
    );
    const est = data.crowd_estimate || {};
    const isUnknown = data.crowd_availability === "UNKNOWN";
    card.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
        <span class="badge ${badgeClass(data.crowd_availability)}">${escapeHtml(data.crowd_availability)} · LEVEL: ${escapeHtml(data.observed_level)}</span>
        <span class="mono" style="font-size:11px;">Reports: ${escapeHtml(data.active_report_count)} · Conf: ${Number(est.confidence || 0).toFixed(2)}</span>
      </div>
      <div class="muted" style="margin-top:6px;font-size:11px;">
        ${isUnknown ? "No recent reports — crowd level is UNKNOWN (not LOW)." : `Current CCI ${est.cci}/100 (${data.data_status}).`}
        ${escapeHtml(data.notice || "")}
      </div>
    `;
  } catch (err) {
    card.textContent = err.message;
  }
}

function renderDemoCorridors() {
  const container = $("demo-corridors");
  if (!state.corridors.length) {
    container.innerHTML = `<span class="muted">No demo corridors advertised.</span>`;
    return;
  }
  container.innerHTML = state.corridors
    .map(
      (c, idx) =>
        `<button type="button" class="corridor-btn" data-idx="${idx}">${escapeHtml(c.origin_code)} → ${escapeHtml(c.interchange_code)} → ${escapeHtml(c.destination_code)} (${escapeHtml(c.interchange_layout_availability)})</button>`
    )
    .join("");

  container.querySelectorAll(".corridor-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const corridor = state.corridors[Number(btn.dataset.idx)];
      if (!corridor) return;
      container.querySelectorAll(".corridor-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");

      $("origin").value = corridor.origin_code;
      $("interchange").value = corridor.interchange_code;
      $("destination").value = corridor.destination_code;
      $("crowd-station").value = corridor.interchange_code;

      renderInterchangeMetadata();
      refreshTrainSelectors(corridor.incoming_train, corridor.connecting_train);
      await Promise.all([
        loadInterchangeZones(corridor.interchange_code),
        loadCrowdZones(corridor.interchange_code),
      ]);
    });
  });
}

function renderAssessment(data) {
  const risk = data.connection_risk || {};
  const transfer = data.transfer || {};
  const decision = data.state_decision || {};
  const arrival = data.arrival_prediction || {};
  const departure = data.departure_prediction || {};
  const availability = data.data_availability || {};
  const warnings = Array.isArray(data.warnings) ? data.warnings : [];

  const warningsEl = $("warnings-container");
  if (warnings.length || decision.current_status === "AT_RISK") {
    const items = [];
    if (decision.current_status === "AT_RISK") {
      items.push(
        `<div class="alert-box error"><strong>CONNECTION AT RISK (${escapeHtml(risk.risk_level)}):</strong> ${escapeHtml(decision.reason || "Miss probability crossed threshold.")} Review recovery options below.</div>`
      );
    }
    for (const w of warnings) {
      items.push(`<div class="alert-box warning">${escapeHtml(w)}</div>`);
    }
    warningsEl.innerHTML = items.join("");
    warningsEl.classList.remove("hidden");
  } else {
    warningsEl.classList.add("hidden");
  }

  $("provenance-strip").innerHTML = Object.entries(availability)
    .map(
      ([k, v]) =>
        `<span class="badge ${badgeClass(v)}">${escapeHtml(k.replaceAll("_", " ").toUpperCase())}: ${escapeHtml(v)}</span>`
    )
    .join("");

  const prob = typeof risk.miss_probability === "number" ? risk.miss_probability : 0;
  const pct = (prob * 100).toFixed(1) + "%";
  const level = String(risk.risk_level || "UNKNOWN");
  const riskCls = /HIGH|CRITICAL/i.test(level) ? "high" : /MODERATE/i.test(level) ? "med" : "low";

  $("metric-miss-prob").textContent = pct;
  $("metric-miss-prob").className = riskCls;
  $("metric-risk-band").textContent = `Risk band: ${level} (${risk.missed_connections ?? 0}/${risk.simulated_connections ?? 0} simulated misses)`;
  const riskFill = $("risk-meter-fill");
  riskFill.style.width = `${Math.min(100, Math.max(2, prob * 100))}%`;
  riskFill.className = `meter-fill ${riskCls}`;

  const conf = typeof risk.confidence === "number" ? risk.confidence : 0;
  $("metric-confidence").textContent = `${(conf * 100).toFixed(0)}% (${conf.toFixed(2)})`;
  $("conf-meter-fill").style.width = `${Math.min(100, Math.max(2, conf * 100))}%`;
  $("metric-confidence-note").textContent =
    transfer.layout_availability === "UNKNOWN"
      ? "Reduced: UNKNOWN station layout fallback"
      : "Separate from miss probability; reflects evidence quality";

  $("metric-transfer-mins").textContent = `${transfer.estimated_transfer_minutes ?? "—"} min`;
  $("metric-transfer-basis").textContent = `${transfer.layout_availability || "UNKNOWN"} · ${transfer.estimation_basis || "ESTIMATED"}`;

  $("metric-journey-state").textContent = decision.current_status || "—";
  $("metric-margin").textContent = `Mean margin: ${risk.estimated_margin_minutes ?? "—"} min`;

  $("predictions-panel").innerHTML = `
    <div class="kv-row"><span>Incoming train (${escapeHtml(arrival.train_number)} at ${escapeHtml(arrival.station_code)})</span><b>${escapeHtml(String(arrival.predicted_time || "").replace("T", " ").slice(0, 16))}</b></div>
    <div class="kv-row"><span>Incoming scheduled / delay</span><b>${escapeHtml(String(arrival.scheduled_time || "").replace("T", " ").slice(11, 16))} (${arrival.delay_minutes ?? 0} min)</b></div>
    <div class="kv-row"><span>Incoming 90% heuristic interval</span><b>${escapeHtml(String(arrival.lower_time || "").slice(11, 16))} – ${escapeHtml(String(arrival.upper_time || "").slice(11, 16))}</b></div>
    <div class="kv-row"><span>Connecting train (${escapeHtml(departure.train_number)} from ${escapeHtml(departure.station_code)})</span><b>${escapeHtml(String(departure.predicted_time || "").replace("T", " ").slice(0, 16))}</b></div>
    <div class="kv-row"><span>Connecting scheduled / delay</span><b>${escapeHtml(String(departure.scheduled_time || "").replace("T", " ").slice(11, 16))} (${departure.delay_minutes ?? 0} min)</b></div>
    <div class="kv-row"><span>Arrival / departure confidence</span><b>${Number(arrival.confidence || 0).toFixed(2)} / ${Number(departure.confidence || 0).toFixed(2)}</b></div>
    <p class="small-help">${escapeHtml(arrival.explanation || "")}</p>
  `;

  const zones = Array.isArray(transfer.zones) ? transfer.zones : [];
  const segments = Array.isArray(transfer.segments) ? transfer.segments : [];
  const routeMarkup = zones.length
    ? `<div class="route-chips">${zones.map((z) => `<span class="route-chip">${escapeHtml(z)}</span>`).join(" → ")}</div>`
    : `<div class="alert-box warning">No verified or simulated station walking route — fallback estimate only.</div>`;

  const segMarkup = segments.length
    ? `<div class="segment-list">${segments
        .map(
          (s) =>
            `<div class="segment-item">${escapeHtml(s.from_zone)} → ${escapeHtml(s.to_zone)}: base ${s.base_minutes} min × ${s.crowd_multiplier} (${escapeHtml(s.crowd_basis)}) = <strong>${s.adjusted_minutes} min</strong></div>`
        )
        .join("")}</div>`
    : "";

  $("transfer-panel").innerHTML = `
    <div class="kv-row"><span>Interchange layout availability</span><b>${escapeHtml(transfer.layout_availability || "UNKNOWN")}</b></div>
    <div class="kv-row"><span>Estimation basis</span><b>${escapeHtml(transfer.estimation_basis || "ESTIMATED")} (verified route: ${transfer.is_verified_route ? "Yes" : "No"})</b></div>
    <div class="kv-row"><span>Base / crowd-adjusted walk</span><b>${transfer.base_walk_minutes ?? "N/A"} / ${transfer.adjusted_walk_minutes ?? "N/A"} min</b></div>
    <div class="kv-row"><span>Safety buffer / total</span><b>${transfer.safety_buffer_minutes ?? 0} / ${transfer.estimated_transfer_minutes ?? "—"} min</b></div>
    <div class="kv-row"><span>Transfer crowd confidence</span><b>${Number(transfer.confidence || 0).toFixed(2)}</b></div>
    ${routeMarkup}
    ${segMarkup}
    <p class="small-help">${escapeHtml(transfer.notice || "")}</p>
  `;

  const plan = data.recovery_plan;
  const recoveryBadge = $("recovery-badge");
  const recoveryEl = $("recovery-panel");
  if (plan && Array.isArray(plan.options) && plan.options.length) {
    recoveryBadge.textContent = `${plan.options.length} OPTION(S)`;
    recoveryBadge.className = "badge simulated";
    recoveryEl.innerHTML =
      plan.options
        .map((item, idx) => {
          const opt = item.option || {};
          return `
            <div class="recovery-item">
              <div class="recovery-top">
                <strong>${idx + 1}. Train ${escapeHtml(opt.train_number)} (${escapeHtml(opt.departure_station)} → ${escapeHtml(opt.destination_station)})</strong>
                <span class="badge ${badgeClass(opt.source)}">${escapeHtml(item.feasibility)} · ${(Number(item.overall_success_probability || 0) * 100).toFixed(0)}% est. success · ${escapeHtml(opt.source)}</span>
              </div>
              <p>Departs ${escapeHtml(String(opt.departure_time || "").replace("T", " ").slice(0, 16))} · Arrives ${escapeHtml(String(item.scheduled_arrival || "").replace("T", " ").slice(0, 16))} · Ticket context: <code>${escapeHtml(opt.ticket_status)}</code></p>
              <p>${escapeHtml(item.explanation || "")}</p>
            </div>
          `;
        })
        .join("") +
      `<p class="small-help" style="margin-top:10px;">${escapeHtml(plan.notice || "")}</p>`;
  } else if (plan) {
    recoveryBadge.textContent = "0 CANDIDATES";
    recoveryBadge.className = "badge unknown";
    recoveryEl.innerHTML = `<p class="small-help">Connection is AT_RISK, but no later direct simulated services were found in the current timetable. ${escapeHtml(plan.notice || "")}</p>`;
  } else {
    recoveryBadge.textContent = "NOT TRIGGERED";
    recoveryBadge.className = "badge unknown";
    recoveryEl.innerHTML = `<p class="small-help">Recovery alternatives are generated automatically when the journey transitions to <code>AT_RISK</code>. To test recovery in the local demo, enter a +55 min caller-supplied delay observation above.</p>`;
  }

  $("raw-json-pre").textContent = JSON.stringify(data, null, 2);
  $("received-at").textContent = `Evaluated ${new Date().toLocaleTimeString()}`;
  $("results").classList.remove("hidden");
  $("results").scrollIntoView({ behavior: "smooth" });
}

async function initDashboard() {
  $("browser-tz-option").textContent = `Browser local (${browserOffsetString()})`;

  const [health, stationsPayload, trainsPayload, demoPayload] = await Promise.all([
    fetchJson("/health"),
    fetchJson("/stations"),
    fetchJson("/journeys/trains"),
    fetchJson("/demo"),
  ]);

  const livePill = $("live-status-pill");
  livePill.innerHTML = `<i></i> LIVE FEED: ${escapeHtml(health.live_feed_availability)} · v${escapeHtml(health.version)}`;

  const ttBadge = $("timetable-badge");
  ttBadge.textContent = `TIMETABLE: ${trainsPayload.availability}`;
  ttBadge.className = `badge ${badgeClass(trainsPayload.availability)}`;

  state.stations = stationsPayload.stations || [];
  state.stationsByCode = Object.fromEntries(state.stations.map((s) => [s.station_code, s]));
  state.trains = trainsPayload.trains || [];
  state.corridors = demoPayload.supported_demo_corridors || [];

  populateStationSelect($("origin"), demoPayload.origin_code || "MAS");
  populateStationSelect($("interchange"), demoPayload.interchange_code || "BZA");
  populateStationSelect($("destination"), demoPayload.destination_code || "VZM");
  populateStationSelect($("crowd-station"), demoPayload.interchange_code || "BZA");

  renderDemoCorridors();
  renderInterchangeMetadata();
  refreshTrainSelectors(demoPayload.incoming_train, demoPayload.connecting_train);

  await Promise.all([
    loadInterchangeZones($("interchange").value),
    loadCrowdZones($("crowd-station").value),
  ]);
}

$("origin").addEventListener("change", () => refreshTrainSelectors());
$("destination").addEventListener("change", () => refreshTrainSelectors());
$("interchange").addEventListener("change", async () => {
  const code = $("interchange").value;
  renderInterchangeMetadata();
  refreshTrainSelectors();
  await loadInterchangeZones(code);
});

$("train1-select").addEventListener("change", () => {
  const t = state.trains.find((x) => x.train_number === $("train1-select").value);
  applyTrainSelection(t, "train1", "depart1", "arrive1");
});
$("train2-select").addEventListener("change", () => {
  const t = state.trains.find((x) => x.train_number === $("train2-select").value);
  applyTrainSelection(t, "train2", "depart2", "arrive2");
});

$("crowd-station").addEventListener("change", () => loadCrowdZones($("crowd-station").value));
$("crowd-zone").addEventListener("change", () => refreshCrowdEstimate());

$("crowd-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = $("report-crowd-btn");
  const fb = $("crowd-feedback");
  btn.disabled = true;
  btn.textContent = "Submitting…";
  fb.className = "crowd-feedback";

  try {
    const res = await fetchJson("/crowd/reports", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        station_code: $("crowd-station").value,
        zone_id: $("crowd-zone").value,
        level: $("crowd-level").value,
        observed_at: new Date().toISOString(),
        session_id: crowdSessionId(),
      }),
    });
    fb.className = "crowd-feedback ok";
    fb.textContent = `Accepted (201): ${res.active_report_count} active report(s) for ${res.station_code}/${res.zone_id}. Level ${res.observed_level}, CCI ${res.crowd_estimate.cci}/100, confidence ${res.crowd_estimate.confidence}.`;
    await refreshCrowdEstimate();
  } catch (err) {
    fb.className = "crowd-feedback bad";
    fb.textContent = err.message;
  } finally {
    btn.disabled = !(state.crowdZonesPayload && state.crowdZonesPayload.has_layout);
    btn.textContent = "Submit crowd report";
  }
});

$("journey-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = $("evaluate-btn");
  const errBox = $("form-error");
  errBox.classList.add("hidden");
  btn.disabled = true;
  btn.firstElementChild.textContent = "Evaluating…";

  try {
    const origin = $("origin").value;
    const interchange = $("interchange").value;
    const destination = $("destination").value;
    const evalIso = toIsoWithSelectedOffset($("evaluated-at").value);
    const arrive1Iso = toIsoWithSelectedOffset($("arrive1").value);

    const delayRaw = $("obs-delay").value.trim();
    let incomingObs = null;
    if (delayRaw !== "") {
      const delayMins = Number(delayRaw);
      const predictedMs = new Date(arrive1Iso).getTime() + delayMins * 60000;
      incomingObs = {
        train_number: $("train1").value.trim(),
        station_code: interchange,
        event_type: "ARRIVAL",
        predicted_time: new Date(predictedMs).toISOString(),
        observed_at: new Date(evalIso).toISOString(),
        source: "SIMULATED",
        delay_minutes: delayMins,
        confidence: Number($("obs-confidence").value || 0.85),
      };
    }

    const payload = {
      journey_id: "WEB-" + Date.now(),
      passenger_ref: "LOCAL-WEB-DEMO",
      origin_code: origin,
      interchange_code: interchange,
      destination_code: destination,
      legs: [
        {
          train_number: $("train1").value.trim(),
          origin_code: origin,
          destination_code: interchange,
          scheduled_departure: toIsoWithSelectedOffset($("depart1").value),
          scheduled_arrival: arrive1Iso,
        },
        {
          train_number: $("train2").value.trim(),
          origin_code: interchange,
          destination_code: destination,
          scheduled_departure: toIsoWithSelectedOffset($("depart2").value),
          scheduled_arrival: toIsoWithSelectedOffset($("arrive2").value),
        },
      ],
      evaluated_at: evalIso,
      start_platform_zone: $("start-zone").value || null,
      destination_platform_zone: $("end-zone").value || null,
      crowd_estimates: [],
      incoming_arrival_observation: incomingObs,
      ticket_context: {
        alternative_ticket_status: $("ticket-status").value,
      },
      data_is_fresh: true,
      simulations: 5000,
      seed: 42,
      step_free_only: $("step-free-only").checked,
    };

    const result = await fetchJson("/journeys/evaluate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    renderAssessment(result);
  } catch (err) {
    errBox.textContent = err.message;
    errBox.classList.remove("hidden");
  } finally {
    btn.disabled = false;
    btn.firstElementChild.textContent = "Evaluate connection";
  }
});

initDashboard().catch((err) => {
  const errBox = $("form-error");
  errBox.textContent = `Dashboard initialization failed: ${err.message}`;
  errBox.classList.remove("hidden");
});
