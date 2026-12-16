// Bundled by install-velax.bat into web/velax/vendor/velax.bundle.js. Puts the Vela workspace and the Pine Script engines on window.VelaX.
import { VelaWorkspace } from '@luxalgo/vela/workspace';
import { PineEngine, PineWorkerEngine } from '@luxalgo/vela-pinets';

window.VelaX = { VelaWorkspace, PineEngine, PineWorkerEngine };
