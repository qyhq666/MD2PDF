// A horizontal rule immediately before a chapter is a print boundary.
// A title or a leading rule alone must not create an empty cover page.
function a4Chapters(source) {
  const starts = new Set()
  let hasBody = false
  for (const node of [...source.children]) {
    if (node.matches('hr') && node.nextElementSibling?.matches('h2')) {
      if (hasBody) starts.add(node.nextElementSibling)
      node.remove()
      hasBody = false
    } else if (!node.matches('hr,h1,h2,h3,h4,h5,h6')) {
      hasBody = true
    }
  }
  return starts
}

// Only augment an existing opening index. Preserve its chosen order, aliases
// and link targets. A data table elsewhere in the note must stay untouched.
function a4Index(source, headings) {
  const intro = []
  for (const block of source.children) {
    if (block.matches('h2') && !/目录|索引|导航/.test(block.dataset.label)) break
    intro.push(block)
  }
  const target = cell => {
    const links = cell.querySelectorAll('a[data-dest]')
    if (links.length !== 1) return null
    const heading = headings[+links[0].dataset.dest]
    const follows = cell.compareDocumentPosition(heading) & Node.DOCUMENT_POSITION_FOLLOWING
    return follows ? heading : null
  }
  const fields = []
  const add = (node, heading, range) => {
    const label = document.createElement('span')
    label.className = range ? 'page-range' : 'page-locator'
    if (range) node.prepend(label)
    else {
      // Reserve space before long lists and quotations are split into blocks.
      label.textContent = '（本册第 888 页）'
      node.after(label)
    }
    fields.push({label, heading, range})
  }
  for (const block of intro) {
    if (block.matches('table') && block.tHead && block.tBodies.length && !/页码/.test(block.tHead.textContent)) {
      const cells = [...block.tBodies[0].rows].map(row => row.cells[0])
      const targets = cells.map(target)
      if (cells.length < 2 || new Set(targets).size !== cells.length ||
          !targets.every(h => h?.matches('h2')) ||
          block.tHead.rows[0].cells[0].querySelector('img,[data-math]') ||
          cells.some(cell => cell.querySelector('img,[data-math]'))) continue
      const header = document.createElement('span')
      header.className = 'page-range'
      header.textContent = '本册页码'
      block.tHead.rows[0].cells[0].prepend(header)
      cells.forEach((cell, i) => add(cell, targets[i], true))
      // The introduction may also point to an appendix outside the table.
      for (const box of intro.filter(n => n.matches('blockquote'))) {
        for (const link of box.querySelectorAll('a[data-dest]')) {
          const h = headings[+link.dataset.dest]
          if (!h.matches('h2') || targets.includes(h)) continue
          if (/^[\s（(]*((本册)?第\s*\d+\s*页|页码)/.test(link.nextSibling?.textContent || '')) continue
          add(link, h, false)
        }
      }
      break
    }
    if (block.matches('ul,ol')) {
      const items = [...block.children], targets = items.map(target)
      if (items.length < 2 || !targets.every(Boolean) || block.querySelector('ul,ol') ||
          !items.every(li => li.textContent.trim() === li.querySelector('a[data-dest]').textContent.trim())) continue
      items.forEach((li, i) => add(li.querySelector('a[data-dest]'), targets[i], false))
      break
    }
  }
  return fields
}

// Page numbers can change line breaks, so measure them before creating the
// final pages, bookmarks and hit regions. Chapter ends include shared pages.
function a4PageNumbers(nodes, fields, paginate, warnings) {
  let next = paginate()
  for (let pass = 0; pass < 5; pass++) {
    const spans = new Map()
    let chapter, page = 0
    for (let start = 0; start < nodes.length; start = next[start]) {
      page++
      for (let i = start; i < next[start]; i++) {
        const n = nodes[i]
        if (n.matches('h1,h2')) chapter = n
        if (n.matches('h1,h2,h3,h4,h5,h6')) spans.set(n, {first: page, last: page})
        if (chapter) spans.get(chapter).last = page
      }
    }
    let changed = false
    for (const {label, heading, range} of fields) {
      const {first, last} = spans.get(heading)
      const value = range ? (first === last ? String(first) : first + '–' + last) : '（本册第 ' + first + ' 页）'
      if (label.textContent === value) continue
      label.textContent = value
      changed = true
    }
    if (!changed) return next
    next = paginate()
  }
  // An unusually tight index can alternate between two page counts. Keep
  // the original links instead of printing a stale number or losing the PDF.
  warnings.push('目录页码影响分页，已保留原目录和跳转，省略自动页码')
  for (const {label} of fields) label.remove()
  for (const header of document.querySelectorAll('th .page-range')) header.remove()
  return paginate()
}
