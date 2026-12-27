/** First-run banner: tells a new GM the AI needs a key before NPCs can take turns. */

import { getLlmSettings } from "./api.js";

const DISMISS_KEY = "campaign-studio:setup-banner-dismissed";

export function initSetupBanner() {
  const banner = document.getElementById("setup-banner");
  if (!banner) return { refresh: async () => {} };
  const openBtn = document.getElementById("setup-banner-open");
  const dismissBtn = document.getElementById("setup-banner-dismiss");

  openBtn?.addEventListener("click", () => {
    document.getElementById("open-settings")?.click();
  });
  dismissBtn?.addEventListener("click", () => {
    banner.hidden = true;
    try {
      sessionStorage.setItem(DISMISS_KEY, "1");
    } catch {
      // Storage blocked: just hide for now.
    }
  });

  async function refresh(data = null) {
    let dismissed = false;
    try {
      dismissed = sessionStorage.getItem(DISMISS_KEY) === "1";
    } catch {
      dismissed = false;
    }
    try {
      const llm = data ?? (await getLlmSettings());
      banner.hidden = dismissed || Boolean(llm.key_configured);
    } catch {
      banner.hidden = true;
    }
  }

  void refresh();
  return { refresh };
}
