import { describe, expect, it } from 'vitest'
import { buildIncrementalReplace, buildPreview } from './preview'

describe('buildPreview', () => {
  it('injects assets and a restrictive CSP', () => {
    const html = buildPreview([
      { path: 'index.html', content: '<html><head></head><body><div id="app"></div></body></html>', sha256: '' },
      { path: 'src/styles.css', content: 'body { color: red }', sha256: '' },
      { path: 'src/main.js', content: 'document.querySelector("#app").textContent = "ok"', sha256: '' },
    ])
    expect(html).toContain("connect-src 'none'")
    expect(html).toContain('<style>body { color: red }</style>')
    expect(html).toContain('<script>document.querySelector')
  })
})

describe('buildIncrementalReplace', () => {
  it('returns only the changed fragment', () => {
    expect(buildIncrementalReplace('a.txt', 'hello old world', 'hello new world')).toEqual({
      type: 'replace',
      path: 'a.txt',
      old_text: 'old',
      new_text: 'new',
    })
  })

  it('anchors insertions to existing text', () => {
    expect(buildIncrementalReplace('a.txt', 'hello world', 'hello brave world')).toEqual({
      type: 'replace',
      path: 'a.txt',
      old_text: ' ',
      new_text: ' brave ',
    })
  })
})

