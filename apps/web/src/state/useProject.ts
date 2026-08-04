import { useCallback, useEffect, useMemo, useState } from 'react'
import { api } from '../lib/api'
import { buildIncrementalReplace } from '../lib/preview'
import type { Patch, Project } from '../types'

export function useProject() {
  const [project, setProject] = useState<Project | null>(null)
  const [selectedPath, setSelectedPath] = useState('src/main.js')
  const [draft, setDraft] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const projects = await api.listProjects()
      const current = projects[0]
        ? await api.getProject(projects[0].id)
        : await api.createProject('Welcome project')
      setProject(current)
      const firstPath = current.files.some((file) => file.path === selectedPath)
        ? selectedPath
        : current.files[0]?.path ?? ''
      setSelectedPath(firstPath)
      setDraft(current.files.find((file) => file.path === firstPath)?.content ?? '')
      setError(null)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to load project')
    } finally {
      setLoading(false)
    }
  }, [selectedPath])

  useEffect(() => {
    void load()
    // Initial load must run only once; file selection has its own state transition.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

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
  }, [draft, project, selectedFile])

  const applyPatch = useCallback(
    async (patch: Patch) => {
      if (!project) return
      try {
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
    [project, selectedPath],
  )

  return {
    project,
    selectedPath,
    selectedFile,
    draft,
    loading,
    error,
    dirty: selectedFile ? selectedFile.content !== draft : false,
    setDraft,
    selectFile,
    save,
    applyPatch,
    reload: load,
  }
}

