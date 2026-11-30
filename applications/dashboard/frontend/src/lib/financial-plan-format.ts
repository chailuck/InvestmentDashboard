/**
 * Pure formatting / conversion helpers for the Personal Financial Plan module.
 * No React, no I/O. UI shows percentages; the wire format is a fraction
 * (0.05 = 5 %), so conversion lives here once.
 */

import { formatNumber } from '@/lib/utils'

export const THB = '฿'
export const DASH = '–'

/** Coerces number | numeric string to a finite number, else null. */
export function toNum(value: unknown): number | null {
  if (value === null || value === undefined || value === '') return null
  const n = Number(value)
  return Number.isFinite(n) ? n : null
}

/** "฿1,234,567" (no decimals). null -> dash. */
export function fmtMoney(value: unknown): string {
  const n = toNum(value)
  if (n === null) return DASH
  return (n < 0 ? '-' : '') + THB + formatNumber(Math.abs(Math.round(n)), 0)
}

/** Compact axis label: 1.2M, 350K. */
export function fmtCompact(value: number): string {
  const abs = Math.abs(value)
  const sign = value < 0 ? '-' : ''
  if (abs >= 1e9) return `${sign}${(abs / 1e9).toFixed(1)}B`
  if (abs >= 1e6) return `${sign}${(abs / 1e6).toFixed(1)}M`
  if (abs >= 1e3) return `${sign}${(abs / 1e3).toFixed(0)}K`
  return `${sign}${Math.round(abs)}`
}

/** Fraction -> percent string "5.25%". null -> dash. */
export function fmtPercent(fraction: unknown, digits = 2): string {
  const n = toNum(fraction)
  if (n === null) return DASH
  return `${Number((n * 100).toFixed(digits))}%`
}

/** Fraction (0.05) -> editable percent text ("5"). null/undefined -> "". */
export function fractionToPercentText(fraction: unknown): string {
  const n = toNum(fraction)
  if (n === null) return ''
  return String(Math.round(n * 100 * 1e6) / 1e6)
}

/** Percent text ("5") -> fraction (0.05). Blank/invalid -> null. */
export function percentTextToFraction(text: string): number | null {
  const t = text.trim()
  if (t === '') return null
  const n = Number(t)
  if (!Number.isFinite(n)) return null
  return Math.round((n / 100) * 1e8) / 1e8
}

/** Parses a plain numeric text input. Blank/invalid -> null. */
export function parseNumText(text: string): number | null {
  const t = text.trim()
  if (t === '') return null
  const n = Number(t)
  return Number.isFinite(n) ? n : null
}

export function numToText(value: unknown): string {
  const n = toNum(value)
  return n === null ? '' : String(n)
}

export const WARNING_MESSAGES: Record<string, string> = {
  ALREADY_RETIRED: 'You are already at or past the retirement age; the plan starts in the retirement phase.',
  NO_ASSETS: 'The plan has no included assets, so nothing is available to fund retirement.',
  LIABILITY_GROWING: 'A liability payment is lower than its interest, so the balance is growing.',
  SCENARIO_ITEM_MISSING: 'A scenario refers to an asset or liability that no longer exists; that override was ignored.',
  LINK_BROKEN: 'A linked tracking item no longer exists; its last known value is being used.',
  NO_TRACKING_DATA: 'A linked tracking item has no recorded balance yet, so its value is treated as zero until you add an update.',
  RETURN_IMPLAUSIBLE: 'The required return is unrealistically high; treat this result with caution.',
  SCENARIO_NOT_SAVED: 'The solution was found but could not be saved as a scenario because it falls outside the valid range.',
}

export function warningMessage(w: { code?: unknown }): string {
  const code = typeof w.code === 'string' ? w.code : 'UNKNOWN'
  return WARNING_MESSAGES[code] ?? `Notice: ${code}`
}
