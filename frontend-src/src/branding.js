/**
 * Branding.
 *
 * The product name comes from config.yaml (branding.app_name). The server
 * injects it into index.html as `window.__BRANDING__`, so renaming the product
 * is a config change + restart, not a frontend edit. The constant below is only
 * the fallback used when that global is absent (e.g. local dev without the
 * backend). Everything in the frontend that shows the product name — the
 * navbar, the login screen, and the browser tab — reads APP_NAME from here.
 */
const injected =
  (typeof window !== 'undefined' && window.__BRANDING__) || {}

export const APP_NAME = injected.app_name || 'ParkMaster'
