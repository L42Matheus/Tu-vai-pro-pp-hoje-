/* Artes pro story (1080x1920), desenhadas no próprio aparelho.
   A foto escolhida nunca é enviada ao servidor. */
(function () {
  const C = {
    noite: '#160f33', noite2: '#2a1a5e', milho: '#ffc73a', fogo: '#ff6b1a', brasa: '#e8461e',
    chita: '#e63970', mato: '#1fa67a', ceu: '#3b82f6', papel: '#fbf5ec', tinta: '#1f1633', tinta2: '#5d5475',
  };
  const TITULO = '"Bricolage Grotesque", "DM Sans", Arial, sans-serif';
  const TEXTO = '"DM Sans", Arial, sans-serif';
  const W = 1080, H = 1920;

  async function carregarFontes() {
    try {
      await Promise.all([
        document.fonts.load(`800 100px ${TITULO}`), document.fonts.load(`600 40px ${TITULO}`),
        document.fonts.load(`500 40px ${TEXTO}`), document.fonts.load(`700 40px ${TEXTO}`),
      ]);
    } catch (e) { /* sem rede: usa a fonte do sistema */ }
  }

  // ---------------------------------------------------------------- utilidades
  function fonte(peso, tam, fam) { return `${peso} ${tam}px ${fam || TITULO}`; }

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

  function pilula(ctx, texto, cx, y, fundo, cor, tam) {
    ctx.font = fonte(800, tam);
    const w = Math.min(ctx.measureText(texto).width + tam * 1.6, W - 120), h = tam * 2;
    retangulo(ctx, cx - w / 2, y, w, h, h / 2); ctx.fillStyle = fundo; ctx.fill();
    ctx.fillStyle = cor; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    textoAjustado(ctx, texto, cx, y + h / 2 + 2, w - tam, tam, 800);
    ctx.textBaseline = 'alphabetic';
  }

  function bandeirinhas(ctx, y0, sag, alpha, deslocamento) {
    const cores = [C.milho, C.chita, C.mato, C.ceu, C.fogo];
    ctx.save(); ctx.globalAlpha = alpha;
    ctx.strokeStyle = 'rgba(255,255,255,.4)'; ctx.lineWidth = 3;
    ctx.beginPath(); ctx.moveTo(-20, y0); ctx.quadraticCurveTo(W / 2, y0 + sag * 2, W + 20, y0); ctx.stroke();
    for (let i = 0; i < 15; i++) {
      const x = i * 78 + deslocamento, t = x / W, y = y0 + sag * 4 * t * (1 - t);
      ctx.fillStyle = cores[(i + (deslocamento ? 2 : 0)) % 5];
      ctx.beginPath(); ctx.moveTo(x - 26, y); ctx.lineTo(x + 26, y + 2); ctx.lineTo(x, y + 72); ctx.closePath(); ctx.fill();
    }
    ctx.restore();
  }

  function fundoNoite(ctx) {
    let g = ctx.createLinearGradient(0, 0, 0, H);
    g.addColorStop(0, C.noite); g.addColorStop(1, C.noite2);
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    g = ctx.createRadialGradient(W * .9, 0, 0, W * .9, 0, W);
    g.addColorStop(0, 'rgba(255,107,26,.5)'); g.addColorStop(1, 'rgba(255,107,26,0)');
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    g = ctx.createRadialGradient(W / 2, H + 100, 0, W / 2, H + 100, H * .55);
    g.addColorStop(0, 'rgba(255,107,26,.55)'); g.addColorStop(1, 'rgba(255,107,26,0)');
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    ctx.fillStyle = 'rgba(255,255,255,.75)';
    [[120, 420], [300, 560], [860, 380], [980, 640], [70, 900], [1010, 1080], [190, 1300], [800, 1520], [520, 300]]
      .forEach(([x, y]) => { ctx.beginPath(); ctx.arc(x, y, 3, 0, Math.PI * 2); ctx.fill(); });
    bandeirinhas(ctx, 40, 70, 1, 0);
    bandeirinhas(ctx, 150, 50, .55, 39);
  }

  // desenha a imagem cobrindo o retângulo (corta o excesso, como object-fit: cover)
  function cobrir(ctx, img, x, y, w, h) {
    const s = Math.max(w / img.width, h / img.height);
    const sw = w / s, sh = h / s;
    ctx.drawImage(img, (img.width - sw) / 2, (img.height - sh) / 2, sw, sh, x, y, w, h);
  }

  function semFoto(ctx, nome, x, y, w, h) {
    const g = ctx.createLinearGradient(x, y, x + w, y + h);
    g.addColorStop(0, '#ff8a3d'); g.addColorStop(1, C.brasa);
    ctx.fillStyle = g; ctx.fillRect(x, y, w, h);
    ctx.fillStyle = '#fff'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    ctx.font = fonte(800, Math.min(w, h) * .5);
    ctx.fillText((nome || '?').trim().charAt(0).toUpperCase(), x + w / 2, y + h / 2 + 8);
    ctx.textBaseline = 'alphabetic';
  }

  // ---------------------------------------------------------------- story do contador
  function desenharContador(canvas, d, foto) {
    const ctx = canvas.getContext('2d');
    canvas.width = W; canvas.height = H;
    fundoNoite(ctx);
    ctx.textAlign = 'center';
    ctx.fillStyle = C.milho; ctx.font = fonte(700, 40, TEXTO);
    ctx.letterSpacing = '10px'; ctx.fillText('MEU SÃO JOÃO 2027', W / 2, 330); ctx.letterSpacing = '0px';
    ctx.fillStyle = '#fff'; textoAjustado(ctx, 'Tu vai pro PP hoje?', W / 2, 420, W - 160, 84, 800);

    // foto no círculo com o anel de progresso
    const cx = W / 2, cy = 800, r = 250, frac = d.total ? Math.min(d.dias / d.total, 1) : 0;
    ctx.save(); ctx.beginPath(); ctx.arc(cx, cy, r, 0, Math.PI * 2); ctx.clip();
    if (foto) cobrir(ctx, foto, cx - r, cy - r, r * 2, r * 2); else semFoto(ctx, d.nome, cx - r, cy - r, r * 2, r * 2);
    ctx.restore();
    ctx.lineWidth = 30; ctx.lineCap = 'round';
    ctx.strokeStyle = 'rgba(255,255,255,.15)'; ctx.beginPath(); ctx.arc(cx, cy, r + 34, 0, Math.PI * 2); ctx.stroke();
    if (frac > 0) {
      ctx.strokeStyle = C.milho; ctx.beginPath();
      ctx.arc(cx, cy, r + 34, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * frac); ctx.stroke();
    }

    // placar
    ctx.fillStyle = '#fff'; ctx.font = fonte(800, 220);
    const dias = String(d.dias), tot = '/' + d.total;
    const wd = ctx.measureText(dias).width; ctx.font = fonte(800, 96); const wt = ctx.measureText(tot).width;
    const x0 = W / 2 - (wd + wt) / 2;
    ctx.textAlign = 'left'; ctx.font = fonte(800, 220); ctx.fillText(dias, x0, 1330);
    ctx.globalAlpha = .65; ctx.font = fonte(800, 96); ctx.fillText(tot, x0 + wd + 8, 1330); ctx.globalAlpha = 1;
    ctx.textAlign = 'center'; ctx.font = fonte(500, 42, TEXTO); ctx.fillStyle = 'rgba(255,255,255,.8)';
    ctx.fillText('dias vividos no Parque do Povo', W / 2, 1400);

    if (d.titulo) pilula(ctx, d.titulo, W / 2, 1450, C.milho, C.noite, 52);
    ctx.fillStyle = '#fff'; textoAjustado(ctx, d.nome, W / 2, 1640, W - 160, 64, 800);
    if (d.passe) { ctx.fillStyle = C.milho; ctx.font = fonte(700, 34, TEXTO); ctx.fillText('★ FORROZEIRO DO PASSE ★', W / 2, 1700); }
    ctx.fillStyle = 'rgba(255,255,255,.7)'; ctx.font = fonte(500, 32, TEXTO);
    ctx.fillText('Quem vai, vai junto • Campina Grande – PB', W / 2, 1850);
  }

  // ---------------------------------------------------------------- story do RG Junino
  function campo(ctx, rotulo, valor, x, y, maxW) {
    ctx.textAlign = 'left';
    ctx.fillStyle = C.tinta2; ctx.font = fonte(700, 22, TEXTO);
    ctx.letterSpacing = '2px'; ctx.fillText(rotulo.toUpperCase(), x, y); ctx.letterSpacing = '0px';
    ctx.fillStyle = C.tinta; textoAjustado(ctx, valor || '—', x, y + 44, maxW, 36, 700, TEXTO);
  }

  function carimbo(ctx, cx, cy, d, escala) {
    ctx.save(); ctx.translate(cx, cy); ctx.rotate(-0.22); ctx.scale(escala || 1, escala || 1);
    ctx.fillStyle = 'rgba(251,245,236,.85)'; ctx.beginPath(); ctx.arc(0, 0, 105, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = 'rgba(230,57,112,.85)'; ctx.fillStyle = 'rgba(230,57,112,.85)';
    ctx.lineWidth = 6; ctx.beginPath(); ctx.arc(0, 0, 105, 0, Math.PI * 2); ctx.stroke();
    ctx.lineWidth = 2; ctx.beginPath(); ctx.arc(0, 0, 90, 0, Math.PI * 2); ctx.stroke();
    ctx.textAlign = 'center';
    ctx.font = fonte(700, 20, TEXTO); ctx.fillText('DIAS NO PP', 0, -38);
    ctx.font = fonte(800, 64); ctx.fillText(`${d.dias}/${d.total}`, 0, 22);
    ctx.font = fonte(700, 18, TEXTO); ctx.fillText('SÃO JOÃO 2027', 0, 56);
    ctx.restore();
  }

  function desenharRG(canvas, d, foto) {
    const ctx = canvas.getContext('2d');
    canvas.width = W; canvas.height = H;
    fundoNoite(ctx);
    ctx.textAlign = 'center';
    ctx.fillStyle = C.milho; ctx.font = fonte(700, 40, TEXTO);
    ctx.letterSpacing = '10px'; ctx.fillText('MEU RG JUNINO', W / 2, 330); ctx.letterSpacing = '0px';
    ctx.fillStyle = '#fff'; textoAjustado(ctx, 'Tu vai pro PP hoje?', W / 2, 410, W - 160, 72, 800);

    // cartão
    const x = 60, y = 450, w = W - 120, h = 1260;
    ctx.save(); ctx.shadowColor = 'rgba(0,0,0,.45)'; ctx.shadowBlur = 50; ctx.shadowOffsetY = 20;
    retangulo(ctx, x, y, w, h, 36); ctx.fillStyle = C.papel; ctx.fill(); ctx.restore();
    ctx.save(); retangulo(ctx, x, y, w, h, 36); ctx.clip();
    // tramas de fundo
    ctx.strokeStyle = 'rgba(31,166,122,.08)'; ctx.lineWidth = 2;
    for (let i = -h; i < w; i += 26) { ctx.beginPath(); ctx.moveTo(x + i, y + h); ctx.lineTo(x + i + h, y); ctx.stroke(); }
    // faixa do topo
    const g = ctx.createLinearGradient(x, y, x + w, y);
    g.addColorStop(0, C.chita); g.addColorStop(1, C.fogo);
    ctx.fillStyle = g; ctx.fillRect(x, y, w, 170);
    ctx.restore();
    ctx.fillStyle = '#fff'; ctx.textAlign = 'center';
    textoAjustado(ctx, 'REGISTRO GERAL DO FORROZEIRO', W / 2, y + 78, w - 80, 46, 800);
    ctx.font = fonte(600, 28, TEXTO); ctx.fillText('São João de Campina Grande • Edição 2027', W / 2, y + 128);

    // foto 3x4
    const fx = x + 50, fy = y + 220, fw = 300, fh = 400;
    ctx.save(); retangulo(ctx, fx, fy, fw, fh, 18); ctx.clip();
    if (foto) cobrir(ctx, foto, fx, fy, fw, fh); else semFoto(ctx, d.nome, fx, fy, fw, fh);
    ctx.restore();
    ctx.lineWidth = 6; ctx.strokeStyle = '#fff'; retangulo(ctx, fx, fy, fw, fh, 18); ctx.stroke();

    // campos ao lado da foto
    const cx = fx + fw + 44, cw = x + w - 50 - cx;
    campo(ctx, 'Nome', d.nome, cx, fy + 30, cw);
    campo(ctx, 'Apelido junino', d.apelido, cx, fy + 140, cw);
    campo(ctx, 'Naturalidade', d.cidade, cx, fy + 250, cw);
    campo(ctx, 'Registro', d.rg, cx, fy + 360, cw);

    // campos de largura total
    const lx = x + 50, lw = (w - 100 - 40) / 2;
    campo(ctx, 'Tipo de forrozeiro', d.tipo, lx, fy + 480, w - 100 - 230);
    campo(ctx, 'Dança preferida', d.danca, lx, fy + 590, lw);
    campo(ctx, 'Comida do coração', d.comida, lx + lw + 40, fy + 590, lw);
    campo(ctx, 'Artista do coração', d.artista, lx, fy + 700, lw);
    campo(ctx, 'Filiação', 'Sanfona e Zabumba', lx + lw + 40, fy + 700, lw);
    campo(ctx, 'Emissão', d.emissao, lx, fy + 810, lw);
    campo(ctx, 'Validade', 'Enquanto houver forró', lx + lw + 40, fy + 810, lw);

    carimbo(ctx, x + w - 140, fy + 500, d, .78);

    // assinatura
    ctx.strokeStyle = 'rgba(31,22,51,.35)'; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.moveTo(lx, y + h - 70); ctx.lineTo(lx + 420, y + h - 70); ctx.stroke();
    ctx.fillStyle = C.tinta; ctx.textAlign = 'left';
    textoAjustado(ctx, d.nome, lx + 10, y + h - 82, 400, 44, 'italic 600', 'Georgia, serif');
    ctx.fillStyle = C.tinta2; ctx.font = fonte(600, 20, TEXTO); ctx.fillText('ASSINATURA DO(A) FORROZEIRO(A)', lx, y + h - 40);
    if (d.titulo) { ctx.textAlign = 'right'; ctx.fillStyle = C.brasa; textoAjustado(ctx, d.titulo, x + w - 50, y + h - 60, 400, 34, 800); }

    ctx.textAlign = 'center';
    if (d.passe) { ctx.fillStyle = C.milho; ctx.font = fonte(700, 34, TEXTO); ctx.fillText('★ FORROZEIRO DO PASSE ★', W / 2, 1775); }
    ctx.fillStyle = 'rgba(255,255,255,.85)'; ctx.font = fonte(700, 40, TEXTO);
    ctx.fillText('Tira o teu no Tu vai pro PP hoje?', W / 2, 1840);
    ctx.fillStyle = 'rgba(255,255,255,.6)'; ctx.font = fonte(500, 26, TEXTO);
    ctx.fillText('Documento de brincadeira, sem valor legal', W / 2, 1888);
  }

  window.TuVaiArtes = { carregarFontes, desenharContador, desenharRG };
})();
