export function RadarMark({ size = 26 }: { size?: number; spin?: boolean }) {
  return (
    <svg className="radarmark" width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
      <path d="M40 6 A27 27 0 1 0 58 24" stroke="#ffcf25" strokeWidth="4.7" strokeLinecap="round" fill="none"/>
      <path d="M37 16 A17 17 0 1 0 48 27" stroke="#28db88" strokeWidth="4.3" strokeLinecap="round" fill="none"/>
      <path d="M32 32 L53 11" stroke="#28db88" strokeWidth="4.6" strokeLinecap="round" fill="none"/>
      <path d="M32 32h.01" stroke="#ffcf25" strokeWidth="11" strokeLinecap="round" fill="none"/>
      <path d="M53 11h.01" stroke="#28db88" strokeWidth="8" strokeLinecap="round" fill="none"/>
    </svg>
  );
}
