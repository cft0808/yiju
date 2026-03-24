import { useGameStore } from './store/gameStore';
import SetupScreen from './ui/SetupScreen';
import TradingFloor from './ui/TradingFloor';
import ResultScreen from './ui/ResultScreen';
import ToastContainer from './ui/Toast';

function App() {
  const status = useGameStore(state => state.status);

  return (
    <div className="min-h-screen bg-neutral-900 text-gray-100 font-sans">
      {status === 'setup' && <SetupScreen />}
      {status === 'playing' && <TradingFloor />}
      {status === 'revealed' && <ResultScreen />}
      <ToastContainer />
    </div>
  );
}

export default App;