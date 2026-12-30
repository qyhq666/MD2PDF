// A MathJax line has one outer SVG. Stretchy delimiters can contain more
// SVGs of their own, which are glyphs, not separately measurable lines.
const mathImage = 'mjx-container > svg'
const minLineScale = .91
const boxWidth = el => el.getBoundingClientRect().width
const innerWidthOf = el => {
  const style = getComputedStyle(el)
  return boxWidth(el) - ['paddingLeft','paddingRight','borderLeftWidth','borderRightWidth']
    .reduce((sum, prop) => sum + parseFloat(style[prop]), 0)
}

// Look only for top-level relation signs or a deliberate gap between
// expressions. Leave TeX groups, paired delimiters and nested environments intact.
function alignedBreaks(row) {
  const positions = []
  let depth = 0, aligned = false
  for (const m of row.matchAll(/\\[a-zA-Z]+|\\.|./gs)) {
    const op = m[0]
    if (['{','(','[','\\left'].includes(op)) depth++
    else if (['}',')',']','\\right'].includes(op)) depth--
    if (depth !== 0) continue
    if (op === '&') {
      if (aligned) return [] // multiple pairs of alignment columns
      aligned = true
      continue
    }
    if (!aligned) continue
    const left = row.slice(0,m.index).trimEnd()
    if (!left || left.endsWith('&')) continue
    if (['\\quad','\\qquad'].includes(op) && /[,;]$/.test(left)) {
      const right = row.slice(m.index+op.length).trimStart()
      // For two independent assignments, align the new equality with its peers.
      const next = right.match(/^([A-Za-z]+(?:_[A-Za-z0-9]+)?'*)\s*(=.*)$/s)
      positions.unshift([left, next ? next[1]+'&'+next[2] : '&'+right])
    } else if (['=','\\approx','\\simeq','\\equiv'].includes(op)) {
      positions.push([left,'&'+row.slice(m.index)])
    }
  }
  return depth === 0 ? positions : []
}

async function fitAligned(span, tex, options) {
  const match = tex.match(/^\\begin\{aligned\}([\s\S]+)\\end\{aligned\}$/)
  if (!match || /\\(?:begin|end)\b|\\\\\s*[\[*]/.test(match[1])) return
  const available = innerWidthOf(span)-5
  if (available <= 0 || boxWidth(span.querySelector(mathImage)) <= available/.93) return
  let rows = match[1].trim().split('\\\\').map(s=>s.trim())
  const measure = () => {
    const svg = span.querySelector(mathImage)
    const left = svg.getBoundingClientRect().left
    const widths = [...svg.querySelectorAll('[data-mml-node="mtr"]')].map(r=>r.getBoundingClientRect().right-left)
    return {widths, overflow:widths.reduce((sum,w)=>sum+Math.max(0,w-available),0)}
  }
  let current = measure()
  let budget = 16
  // Measure proposed continuations using the same MathJax engine and type size.
  // A failed or wider candidate never replaces the original.
  while (current.widths.length === rows.length && current.overflow > 1 && budget > 0) {
    const widest = current.widths.indexOf(Math.max(...current.widths))
    let best = null
    const original = span.firstElementChild
    for (const pair of alignedBreaks(rows[widest])) {
      if (--budget < 0) break
      const proposed = rows.slice()
      proposed.splice(widest,1,...pair)
      const input = '\\begin{aligned}' + proposed.join('\\\\\n') + '\\end{aligned}'
      const trial = await MathJax.tex2svgPromise(input,options)
      if (!trial.querySelector('svg') || trial.querySelector('[data-mml-node=merror],merror,[data-mjx-error]')) continue
      span.replaceChildren(trial)
      const result = measure()
      if (result.widths.length!==proposed.length || result.overflow>=current.overflow-.5) continue
      const natural = /[,;]$/.test(pair[0])
      const score = result.overflow*10 + Math.max(result.widths[widest],result.widths[widest+1]) - (natural ? available*.4 : 0)
      if (!best || score<best.score) best = {score, trial, proposed, result}
    }
    span.replaceChildren(best?.trial || original)
    if (!best) break
    rows = best.proposed
    current = best.result
    span.dataset.reflow = 'true'
  }
}

async function typesetMath(source, math, warnings) {
  for (const span of source.querySelectorAll('[data-math]')) {
    const [line, tex, display] = math[+span.dataset.math]
    const options = {display, em:parseFloat(getComputedStyle(span).fontSize)}
    const mj = await MathJax.tex2svgPromise(tex, options)
    if (mj.querySelector('[data-mml-node=merror],merror,[data-mjx-error]')) {
      warnings.push('第 ' + line + ' 行公式需检查：' + tex.slice(0,55))
      span.className = 'error'
      span.textContent = tex
    } else {
      span.replaceChildren(mj)
      if (display && tex.startsWith('\\begin{aligned}')) await fitAligned(span,tex,options)
      // A box encloses the whole chain in one SVG group. Keep long boxed
      // control-flow diagrams readable by repeating their common endpoint.
      if (display && tex.startsWith('\\boxed{') && tex.endsWith('}') &&
          boxWidth(mj.querySelector('svg')) > innerWidthOf(source)*1.15) {
        const body = tex.slice(7,-1)
        const arrows = [...body.matchAll(/\\xrightarrow\b/g)]
        if (arrows.length >= 4) {
          const at = arrows[Math.floor(arrows.length/2)].index
          const first = body.slice(0,at).trimEnd()
          const pivot = first.split(/\s+/).pop()
          const value = '\\boxed{\\begin{gathered}' + first + '\\\\' + pivot
            + body.slice(at) + '\\end{gathered}}'
          const replacement = await MathJax.tex2svgPromise(value, options)
          if (!replacement.querySelector('[data-mml-node=merror],merror,[data-mjx-error]'))
            span.replaceChildren(replacement)
        }
      }
    }
  }
  await document.fonts.ready
}

// Move intact top-level MathJax glyph groups onto consecutive baselines. Never
// split a fraction, script, matrix or fenced group, or change the TeX itself.
function wrapEquation(svg, available) {
  // \displaystyle can wrap the whole row in a transparent style group.
  // Keep that wrapper on each line, without descending into fenced mrows.
  let selector = '[data-mml-node="math"]'
  let row = svg.querySelector(selector)
  if (!row || row.hasAttribute('transform') || !svg.matches(mathImage)) return false
  while (row.childElementCount === 1 && row.firstElementChild.dataset.mmlNode === 'mstyle') {
    row = row.firstElementChild
    if (row.hasAttribute('transform')) return false
    selector += ' > [data-mml-node="mstyle"]'
  }
  const items = [...row.children]
  const view = svg.viewBox.baseVal
  const limit = view.width * available / boxWidth(svg)
  if (!(limit > 0 && Number.isFinite(limit))) return false
  const cuts = [], separators = [], relations = []
  let depth = 0
  for (const [i, node] of items.entries()) {
    // In (a,b)^T or [a,b]_i the closing fence is the base of a script.
    // Only inspect that base, never operators inside the script itself.
    const base = ['msup','msub','msubsup'].includes(node.dataset.mmlNode)
      ? node.firstElementChild : node
    if (base?.dataset.mmlNode !== 'mo') continue
    const code = parseInt(base.querySelector('[data-c]')?.dataset.c, 16)
    if (!code) continue
    const op = String.fromCodePoint(code)
    if ('([{⟨'.includes(op)) depth++
    if (')]}⟩'.includes(op)) depth = Math.max(0,depth-1)
    if (depth || base !== node || !i || i === items.length-1) continue
    if ('=≈≡≠≤≥<>→⇒⇔'.includes(op)) relations.push(i)
    if ('+−±∓×⋅'.includes(op)) cuts.push(i)
    if (',;，'.includes(op)) {
      const next = items[i+1]
      const space = next.dataset.mmlNode === 'mspace' ||
        (next.dataset.mmlNode === 'mstyle' && next.childElementCount === 1 &&
         next.firstElementChild.dataset.mmlNode === 'mspace')
      const j = space ? i+2 : i+1
      if (j < items.length) separators.push({next:j, end:i+1})
    }
  }
  if (!cuts.length && !separators.length && !relations.length) return false
  const x = i => items[i]?.transform.baseVal.consolidate()?.matrix.e ?? 0
  const lines = [0]
  let start = 0
  while (view.width - x(start) > limit / minLineScale) {
    const fits = i => i > start && x(i)-x(start) <= limit
    // Trailing spacing after a comma doesn't need to fit on the first line.
    const preferred = separators.filter(s=>s.end>start && x(s.end)-x(start)<=limit/minLineScale).at(-1)?.next
    const lastRelation = relations.filter(fits).at(-1)
    const lastOperator = cuts.filter(fits).at(-1)
    const split = lastRelation && x(lastRelation)-x(start)>limit*.28 ? lastRelation : lastOperator ?? lastRelation
    // Avoid a short middle line if one later break fits the entire remainder.
    const fitsTail = i => view.width - x(i) <= limit / minLineScale
    const balanced = preferred && !fitsTail(preferred)
      ? [lastRelation, lastOperator].find(i=>i>preferred && fitsTail(i)) : undefined
    const next = balanced ?? preferred ?? split
    if (next === undefined) {
      const later = [...separators.map(s=>s.next),...relations,...cuts].filter(i=>i>start)
      if (!later.length) break
      start = Math.min(...later)
    } else start = next
    lines.push(start)
  }
  if (lines.length < 2) return false

  // Keep each inline continuation on its own baseline. The last segment can
  // then share its line with punctuation or text following the expression.
  const container = svg.closest('mjx-container')
  const span = container.parentElement
  const unit = svg.width.baseVal.valueInSpecifiedUnits / view.width
  const {y, height} = view
  // Keep the original intact until all line boxes have been measured.
  const chunks = [], parts = []
  const template = container.cloneNode(true)
  template.querySelector(selector).replaceChildren()
  for (const [i, from] of lines.entries()) {
    const part = template.cloneNode(true)
    const image = part.querySelector(':scope > svg')
    const group = image.querySelector(selector)
    group.append(...items.slice(from, lines[i+1]).map(n=>n.cloneNode(true)))
    parts.push({image, group, offset:x(from)})
    if (i && span.classList.contains('inline')) chunks.push(document.createElement('br'))
    chunks.push(part)
  }
  span.replaceChildren(...chunks)
  for (const {image, group, offset} of parts) {
    const bounds = group.getBBox()
    const left = Math.min(offset, bounds.x) - 50
    const w = bounds.x + bounds.width - left + 50
    if (!(bounds.width > 0 && w*unit > 0 && Number.isFinite(w*unit))) {
      span.replaceChildren(container)
      return false
    }
    image.setAttribute('viewBox', [left,y,w,height].join(' '))
    image.setAttribute('width', w*unit + 'ex')
  }
  return true
}

function fitEquations(source, math, room, warnings) {
  const result = new Map()
  for (const span of source.querySelectorAll('[data-math]')) {
    const svg = span.querySelector(mathImage)
    if (!svg) continue
    const id = +span.dataset.math
    const line = math[id][0]
    const cell = span.closest('td,th,.record-field')
    const box = span.closest('td,th,.record-field,p,li,blockquote,h1,h2,h3,h4,h5,h6') || source
    const available = innerWidthOf(box) - 5
    if (available <= 0) throw Error('第 ' + line + ' 行公式空间不足')
    let wrapped = span.dataset.reflow === 'true'
    if (boxWidth(svg) > available / minLineScale) {
      wrapped = wrapEquation(svg, available) || wrapped
      if (wrapped) span.classList.add('multiline')
    }
    const parts = [...span.querySelectorAll(mathImage)]
    const widest = Math.max(...parts.map(boxWidth))
    const tall = parts.reduce((sum, el) => sum + el.getBoundingClientRect().height, 0)
    const scale = Math.min(1, available / widest, (room-24) / tall)
    const px = parseFloat(getComputedStyle(span).fontSize) * scale
    if (scale < 1) span.style.fontSize = px + 'px'
    if (px < 11.3 && scale < 1 && !result.has(id))
      warnings.push('第 ' + line + ' 行公式无法进一步分行，已缩放至 ' + (px*.75).toFixed(1) + ' pt')
    // Keep a trailing Chinese stop or comma with short inline expressions.
    const tail = span.nextSibling
    if (!wrapped && span.classList.contains('inline') && tail?.nodeType===Node.TEXT_NODE &&
        /^[。，；、！？：]/.test(tail.data) && widest*scale+px+2<available) {
      span.append(tail.data[0])
      tail.deleteData(0,1)
    }
    result.set(id, {line, scale, wrapped, table:!!cell, pt:px*.75})
  }
  return [...result.values()]
}
