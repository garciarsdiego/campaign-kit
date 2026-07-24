import { useCampaignFlow } from '../state/useCampaignFlow'
import { HomeScreen } from './home/HomeScreen'
import { GeneratingOverlay } from './generating/GeneratingOverlay'
import { ResultsScreen } from './results/ResultsScreen'

export function CampaignKit() {
  const {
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
  } = useCampaignFlow()

  if (view === 'results' && run) {
    return <ResultsScreen run={run} onRunUpdate={setRun} onNewCampaign={newCampaign} />
  }

  return (
    <>
      <HomeScreen
        onGenerate={startGenerate}
        onOpenRun={openPreviousRun}
        disabled={view === 'generating'}
        error={view === 'home' ? generateError : null}
      />
      {view === 'generating' && (
        <GeneratingOverlay
          progress={progress}
          error={generateError}
          pendingRun={pendingRun}
          onCancel={cancelGenerating}
          onViewResults={viewResults}
        />
      )}
    </>
  )
}
