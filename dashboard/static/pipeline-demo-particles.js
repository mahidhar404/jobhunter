/* Standalone particle pipeline demo — same shared DiscoveryPipeline (DEMO). */
(function () {
  "use strict";

  function init() {
    const mount = document.getElementById("demo-mount");
    if (!mount || !window.DiscoveryPipeline) {
      console.error("DiscoveryPipeline missing — check /discovery-pipeline.js");
      return;
    }
    window.DiscoveryPipeline.mount(mount, {
      autoStart: true,
      demoMode: true,
      tickMs: 900,
      caption:
        "Architecture flow — same as OmniDex Discovery tab (#discovery). DEMO counts · phase highlight optional.",
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
