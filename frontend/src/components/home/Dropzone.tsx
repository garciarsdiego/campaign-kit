import { useRef, useState, type DragEvent } from 'react'
import { api, ApiError } from '../../api'
import { Spinner } from '../common/Spinner'

interface DropzoneProps {
  live: boolean
  onExtracted: (text: string, fileName: string) => void
  onClear: () => void
  fileName: string | null
}

const ACCEPT = '.txt,.md,.pdf,.docx'

export function Dropzone({ live, onExtracted, onClear, fileName }: DropzoneProps) {
  const [dragOver, setDragOver] = useState(false)
  const [status, setStatus] = useState<'idle' | 'uploading' | 'error'>('idle')
  const [error, setError] = useState<string | null>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  async function handleFile(file: File) {
    setStatus('uploading')
    setError(null)
    try {
      const { text } = await api.uploadOnePager(file, { live })
      setStatus('idle')
      onExtracted(text, file.name)
    } catch (err) {
      setStatus('error')
      setError(err instanceof ApiError ? err.message : 'Could not read that file.')
    }
  }

  function onDrop(e: DragEvent<HTMLDivElement>) {
    e.preventDefault()
    setDragOver(false)
    const file = e.dataTransfer.files?.[0]
    if (file) void handleFile(file)
  }

  if (fileName && status !== 'uploading') {
    return (
      <div className="flex items-center justify-between rounded-lg border border-border-strong bg-bg-inset px-3 py-2.5">
        <div className="flex min-w-0 items-center gap-2">
          <DocIcon />
          <span className="truncate text-sm text-text">{fileName}</span>
        </div>
        <button
          type="button"
          onClick={() => {
            onClear()
            setError(null)
            setStatus('idle')
          }}
          className="shrink-0 rounded-md p-1 text-text-faint transition-colors hover:bg-bg-raised-2 hover:text-text"
          aria-label="Remove attachment"
        >
          <CloseIcon />
        </button>
      </div>
    )
  }

  return (
    <div>
      <div
        onDragOver={(e) => {
          e.preventDefault()
          setDragOver(true)
        }}
        onDragLeave={() => setDragOver(false)}
        onDrop={onDrop}
        onClick={() => inputRef.current?.click()}
        role="button"
        tabIndex={0}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ' ') inputRef.current?.click()
        }}
        className={[
          'flex cursor-pointer flex-col items-center justify-center gap-1.5 rounded-lg border border-dashed px-4 py-5 text-center transition-colors duration-150 ease-out',
          dragOver
            ? 'border-secondary-light/60 bg-primary/10'
            : 'border-border-strong bg-bg-inset hover:border-secondary-light/30',
        ].join(' ')}
      >
        <input
          ref={inputRef}
          type="file"
          accept={ACCEPT}
          className="hidden"
          onChange={(e) => {
            const file = e.target.files?.[0]
            if (file) void handleFile(file)
            e.target.value = ''
          }}
        />
        {status === 'uploading' ? (
          <span className="flex items-center gap-2 text-sm text-text-muted">
            <Spinner size={16} /> Reading one-pager…
          </span>
        ) : (
          <>
            <DocIcon />
            <p className="text-sm text-text-muted">
              Drop a one-pager here, or <span className="text-secondary-light">browse</span>
            </p>
            <p className="text-xs text-text-faint">.txt, .md, .pdf or .docx — optional</p>
          </>
        )}
      </div>
      {error && <p className="mt-1.5 text-xs text-danger">{error}</p>}
    </div>
  )
}

function DocIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" className="shrink-0 text-text-faint">
      <path
        d="M7 3h7l5 5v13a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1Z"
        stroke="currentColor"
        strokeWidth="1.5"
      />
      <path d="M14 3v5h5" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round" />
    </svg>
  )
}

function CloseIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none">
      <path d="M6 6l12 12M18 6L6 18" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
    </svg>
  )
}
