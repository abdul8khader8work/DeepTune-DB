"use client";

/**
 * Circular GATv2 gauge. Attention is a hotness score (high = bottleneck), while
 * confidence is a quality score (high = good), so the caller picks the tone and
 * this component never invents a colour semantics on its own.
 */

type GaugeTone = "ai" | "ok" | "warn" | "danger";

const TONE_CLASS: Record<GaugeTone, string> = {
  ai: "text-ai",
  ok: "text-ok",
  warn: "text-warn",
  danger: "text-danger",
};

export type RadialGaugeProps = {
  /** Normalised score, clamped to 0..1. */
  value: number;
  label?: string;
  tone?: GaugeTone;
  /** Rendered edge length in pixels. */
  size?: number;
};

const RADIUS = 26;
const STROKE = 6;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;

export function RadialGauge({
  value,
  label,
  tone = "ai",
  size = 84,
}: RadialGaugeProps) {
  const clamped = Math.min(1, Math.max(0, value));
  const percent = Math.round(clamped * 100);
  const dash = clamped * CIRCUMFERENCE;
  const description = label ? `${label}: ${percent}%` : `${percent}%`;

  return (
    <div
      className="flex flex-col items-center gap-1"
      role="img"
      aria-label={description}
    >
      <svg
        width={size}
        height={size}
        viewBox="0 0 64 64"
        fill="none"
        aria-hidden
      >
        <circle
          cx="32"
          cy="32"
          r={RADIUS}
          stroke="currentColor"
          strokeWidth={STROKE}
          className="text-surface-3"
        />
        <circle
          cx="32"
          cy="32"
          r={RADIUS}
          stroke="currentColor"
          strokeWidth={STROKE}
          strokeLinecap="round"
          strokeDasharray={`${dash} ${CIRCUMFERENCE}`}
          transform="rotate(-90 32 32)"
          className={TONE_CLASS[tone]}
        />
        <text
          x="32"
          y="32"
          textAnchor="middle"
          dominantBaseline="central"
          className="fill-current font-mono text-[13px] font-semibold text-content-primary"
        >
          {percent}%
        </text>
      </svg>
      {label ? (
        <span className="text-[9px] uppercase tracking-[0.08em] text-content-tertiary">
          {label}
        </span>
      ) : null}
    </div>
  );
}
