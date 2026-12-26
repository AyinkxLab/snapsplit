(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const ALLOWED = ["image/jpeg", "image/png", "image/webp"];
  const MAX_BYTES = 10 * 1024 * 1024;

  const fileInput = $("file-input");
  const dropzone = $("dropzone");
  const previewWrap = $("preview-wrap");
  const preview = $("preview");
  const readBtn = $("read-btn");
  const uploadStatus = $("upload-status");
  const receiptCard = $("receipt-card");
  const splitCard = $("split-card");
  const resultCard = $("result");
  const issuesBox = $("issues");
  const itemsBody = $("items-body");
  const assignmentsBox = $("assignments");
  const rawWrap = $("raw-wrap");
  const rawText = $("raw-text");
  const splitError = $("split-error");

  const state = {
    file: null,
    previewUrl: null,
    ready: false,
    busy: false,
    receipt: null,
    assignments: [],
    people: ["You", "Friend"],
    currency: "$",
  };

  function toCents(value) {
    if (typeof value === "number" && Number.isFinite(value)) return Math.round(value * 100);
    let raw = String(value ?? "").trim();
    if (!raw) return null;
    const negative = /^\(.*\)$/.test(raw) || raw.startsWith("-");
    raw = raw.replace(/[^0-9.,]/g, "");
    const lastDot = raw.lastIndexOf(".");
    const lastComma = raw.lastIndexOf(",");
    if (lastDot !== -1 && lastComma !== -1) {
      raw = lastComma > lastDot ? raw.replace(/\./g, "").replace(",", ".") : raw.replace(/,/g, "");
    } else if (lastComma !== -1) {
      const decimals = raw.length - lastComma - 1;
      raw = decimals > 0 && decimals <= 2 ? raw.replace(",", ".") : raw.replace(/,/g, "");
    }
    const n = Number(raw);
    if (!raw || !Number.isFinite(n)) return null;
    return Math.round(n * 100) * (negative ? -1 : 1);
  }

  function centsToInput(cents) {
    if (cents === null || cents === undefined) return "";
    return (cents / 100).toFixed(2);
  }

  function formatMoney(cents, currency) {
    const cur = currency || "$";
    const sign = cents < 0 ? "-" : "";
    const sep = /[A-Za-z]$/.test(cur) ? " " : "";
    return sign + cur + sep + (Math.abs(cents) / 100).toFixed(2);
  }

  function parseQty(value) {
    const n = Number(String(value).replace(",", "."));
    return Number.isFinite(n) && n > 0 ? n : 1;
  }

  function parsePeople() {
    return $("people-input").value.split(",").map((s) => s.trim()).filter(Boolean);
  }

  function setUploadStatus(message, isError) {
    uploadStatus.textContent = message;
    uploadStatus.classList.toggle("error", Boolean(isError));
  }

  // Mirrors snapsplit/validate.py so warnings clear while the user corrects fields.
  function validateClient(receipt) {
    const issues = [];
    const cur = receipt.currency || "$";
    const money = (cents) => formatMoney(cents, cur);
    const push = (code, severity, message, itemIndex) => {
      const issue = { code, severity, message };
      if (itemIndex !== undefined) issue.item_index = itemIndex;
      issues.push(issue);
    };
    const items = Array.isArray(receipt.items) ? receipt.items : [];
    const suspicious = (cents) => cents != null && (cents < 0 || cents > 10000000);
    const subtotal = receipt.subtotal_cents;
    const tax = receipt.tax_cents ?? 0;
    const tip = receipt.tip_cents ?? 0;
    const total = receipt.total_cents;
    if (items.length === 0 || total === null || total === undefined || total <= 0) {
      push("EMPTY_RECEIPT", "error", "No usable items or total were read from this receipt.");
    }
    let itemSum = 0;
    items.forEach((item, index) => {
      const qty = Number(item.qty) || 1;
      const unit = item.unit_price_cents ?? 0;
      const line = item.line_total_cents ?? 0;
      itemSum += line;
      const expected = Math.round(qty * unit);
      if (Math.abs(expected - line) > 1) {
        push("ITEM_LINE_MISMATCH", "warning", "Quantity times unit price comes to " + money(expected) + " but the line total says " + money(line) + " (" + (item.name || "item " + (index + 1)) + ").", index);
      }
      if (suspicious(unit) || suspicious(line)) {
        push("SUSPICIOUS_AMOUNT", "warning", "Unusual amount on " + (item.name || "item " + (index + 1)) + ". Check it against the paper receipt.", index);
      }
    });
    [subtotal, tax, tip, total].forEach((cents) => {
      if (suspicious(cents)) push("SUSPICIOUS_AMOUNT", "warning", "An unusual amount (" + money(cents) + ") was read. Check it against the paper receipt.");
    });
    let expectedTotal = null;
    if (subtotal !== null && subtotal !== undefined && subtotal > 0) {
      if (Math.abs(itemSum - subtotal) > 2) {
        push("ITEMS_SUBTOTAL_MISMATCH", "warning", "Items add up to " + money(itemSum) + " but the subtotal says " + money(subtotal) + ".");
      }
      expectedTotal = subtotal + tax + tip;
    } else {
      expectedTotal = itemSum + tax + tip;
    }
    if (total !== null && total !== undefined && Math.abs(expectedTotal - total) > 2) {
      push("TOTAL_MISMATCH", "warning", "Items plus tax and tip come to " + money(expectedTotal) + " but the total says " + money(total) + ".");
    }
    return issues;
  }

  function markDirty() {
    if (state.receipt) {
      state.issues = validateClient(state.receipt);
      renderIssues();
    }
    resultCard.hidden = true;
  }

  function updateReadButton() {
    readBtn.disabled = !state.file || !state.ready || state.busy;
  }

  function setFile(file) {
    if (!file) return;
    if (!ALLOWED.includes(file.type)) {
      setUploadStatus("That file is not a JPEG, PNG or WebP image.", true);
      return;
    }
    if (file.size > MAX_BYTES) {
      setUploadStatus("That image is larger than 10 MB.", true);
      return;
    }
    if (state.previewUrl) URL.revokeObjectURL(state.previewUrl);
    state.file = file;
    state.previewUrl = URL.createObjectURL(file);
    preview.src = state.previewUrl;
    previewWrap.hidden = false;
    updateReadButton();
    if (state.ready) setUploadStatus("Ready to read " + file.name + ".");
  }

  fileInput.addEventListener("change", () => setFile(fileInput.files[0]));

  ["dragenter", "dragover"].forEach((ev) => {
    dropzone.addEventListener(ev, (e) => {
      e.preventDefault();
      dropzone.classList.add("dragover");
    });
  });
  ["dragleave", "drop"].forEach((ev) => {
    dropzone.addEventListener(ev, (e) => {
      e.preventDefault();
      dropzone.classList.remove("dragover");
    });
  });
  dropzone.addEventListener("drop", (e) => {
    const file = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
    if (file) setFile(file);
  });

  function renderIssues() {
    issuesBox.replaceChildren();
    if (state.issues.length === 0) {
      const ok = document.createElement("p");
      ok.className = "clean";
      ok.textContent = "Arithmetic checks passed: the line items, tax and tip match the printed total.";
      issuesBox.appendChild(ok);
      return;
    }
    state.issues.forEach((issue) => {
      const box = document.createElement("div");
      box.className = "issue" + (issue.severity === "error" ? " error" : "");
      const label = document.createElement("strong");
      label.textContent = String(issue.code || "ISSUE").replace(/_/g, " ");
      const text = document.createElement("span");
      text.textContent = issue.message || "";
      box.append(label, text);
      issuesBox.appendChild(box);
    });
  }

  function renderItems() {
    itemsBody.replaceChildren();
    const items = state.receipt.items;
    items.forEach((item, index) => {
      const row = document.createElement("tr");

      const nameCell = document.createElement("td");
      const nameInput = document.createElement("input");
      nameInput.type = "text";
      nameInput.value = item.name || "";
      nameInput.maxLength = 120;
      nameInput.dataset.field = "name";
      nameInput.setAttribute("aria-label", "Item " + (index + 1) + " name");
      nameInput.addEventListener("input", () => {
        item.name = nameInput.value;
        markDirty();
      });
      nameCell.appendChild(nameInput);

      const qtyCell = document.createElement("td");
      const qtyInput = document.createElement("input");
      qtyInput.type = "text";
      qtyInput.inputMode = "decimal";
      qtyInput.value = String(item.qty ?? 1);
      qtyInput.dataset.field = "qty";
      qtyInput.setAttribute("aria-label", "Item " + (index + 1) + " quantity");
      qtyInput.addEventListener("input", () => {
        item.qty = parseQty(qtyInput.value);
        markDirty();
      });
      qtyCell.appendChild(qtyInput);

      const unitCell = document.createElement("td");
      const unitInput = document.createElement("input");
      unitInput.type = "text";
      unitInput.inputMode = "decimal";
      unitInput.value = centsToInput(item.unit_price_cents);
      unitInput.dataset.field = "unit_price_cents";
      unitInput.setAttribute("aria-label", "Item " + (index + 1) + " unit price in " + (state.currency || "$"));
      unitInput.addEventListener("input", () => {
        item.unit_price_cents = toCents(unitInput.value) ?? 0;
        markDirty();
      });
      unitCell.appendChild(unitInput);

      const lineCell = document.createElement("td");
      const lineInput = document.createElement("input");
      lineInput.type = "text";
      lineInput.inputMode = "decimal";
      lineInput.value = centsToInput(item.line_total_cents);
      lineInput.dataset.field = "line_total_cents";
      lineInput.setAttribute("aria-label", "Item " + (index + 1) + " line total in " + (state.currency || "$"));
      lineInput.addEventListener("input", () => {
        item.line_total_cents = toCents(lineInput.value) ?? 0;
        markDirty();
      });
      lineCell.appendChild(lineInput);

      const removeCell = document.createElement("td");
      const removeBtn = document.createElement("button");
      removeBtn.type = "button";
      removeBtn.className = "icon-btn";
      removeBtn.textContent = "✕";
      removeBtn.setAttribute("aria-label", "Remove " + (item.name || "item " + (index + 1)));
      removeBtn.addEventListener("click", () => {
        state.receipt.items.splice(index, 1);
        state.assignments.splice(index, 1);
        renderItems();
        renderAssignments();
        markDirty();
      });
      removeCell.appendChild(removeBtn);

      row.append(nameCell, qtyCell, unitCell, lineCell, removeCell);
      itemsBody.appendChild(row);
    });
  }

  function renderAssignments() {
    assignmentsBox.replaceChildren();
    if (state.people.length === 0) {
      const p = document.createElement("p");
      p.className = "subtle";
      p.textContent = "Enter at least one person to assign items.";
      assignmentsBox.appendChild(p);
      return;
    }
    if (state.receipt.items.length === 0) {
      const p = document.createElement("p");
      p.className = "subtle";
      p.textContent = "Add an item first.";
      assignmentsBox.appendChild(p);
      return;
    }
    state.receipt.items.forEach((item, index) => {
      const row = document.createElement("div");
      row.className = "assign-row";

      const label = document.createElement("div");
      label.className = "assign-label";
      const name = document.createElement("span");
      name.textContent = item.name || "Item " + (index + 1);
      const meta = document.createElement("span");
      meta.className = "assign-meta";
      meta.textContent = formatMoney(item.line_total_cents || 0, state.currency);
      label.append(name, meta);

      const select = document.createElement("select");
      select.setAttribute("aria-label", "Who pays for " + (item.name || "item " + (index + 1)));
      const everyone = document.createElement("option");
      everyone.value = "";
      everyone.textContent = "Everyone";
      select.appendChild(everyone);
      state.people.forEach((person, pIndex) => {
        const option = document.createElement("option");
        option.value = String(pIndex);
        option.textContent = person;
        select.appendChild(option);
      });
      const assigned = state.assignments[index];
      select.value = assigned === null || assigned === undefined ? "" : String(assigned);
      select.addEventListener("change", () => {
        state.assignments[index] = select.value === "" ? null : Number(select.value);
        markDirty();
      });

      row.append(label, select);
      assignmentsBox.appendChild(row);
    });
  }

  function renderReceipt() {
    const receipt = state.receipt;
    state.currency = receipt.currency || "$";
    $("merchant-input").value = receipt.merchant || "";
    $("currency-input").value = state.currency;
    $("subtotal-input").value = centsToInput(receipt.subtotal_cents);
    $("tax-input").value = centsToInput(receipt.tax_cents ?? 0);
    $("tip-input").value = centsToInput(receipt.tip_cents ?? 0);
    $("total-input").value = centsToInput(receipt.total_cents);
    state.issues = validateClient(receipt);
    renderItems();
    renderIssues();
    if (state.assignments.length !== receipt.items.length) {
      state.assignments = receipt.items.map((_, i) => state.assignments[i] ?? null);
    }
    renderAssignments();
  }

  $("merchant-input").addEventListener("input", (e) => {
    state.receipt.merchant = e.target.value;
    markDirty();
  });
  $("currency-input").addEventListener("input", (e) => {
    state.currency = e.target.value.trim() || "$";
    state.receipt.currency = state.currency;
    markDirty();
  });
  $("subtotal-input").addEventListener("input", (e) => {
    state.receipt.subtotal_cents = e.target.value.trim() === "" ? null : toCents(e.target.value);
    markDirty();
  });
  $("tax-input").addEventListener("input", (e) => {
    state.receipt.tax_cents = toCents(e.target.value) ?? 0;
    markDirty();
  });
  $("tip-input").addEventListener("input", (e) => {
    state.receipt.tip_cents = toCents(e.target.value) ?? 0;
    markDirty();
  });
  $("total-input").addEventListener("input", (e) => {
    state.receipt.total_cents = e.target.value.trim() === "" ? null : toCents(e.target.value);
    markDirty();
  });

  $("add-item-btn").addEventListener("click", () => {
    state.receipt.items.push({ name: "New item", qty: 1, unit_price_cents: 0, line_total_cents: 0 });
    state.assignments.push(null);
    renderItems();
    renderAssignments();
    markDirty();
    const inputs = itemsBody.querySelectorAll('input[data-field="name"]');
    const last = inputs[inputs.length - 1];
    if (last) {
      last.focus();
      last.select();
    }
  });

  $("people-input").addEventListener("input", () => {
    state.people = parsePeople();
    state.assignments = state.assignments.map((a) => (a !== null && a !== undefined && a < state.people.length ? a : null));
    renderAssignments();
    markDirty();
  });

  async function readReceipt() {
    if (!state.file || state.busy || !state.ready) return;
    state.busy = true;
    updateReadButton();
    readBtn.textContent = "Reading…";
    readBtn.setAttribute("aria-busy", "true");
    setUploadStatus("Reading the receipt locally. On a CPU-only machine this can take up to a minute….");
    rawWrap.hidden = true;

    const form = new FormData();
    form.append("image", state.file, state.file.name);

    try {
      const response = await fetch("/api/extract", { method: "POST", body: form });
      let body = {};
      try {
        body = await response.json();
      } catch (_) {
        body = {};
      }
      if (!response.ok) {
        const message = body.message || "The receipt could not be read.";
        setUploadStatus(message, true);
        if (body.raw_text) {
          rawText.textContent = body.raw_text;
          rawWrap.hidden = false;
          rawWrap.open = true;
          receiptCard.hidden = false;
          splitCard.hidden = true;
          markDirty();
        }
        return;
      }
      state.receipt = body.receipt;
      state.issues = Array.isArray(body.issues) ? body.issues : [];
      state.assignments = state.receipt.items.map(() => null);
      rawText.textContent = body.raw_text || "";
      rawWrap.hidden = !body.raw_text;
      rawWrap.open = false;
      renderReceipt();
      receiptCard.hidden = false;
      splitCard.hidden = false;
      markDirty();
      const seconds = (Number(body.elapsed_ms || 0) / 1000).toFixed(1);
      setUploadStatus("Receipt read in " + seconds + " s. Check the fields below and fix anything that looks wrong.");
      receiptCard.scrollIntoView({ block: "start" });
    } catch (error) {
      setUploadStatus("Could not reach the SnapSplit server. Is it still running?", true);
    } finally {
      state.busy = false;
      readBtn.textContent = "Read receipt";
      readBtn.removeAttribute("aria-busy");
      updateReadButton();
    }
  }

  readBtn.addEventListener("click", readReceipt);

  function showSplitError(message) {
    splitError.textContent = message;
    splitError.hidden = false;
  }

  function renderResult(result) {
    const currency = state.currency || "$";
    const warning = $("unassigned-warning");
    const warnings = Array.isArray(result.unassigned_warnings) ? result.unassigned_warnings : [];
    if (warnings.length > 0) {
      warning.textContent = "Shared by everyone because nobody was assigned: " + warnings.join("; ");
      warning.hidden = false;
    } else {
      warning.hidden = true;
      warning.textContent = "";
    }

    const body = $("result-body");
    body.replaceChildren();
    let subtotal = 0;
    let tax = 0;
    let tip = 0;
    result.people.forEach((person) => {
      subtotal += person.items_subtotal_cents;
      tax += person.tax_share_cents;
      tip += person.tip_share_cents;

      const row = document.createElement("tr");
      const nameCell = document.createElement("td");
      const name = document.createElement("span");
      name.className = "person-name";
      name.textContent = person.name;
      nameCell.appendChild(name);

      const itemsCell = document.createElement("td");
      const items = document.createElement("span");
      items.className = "result-items";
      items.textContent = person.items.length ? person.items.map((it) => it.name).join(", ") : "No items";
      itemsCell.appendChild(items);

      row.append(nameCell, itemsCell);
      [person.items_subtotal_cents, person.tax_share_cents, person.tip_share_cents, person.total_cents].forEach((cents) => {
        const td = document.createElement("td");
        td.textContent = formatMoney(cents, currency);
        row.appendChild(td);
      });
      body.appendChild(row);
    });

    $("grand-subtotal").textContent = formatMoney(subtotal, currency);
    $("grand-tax").textContent = formatMoney(tax, currency);
    $("grand-tip").textContent = formatMoney(tip, currency);
    $("grand-total").textContent = formatMoney(result.grand_total_cents, currency);
    resultCard.hidden = false;
    resultCard.scrollIntoView({ block: "nearest" });
  }

  $("split-btn").addEventListener("click", async () => {
    splitError.hidden = true;
    const people = parsePeople();
    state.people = people;
    if (people.length === 0) {
      showSplitError("Add at least one person.");
      return;
    }
    const items = state.receipt.items.map((item) => ({
      name: String(item.name || "").trim(),
      line_total_cents: item.line_total_cents,
    }));
    if (items.length === 0) {
      showSplitError("Add at least one item to split.");
      return;
    }
    if (items.some((item) => item.name.length === 0)) {
      showSplitError("Every item needs a name.");
      return;
    }
    const assignments = state.assignments.map((a) =>
      a === null || a === undefined || a >= people.length ? people.map((_, i) => i) : [a]
    );

    const splitBtn = $("split-btn");
    splitBtn.disabled = true;
    try {
      const response = await fetch("/api/split", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          people,
          items,
          assignments,
          tax_cents: state.receipt.tax_cents ?? 0,
          tip_cents: state.receipt.tip_cents ?? 0,
        }),
      });
      let body = {};
      try {
        body = await response.json();
      } catch (_) {
        body = {};
      }
      if (!response.ok) {
        showSplitError(body.message || "Those details could not be split. Check names and amounts.");
        return;
      }
      renderResult(body);
    } catch (error) {
      showSplitError("Could not reach the SnapSplit server. Is it still running?");
    } finally {
      splitBtn.disabled = false;
    }
  });

  async function checkHealth() {
    try {
      const response = await fetch("/api/health");
      const body = await response.json();
      state.ready = Boolean(body.ready);
      if (state.ready) {
        setUploadStatus("Model ready. Choose a receipt photo.");
      } else {
        setUploadStatus(body.hint || "The local model is not installed yet. See the README.", true);
      }
    } catch (error) {
      state.ready = false;
      setUploadStatus("Could not reach the SnapSplit server. Start it with: python -m snapsplit", true);
    }
    updateReadButton();
  }

  checkHealth();
})();
