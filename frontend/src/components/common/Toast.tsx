export function Toast({ message }: { message: string }) {
  return (
    <div className="fixed left-1/2 top-5 z-toast -translate-x-1/2 motion-safe:animate-fade-up">
      <div className="rounded-full border border-border-strong bg-bg-raised px-4 py-2 text-sm text-text shadow-xl">
        {message}
      </div>
    </div>
  )
}
