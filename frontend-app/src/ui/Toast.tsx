import { useEffect, useState } from 'react';
import { create } from 'zustand';
import { CheckCircle, AlertCircle, Info, X } from 'lucide-react';

interface ToastItem {
  id: number;
  message: string;
  type: 'success' | 'error' | 'info';
  duration?: number;
}

interface ToastStore {
  toasts: ToastItem[];
  addToast: (message: string, type?: 'success' | 'error' | 'info', duration?: number) => void;
  removeToast: (id: number) => void;
}

let _id = 0;

export const useToastStore = create<ToastStore>((set) => ({
  toasts: [],
  addToast: (message, type = 'info', duration = 3000) => {
    const id = ++_id;
    set(s => ({ toasts: [...s.toasts.slice(-4), { id, message, type, duration }] }));
    if (duration > 0) {
      setTimeout(() => set(s => ({ toasts: s.toasts.filter(t => t.id !== id) })), duration);
    }
  },
  removeToast: (id) => set(s => ({ toasts: s.toasts.filter(t => t.id !== id) })),
}));

// 便捷函数
export const toast = {
  success: (msg: string, duration?: number) => useToastStore.getState().addToast(msg, 'success', duration),
  error: (msg: string, duration?: number) => useToastStore.getState().addToast(msg, 'error', duration ?? 5000),
  info: (msg: string, duration?: number) => useToastStore.getState().addToast(msg, 'info', duration),
};

const ICONS = { success: CheckCircle, error: AlertCircle, info: Info };
const COLORS = {
  success: 'bg-green-900/90 border-green-700 text-green-200',
  error: 'bg-red-900/90 border-red-700 text-red-200',
  info: 'bg-zinc-800/90 border-zinc-600 text-zinc-200',
};

function ToastItem({ item }: { item: ToastItem }) {
  const [show, setShow] = useState(false);
  const { removeToast } = useToastStore();
  const Icon = ICONS[item.type];

  useEffect(() => {
    requestAnimationFrame(() => setShow(true));
  }, []);

  return (
    <div
      className={`flex items-center gap-2 px-4 py-2.5 rounded-lg border shadow-lg text-sm
        transition-all duration-300 ${COLORS[item.type]}
        ${show ? 'translate-x-0 opacity-100' : 'translate-x-8 opacity-0'}`}
    >
      <Icon size={16} className="shrink-0" />
      <span className="flex-1">{item.message}</span>
      <button onClick={() => removeToast(item.id)} className="shrink-0 opacity-50 hover:opacity-100">
        <X size={14} />
      </button>
    </div>
  );
}

export default function ToastContainer() {
  const { toasts } = useToastStore();
  if (!toasts.length) return null;
  return (
    <div className="fixed top-4 right-4 z-[9999] flex flex-col gap-2 pointer-events-auto max-w-sm">
      {toasts.map(t => <ToastItem key={t.id} item={t} />)}
    </div>
  );
}
