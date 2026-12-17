// Offline diagnostic. Never redeem a ticket, send a heartbeat or touch a test device.
import { readEnrollment } from './connection.mjs'
import { buildClaim } from '../run.mjs'
import './adb.mjs'
import './worker.mjs'
const enrollment = await readEnrollment(process.env.CASE_RUNNER_FILE)
if (process.platform === 'win32') await import('@midscene/computer')
await import('../android.mjs')
if (!buildClaim({engine:'midscene-android'}).midscene_test) throw new Error('Midscene Test missing')
console.log('Offline check OK', process.platform, enrollment.platform)
