// If a normal grid would make formulas too small, keep each record together
// with its field names. The decision uses rendered widths, not document labels.
function stackTable(table, rows) {
  const fields = [...rows[0].cells]
  for (const row of rows.slice(1)) {
    const record = document.createElement('div')
    record.className = 'table-record'
    for (const [i, cell] of [...row.cells].entries()) {
      const field = document.createElement('div')
      field.className = 'record-field'
      const label = document.createElement('span')
      label.className = 'field-name'
      label.append(...[...fields[i].childNodes].map(n => n.cloneNode(true)))
      if (label.textContent.trim() || label.children.length) field.append(label)
      field.append(...cell.childNodes)
      record.append(field)
    }
    table.before(record)
  }
  table.remove()
}

// Rebalance only grids where the browser split a number across lines.
// Use the actual glyph widths, including signs and units, without shrinking
// the type or taking space reserved for math in neighbouring columns.
function fitNumericCells(rows, em, mathMinimum) {
  const headers = [...rows[0].cells]
  const minimum = headers.map((_, i) => mathMinimum?.[i] ?? 3 * em)
  const range = document.createRange()
  let split = false
  for (const row of rows.slice(1)) {
    for (const cell of row.cells) {
      if (cell.children.length || !/^[+−-]?\d+(?:\.\d+)?(?:[eE][+−-]?\d+)?[°%]?$/.test(cell.textContent.trim())) continue
      range.selectNodeContents(cell)
      const rects = [...range.getClientRects()]
      if (rects.length > 1) split = true
      const width = rects.reduce((sum, rect) => sum + rect.width, 0)
      const padding = boxWidth(cell) - innerWidthOf(cell)
      minimum[cell.cellIndex] = Math.max(minimum[cell.cellIndex], width + padding + 1)
    }
  }
  if (!split) return true
  const widths = headers.map(boxWidth)
  const remaining = widths.reduce((sum, w, i) => sum + w - minimum[i], 0)
  if (remaining < 0) return false
  const slack = widths.map((w, i) => Math.max(0, w - minimum[i]))
  const total = slack.reduce((a,b) => a+b, 0)
  headers.forEach((cell, i) => {
    cell.style.width = (minimum[i] + (total ? remaining * slack[i] / total : 0)) + 'px'
  })
  return true
}

function arrangeTables(source) {
  let stacked = 0
  for (const table of source.querySelectorAll('table')) {
    const rows = [...table.rows], columns = rows[0].cells.length
    if (!columns) continue
    const W = boxWidth(table)
    if (columns >= 5) table.style.fontSize = '.77em'
    const em = parseFloat(getComputedStyle(table).fontSize)
    const weight = [], required = []
    let hasMath = false
    for (let i=0; i<columns; i++) {
      let text = 0, equation = 0
      for (const row of rows) {
        const cell = row.cells[i]
        if (!cell) continue
        const length = Array.from(cell.textContent.trim())
          .reduce((n,c) => n + (c.charCodeAt(0)>255 ? 1 : .6), 0)
        text = Math.max(text, length)
        for (const svg of cell.querySelectorAll(mathImage)) {
          hasMath = true
          equation = Math.max(equation, boxWidth(svg))
        }
      }
      weight.push(Math.pow(Math.max(2,text,equation/em), .68) + .8)
      // Reserve text space as well, so a single wide equation cannot push
      // adjacent prose into one-character columns.
      const prose = Math.min(text, 6, W / em / columns * .68) * em
      required.push(Math.max(prose, equation*.90) + .64*em + 6)
    }
    const minTotal = required.reduce((s,x) => s+x, 0)
    const longCode = columns===3 && [...table.querySelectorAll('td code')].some(c=>c.textContent.length>23)
    if (rows.length>1 && (longCode || (hasMath && minTotal>W))) {
      stackTable(table, rows)
      stacked++
      continue
    }
    const sum = weight.reduce((s,x) => s+x, 0)
    for (let i=0; i<columns; i++) {
      const width = hasMath && minTotal<=W
        ? required[i] + (W-minTotal)*weight[i]/sum : W*weight[i]/sum
      rows[0].cells[i].style.width = (width/W*100)+'%'
    }
    if (!hasMath && columns===2 && rows.slice(1).some(r=>r.cells[0]?.querySelector('code') && r.cells[0].textContent.length>=14)) {
      rows[0].cells[0].style.width='43%'
      rows[0].cells[1].style.width='57%'
    }
    if (!fitNumericCells(rows, em, hasMath ? required : null)) {
      stackTable(table, rows)
      stacked++
    }
  }
  return stacked
}

// Build one block per row with the first row's column widths. Layout can
// decide page boundaries at any row and only charge for one header per page.
function tableBlocks(source) {
  const groups = new Map()
  for (const table of [...source.children].filter(n=>n.tagName==='TABLE')) {
    const body = table.tBodies[0]
    if (!body?.rows.length) continue
    const group = {header:table.tHead.getBoundingClientRect().height}
    for (const row of [...body.rows]) {
      const block = document.createElement('div')
      block.className = 'tab'
      const part = table.cloneNode(false)
      part.append(table.tHead.cloneNode(true))
      part.createTBody().append(row)
      block.append(part)
      table.before(block)
      groups.set(block, group)
    }
    table.remove()
  }
  return groups
}
