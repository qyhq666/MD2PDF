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
        for (const svg of cell.querySelectorAll('[data-math] svg')) {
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
