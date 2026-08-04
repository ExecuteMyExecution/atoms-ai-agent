import { ChevronRight, FileCode2, FileJson2, FileText, Folder, FolderOpen } from 'lucide-react'
import { useMemo, useState } from 'react'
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

function Node({ node, selected, onSelect }: { node: TreeNode; selected: string; onSelect: (path: string) => void }) {
  const [open, setOpen] = useState(true)
  if (node.children) {
    return (
      <li>
        <button className="tree-row" onClick={() => setOpen((value) => !value)}>
          <ChevronRight size={13} className={open ? 'rotate-90 transition-transform' : 'transition-transform'} />
          {open ? <FolderOpen size={14} className="text-acid/80" /> : <Folder size={14} className="text-acid/80" />}
          <span>{node.name}</span>
        </button>
        {open && <ul className="ml-4 border-l border-line/70 pl-1">{node.children.map((child) => <Node key={child.path} node={child} selected={selected} onSelect={onSelect} />)}</ul>}
      </li>
    )
  }
  return (
    <li>
      <button className={`tree-row pl-6 ${selected === node.path ? 'bg-violet/15 text-white' : ''}`} onClick={() => onSelect(node.path)}>
        <FileIcon name={node.name} />
        <span className="truncate">{node.name}</span>
      </button>
    </li>
  )
}

export function FileTree({ files, selected, onSelect }: { files: FileRecord[]; selected: string; onSelect: (path: string) => void }) {
  const tree = useMemo(() => buildTree(files), [files])
  return <ul className="space-y-0.5 px-2">{tree.map((node) => <Node key={node.path} node={node} selected={selected} onSelect={onSelect} />)}</ul>
}

