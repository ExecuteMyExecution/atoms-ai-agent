import { useCallback, useEffect, useMemo, useState } from 'react'
import { api } from '../lib/api'
import { buildIncrementalReplace } from '../lib/preview'
import type { Patch, Project } from '../types'

const hostedDemoProject = (): Project => ({
  id: 'hosted-demo',
  tenant_id: 'public-demo',
  name: 'Hosted product demo',
  version: 1,
  files: [
    {
      path: 'index.html',
      sha256: 'demo-index',
      content: '<!doctype html><html><head><title>Atoms demo</title></head><body><main id="app"></main></body></html>',
    },
    {
      path: 'src/main.js',
      sha256: 'demo-script',
      content: `document.querySelector('#app').innerHTML = \`
  <section class="hero">
    <span class="eyebrow">MULTI-AGENT WORKSPACE</span>
    <h1>Build software at the speed of thought.</h1>
    <p>Describe the product. Let a coordinated AI team plan, design, build, test, and ship it.</p>
    <button>Start building →</button>
  </section>\``,
    },
    {
      path: 'src/styles.css',
      sha256: 'demo-style',
      content: `:root { color-scheme: dark; font-family: Inter, ui-sans-serif, system-ui; }
* { box-sizing: border-box; }
body { margin: 0; min-height: 100vh; display: grid; place-items: center; color: #f4f2ff; background: radial-gradient(circle at 80% 15%, #30256b 0, transparent 36%), #090b10; }
.hero { width: min(760px, 88vw); padding: 72px 0; }
.eyebrow { color: #b7ff5a; font: 700 12px ui-monospace, monospace; letter-spacing: .18em; }
h1 { max-width: 700px; margin: 22px 0 18px; font-size: clamp(44px, 8vw, 86px); line-height: .96; letter-spacing: -.055em; }
p { max-width: 590px; color: #a9afbd; font-size: 19px; line-height: 1.65; }
button { margin-top: 26px; border: 0; border-radius: 10px; padding: 14px 20px; color: #11170a; background: #b7ff5a; font-weight: 800; }`,
    },
  ],
})

function applyHostedPatch(project: Project, patch: Patch): Project {
  const files = project.files.map((file) => ({ ...file }))
  for (const operation of patch.operations) {
    const index = files.findIndex((file) => file.path === operation.path)
    if (operation.type === 'create') {
      if (index >= 0) throw new Error(`File already exists: ${operation.path}`)
      files.push({ path: operation.path, content: operation.content, sha256: `demo-${project.version + 1}` })
    } else if (operation.type === 'delete') {
      if (index < 0) throw new Error(`File not found: ${operation.path}`)
      files.splice(index, 1)
    } else {
      if (index < 0) throw new Error(`File not found: ${operation.path}`)
      const current = files[index].content
      if (!current.includes(operation.old_text)) throw new Error(`Edit conflict: ${operation.path}`)
      files[index] = {
        ...files[index],
        content: current.replace(operation.old_text, operation.new_text),
        sha256: `demo-${project.version + 1}`,
      }
    }
  }
  return { ...project, version: project.version + 1, files }
}

export function useProject(projectId?: string | null) {
  const [project, setProject] = useState<Project | null>(null)
  const [selectedPath, setSelectedPath] = useState('src/main.js')
  const [draft, setDraft] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [hostedDemo, setHostedDemo] = useState(false)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      let current: Project
      if (projectId) {
        current = await api.getProject(projectId)
      } else {
        // Conversations created before workspaces were per-conversation have no
        // project of their own, so they fall back to the tenant's first project.
        const projects = await api.listProjects()
        current = projects[0]
          ? await api.getProject(projects[0].id)
          : await api.createProject('Welcome project')
      }
      setProject(current)
      const firstPath = current.files.some((file) => file.path === selectedPath)
        ? selectedPath
        : current.files[0]?.path ?? ''
      setSelectedPath(firstPath)
      setDraft(current.files.find((file) => file.path === firstPath)?.content ?? '')
      setError(null)
    } catch {
      const demo = hostedDemoProject()
      setProject(demo)
      setSelectedPath('src/main.js')
      setDraft(demo.files.find((file) => file.path === 'src/main.js')?.content ?? '')
      setHostedDemo(true)
      setError(null)
    } finally {
      setLoading(false)
    }
  }, [projectId, selectedPath])

  useEffect(() => {
    // Mount-time and project-switch fetch: `load` sets state synchronously before
    // awaiting, which react-hooks/set-state-in-effect flags. Moving it out needs a
    // data-fetching library or Suspense; `loading` already starts true, so the extra
    // render is the one React would do anyway.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load()
    // Only the project identity should trigger a reload; file selection has its own
    // state transition and must not refetch.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId])

  const selectedFile = useMemo(
    () => project?.files.find((file) => file.path === selectedPath) ?? null,
    [project, selectedPath],
  )

  const selectFile = useCallback(
    (path: string) => {
      setSelectedPath(path)
      setDraft(project?.files.find((file) => file.path === path)?.content ?? '')
    },
    [project],
  )

  const save = useCallback(async () => {
    if (!project || !selectedFile) return
    const operation = buildIncrementalReplace(selectedFile.path, selectedFile.content, draft)
    if (!operation) return
    try {
      if (hostedDemo) {
        setProject(applyHostedPatch(project, {
          base_version: project.version,
          message: `Edit ${selectedFile.path}`,
          operations: [operation],
        }))
        setError(null)
        return
      }
      const updated = await api.applyPatch(project.id, {
        base_version: project.version,
        message: `Edit ${selectedFile.path}`,
        operations: [operation],
      })
      setProject(updated)
      setError(null)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to save')
    }
  }, [draft, hostedDemo, project, selectedFile])

  const applyPatch = useCallback(
    async (patch: Patch) => {
      if (!project) return
      try {
        if (hostedDemo) {
          const updated = applyHostedPatch(project, patch)
          setProject(updated)
          const refreshed = updated.files.find((file) => file.path === selectedPath)
          if (refreshed) setDraft(refreshed.content)
          setError(null)
          return
        }
        const updated = await api.applyPatch(project.id, patch)
        setProject(updated)
        const refreshed = updated.files.find((file) => file.path === selectedPath)
        if (refreshed) setDraft(refreshed.content)
        setError(null)
      } catch (cause) {
        setError(cause instanceof Error ? cause.message : 'Unable to apply patch')
        throw cause
      }
    },
    [hostedDemo, project, selectedPath],
  )

  return {
    project,
    selectedPath,
    selectedFile,
    draft,
    loading,
    error,
    dirty: selectedFile ? selectedFile.content !== draft : false,
    hostedDemo,
    setDraft,
    selectFile,
    save,
    applyPatch,
    reload: load,
  }
}
