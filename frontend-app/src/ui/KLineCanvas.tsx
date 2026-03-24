import { useEffect, useRef } from 'react';

// Simplistic Canvas-based K-Line (Candlestick) renderer for the sandbox
export default function KLineCanvas({ data }: { data: any[] }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    if (!data || data.length === 0) return;
    
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    
    // Auto-resize
    const parent = canvas.parentElement;
    if (!parent) return;
    const { width, height } = parent.getBoundingClientRect();
    canvas.width = width;
    canvas.height = height;

    const padding = 40;
    const chartW = width - padding * 2;
    const chartH = height - padding * 2;

    ctx.clearRect(0, 0, width, height);

    // Find min max
    const minP = Math.min(...data.map((d: any) => d.low)) * 0.98;
    const maxP = Math.max(...data.map((d: any) => d.high)) * 1.02;
    const range = maxP - minP;

    const candleW = Math.max(chartW / Math.max(data.length, 30) * 0.8, 2);
    const spacing = chartW / Math.max(data.length, 30);

    // Draw Grid
    ctx.strokeStyle = '#27272a';
    ctx.lineWidth = 1;
    for (let i = 0; i <= 5; i++) {
        const y = padding + (chartH / 5) * i;
        ctx.beginPath();
        ctx.moveTo(padding, y);
        ctx.lineTo(width - padding, y);
        ctx.stroke();

        ctx.fillStyle = '#52525b';
        ctx.font = '10px monospace';
        const price = (maxP - (range / 5) * i).toFixed(2);
        ctx.fillText(price, 5, y + 4);
    }

    // Draw Candles
    data.forEach((val: any, i: number) => {
        const x = padding + (i * spacing) + spacing/2;
        const openY = padding + chartH - ((val.open - minP) / range * chartH);
        const closeY = padding + chartH - ((val.close - minP) / range * chartH);
        const highY = padding + chartH - ((val.high - minP) / range * chartH);
        const lowY = padding + chartH - ((val.low - minP) / range * chartH);

        const isUp = val.close > val.open;
        ctx.strokeStyle = isUp ? '#ef4444' : '#22c55e'; // Red for up, Green for down in CN
        ctx.fillStyle = isUp ? '#ef4444' : '#22c55e';
        
        ctx.beginPath();
        ctx.moveTo(x, highY);
        ctx.lineTo(x, lowY);
        ctx.stroke();

        ctx.fillRect(x - candleW/2, Math.min(openY, closeY), candleW, Math.abs(openY - closeY) || 1);
    });

  }, [data]);

  return (
    <div className="w-full h-full relative group">
      <canvas 
        ref={canvasRef} 
        className="w-full h-full block"
      />
      <div className="absolute top-2 left-2 text-zinc-600 text-[10px] tracking-widest uppercase">
         Price Simulation Engine
      </div>
    </div>
  );
}