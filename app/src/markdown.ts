import { h, type VNodeChild } from 'vue'

// Render a deliberately small, XSS-safe Markdown + medical LaTeX subset as Vue VNodes (never v-html).
type CitationRenderer = (id: string) => VNodeChild | undefined

const LATEX_SYMBOLS: Record<string, string> = {
  le: '≤', leq: '≤', ge: '≥', geq: '≥', lt: '<', gt: '>',
  times: '×', div: '÷', pm: '±', mp: '∓', approx: '≈', neq: '≠', ne: '≠',
  cdot: '·', circ: '°', sim: '~', infty: '∞',
  rightarrow: '→', to: '→', leftarrow: '←', uparrow: '↑', downarrow: '↓',
  mu: 'μ', alpha: 'α', beta: 'β', gamma: 'γ', delta: 'δ', Delta: 'Δ',
  sigma: 'σ', omega: 'ω', pi: 'π',
}

function readBracedGroup(src: string, start: number): { content: string; end: number } | null {
  if (src[start] !== '{') return null
  let depth = 0
  for (let i = start; i < src.length; i++) {
    if (src[i] === '{') depth++
    else if (src[i] === '}') {
      depth--
      if (depth === 0) return { content: src.slice(start + 1, i), end: i + 1 }
    }
  }
  return null
}

function renderLatex(expr: string, depth = 0): VNodeChild[] {
  if (depth > 6) return [expr]
  const src = expr.replace(/\\(?:left|right)(?=[()[\]|.\\])/g, '').trim()
  const out: VNodeChild[] = []
  let buf = ''
  const flush = () => { if (buf) { out.push(buf); buf = '' } }
  let i = 0
  while (i < src.length) {
    const ch = src[i]!
    if (ch === '\\') {
      if (src[i + 1] && /[,;:! %]/.test(src[i + 1]!)) {
        buf += src[i + 1] === '%' ? '%' : ' '
        i += 2
        continue
      }
      const cmdMatch = /^\\([A-Za-z]+)/.exec(src.slice(i))
      if (cmdMatch) {
        const cmd = cmdMatch[1]!
        const afterCmd = i + cmdMatch[0].length
        if (cmd === 'frac') {
          const num = readBracedGroup(src, afterCmd)
          const den = num ? readBracedGroup(src, num.end) : null
          if (num && den) {
            flush()
            out.push(h('span', { class: 'md-frac' }, [
              h('span', { class: 'md-frac-num' }, renderLatex(num.content, depth + 1)),
              h('span', { class: 'md-frac-den' }, renderLatex(den.content, depth + 1)),
            ]))
            i = den.end
            continue
          }
        }
        if (['text', 'mathrm', 'mathbf', 'mathit', 'operatorname', 'rm'].includes(cmd)) {
          const grp = readBracedGroup(src, afterCmd)
          if (grp) {
            buf += grp.content.replace(/\\%/g, '%')
            i = grp.end
            continue
          }
        }
        if (cmd === 'sqrt') {
          const grp = readBracedGroup(src, afterCmd)
          if (grp) {
            flush()
            out.push('√(', ...renderLatex(grp.content, depth + 1), ')')
            i = grp.end
            continue
          }
        }
        if (LATEX_SYMBOLS[cmd]) {
          buf += LATEX_SYMBOLS[cmd]
          i = afterCmd
          continue
        }
      }
      buf += ch
      i++
      continue
    }
    if ((ch === '^' || ch === '_') && i + 1 < src.length) {
      const tag = ch === '^' ? 'sup' : 'sub'
      if (src[i + 1] === '{') {
        const grp = readBracedGroup(src, i + 1)
        if (grp) {
          flush()
          out.push(h(tag, renderLatex(grp.content, depth + 1)))
          i = grp.end
          continue
        }
      } else if (/[A-Za-z0-9+-]/.test(src[i + 1]!)) {
        flush()
        out.push(h(tag, src[i + 1]!))
        i += 2
        continue
      }
    }
    if (ch === '{' || ch === '}') {
      i++
      continue
    }
    buf += ch
    i++
  }
  flush()
  return out
}

function isLikelyInlineMath(inner: string): boolean {
  const trimmed = inner.trim()
  if (!trimmed || trimmed.length > 140) return false
  // Avoid matching plain currency spans like "$100 和 $200"
  if (/^\d+(?:[.,]\d+)?\s*(?:元|美元|人民币|块|万|千|左右|以上|以下)/.test(trimmed)) return false
  return /[\\^_=<>±×÷≤≥]|(?:mmol|mg|IU|U\/L|mmHg|kg|cm|mL|dL|μmol|umol|HbA|eGFR|LDL|HDL|ALT|AST|BMI)/i.test(trimmed)
    || /^[A-Za-z0-9\s.,()+\-*/%<>]+$/.test(trimmed)
}

function renderCitationGroup(raw: string, citation?: CitationRenderer): VNodeChild[] {
  const ids = raw.match(/(?:KB|REPORT|FACT)-\d+/g)
  if (!ids?.length) return [`[${raw}]`]
  const out: VNodeChild[] = []
  for (const id of ids) {
    const rendered = citation?.(id)
    if (rendered !== undefined && rendered !== '') out.push(rendered)
  }
  return out
}

export function inlineMarkdown(text: string, depth = 0, citation?: CitationRenderer): VNodeChild[] {
  if (depth > 8) return [text]
  const pattern = /(`[^`\n]+`|\\\((?:[^\\]|\\[^)])+?\\\)|\$(?!\s)(?:[^$\n\\]|\\.)+?(?<!\s)\$|\\(?:le|leq|ge|geq|times|div|pm|approx|neq|ne|mu|rightarrow|to|uparrow|downarrow|circ|cdot)\b|\\(?:text|mathrm)\{[^}\n]+\}|\*\*(?!\s)[^\n]+?(?<!\s)\*\*|__(?!\s)[^\n]+?(?<!\s)__|\*(?!\s)[^*\n]+?(?<!\s)\*|\[[^\]\n]+\]\([^\s)]+\)|\[(?:(?:KB|REPORT|FACT)-\d+(?:\s*[,，;；、]\s*)?)+\]|\n)/g
  const nodes: VNodeChild[] = []
  let last = 0
  for (const match of text.matchAll(pattern)) {
    if (match.index! < last) continue
    if (match.index! > last) nodes.push(text.slice(last, match.index))
    const token = match[0]
    let end = match.index! + token.length
    if (token === '\n') {
      nodes.push(h('br'))
    } else if (token.startsWith('`')) {
      nodes.push(h('code', token.slice(1, -1)))
    } else if (token.startsWith('\\(') && token.endsWith('\\)')) {
      nodes.push(h('span', { class: 'md-math' }, renderLatex(token.slice(2, -2))))
    } else if (token.startsWith('$') && token.endsWith('$') && token.length > 2) {
      const inner = token.slice(1, -1)
      if (isLikelyInlineMath(inner)) {
        nodes.push(h('span', { class: 'md-math' }, renderLatex(inner)))
      } else {
        nodes.push(token)
      }
    } else if (token.startsWith('\\')) {
      nodes.push(h('span', { class: 'md-math' }, renderLatex(token)))
    } else if (token.startsWith('[')) {
      const link = /^\[([^\]]+)\]\(([^)]+)\)$/.exec(token)
      if (link) {
        nodes.push(/^https?:\/\//i.test(link[2]!)
          ? h('a', { href: link[2], target: '_blank', rel: 'noopener noreferrer' }, link[1])
          : link[1])
      } else {
        const citeNodes = renderCitationGroup(token.slice(1, -1), citation)
        const trailingPunct = text[end] && /^[。，；！？、）)】.,;!?]/.test(text[end]!) ? text[end]! : ''
        if (citeNodes.length && trailingPunct) {
          nodes.push(h('span', { class: 'md-cite-keep' }, [...citeNodes, trailingPunct]))
          end += 1
        } else {
          nodes.push(...citeNodes)
        }
      }
    } else {
      const strong = token.startsWith('**') || token.startsWith('__')
      nodes.push(h(strong ? 'strong' : 'em', inlineMarkdown(token.slice(strong ? 2 : 1, strong ? -2 : -1), depth + 1, citation)))
    }
    last = end
  }
  if (last < text.length) nodes.push(text.slice(last))
  return nodes
}

function splitTableCells(line: string): string[] {
  const trimmed = line.trim().replace(/^\|/, '').replace(/\|$/, '')
  return trimmed.split('|').map(cell => cell.trim())
}

function isTableSeparator(line: string): boolean {
  const trimmed = line.trim()
  if (!trimmed.includes('-')) return false
  const cells = splitTableCells(trimmed)
  return cells.length >= 2 && cells.every(cell => /^:?-{2,}:?$/.test(cell))
}

function isHorizontalRule(line: string): boolean {
  return /^\s*(?:---+|\*\*\*+|___+)\s*$/.test(line)
}

function listLineMatch(line: string) {
  return /^(\s*)([-*+•]|\d+[.)])\s+(.+)$/.exec(line)
}

export function markdownBlocks(source: string, citation?: CitationRenderer): VNodeChild[] {
  const lines = source.replace(/\r\n?/g, '\n').split('\n')
  const nodes: VNodeChild[] = []
  const startsBlock = (line: string, nextLine?: string) =>
    /^(#{1,6}\s|\s*```|\s*\$\$|\s*\\\[|\s*[-*+•]\s|\s*\d+[.)]\s|>\s?)/.test(line)
    || isHorizontalRule(line)
    || (line.includes('|') && !!nextLine && isTableSeparator(nextLine))

  let i = 0
  while (i < lines.length) {
    const line = lines[i]!
    if (!line.trim()) { i++; continue }

    // Horizontal rule
    if (isHorizontalRule(line)) {
      nodes.push(h('hr'))
      i++
      continue
    }

    // Fenced code block
    if (/^\s*```/.test(line)) {
      const code: string[] = []
      i++
      while (i < lines.length && !/^\s*```/.test(lines[i]!)) code.push(lines[i++]!)
      i++
      nodes.push(h('pre', [h('code', code.join('\n'))]))
      continue
    }

    // Display math block ($$...$$ or \[...\])
    if (/^\s*\$\$/.test(line)) {
      const single = /^\s*\$\$(.+)\$\$\s*$/.exec(line)
      if (single) {
        nodes.push(h('div', { class: 'md-math md-math-block' }, renderLatex(single[1]!)))
        i++
        continue
      }
      const mathLines: string[] = []
      i++
      while (i < lines.length && !/^\s*\$\$\s*$/.test(lines[i]!)) mathLines.push(lines[i++]!)
      i++
      nodes.push(h('div', { class: 'md-math md-math-block' }, renderLatex(mathLines.join(' '))))
      continue
    }
    if (/^\s*\\\[/.test(line)) {
      const single = /^\s*\\\[(.+)\\\]\s*$/.exec(line)
      if (single) {
        nodes.push(h('div', { class: 'md-math md-math-block' }, renderLatex(single[1]!)))
        i++
        continue
      }
      const mathLines: string[] = []
      i++
      while (i < lines.length && !/^\s*\\\]\s*$/.test(lines[i]!)) mathLines.push(lines[i++]!)
      i++
      nodes.push(h('div', { class: 'md-math md-math-block' }, renderLatex(mathLines.join(' '))))
      continue
    }

    // Heading (strip accidental repeated ATX hashes such as "### ### 标题")
    const heading = /^\s*(#{1,6})\s+(.+?)(?:\s+#+)?$/.exec(line)
    if (heading) {
      const headingText = heading[2]!.replace(/^(?:#{1,6}\s+)+/, '').trim()
      if (headingText) {
        nodes.push(h(`h${heading[1]!.length}`, inlineMarkdown(headingText, 0, citation)))
      }
      i++
      continue
    }

    // GFM Table
    if (line.includes('|') && i + 1 < lines.length && isTableSeparator(lines[i + 1]!)) {
      const headers = splitTableCells(line)
      i += 2
      const rows: string[][] = []
      while (i < lines.length && lines[i]!.trim() && lines[i]!.includes('|') && !isHorizontalRule(lines[i]!)) {
        rows.push(splitTableCells(lines[i]!))
        i++
      }
      nodes.push(h('div', { class: 'markdown-table-wrap' }, [
        h('table', { class: 'markdown-table' }, [
          h('thead', [h('tr', headers.map(cell => h('th', inlineMarkdown(cell, 0, citation))))]),
          h('tbody', rows.map(row => h('tr', headers.map((_, idx) => {
            const raw = (row[idx] || '').trim()
            if (/^(?:正常|整体正常|正常范围内)$/.test(raw)) {
              return h('td', [h('span', { class: 'md-status-pill is-ok' }, raw)])
            }
            if (/^(?:偏高|升高|高于参考|异常|偏低|降低|低于参考)$/.test(raw)) {
              return h('td', [h('span', { class: 'md-status-pill is-danger' }, raw)])
            }
            if (/^(?:接近上限|接近下限|临界偏高|临界偏低|临界)$/.test(raw)) {
              return h('td', [h('span', { class: 'md-status-pill is-warn' }, raw)])
            }
            return h('td', inlineMarkdown(raw, 0, citation))
          })))),
        ]),
      ]))
      continue
    }

    // Blockquote
    if (/^>\s?/.test(line)) {
      const quote: string[] = []
      while (i < lines.length && /^>\s?/.test(lines[i]!)) quote.push(lines[i++]!.replace(/^>\s?/, ''))
      nodes.push(h('blockquote', markdownBlocks(quote.join('\n'), citation)))
      continue
    }

    // Ordered / Unordered List (with nested sub-list support)
    const list = listLineMatch(line)
    if (list) {
      const baseIndent = list[1]!.length
      const ordered = /^\d/.test(list[2]!)
      const startNum = ordered ? parseInt(list[2]!, 10) : 1
      const items: VNodeChild[] = []
      while (i < lines.length) {
        if (!lines[i]!.trim()) {
          // Allow single blank line between list items of same list
          const next = i + 1 < lines.length ? listLineMatch(lines[i + 1]!) : null
          if (next && next[1]!.length === baseIndent && /^\d/.test(next[2]!) === ordered) {
            i++
            continue
          }
          break
        }
        const item = listLineMatch(lines[i]!)
        if (!item || item[1]!.length < baseIndent) break
        if (item[1]!.length === baseIndent && /^\d/.test(item[2]!) !== ordered) break
        if (item[1]!.length > baseIndent) {
          // Collect nested lines and attach to previous item if present
          const nested: string[] = []
          while (i < lines.length) {
            const cur = lines[i]!
            if (!cur.trim()) break
            const curIndent = /^(\s*)/.exec(cur)![1]!.length
            if (curIndent <= baseIndent) break
            nested.push(cur.slice(baseIndent + 2))
            i++
          }
          const subBlocks = markdownBlocks(nested.join('\n'), citation)
          if (items.length) {
            const prev = items.pop()
            items.push(h('li', [prev, ...subBlocks]))
          } else {
            nodes.push(...subBlocks)
          }
          continue
        }
        i++
        let content = item[3]!
        const subLines: string[] = []
        while (i < lines.length) {
          const cur = lines[i]!
          if (!cur.trim()) break
          const subMatch = listLineMatch(cur)
          if (subMatch && subMatch[1]!.length > baseIndent) {
            subLines.push(cur.slice(Math.min(subMatch[1]!.length, baseIndent + 2)))
            i++
            continue
          }
          if (/^\s+\S/.test(cur) && !startsBlock(cur, lines[i + 1])) {
            content += '\n' + cur.trim()
            i++
            continue
          }
          break
        }
        const liChildren: VNodeChild[] = [...inlineMarkdown(content, 0, citation)]
        if (subLines.length) liChildren.push(...markdownBlocks(subLines.join('\n'), citation))
        items.push(h('li', liChildren))
      }
      nodes.push(h(ordered ? 'ol' : 'ul', ordered && startNum !== 1 ? { start: startNum } : {}, items))
      continue
    }

    // Paragraph
    const paragraph = [line]
    i++
    while (i < lines.length && lines[i]!.trim() && !startsBlock(lines[i]!, lines[i + 1])) {
      paragraph.push(lines[i++]!)
    }
    nodes.push(h('p', inlineMarkdown(paragraph.join('\n'), 0, citation)))
  }
  return nodes
}
