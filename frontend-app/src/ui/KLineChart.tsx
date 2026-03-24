import { useEffect, useRef, useMemo } from 'react';
import { createChart, CandlestickSeries, HistogramSeries, LineSeries, ColorType } from 'lightweight-charts';
import { useGameStore } from '../store/gameStore';

// ── MA / MACD 计算 ──
function calcMA(data: any[], period: number): { time: string; value: number }[] {
  const result: { time: string; value: number }[] = [];
  for (let i = 0; i < data.length; i++) {
    if (i < period - 1) continue;
    let sum = 0;
    for (let j = i - period + 1; j <= i; j++) sum += data[j].close;
    result.push({ time: data[i].time, value: +(sum / period).toFixed(4) });
  }
  return result;
}

function calcEMA(closes: number[], period: number): number[] {
  const ema: number[] = [];
  const k = 2 / (period + 1);
  ema[0] = closes[0];
  for (let i = 1; i < closes.length; i++) {
    ema[i] = closes[i] * k + ema[i - 1] * (1 - k);
  }
  return ema;
}

function calcMACD(data: any[]) {
  if (data.length === 0) return [];
  const closes = data.map((d: any) => d.close);
  const ema12 = calcEMA(closes, 12);
  const ema26 = calcEMA(closes, 26);
  const dif = ema12.map((v, i) => v - ema26[i]);
  const dea = calcEMA(dif, 9);
  return data.map((d: any, i: number) => ({
    time: d.time,
    dif: +dif[i].toFixed(4),
    dea: +dea[i].toFixed(4),
    macd: +((dif[i] - dea[i]) * 2).toFixed(4),
  }));
}

export default function KLineChart({ data }: { data: any[] }) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<ReturnType<typeof createChart> | null>(null);
  const seriesRef = useRef<any>({});

  // 检测是否为日内数据：优先从 store 的 mode 判断，回退到 date 长度检测
  const storeMode = useGameStore(s => s.mode);
  const isIntraday = storeMode === 'intraday' || (data.length > 0 && (data[0]?.date?.length ?? 0) > 10);

  // 转换为 lightweight-charts 需要的格式
  const chartData = useMemo(() => {
    if (!data || data.length === 0) return { candles: [], volumes: [], ma5: [], ma10: [], ma20: [], ma60: [], macd: [] };

    // 日内数据用 UTC 时间戳，日线用 "YYYY-MM-DD" 字符串
    const toTime = (raw: string | undefined, i: number): any => {
      if (!raw) return `2024-01-${String(i + 1).padStart(2, '0')}`;
      const s = raw.trim();
      // 纯日期 "YYYY-MM-DD" → 直接返回
      if (s.length === 10) return s;
      if (s.includes(' ')) {
        const [datePart, timePart] = s.split(' ');
        // 判断是否已含秒 "HH:MM:SS" vs "HH:MM"
        const isoTime = timePart.length >= 8 ? timePart : timePart + ':00';
        // 午夜 "00:00:00" 视为日线
        if (isoTime === '00:00:00') return datePart;
        // 分钟级 → UTC 时间戳
        const ts = Date.parse(`${datePart}T${isoTime}+08:00`);
        return isNaN(ts) ? i : Math.floor(ts / 1000);
      }
      return s.slice(0, 10);
    };

    const candles = data.map((d: any, i: number) => ({
      time: toTime(d.date, i),
      open: d.open,
      high: d.high,
      low: d.low,
      close: d.close,
    }));

    const volumes = data.map((d: any, i: number) => ({
      time: toTime(d.date, i),
      value: d.volume || 0,
      color: d.close >= d.open ? 'rgba(239,68,68,0.45)' : 'rgba(34,197,94,0.45)',
    }));

    const withTime = data.map((d: any, i: number) => ({
      ...d,
      time: toTime(d.date, i),
    }));

    // 防御性排序：确保时间严格递增（避免 lightweight-charts assert 崩溃）
    const compareFn = (a: any, b: any) =>
      typeof a.time === 'number' ? a.time - b.time : (a.time < b.time ? -1 : a.time > b.time ? 1 : 0);
    candles.sort(compareFn);
    volumes.sort(compareFn);
    withTime.sort(compareFn);

    return {
      candles,
      volumes,
      ma5: calcMA(withTime, 5),
      ma10: calcMA(withTime, 10),
      ma20: calcMA(withTime, 20),
      ma60: calcMA(withTime, 60),
      macd: calcMACD(withTime),
    };
  }, [data]);

  // 创建 chart
  useEffect(() => {
    if (!containerRef.current) return;

    const chart = createChart(containerRef.current, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: '#09090b' },
        textColor: '#71717a',
        fontSize: 11,
      },
      grid: {
        vertLines: { color: '#18181b' },
        horzLines: { color: '#18181b' },
      },
      crosshair: {
        mode: 0,
        vertLine: { color: '#52525b', width: 1, style: 2, labelBackgroundColor: '#27272a' },
        horzLine: { color: '#52525b', width: 1, style: 2, labelBackgroundColor: '#27272a' },
      },
      rightPriceScale: {
        borderColor: '#1c1c1e',
        scaleMargins: { top: 0.05, bottom: 0.25 },
      },
      timeScale: {
        borderColor: '#1c1c1e',
        timeVisible: isIntraday,
        rightOffset: 3,
        barSpacing: 8,
      },
      handleScroll: { vertTouchDrag: false },
    });

    const candleSeries = chart.addSeries(CandlestickSeries, {
      upColor: '#ef4444',
      downColor: '#22c55e',
      borderUpColor: '#ef4444',
      borderDownColor: '#22c55e',
      wickUpColor: '#ef4444',
      wickDownColor: '#22c55e',
    });

    const volumeSeries = chart.addSeries(HistogramSeries, {
      priceFormat: { type: 'volume' },
      priceScaleId: 'volume',
    });
    chart.priceScale('volume').applyOptions({
      scaleMargins: { top: 0.8, bottom: 0 },
    });

    const ma5Series = chart.addSeries(LineSeries, {
      color: '#f59e0b', lineWidth: 1, priceLineVisible: false,
      lastValueVisible: false, crosshairMarkerVisible: false,
    });
    const ma10Series = chart.addSeries(LineSeries, {
      color: '#3b82f6', lineWidth: 1, priceLineVisible: false,
      lastValueVisible: false, crosshairMarkerVisible: false,
    });
    const ma20Series = chart.addSeries(LineSeries, {
      color: '#a855f7', lineWidth: 1, priceLineVisible: false,
      lastValueVisible: false, crosshairMarkerVisible: false,
    });
    const ma60Series = chart.addSeries(LineSeries, {
      color: '#06b6d4', lineWidth: 1, priceLineVisible: false,
      lastValueVisible: false, crosshairMarkerVisible: false,
    });

    chartRef.current = chart;
    seriesRef.current = { candleSeries, volumeSeries, ma5Series, ma10Series, ma20Series, ma60Series };
    prevLenRef.current = 0;  // 图表重建时重置计数

    return () => {
      chart.remove();
      chartRef.current = null;
      prevLenRef.current = 0;
    };
  }, [isIntraday]);

  const prevLenRef = useRef(0);

  // 更新数据 — 增量优化：单根新增用 update，其余用 setData
  useEffect(() => {
    const s = seriesRef.current;
    if (!s.candleSeries) return;
    const len = chartData.candles.length;
    const prevLen = prevLenRef.current;

    if (len === 0) return;

    const isIncremental = prevLen > 0 && len === prevLen + 1;

    if (isIncremental) {
      // 仅新增 1 根 → update 追加
      const last = chartData.candles[len - 1];
      s.candleSeries.update(last);
      s.volumeSeries.update(chartData.volumes[len - 1]);
      if (chartData.ma5.length > 0) s.ma5Series.update(chartData.ma5[chartData.ma5.length - 1]);
      if (chartData.ma10.length > 0) s.ma10Series.update(chartData.ma10[chartData.ma10.length - 1]);
      if (chartData.ma20.length > 0) s.ma20Series.update(chartData.ma20[chartData.ma20.length - 1]);
      if (chartData.ma60.length > 0) s.ma60Series.update(chartData.ma60[chartData.ma60.length - 1]);
    } else {
      // 初始加载 / 批量 / 重置 → setData 全量
      s.candleSeries.setData(chartData.candles);
      s.volumeSeries.setData(chartData.volumes);
      s.ma5Series.setData(chartData.ma5);
      s.ma10Series.setData(chartData.ma10);
      s.ma20Series.setData(chartData.ma20);
      s.ma60Series.setData(chartData.ma60);
      chartRef.current?.timeScale().fitContent();
    }

    prevLenRef.current = len;
  }, [chartData]);

  if (!data || data.length === 0) {
    return (
      <div className="w-full h-full flex items-center justify-center text-zinc-600 text-sm">
        等待行情数据...
      </div>
    );
  }

  const lastMACD = chartData.macd[chartData.macd.length - 1];

  return (
    <div className="w-full h-full flex flex-col relative">
      {/* MA Legend */}
      <div className="absolute top-1 left-2 z-10 flex items-center gap-3 text-[10px] font-mono pointer-events-none">
        <span className="text-amber-500">MA5:{(chartData.ma5[chartData.ma5.length - 1])?.value?.toFixed(2) || '-'}</span>
        <span className="text-blue-500">MA10:{(chartData.ma10[chartData.ma10.length - 1])?.value?.toFixed(2) || '-'}</span>
        <span className="text-purple-500">MA20:{(chartData.ma20[chartData.ma20.length - 1])?.value?.toFixed(2) || '-'}</span>
        <span className="text-cyan-500">MA60:{(chartData.ma60[chartData.ma60.length - 1])?.value?.toFixed(2) || '-'}</span>
      </div>

      {/* 主图 */}
      <div ref={containerRef} className="flex-1" style={{ minHeight: 200 }} />

      {/* MACD 指标条 */}
      {chartData.macd.length > 0 && (
        <div className="h-8 bg-zinc-950 border-t border-zinc-800/50 flex items-center px-3 gap-4 text-[10px] font-mono shrink-0">
          <span className="text-zinc-500">MACD</span>
          <span className="text-amber-400">DIF:{lastMACD?.dif?.toFixed(3) || '-'}</span>
          <span className="text-cyan-400">DEA:{lastMACD?.dea?.toFixed(3) || '-'}</span>
          <span className={lastMACD?.macd >= 0 ? 'text-red-400' : 'text-green-400'}>
            柱:{lastMACD?.macd?.toFixed(3) || '-'}
          </span>
          <div className="flex items-end gap-px h-5 ml-2">
            {chartData.macd.slice(-40).map((m: any, i: number) => (
              <div
                key={i}
                className={m.macd >= 0 ? 'bg-red-500/60' : 'bg-green-500/60'}
                style={{
                  width: 2,
                  height: `${Math.min(Math.abs(m.macd) * 600, 100)}%`,
                  minHeight: 1,
                }}
              />
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
