import type { ExportFile } from '../../api'
import { Modal } from '../common/Modal'
import { Button } from '../common/Button'

const FILE_ICONS: Record<string, string> = {
  '.md': 'M',
  '.json': '{ }',
  '.csv': '▤',
}

function extOf(name: string): string {
  const i = name.lastIndexOf('.')
  return i === -1 ? '' : name.slice(i)
}

export function ExportPanel({
  files,
  onClose,
}: {
  files: ExportFile[] | null
  onClose: () => void
}) {
  return (
    <Modal open={files !== null} onClose={onClose} width="md" labelledBy="export-panel-title">
      <div className="border-b border-border px-6 py-5">
        <h2 id="export-panel-title" className="text-lg font-semibold text-text">
          Campaign kit exported
        </h2>
        <p className="mt-1 text-sm text-text-muted">Ready to hand off — download each file below.</p>
      </div>

      <div className="flex flex-col gap-2 px-6 py-5">
        {files?.map((file) => (
          <a
            key={file.name}
            href={file.url}
            download={file.name}
            className="flex items-center justify-between gap-3 rounded-lg border border-border-strong bg-bg-inset px-4 py-3 transition-colors duration-150 ease-out hover:border-secondary-light/40 hover:bg-bg-raised-2"
          >
            <span className="flex items-center gap-3">
              <span className="flex h-8 w-8 items-center justify-center rounded-md bg-bg-raised-2 font-mono text-xs text-secondary-light">
                {FILE_ICONS[extOf(file.name)] ?? '↓'}
              </span>
              <span className="text-sm text-text">{file.name}</span>
            </span>
            <DownloadIcon />
          </a>
        ))}
      </div>

      <div className="flex justify-end border-t border-border px-6 py-4">
        <Button variant="secondary" onClick={onClose}>
          Done
        </Button>
      </div>
    </Modal>
  )
}

function DownloadIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" className="shrink-0 text-text-faint">
      <path
        d="M12 4v11m0 0l-4-4m4 4l4-4M5 19h14"
        stroke="currentColor"
        strokeWidth="1.75"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}
