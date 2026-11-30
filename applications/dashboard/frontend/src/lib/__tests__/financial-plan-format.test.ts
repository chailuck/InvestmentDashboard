import { describe, it, expect } from 'vitest'
import {
  DASH, fmtCompact, fmtMoney, fmtPercent, fractionToPercentText, numToText, parseNumText, percentTextToFraction,
  toNum, warningMessage,
} from '@/lib/financial-plan-format'

describe('financial-plan-format', () => {
  it('toNum coerces numbers and numeric strings, rejects the rest', () => {
    expect(toNum(5)).toBe(5)
    expect(toNum('12.5')).toBe(12.5)
    expect(toNum('')).toBeNull()
    expect(toNum(null)).toBeNull()
    expect(toNum(undefined)).toBeNull()
    expect(toNum('abc')).toBeNull()
    expect(toNum(Infinity)).toBeNull()
  })

  it('fmtMoney formats with baht symbol, sign and no decimals', () => {
    expect(fmtMoney(1234567.4)).toBe('฿1,234,567')
    expect(fmtMoney('1000')).toBe('฿1,000')
    expect(fmtMoney(-2500)).toBe('-฿2,500')
    expect(fmtMoney(null)).toBe(DASH)
  })

  it('fmtCompact abbreviates thousands / millions / billions', () => {
    expect(fmtCompact(950)).toBe('950')
    expect(fmtCompact(12_000)).toBe('12K')
    expect(fmtCompact(2_500_000)).toBe('2.5M')
    expect(fmtCompact(-3_000_000_000)).toBe('-3.0B')
  })

  it('fmtPercent converts fractions and trims trailing zeros', () => {
    expect(fmtPercent(0.05)).toBe('5%')
    expect(fmtPercent(1)).toBe('100%')
    expect(fmtPercent(0.0525)).toBe('5.25%')
    expect(fmtPercent(0.666, 1)).toBe('66.6%')
    expect(fmtPercent(null)).toBe(DASH)
  })

  it('percent <-> fraction round-trips without float noise', () => {
    expect(percentTextToFraction('5')).toBe(0.05)
    expect(percentTextToFraction('0.1')).toBe(0.001)
    expect(percentTextToFraction(' ')).toBeNull()
    expect(percentTextToFraction('x')).toBeNull()
    expect(fractionToPercentText(0.07)).toBe('7')
    expect(fractionToPercentText(null)).toBe('')
    expect(fractionToPercentText('0.035')).toBe('3.5')
  })

  it('parseNumText / numToText', () => {
    expect(parseNumText(' 42 ')).toBe(42)
    expect(parseNumText('')).toBeNull()
    expect(parseNumText('4x')).toBeNull()
    expect(numToText(7)).toBe('7')
    expect(numToText(null)).toBe('')
  })

  it('warningMessage maps known codes and falls back', () => {
    expect(warningMessage({ code: 'NO_ASSETS' })).toMatch(/no included assets/i)
    for (const code of ['ALREADY_RETIRED', 'NO_ASSETS', 'LIABILITY_GROWING', 'SCENARIO_ITEM_MISSING', 'LINK_BROKEN', 'NO_TRACKING_DATA', 'RETURN_IMPLAUSIBLE', 'SCENARIO_NOT_SAVED']) {
      expect(warningMessage({ code })).not.toMatch(/^Notice:/)
    }
    expect(warningMessage({ code: 'SCENARIO_NOT_SAVED' })).toMatch(/could not be saved as a scenario/i)
    expect(warningMessage({ code: 'WAT' })).toBe('Notice: WAT')
    expect(warningMessage({})).toBe('Notice: UNKNOWN')
  })
})
