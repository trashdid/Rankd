import { useId } from "react";

export function RankdLogo({
  className = "h-8 w-8",
  title = "Rankd",
}: {
  className?: string;
  title?: string;
}) {
  const uid = useId().replace(/:/g, "");
  const bgId = `rankd-bg-${uid}`;
  const borderId = `rankd-border-${uid}`;
  const rId = `rankd-r-${uid}`;
  const goldId = `rankd-gold-${uid}`;

  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 64 64"
      className={className}
      role="img"
      aria-label={title}
    >
      <defs>
        <linearGradient id={bgId} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#0f172a" />
          <stop offset="100%" stopColor="#1e1b4b" />
        </linearGradient>
        <linearGradient id={borderId} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#6366f1" />
          <stop offset="50%" stopColor="#10b981" />
          <stop offset="100%" stopColor="#f59e0b" />
        </linearGradient>
        <linearGradient id={rId} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#ffffff" />
          <stop offset="100%" stopColor="#a5b4fc" />
        </linearGradient>
        <linearGradient id={goldId} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#fef08a" />
          <stop offset="50%" stopColor="#fbbf24" />
          <stop offset="100%" stopColor="#d97706" />
        </linearGradient>
      </defs>
      <rect
        x="2.5"
        y="2.5"
        width="59"
        height="59"
        rx="15"
        fill={`url(#${bgId})`}
        stroke={`url(#${borderId})`}
        strokeWidth="3"
      />
      <rect x="12" y="42" width="8" height="11" rx="2" fill="#6366f1" fillOpacity="0.22" />
      <rect x="23" y="34" width="8" height="19" rx="2" fill="#10b981" fillOpacity="0.22" />
      <path
        d="M13 15 H28.5 C35.5 15 40 18.8 40 25 C40 29.6 37.3 33 32.8 34.3 L41 49 H32.2 L25.2 35.5 H21 V49 H13 Z M21 21.5 V29.2 H28 C30.8 29.2 32.4 27.7 32.4 25.3 C32.4 22.9 30.8 21.5 28 21.5 Z"
        fill={`url(#${rId})`}
      />
      <path
        d="M40 13 H53 V19.5 C53 23.8 50.1 26.8 46.5 26.8 C42.9 26.8 40 23.8 40 19.5 Z"
        fill={`url(#${goldId})`}
      />
      <path
        d="M40 15 H37.8 C36.5 15 35.8 16 35.8 17.3 C35.8 19.2 37.5 20.8 40.2 21.2"
        fill="none"
        stroke={`url(#${goldId})`}
        strokeWidth="2"
        strokeLinecap="round"
      />
      <path
        d="M53 15 H55.2 C56.5 15 57.2 16 57.2 17.3 C57.2 19.2 55.5 20.8 52.8 21.2"
        fill="none"
        stroke={`url(#${goldId})`}
        strokeWidth="2"
        strokeLinecap="round"
      />
      <rect x="45" y="26.5" width="3" height="4.5" fill={`url(#${goldId})`} />
      <rect x="41.5" y="30.5" width="10" height="2.8" rx="1.2" fill={`url(#${goldId})`} />
    </svg>
  );
}
