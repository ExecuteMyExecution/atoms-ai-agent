import { Check, ChevronRight, FileCode2, FileJson2, FilePlus2, FileText, Folder, FolderOpen, Pencil, Trash2, X } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import type { FileRecord } from '../types'

type TreeNode = { name: string; path: string; children?: TreeNode[] }

function buildTree(files: FileRecord[]): TreeNode[] {
  const root: TreeNode = { name: '', path: '', children: [] }
  for (const file of files) {
    let current = root
    const parts = file.path.split('/')
    parts.forEach((part, index) => {
      const path = parts.slice(0, index + 1).join('/')
      let child = current.children?.find((item) => item.name === part)
      if (!child) {
        child = { name: part, path, children: index < parts.length - 1 ? [] : undefined }
        current.children?.push(child)
      }
      current = child
    })
  }
  const sort = (nodes: TreeNode[]): TreeNode[] =>
    nodes
      .map((node) => ({ ...node, children: node.children ? sort(node.children) : undefined }))
      .sort((a, b) => Number(Boolean(b.children)) - Number(Boolean(a.children)) || a.name.localeCompare(b.name))
  return sort(root.children ?? [])
}

function FileIcon({ name }: { name: string }) {
  if (name.endsWith('.json')) return <FileJson2 size={14} className="text-amber-300" />
  if (/\.(js|ts|tsx|jsx|css|html)$/.test(name)) return <FileCode2 size={14} className="text-violet" />
  return <FileText size={14} className="text-slate-400" />
}

type Row = { node: TreeNode; depth: number; expanded: boolean }

/** Depth-first list of the rows currently on screen, which is what arrow keys walk. */
function visibleRows(nodes: TreeNode[], collapsed: Set<string>, depth = 0): Row[] {
  return nodes.flatMap((node) => {
    if (!node.children) return [{ node, depth, expanded: false }]
    const expanded = !collapsed.has(node.path)
    return [
      { node, depth, expanded },
      ...(expanded ? visibleRows(node.children, collapsed, depth + 1) : []),
    ]
  })
}

function PathInput({
  initial,
  placeholder,
  onSubmit,
  onCancel,
}: {
  initial: string
  placeholder: string
  onSubmit: (value: string) => void
  onCancel: () => void
}) {
  const [value, setValue] = useState(initial)
  const input = useRef<HTMLInputElement>(null)

  useEffect(() => {
    input.current?.focus()
    input.current?.select()
  }, [])

  const submit = () => {
    const next = value.trim()
    if (!next || next === initial) return onCancel()
    onSubmit(next)
  }

  return (
    <div className="flex items-center gap-1 px-2 py-1">
      <input
        ref={input}
        value={value}
        placeholder={placeholder}
        onChange={(event) => setValue(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Enter') { event.preventDefault(); submit() }
          if (event.key === 'Escape') { event.preventDefault(); onCancel() }
        }}
        className="min-w-0 flex-1 rounded-md border border-violet/40 bg-ink px-1.5 py-1 font-mono text-[11px] text-slate-200 outline-none"
      />
      <button onClick={submit} className="grid size-6 place-items-center rounded text-acid hover:bg-white/[0.06]" aria-label="确认"><Check size={12} /></button>
      <button onClick={onCancel} className="grid size-6 place-items-center rounded text-slate-400 hover:bg-white/[0.06]" aria-label="取消"><X size={12} /></button>
    </div>
  )
}

export function FileTree({
  files,
  selected,
  onSelect,
  onCreate,
  onRename,
  onDelete,
}: {
  files: FileRecord[]
  selected: string
  onSelect: (path: string) => void
  onCreate?: (path: string) => void
  onRename?: (from: string, to: string) => void
  onDelete?: (path: string) => void
}) {
  const tree = useMemo(() => buildTree(files), [files])
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set())
  const [creating, setCreating] = useState(false)
  const [renaming, setRenaming] = useState<string | null>(null)
  const [pendingDelete, setPendingDelete] = useState<string | null>(null)
  const rows = useMemo(() => visibleRows(tree, collapsed), [tree, collapsed])
  const [focusedPath, setFocusedPath] = useState<string | null>(null)

  const editable = Boolean(onCreate || onRename || onDelete)
  const focusIndex = Math.max(0, rows.findIndex((row) => row.node.path === (focusedPath ?? selected)))

  const toggle = (path: string) => setCollapsed((current) => {
    const next = new Set(current)
    if (next.has(path)) next.delete(path)
    else next.add(path)
    return next
  })

  const moveFocus = (index: number) => {
    const row = rows[Math.min(rows.length - 1, Math.max(0, index))]
    if (!row) return
    setFocusedPath(row.node.path)
    document.querySelector<HTMLElement>(`[data-tree-path="${CSS.escape(row.node.path)}"]`)?.focus()
  }

  const onKeyDown = (event: React.KeyboardEvent, row: Row) => {
    if (event.key === 'ArrowDown') { event.preventDefault(); moveFocus(focusIndex + 1) }
    else if (event.key === 'ArrowUp') { event.preventDefault(); moveFocus(focusIndex - 1) }
    else if (event.key === 'ArrowRight' && row.node.children && !row.expanded) { event.preventDefault(); toggle(row.node.path) }
    else if (event.key === 'ArrowLeft' && row.node.children && row.expanded) { event.preventDefault(); toggle(row.node.path) }
    else if (event.key === 'Home') { event.preventDefault(); moveFocus(0) }
    else if (event.key === 'End') { event.preventDefault(); moveFocus(rows.length - 1) }
  }

  return (
    <div>
      {onCreate && (
        <div className="flex items-center justify-end px-2 pb-1">
          <button
            onClick={() => setCreating(true)}
            className="flex items-center gap-1 rounded-md px-1.5 py-1 text-[11px] text-slate-400 hover:bg-white/[0.06] hover:text-slate-200"
            title="新建文件"
          >
            <FilePlus2 size={12} /> 新建
          </button>
        </div>
      )}

      {creating && onCreate && (
        <PathInput
          initial=""
          placeholder="src/example.js"
          onSubmit={(path) => { setCreating(false); onCreate(path) }}
          onCancel={() => setCreating(false)}
        />
      )}

      {!rows.length && !creating && (
        <p className="px-3 py-4 text-xs leading-5 text-slate-400">这个工作区还没有文件。让 Agent 生成代码，或点上面的「新建」。</p>
      )}

      <ul role="tree" aria-label="项目文件" className="space-y-0.5 px-2">
        {rows.map((row, index) => {
          const { node, depth, expanded } = row
          const isFolder = Boolean(node.children)
          const active = selected === node.path
          if (renaming === node.path && onRename) {
            return (
              <li key={node.path} role="none">
                <PathInput
                  initial={node.path}
                  placeholder="新的文件路径"
                  onSubmit={(next) => { setRenaming(null); onRename(node.path, next) }}
                  onCancel={() => setRenaming(null)}
                />
              </li>
            )
          }
          return (
            <li key={node.path} role="treeitem" aria-expanded={isFolder ? expanded : undefined} aria-selected={active} className="group/row flex items-center">
              <button
                data-tree-path={node.path}
                tabIndex={index === focusIndex ? 0 : -1}
                onFocus={() => setFocusedPath(node.path)}
                onKeyDown={(event) => onKeyDown(event, row)}
                onClick={() => (isFolder ? toggle(node.path) : onSelect(node.path))}
                className={`tree-row min-w-0 flex-1 ${active ? 'bg-violet/15 text-white' : ''}`}
                style={{ paddingLeft: `${depth * 12 + (isFolder ? 8 : 24)}px` }}
                title={node.path}
              >
                {isFolder && <ChevronRight size={13} className={expanded ? 'rotate-90 transition-transform' : 'transition-transform'} />}
                {isFolder ? (expanded ? <FolderOpen size={14} className="text-acid/80" /> : <Folder size={14} className="text-acid/80" />) : <FileIcon name={node.name} />}
                <span className="truncate">{node.name}</span>
              </button>

              {!isFolder && editable && (
                <span className="flex shrink-0 items-center gap-0.5 pr-1">
                  {pendingDelete === node.path ? (
                    <>
                      <button onClick={() => { setPendingDelete(null); onDelete?.(node.path) }} className="grid size-6 place-items-center rounded text-red-300 hover:bg-red-400/15" title="确认删除" aria-label={`确认删除 ${node.path}`}><Check size={12} /></button>
                      <button onClick={() => setPendingDelete(null)} className="grid size-6 place-items-center rounded text-slate-400 hover:bg-white/[0.06]" title="取消" aria-label="取消删除"><X size={12} /></button>
                    </>
                  ) : (
                    <>
                      {onRename && <button onClick={() => setRenaming(node.path)} className="grid size-6 place-items-center rounded text-slate-400 hover:bg-white/[0.06] hover:text-slate-200 focus-visible:opacity-100 group-hover/row:text-slate-400" title="重命名" aria-label={`重命名 ${node.path}`}><Pencil size={11} /></button>}
                      {onDelete && <button onClick={() => setPendingDelete(node.path)} className="grid size-6 place-items-center rounded text-slate-400 hover:bg-white/[0.06] hover:text-red-300" title="删除文件" aria-label={`删除 ${node.path}`}><Trash2 size={11} /></button>}
                    </>
                  )}
                </span>
              )}
            </li>
          )
        })}
      </ul>
    </div>
  )
}
