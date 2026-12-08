import { useId } from 'react'
import type { MarketSeries } from '../types'

const PERIOD_LABEL: Record<string, string> = {
  '5d': '5 ימי מסחר',
  '1mo': 'חודש',
  '3mo': '3 חודשים',
  '6mo': 'חצי שנה',
  '1y': 'שנה',
  '5y': '5 שנים',
}
const SERIES_COLORS = ['var(--purple)', 'var(--pink)', 'var(--green)', 'var(--navy)']
const W = 320
const H = 130
const PAD = { top: 10, right: 44, bottom: 22, left: 6 }

function formatDate(iso: string): string {
  const [y, m, d] = iso.split('-')
  return `${Number(d)}.${Number(m)}.${y.slice(2)}`
}

function formatPrice(n: number): string {
  return n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

function DataModeBadge({ mode }: { mode: MarketSeries['data_mode'] }) {
  if (mode === 'snapshot') return <span className="badge badge-warn">נתונים שמורים. לא ביצענו שליפה עדכנית.</span>
  if (mode === 'synthetic') return <span className="badge badge-warn">נתונים סינתטיים לדוגמה</span>
  return null
}

function scale(values: number[]) {
  let min = Math.min(...values)
  let max = Math.max(...values)
  if (min === max) {
    min -= 1
    max += 1
  }
  const innerW = W - PAD.left - PAD.right
  const innerH = H - PAD.top - PAD.bottom
  return {
    min,
    max,
    x: (i: number, n: number) => PAD.left + (n === 1 ? innerW / 2 : (i / (n - 1)) * innerW),
    y: (v: number) => PAD.top + (1 - (v - min) / (max - min)) * innerH,
  }
}

function linePath(values: number[], s: ReturnType<typeof scale>): string {
  return values.map((v, i) => `${i ? 'L' : 'M'}${s.x(i, values.length).toFixed(1)},${s.y(v).toFixed(1)}`).join(' ')
}

function AxisLabels({ s, first, last, format }: {
  s: ReturnType<typeof scale>
  first: string
  last: string
  format: (n: number) => string
}) {
  const xEnd = W - PAD.right
  return (
    <>
      <text x={xEnd + 4} y={s.y(s.max) + 4} className="axis">{format(s.max)}</text>
      <text x={xEnd + 4} y={s.y(s.min) + 4} className="axis">{format(s.min)}</text>
      <text x={PAD.left} y={H - 4} className="axis">{formatDate(first)}</text>
      <text x={xEnd} y={H - 4} className="axis" textAnchor="end">{formatDate(last)}</text>
    </>
  )
}

function PriceChart({ series }: { series: MarketSeries }) {
  const values = series.points.map((p) => p[1])
  const first = values[0]
  const last = values[values.length - 1]
  const pct = ((last - first) / first) * 100
  const up = pct >= 0
  const s = scale(values)
  const path = linePath(values, s)
  const area = `${path} L${s.x(values.length - 1, values.length).toFixed(1)},${H - PAD.bottom} L${PAD.left},${H - PAD.bottom} Z`
  const color = up ? 'var(--green)' : 'var(--red)'
  // Unique per chart: the same ticker can be charted in several answers, and SVG ids are page-wide.
  const gradientId = `fill-${useId().replace(/:/g, '')}`

  return (
    <figure className="chart">
      <figcaption className="chart-head">
        <div>
          <div className="chart-name"><bdi>{series.name}</bdi></div>
          <div className="chart-sub"><span>{series.symbol}</span><span className="period">{PERIOD_LABEL[series.period] || series.period}</span></div>
        </div>
        <div className="chart-figure" dir="ltr">
          <div className="chart-price">{formatPrice(last)} <small>{series.currency}</small></div>
          <div className={up ? 'pos' : 'neg'}>{up ? '+' : ''}{pct.toFixed(2)}%</div>
        </div>
      </figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} style={{ direction: 'ltr' }} role="img"
        aria-label={`${series.symbol}: ${formatPrice(first)} עד ${formatPrice(last)} ${series.currency}`}>
        <defs>
          <linearGradient id={gradientId} x1="0" x2="0" y1="0" y2="1">
            <stop offset="0%" stopColor={color} stopOpacity="0.22" />
            <stop offset="100%" stopColor={color} stopOpacity="0" />
          </linearGradient>
        </defs>
        <line x1={PAD.left} x2={W - PAD.right} y1={s.y(first)} y2={s.y(first)} className="baseline" />
        <path d={area} fill={`url(#${gradientId})`} />
        <path d={path} fill="none" stroke={color} strokeWidth="2" strokeLinejoin="round" />
        <circle cx={s.x(values.length - 1, values.length)} cy={s.y(last)} r="3.5" fill={color} />
        <AxisLabels s={s} first={series.points[0][0]} last={series.points[series.points.length - 1][0]}
          format={formatPrice} />
      </svg>
      <DataModeBadge mode={series.data_mode} />
    </figure>
  )
}

function CompareChart({ series }: { series: MarketSeries[] }) {
  const pctSeries = series.map((sr) => {
    const base = sr.points[0][1]
    return sr.points.map((p) => (p[1] / base - 1) * 100)
  })
  const s = scale([0, ...pctSeries.flat()])
  // One date axis for all series, so a symbol with a missing day still lines up in time with the others.
  const dates = [...new Set(series.flatMap((sr) => sr.points.map((p) => p[0])))].sort()
  const column = new Map(dates.map((d, i) => [d, i]))
  const datedPath = (sr: MarketSeries, vals: number[]) => sr.points
    .map((p, j) => `${j ? 'L' : 'M'}${s.x(column.get(p[0])!, dates.length).toFixed(1)},${s.y(vals[j]).toFixed(1)}`)
    .join(' ')
  const pctFormat = (n: number) => `${n > 0 ? '+' : ''}${n.toFixed(1)}%`

  return (
    <figure className="chart">
      <figcaption className="chart-head">
        <div>
          <div className="chart-name">השוואת שינוי באחוזים</div>
          <div className="chart-sub"><span className="period">{PERIOD_LABEL[series[0].period] || series[0].period}</span><span>לפי מחיר סגירה</span></div>
        </div>
      </figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} style={{ direction: 'ltr' }} role="img" aria-label="השוואת שינוי באחוזים">
        <line x1={PAD.left} x2={W - PAD.right} y1={s.y(0)} y2={s.y(0)} className="baseline" />
        {pctSeries.map((vals, i) => (
          <path key={series[i].symbol} d={datedPath(series[i], vals)} fill="none"
            stroke={SERIES_COLORS[i % SERIES_COLORS.length]} strokeWidth="2" strokeLinejoin="round" />
        ))}
        <AxisLabels s={s} first={dates[0]} last={dates[dates.length - 1]}
          format={pctFormat} />
      </svg>
      <ul className="legend">
        {series.map((sr, i) => {
          const vals = pctSeries[i]
          const end = vals[vals.length - 1]
          return (
            <li key={sr.symbol}>
              <span className="swatch" style={{ background: SERIES_COLORS[i % SERIES_COLORS.length] }} />
              <span>{sr.symbol}</span>
              <span dir="ltr" className={end >= 0 ? 'pos' : 'neg'}>{pctFormat(end)}</span>
            </li>
          )
        })}
      </ul>
      {series.some((sr) => sr.data_mode === 'snapshot' || sr.data_mode === 'synthetic') && (
        <DataModeBadge mode={series.find((sr) => sr.data_mode !== 'live' && sr.data_mode !== 'cache')!.data_mode} />
      )}
    </figure>
  )
}

export function MarketCharts({ charts }: { charts: MarketSeries[] }) {
  // One chart per symbol; if the same symbol was fetched twice, keep the last.
  const bySymbol = [...new Map(charts.map((c) => [c.symbol, c])).values()].filter((c) => c.points.length > 1)
  if (bySymbol.length === 0) return null
  if (bySymbol.length === 1) return <PriceChart series={bySymbol[0]} />
  return (
    <>
      <CompareChart series={bySymbol} />
      {bySymbol.map((c) => <PriceChart key={c.symbol} series={c} />)}
    </>
  )
}
