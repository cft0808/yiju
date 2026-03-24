import { useState, useEffect, useRef } from 'react';
import axios from 'axios';
import { Search } from 'lucide-react';

const api = axios.create({ baseURL: 'http://localhost:8000' });

interface StockSearchProps {
  value: string;
  onChange: (symbol: string) => void;
}

export default function StockSearch({ value, onChange }: StockSearchProps) {
  const [query, setQuery] = useState(value);
  const [results, setResults] = useState<any[]>([]);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const timerRef = useRef<ReturnType<typeof setTimeout>>(undefined);
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    setQuery(value);
  }, [value]);

  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  const doSearch = (q: string) => {
    if (timerRef.current) clearTimeout(timerRef.current);
    if (q.length < 1) {
      setResults([]);
      setOpen(false);
      return;
    }
    timerRef.current = setTimeout(async () => {
      setLoading(true);
      try {
        const res = await api.get('/stocks/search', { params: { q } });
        setResults(res.data || []);
        setOpen(true);
      } catch {
        setResults([]);
      }
      setLoading(false);
    }, 300);
  };

  const handleInput = (val: string) => {
    setQuery(val);
    onChange(val);
    doSearch(val);
  };

  const handleSelect = (stock: any) => {
    setQuery(stock.symbol);
    onChange(stock.symbol);
    setOpen(false);
  };

  return (
    <div ref={containerRef} className="relative">
      <Search className="absolute left-3 top-2.5 h-5 w-5 text-zinc-500" />
      <input
        value={query}
        onChange={e => handleInput(e.target.value)}
        onFocus={() => results.length > 0 && setOpen(true)}
        placeholder="输入代码或名称搜索..."
        className="w-full bg-zinc-950 border border-zinc-800 rounded-lg py-2 pl-10 pr-3 focus:outline-none focus:border-blue-500 focus:ring-1 focus:ring-blue-500 transition-colors"
        required
      />
      {loading && (
        <div className="absolute right-3 top-3">
          <svg className="animate-spin h-4 w-4 text-zinc-500" viewBox="0 0 24 24"><circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" fill="none"/><path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z"/></svg>
        </div>
      )}

      {open && results.length > 0 && (
        <div className="absolute z-50 w-full mt-1 bg-zinc-800 border border-zinc-700 rounded-lg shadow-xl max-h-48 overflow-y-auto">
          {results.map((s: any) => (
            <button
              key={s.symbol}
              type="button"
              onClick={() => handleSelect(s)}
              className="w-full text-left px-4 py-2 hover:bg-zinc-700 transition-colors flex items-center justify-between text-sm"
            >
              <span className="font-mono text-blue-400">{s.symbol}</span>
              <span className="text-zinc-300">{s.name}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
