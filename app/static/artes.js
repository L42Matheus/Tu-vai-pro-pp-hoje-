/* Artes pro story (1080x1920), desenhadas no próprio aparelho.
   A foto escolhida nunca é enviada ao servidor.
   Estilo: noite de São João em tons quentes, bandeirinhas de tecido, balão,
   e rodapé em xilogravura (sanfoneiro, fogueira, casario e igreja). */
(function () {
  const C = {
    milho: '#ffc73a', fogo: '#ff6b1a', brasa: '#e8461e', chita: '#e63970', mato: '#1fa67a',
    ceu: '#3b82f6', creme: '#fbe9cf', papel: '#fbf1df', tinta: '#22172e', vinho: '#7a2546',
    carimbo: '#d81f6a', xilo: '#f3d3a3', chao: '#3a1712',
  };
  const TITULO = '"Bricolage Grotesque", "DM Sans", Arial, sans-serif';
  const TEXTO = '"DM Sans", Arial, sans-serif';
  const CURSIVA = '"Dancing Script", "Brush Script MT", "Segoe Script", cursive';
  const W = 1080, H = 1920;

  async function carregarFontes() {
    try {
      await Promise.all([
        document.fonts.load(`800 100px ${TITULO}`), document.fonts.load(`600 40px ${TITULO}`),
        document.fonts.load(`500 40px ${TEXTO}`), document.fonts.load(`700 40px ${TEXTO}`),
        document.fonts.load(`700 60px ${CURSIVA}`),
      ]);
    } catch (e) { /* sem rede: usa a fonte do sistema */ }
  }

  // ---------------------------------------------------------------- utilidades
  const fonte = (peso, tam, fam) => `${peso} ${tam}px ${fam || TITULO}`;

  function aleatorio(semente) {
    let s = semente;
    return () => (s = (s * 16807) % 2147483647) / 2147483647;
  }

  function textoAjustado(ctx, texto, x, y, maxW, tam, peso, fam) {
    let t = tam;
    ctx.font = fonte(peso, t, fam);
    while (ctx.measureText(texto).width > maxW && t > 18) { t -= 2; ctx.font = fonte(peso, t, fam); }
    ctx.fillText(texto, x, y);
    return t;
  }

  function retangulo(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r);
    ctx.closePath();
  }

  function estrela(ctx, cx, cy, r, cor, pontas) {
    const n = pontas || 5;
    ctx.beginPath();
    for (let i = 0; i < n * 2; i++) {
      const raio = i % 2 ? r * 0.45 : r, a = -Math.PI / 2 + (i * Math.PI) / n;
      ctx.lineTo(cx + Math.cos(a) * raio, cy + Math.sin(a) * raio);
    }
    ctx.closePath(); ctx.fillStyle = cor; ctx.fill();
  }

  // traços de brilho ao lado de um texto
  function brilhos(ctx, cx, cy, lado, cor) {
    ctx.save(); ctx.strokeStyle = cor; ctx.lineWidth = 5; ctx.lineCap = 'round';
    [[-0.6, 26], [0, 30], [0.6, 26]].forEach(([ang, len]) => {
      const a = (lado < 0 ? Math.PI : 0) + ang * lado;
      ctx.beginPath();
      ctx.moveTo(cx + Math.cos(a) * 10, cy + Math.sin(a) * 10);
      ctx.lineTo(cx + Math.cos(a) * (10 + len), cy + Math.sin(a) * (10 + len));
      ctx.stroke();
    });
    ctx.restore();
  }

  // sublinhado em pincelada
  function pincelada(ctx, x1, x2, y, cor, largura) {
    ctx.save(); ctx.strokeStyle = cor; ctx.lineCap = 'round';
    ctx.lineWidth = largura || 7;
    ctx.beginPath(); ctx.moveTo(x1, y + 6); ctx.quadraticCurveTo((x1 + x2) / 2, y - 10, x2, y + 2); ctx.stroke();
    ctx.lineWidth = (largura || 7) * 0.45; ctx.globalAlpha = .7;
    ctx.beginPath(); ctx.moveTo(x1 + 40, y + 14); ctx.quadraticCurveTo((x1 + x2) / 2, y + 2, x2 - 30, y + 12); ctx.stroke();
    ctx.restore();
  }

  // ---------------------------------------------------------------- fundo
  function bandeirinhasTecido(ctx) {
    const rnd = aleatorio(11);
    const cores = [C.milho, C.chita, C.mato, C.ceu, C.fogo, '#f25c8a'];
    ctx.save();
    ctx.strokeStyle = 'rgba(255, 236, 210, .55)'; ctx.lineWidth = 3;
    ctx.beginPath(); ctx.moveTo(-20, 34); ctx.quadraticCurveTo(W / 2, 96, W + 20, 26); ctx.stroke();
    for (let i = 0; i < 12; i++) {
      const x = 30 + i * 92, t = (x + 20) / (W + 40);
      const y = 34 + (2 * (1 - t) * t * 62) - 8 * t;
      const w = 64, h = 82;
      ctx.save(); ctx.translate(x, y); ctx.rotate((rnd() - 0.5) * 0.14);
      ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(w, 0); ctx.lineTo(w, h); ctx.lineTo(w / 2, h - 20); ctx.lineTo(0, h); ctx.closePath();
      ctx.fillStyle = cores[i % cores.length]; ctx.fill();
      // trama do tecido
      ctx.save(); ctx.clip();
      ctx.strokeStyle = 'rgba(0,0,0,.10)'; ctx.lineWidth = 1.5;
      for (let k = 6; k < w; k += 7) { ctx.beginPath(); ctx.moveTo(k, 0); ctx.lineTo(k + (rnd() - .5) * 4, h); ctx.stroke(); }
      ctx.fillStyle = 'rgba(0,0,0,.18)'; ctx.fillRect(0, 0, w, 7);
      ctx.restore();
      ctx.restore();
    }
    ctx.restore();
  }

  function balao(ctx, cx, topo) {
    ctx.save();
    ctx.strokeStyle = 'rgba(255, 236, 210, .6)'; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.moveTo(cx, 0); ctx.lineTo(cx, topo); ctx.stroke();
    const larg = 52, a = topo + 18, b = topo + 70, c = topo + 130, d = topo + 182;
    const corpo = () => {
      ctx.beginPath(); ctx.moveTo(cx, a); ctx.lineTo(cx + larg, b); ctx.lineTo(cx + larg, c); ctx.lineTo(cx, d);
      ctx.lineTo(cx - larg, c); ctx.lineTo(cx - larg, b); ctx.closePath();
    };
    ctx.fillStyle = '#5a2a2a'; ctx.fillRect(cx - 14, topo, 28, 20);
    corpo(); ctx.save(); ctx.clip();
    [C.milho, C.mato, C.chita, C.ceu].forEach((cor, i) => { ctx.fillStyle = cor; ctx.fillRect(cx - larg + i * (larg / 2), a, larg / 2, d - a); });
    ctx.fillStyle = 'rgba(255,255,255,.18)'; ctx.fillRect(cx - larg, b, larg * 2, 6); ctx.fillRect(cx - larg, c - 6, larg * 2, 6);
    ctx.restore();
    corpo(); ctx.strokeStyle = 'rgba(255, 236, 210, .85)'; ctx.lineWidth = 3; ctx.stroke();
    ctx.beginPath(); ctx.moveTo(cx, a); ctx.lineTo(cx, d); ctx.stroke();
    ctx.strokeStyle = C.milho; ctx.lineWidth = 2;
    for (let k = -18; k <= 18; k += 6) { ctx.beginPath(); ctx.moveTo(cx + k * 0.4, d); ctx.lineTo(cx + k, d + 46); ctx.stroke(); }
    ctx.restore();
  }

  function fundoFesta(ctx) {
    let g = ctx.createLinearGradient(0, 0, W * 0.6, H);
    g.addColorStop(0, '#2c1540'); g.addColorStop(0.5, '#4a1d3c'); g.addColorStop(1, '#8e3a1b');
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    g = ctx.createRadialGradient(W * 1.05, H * 0.42, 0, W * 1.05, H * 0.42, W * 0.95);
    g.addColorStop(0, 'rgba(255, 120, 40, .42)'); g.addColorStop(1, 'rgba(255, 120, 40, 0)');
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    g = ctx.createRadialGradient(W / 2, H + 120, 0, W / 2, H + 120, H * 0.5);
    g.addColorStop(0, 'rgba(255, 140, 40, .55)'); g.addColorStop(1, 'rgba(255, 140, 40, 0)');
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    // grão de papel
    const rnd = aleatorio(7);
    for (let i = 0; i < 2600; i++) {
      ctx.fillStyle = rnd() > 0.5 ? 'rgba(255,255,255,.045)' : 'rgba(0,0,0,.06)';
      ctx.fillRect(rnd() * W, rnd() * H, 1 + rnd() * 2, 1 + rnd() * 2);
    }
    // vinheta
    g = ctx.createRadialGradient(W / 2, H / 2, H * 0.35, W / 2, H / 2, H * 0.75);
    g.addColorStop(0, 'rgba(0,0,0,0)'); g.addColorStop(1, 'rgba(0,0,0,.35)');
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);

    bandeirinhasTecido(ctx);
    balao(ctx, 1000, 96);
    estrela(ctx, 80, 175, 15, 'rgba(240, 190, 120, .85)');
    estrela(ctx, 96, 282, 11, 'rgba(240, 160, 100, .75)');
    estrela(ctx, 996, 380, 9, 'rgba(255, 220, 160, .6)');
  }

  // ---------------------------------------------------------------- rodapé em xilogravura
  function casa(ctx, x, chao, w, h, cor) {
    ctx.fillStyle = cor || '#e7b27c';
    ctx.fillRect(x, chao - h, w, h);
    ctx.fillStyle = '#6e2716';
    ctx.beginPath(); ctx.moveTo(x - 8, chao - h); ctx.lineTo(x + w / 2, chao - h - w * 0.32); ctx.lineTo(x + w + 8, chao - h); ctx.closePath(); ctx.fill();
    ctx.fillStyle = C.chao;
    ctx.fillRect(x + w * 0.42, chao - h * 0.55, w * 0.18, h * 0.55);
    ctx.fillRect(x + w * 0.12, chao - h * 0.72, w * 0.16, h * 0.22);
    ctx.fillRect(x + w * 0.72, chao - h * 0.72, w * 0.16, h * 0.22);
    ctx.strokeStyle = 'rgba(58,23,18,.5)'; ctx.lineWidth = 2;
    for (let k = x + 6; k < x + w; k += 12) { ctx.beginPath(); ctx.moveTo(k, chao - h + 4); ctx.lineTo(k - 4, chao - h + 14); ctx.stroke(); }
  }

  function igreja(ctx, x, chao) {
    ctx.fillStyle = '#efc391';
    ctx.fillRect(x, chao - 120, 150, 120);
    ctx.fillRect(x + 50, chao - 240, 64, 130);
    ctx.fillStyle = '#6e2716';
    ctx.beginPath(); ctx.moveTo(x + 44, chao - 240); ctx.lineTo(x + 82, chao - 290); ctx.lineTo(x + 120, chao - 240); ctx.closePath(); ctx.fill();
    ctx.beginPath(); ctx.moveTo(x - 8, chao - 120); ctx.lineTo(x + 75, chao - 160); ctx.lineTo(x + 158, chao - 120); ctx.closePath(); ctx.fill();
    ctx.strokeStyle = '#efc391'; ctx.lineWidth = 5;
    ctx.beginPath(); ctx.moveTo(x + 82, chao - 290); ctx.lineTo(x + 82, chao - 330); ctx.moveTo(x + 68, chao - 314); ctx.lineTo(x + 96, chao - 314); ctx.stroke();
    ctx.fillStyle = C.chao; ctx.beginPath(); ctx.arc(x + 82, chao - 205, 18, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = '#efc391'; ctx.lineWidth = 3;
    ctx.beginPath(); ctx.moveTo(x + 82, chao - 205); ctx.lineTo(x + 82, chao - 217); ctx.moveTo(x + 82, chao - 205); ctx.lineTo(x + 92, chao - 205); ctx.stroke();
    ctx.fillStyle = C.chao;
    ctx.beginPath(); ctx.moveTo(x + 58, chao); ctx.lineTo(x + 58, chao - 50); ctx.arc(x + 75, chao - 50, 17, Math.PI, 0); ctx.lineTo(x + 92, chao); ctx.fill();
    ctx.fillRect(x + 14, chao - 95, 22, 34); ctx.fillRect(x + 116, chao - 95, 22, 34);
  }

  function fogueira(ctx, cx, chao) {
    let g = ctx.createRadialGradient(cx, chao - 60, 0, cx, chao - 60, 230);
    g.addColorStop(0, 'rgba(255, 190, 80, .55)'); g.addColorStop(1, 'rgba(255, 120, 40, 0)');
    ctx.fillStyle = g; ctx.fillRect(cx - 240, chao - 300, 480, 320);
    ctx.strokeStyle = '#4a2214'; ctx.lineWidth = 16; ctx.lineCap = 'round';
    [[-70, 8, 60, -26], [70, 8, -60, -26], [-40, 14, 50, 6]].forEach(([x1, y1, x2, y2]) => {
      ctx.beginPath(); ctx.moveTo(cx + x1, chao + y1); ctx.lineTo(cx + x2, chao + y2); ctx.stroke();
    });
    const chama = (alt, larg, cor, dx) => {
      ctx.fillStyle = cor; ctx.beginPath();
      ctx.moveTo(cx + dx - larg, chao - 10);
      ctx.bezierCurveTo(cx + dx - larg, chao - alt * 0.5, cx + dx - larg * 0.2, chao - alt * 0.7, cx + dx, chao - alt);
      ctx.bezierCurveTo(cx + dx + larg * 0.3, chao - alt * 0.65, cx + dx + larg, chao - alt * 0.45, cx + dx + larg, chao - 10);
      ctx.closePath(); ctx.fill();
    };
    chama(190, 70, '#ff6b1a', 0); chama(150, 46, '#ff9a2e', -18); chama(130, 40, '#ff9a2e', 26);
    chama(100, 30, '#ffd166', 0); chama(60, 16, '#fff1c1', 4);
    ctx.fillStyle = '#ffd166';
    [[-70, -150], [44, -172], [86, -140], [-24, -182]].forEach(([dx, dy]) => { ctx.fillRect(cx + dx, chao + dy, 5, 5); });
  }

  function mandacaru(ctx, x, chao) {
    ctx.fillStyle = '#2f4a2a';
    retangulo(ctx, x, chao - 150, 26, 150, 12); ctx.fill();
    retangulo(ctx, x - 30, chao - 110, 22, 60, 10); ctx.fill();
    retangulo(ctx, x - 30, chao - 70, 40, 18, 9); ctx.fill();
    retangulo(ctx, x + 30, chao - 130, 22, 56, 10); ctx.fill();
    retangulo(ctx, x + 16, chao - 90, 36, 18, 9); ctx.fill();
  }

  function sanfoneiro(ctx, x, chao) {
    const pele = '#c58456', roupa = C.xilo, escuro = C.chao;
    // corpo
    ctx.fillStyle = roupa;
    ctx.beginPath(); ctx.moveTo(x + 40, chao); ctx.lineTo(x + 70, chao - 150); ctx.lineTo(x + 190, chao - 150); ctx.lineTo(x + 230, chao); ctx.closePath(); ctx.fill();
    ctx.strokeStyle = 'rgba(58,23,18,.35)'; ctx.lineWidth = 2;
    for (let k = 0; k < 6; k++) { ctx.beginPath(); ctx.moveTo(x + 80 + k * 20, chao - 140); ctx.lineTo(x + 70 + k * 26, chao); ctx.stroke(); }
    // cabeça olhando pro céu
    ctx.fillStyle = pele; ctx.beginPath(); ctx.ellipse(x + 132, chao - 196, 40, 46, -0.35, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = escuro; ctx.beginPath(); ctx.arc(x + 150, chao - 204, 4, 0, Math.PI * 2); ctx.fill();
    // chapéu de couro (meia-lua com estrelas)
    ctx.save(); ctx.translate(x + 120, chao - 236); ctx.rotate(-0.35);
    ctx.fillStyle = '#d9a86c';
    ctx.beginPath(); ctx.ellipse(0, 6, 92, 20, 0, 0, Math.PI * 2); ctx.fill();
    ctx.beginPath(); ctx.moveTo(-62, 4); ctx.quadraticCurveTo(0, -92, 62, 4); ctx.closePath(); ctx.fill();
    ctx.strokeStyle = escuro; ctx.lineWidth = 3;
    ctx.beginPath(); ctx.moveTo(-62, 4); ctx.quadraticCurveTo(0, -92, 62, 4); ctx.stroke();
    estrela(ctx, -24, -24, 9, escuro); estrela(ctx, 2, -40, 9, escuro); estrela(ctx, 28, -24, 9, escuro);
    ctx.restore();
    // sanfona
    ctx.save(); ctx.translate(x + 132, chao - 92); ctx.rotate(-0.12);
    ctx.fillStyle = '#7a2a1a'; ctx.fillRect(-92, -44, 40, 88);
    for (let k = 0; k < 9; k++) { ctx.fillStyle = k % 2 ? C.xilo : '#b5442a'; ctx.fillRect(-52 + k * 10, -40, 10, 80); }
    ctx.fillStyle = '#f7ead2'; ctx.fillRect(38, -46, 46, 92);
    ctx.fillStyle = escuro; for (let k = 0; k < 5; k++) ctx.fillRect(46, -38 + k * 17, 30, 7);
    ctx.restore();
    // mãos
    ctx.fillStyle = pele;
    ctx.beginPath(); ctx.arc(x + 48, chao - 92, 15, 0, Math.PI * 2); ctx.fill();
    ctx.beginPath(); ctx.arc(x + 214, chao - 108, 15, 0, Math.PI * 2); ctx.fill();
  }

  function paisagem(ctx, topo) {
    const chao = H - 70;
    // morros ao fundo
    ctx.fillStyle = 'rgba(58, 23, 18, .55)';
    ctx.beginPath(); ctx.moveTo(0, chao - 40);
    ctx.quadraticCurveTo(260, chao - 120, 520, chao - 50); ctx.quadraticCurveTo(800, chao - 130, W, chao - 60);
    ctx.lineTo(W, H); ctx.lineTo(0, H); ctx.closePath(); ctx.fill();
    casa(ctx, 330, chao, 110, 78, '#dba06c');
    casa(ctx, 660, chao, 120, 90);
    casa(ctx, 790, chao, 96, 72, '#dba06c');
    igreja(ctx, 905, chao);
    // bandeirinhas pequenas entre as casas
    ctx.strokeStyle = 'rgba(255, 236, 210, .6)'; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.moveTo(660, chao - 115); ctx.quadraticCurveTo(760, chao - 95, 905, chao - 150); ctx.stroke();
    const mini = [C.milho, C.chita, C.mato, C.ceu, C.fogo];
    for (let i = 0; i < 9; i++) {
      const t = i / 8, px = 670 + t * 225, py = chao - 112 + Math.sin(t * Math.PI) * 14 - t * 32;
      ctx.fillStyle = mini[i % 5]; ctx.beginPath(); ctx.moveTo(px - 9, py); ctx.lineTo(px + 9, py); ctx.lineTo(px, py + 20); ctx.fill();
    }
    mandacaru(ctx, 285, chao);
    // chão
    ctx.fillStyle = C.chao;
    ctx.beginPath(); ctx.moveTo(0, chao); ctx.quadraticCurveTo(W / 2, chao - 18, W, chao + 4); ctx.lineTo(W, H); ctx.lineTo(0, H); ctx.closePath(); ctx.fill();
    ctx.strokeStyle = 'rgba(243, 211, 163, .18)'; ctx.lineWidth = 2;
    for (let k = 0; k < 8; k++) { ctx.beginPath(); ctx.moveTo(40 + k * 130, chao + 26 + (k % 2) * 14); ctx.lineTo(110 + k * 130, chao + 20 + (k % 2) * 14); ctx.stroke(); }
    fogueira(ctx, 540, chao + 10);
    sanfoneiro(ctx, -10, H);
  }

  // ---------------------------------------------------------------- foto
  function cobrir(ctx, img, x, y, w, h) {
    const s = Math.max(w / img.width, h / img.height);
    const sw = w / s, sh = h / s;
    ctx.drawImage(img, (img.width - sw) / 2, (img.height - sh) / 2, sw, sh, x, y, w, h);
  }

  function ornamentosCantos(ctx, x, y, w, h) {
    ctx.save(); ctx.strokeStyle = 'rgba(255, 240, 220, .9)'; ctx.lineWidth = 2.5; ctx.lineCap = 'round';
    [[x + 14, y + 14, 0], [x + w - 14, y + 14, Math.PI / 2], [x + w - 14, y + h - 14, Math.PI], [x + 14, y + h - 14, -Math.PI / 2]]
      .forEach(([cx, cy, rot]) => {
        ctx.save(); ctx.translate(cx, cy); ctx.rotate(rot);
        for (let k = 0; k < 5; k++) {
          const a = (k / 4) * (Math.PI / 2);
          ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(Math.cos(a) * 34, Math.sin(a) * 34); ctx.stroke();
        }
        ctx.beginPath(); ctx.arc(0, 0, 40, 0.1, Math.PI / 2 - 0.1); ctx.stroke();
        ctx.restore();
      });
    ctx.restore();
  }

  function semFoto(ctx, nome, x, y, w, h, ornamentos) {
    const g = ctx.createLinearGradient(x, y, x + w, y + h);
    g.addColorStop(0, '#ff8a3d'); g.addColorStop(1, C.brasa);
    ctx.fillStyle = g; ctx.fillRect(x, y, w, h);
    if (ornamentos) ornamentosCantos(ctx, x, y, w, h);
    ctx.fillStyle = '#fff'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    ctx.font = fonte(800, Math.min(w, h) * 0.5);
    ctx.fillText((nome || '?').trim().charAt(0).toUpperCase(), x + w / 2, y + h / 2 + 8);
    ctx.textBaseline = 'alphabetic';
  }

  // ---------------------------------------------------------------- cabeçalho comum das artes
  function cabecalhoArte(ctx, rotulo) {
    ctx.textAlign = 'center';
    ctx.fillStyle = C.milho; ctx.font = fonte(800, 44, TEXTO);
    ctx.letterSpacing = '10px'; ctx.fillText(rotulo, W / 2 + 5, 192); ctx.letterSpacing = '0px';
    const larg = ctx.measureText(rotulo).width + rotulo.length * 10;
    brilhos(ctx, W / 2 - larg / 2 - 34, 178, -1, C.milho);
    brilhos(ctx, W / 2 + larg / 2 + 34, 178, 1, C.milho);
    ctx.save(); ctx.shadowColor = 'rgba(0,0,0,.35)'; ctx.shadowBlur = 12; ctx.shadowOffsetY = 4;
    ctx.fillStyle = C.creme; textoAjustado(ctx, 'Tu vai pro PP hoje?', W / 2, 286, 820, 94, 800);
    ctx.restore();
    pincelada(ctx, 330, 750, 318, C.fogo, 7);
  }

  // ---------------------------------------------------------------- story do contador
  function pilula(ctx, texto, cx, y, fundo, cor, tam) {
    ctx.font = fonte(800, tam);
    const w = Math.min(ctx.measureText(texto).width + tam * 1.6, W - 120), h = tam * 2;
    retangulo(ctx, cx - w / 2, y, w, h, h / 2); ctx.fillStyle = fundo; ctx.fill();
    ctx.fillStyle = cor; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    textoAjustado(ctx, texto, cx, y + h / 2 + 2, w - tam, tam, 800);
    ctx.textBaseline = 'alphabetic';
  }

  function desenharContador(canvas, d, foto) {
    const ctx = canvas.getContext('2d');
    canvas.width = W; canvas.height = H;
    fundoFesta(ctx);
    cabecalhoArte(ctx, 'MEU SÃO JOÃO 2027');

    const cx = W / 2, cy = 680, r = 220, frac = d.total ? Math.min(d.dias / d.total, 1) : 0;
    ctx.save(); ctx.beginPath(); ctx.arc(cx, cy, r, 0, Math.PI * 2); ctx.clip();
    if (foto) cobrir(ctx, foto, cx - r, cy - r, r * 2, r * 2); else semFoto(ctx, d.nome, cx - r, cy - r, r * 2, r * 2, true);
    ctx.restore();
    ctx.lineWidth = 8; ctx.strokeStyle = C.creme; ctx.beginPath(); ctx.arc(cx, cy, r + 4, 0, Math.PI * 2); ctx.stroke();
    ctx.lineWidth = 28; ctx.lineCap = 'round';
    ctx.strokeStyle = 'rgba(255,255,255,.15)'; ctx.beginPath(); ctx.arc(cx, cy, r + 36, 0, Math.PI * 2); ctx.stroke();
    if (frac > 0) {
      ctx.strokeStyle = C.milho; ctx.beginPath();
      ctx.arc(cx, cy, r + 36, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * frac); ctx.stroke();
    }

    ctx.fillStyle = C.creme; ctx.font = fonte(800, 210);
    const dias = String(d.dias), tot = '/' + d.total;
    const wd = ctx.measureText(dias).width; ctx.font = fonte(800, 92); const wt = ctx.measureText(tot).width;
    const x0 = W / 2 - (wd + wt) / 2;
    ctx.textAlign = 'left'; ctx.font = fonte(800, 210); ctx.fillText(dias, x0, 1160);
    ctx.globalAlpha = .7; ctx.font = fonte(800, 92); ctx.fillText(tot, x0 + wd + 8, 1160); ctx.globalAlpha = 1;
    ctx.textAlign = 'center'; ctx.font = fonte(500, 40, TEXTO); ctx.fillStyle = 'rgba(251,233,207,.85)';
    ctx.fillText('dias vividos no Parque do Povo', W / 2, 1228);
    if (d.titulo) pilula(ctx, d.titulo, W / 2, 1268, C.milho, '#2c1540', 48);

    ctx.fillStyle = C.creme; textoAjustado(ctx, d.nome, W / 2, 1440, W - 200, 66, 800);
    if (d.passe) {
      ctx.fillStyle = C.milho; ctx.font = fonte(800, 34, TEXTO); ctx.fillText('★  FORROZEIRO DO PASSE  ★', W / 2, 1500);
    }
    ctx.fillStyle = 'rgba(251,233,207,.8)'; ctx.font = fonte(600, 32, TEXTO);
    ctx.fillText('Quem vai, vai junto • Campina Grande – PB', W / 2, 1572);
    paisagem(ctx);
  }

  // ---------------------------------------------------------------- story do RG Junino
  function rotuloValor(ctx, rotulo, valor, x, y, maxW, tamValor) {
    ctx.textAlign = 'left';
    ctx.fillStyle = C.vinho; ctx.font = fonte(700, 23, TEXTO);
    ctx.letterSpacing = '1.5px'; ctx.fillText(rotulo.toUpperCase(), x, y); ctx.letterSpacing = '0px';
    ctx.fillStyle = C.tinta; textoAjustado(ctx, valor || '—', x, y + 40, maxW, tamValor || 38, 800);
  }

  function linha(ctx, x1, y1, x2, y2, cor, largura) {
    ctx.strokeStyle = cor || 'rgba(122,37,70,.22)'; ctx.lineWidth = largura || 2;
    ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
  }

  function carimbo(ctx, cx, cy, d) {
    ctx.save(); ctx.translate(cx, cy); ctx.rotate(-0.16);
    ctx.strokeStyle = C.carimbo; ctx.fillStyle = C.carimbo; ctx.globalAlpha = .9;
    ctx.lineWidth = 7; ctx.beginPath(); ctx.arc(0, 0, 122, 0, Math.PI * 2); ctx.stroke();
    ctx.lineWidth = 3; ctx.beginPath(); ctx.arc(0, 0, 104, 0, Math.PI * 2); ctx.stroke();
    ctx.textAlign = 'center';
    ctx.font = fonte(800, 30, TEXTO); ctx.fillText('DIAS NO PP', 0, -40);
    ctx.font = fonte(800, 80); ctx.fillText(`${d.dias}/${d.total}`, 0, 30);
    ctx.font = fonte(800, 24, TEXTO); ctx.fillText('SÃO JOÃO 2027', 0, 66);
    estrela(ctx, 0, -84, 10, C.carimbo); estrela(ctx, 0, 90, 10, C.carimbo);
    ctx.restore();
  }

  function desenharRG(canvas, d, foto) {
    const ctx = canvas.getContext('2d');
    canvas.width = W; canvas.height = H;
    fundoFesta(ctx);
    cabecalhoArte(ctx, 'MEU RG JUNINO');

    // cartão
    const x = 66, y = 366, w = W - 132, h = 1100;
    ctx.save(); ctx.shadowColor = 'rgba(0,0,0,.5)'; ctx.shadowBlur = 50; ctx.shadowOffsetY = 22;
    retangulo(ctx, x, y, w, h, 34); ctx.fillStyle = C.papel; ctx.fill(); ctx.restore();
    ctx.save(); retangulo(ctx, x, y, w, h, 34); ctx.clip();
    ctx.strokeStyle = 'rgba(160, 110, 60, .07)'; ctx.lineWidth = 2;
    for (let i = -h; i < w; i += 22) { ctx.beginPath(); ctx.moveTo(x + i, y + h); ctx.lineTo(x + i + h, y); ctx.stroke(); }
    const gc = ctx.createLinearGradient(x, y, x + w, y);
    gc.addColorStop(0, '#e2336d'); gc.addColorStop(1, '#ff7a1f');
    ctx.fillStyle = gc; ctx.fillRect(x, y, w, 148);
    ctx.restore();

    ctx.fillStyle = '#fff'; ctx.textAlign = 'center';
    textoAjustado(ctx, 'REGISTRO GERAL DO FORROZEIRO', W / 2, y + 74, w - 90, 48, 800);
    ctx.font = fonte(600, 30, TEXTO);
    const sub = 'São João de Campina Grande • Edição 2027';
    ctx.fillText(sub, W / 2, y + 122);
    const ws = ctx.measureText(sub).width;
    linha(ctx, W / 2 - ws / 2 - 60, y + 112, W / 2 - ws / 2 - 20, y + 112, 'rgba(255,255,255,.85)', 3);
    linha(ctx, W / 2 + ws / 2 + 20, y + 112, W / 2 + ws / 2 + 60, y + 112, 'rgba(255,255,255,.85)', 3);

    // foto 3x4 com moldura
    const fx = x + 44, fy = y + 184, fw = 290, fh = 334;
    ctx.save(); ctx.shadowColor = 'rgba(0,0,0,.25)'; ctx.shadowBlur = 14; ctx.shadowOffsetY = 6;
    retangulo(ctx, fx - 7, fy - 7, fw + 14, fh + 14, 20); ctx.fillStyle = '#fff'; ctx.fill(); ctx.restore();
    ctx.save(); retangulo(ctx, fx, fy, fw, fh, 14); ctx.clip();
    if (foto) cobrir(ctx, foto, fx, fy, fw, fh); else semFoto(ctx, d.nome, fx, fy, fw, fh, true);
    ctx.restore();

    // dados ao lado da foto (o carimbo fica à direita)
    const cx = fx + fw + 46;
    rotuloValor(ctx, 'Nome', d.nome, cx, fy + 12, 330, 40);
    rotuloValor(ctx, 'Apelido junino', d.apelido, cx, fy + 100, 300);
    rotuloValor(ctx, 'Naturalidade', d.cidade, cx, fy + 188, 300);
    rotuloValor(ctx, 'Registro', d.rg, cx, fy + 276, 520);
    carimbo(ctx, x + w - 150, fy + 150, d);

    // grade de baixo: duas colunas com linhas
    const gy = fy + fh + 36;
    linha(ctx, x + 40, gy, x + w - 40, gy);
    const lx = x + 58, rx = x + w / 2 + 34, colW = w / 2 - 110, passo = 94;
    linha(ctx, x + w / 2, gy + 22, x + w / 2, gy + passo * 4 - 10);
    const esq = [['Tipo de forrozeiro', d.tipo], ['Dança preferida', d.danca], ['Artista do coração', d.artista], ['Emissão', d.emissao]];
    const dir = [['Comida do coração', d.comida], ['Filiação', 'Sanfona e Zabumba'], ['Validade', 'Enquanto houver forró']];
    esq.forEach(([r, v], i) => {
      rotuloValor(ctx, r, v, lx, gy + 42 + i * passo, colW, 36);
      if (i < esq.length - 1) linha(ctx, lx, gy + 70 + i * passo + 24, lx + colW, gy + 70 + i * passo + 24);
    });
    dir.forEach(([r, v], i) => {
      rotuloValor(ctx, r, v, rx, gy + 42 + i * passo, colW + 20, 36);
      linha(ctx, rx, gy + 70 + i * passo + 24, rx + colW + 20, gy + 70 + i * passo + 24);
    });

    // assinatura e título
    const ay = y + h - 76;
    ctx.fillStyle = C.tinta; ctx.textAlign = 'left';
    textoAjustado(ctx, d.nome, lx + 30, ay - 18, 360, 70, 700, CURSIVA);
    linha(ctx, lx, ay, lx + 400, ay, 'rgba(34,23,46,.45)', 2);
    ctx.fillStyle = C.tinta; ctx.font = fonte(600, 20, TEXTO); ctx.textAlign = 'left';
    ctx.fillText('ASSINATURA DO(A) FORROZEIRO(A)', lx + 30, ay + 30);
    linha(ctx, x + w / 2 - 10, ay - 70, x + w / 2 - 10, ay + 36);
    if (d.titulo) {
      ctx.textAlign = 'center'; ctx.fillStyle = C.brasa;
      const tam = textoAjustado(ctx, d.titulo, x + w * 0.74, ay - 4, 330, 42, 'italic 800');
      const tw = ctx.measureText(d.titulo).width;
      brilhos(ctx, x + w * 0.74 - tw / 2 - 22, ay - 16, -1, C.brasa);
      brilhos(ctx, x + w * 0.74 + tw / 2 + 22, ay - 16, 1, C.brasa);
    }

    // textos de baixo
    ctx.textAlign = 'center';
    if (d.passe) {
      ctx.fillStyle = C.milho; ctx.font = fonte(800, 40, TEXTO);
      ctx.fillText('★  FORROZEIRO DO PASSE  ★', W / 2, 1530);
      pincelada(ctx, 360, 720, 1552, 'rgba(255, 199, 58, .8)', 4);
    }
    ctx.fillStyle = C.creme; textoAjustado(ctx, 'Tira o teu no Tu vai pro PP hoje?', W / 2, 1612, W - 160, 48, 800);
    ctx.fillStyle = 'rgba(251,233,207,.75)'; ctx.font = fonte(500, 27, TEXTO);
    ctx.fillText('Documento de brincadeira, sem valor legal.', W / 2, 1656);
    paisagem(ctx);
  }

  window.TuVaiArtes = { carregarFontes, desenharContador, desenharRG };
})();
