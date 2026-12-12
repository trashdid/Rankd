import type { ReactNode } from "react";

export interface SlidingTabOption<T extends string> {
  value: T;
  label: string;
  icon?: ReactNode;
  badge?: number;
  accent?: "indigo" | "emerald";
}

export function SlidingTabs<T extends string>({
  options,
  value,
  onChange,
  ariaLabel,
  size = "sm",
  className = "",
}: {
  options: readonly SlidingTabOption<T>[];
  value: T;
  onChange: (value: T) => void;
  ariaLabel: string;
  size?: "sm" | "md";
  className?: string;
}) {
  const activeIndex = Math.max(
    0,
    options.findIndex((opt) => opt.value === value)
  );
  const activeOption = options[activeIndex];
  const accentBg =
    activeOption?.accent === "emerald" ? "bg-emerald-600" : "bg-indigo-600";

  const buttonPadding =
    size === "md" ? "px-4 py-1.5 text-sm" : "px-3 py-1 text-xs";

  return (
    <div
      role="tablist"
      aria-label={ariaLabel}
      className={`relative inline-grid rounded-lg border border-slate-800 bg-slate-950 p-1 ${className}`}
      style={{ gridTemplateColumns: `repeat(${options.length}, minmax(0, 1fr))` }}
    >
      <span
        aria-hidden="true"
        className={`pointer-events-none absolute top-1 bottom-1 left-1 rounded-md shadow-sm transition-all duration-200 ease-out ${accentBg}`}
        style={{
          width: `calc((100% - 0.5rem) / ${options.length})`,
          transform: `translateX(${activeIndex * 100}%)`,
        }}
      />
      {options.map((opt) => {
        const isActive = opt.value === value;
        return (
          <button
            key={opt.value}
            type="button"
            role="tab"
            aria-selected={isActive}
            onClick={() => onChange(opt.value)}
            className={`relative z-10 inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-md font-medium transition-colors duration-200 ${buttonPadding} ${
              isActive ? "text-white" : "text-slate-400 hover:text-white"
            }`}
          >
            {opt.icon}
            <span>{opt.label}</span>
            {opt.badge !== undefined && (
              <span
                className={`rounded-full px-1.5 py-0.5 text-[10px] font-semibold tabular-nums transition-colors ${
                  isActive
                    ? "bg-white/20 text-white"
                    : "bg-slate-800 text-slate-400"
                }`}
              >
                {opt.badge}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}
