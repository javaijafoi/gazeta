(function () {
  const THEME_KEY = 'gazeta.color_scheme';
  const QUEUE_KEY = 'gazeta.cartas_preview';
  const $ = (s) => document.querySelector(s);
  const $$ = (s) => Array.from(document.querySelectorAll(s));

  function esc(v) {
    return String(v == null ? '' : v).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  /* ---- Theme Override (System / Light / Dark) ---- */
  function currentThemeChoice() {
    try { return localStorage.getItem(THEME_KEY) || 'system'; } catch (e) { return 'system'; }
  }
  function applyThemeChoice(choice) {
    const val = choice === 'light' || choice === 'dark' ? choice : 'light dark';
    const meta = document.querySelector('meta[name="color-scheme"]');
    if (meta) meta.setAttribute('content', val);
    try {
      if (choice === 'system') localStorage.removeItem(THEME_KEY);
      else localStorage.setItem(THEME_KEY, choice);
    } catch (e) {}
    $$('[data-theme-btn]').forEach((b) => {
      b.setAttribute('aria-pressed', b.dataset.themeBtn === choice ? 'true' : 'false');
    });
  }
  function initThemeButtons() {
    const choice = currentThemeChoice();
    applyThemeChoice(choice);
    $$('[data-theme-btn]').forEach((b) => {
      b.addEventListener('click', () => applyThemeChoice(b.dataset.themeBtn));
    });
  }

  /* ---- Load Canonical Data ---- */
  async function loadAllData() {
    const [mundo, locais, npcs, artefatos, tramas, cartas, indice, eventosTxt] = await Promise.all([
      fetch('data/mundo.json').then((r) => r.json()),
      fetch('data/locais.json').then((r) => r.json()),
      fetch('data/npcs.json').then((r) => r.json()),
      fetch('data/artefatos.json').then((r) => r.json()),
      fetch('data/tramas.json').then((r) => r.json()),
      fetch('data/cartas.json').then((r) => r.json()),
      fetch('data/edicoes/indice.json').then((r) => r.json()),
      fetch('data/eventos.jsonl').then((r) => r.text())
    ]);
    const eventos = eventosTxt
      .split(/\r?\n/)
      .map((l) => l.trim())
      .filter(Boolean)
      .map((l) => JSON.parse(l));
    const eventosById = {};
    eventos.forEach((e) => { eventosById[e.id] = e; });
    return { mundo, locais, npcs, artefatos, tramas, cartas, indice, eventos, eventosById };
  }

  function showCorsWarning(err) {
    const slot = $('#cors-slot');
    if (!slot) return;
    slot.innerHTML =
      '<div class="cors-warn" role="alert"><strong>Abra por servidor HTTP local:</strong> ' +
      'o navegador bloqueia leitura direta de arquivos JSON via <code>file://</code>. ' +
      'Rode <code>python -m http.server 8000</code> na pasta da Gazeta e abra <code>http://localhost:8000</code>. ' +
      '(' + esc(err.message) + ')</div>';
  }

  function renderEvidence(bloco, data) {
    if (!bloco) return '';
    const tags = [];
    (bloco.evento_ids || []).forEach((eid) => {
      tags.push('<span class="ev-tag">EVT ' + esc(eid) + '</span>');
    });
    (bloco.npc_ids || []).forEach((nid) => {
      const n = data.npcs[nid];
      tags.push('<a class="ev-tag" href="almanaque.html#' + esc(nid) + '">' + esc(n ? n.nome : nid) + '</a>');
    });
    (bloco.artefato_ids || []).forEach((aid) => {
      const a = data.artefatos[aid];
      tags.push('<a class="ev-tag" href="almanaque.html#' + esc(aid) + '">' + esc(a ? a.nome : aid) + '</a>');
    });
    (bloco.local_ids || []).forEach((lid) => {
      const l = data.locais[lid];
      tags.push('<a class="ev-tag" href="mapa.html#' + esc(lid) + '">' + esc(l ? l.nome : lid) + '</a>');
    });

    const evLogs = (bloco.evento_ids || [])
      .map((eid) => data.eventosById[eid])
      .filter(Boolean)
      .map((ev) => '<div class="ev-raw"><strong>' + esc(ev.id) + '</strong> (' + esc(ev.turno_hora) + ' · ' + esc((data.locais[ev.local_id] || {}).nome || ev.local_id) + '): ' + esc(ev.resumo) + '</div>')
      .join('');

    return '<div class="evidence">' + tags.join('') + '</div>' +
      (evLogs ? '<details class="ev-details"><summary>Ver lastro no livro-razão (' + (bloco.evento_ids || []).length + ')</summary>' + evLogs + '</details>' : '');
  }

  /* ---- Page: index.html (Edição do Dia) ---- */
  async function initIndex(data) {
    const metas = (data.indice.edicoes || []).slice().sort((a, b) => b.numero - a.numero);
    const sel = $('#ed-select');
    if (sel) {
      sel.innerHTML = metas.map((m) => (
        '<option value="' + m.numero + '">Edição ' + String(m.numero).padStart(3, '0') + ' — ' + esc(m.data_ficcional) + '</option>'
      )).join('');
      const reqEd = Number(new URLSearchParams(location.search).get('ed'));
      const initialEd = metas.some((m) => m.numero === reqEd) ? reqEd : (metas[0] ? metas[0].numero : 1);
      sel.value = String(initialEd);
      sel.addEventListener('change', () => renderEdition(Number(sel.value), data));
      await renderEdition(initialEd, data);
    }
    initCartaForm(data);
  }

  async function renderEdition(num, data) {
    const meta = (data.indice.edicoes || []).find((m) => m.numero === num);
    if (!meta) return;
    const ed = await fetch('data/edicoes/' + meta.arquivo).then((r) => r.json());
    $('#ed-meta').textContent = 'Edição Nº ' + String(ed.numero).padStart(3, '0') + ' · ' + ed.data_ficcional + ' · ' + data.mundo.frequencia_radio;

    const m = ed.manchete;
    $('#ed-manchete').innerHTML =
      '<h2>Manchete</h2>' +
      '<h3>' + esc(m.titulo) + '</h3>' +
      '<p><strong>' + esc(m.subtitulo) + '</strong></p>' +
      '<p>' + esc(m.texto) + '</p>' +
      renderEvidence(m, data);

    const notasHtml = (ed.notas || []).map((n) => (
      '<article class="card"><h3>' + esc(n.titulo) + '</h3><p>' + esc(n.texto) + '</p>' + renderEvidence(n, data) + '</article>'
    )).join('');
    $('#ed-notas').innerHTML = notasHtml || '<p>Sem notas extras nesta tiragem.</p>';

    if (ed.coluna_radio) {
      const cr = ed.coluna_radio;
      $('#ed-radio').innerHTML = '<h2>Escuta da Madrugada</h2><h3>' + esc(cr.titulo) + '</h3><p>' + esc(cr.texto) + '</p>' + renderEvidence(cr, data);
    }

    const clas = (ed.classificados || []).map((c) => (
      '<div class="ev-raw"><strong>' + esc(c.titulo) + ':</strong> ' + esc(c.texto) + renderEvidence(c, data) + '</div>'
    )).join('');
    $('#ed-classificados').innerHTML = '<h2>Classificados &amp; Avisos</h2>' + (clas || '<p>Sem avisos.</p>');

    const respHtml = (ed.respostas_cartas || []).map((r) => (
      '<div class="ev-raw"><strong>' + esc(r.titulo) + ':</strong> ' + esc(r.texto) + renderEvidence(r, data) + '</div>'
    )).join('');
    const pendentes = data.cartas.filter((c) => c.status === 'pendente');
    $('#ed-cartas').innerHTML =
      '<h2>Correio da Redação</h2>' +
      (respHtml || '<p>Nenhuma carta respondida nesta edição.</p>') +
      '<p><strong>Na fila da redação (' + pendentes.length + '):</strong> ' +
      (pendentes.map((c) => esc(c.autor) + ' ("' + esc(c.texto.slice(0, 70)) + '...")').join('; ') || 'nenhuma pendente.') +
      '</p>';
  }

  function initCartaForm(data) {
    const form = $('#form-carta');
    if (!form) return;
    const out = $('#carta-out');
    const qList = $('#carta-local-queue');

    function renderQueue() {
      let arr = [];
      try { arr = JSON.parse(localStorage.getItem(QUEUE_KEY) || '[]'); } catch (e) {}
      if (!qList) return;
      qList.innerHTML = arr.length
        ? arr.map((c) => '<li><strong>' + esc(c.autor) + ':</strong> ' + esc(c.texto) + '</li>').join('')
        : '<li>Nenhuma carta simulada localmente ainda.</li>';
    }
    renderQueue();

    form.addEventListener('submit', (e) => {
      e.preventDefault();
      const autor = $('#carta-autor').value.trim();
      const texto = $('#carta-texto').value.trim();
      if (autor.length < 2 || texto.length < 10) {
        out.textContent = 'Preencha seu nome e uma mensagem de pelo menos 10 caracteres.';
        return;
      }
      const nextId = 'carta_' + String(data.cartas.length + 1).padStart(3, '0');
      const obj = {
        id: nextId,
        autor,
        texto,
        recebida_em: new Date().toISOString().slice(0, 10),
        status: 'pendente',
        respondida_na_edicao: null,
        evento_id: null
      };
      try {
        const arr = JSON.parse(localStorage.getItem(QUEUE_KEY) || '[]');
        arr.unshift(obj);
        localStorage.setItem(QUEUE_KEY, JSON.stringify(arr.slice(0, 5)));
      } catch (err) {}
      renderQueue();
      const cmd = 'python engine/add_carta.py --autor "' + autor.replace(/"/g, '\\"') + '" --texto "' + texto.replace(/"/g, '\\"') + '"';
      out.innerHTML =
        'Carta preparada para o próximo turno! Para gravar no repositório:<br>' +
        '<code>' + esc(cmd) + '</code>';
      form.reset();
    });
  }

  /* ---- Page: almanaque.html ---- */
  function initAlmanaque(data) {
    const tabs = $$('[role="tab"]');
    const panels = $$('[role="tabpanel"]');
    function activateTab(tab, focus) {
      tabs.forEach((t, i) => {
        const on = t === tab;
        t.setAttribute('aria-selected', on ? 'true' : 'false');
        t.tabIndex = on ? 0 : -1;
        panels[i].hidden = !on;
      });
      if (focus) tab.focus();
    }
    tabs.forEach((t, i) => {
      t.addEventListener('click', () => activateTab(t, false));
      t.addEventListener('keydown', (e) => {
        if (e.key === 'ArrowRight') { e.preventDefault(); activateTab(tabs[(i + 1) % tabs.length], true); }
        else if (e.key === 'ArrowLeft') { e.preventDefault(); activateTab(tabs[(i - 1 + tabs.length) % tabs.length], true); }
      });
    });

    function renderLists(q) {
      const term = (q || '').toLowerCase();

      const npcsHtml = Object.values(data.npcs)
        .filter((n) => !term || (n.nome + ' ' + n.papel + ' ' + n.memoria.map((m) => m.resumo).join(' ')).toLowerCase().includes(term))
        .map((n) => {
          const loc = data.locais[n.local_atual];
          const inv = (n.inventario || []).map((aid) => '<a class="ev-tag" href="#' + esc(aid) + '">' + esc((data.artefatos[aid] || {}).nome || aid) + '</a>').join('') || '<span class="badge">Mãos vazias</span>';
          const apr = (n.aprendizados || []).map((a) => '<li><strong>Ed. ' + a.edicao + ' (' + esc(a.evento_id) + '):</strong> ' + esc(a.habilidade) + '</li>').join('') || '<li>Nenhum aprendizado novo registrado ainda.</li>';
          const mem = (n.memoria || []).map((m) => '<li><strong>Ed. ' + m.edicao + ' · ' + esc(m.origem) + ':</strong> ' + esc(m.resumo) + '</li>').join('');
          return '<article class="card" id="' + esc(n.id) + '">' +
            '<h3>' + esc(n.nome) + ' <span class="badge ' + esc(n.status) + '">' + esc(n.status) + '</span></h3>' +
            '<p><strong>' + esc(n.papel) + '</strong> · Humor: ' + esc(n.humor) + ' · Local: <a href="mapa.html#' + esc(n.local_atual) + '">' + esc(loc ? loc.nome : n.local_atual) + '</a></p>' +
            '<p>Traços: ' + n.tracos.map(esc).join(', ') + '</p>' +
            '<p><strong>Inventário:</strong> ' + inv + '</p>' +
            '<h4>Aprendizados</h4><ul class="timeline-list">' + apr + '</ul>' +
            '<h4>Memória cronológica</h4><ul class="timeline-list">' + mem + '</ul>' +
            '</article>';
        }).join('');
      $('#list-npcs').innerHTML = npcsHtml || '<p>Nenhum NPC encontrado.</p>';

      const artsHtml = Object.values(data.artefatos)
        .filter((a) => !term || (a.nome + ' ' + a.descricao).toLowerCase().includes(term))
        .map((a) => {
          const dono = a.posse_tipo === 'npc' ? ((data.npcs[a.posse_id] || {}).nome || a.posse_id) : ((data.locais[a.posse_id] || {}).nome || a.posse_id);
          const props = (a.propriedades_descobertas || []).map((p) => '<li>' + esc(p) + '</li>').join('') || '<li>Nenhuma propriedade extra descoberta.</li>';
          const hist = (a.historico || []).map((h) => '<li><strong>Ed. ' + h.edicao + ' (' + esc(h.evento_id) + '):</strong> ' + esc(h.de) + ' → ' + esc(h.para) + ' — ' + esc(h.nota) + '</li>').join('');
          return '<article class="card" id="' + esc(a.id) + '">' +
            '<h3>' + esc(a.nome) + ' <span class="badge">' + esc(a.estado) + '</span></h3>' +
            '<p>' + esc(a.descricao) + '</p>' +
            '<p><strong>Posse atual:</strong> ' + esc(dono) + ' (<code>' + esc(a.posse_tipo + ':' + a.posse_id) + '</code>)</p>' +
            '<h4>Propriedades descobertas</h4><ul class="timeline-list">' + props + '</ul>' +
            '<h4>Cadeia de custódia</h4><ul class="timeline-list">' + hist + '</ul>' +
            '</article>';
        }).join('');
      $('#list-artefatos').innerHTML = artsHtml || '<p>Nenhum artefato encontrado.</p>';

      const tramasHtml = Object.values(data.tramas)
        .filter((t) => !term || (t.titulo + ' ' + t.proximo_gancho).toLowerCase().includes(term))
        .map((t) => {
          const steps = (t.etapas_concluidas || []).map((s) => '<li><strong>Ed. ' + s.edicao + ' (' + esc(s.evento_id) + '):</strong> ' + esc(s.texto) + '</li>').join('') || '<li>Sem etapas concluídas.</li>';
          return '<article class="card" id="' + esc(t.id) + '">' +
            '<h3>' + esc(t.titulo) + ' <span class="badge ' + esc(t.status) + '">' + esc(t.status) + '</span></h3>' +
            '<p><strong>Próximo gancho:</strong> ' + esc(t.proximo_gancho) + '</p>' +
            '<h4>Etapas registradas</h4><ul class="timeline-list">' + steps + '</ul>' +
            '</article>';
        }).join('');
      $('#list-tramas').innerHTML = tramasHtml || '<p>Nenhuma trama encontrada.</p>';
    }

    renderLists('');
    const searchInput = $('#alm-search');
    if (searchInput) searchInput.addEventListener('input', () => renderLists(searchInput.value));

    const hash = location.hash.replace('#', '');
    if (hash) {
      if (data.artefatos[hash]) activateTab($('#tab-art'), false);
      else if (data.tramas[hash]) activateTab($('#tab-tramas'), false);
      const target = document.getElementById(hash);
      if (target) target.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  }

  /* ---- Page: mapa.html ---- */
  function snapshotAtEdition(data, maxEd) {
    // Reconstrói locais de NPCs e posse de artefatos até maxEd
    const npcLoc = {};
    const artPos = {};
    // Estado inicial conhecido antes da edição 1
    const baseNpcLoc = {
      bia_gazeta: 'redacao_gazeta',
      seu_teofilo: 'oficina_teofilo',
      nono_bar: 'bar_do_nono',
      zeca_sebo: 'sebo_escadaria',
      dona_carmela: 'praca_dom_orione',
      dra_helena: 'teatro_neblina',
      marcos_motoboy: 'paroquia_achiropita',
      lucas_iluminador: 'subsolo_saracura'
    };
    Object.keys(data.npcs).forEach((nid) => {
      npcLoc[nid] = baseNpcLoc[nid] || data.npcs[nid].local_atual;
    });
    Object.values(data.artefatos).forEach((a) => {
      const h0 = a.historico && a.historico[0] ? a.historico[0].para : a.posse_tipo + ':' + a.posse_id;
      const [pt, pid] = h0.split(':');
      artPos[a.id] = { tipo: pt, id: pid };
      (a.historico || []).forEach((h) => {
        if (h.edicao <= maxEd) {
          const [t, p] = h.para.split(':');
          artPos[a.id] = { tipo: t, id: p };
        }
      });
    });
    data.eventos.filter((e) => e.edicao <= maxEd).forEach((ev) => {
      (ev.deltas || []).forEach((d) => {
        if (d.tipo === 'deslocamento' && d.npc_id && d.para) {
          npcLoc[d.npc_id] = d.para;
        }
      });
    });
    return { npcLoc, artPos };
  }

  function initMapa(data) {
    const sel = $('#map-ed');
    const maxEd = data.mundo.edicao_atual;
    if (sel) {
      let opts = '<option value="0">Estado inicial (Ed. 000)</option>';
      for (let i = 1; i <= maxEd; i++) {
        opts += '<option value="' + i + '">Após Edição ' + String(i).padStart(3, '0') + '</option>';
      }
      sel.innerHTML = opts;
      sel.value = String(maxEd);
    }

    let selectedLoc = location.hash.replace('#', '');
    if (!data.locais[selectedLoc]) selectedLoc = 'redacao_gazeta';

    function drawMap() {
      const edNum = sel ? Number(sel.value) : maxEd;
      const snap = snapshotAtEdition(data, edNum);
      const svg = $('#bixiga-svg');
      const locs = Object.values(data.locais);
      let lines = '';
      const drawn = new Set();
      locs.forEach((l) => {
        (l.conexoes || []).forEach((vizId) => {
          const key = [l.id, vizId].sort().join('--');
          if (drawn.has(key) || !data.locais[vizId]) return;
          drawn.add(key);
          const v = data.locais[vizId];
          lines += '<line x1="' + l.x + '" y1="' + l.y + '" x2="' + v.x + '" y2="' + v.y + '" stroke="currentColor" stroke-opacity="0.35" stroke-width="3" stroke-dasharray="6 4"/>';
        });
      });

      const nodes = locs.map((l) => {
        const npcsHere = Object.keys(snap.npcLoc).filter((nid) => snap.npcLoc[nid] === l.id);
        const active = l.id === selectedLoc ? ' active' : '';
        return '<g class="map-node' + active + '" data-loc="' + esc(l.id) + '" tabindex="0" role="button" aria-label="' + esc(l.nome) + '">' +
          '<circle cx="' + l.x + '" cy="' + l.y + '" r="18" fill="' + (l.id === selectedLoc ? 'var(--accent)' : 'var(--surface)') + '" stroke="var(--line)" stroke-width="3"/>' +
          '<text x="' + l.x + '" y="' + (l.y + 5) + '" text-anchor="middle" font-size="13" font-weight="700" fill="' + (l.id === selectedLoc ? 'var(--accent-ink)' : 'var(--ink)') + '">' + npcsHere.length + '</text>' +
          '<text x="' + l.x + '" y="' + (l.y + 34) + '" text-anchor="middle" font-size="12" font-weight="700" fill="var(--ink)">' + esc(l.nome) + '</text>' +
          '</g>';
      }).join('');

      svg.innerHTML = lines + nodes;
      $$('.map-node').forEach((g) => {
        const pick = () => { selectedLoc = g.dataset.loc; drawMap(); };
        g.addEventListener('click', pick);
        g.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pick(); } });
      });

      const loc = data.locais[selectedLoc];
      const npcsHere = Object.keys(snap.npcLoc)
        .filter((nid) => snap.npcLoc[nid] === selectedLoc)
        .map((nid) => '<li><a href="almanaque.html#' + esc(nid) + '">' + esc(data.npcs[nid].nome) + '</a> (' + esc(data.npcs[nid].status) + ')</li>')
        .join('') || '<li>Ninguém registrado aqui nesta edição.</li>';
      const artsHere = Object.keys(snap.artPos)
        .filter((aid) => snap.artPos[aid].tipo === 'local' && snap.artPos[aid].id === selectedLoc)
        .map((aid) => '<li><a href="almanaque.html#' + esc(aid) + '">' + esc(data.artefatos[aid].nome) + '</a></li>')
        .join('') || '<li>Nenhum artefato solto no local.</li>';
      const evsHere = data.eventos
        .filter((e) => e.edicao <= edNum && e.local_id === selectedLoc)
        .map((e) => '<li><strong>Ed. ' + e.edicao + ' (' + esc(e.id) + '):</strong> ' + esc(e.resumo) + '</li>')
        .join('') || '<li>Nenhum evento registrado aqui até esta edição.</li>';

      $('#loc-detail').innerHTML =
        '<h2>' + esc(loc.nome) + '</h2>' +
        '<p><strong>' + esc(loc.endereco) + '</strong> — ' + esc(loc.descricao) + '</p>' +
        '<p>Estado: <span class="badge">' + esc(loc.estado) + '</span></p>' +
        '<h3>Personagens no local (Ed. ' + String(edNum).padStart(3, '0') + ')</h3><ul class="timeline-list">' + npcsHere + '</ul>' +
        '<h3>Artefatos guardados no local</h3><ul class="timeline-list">' + artsHere + '</ul>' +
        '<h3>Eventos ocorridos aqui</h3><ul class="timeline-list">' + evsHere + '</ul>';
    }

    if (sel) sel.addEventListener('change', drawMap);
    drawMap();
  }

  /* ---- Page: sobre.html ---- */
  function initSobre(data) {
    const slot = $('#sobre-stats');
    if (!slot) return;
    slot.innerHTML =
      '<div class="ev-raw"><strong>Estado vivo carregado:</strong> Edição ' + String(data.mundo.edicao_atual).padStart(3, '0') +
      ' · ' + Object.keys(data.npcs).length + ' NPCs · ' + Object.keys(data.artefatos).length + ' artefatos · ' +
      Object.keys(data.locais).length + ' locais · ' + data.eventos.length + ' eventos no livro-razão.</div>';
  }

  initThemeButtons();
  const page = document.body.dataset.page;
  loadAllData()
    .then((data) => {
      if (page === 'index') return initIndex(data);
      if (page === 'almanaque') return initAlmanaque(data);
      if (page === 'mapa') return initMapa(data);
      if (page === 'sobre') return initSobre(data);
    })
    .catch((err) => showCorsWarning(err));
})();
