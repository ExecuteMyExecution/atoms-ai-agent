import { describe, expect, it } from 'vitest'
import { buildIncrementalReplace, buildPreview, previewBlockers } from './preview'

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

  it('follows the entry document instead of fixed file names', () => {
    const html = buildPreview([
      {
        path: 'public/home.html',
        content:
          '<html><head><link rel="stylesheet" href="theme.css" /></head><body><script src="app.js"></script></body></html>',
        sha256: '',
      },
      { path: 'public/theme.css', content: 'body { color: blue }', sha256: '' },
      { path: 'public/app.js', content: 'console.log("named freely")', sha256: '' },
    ])
    expect(html).toContain('body { color: blue }')
    expect(html).toContain('console.log("named freely")')
    // The inlined assets must not also be requested over the network.
    expect(html).not.toContain('href="theme.css"')
    expect(html).not.toContain('src="app.js"')
  })

  it('inlines every stylesheet and script when the HTML references none', () => {
    const html = buildPreview([
      { path: 'index.html', content: '<html><head></head><body></body></html>', sha256: '' },
      { path: 'a.css', content: '.a{}', sha256: '' },
      { path: 'b.js', content: 'var b = 1', sha256: '' },
    ])
    expect(html).toContain('.a{}')
    expect(html).toContain('var b = 1')
  })

  it('explains an empty workspace instead of rendering a blank frame', () => {
    expect(buildPreview([])).toContain('还没有文件')
  })

  it('explains why a build-step project cannot run instead of showing a blank frame', () => {
    const html = buildPreview([
      {
        path: 'index.html',
        content: '<html><body><div id="root"></div><script type="module" src="/src/main.tsx"></script></body></html>',
        sha256: '',
      },
      { path: 'src/main.tsx', content: "import React from 'react'", sha256: '' },
      { path: 'package.json', content: '{"dependencies":{"react":"^18"}}', sha256: '' },
    ])
    expect(html).toContain('需要构建')
    expect(html).toContain('src/main.tsx')
    expect(html).toContain('package.json')
  })

  it('flags ES module syntax that an inlined script cannot resolve', () => {
    expect(previewBlockers([
      { path: 'index.html', content: '<html><body><script src="app.js"></script></body></html>', sha256: '' },
      { path: 'app.js', content: "import { helper } from './helper.js'\nhelper()", sha256: '' },
    ])).toHaveLength(1)
  })

  it('passes a plain HTML/CSS/JS workspace', () => {
    expect(previewBlockers([
      { path: 'index.html', content: '<html><body><script src="app.js"></script></body></html>', sha256: '' },
      { path: 'app.js', content: 'document.body.textContent = "ok"', sha256: '' },
    ])).toEqual([])
  })

  it('installs an error reporter so a throwing script is visible', () => {
    const html = buildPreview([
      { path: 'index.html', content: '<html><head></head><body></body></html>', sha256: '' },
      { path: 'app.js', content: 'localStorage.getItem("theme")', sha256: '' },
    ])
    expect(html).toContain("source: 'atoms-preview'")
    expect(html).toContain("addEventListener('error'")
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

