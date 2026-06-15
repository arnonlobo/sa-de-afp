const state = {
  selectedMilitar: null,
  currentAtendimento: null,
  resumo: null,
  atendimentos: [],
};

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => Array.from(document.querySelectorAll(selector));

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const payload = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(payload?.error || "Erro na operação.");
  }
  return payload;
}

function toast(message) {
  const el = $("#toast");
  el.textContent = message;
  el.classList.add("show");
  setTimeout(() => el.classList.remove("show"), 2400);
}

function localDateTime(iso) {
  if (!iso) return "";
  return new Intl.DateTimeFormat("pt-BR", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(iso));
}

function minutesText(minutes) {
  if (minutes === null || minutes === undefined || minutes === "") return "";
  if (minutes < 60) return `${minutes} min`;
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return `${h}h${String(m).padStart(2, "0")}`;
}

function toDatetimeLocalValue(iso) {
  if (!iso) return "";
  const date = new Date(iso);
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60000);
  return local.toISOString().slice(0, 16);
}

function fromDatetimeLocalValue(value) {
  if (!value) return null;
  return new Date(value).toISOString();
}

function debounce(fn, delay = 220) {
  let timer;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), delay);
  };
}

function switchTab(tab) {
  $$(".tab").forEach((button) => button.classList.toggle("active", button.dataset.tab === tab));
  $$(".tab-panel").forEach((panel) => panel.classList.toggle("active", panel.id === `tab-${tab}`));
  if (tab === "consulta") loadAtendimentos();
  if (tab === "resumo") loadResumo();
}

function fillMilitarForm(militar) {
  state.selectedMilitar = militar;
  $("#militarId").value = militar?.id || "";
  $("#nome").value = militar?.nome || "";
  $("#bone").value = militar?.bone || "";
  $("#pelotao").value = militar?.pelotao || "";
  $("#comandantePelotao").value = militar?.comandante_pelotao || "";
  $("#militarObservacao").value = militar?.observacao || "";
  $("#currentStatus").textContent = militar
    ? `Selecionado: ${militar.nome}. Pronto para iniciar atendimento.`
    : "Selecione um militar para iniciar.";
}

async function searchMilitares() {
  const q = $("#searchInput").value.trim();
  const suggestions = $("#suggestions");
  if (q.length < 2) {
    suggestions.innerHTML = "";
    return;
  }
  const militares = await api(`/api/militares?q=${encodeURIComponent(q)}`);
  suggestions.innerHTML = militares
    .map(
      (militar) => `
        <button class="suggestion" type="button" data-id="${militar.id}">
          <strong>${escapeHtml(militar.nome)}</strong>
          <span>${escapeHtml([militar.bone, militar.pelotao].filter(Boolean).join(" • "))}</span>
        </button>
      `
    )
    .join("");
  $$(".suggestion").forEach((button) => {
    button.addEventListener("click", () => {
      const militar = militares.find((item) => String(item.id) === button.dataset.id);
      fillMilitarForm(militar);
      suggestions.innerHTML = "";
      $("#searchInput").value = militar.nome;
      loadHistorico(militar.id);
    });
  });
}

async function loadHistorico(militarId) {
  const historico = await api(`/api/militares/${militarId}/historico`);
  const aberto = historico.atendimentos.find((item) => !item.fim_atendimento);
  state.currentAtendimento = aberto || null;
  updateCurrentStatus();
}

function updateCurrentStatus() {
  const current = state.currentAtendimento;
  if (!state.selectedMilitar) {
    $("#currentStatus").textContent = "Selecione um militar para iniciar.";
    $("#startBtn").disabled = true;
    $("#closeBtn").disabled = true;
    return;
  }
  $("#startBtn").disabled = Boolean(current);
  $("#closeBtn").disabled = !current;
  if (current) {
    $("#sintoma").value = current.sintoma || $("#sintoma").value;
    $("#foiHospital").checked = Boolean(current.foi_hospital);
    $("#hospitalNome").value = current.hospital_nome || $("#hospitalNome").value;
    $("#atendimentoObservacao").value = current.observacao || $("#atendimentoObservacao").value;
    $("#currentStatus").textContent = `Atendimento aberto desde ${localDateTime(current.inicio_atendimento)}.`;
  } else {
    $("#currentStatus").textContent = `Selecionado: ${state.selectedMilitar.nome}. Pronto para iniciar atendimento.`;
  }
}

async function saveMilitar(event) {
  event.preventDefault();
  const id = $("#militarId").value;
  const payload = {
    nome: $("#nome").value,
    bone: $("#bone").value,
    pelotao: $("#pelotao").value,
    comandante_pelotao: $("#comandantePelotao").value,
    observacao: $("#militarObservacao").value,
  };
  const militar = await api(id ? `/api/militares/${id}` : "/api/militares", {
    method: id ? "PUT" : "POST",
    body: JSON.stringify(payload),
  });
  fillMilitarForm(militar);
  toast("Dados do militar salvos.");
}

async function startAtendimento() {
  if (!state.selectedMilitar?.id) {
    toast("Selecione ou salve um militar primeiro.");
    return;
  }
  const atendimento = await api("/api/atendimentos", {
    method: "POST",
    body: JSON.stringify({
      militar_id: state.selectedMilitar.id,
      sintoma: $("#sintoma").value,
      foi_hospital: $("#foiHospital").checked,
      hospital_nome: $("#hospitalNome").value,
      observacao: $("#atendimentoObservacao").value,
    }),
  });
  state.currentAtendimento = atendimento;
  updateCurrentStatus();
  toast("Atendimento iniciado.");
}

async function closeAtendimento() {
  if (!state.currentAtendimento?.id) return;
  const atendimento = await api(`/api/atendimentos/${state.currentAtendimento.id}/encerrar`, {
    method: "PUT",
    body: JSON.stringify({
      sintoma: $("#sintoma").value,
      foi_hospital: $("#foiHospital").checked,
      hospital_nome: $("#hospitalNome").value,
      observacao: $("#atendimentoObservacao").value,
    }),
  });
  state.currentAtendimento = null;
  $("#currentStatus").textContent = `Encerrado. Tempo fora: ${minutesText(atendimento.tempo_fora_minutos)}.`;
  $("#startBtn").disabled = false;
  $("#closeBtn").disabled = true;
  toast("Atendimento encerrado.");
  loadResumo();
}

async function loadAtendimentos() {
  const params = new URLSearchParams({
    q: $("#filterQ").value,
    pelotao: $("#filterPelotao").value,
    status: $("#filterStatus").value,
    hospital: $("#filterHospital").value,
    data: $("#filterData").value,
  });
  const rows = await api(`/api/atendimentos?${params.toString()}`);
  state.atendimentos = rows;
  $("#atendimentosTable").innerHTML = rows
    .map(
      (row) => `
        <tr>
          <td><strong>${escapeHtml(row.nome)}</strong><br><span class="badge">${escapeHtml(row.bone || "sem bone")}</span></td>
          <td>${escapeHtml(row.pelotao || "")}<br><small>${escapeHtml(row.comandante_pelotao || "")}</small></td>
          <td>${localDateTime(row.inicio_atendimento)}</td>
          <td>${row.fim_atendimento ? localDateTime(row.fim_atendimento) : '<span class="badge warn">Aberto</span>'}</td>
          <td>${minutesText(row.tempo_fora_minutos)}</td>
          <td>${row.foi_hospital ? escapeHtml(row.hospital_nome || "Sim") : "Não"}</td>
          <td>${escapeHtml(row.sintoma || "")}</td>
          <td>
            <div class="row-actions">
              <button type="button" class="edit-row" data-id="${row.id}">Editar</button>
              <button type="button" class="delete-row" data-id="${row.id}">Excluir</button>
            </div>
          </td>
        </tr>
      `
    )
    .join("");
  $$(".edit-row").forEach((button) => {
    button.addEventListener("click", () => openEditDialog(button.dataset.id));
  });
  $$(".delete-row").forEach((button) => {
    button.addEventListener("click", () => deleteAtendimento(button.dataset.id));
  });
}

async function loadResumo() {
  const resumo = await api("/api/resumo");
  state.resumo = resumo;
  $("#metricMilitares").textContent = resumo.militares_atendidos || 0;
  $("#metricAtendimentos").textContent = resumo.atendimentos || 0;
  $("#metricHospital").textContent = resumo.hospital || 0;
  $("#metricAbertos").textContent = resumo.abertos || 0;
  $("#pelotaoTable").innerHTML = resumo.por_pelotao
    .map(
      (row) => `
        <tr>
          <td>${escapeHtml(row.pelotao)}</td>
          <td>${row.militares || 0}</td>
          <td>${row.atendimentos || 0}</td>
          <td>${row.hospital || 0}</td>
        </tr>
      `
    )
    .join("");
  $("#messageBox").value = buildMessage(resumo);
}

function buildMessage(resumo) {
  const header = [
    "AFP CEFS - Saúde",
    `Atendidos: ${resumo.militares_atendidos || 0} militar(es) | Atendimentos: ${resumo.atendimentos || 0}`,
    `Hospital: ${resumo.hospital || 0} | Em atendimento: ${resumo.abertos || 0}`,
  ];
  const detalhes = (resumo.detalhes || []).slice(0, 12).map((item, index) => {
    const situacao = item.fim_atendimento
      ? `retornou/saiu ${localDateTime(item.fim_atendimento)} (${minutesText(item.tempo_fora_minutos)})`
      : `em atendimento desde ${localDateTime(item.inicio_atendimento)}`;
    const destino = item.foi_hospital ? `Hospital: ${item.hospital_nome || "sim, não informado"}` : "Sem hospital";
    const motivo = item.sintoma || "motivo não informado";
    return `${index + 1}. ${item.nome} (${item.bone || "s/boné"}) - ${motivo} - ${destino} - ${situacao}`;
  });
  const pelotoes = (resumo.por_pelotao || [])
    .map((row) => `${row.pelotao}: ${row.militares || 0}`)
    .join("; ");
  return [...header, "", "Atendimentos:", ...(detalhes.length ? detalhes : ["Nenhum atendimento lançado."]), "", `Por pelotão: ${pelotoes || "sem registros"}`].join("\n");
}

function openEditDialog(id) {
  const row = state.atendimentos.find((item) => String(item.id) === String(id));
  if (!row) return;
  $("#editAtendimentoId").value = row.id;
  $("#editMilitarNome").textContent = `${row.nome} - ${row.pelotao || ""}`;
  $("#editInicio").value = toDatetimeLocalValue(row.inicio_atendimento);
  $("#editFim").value = toDatetimeLocalValue(row.fim_atendimento);
  $("#editSintoma").value = row.sintoma || "";
  $("#editFoiHospital").checked = Boolean(row.foi_hospital);
  $("#editHospitalNome").value = row.hospital_nome || "";
  $("#editObservacao").value = row.observacao || "";
  $("#editDialog").showModal();
}

async function saveEditedAtendimento(event) {
  event.preventDefault();
  const id = $("#editAtendimentoId").value;
  await api(`/api/atendimentos/${id}`, {
    method: "PUT",
    body: JSON.stringify({
      inicio_atendimento: fromDatetimeLocalValue($("#editInicio").value),
      fim_atendimento: fromDatetimeLocalValue($("#editFim").value),
      sintoma: $("#editSintoma").value,
      foi_hospital: $("#editFoiHospital").checked,
      hospital_nome: $("#editHospitalNome").value,
      observacao: $("#editObservacao").value,
    }),
  });
  $("#editDialog").close();
  await loadAtendimentos();
  await loadResumo();
  toast("Atendimento editado.");
}

async function deleteAtendimento(id) {
  const row = state.atendimentos.find((item) => String(item.id) === String(id));
  const nome = row?.nome ? ` de ${row.nome}` : "";
  if (!confirm(`Excluir este atendimento${nome}? Esta ação não pode ser desfeita.`)) {
    return;
  }
  await api(`/api/atendimentos/${id}`, { method: "DELETE" });
  if (state.currentAtendimento && String(state.currentAtendimento.id) === String(id)) {
    state.currentAtendimento = null;
    updateCurrentStatus();
  }
  const dialog = $("#editDialog");
  if (dialog.open) dialog.close();
  await loadAtendimentos();
  await loadResumo();
  toast("Atendimento excluído.");
}

async function copyMessage() {
  await navigator.clipboard.writeText($("#messageBox").value);
  toast("Mensagem copiada.");
}

async function shareMessage() {
  const text = $("#messageBox").value;
  if (navigator.share) {
    await navigator.share({ text });
    return;
  }
  window.open(`https://wa.me/?text=${encodeURIComponent(text)}`, "_blank", "noopener");
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function bindEvents() {
  $$(".tab").forEach((button) => button.addEventListener("click", () => switchTab(button.dataset.tab)));
  $("#searchInput").addEventListener("input", debounce(searchMilitares));
  $("#newMilitarBtn").addEventListener("click", () => {
    state.currentAtendimento = null;
    fillMilitarForm(null);
    $("#militarForm").reset();
    $("#atendimentoForm").reset();
    $("#searchInput").value = "";
    updateCurrentStatus();
  });
  $("#militarForm").addEventListener("submit", saveMilitar);
  $("#startBtn").addEventListener("click", startAtendimento);
  $("#closeBtn").addEventListener("click", closeAtendimento);
  $("#refreshBtn").addEventListener("click", () => {
    loadAtendimentos();
    loadResumo();
    toast("Atualizado.");
  });
  ["#filterQ", "#filterPelotao", "#filterStatus", "#filterHospital", "#filterData"].forEach((selector) => {
    $(selector).addEventListener("input", debounce(loadAtendimentos));
    $(selector).addEventListener("change", loadAtendimentos);
  });
  $("#clearFilters").addEventListener("click", () => {
    ["#filterQ", "#filterPelotao", "#filterStatus", "#filterHospital", "#filterData"].forEach((selector) => {
      $(selector).value = "";
    });
    loadAtendimentos();
  });
  $("#copyMessage").addEventListener("click", copyMessage);
  $("#shareMessage").addEventListener("click", shareMessage);
  $("#editAtendimentoForm").addEventListener("submit", saveEditedAtendimento);
  $("#cancelEdit").addEventListener("click", () => $("#editDialog").close());
  $("#deleteEdit").addEventListener("click", () => deleteAtendimento($("#editAtendimentoId").value));
}

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}

bindEvents();
updateCurrentStatus();
loadResumo().catch(() => {});
