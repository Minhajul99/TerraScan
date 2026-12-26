import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import type { RecoveryYear } from "../api/types";
import { FIREWEED, INK } from "../map/colours";
import type { Colours } from "./colours";
import { TermTip } from "../Tip";
import { Swatch } from "./Swatch";

const index = new Intl.NumberFormat("en-CA", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

const STEP = 0.5;

/** Round marks for the axis that hold all values, with 0 and the forest (1) always among them. */
export function marks(values: number[]): number[] {
  const low = Math.floor(Math.min(0, ...values) / STEP);
  const high = Math.ceil(Math.max(1.1, ...values) / STEP);
  return Array.from({ length: high - low + 1 }, (_, i) => (low + i) * STEP);
}

/** One line per class. 1 is the level of unburned forest nearby. */
export function RecoveryChart({ series, colours }: { series: RecoveryYear[]; colours: Colours }) {
  const years = [...new Set(series.map(({ year }) => year))].sort();
  const classes = [...new Map(series.map((s) => [s.severity_class, s.label]))];
  const at = (year: number, value: number) =>
    series.find((s) => s.year === year && s.severity_class === value);
  const rows = years.map((year) => ({
    year,
    ...Object.fromEntries(
      classes.map(([value]) => [String(value), at(year, value)?.recovery_index ?? null]),
    ),
  }));
  const ticks = marks(series.flatMap(({ recovery_index }) => recovery_index ?? []));
  const text = { fill: INK, fontSize: "0.8125rem" };
  return (
    <>
      <div className="chart">
        <ResponsiveContainer width="100%" height={230} initialDimension={{ width: 320, height: 230 }}>
          <LineChart data={rows} margin={{ top: 20, right: 12, bottom: 0, left: -16 }}>
            <CartesianGrid vertical={false} stroke={INK} strokeOpacity={0.15} />
            <XAxis dataKey="year" tick={text} stroke={INK} padding={{ left: 16, right: 16 }} />
            <YAxis
              tick={text}
              stroke={INK}
              axisLine={false}
              tickLine={false}
              domain={[ticks[0] ?? 0, ticks.at(-1) ?? 1]}
              ticks={ticks}
            />
            <ReferenceLine
              y={1}
              stroke={FIREWEED}
              strokeWidth={2}
              strokeDasharray="6 4"
              label={{ value: "Unburned forest nearby", position: "insideTopLeft", dy: -20, ...text }}
            />
            <Tooltip
              formatter={(value) => (typeof value === "number" ? index.format(value) : "no data")}
              itemStyle={{ color: INK }}
              contentStyle={{ borderColor: INK, borderRadius: 6 }}
            />
            {classes.map(([value, label]) => (
              <Line
                key={value}
                dataKey={String(value)}
                name={label}
                stroke={colours.get(value) ?? INK}
                strokeWidth={2.5}
                dot={{ r: 4.5, stroke: INK, strokeWidth: 1, fill: colours.get(value) ?? INK }}
                isAnimationActive={false}
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
      <ul className="legend">
        {classes.map(([value, label]) => (
          <li key={value}>
            <Swatch colour={colours.get(value)} />
            {label}
          </li>
        ))}
      </ul>
      <details>
        <summary>Show the numbers</summary>
        <div className="wide">
          <table className="numbers">
            <thead>
              <tr>
                <th scope="col">Summer</th>
                <th scope="col">Class</th>
                <th scope="col">Recovery</th>
                <th scope="col">
                  NDVI <TermTip term="ndvi" />
                </th>
                <th scope="col">
                  NBR <TermTip term="nbr" />
                </th>
                <th scope="col">
                  Clear view <TermTip term="clear" />
                </th>
              </tr>
            </thead>
            <tbody>
              {years.flatMap((year) =>
                classes.map(([value, label]) => {
                  const row = at(year, value);
                  const show = (number: number | null | undefined) =>
                    number == null ? "no data" : index.format(number);
                  return (
                    <tr key={`${String(year)} ${String(value)}`}>
                      <th scope="row">{year}</th>
                      <td>{label}</td>
                      <td>{show(row?.recovery_index)}</td>
                      <td>{show(row?.ndvi_mean)}</td>
                      <td>{show(row?.nbr_mean)}</td>
                      <td>{row ? `${(row.valid_fraction * 100).toFixed(0)}%` : "no data"}</td>
                    </tr>
                  );
                }),
              )}
            </tbody>
          </table>
        </div>
      </details>
    </>
  );
}
