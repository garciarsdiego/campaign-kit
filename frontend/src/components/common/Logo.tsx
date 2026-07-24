export function Logo({ size = 32 }: { size?: number }) {
  return (
    <img
      src="/nebius-academy-icon.png"
      alt="Nebius Academy"
      width={size}
      height={size}
      className="rounded-[22%]"
    />
  )
}
