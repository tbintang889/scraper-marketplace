"use strict";

(() => {
  const byId = (id) => document.getElementById(id);
  const form = byId("settings-form");
  const fields = byId("settings-fields");
  const start = byId("start-button");
  const retry = byId("retry-button");
  const status = byId("job-status");
  const note = byId("results-note");
  const download = byId("download-link");
  const tbody = byId("results-body");
  const previous = byId("previous-button");
  const next = byId("next-button");
  const pageSize = 50;
  let defaults, token, job = null, timer, revision = 0, offset = 0;
  let connected = false, submitting = false, loadingRows = false;

  async function api(path, options = {}) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 15000);
    try {
      let response, body;
      try {
        response = await fetch(path, { ...options, signal: controller.signal, cache: "no-store" });
        body = await response.json();
      } catch (error) {
        error.retryable = !(error instanceof SyntaxError);
        throw error;
      }
      if (!response.ok) {
        const error = new Error(body?.error || "Request tidak dapat diproses.");
        error.status = response.status;
        throw error;
      }
      if (/^\/api\/jobs(?:\/current|\/[0-9a-f]{32})?$/.test(path)) {
        const valid = body && /^[0-9a-f]{32}$/.test(body.id)
          && ["running", "succeeded", "failed"].includes(body.status)
          && typeof body.message === "string"
          && (body.status !== "succeeded" || (Number.isSafeInteger(body.row_count) && body.row_count >= 0));
        if (!(valid || (path === "/api/jobs/current" && body === null))) {
          throw new Error("Respons status tidak valid.");
        }
      }
      return body;
    } finally {
      clearTimeout(timeout);
    }
  }

  function controls() {
    const busy = submitting || job?.status === "running";
    fields.disabled = !connected || busy;
    start.disabled = !connected || busy;
    start.textContent = connected && submitting ? "Memulai…" : job?.status === "running" && connected ? "Sedang scraping…" : "Mulai scraping";
    const loading = connected && busy;
    byId("loading-indicator").hidden = !loading;
    form.setAttribute("aria-busy", String(loading));
  }

  function clearResults(message) {
    tbody.replaceChildren();
    download.hidden = true;
    download.removeAttribute("href");
    byId("table-wrap").hidden = true;
    byId("pagination").hidden = true;
    note.hidden = false;
    note.textContent = message;
    previous.disabled = next.disabled = true;
  }

  function offline() {
    connected = false;
    revision++;
    clearTimeout(timer);
    clearResults("Hasil belum dapat dikonfirmasi. Hubungkan lagi untuk memeriksa job tersimpan.");
    status.textContent = "Koneksi ke server terputus atau respons tidak dapat dibaca.";
    status.dataset.state = "offline";
    byId("job-detail").textContent = "Jangan kirim ulang job. Pulihkan koneksi untuk memeriksa status; pastikan terminal masih terbuka.";
    retry.hidden = false;
    controls();
  }

  function applyDefaults() {
    const market = byId("marketplace").value;
    const settings = defaults[market];
    for (const [name, value] of Object.entries(settings)) {
      if (name === "random_pages" || name === "require_phone") byId(name).checked = Boolean(value);
      else byId(name).value = value ?? "";
    }
    const olx = market === "olx";
    byId("category").required = true;
    byId("keywords").required = !olx;
    byId("keywords-hint").textContent = olx
      ? "Pisahkan dengan koma. OLX boleh kosong; pencarian kategori tetap dijalankan."
      : "Wajib diisi. Pisahkan beberapa keyword dengan koma, pilih keyword unit kendaraan yang spesifik.";
    byId("location-hint").textContent = olx
      ? "Slug OLX, contoh: surabaya-kota_g4000216."
      : "Nama kota sesuai filter resmi Tokopedia, contoh: Surabaya.";
    byId("rounds-label").textContent = olx ? "Halaman" : "Scroll";
    byId("rounds-hint").textContent = olx ? "Jumlah halaman, minimal 1." : "Jumlah ronde scroll, minimal 1.";
    clearErrors();
    updatePhoneWarning();
  }

  function updatePhoneWarning() {
    const text = byId("max_detail_items").value.trim();
    const empty = byId("require_phone").checked && text !== "" && Number(text) === 0;
    const warning = byId("require-phone-warning");
    warning.hidden = !empty;
    warning.textContent = empty
      ? "Batas detail 0 berarti tidak ada nomor HP yang diperiksa, sehingga hasil akan kosong. Batas detail tidak ditambah otomatis."
      : "";
  }

  function clearErrors() {
    byId("form-error").textContent = "";
    for (const element of fields.elements) {
      element.removeAttribute("aria-invalid");
      const error = byId(element.id + "-error");
      if (error) error.textContent = "";
    }
  }

  function readSettings() {
    clearErrors();
    const result = {}, errors = {};
    for (const name of ["marketplace", "keywords", "location", "category"]) {
      const value = byId(name).value.trim();
      result[name] = value;
      if (value.length > 2000 || value.includes("\0")) errors[name] = "Isi maksimal 2000 karakter tanpa karakter NUL.";
    }
    if (!result.location) errors.location = "Lokasi wajib diisi.";
    if (!["motor-bekas", "mobil-bekas", "mobil-baru", "motor-baru"].includes(result.category)) {
      errors.category = "Kategori kendaraan tidak dikenal.";
    } else if (result.marketplace === "olx" && result.category === "motor-baru") {
      errors.category = "Motor baru belum tersedia di OLX.";
    }
    if (result.marketplace === "tokopedia" && !result.keywords.split(",").some((s) => s.trim())) {
      errors.keywords = "Keyword Tokopedia wajib diisi.";
    }
    for (const name of ["max_rounds", "max_detail_items", "min_price", "max_price"]) {
      const text = byId(name).value.trim();
      const value = text === "" ? null : Number(text);
      result[name] = value;
      if ((text && (!/^[0-9]+$/.test(text) || !Number.isSafeInteger(value)))
          || (name === "max_rounds" && (value === null || value < 1))) {
        errors[name] = name === "max_rounds" ? "Isi bilangan bulat minimal 1." : "Isi bilangan bulat nonnegatif tanpa titik/koma, atau kosongkan.";
      }
    }
    if (result.min_price !== null && result.max_price !== null && result.min_price > result.max_price) {
      errors.max_price = "Harga maksimum tidak boleh lebih kecil dari minimum.";
    }
    result.random_pages = byId("random_pages").checked;
    result.require_phone = byId("require_phone").checked;
    updatePhoneWarning();
    for (const [name, message] of Object.entries(errors)) {
      byId(name).setAttribute("aria-invalid", "true");
      byId(name + "-error").textContent = message;
    }
    if (Object.keys(errors).length) {
      byId("form-error").textContent = "Periksa kembali isian yang ditandai.";
      byId(Object.keys(errors)[0]).focus();
      return null;
    }
    return result;
  }

  function listingLink(value) {
    try {
      const url = new URL(value);
      if (!["http:", "https:"].includes(url.protocol)) return null;
      const link = document.createElement("a");
      link.href = url.href;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = "Buka listing ↗";
      return link;
    } catch { return null; }
  }

  const rupiah = new Intl.NumberFormat("id-ID", { style: "currency", currency: "IDR", maximumFractionDigits: 0 });
  function showRows(page) {
    const fragment = document.createDocumentFragment();
    for (const row of page.rows) {
      const tr = document.createElement("tr");
      for (const name of ["title", "price", "year", "location", "seller_name", "seller_phone", "url"]) {
        const td = document.createElement("td");
        const value = row[name] ?? "";
        if (name === "url") {
          const link = listingLink(value);
          if (link) td.append(link);
          else td.textContent = "—";
        } else {
          td.textContent = name === "price" && /^[0-9]+$/.test(value)
            ? rupiah.format(BigInt(value)) : value || "—";
        }
        tr.append(td);
      }
      fragment.append(tr);
    }
    tbody.replaceChildren(fragment);
    offset = page.offset;
    note.hidden = page.total > 0;
    note.textContent = "Tidak ada hasil yang sesuai. CSV kosong tetap tersedia dengan 27 kolom.";
    byId("table-wrap").hidden = page.total === 0;
    byId("pagination").hidden = page.total === 0;
    byId("page-info").textContent = `${page.total ? offset + 1 : 0}–${Math.min(offset + pageSize, page.total)} dari ${page.total} hasil`;
    previous.disabled = offset === 0;
    next.disabled = offset + pageSize >= page.total;
    download.href = `/api/jobs/${encodeURIComponent(job.id)}/download`;
    download.hidden = false;
  }

  async function loadRows(newOffset, expectedRevision = revision) {
    loadingRows = true;
    previous.disabled = next.disabled = true;
    try {
      const page = await api(`/api/jobs/${encodeURIComponent(job.id)}/rows?offset=${newOffset}&limit=${pageSize}`);
      if (expectedRevision === revision) showRows(page);
    } catch {
      if (expectedRevision === revision) offline();
    } finally { loadingRows = false; }
  }

  async function showJob(current) {
    job = current;
    const expectedRevision = ++revision;
    clearTimeout(timer);
    clearResults(current?.status === "running" ? "Scraping berjalan. Menunggu CSV tersimpan dan tervalidasi." : "Belum ada hasil untuk ditampilkan.");
    status.dataset.state = current?.status || "idle";
    status.textContent = !current ? "Siap memulai pencarian."
      : current.status === "running" ? "Scraping sedang berjalan…"
      : current.status === "succeeded" ? `Selesai. ${current.row_count} hasil tersimpan.`
      : "Scraping gagal. Tidak ada hasil baru yang ditampilkan.";
    byId("job-detail").textContent = current
      ? `Job ${current.id} · ${current.message}`
      : "Hasil baru ditampilkan setelah CSV berhasil disimpan dan diperiksa.";
    controls();
    if (current?.status === "succeeded") await loadRows(0, expectedRevision);
    if (current?.status === "running") {
      let failures = 0;
      const poll = async () => {
        if (expectedRevision !== revision) return;
        try {
          const updated = await api(`/api/jobs/${encodeURIComponent(current.id)}`);
          if (expectedRevision === revision) await showJob(updated);
        } catch (error) {
          if (expectedRevision !== revision) return;
          if (error.retryable && ++failures < 3) {
            status.textContent = "Koneksi terganggu. Memeriksa kembali status scraping…";
            timer = setTimeout(poll, 2000);
          } else { offline(); }
        }
      };
      timer = setTimeout(poll, 2000);
    }
  }

  async function connect() {
    const expectedRevision = ++revision;
    clearTimeout(timer);
    connected = false;
    retry.hidden = true;
    controls();
    try {
      const data = await api("/api/defaults");
      if (expectedRevision !== revision) return;
      defaults = data.settings;
      token = data.csrf_token;
      applyDefaults();
      const current = await api("/api/jobs/current");
      if (expectedRevision !== revision) return;
      connected = true;
      await showJob(current);
    } catch { if (expectedRevision === revision) offline(); }
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (start.disabled) return;
    const settings = readSettings();
    if (!settings) return;
    submitting = true;
    revision++;
    clearTimeout(timer);
    clearResults("Mengirim pengaturan. Hasil job baru belum tersedia.");
    status.textContent = "Mengirim permintaan scraping…";
    controls();
    try {
      const created = await api("/api/jobs", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": token },
        body: JSON.stringify(settings),
      });
      await showJob(created);
    } catch (error) {
      if (error.status === 409) {
        try { await showJob(await api("/api/jobs/current")); }
        catch { offline(); }
      } else if (error.status === 400) {
        byId("form-error").textContent = error.message;
        status.textContent = "Pengaturan ditolak. Periksa isian, lalu coba lagi.";
      } else { offline(); }
    } finally {
      submitting = false;
      controls();
    }
  });
  byId("marketplace").addEventListener("change", applyDefaults);
  byId("require_phone").addEventListener("change", updatePhoneWarning);
  byId("max_detail_items").addEventListener("input", updatePhoneWarning);
  retry.addEventListener("click", connect);
  previous.addEventListener("click", () => { if (!loadingRows) loadRows(Math.max(0, offset - pageSize)); });
  next.addEventListener("click", () => { if (!loadingRows) loadRows(offset + pageSize); });
  connect();
})();
