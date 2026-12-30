async ({math, title, room, a4}) => {
  const source = document.querySelector('#source'), warnings = []
  const elem = (name,cls='') => Object.assign(document.createElement(name),{className:cls})
  const head = n => n && /^H[1-6]$/.test(n.tagName)
  const height = n => n.getBoundingClientRect().height
  const width = n => n.getBoundingClientRect().width
  const W = width(source)
  // Split manually hard-wrapped paragraphs at explicit breaks, never inside code.
  for (const p of [...source.children]) {
    if (p.tagName !== 'P') continue
    let row=elem('p')
    const flush = () => {
      if (row.childNodes.length && (row.textContent.trim() || row.children.length)) {
        if (row.children.length===1 && !row.textContent.trim()) {
          const c=row.firstElementChild
          if(c.matches('img')) {row=elem('figure');row.append(c)}
          if(c.matches('.equation')) row.className='eq'
        }
        p.before(row)
      }
      row=elem('p')
    }
    for (const c of [...p.childNodes]) {
      if(c.nodeName==='BR'){flush();continue}
      if(c.nodeName==='IMG'){flush();row.append(c);flush();continue}
      row.append(c)
    }
    flush();p.remove()
  }
  const hs=[...source.children].filter(head)
  const level = Math.min(...hs.map(h=>+h.tagName[1]))
  hs.forEach(h=> h.className=(+h.tagName[1]===level?'major':'minor'))
  const internalLinks=prepareNavigation(source, hs, math, warnings)
  if (!source.firstElementChild?.matches('h1') && source.firstElementChild?.textContent.trim()!==title) {
    const h=elem('h1','title');h.textContent=title;source.prepend(h)
  }
  // Print Obsidian callouts expanded, without raw fold markers.
  for (const box of source.querySelectorAll('blockquote')) {
    const first=box.querySelector('p')?.firstChild
    if (first?.nodeType!==Node.TEXT_NODE) continue
    const m=first.textContent.match(/^\[!([\w-]+)\][+-]?\s*(.*)/)
    if (m) {
      const bold=elem('strong')
      bold.textContent=m[2] || m[1]
      first.replaceWith(bold)
      box.classList.add('callout',m[1].toLowerCase())
    }
  }
  for (const item of source.querySelectorAll('li')) {
    const first=item.firstChild
    if (first?.nodeType===Node.TEXT_NODE) first.textContent=first.textContent.replace(/^\[ \] /,'□ ')
  }
  const images=[...source.querySelectorAll('img')]
  await Promise.all(images.map(i=>i.decode().catch(()=>{throw Error('无法解码图片 '+i.alt)})))
  await document.fonts.ready
  await typesetMath(source, math, warnings)
  const stackedTables=arrangeTables(source)
  const sizes=fitEquations(source, math, room, warnings)
  const starts = a4 ? a4Chapters(source) : null
  const index = a4 ? a4Index(source, hs) : []
  const tables=tableBlocks(source)
  const sameTable=(a,b)=>tables.has(a) && tables.get(a)===tables.get(b)
  // Break oversized code blocks, lists, or unusually long paragraphs safely.
  for (const n of [...source.children]) {
    if(height(n)<=room-3)continue
    if(n.matches('.table-record')) {
      // Keep a long record in order, and let the paginator break between fields.
      let part = n.cloneNode(false)
      n.before(part)
      for (const child of [...n.children]) {
        part.append(child)
        if (height(part)>room-4 && part.childElementCount>1) {
          part=n.cloneNode(false)
          n.before(part)
          part.append(child)
        }
      }
      n.remove()
    } else if(n.matches('ol,ul')){
      let i=n.start||1
      for(const child of [...n.children]){
        const part=n.cloneNode(false); if(n.tagName==='OL')part.start=i++
        part.append(child);n.before(part)
      }
      n.remove()
    } else if(n.matches('pre,p,blockquote')) {
      const pieces=[]
      // Never flatten typeset math into assistive text when breaking a long paragraph.
      const walk=(node,parents=[])=>{
        if(node.nodeType===3){
          for(const word of node.textContent.match(/.{1,18}|\n/gu)||[]){
            let leaf=document.createTextNode(word)
            for(const p of parents.toReversed()){
              const outer=p.cloneNode(false);outer.append(leaf);leaf=outer
            }
            pieces.push(leaf)
          }
        } else if(node.matches('img,br,[data-math],.page-locator'))pieces.push(node)
        else for(const child of [...node.childNodes])walk(child,[...parents,node])
      }
      for(const child of [...n.childNodes])walk(child)
      let part=n.cloneNode(false);n.before(part)
      for(const piece of pieces){
        const node=piece;part.append(node)
        if(height(part)>room-5){part=n.cloneNode(false);n.before(part);part.append(node)}
      }
      n.remove()
    }
  }
  let nodes=[...source.children]
  if(!nodes.length)throw Error('没有可打印内容')
  if(new Set([...source.querySelectorAll('[data-math]')].map(n=>n.dataset.math)).size!==math.length)throw Error('部分数学表达式未能保留，请检查 Markdown 结构')
  if(source.querySelectorAll('img').length<images.length)throw Error('分页时有图片丢失')
  const count=nodes.length
  function paginate() {
    const heights=nodes.map(height)
    const shared = nodes.map((n,i) => {
      if (!sameTable(n,nodes[i-1])) return 0
      const style=getComputedStyle(n)
      const header=a4 ? height(n.querySelector('thead')) : tables.get(n).header
      return header + parseFloat(style.paddingTop) + parseFloat(style.paddingBottom)
    })
    const best=Array(count+1).fill(Infinity), next=[]
    best[count]=0
    // Global line breaking at block boundaries, with soft penalties for stranded headings.
    for(let i=count-1;i>=0;i--){
      let used=0
      for(let j=i;j<count;j++){
        if (j>i && starts?.has(nodes[j])) break
        used+=heights[j]-(j>i ? shared[j] : 0)
        if(used>room-2)break
        const a=nodes[j], b=nodes[j+1], gap=(room-used)/room
        let penalty=(j===count-1 ? .23 : 1)*gap*gap*165+21
        if(b){
          if(head(a))penalty+=1000
          if(sameTable(a,b))penalty+=(i===j||!sameTable(b,nodes[j+2]))?12:2
          if(/^\d+[.、]/.test(a.textContent)&&a.querySelector('strong'))penalty+=35
          if(head(nodes[j-1])&&height(a)<38)penalty+=14
          if(head(b))penalty-=5
          if(a.matches('p')&&(/[：:]$/.test(a.textContent.trim()) || (b.matches('.eq,figure,pre')&&a.textContent.length<15)))penalty+=22
          if(a.matches('.eq')&&b.matches('.eq'))penalty+=2
        }
        if(penalty+best[j+1]<best[i]){best[i]=penalty+best[j+1];next[i]=j+1}
      }
    }
    if(!Number.isFinite(best[0]))throw Error('单个内容块太高，请拆分：'+nodes[heights.indexOf(Math.max(...heights))].textContent.slice(0,60))
    return next
  }
  const next = index.length ? a4PageNumbers(nodes, index, paginate, warnings) : paginate()
  const pages=[], toc=[], fill=[]
  let section=title
  for(let i=0;i<count;i=next[i]){
    const page=elem('article','page'),content=elem('div','content')
    page.append(content);document.body.append(page);pages.push(page)
    for(const n of nodes.slice(i,next[i])){
      if (sameTable(n,content.lastElementChild)) {
        content.lastElementChild.querySelector('tbody').append(n.querySelector('tbody tr'))
        continue
      }
      content.append(n)
      if(head(n)&&!n.matches('.title')){
        if(n.matches('.major,h2'))section=n.dataset.label
        toc.push([+n.tagName[1]-level+1,n.dataset.label,pages.length,n.getBoundingClientRect().top-page.getBoundingClientRect().top])
      }
    }
    const foot=elem('footer'),label=elem('span')
    label.textContent = a4 && content.querySelector('.page-range,.page-locator')
      ? (hs[0]?.matches('h1') ? hs[0].dataset.label : title) + '　/　目录'
      : section
    foot.append(label,elem('b'));page.append(foot)
    fill.push(Math.round(100*height(content)/room))
    if(height(content)>room+1 || content.scrollWidth>W+2)throw Error('第 '+pages.length+' 页有内容溢出')
    const rect=content.getBoundingClientRect()
    for(const el of content.querySelectorAll(mathImage+',img,table,pre')){
      const box=el.getBoundingClientRect()
      const cell=el.closest('td,th,.record-field,li,blockquote')
      if(cell && el.matches('svg')){
        const limit=cell.getBoundingClientRect()
        if(box.left<limit.left-1 || box.right>limit.right+1)throw Error('第 '+pages.length+' 页有公式超出容器边界')
      }
      if(box.right>rect.right+2 || box.left<rect.left-2)throw Error('第 '+pages.length+' 页横向超出边界 '+el.tagName)
    }
  }
  pages.forEach((p,i)=>p.querySelector('footer b').textContent=(i+1)+' / '+pages.length)
  source.remove()
  const retained = new Set([...document.querySelectorAll('.content [data-math]')].map(n=>n.dataset.math))
  if (retained.size!==math.length) throw Error('分页前后的公式数量不一致')
  const tableSizes=sizes.filter(s=>s.table).map(s=>s.pt)
  return {
    pages:pages.length, images:images.length, math:sizes.length, warnings, toc, fill,
    linkRects:linkRects(pages), internalLinks, stackedTables,
    wrapped:sizes.filter(s=>s.wrapped).length,
    minTablePt:tableSizes.length ? Math.min(...tableSizes) : null,
    small:sizes.filter(s=>s.scale<.85).map(s=>[s.line,Math.round(s.scale*100)])
  }
}
