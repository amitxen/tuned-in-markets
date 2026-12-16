// Bundled by install-velax.bat into web/velax/vendor/velax.bundle.js. Puts the Vela workspace, the Pine Script engines, the free crypto
// feeds and the plugin hooks (right toolbar, side panels, indicator dialog) on window.VelaX.
import { VelaWorkspace } from '@luxalgo/vela/workspace';
import { PineEngine, PineWorkerEngine } from '@luxalgo/vela-pinets';
import { registerWidgetAction, registerSidePanel, registerIcon, registerStatePersistence } from '@luxalgo/vela/plugin';
import { BinanceProvider } from '@luxalgo/vela/providers/binance';
import { CoinbaseProvider } from '@luxalgo/vela/providers/coinbase';
import { HyperliquidProvider } from '@luxalgo/vela/providers/hyperliquid';

window.VelaX = {
  VelaWorkspace, PineEngine, PineWorkerEngine,
  BinanceProvider, CoinbaseProvider, HyperliquidProvider,
  registerWidgetAction, registerSidePanel, registerIcon, registerStatePersistence
};
