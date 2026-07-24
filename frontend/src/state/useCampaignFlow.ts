import { useCallback, useEffect, useRef, useState } from 'react'
import { api, ApiError, type GenerateRequest, type ProgressResponse, type Run } from '../api'

export type View = 'home' | 'generating' | 'results'

const POLL_INTERVAL_MS = 800

export function useCampaignFlow() {
  const [view, setView] = useState<View>('home')
  const [run, setRun] = useState<Run | null>(null)
  const [pendingRun, setPendingRun] = useState<Run | null>(null)
  const [progress, setProgress] = useState<ProgressResponse | null>(null)
  const [generateError, setGenerateError] = useState<string | null>(null)
  const pollHandle = useRef<number | null>(null)
  const activeRunId = useRef<string | null>(null)

  const stopPolling = useCallback(() => {
    if (pollHandle.current !== null) {
      window.clearInterval(pollHandle.current)
      pollHandle.current = null
    }
  }, [])

  useEffect(() => stopPolling, [stopPolling])

  const startGenerate = useCallback(
    async (req: GenerateRequest) => {
      setGenerateError(null)
      setProgress(null)
      setPendingRun(null)
      try {
        const { run_id } = await api.generate(req)
        activeRunId.current = run_id
        setView('generating')

        const poll = async () => {
          if (activeRunId.current !== run_id) return
          try {
            const next = await api.getProgress(run_id)
            if (activeRunId.current !== run_id) return
            setProgress(next)
            if (next.error) {
              stopPolling()
              setGenerateError(next.error)
              return
            }
            if (next.done) {
              stopPolling()
              const fullRun = await api.getRun(run_id)
              if (activeRunId.current !== run_id) return
              setPendingRun(fullRun)
            }
          } catch (err) {
            stopPolling()
            setGenerateError(err instanceof ApiError ? err.message : 'Could not check progress.')
          }
        }

        pollHandle.current = window.setInterval(poll, POLL_INTERVAL_MS)
        void poll()
      } catch (err) {
        setGenerateError(err instanceof ApiError ? err.message : 'Could not start the campaign run.')
      }
    },
    [stopPolling],
  )

  /** Called once the operator has seen the final summary — commits the
   * fetched run and moves to the results screen. */
  const viewResults = useCallback(() => {
    setPendingRun((current) => {
      if (current) {
        setRun(current)
        setView('results')
      }
      return current
    })
  }, [])

  const openPreviousRun = useCallback(async (runId: string) => {
    const fullRun = await api.getRun(runId)
    setRun(fullRun)
    setView('results')
  }, [])

  const newCampaign = useCallback(() => {
    stopPolling()
    activeRunId.current = null
    setRun(null)
    setPendingRun(null)
    setProgress(null)
    setGenerateError(null)
    setView('home')
  }, [stopPolling])

  const cancelGenerating = useCallback(() => {
    stopPolling()
    activeRunId.current = null
    setPendingRun(null)
    setProgress(null)
    setGenerateError(null)
    setView('home')
  }, [stopPolling])

  return {
    view,
    run,
    progress,
    pendingRun,
    generateError,
    startGenerate,
    viewResults,
    openPreviousRun,
    newCampaign,
    cancelGenerating,
    setRun,
  }
}
