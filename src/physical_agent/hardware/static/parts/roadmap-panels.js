/**
 * Interactive Roadmap UI panels for /auto (Blind Diagnosis + Repair/Replace/Fabricate)
 * and /print (Buildable Catalog Gallery + Offline Field Collections).
 */

function esc(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

async function postJson(url, payload) {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

const DEFAULT_CATALOG_ENTRIES = [
  {
    design_id: "trim-clip-honda-2020",
    title: "Interior Trim Clip (Noncritical)",
    category: "automotive",
    compatible_variants: ["2020 Honda Civic", "2021 Honda Civic"],
    required_tools: ["FDM printer", "caliper"],
    skill_level: "beginner",
    revision_sha256: "rev_clip_b2",
    evidence_stage: "physical_prototype",
    safety_critical: false,
    source_mb: 4.5,
    guide_mb: 1.8,
    video_mb: 24.0,
    offers: [
      { channel: "download", price_usd: 0, direct_cost_usd: 0, available: true },
      { channel: "kit", price_usd: 18, direct_cost_usd: 10, available: true },
      { channel: "finished_part", price_usd: 12, direct_cost_usd: 5.14, available: true },
      { channel: "custom_design", price_usd: 120, direct_cost_usd: 90, available: true },
    ],
  },
  {
    design_id: "pack-repair-buckle-25mm",
    title: "25 mm Field Pack Repair Buckle",
    category: "outdoors",
    compatible_variants: ["25 mm webbing"],
    required_tools: ["FDM printer"],
    skill_level: "beginner",
    revision_sha256: "rev_buckle_a1",
    evidence_stage: "simulation",
    safety_critical: false,
    source_mb: 3.2,
    guide_mb: 1.4,
    video_mb: 18.0,
    offers: [
      { channel: "download", price_usd: 0, direct_cost_usd: 0, available: true },
      { channel: "finished_part", price_usd: 9, direct_cost_usd: 4.2, available: true },
    ],
  },
  {
    design_id: "door-latch-egress-lever",
    title: "Exterior Door Handle / Egress Lever (Safety Review Required)",
    category: "automotive",
    compatible_variants: ["General vehicle"],
    required_tools: ["Qualified inspection"],
    skill_level: "advanced",
    revision_sha256: "rev_latch_01",
    evidence_stage: "concept",
    safety_critical: true,
    source_mb: 5.0,
    guide_mb: 2.0,
    video_mb: 28.0,
    offers: [{ channel: "custom_design", price_usd: 120, direct_cost_usd: 90, available: false }],
  },
];

export function mountAutoDiagnosticsPanel(containerEl) {
  if (!containerEl) return;
  const section = document.createElement("article");
  section.id = "autoDiagnosticsPanel";
  section.innerHTML = `
    <h2>Blind Diagnosis &amp; Cost Comparison</h2>
    <p>Start without naming the fault. Franklin flags missing evidence, safety/egress referrals, and compares repair vs. stock vs. print.</p>
    <div class="grid">
      <label>Component
        <select id="adCategory">
          <option value="door_handle_egress">Door handle / egress</option>
          <option value="trim_clip">Noncritical trim clip</option>
          <option value="interior_knob">Interior knob</option>
          <option value="cup_holder_insert">Cup holder insert</option>
        </select>
      </label>
      <label>Scale uncertainty (mm)
        <input id="adUnc" type="number" value="0.5" step="0.1" min="0" />
      </label>
    </div>
    <label><input id="adWide" type="checkbox" /> Wide context photo</label>
    <label><input id="adClose" type="checkbox" /> Close symptom photo</label>
    <label><input id="adScale" type="checkbox" /> Ruler / scale reference</label>
    <label><input id="adMating" type="checkbox" /> Mating surface view</label>
    <div class="grid">
      <label>Stock quote ($)<input id="adStock" type="number" placeholder="missing" step="0.5" min="0" /></label>
      <label>Stock ship ($)<input id="adShip" type="number" placeholder="missing" step="0.5" min="0" /></label>
      <label>Reprint fail rate<input id="adFail" type="number" value="0.2" step="0.05" min="0" max="0.9" /></label>
    </div>
    <div class="bar">
      <button type="button" id="btnAutoDiagnose" class="primary">Run blind check</button>
      <button type="button" id="btnAutoCompare">Compare options</button>
    </div>
    <div id="adOutput" role="status"></div>
  `;
  containerEl.appendChild(section);

  const q = (sel) => section.querySelector(sel);
  q("#btnAutoDiagnose").addEventListener("click", async () => {
    try {
      const payload = {
        case_id: "ui-auto-case",
        component_category: q("#adCategory").value,
        vehicle_variant: document.getElementById("identity")?.value?.trim() || null,
        has_wide_photo: q("#adWide").checked,
        has_close_symptom_photo: q("#adClose").checked,
        has_scale_reference: q("#adScale").checked,
        has_mating_surface_view: q("#adMating").checked,
        scale_uncertainty_mm: Number(q("#adUnc").value || 0),
      };
      const res = await postJson("/api/auto/diagnose", payload);
      const qs = (res.follow_up_questions || [])
        .map((item) => `<li><b>${esc(item.field)}</b>: ${esc(item.question)}</li>`)
        .join("");
      q("#adOutput").innerHTML = `
        <p><b>Uncertainty:</b> ${esc(res.uncertainty_level)} ·
        <b>DIY Print Allowed:</b> ${res.diy_fabrication_allowed ? "Yes" : "No"} ·
        <b>physical_validation:</b> false</p>
        ${res.safety_referral_reason ? `<p><b>Safety referral:</b> ${esc(res.safety_referral_reason)}</p>` : ""}
        ${qs ? `<ul>${qs}</ul>` : "<p>All required evidence recorded.</p>"}
      `;
    } catch (err) {
      q("#adOutput").textContent = `Diagnosis error: ${err.message}`;
    }
  });

  q("#btnAutoCompare").addEventListener("click", async () => {
    try {
      const stockVal = q("#adStock").value.trim();
      const shipVal = q("#adShip").value.trim();
      const res = await postJson("/api/auto/compare-options", {
        case_id: "ui-auto-case",
        component_category: q("#adCategory").value,
        stock_part_cost_usd: stockVal === "" ? null : Number(stockVal),
        stock_shipping_usd: shipVal === "" ? null : Number(shipVal),
        fabrication: {
          mass_g: 20,
          print_minutes: 45,
          operator_minutes: 8,
          packing_usd: 0.6,
          reprint_failure_rate: Number(q("#adFail").value || 0),
          selling_price_usd: 12,
          design_hours: 2,
        },
      });
      const rows = (res.options || [])
        .map((o) => `<li><b>${esc(o.option)}</b>: ${o.delivered_cost_usd != null ? "$" + o.delivered_cost_usd.toFixed(2) : o.evidence_class} — ${esc(o.notes)}</li>`)
        .join("");
      q("#adOutput").innerHTML = `
        <p><b>Recommendation:</b> ${esc(res.recommended_next_step)}</p>
        <ul>${rows}</ul>
      `;
    } catch (err) {
      q("#adOutput").textContent = `Comparison error: ${err.message}`;
    }
  });
}

export function mountPrintCatalogPanel(containerEl) {
  if (!containerEl) return;
  const section = document.createElement("article");
  section.id = "printCatalogPanel";
  section.innerHTML = `
    <h2>Buildable Catalog &amp; Offline Field Kits</h2>
    <p>Filter by category, skill, and safety boundary. Bundle offline kits without login.</p>
    <div class="grid">
      <label>Category
        <select id="pcCat">
          <option value="">All</option>
          <option value="automotive">Automotive</option>
          <option value="outdoors">Outdoors</option>
        </select>
      </label>
      <label>Skill
        <select id="pcSkill">
          <option value="">Any</option>
          <option value="beginner">Beginner</option>
          <option value="intermediate">Intermediate</option>
          <option value="advanced">Advanced</option>
        </select>
      </label>
    </div>
    <label><input id="pcSafeOnly" type="checkbox" checked /> Exclude safety-critical parts</label>
    <label><input id="pcIncludeVideo" type="checkbox" /> Include compressed videos in offline bundle</label>
    <div class="bar">
      <button type="button" id="btnCatalogSearch" class="primary">Search catalog</button>
      <button type="button" id="btnOfflineBundle">Build offline kit</button>
    </div>
    <div id="pcOutput" role="status"></div>
  `;
  containerEl.appendChild(section);

  const q = (sel) => section.querySelector(sel);
  q("#btnCatalogSearch").addEventListener("click", async () => {
    try {
      const res = await postJson("/api/print/catalog/search", {
        entries: DEFAULT_CATALOG_ENTRIES,
        category: q("#pcCat").value || null,
        skill: q("#pcSkill").value || null,
        exclude_safety_critical: q("#pcSafeOnly").checked,
      });
      const rows = (res.entries || [])
        .map((e) => {
          const channels = (e.offers || []).map((o) => `${o.channel}${o.price_usd != null ? " $" + o.price_usd : ""}`).join(" · ");
          return `<li><b>${esc(e.title)}</b> [${esc(e.evidence_stage)}]<br/><small>${esc(channels)}</small></li>`;
        })
        .join("");
      q("#pcOutput").innerHTML = `
        <p>${res.total} matching designs · shareable URL: <code>${esc(res.share_query_url)}</code> (no login)</p>
        <ul>${rows || "<li>No matches</li>"}</ul>
      `;
    } catch (err) {
      q("#pcOutput").textContent = `Catalog error: ${err.message}`;
    }
  });

  q("#btnOfflineBundle").addEventListener("click", async () => {
    try {
      const res = await postJson("/api/print/collections/bundle", {
        collection_id: "franklin-field-kit",
        title: "Franklin Offline Field Kit",
        entries: DEFAULT_CATALOG_ENTRIES,
        include_video: q("#pcIncludeVideo").checked,
        bandwidth_mbps: 1.0,
      });
      q("#pcOutput").innerHTML = `
        <p><b>${esc(res.title)}</b>: ${res.included_design_ids.length} designs ·
        <b>${res.total_mb} MB</b> (~${res.estimated_download_minutes} min @ 1 Mbps) ·
        excluded safety-critical: ${res.excluded_safety_critical_ids.length}</p>
        <p><small>Manifest SHA-256: <code>${esc(res.manifest_sha256.slice(0, 16))}…</code> · opens offline without login</small></p>
      `;
    } catch (err) {
      q("#pcOutput").textContent = `Bundle error: ${err.message}`;
    }
  });
}
