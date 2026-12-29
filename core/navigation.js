// PDF outlines are plain text. Preserve raw TeX for matching links, while
// spelling common symbols in short heading formulas as Unicode for readers.
function bookmarkMath(tex) {
  const symbols = {
    alpha:'α', beta:'β', gamma:'γ', delta:'δ', Delta:'Δ', theta:'θ',
    lambda:'λ', mu:'μ', rho:'ρ', tau:'τ', phi:'φ', pi:'π', sigma:'σ',
    omega:'ω', Gamma:'Γ', infty:'∞', approx:'≈', times:'×', pm:'±'
  }
  return tex.replace(/\^\{?\\circ\}?/g,'°')
    .replace(/_\\infty\b/g,'∞')
    .replace(/\\(?:mathrm|text)\{([^{}]+)\}/g,'$1')
    .replace(/\\([A-Za-z]+)/g,(all,name)=>symbols[name] ?? all)
    .replace(/\\%/g,'%')
}

// Only markers recognized by the Markdown parser get here. Never interpret
// arbitrary raw HTML. Consecutive IDs may address the same heading.
function collectAliases(source, headings, key, warnings) {
  const ids = new Map()
  const indexes = new Map(headings.map((h,i)=>[h,i]))
  let pending = []
  for (const block of [...source.children]) {
    const marker = block.querySelector(':scope > [data-anchor]')
    if (marker && block.childElementCount===1 && !block.textContent.trim()) {
      pending.push(marker.dataset.anchor)
      block.remove()
      continue
    }
    for (const id of pending) {
      if (!indexes.has(block)) warnings.push('定位标记后需要紧接标题「'+id+'」')
      else if (ids.has(key(id))) warnings.push('定位标记重复，使用首个位置「'+id+'」')
      else ids.set(key(id),indexes.get(block))
    }
    pending = []
  }
  for (const id of pending) warnings.push('定位标记后缺少标题「'+id+'」')
  return ids
}

function prepareNavigation(source, headings, math, warnings) {
  const key = text => text.normalize('NFKC').trim().replace(/\s+/g, ' ').toLowerCase()
  const slug = text => key(text).replace(/[^\p{L}\p{N}_\s-]/gu, '').replace(/\s+/g, '-')
  const names = new Map(), slugs = new Map()
  const ids = collectAliases(source, headings, key, warnings)
  headings.forEach((heading, index) => {
    const copy = heading.cloneNode(true)
    const formulas = [...copy.querySelectorAll('[data-math]')]
    for (const m of formulas) m.textContent = math[+m.dataset.math][1]
    const label = copy.textContent.trim()
    for (const m of formulas) m.textContent = bookmarkMath(m.textContent)
    heading.dataset.label = copy.textContent.trim()
    for (const name of [label,heading.dataset.label]) {
      if (!names.has(key(name))) names.set(key(name), index)
    }
    const base = slug(label)
    let id = base, i = 1
    while (slugs.has(id)) id = base + '-' + i++
    if (base) slugs.set(id, index)
  })
  const missing = new Set()
  let count = 0
  for (const a of source.querySelectorAll('a[data-section],a[href^="#"]')) {
    let target = a.dataset.section ?? a.getAttribute('href').slice(1)
    a.removeAttribute('href')
    try { target = decodeURIComponent(target) } catch { /* literal percent sign */ }
    const id = ids.get(key(target)) ?? names.get(key(target)) ?? slugs.get(slug(target))
    if (id === undefined) {
      if (!missing.has(target)) warnings.push('没有找到对应的章节标题「' + target + '」')
      missing.add(target)
      a.removeAttribute('data-section')
      a.className = 'unresolved'
    } else {
      a.dataset.dest = id
      count++
    }
  }
  // Local files will not travel with a phone PDF. Keep their labels readable
  // and surface referenced page numbers without embedding or launching files.
  for (const link of source.querySelectorAll('a[href]')) {
    const href = link.getAttribute('href')
    if (/^(https?:|mailto:)/i.test(href)) continue
    const page = href.match(/\.pdf#page=(\d+)\b/i)
    if (page) link.append('（第 '+page[1]+' 页）')
    link.removeAttribute('href')
    link.className = 'unresolved'
  }
  return count
}

function linkRects(pages) {
  const links = []
  for (const [index, page] of pages.entries()) {
    const origin = page.getBoundingClientRect()
    for (const a of page.querySelectorAll('a[data-dest]')) {
      for (const r of a.getClientRects()) {
        if (r.width && r.height) {
          links.push([index, +a.dataset.dest, r.left-origin.left, r.top-origin.top,
                      r.right-origin.left, r.bottom-origin.top])
        }
      }
    }
  }
  return links
}
